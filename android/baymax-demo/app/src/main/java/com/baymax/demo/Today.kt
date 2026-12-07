package com.baymax.demo

import android.Manifest
import android.app.Activity
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import androidx.work.CoroutineWorker
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.time.LocalDate
import java.time.OffsetDateTime
import java.time.temporal.ChronoUnit
import java.util.concurrent.TimeUnit

/*
 * 오늘 기능(스냅샷·수분 알림·에너지 수지). docs/decisions/2026-12-07-scope-today-features-and-external-food-search.md
 * LLM을 부르지 않는다. 판정과 문장은 Python 엔진(baymax_bridge.today / hydration_check)이 만들고,
 * 화면과 알림 작업자는 같은 결과를 그대로 보여 준다. Kotlin은 숫자를 다시 계산하지 않는다.
 */

data class Checkpoint(val at: String, val ratio: Double, val passed: Boolean)

data class Hydration(
    val available: Boolean,
    val status: String,
    val title: String,
    val message: String,
    val totalMl: Double = 0.0,
    val goalMl: Double = 0.0,
    val progress: Double = 0.0,
    val goalLine: String = "",
    val checkpoints: List<Checkpoint> = emptyList(),
    val quickAddMl: Int = 250,
    val records: List<Pair<String, Double>> = emptyList(),
)

data class Stat(val label: String, val value: String, val unit: String)
data class ExerciseItem(val title: String, val minutes: Int?, val kcal: Double?)

data class EnergyToday(
    val assessable: Boolean,
    val reasons: List<String>,
    val intakeKcal: Double?,
    val burnedKcal: Double?,
    val burnedLabel: String?,
    val balanceLine: String?,
    val foodLine: String?,
    val partialNote: String?,
    val mealsLogged: List<String>,
    val activity: List<Stat>,
    val exercise: List<ExerciseItem>,
)

data class WeekDay(val date: LocalDate, val intakeKcal: Double?, val burnedKcal: Double?, val assessable: Boolean)

data class EnergyWeek(
    val assessable: Boolean,
    val assessableDays: Int,
    val days: List<WeekDay>,
    val summaryLine: String,
    val fatLine: String?,
    val fatLabel: String,
    val caveat: String?,
)

data class TodayData(
    val dateLabel: String,
    val profileLabel: String,
    val hydration: Hydration,
    val energyToday: EnergyToday,
    val energyWeek: EnergyWeek,
    val demo: Boolean,
    /** 앱에서 물을 바로 기록할 수 있는가. 못 하면 버튼이 삼성 헬스 앱을 연다. */
    val canLogWater: Boolean = true,
)

private fun JSONObject.dbl(k: String): Double? = if (isNull(k) || !has(k)) null else optDouble(k)
private fun JSONObject.str(k: String): String? = if (isNull(k) || !has(k)) null else optString(k)
private fun JSONArray?.objs(): List<JSONObject> = this?.let { a -> (0 until a.length()).map { a.getJSONObject(it) } } ?: emptyList()
private fun JSONArray?.strs(): List<String> = this?.let { a -> (0 until a.length()).map { a.getString(it) } } ?: emptyList()

fun parseHydration(h: JSONObject) = Hydration(
    available = h.optBoolean("available"),
    status = h.optString("status"),
    title = h.optString("title"),
    message = h.optString("message"),
    totalMl = h.dbl("total_ml") ?: 0.0,
    goalMl = h.dbl("goal_ml") ?: 0.0,
    progress = h.dbl("progress") ?: 0.0,
    goalLine = h.optString("goal_line"),
    checkpoints = h.optJSONArray("checkpoints").objs().map { Checkpoint(it.getString("at"), it.getDouble("ratio"), it.getBoolean("passed")) },
    quickAddMl = h.optInt("quick_add_ml", 250),
    records = h.optJSONArray("records_today").objs().map { it.getString("time") to it.getDouble("ml") },
)

