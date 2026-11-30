package com.baymax.demo

import android.app.Activity
import android.app.Application
import android.os.Build
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.format.DateTimeFormatter

/** 서비스 흐름의 다섯 단계. 파이프라인 화면에서 단계마다 상태·시간·중간 산출물을 본다. */
enum class StageId(val title: String, val what: String) {
    DATA("① 데이터 취합", "Samsung Health 또는 시연 시나리오에서 최근 21일 식단"),
    ENGINE("② 분석 엔진", "3주 분석 → 주간 비교 → 추천 재료 → 코칭 입력"),
    LLM("③ LLM 생성", "코칭 초안 JSON"),
    VERIFY("④ 검증 엔진", "파싱 → Grounding(근거 없는 수치 문장 삭제)"),
    USER("⑤ 사용자 화면", "요약·관찰·추천, 실패하면 엔진 판정 문장"),
}

enum class StageStatus { WAITING, RUNNING, DONE, FAILED }

data class Stage(
    val id: StageId,
    val status: StageStatus = StageStatus.WAITING,
    val seconds: Double? = null,
    val summary: String = "",
    val details: List<Pair<String, String>> = emptyList(),
)

data class Demo(val id: String, val label: String)

enum class DataSource(val label: String) { DEMO("시연 시나리오"), SAMSUNG_HEALTH("내 Samsung Health") }

/** 사용자 화면에 그릴 것. 숫자는 엔진 값 또는 Grounding을 통과한 LLM 문장만. */
data class CoachingView(
    val period: String,
    val meta: String,
    val compareAvailable: Boolean,
    val improved: List<String>,
    val worsened: List<String>,
    val stillOut: List<String>,
    val notCompared: List<String>,
    val summary: String? = null,
    val observations: List<Pair<String, String>> = emptyList(),
    val recommendations: List<String> = emptyList(),
    val fallback: List<String> = emptyList(),
    val notice: String? = null,
    val groundingLine: String? = null,
)

data class UiState(
    val source: DataSource = DataSource.DEMO,
    val demoIndex: Int = 0,
    val llmMode: LlmMode = LlmMode.REPLAY,
    val serverUrl: String = "",
    val profile: Profile = Profile(),
    val running: Boolean = false,
    val status: String = "",
    val stages: List<Stage> = StageId.entries.map { Stage(it) },
    val view: CoachingView? = null,
    val rawOutput: String? = null,
)

class CoachingViewModel(app: Application) : AndroidViewModel(app) {

    val isEmulator: Boolean = Build.FINGERPRINT.contains("generic") || Build.HARDWARE.contains("ranchu") ||
        Build.PRODUCT.contains("sdk") || Build.MODEL.contains("Emulator")

    val demos = listOf(
        Demo("trend_032", "섞인 변화: 점수·나트륨 나아짐, 단백질 나빠짐"),
        Demo("trend_002", "3주 동안 계속 나아짐"),
        Demo("trend_009", "나트륨 많던 주 → 기준 안"),
        Demo("trend_012", "카페인 초과일이 생긴 주"),
        Demo("trend_029", "당 비율이 늘어난 주"),
        Demo("trend_037", "저탄수 식단 주 → 라면 주"),
        Demo("trend_036", "도시락 주 → 야근 주"),
        Demo("trend_048", "첫 주 사용자 (비교 없음)"),
    )

    private val pipeline = PythonPipeline(app)
    private val engine = LlmEngine(app)
    private var pythonReady = false
    private var serverLlm: ServerLlm? = null

    private val _state = MutableStateFlow(
        UiState(
            serverUrl = if (isEmulator) "http://10.0.2.2:8765" else "http://127.0.0.1:8765",
            llmMode = if (isEmulator) LlmMode.REPLAY else LlmMode.DEVICE,
            status = modelStatus(),
        )
    )
    val state: StateFlow<UiState> = _state

    fun modelFile(): File = engine.modelFile()

    private fun modelStatus(): String {
        val m = engine.modelFile()
        return if (m.isFile) "모델 파일 확인: ${m.name} (${m.length() / 1_000_000} MB)"
        else "기기 모델 파일 없음 (기기 모드만 필요): ${m.absolutePath}"
    }

