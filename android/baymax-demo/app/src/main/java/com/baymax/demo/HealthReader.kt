package com.baymax.demo

import android.app.Activity
import android.content.Context
import android.util.Log
import com.samsung.android.sdk.health.data.HealthDataService
import com.samsung.android.sdk.health.data.HealthDataStore
import com.samsung.android.sdk.health.data.data.AggregatedData
import com.samsung.android.sdk.health.data.data.HealthDataPoint
import com.samsung.android.sdk.health.data.permission.AccessType
import com.samsung.android.sdk.health.data.permission.Permission
import com.samsung.android.sdk.health.data.request.AggregateRequest
import com.samsung.android.sdk.health.data.request.DataType
import com.samsung.android.sdk.health.data.request.DataType.NutritionType
import com.samsung.android.sdk.health.data.request.DataTypes
import com.samsung.android.sdk.health.data.request.LocalDateFilter
import com.samsung.android.sdk.health.data.request.LocalTimeFilter
import com.samsung.android.sdk.health.data.request.LocalTimeGroup
import com.samsung.android.sdk.health.data.request.LocalTimeGroupUnit
import com.samsung.android.sdk.health.data.request.Ordering
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.time.Duration
import java.time.Instant
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.OffsetDateTime
import java.time.ZoneId

/**
 * Samsung Health Data SDK → 엔진이 읽는 JSON(sdk_export.v2, docs/decisions/2026-12-07-today-snapshot-format.md).
 * 식단(nutrition)은 기존 형식 그대로이고 프로필·활동·운동·수분을 더한다.
 * 권한이 없는 데이터는 null, 기록이 없으면 빈 배열이다. 단위는 필드 이름대로 바꾸기만 하고 계산하지 않는다.
 * 결과 파일은 앱 내부 저장소에만 둔다(기기 밖으로 보내지 않는다).
 *
 * activity가 없으면(알림 작업자) 권한 창을 띄우지 않고 이미 허용된 데이터만 읽는다.
 */
class HealthReader(private val context: Context, private val activity: Activity? = null) {

    sealed class Result {
        data class Ok(val file: File, val count: Int) : Result()
        object NoPermission : Result()
    }

    private val store: HealthDataStore by lazy { HealthDataService.getStore(context) }

    private val nutritionRead = Permission.of(DataTypes.NUTRITION, AccessType.READ)
    private val optional = mapOf(
        "profile" to Permission.of(DataTypes.USER_PROFILE, AccessType.READ),
        "activity" to Permission.of(DataTypes.ACTIVITY_SUMMARY, AccessType.READ),
        "steps" to Permission.of(DataTypes.STEPS, AccessType.READ),
        "exercise" to Permission.of(DataTypes.EXERCISE, AccessType.READ),
        "water" to Permission.of(DataTypes.WATER_INTAKE, AccessType.READ),
        "water_goal" to Permission.of(DataTypes.WATER_INTAKE_GOAL, AccessType.READ),
    )
    private val waterWrite = Permission.of(DataTypes.WATER_INTAKE, AccessType.WRITE)

    /** 식단만 읽는 이전 경로(관리자 앱 코칭). v2 키 없이 쓴다. */
    suspend fun readNutrition(days: Long, dest: File): Result = readAll(days, dest, includeToday = false)

    /**
     * 식단 + (includeToday면) 프로필·활동·운동·수분. 식단 권한이 없으면 NoPermission.
     * 다른 데이터는 거부돼도 그 키만 null로 둔다.
     */
    suspend fun readAll(days: Long, dest: File, includeToday: Boolean = true): Result {
        // SDK 정책(개발자 모드·파트너 승인)이 허용하지 않는 권한이 하나라도 섞이면 묶음 요청 전체가
        // "2003: Permission is not allowed due to SDK policy"로 실패한다(S26 실기기에서 확인).
        // 그래서 권한마다 따로 조회해 쓸 수 있는 것만 묶어 요청하고, 막힌 데이터는 그 키만 null로 둔다.
        val all = if (includeToday) setOf(nutritionRead) + optional.values + waterWrite else setOf(nutritionRead)
        val granted = permissionLock.withLock { ensurePermissions(all) }
        if (nutritionRead !in granted) return Result.NoPermission
        return readGranted(granted, days, dest, includeToday)
    }

