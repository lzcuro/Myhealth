package com.baymax.demo

import android.app.Activity
import com.samsung.android.sdk.health.data.HealthDataService
import com.samsung.android.sdk.health.data.data.HealthDataPoint
import com.samsung.android.sdk.health.data.permission.AccessType
import com.samsung.android.sdk.health.data.permission.Permission
import com.samsung.android.sdk.health.data.request.DataType.NutritionType
import com.samsung.android.sdk.health.data.request.DataTypes
import com.samsung.android.sdk.health.data.request.LocalTimeFilter
import com.samsung.android.sdk.health.data.request.Ordering
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.time.LocalDate
import java.time.LocalDateTime

/**
 * Samsung Health Data SDK로 최근 21일 식단을 읽어 ExportWeekActivity와 같은 JSON 형식으로 쓴다.
 * Python의 baymax.etl.samsung_sdk.load_food_records가 이 형식을 읽는다. 식단(NUTRITION)만 읽는다.
 * 결과 파일은 앱 내부 저장소에만 둔다 (기기 밖으로 보내지 않는다).
 */
class HealthReader(private val activity: Activity) {

    sealed class Result {
        data class Ok(val file: File, val count: Int) : Result()
        object NoPermission : Result()
    }

    suspend fun readNutrition(days: Long, dest: File): Result {
        val store = HealthDataService.getStore(activity)
        val permissions = setOf(Permission.of(DataTypes.NUTRITION, AccessType.READ))
        val granted = store.getGrantedPermissions(permissions)
        val allowed = if (granted.containsAll(permissions)) granted else store.requestPermissions(permissions, activity)
        if (!allowed.containsAll(permissions)) return Result.NoPermission

        val end = LocalDateTime.now()
        val start = LocalDate.now().minusDays(days - 1).atStartOfDay()
        val nutrition = store.readData(
            DataTypes.NUTRITION.readDataRequestBuilder
                .setLocalTimeFilter(LocalTimeFilter.of(start, end))
                .setOrdering(Ordering.ASC)
                .build()
        ).dataList
        val root = JSONObject()
            .put("start", start.toString())
            .put("end", end.toString())
            .put("sleep", JSONArray())
            .put("nutrition", JSONArray().apply { nutrition.forEach { put(point(it)) } })
        dest.parentFile?.mkdirs()
        dest.writeText(root.toString())
        return Result.Ok(dest, nutrition.size)
    }

    private fun point(p: HealthDataPoint): JSONObject = JSONObject()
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