    fun setSource(s: DataSource) = _state.update { it.copy(source = s) }
    fun setDemo(i: Int) = _state.update { it.copy(demoIndex = i) }
    fun setLlmMode(m: LlmMode) = _state.update { it.copy(llmMode = m) }
    fun setServerUrl(u: String) {
        serverLlm = null
        _state.update { it.copy(serverUrl = u) }
    }
    fun setProfile(p: Profile) = _state.update { it.copy(profile = p) }

    fun preloadDeviceModel() = launchRun("기기 모델을 올리는 중 (10~30초)") {
        engine.load()
        "기기 모델 준비: ${engine.backendName}, ${"%.1f".format(engine.loadSeconds)}초"
    }

    /** 코칭 버튼. activity는 Samsung Health 권한 창에만 쓴다. */
    fun runCoaching(activity: Activity) {
        val s = _state.value
        if (s.running) return
        val demo = demos[s.demoIndex].takeIf { s.source == DataSource.DEMO }
        if (demo == null && s.llmMode != LlmMode.DEVICE) {
            _state.update { it.copy(status = "실데이터는 기기 LLM으로만 코칭합니다 (기기 밖으로 보내지 않음). LLM을 '기기'로 바꿔 주세요.") }
            return
        }
        _state.update { it.copy(stages = StageId.entries.map { id -> Stage(id) }, view = null, rawOutput = null) }
        launchRun("코칭 시작") { coach(activity, s, demo) }
    }

    private fun launchRun(start: String, block: suspend () -> String) {
        if (_state.value.running) return
        _state.update { it.copy(running = true, status = start) }
        viewModelScope.launch(Dispatchers.IO) {
            val msg = runCatching { block() }.getOrElse { e ->
                _state.update { st ->
                    st.copy(stages = st.stages.map { if (it.status == StageStatus.RUNNING) it.copy(status = StageStatus.FAILED, summary = "${e.javaClass.simpleName}: ${e.message}") else it })
                }
                "오류: ${e.javaClass.simpleName}: ${e.message}"
            }
            _state.update { it.copy(running = false, status = msg) }
        }
    }

    private fun stage(id: StageId, f: (Stage) -> Stage) =
        _state.update { st -> st.copy(stages = st.stages.map { if (it.id == id) f(it) else it }) }

    private inline fun <T> timed(id: StageId, summary: String, block: () -> T): Pair<T, Double> {
        stage(id) { it.copy(status = StageStatus.RUNNING, summary = summary) }
        val t0 = System.nanoTime()
        val r = block()
        return r to (System.nanoTime() - t0) / 1e9
    }

    private fun ticker(id: StageId, label: String): Job = viewModelScope.launch {
        val t0 = System.nanoTime()
        while (isActive) {
            val sec = ((System.nanoTime() - t0) / 1e9).toInt()
            stage(id) { it.copy(summary = "$label… ${sec}초") }
            _state.update { it.copy(status = "$label… ${sec}초") }
            delay(1000)
        }
    }