    /**
     * 권한 확인·요청. 앱을 열 때마다 권한 창이 뜨던 문제(2026-12-08)의 원인 두 가지를 막는다.
     * 1) 요청 단계에서 정책으로 막히는 권한(수분 쓰기, 2003)은 영영 허용되지 않아 "다 허용되지 않음"으로 보여 매번 다시 요청했다.
     *    → 요청에서 빠진 권한과 한 번 요청한 권한을 기억하고, 식단 읽기가 없거나 아직 묻지 않은 권한이 있을 때만 창을 띄운다.
     * 2) 오늘 화면과 달력이 동시에 읽어 창이 두 번 떴다. → 프로세스 전체에서 한 번에 하나만 확인·요청한다.
     */
    private suspend fun ensurePermissions(all: Set<Permission>): Set<Permission> {
        val names = (mapOf("nutrition" to nutritionRead) + optional + ("water_write" to waterWrite)).entries
            .associate { (k, v) -> v to k }
        fun Set<Permission>.keys() = mapNotNull(names::get).toSet()
        val askedBefore = prefs.getStringSet(KEY_ASKED, emptySet()).orEmpty()
        val requestBlocked = prefs.getStringSet(KEY_BLOCKED, emptySet()).orEmpty()
        val queryable = all.filter { p -> runCatching { store.getGrantedPermissions(setOf(p)) }.isSuccess }.toSet()
        val wanted = queryable.filterNot { names[it] in requestBlocked }.toSet()
        val blocked = all - wanted
        if (blocked.isNotEmpty()) Log.w(TAG, "SDK 정책으로 막힌 권한: ${blocked.keys()}")
        var granted = runCatching { store.getGrantedPermissions(wanted) }.getOrDefault(emptySet())
        val missing = wanted - granted
        val needAsk = nutritionRead in missing || missing.keys().any { it !in askedBefore }
        val act = activity
        if (needAsk && act != null) {
            // 조회는 되지만 요청 단계에서 정책으로 막히는 권한이 있다(S26: 2003). 의심되는 것부터 빼며 다시 요청한다
            val tries = listOf(
                wanted,
                wanted - waterWrite,
                wanted - waterWrite - optional.getValue("profile"),
                wanted - waterWrite - optional.getValue("profile") - optional.getValue("water_goal"),
                setOf(nutritionRead) + listOf("activity", "steps", "exercise", "water").map(optional::getValue),
                setOf(nutritionRead),
            ).map { it.intersect(wanted) }.distinct()
            for (t in tries) {
                val r = runCatching { store.requestPermissions(t, act) }
                if (r.isSuccess) {
                    granted = r.getOrThrow()
                    if (t != wanted) Log.w(TAG, "요청에서 뺀 권한: ${(wanted - t).keys()}")
                    // 물어본 권한은 거부돼도 다시 묻지 않는다(식단 읽기만 예외). 요청에서 빠진 권한은 다음부터 요청하지 않는다
                    prefs.edit()
                        .putStringSet(KEY_ASKED, askedBefore + t.keys())
                        .putStringSet(KEY_BLOCKED, requestBlocked + (wanted - t).keys())
                        .apply()
                    break
                }
                Log.w(TAG, "권한 요청 실패(${t.size}개): ${r.exceptionOrNull()?.message}")
            }
        }
        return granted
    }

    private suspend fun readGranted(granted: Set<Permission>, days: Long, dest: File, includeToday: Boolean): Result {
        fun ok(k: String) = includeToday && optional.getValue(k) in granted

        val now = LocalDateTime.now()
        val start = LocalDate.now().minusDays(days - 1).atStartOfDay()
        val range = LocalTimeFilter.of(start, now)
        val nutrition = store.readData(
            DataTypes.NUTRITION.readDataRequestBuilder.setLocalTimeFilter(range).setOrdering(Ordering.ASC).build()
        ).dataList

        val root = JSONObject()
            .put("start", start.toString())
            .put("end", now.toString())
            .put("sleep", JSONArray())
            .put("nutrition", JSONArray().apply { nutrition.forEach { put(nutritionPoint(it)) } })
        if (includeToday) {
            root.put("schema", "sdk_export.v2").put("read_at", OffsetDateTime.now().toString())
            root.put("profile", if (ok("profile")) runCatching { profile() }.getOrNull() ?: JSONObject.NULL else JSONObject.NULL)
            // 읽기 하나가 실패해도 다른 데이터는 살린다(실패한 키는 null = 읽을 수 없음)
            root.put("activity_daily", if (ok("activity")) safe("activity") { activityDaily(range, if (ok("steps")) range else null) } else JSONObject.NULL)
            root.put("exercise", if (ok("exercise")) safe("exercise") { exercise(range) } else JSONObject.NULL)
            root.put("water", if (ok("water")) safe("water") { water(range) } else JSONObject.NULL)
            root.put("water_goal_ml", if (ok("water_goal")) runCatching { waterGoal() }.getOrNull() ?: JSONObject.NULL else JSONObject.NULL)
        }
        dest.parentFile?.mkdirs()
        dest.writeText(root.toString())
        return Result.Ok(dest, nutrition.size)
    }

