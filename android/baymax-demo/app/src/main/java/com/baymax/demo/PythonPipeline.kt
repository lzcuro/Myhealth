package com.baymax.demo

import android.content.Context
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import org.json.JSONArray
import org.json.JSONObject
import java.io.File

/**
 * Baymax Python 파이프라인(저장소 src/baymax, Chaquopy) 호출. app/src/main/python/baymax_bridge.py 참고.
 * 분석·주간 비교·프롬프트 조립·파싱·Grounding은 모두 PC 평가와 같은 Python 코드가 한다.
 */
class PythonPipeline(private val context: Context) {

    private val root = File(context.filesDir, "baymax_root")
    private val bridge by lazy {
        if (!Python.isStarted()) Python.start(AndroidPlatform(context))
        Python.getInstance().getModule("baymax_bridge")
    }

    /** 처음 한 번만 init(). 화면과 알림 작업자가 같은 프로세스에서 같은 Python 상태를 쓴다(인스턴스가 여럿이어도 한 번). */
    fun ensureInit() = synchronized(Companion) {
        if (!ready) {
            init(); ready = true
        }
    }

    companion object {
        @Volatile private var ready = false
    }

    /** assets/baymax_root(config/, data/catalog/)를 앱 저장소에 풀고 Python에 위치를 알려 준다. */
    fun init(): JSONObject {
        // 앱이 바뀌었을 때만 다시 푼다(전에는 열 때마다 지우고 다시 풀었다)
        val stamp = File(root, ".apk_stamp")
        val apk = context.packageManager.getPackageInfo(context.packageName, 0).lastUpdateTime.toString()
        if (!stamp.isFile || stamp.readText() != apk) {
            root.deleteRecursively()
            copyAssetDir("baymax_root", root)
            stamp.writeText(apk)
        }
        return JSONObject(bridge.callAttr("init", root.absolutePath).toString())
    }

    fun prepare(sdkJson: File, todayIso: String, profile: Profile, workDir: File): JSONObject =
        JSONObject(
            bridge.callAttr(
                "prepare", root.absolutePath, sdkJson.absolutePath, todayIso,
                profile.sex, profile.age, profile.weightKg, workDir.absolutePath
            ).toString()
        )

    /** 사용자 앱의 기록 달력과 고를 수 있는 주. 값은 모두 Python(엔진 설정)이 정한다. */
    fun calendar(sdkJson: File, todayIso: String, weeks: Int): JSONObject {
        ensureInit()
        return JSONObject(bridge.callAttr("calendar", root.absolutePath, sdkJson.absolutePath, todayIso, weeks).toString())
    }

    /** attempt: 몇 번째 생성의 출력인가(1부터). 다시 생성할 실패면 결과에 "retry"가 붙는다. */
    fun finish(workDir: File, outputText: String, attempt: Int = 1): JSONObject =
        JSONObject(bridge.callAttr("finish", workDir.absolutePath, outputText, attempt).toString())

    /** 코칭 시스템 프롬프트(prepare()의 "system"과 같다). 모델을 올린 뒤 미리 처리해 둘 때 쓴다. */
    fun coachingSystem(): String {
        ensureInit()
        return bridge.callAttr("coaching_system").toString()
    }

    /** 다시 생성할 때의 코칭 입력: 원래 입력 + 실패 피드백. */
    fun retryUser(user: String, feedback: String): String =
        bridge.callAttr("retry_user", user, feedback).toString()

    /** 오늘 화면: 수분·에너지 수지·프로필 출처. 문장은 엔진이 완성한다. */
    fun today(sdkJson: File, nowIso: String, profile: Profile, sentJson: String): JSONObject {
        ensureInit()
        return JSONObject(bridge.callAttr("today", root.absolutePath, sdkJson.absolutePath, nowIso,
            profile.sex, profile.age, profile.weightKg, sentJson).toString())
    }

    /** 알림 작업자: 수분 판정만. */
    fun hydrationCheck(sdkJson: File, nowIso: String, profile: Profile, sentJson: String): JSONObject {
        ensureInit()
        return JSONObject(bridge.callAttr("hydration_check", root.absolutePath, sdkJson.absolutePath, nowIso,
            profile.sex, profile.age, profile.weightKg, sentJson).toString())
    }

    /** 예시 모드: 오늘 날짜 기준 합성 기록을 만든다. */
    fun makeDemoToday(dest: File, nowIso: String) {
        ensureInit()
        bridge.callAttr("make_demo_today", dest.absolutePath, nowIso)
    }

    /** 예시 모드: 물 기록 추가(실데이터는 HealthReader.insertWater). */
    fun addDemoWater(sdkJson: File, nowIso: String, ml: Double) {
        ensureInit()
        bridge.callAttr("add_water", sdkJson.absolutePath, nowIso, ml)
    }

    // ---------- 메뉴 추천 (docs/decisions/2026-12-08-menu-recommendation-search.md) ----------

    /** 이번 끼니 취향 질문과 자주 고른 답(기본값). history: 기기에 저장한 지난 답 [{q, a, at}]. */
    fun menuQuestions(nowIso: String, history: JSONArray): JSONObject {
        ensureInit()
        return JSONObject(bridge.callAttr("menu_questions", root.absolutePath, nowIso, history.toString()).toString())
    }

    /** 이번 끼니의 참조 여유, 규칙·취향 검색어, LLM 검색어 제안 프롬프트. answers: {질문 id: 선택지 id}. */
    fun menuContext(sdkJson: File, nowIso: String, profile: Profile, answers: Map<String, String> = emptyMap()): JSONObject {
        ensureInit()
        return JSONObject(bridge.callAttr("menu_context", root.absolutePath, sdkJson.absolutePath, nowIso,
            profile.sex, profile.age, profile.weightKg, JSONObject(answers).toString()).toString())
    }

    /** LLM 출력 → 규칙에 맞는 검색어만({queries, dropped}). */
    fun menuParseQueries(context: JSONObject, outputText: String): JSONObject =
        JSONObject(bridge.callAttr("menu_parse_queries", context.toString(), outputText).toString())

    /** DB 후보 → 점수 → 상위 메뉴와 LLM 설명 프롬프트. */
    fun menuRank(context: JSONObject, candidates: JSONArray, sdkJson: File, nowIso: String, profile: Profile): JSONObject {
        ensureInit()
        return JSONObject(bridge.callAttr("menu_rank", root.absolutePath, context.toString(), candidates.toString(),
            sdkJson.absolutePath, nowIso, profile.sex, profile.age, profile.weightKg).toString())
    }

    /** LLM 설명에서 숫자·진단 문장을 지운다({text, removed}). */
    fun menuCheckExplanation(outputText: String): JSONObject =
        JSONObject(bridge.callAttr("menu_check_explanation", outputText).toString())

    private fun copyAssetDir(path: String, dest: File) {
        val children = context.assets.list(path) ?: emptyArray()
        if (children.isEmpty()) {
            dest.parentFile?.mkdirs()
            context.assets.open(path).use { input -> dest.outputStream().use { input.copyTo(it) } }
            return
        }
        dest.mkdirs()
        children.forEach { copyAssetDir("$path/$it", File(dest, it)) }
    }
}

/** 프로필. 시연에서는 화면에서 고친다. 합성 시나리오는 M·30세·70kg로 만들었다. */
data class Profile(val sex: String = "M", val age: Int = 30, val weightKg: Double = 70.0)