fun parseToday(j: JSONObject, demo: Boolean): TodayData {
    val e = j.getJSONObject("energy")
    val t = e.getJSONObject("today")
    val w = e.getJSONObject("week")
    return TodayData(
        dateLabel = j.getString("date_label"),
        profileLabel = j.getJSONObject("profile").optString("source_label"),
        hydration = parseHydration(j.getJSONObject("hydration")),
        energyToday = EnergyToday(
            assessable = t.optBoolean("assessable"),
            reasons = t.optJSONArray("reasons").strs(),
            intakeKcal = t.dbl("intake_kcal"),
            burnedKcal = t.dbl("burned_kcal"),
            burnedLabel = t.str("burned_label"),
            balanceLine = t.str("balance_line"),
            foodLine = t.str("food_line"),
            partialNote = t.str("partial_note"),
            mealsLogged = t.optJSONArray("main_meals_logged").strs(),
            activity = t.optJSONArray("activity").objs().map { Stat(it.getString("label"), it.getString("value"), it.getString("unit")) },
            exercise = t.optJSONArray("exercise").objs().map { ExerciseItem(it.getString("title"), if (it.isNull("minutes")) null else it.getInt("minutes"), it.dbl("kcal")) },
        ),
        energyWeek = EnergyWeek(
            assessable = w.optBoolean("assessable"),
            assessableDays = w.optInt("assessable_days"),
            days = w.optJSONArray("days").objs().map {
                WeekDay(LocalDate.parse(it.getString("date")), it.dbl("intake_kcal"), it.dbl("burned_kcal"), it.getBoolean("assessable"))
            },
            summaryLine = w.optString("summary_line"),
            fatLine = w.str("fat_line"),
            fatLabel = w.optString("fat_label"),
            caveat = w.str("caveat"),
        ),
        demo = demo,
    )
}

/**
 * 화면(ViewModel)과 알림 작업자가 같이 쓰는 데이터 준비. 기록 출처·내 정보·오늘 알린 점검은 SharedPreferences에 둔다.
 * 예시 모드: 오늘 날짜 기준 합성 기록(baymax_bridge.make_demo_today). 날짜가 바뀌면 새로 만든다.
 * 실데이터: Samsung Health에서 최근 21일을 v2로 읽는다(수분 7일·에너지 7일 비교에 충분하다).
 */
class TodayRepo(context: Context) {
    private val app = context.applicationContext
    private val pipeline = PythonPipeline(app)
    private val prefs = app.getSharedPreferences("today", Context.MODE_PRIVATE)
    private val work = File(app.filesDir, "work")

    var demo: Boolean
        get() = prefs.getBoolean("demo", true)
        set(v) = prefs.edit().putBoolean("demo", v).apply()

    var profile: Profile
        get() = Profile(prefs.getString("sex", "M") ?: "M", prefs.getInt("age", 30), prefs.getFloat("weight", 70f).toDouble())
        set(p) = prefs.edit().putString("sex", p.sex).putInt("age", p.age).putFloat("weight", p.weightKg.toFloat()).apply()

    fun nowIso(): String = OffsetDateTime.now().truncatedTo(ChronoUnit.SECONDS).toString()

    private fun sentKey() = "sent_${LocalDate.now()}"
    fun sentJson(): String = JSONArray(prefs.getString(sentKey(), "").orEmpty().split(",").filter { it.isNotBlank() }).toString()
    fun markSent(checkpoint: String) {
        val cur = prefs.getString(sentKey(), "").orEmpty()
        prefs.edit().putString(sentKey(), if (cur.isBlank()) checkpoint else "$cur,$checkpoint").apply()
    }

    private fun demoFile() = File(work, "demo_today.json")

    /** 오늘 판정에 쓸 파일. refresh면 Samsung Health를 다시 읽는다. activity가 없으면 권한 창 없이 허용된 것만 읽는다. */
    suspend fun dataFile(activity: Activity?, refresh: Boolean): File {
        if (demo) {
            val f = demoFile()
            val stale = !f.isFile || runCatching { !JSONObject(f.readText()).getString("read_at").startsWith(LocalDate.now().toString()) }.getOrDefault(true)
            if (stale) pipeline.makeDemoToday(f, nowIso())
            return f
        }
        val f = File(work, "today-samsung-health.json")
        if (refresh || !f.isFile) {
            when (HealthReader(app, activity).readAll(21, f)) {
                is HealthReader.Result.NoPermission -> error("Samsung Health 식단 읽기 권한이 필요해요.")
                is HealthReader.Result.Ok -> Unit
            }
        }
        return f
    }

    suspend fun load(activity: Activity?, refresh: Boolean = true): TodayData =
        parseToday(pipeline.today(dataFile(activity, refresh), nowIso(), profile, sentJson()), demo)
            .copy(canLogWater = canLogWater())

    suspend fun canLogWater(): Boolean = demo || HealthReader(app).canWriteWater()

    suspend fun check(): JSONObject = pipeline.hydrationCheck(dataFile(null, refresh = true), nowIso(), profile, sentJson())

    /** 물 한 컵. 실데이터는 Samsung Health에 쓴다(쓰기 권한이 없으면 false). */
    suspend fun addWater(ml: Int): Boolean {
        if (demo) {
            pipeline.addDemoWater(dataFile(null, refresh = false), nowIso(), ml.toDouble())
            return true
        }
        return HealthReader(app).insertWater(ml.toFloat())
    }
}