    private suspend fun safe(what: String, block: suspend () -> Any): Any =
        runCatching { block() }.getOrElse { e -> Log.w(TAG, "$what 읽기 실패", e); JSONObject.NULL }

    private val prefs by lazy { context.applicationContext.getSharedPreferences("health_permissions", Context.MODE_PRIVATE) }

    companion object {
        private const val TAG = "HealthReader"
        private const val KEY_ASKED = "asked"
        private const val KEY_BLOCKED = "request_blocked"
        /** 오늘 화면·달력·알림 작업자가 동시에 권한을 확인·요청하지 않게 한다(권한 창이 두 번 뜨던 원인). */
        private val permissionLock = Mutex()
    }

    /** 수분 쓰기 권한이 있는가. 개발자 모드에서는 SDK 정책으로 막혀 false다(S26 확인, 2026-12-07). */
    suspend fun canWriteWater(): Boolean =
        runCatching { waterWrite in store.getGrantedPermissions(setOf(waterWrite)) }.getOrDefault(false)

    /** 물 한 컵을 삼성 헬스에 쓴다. 쓰기 권한이 없으면 false. */
    suspend fun insertWater(ml: Float): Boolean {
        val ok = runCatching { waterWrite in store.getGrantedPermissions(setOf(waterWrite)) }.getOrDefault(false)
        if (!ok) return false
        val point = HealthDataPoint.builder()
            .setStartTime(Instant.now())
            .addFieldData(DataType.WaterIntakeType.AMOUNT, ml)
            .build()
        store.insertData(DataTypes.WATER_INTAKE.insertDataRequestBuilder.addData(point).build())
        return true
    }

    private suspend fun profile(): JSONObject? {
        val p = store.readData(DataTypes.USER_PROFILE.readDataRequestBuilder.build()).dataList.firstOrNull() ?: return null
        return JSONObject()
            .put("height_cm", p.getValue(DataType.UserProfileDataType.HEIGHT)?.toDouble() ?: JSONObject.NULL)
            .put("weight_kg", p.getValue(DataType.UserProfileDataType.WEIGHT)?.toDouble() ?: JSONObject.NULL)
            .put("gender", p.getValue(DataType.UserProfileDataType.GENDER)?.name?.takeUnless { it == "GENDER_UNKNOWN" } ?: JSONObject.NULL)
            .put("date_of_birth", p.getValue(DataType.UserProfileDataType.DATE_OF_BIRTH) ?: JSONObject.NULL)
    }

    /** 하루 단위 집계. 그날 값이 하나도 없으면 행을 만들지 않는다(워치를 안 찬 날을 0으로 만들지 않는다). */
    private suspend fun activityDaily(range: LocalTimeFilter, stepsRange: LocalTimeFilter?): JSONArray {
        val day = LocalTimeGroup.of(LocalTimeGroupUnit.DAILY, 1)
        val rows = sortedMapOf<LocalDate, JSONObject>()
        val zone = ZoneId.systemDefault()
        suspend fun <T : Any> collect(req: AggregateRequest<T>, key: String, conv: (T) -> Double) {
            val list: List<AggregatedData<T>> = runCatching { store.aggregateData(req).dataList }.getOrDefault(emptyList())
            list.forEach { a ->
                val v = a.value ?: return@forEach
                rows.getOrPut(a.startTime.atZone(zone).toLocalDate()) { JSONObject() }.put(key, conv(v))
            }
        }
        collect(DataType.ActivitySummaryType.TOTAL_CALORIES_BURNED.requestBuilder.setLocalTimeFilterWithGroup(range, day).build(),
            "total_calories_burned_kcal") { it.toDouble() }
        collect(DataType.ActivitySummaryType.TOTAL_ACTIVE_CALORIES_BURNED.requestBuilder.setLocalTimeFilterWithGroup(range, day).build(),
            "active_calories_burned_kcal") { it.toDouble() }
        collect(DataType.ActivitySummaryType.TOTAL_ACTIVE_TIME.requestBuilder.setLocalTimeFilterWithGroup(range, day).build(),
            "active_time_min") { d: Duration -> d.seconds / 60.0 }
        collect(DataType.ActivitySummaryType.TOTAL_DISTANCE.requestBuilder.setLocalTimeFilterWithGroup(range, day).build(),
            "distance_m") { it.toDouble() }
        if (stepsRange != null) collect(DataType.StepsType.TOTAL.requestBuilder.setLocalTimeFilterWithGroup(stepsRange, day).build(),
            "steps") { it.toDouble() }
        return JSONArray().apply {
            rows.forEach { (d, o) ->
                for (k in listOf("steps", "total_calories_burned_kcal", "active_calories_burned_kcal", "active_time_min", "distance_m"))
                    if (!o.has(k)) o.put(k, JSONObject.NULL)
                put(o.put("date", d.toString()))
            }
        }
    }