    private suspend fun coach(activity: Activity, s: UiState, demo: Demo?): String {
        val app = getApplication<Application>()
        // ① 데이터
        val (data, dataSec) = timed(StageId.DATA, "읽는 중") {
            if (demo != null) {
                val f = File(app.filesDir, "work/demo_${demo.id}.json")
                f.parentFile?.mkdirs()
                app.assets.open("demo/${demo.id}.json").use { i -> f.outputStream().use { i.copyTo(it) } }
                Triple(f, "2026-10-27", "시연 ${demo.id}")  // 합성 시나리오의 이번 주는 10/21~10/27
            } else {
                val f = File(app.filesDir, "work/samsung-health-21d.json")
                when (val r = HealthReader(activity).readNutrition(21, f)) {
                    is HealthReader.Result.NoPermission -> error("식단 읽기 권한이 없습니다. Samsung Health에서 허용해 주세요.")
                    is HealthReader.Result.Ok -> Triple(r.file, LocalDate.now().toString(), "내 기록")
                }
            }
        }
        val (file, today, sourceLabel) = data
        val nRecords = runCatching { JSONObject(file.readText()).getJSONArray("nutrition").length() }.getOrDefault(-1)
        stage(StageId.DATA) {
            it.copy(status = StageStatus.DONE, seconds = dataSec, summary = "$sourceLabel · 식단 기록 ${nRecords}건 · 기준일 $today",
                details = listOf("파일" to "${file.name} (${file.length() / 1024} KB, 앱 내부 저장소)"))
        }

        // ② 분석 엔진
        val workDir = File(app.filesDir, "work/run")
        val (prepared, engineSec) = timed(StageId.ENGINE, "Python 엔진 준비·분석 중") {
            if (!pythonReady) {
                pipeline.init(); pythonReady = true
            }
            pipeline.prepare(file, today, s.profile, workDir)
        }
        val eng = prepared.getJSONObject("engine")
        val view0 = engineView(prepared, sourceLabel)
        stage(StageId.ENGINE) {
            it.copy(status = StageStatus.DONE, seconds = engineSec,
                summary = "insight ${eng.getJSONArray("insights").length()}개 · 주간 비교 ${if (eng.getBoolean("trend_available")) "있음" else "없음"} · 추천 재료 ${eng.getJSONArray("actions").length()}개 · 입력 ${prepared.getInt("input_chars")}자",
                details = listOf(
                    "주" to lines(eng.getJSONArray("weeks")),
                    "insight" to lines(eng.getJSONArray("insights")),
                    "주간 비교 highlight" to lines(eng.getJSONArray("highlights")) + "\nfocus: ${eng.optString("focus", "-")}",
                    "추천 재료 (바꿀 끼니·식품)" to lines(eng.getJSONArray("actions")),
                    "지난주와 달라진 식품" to lines(eng.getJSONArray("changes")),
                    "코칭 입력 (user)" to prepared.getString("user"),
                    "시스템 프롬프트 (${prepared.getString("prompt_version")})" to prepared.getString("system"),
                ))
        }
        _state.update { it.copy(view = view0) }

        // ③ LLM
        val llm: CoachLlm = when (s.llmMode) {
            LlmMode.DEVICE -> DeviceLlm(engine)
            LlmMode.SERVER -> serverLlm ?: ServerLlm(s.serverUrl).also { serverLlm = it }
            LlmMode.REPLAY -> ReplayLlm(app)
        }
        stage(StageId.LLM) { it.copy(status = StageStatus.RUNNING, summary = "${s.llmMode.label} 준비 중") }
        llm.ensureReady()
        val tick = ticker(StageId.LLM, "${llm.name} 생성 중")
        val out = try {
            llm.generate(prepared.getString("system"), prepared.getString("user"), demo?.id)
        } finally {
            tick.cancel()
        }
        stage(StageId.LLM) {
            it.copy(status = StageStatus.DONE, seconds = out.seconds,
                summary = "${out.backend} · ${"%.1f".format(out.seconds)}초 · 종료 ${out.finishReason ?: "-"}" +
                    (out.completionTokens?.let { n -> " · ${out.promptTokens ?: "?"}+$n 토큰" } ?: ""),
                details = listOf("모델 원문" to out.text))
        }
        _state.update { it.copy(rawOutput = out.text) }

        // ④ 검증
        val (finished, verifySec) = timed(StageId.VERIFY, "파싱·Grounding 중") { pipeline.finish(workDir, out.text) }
        val g = finished.optJSONObject("grounding")
        stage(StageId.VERIFY) {
            if (!finished.getBoolean("ok")) it.copy(status = StageStatus.FAILED, seconds = verifySec,
                summary = "파싱 실패 → 엔진 판정 문장으로 대체", details = listOf("오류" to finished.optString("error")))
            else it.copy(status = StageStatus.DONE, seconds = verifySec,
                summary = "Grounding ${g?.optString("status")} · 수치 ${g?.optInt("numbers_checked")}개 검사, 근거 없음 ${g?.optInt("numbers_unsupported")} · 삭제 문장 ${g?.optJSONArray("removed")?.length() ?: 0}개" +
                    if (finished.optBoolean("summary_emptied")) " · summary 비어 대체" else "",
                details = listOf("삭제된 문장" to (g?.optJSONArray("removed")?.let { lines(it) }?.ifEmpty { "없음" } ?: "없음")))
        }

        // ⑤ 사용자 화면
        val view = coachingView(view0, finished)
        _state.update { it.copy(view = view) }
        stage(StageId.USER) {
            it.copy(status = StageStatus.DONE, seconds = 0.0,
                summary = when {
                    view.summary != null -> "LLM 코칭 표시 (관찰 ${view.observations.size}, 추천 ${view.recommendations.size})"
                    else -> "엔진 판정 문장으로 대체 표시"
                })
        }
        saveRunLog(sourceLabel, today, s, prepared, out, finished, engineSec)
        return "완료: 엔진 ${"%.1f".format(engineSec)}초 · LLM ${"%.1f".format(out.seconds)}초 (${out.backend})"
    }