// ---------- 수분 알림 ----------

object HydrationNotifier {
    const val CHANNEL = "hydration"
    const val NOTIFICATION_ID = 7001
    const val ACTION_ADD = "com.baymax.demo.ADD_WATER"
    private const val WORK = "hydration-check"

    /** 30분마다 점검한다. 알릴지·몇 번 알릴지·밤 시간 금지는 엔진(config/hydration.yaml)이 정한다. */
    fun schedule(context: Context) {
        ensureChannel(context)
        WorkManager.getInstance(context).enqueueUniquePeriodicWork(
            WORK, ExistingPeriodicWorkPolicy.KEEP,
            PeriodicWorkRequestBuilder<HydrationWorker>(30, TimeUnit.MINUTES).build(),
        )
    }

    /** QA용: 지금 한 번 점검. adb shell am start -n com.baymax.demo/.MainActivity --ez hydration_now true */
    fun runNow(context: Context) {
        ensureChannel(context)
        WorkManager.getInstance(context).enqueue(OneTimeWorkRequestBuilder<HydrationWorker>().build())
    }

    private fun ensureChannel(context: Context) {
        val nm = context.getSystemService(NotificationManager::class.java)
        if (nm.getNotificationChannel(CHANNEL) == null) {
            nm.createNotificationChannel(NotificationChannel(CHANNEL, "수분 알림", NotificationManager.IMPORTANCE_DEFAULT).apply {
                description = "하루 목표보다 늦게 마시고 있을 때 알려요"
            })
        }
    }

    fun canPost(context: Context) = Build.VERSION.SDK_INT < 33 ||
        ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED

    /** 올렸으면 true. 알림 권한이 없으면 올리지 않고, 그 점검은 보낸 것으로 치지 않는다. */
    /** 삼성 헬스 앱 실행(물 기록을 앱에서 못 쓸 때). 설치돼 있지 않으면 null. */
    fun samsungHealthIntent(context: Context): Intent? =
        context.packageManager.getLaunchIntentForPackage(SAMSUNG_HEALTH)?.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
    private const val SAMSUNG_HEALTH = "com.sec.android.app.shealth"

    fun post(context: Context, h: Hydration, canLog: Boolean = true): Boolean {
        if (!canPost(context)) return false
        val open = PendingIntent.getActivity(context, 0,
            Intent(context, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        val add = PendingIntent.getBroadcast(context, 1,
            Intent(context, WaterActionReceiver::class.java).setAction(ACTION_ADD),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        val n = NotificationCompat.Builder(context, CHANNEL)
            .setSmallIcon(R.drawable.ic_water_drop)
            .setContentTitle(h.title)
            .setContentText(h.message)
            .setStyle(NotificationCompat.BigTextStyle().bigText(h.message))
            .setContentIntent(open)
            .setAutoCancel(true)
            .apply {
                if (canLog) addAction(0, "${h.quickAddMl}mL 기록", add)
                else samsungHealthIntent(context)?.let { sh ->
                    addAction(0, "삼성 헬스에서 기록", PendingIntent.getActivity(context, 2, sh,
                        PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT))
                }
            }
            .build()
        @Suppress("MissingPermission")
        NotificationManagerCompat.from(context).notify(NOTIFICATION_ID, n)
        return true
    }
}

class HydrationWorker(ctx: Context, params: WorkerParameters) : CoroutineWorker(ctx, params) {
    override suspend fun doWork(): Result {
        val repo = TodayRepo(applicationContext)
        val h = runCatching { repo.check() }.getOrElse { return Result.success() }  // 권한 없음 등: 조용히 넘긴다
        if (h.optBoolean("notify") && HydrationNotifier.post(applicationContext, parseHydration(h), repo.canLogWater())) {
            h.optString("notify_checkpoint").takeIf { it.isNotBlank() }?.let(repo::markSent)
        }
        return Result.success()
    }
}

/** 알림의 "250mL 기록" 버튼. 기록하고 알림을 닫는다. */
class WaterActionReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != HydrationNotifier.ACTION_ADD) return
        val pending = goAsync()
        CoroutineScope(Dispatchers.IO).launch {
            try {
                val repo = TodayRepo(context)
                val ml = runCatching { repo.check().optInt("quick_add_ml", 250) }.getOrDefault(250)
                repo.addWater(ml)
                NotificationManagerCompat.from(context).cancel(HydrationNotifier.NOTIFICATION_ID)
            } finally {
                pending.finish()
            }
        }
    }
}