    private suspend fun exercise(range: LocalTimeFilter): JSONArray {
        val list = store.readData(DataTypes.EXERCISE.readDataRequestBuilder.setLocalTimeFilter(range).setOrdering(Ordering.ASC).build()).dataList
        return JSONArray().apply {
            list.forEach { p ->
                val sessions = p.getValue(DataType.ExerciseType.SESSIONS).orEmpty()
                put(JSONObject()
                    .put("uid", p.uid)
                    .put("startTime", p.startTime?.toString())
                    .put("endTime", p.endTime?.toString())
                    .put("zoneOffset", p.zoneOffset?.toString())
                    .put("exerciseType", p.getValue(DataType.ExerciseType.EXERCISE_TYPE)?.name ?: sessions.firstOrNull()?.exerciseType?.name)
                    .put("customTitle", p.getValue(DataType.ExerciseType.CUSTOM_TITLE) ?: JSONObject.NULL)
                    .put("duration_min", if (sessions.isEmpty()) JSONObject.NULL else sessions.sumOf { it.duration.seconds } / 60.0)
                    .put("calories_kcal", if (sessions.isEmpty()) JSONObject.NULL else sessions.sumOf { it.calories.toDouble() }))
            }
        }
    }

    private suspend fun water(range: LocalTimeFilter): JSONArray {
        val list = store.readData(DataTypes.WATER_INTAKE.readDataRequestBuilder.setLocalTimeFilter(range).setOrdering(Ordering.ASC).build()).dataList
        return JSONArray().apply {
            list.forEach { p ->
                val ml = p.getValue(DataType.WaterIntakeType.AMOUNT) ?: return@forEach
                put(JSONObject().put("uid", p.uid).put("startTime", p.startTime?.toString())
                    .put("zoneOffset", p.zoneOffset?.toString()).put("amount_ml", ml.toDouble()))
            }
        }
    }

    private suspend fun waterGoal(): Double? {
        val today = LocalDate.now()
        val req = DataType.WaterIntakeGoalType.LAST.requestBuilder.setLocalDateFilter(LocalDateFilter.of(today, today.plusDays(1))).build()
        return store.aggregateData(req).dataList.lastOrNull()?.value?.toDouble()
    }

    private fun nutritionPoint(p: HealthDataPoint): JSONObject = JSONObject()
        .put("uid", p.uid)
        .put("startTime", p.startTime?.toString())
        .put("endTime", p.endTime?.toString())
        .put("updateTime", p.updateTime?.toString())
        .put("zoneOffset", p.zoneOffset?.toString())
        .put("appId", p.dataSource?.appId)
        .put("deviceId", p.dataSource?.deviceId)
        .put("mealType", p.getValue(NutritionType.MEAL_TYPE)?.name)
        .put("title", p.getValue(NutritionType.TITLE))
        .put("calories", p.getValue(NutritionType.CALORIES))
        .put("protein", p.getValue(NutritionType.PROTEIN))
        .put("totalFat", p.getValue(NutritionType.TOTAL_FAT))
        .put("saturatedFat", p.getValue(NutritionType.SATURATED_FAT))
        .put("polyunsaturatedFat", p.getValue(NutritionType.POLYSATURATED_FAT))
        .put("monounsaturatedFat", p.getValue(NutritionType.MONOSATURATED_FAT))
        .put("transFat", p.getValue(NutritionType.TRANS_FAT))
        .put("carbohydrate", p.getValue(NutritionType.CARBOHYDRATE))
        .put("dietaryFiber", p.getValue(NutritionType.DIETARY_FIBER))
        .put("sugar", p.getValue(NutritionType.SUGAR))
        .put("cholesterol", p.getValue(NutritionType.CHOLESTEROL))
        .put("sodium", p.getValue(NutritionType.SODIUM))
        .put("potassium", p.getValue(NutritionType.POTASSIUM))
        .put("vitaminA", p.getValue(NutritionType.VITAMIN_A))
        .put("vitaminC", p.getValue(NutritionType.VITAMIN_C))
        .put("calcium", p.getValue(NutritionType.CALCIUM))
        .put("iron", p.getValue(NutritionType.IRON))
}