    private fun lines(a: JSONArray): String = (0 until a.length()).joinToString("\n") { a.getString(it) }

    private fun strings(a: JSONArray?): List<String> = a?.let { (0 until it.length()).map(it::getString) } ?: emptyList()

    private fun engineView(p: JSONObject, source: String): CoachingView {
        val period = p.getJSONObject("period")
        val cards = p.getJSONObject("cards")
        return CoachingView(
            period = "${period.getString("start_date")} ~ ${period.getString("end_date")}",
            meta = "$source · 기록 ${p.getInt("record_count")}건 · 두 끼 이상 기록한 날 ${p.getInt("eligible_days")}일" +
                (if (p.isNull("score")) "" else " · 식단 점수 ${p.get("score")}점"),
            compareAvailable = cards.getBoolean("available"),
            improved = strings(cards.optJSONArray("improved")),
            worsened = strings(cards.optJSONArray("worsened")),
            stillOut = strings(cards.optJSONArray("still_out")),
            notCompared = strings(cards.optJSONArray("not_compared")),
        )
    }

    private fun coachingView(base: CoachingView, f: JSONObject): CoachingView {
        val fallback = strings(f.optJSONObject("fallback")?.optJSONArray("lines"))
        if (!f.getBoolean("ok")) return base.copy(notice = "모델 출력을 읽지 못해 앱 판정만 보여 드립니다.", fallback = fallback)
        val d = f.getJSONObject("draft")
        val obs = d.optJSONArray("observations") ?: JSONArray()
        val recs = d.optJSONArray("recommendations") ?: JSONArray()
        val removed = f.getJSONObject("grounding").getJSONArray("removed").length()
        return base.copy(
            summary = d.optString("summary").ifBlank { null },
            observations = (0 until obs.length()).map { obs.getJSONObject(it).let { o -> o.optString("title") to o.optString("claim") } },
            recommendations = (0 until recs.length()).map { recs.getJSONObject(it).optString("action") },
            fallback = if (d.optString("summary").isBlank()) fallback else emptyList(),
            notice = if (d.optString("summary").isBlank()) "요약 문장이 근거 검사에서 지워져 앱 판정을 함께 보여 드립니다." else null,
            groundingLine = if (removed == 0) "모든 수치가 앱 계산값과 맞습니다." else "근거 없는 수치가 있는 문장 ${removed}개를 지웠습니다.",
        )
    }

    private fun saveRunLog(source: String, today: String, s: UiState, prepared: JSONObject, out: LlmOutput,
                           finished: JSONObject, engineSec: Double) {
        val stamp = LocalDateTime.now().format(DateTimeFormatter.ofPattern("yyyyMMdd_HHmmss"))
        val log = JSONObject()
            .put("source", source).put("today", today).put("llm_mode", s.llmMode.name).put("backend", out.backend)
            .put("load_s", engine.loadSeconds).put("engine_s", engineSec).put("generate_s", out.seconds)
            .put("finish_reason", out.finishReason)
            .put("prepared", prepared).put("output_text", out.text).put("finished", finished)
        File(getApplication<Application>().filesDir, "runs").apply { mkdirs() }.resolve("$stamp.json").writeText(log.toString(2))
    }

    override fun onCleared() {
        engine.close()
        super.onCleared()
    }
}
