package com.baymax.demo

import android.app.Activity
import android.app.Application
import android.os.Build
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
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

/** 재생성 이유(baymax.agent.retry) → 화면 문구 */
private val RETRY_LABEL = mapOf("parse_failed" to "파싱 실패", "grounding_emptied" to "근거 검사로 요약·관찰이 비어")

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
    /** 엔진 값 차트 카드(baymax.visuals). LLM과 무관해 분석이 끝나면 바로 보인다. */
    val visuals: List<VisualCard> = emptyList(),
)

/** 사용자 앱 달력. 하루의 기록 원문(끼니, 식품명, 기록된 열량). */
data class FoodItem(val meal: String, val name: String, val kcal: Double?)
data class DayRecord(val date: LocalDate, val mainMeals: List<String>, val eligible: Boolean, val items: List<FoodItem>)

/** 분석할 수 있는 7일 창. 엔진 기간과 같다(end가 분석 기준일). 숫자는 모두 Python이 센 값이다. */
data class WeekOption(
    val start: LocalDate, val end: LocalDate, val daysWithRecords: Int,
    val eligibleDays: Int, val requiredEligibleDays: Int, val scorable: Boolean,
)

data class CalendarData(val today: LocalDate, val days: Map<LocalDate, DayRecord>, val weeks: List<WeekOption>, val loadedAt: Long)

/** 사용자 화면의 진행 표시 단계. 파이프라인 탭의 StageId보다 사용자 말로 쓴다. */
enum class LiveStep(val title: String) {
    COLLECT("식단 기록 모으기"),
    ANALYZE("한 주 식단 분석"),
    WRITE("코칭 쓰기"),
    CHECK("수치 확인"),
}

/**
 * 진행 중인 단계와 그 안의 세부 상황. detail은 원문을 보여 주지 않고 지금 어느 부분을 쓰는지만 말한다
 * (검증 전 문장에는 근거 없는 수치가 있을 수 있다. AGENTS.md 규칙 5).
 */
data class Live(val step: LiveStep, val detail: String, val startedAtMs: Long, val rewriting: Boolean = false)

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
    val live: Live? = null,
    // 사용자 앱
    val calendar: CalendarData? = null,
    val calendarLoading: Boolean = false,
    val calendarError: String? = null,
    val weekIndex: Int = 0,
    // 헬스케어 상담(HealthChat). 코칭과 같은 엔진을 쓰므로 chatBusy와 running은 동시에 켜지지 않는다
    val chat: List<HealthChat.Msg> = emptyList(),
    val chatBusy: Boolean = false,
    val chatStartedAtMs: Long = 0L,
    // 오늘(수분·에너지 수지). LLM과 무관해 코칭·상담 중에도 쓴다
    val today: TodayData? = null,
    val todayLoading: Boolean = false,
    val todayError: String? = null,
    val todayNotice: String? = null,
    val waterAdding: Boolean = false,
    // 메뉴 추천(검색 + 기기 LLM). 진행 중에는 코칭·상담과 같은 LLM을 쓰므로 llmBusy에 넣는다
    val menu: MenuState? = null,
) {
    /** 기기 LLM이 코칭이나 상담 답을 만드는 중. 이때는 새 LLM 입력(코칭 버튼, 상담 보내기)을 막는다. */
    val llmBusy get() = running || chatBusy || menu?.running == true
}

/** 생성 중인 JSON 원문에서 지금 쓰는 부분. 키 등장 횟수만 센다(내용은 읽지 않는다). */
internal fun writingDetail(partial: String): String {
    fun count(key: String) = Regex("\"$key\"\\s*:").findAll(partial).count()
    val recs = count("action")
    val claims = count("claim")
    return when {
        count("chart_refs") > 0 -> "마무리하고 있어요"
        recs > 0 -> "해 볼 것 ${recs}번째를 쓰고 있어요"
        count("recommendations") > 0 -> "이번 주에 해 볼 것을 고르고 있어요"
        claims > 0 -> "살펴본 점 ${claims}번째를 쓰고 있어요"
        count("observations") > 0 -> "살펴볼 점을 고르고 있어요"
        count("summary") > 0 -> "한 주 요약을 쓰고 있어요"
        else -> "분석 결과를 읽고 있어요"
    }
}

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
    private val todayRepo = TodayRepo(app)
    private val engine = LlmEngine(app)
    private var serverLlm: ServerLlm? = null

    private val _state = MutableStateFlow(
        UiState(
            serverUrl = if (isEmulator) "http://10.0.2.2:8765" else "http://127.0.0.1:8765",
            llmMode = if (isEmulator) LlmMode.REPLAY else LlmMode.DEVICE,
            status = modelStatus(),
            profile = todayRepo.profile,  // 알림 작업자와 같은 값(SharedPreferences)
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
    fun setProfile(p: Profile) {
        todayRepo.profile = p
        _state.update { it.copy(profile = p) }
    }

    /** 이미 다른 백엔드로 올라가 있으면 내리고 다시 올린다. GPU는 출력이 깨져 비교용이다(LlmEngine.load). */
    fun preloadDeviceModel(preferGpu: Boolean = true) = launchRun("기기 모델을 올리는 중 (10~30초)") {
        engine.configure(LlmEngine.DEFAULT.copy(gpu = preferGpu))
        engine.load()
        val warm = warmCoachingPrefix()
        "기기 모델 준비: ${engine.backendName}, ${"%.1f".format(engine.loadSeconds)}초" +
            (warm?.let { " · 시스템 프롬프트 미리 처리 ${"%.1f".format(it)}초" } ?: "")
    }

    /** 직전 시스템 프롬프트 미리 처리에 걸린 초(실행 기록용). 이미 돼 있었으면 0.0, 하지 않았으면 null */
    @Volatile private var lastWarmPrefillSeconds: Double? = null

    /**
     * 모델을 올린 뒤 코칭 시스템 프롬프트를 미리 처리해 둔다(접두 캐시, docs/decisions/2026-12-08-llm-prefix-cache.md).
     * 코칭을 누르면 사용자 데이터 부분만 처리한다. 다른 생성 중이거나 실패하면 건너뛴다(코칭 때 처리된다).
     */
    private fun warmCoachingPrefix(): Double? =
        runCatching { engine.prefill(pipeline.coachingSystem()) }.getOrNull().also { lastWarmPrefillSeconds = it }

    /**
     * 시연 시나리오 전부를 기기 LLM으로 차례로 돌린다(기기 측정용). adb로만 켠다:
     *   adb shell am start -n com.baymax.demo/.MainActivity --ez batch_demos true
     * 실행 기록은 files/runs/에 시나리오마다 남는다(demo_id, analysis 포함). 실패한 시나리오는 건너뛰고 다음으로 간다.
     */
    fun runDemoBatch(activity: Activity) {
        if (_state.value.running) return
        launchRun("시연 ${demos.size}건 일괄 실행") {
            val results = demos.mapIndexed { i, demo ->
                _state.update {
                    it.copy(source = DataSource.DEMO, demoIndex = i, llmMode = LlmMode.DEVICE,
                        stages = StageId.entries.map { id -> Stage(id) }, view = null, rawOutput = null)
                }
                val r = runCatching { coach(activity, _state.value, demo) }.getOrElse { e -> "오류: ${e.message}" }
                "${demo.id}: $r"
            }
            "일괄 실행 끝 (${demos.size}건): " + results.joinToString(" / ")
        }
    }

    /** 사용자 앱이 쓰는 데이터 파일. 달력을 읽을 때 한 번 읽고, 코칭은 같은 파일로 한다(Samsung Health를 두 번 읽지 않는다). */
    private var userDataFile: File? = null

    /**
     * 사용자 앱: 기록 달력을 읽는다. Samsung Health는 최근 10주(8주 달력 + 맨 앞 주의 비교용 2주)를 읽는다.
     * 시연 데이터는 합성 시나리오 3주(기준일 2026-10-27)다.
     */
    fun loadCalendar(activity: Activity) {
        if (_state.value.calendarLoading) return
        val s = _state.value
        _state.update { it.copy(calendarLoading = true, calendarError = null) }
        viewModelScope.launch(Dispatchers.IO) {
            val app = getApplication<Application>()
            val r = runCatching {
                val (file, today) = if (s.source == DataSource.DEMO) {
                    val demo = demos[s.demoIndex]
                    val f = File(app.filesDir, "work/demo_${demo.id}.json")
                    f.parentFile?.mkdirs()
                    app.assets.open("demo/${demo.id}.json").use { i -> f.outputStream().use { i.copyTo(it) } }
                    f to "2026-10-27"
                } else {
                    val f = File(app.filesDir, "work/samsung-health-user.json")
                    when (val h = HealthReader(activity, activity).readAll(70, f)) {
                        is HealthReader.Result.NoPermission -> error("Samsung Health 식단 읽기 권한이 필요해요.")
                        is HealthReader.Result.Ok -> h.file to LocalDate.now().toString()
                    }
                }
                userDataFile = file
                val weeks = if (s.source == DataSource.DEMO) 3 else 8
                parseCalendar(pipeline.calendar(file, today, weeks))
            }
            _state.update {
                r.fold(
                    { c -> it.copy(calendar = c, calendarLoading = false, weekIndex = c.weeks.indexOfFirst { w -> w.daysWithRecords > 0 }.coerceAtLeast(0)) },
                    { e -> it.copy(calendarLoading = false, calendarError = e.message ?: e.javaClass.simpleName) },
                )
            }
        }
    }

    private fun parseCalendar(j: JSONObject): CalendarData {
        val days = j.getJSONObject("days")
        val map = days.keys().asSequence().associate { k ->
            val d = days.getJSONObject(k)
            val items = d.getJSONArray("items")
            LocalDate.parse(k) to DayRecord(
                LocalDate.parse(k), strings(d.optJSONArray("main_meals")), d.optBoolean("eligible"),
                (0 until items.length()).map { i ->
                    items.getJSONObject(i).let { x -> FoodItem(x.optString("meal"), x.optString("name"), if (x.isNull("kcal")) null else x.optDouble("kcal")) }
                },
            )
        }
        val ws = j.getJSONArray("weeks")
        val weeks = (0 until ws.length()).map { i ->
            ws.getJSONObject(i).let { w ->
                WeekOption(LocalDate.parse(w.getString("start")), LocalDate.parse(w.getString("end")), w.getInt("days_with_records"),
                    w.getInt("eligible_days"), w.getInt("required_eligible_days"), w.getBoolean("scorable"))
            }
        }
        return CalendarData(LocalDate.parse(j.getString("today")), map, weeks, System.currentTimeMillis())
    }

    fun setUserSource(s: DataSource) {
        userDataFile = null
        todayRepo.demo = s == DataSource.DEMO
        // 기록 출처가 바뀌면 상담 기록도 지운다(예시 기록과 내 기록의 대화가 섞이지 않게)
        _state.update { it.copy(source = s, calendar = null, calendarError = null, view = null, weekIndex = 0, chat = emptyList(),
            today = null, todayError = null, todayNotice = null, menu = null) }
    }

    // ---------- 오늘 ----------

    /** 오늘 화면. refresh면 Samsung Health를 다시 읽는다(예시 모드는 오늘 날짜 합성 기록). */
    fun loadToday(activity: Activity?, refresh: Boolean = true) {
        if (_state.value.todayLoading) return
        _state.update { it.copy(todayLoading = true, todayError = null) }
        viewModelScope.launch(Dispatchers.IO) {
            val r = runCatching { todayRepo.load(activity, refresh) }
            _state.update {
                r.fold({ t -> it.copy(today = t, todayLoading = false) },
                    { e -> it.copy(todayLoading = false, todayError = e.message ?: e.javaClass.simpleName) })
            }
        }
    }

    /** 물 한 컵 기록 → 다시 판정. */
    fun addWater(activity: Activity?) {
        val ml = _state.value.today?.hydration?.quickAddMl ?: return
        if (_state.value.waterAdding) return
        _state.update { it.copy(waterAdding = true, todayNotice = null) }
        viewModelScope.launch(Dispatchers.IO) {
            val ok = runCatching { todayRepo.addWater(ml) }.getOrDefault(false)
            val r = runCatching { todayRepo.load(activity, refresh = !todayRepo.demo) }
            _state.update {
                it.copy(waterAdding = false, today = r.getOrNull() ?: it.today,
                    todayNotice = if (ok) null else "삼성 헬스에 기록하지 못했어요. 삼성 헬스에서 수분 쓰기를 허용해 주세요.")
            }
        }
    }

    fun selectWeek(i: Int) = _state.update { it.copy(weekIndex = i) }

    /** 사용자 앱: 고른 주로 코칭. 기기에서는 기기 LLM(CPU)만, 에뮬레이터에서는 재생만 쓴다. */
    fun runUserCoaching(activity: Activity) {
        val s = _state.value
        val cal = s.calendar ?: return
        if (s.llmBusy) return  // 상담 답을 만드는 중이면 코칭을 시작하지 않는다
        val week = cal.weeks.getOrNull(s.weekIndex) ?: return
        val mode = if (isEmulator) LlmMode.REPLAY else LlmMode.DEVICE
        val demo = demos[s.demoIndex].takeIf { s.source == DataSource.DEMO }
        val st = s.copy(llmMode = mode)
        _state.update { it.copy(llmMode = mode, stages = StageId.entries.map { id -> Stage(id) }, view = null, rawOutput = null) }
        launchRun("코칭 시작") { coach(activity, st, demo, week.end.toString()) }
    }

    /** 사용자 앱: 앱을 열면 모델을 미리 올려 둔다(GPU 약 17초, 코칭을 누르기 전에 끝난다). 실패해도 코칭 때 다시 올린다. */
    fun warmUpDeviceModel() {
        if (isEmulator || engine.isLoaded || !engine.modelFile().isFile) return
        viewModelScope.launch(Dispatchers.IO) { runCatching { engine.load(); warmCoachingPrefix() } }
    }

    /**
     * 추론 가속 실험(관리자 앱, adb로만): 엔진 옵션을 바꿔 trend_032를 한 번 돌린다. 실행 기록에 옵션·첫 글자 시간이 남는다.
     *   adb shell am start -n com.baymax.demo/.MainActivity --ez bench true --ez gpu false --ei threads 8 --es act f32 --es spec on
     * 접두 캐시: --ez prefix false면 끈다(이전 방식). 켜면 모델을 올린 뒤 시스템 프롬프트를 먼저 처리하고 코칭한다.
     * --ei repeat 2: 같은 시나리오를 연달아 돌린다. 두 번째는 입력 전체가 앞의 처리와 같아 재생성의 최대 이득을 본다.
     */
    fun runBench(activity: Activity, o: LlmEngine.Options, repeat: Int = 1) {
        if (_state.value.running) return
        engine.configure(o)
        _state.update {
            it.copy(source = DataSource.DEMO, demoIndex = 0, llmMode = LlmMode.DEVICE,
                stages = StageId.entries.map { id -> Stage(id) }, view = null, rawOutput = null)
        }
        launchRun("가속 실험: ${o.label()}") {
            engine.load()
            warmCoachingPrefix()
            (1..repeat.coerceIn(1, 5)).map { coach(activity, _state.value, demos[0]) }.last()
        }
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
            _state.update { it.copy(running = false, status = msg, live = null) }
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

    private fun live(step: LiveStep, detail: String, rewriting: Boolean = false) =
        _state.update { it.copy(live = Live(step, detail, System.currentTimeMillis(), rewriting)) }

    /** 스트리밍 원문으로 진행 문구만 바꾼다. 같은 문구면 상태를 건드리지 않는다. */
    private fun onPartial(partial: String) {
        val d = writingDetail(partial)
        _state.update { st -> st.live?.takeIf { it.detail != d }?.let { st.copy(live = it.copy(detail = d)) } ?: st }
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

    private suspend fun coach(activity: Activity, s: UiState, demo: Demo?, weekEnd: String? = null): String {
        val app = getApplication<Application>()
        // ① 데이터
        live(LiveStep.COLLECT, if (demo != null) "시연 기록을 불러오고 있어요" else "Samsung Health에서 식단 기록을 읽고 있어요")
        val cached = userDataFile?.takeIf { weekEnd != null && it.isFile }
        val (data, dataSec) = timed(StageId.DATA, "읽는 중") {
            if (cached != null) {
                // 사용자 앱: 달력을 그릴 때 읽은 파일. 기준일은 고른 주의 마지막 날
                Triple(cached, weekEnd!!, if (demo != null) "예시 기록" else "내 기록")
            } else if (demo != null) {
                val f = File(app.filesDir, "work/demo_${demo.id}.json")
                f.parentFile?.mkdirs()
                app.assets.open("demo/${demo.id}.json").use { i -> f.outputStream().use { i.copyTo(it) } }
                Triple(f, "2026-10-27", "시연 ${demo.id}")  // 합성 시나리오의 이번 주는 10/21~10/27
            } else {
                val f = File(app.filesDir, "work/samsung-health-21d.json")
                when (val r = HealthReader(activity, activity).readNutrition(21, f)) {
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
        live(LiveStep.ANALYZE, "영양소와 지난주 변화를 계산하고 있어요")
        val (prepared, engineSec) = timed(StageId.ENGINE, "Python 엔진 준비·분석 중") {
            pipeline.ensureInit()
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
        live(LiveStep.WRITE, if (llm is DeviceLlm && !engine.isLoaded) "코칭 모델을 준비하고 있어요" else "분석 결과를 읽고 있어요")
        val out = try {
            llm.ensureReady()
            live(LiveStep.WRITE, "분석 결과를 읽고 있어요")
            val tick = ticker(StageId.LLM, "${llm.name} 생성 중")
            try {
                llm.generate(prepared.getString("system"), prepared.getString("user"), demo?.id, ::onPartial)
            } finally {
                tick.cancel()
            }
        } catch (e: Exception) {
            // LLM 단계 실패(모델 파일 없음, 서버 응답 없음 등): 사용자 화면은 엔진 판정 문장으로 대체한다.
            // finish()에 빈 출력을 주면 파싱 실패 경로로 fallback만 돌려준다
            stage(StageId.LLM) { it.copy(status = StageStatus.FAILED, summary = "${e.javaClass.simpleName}: ${e.message}") }
            val fb = pipeline.finish(workDir, "")
            stage(StageId.VERIFY) { it.copy(summary = "LLM 출력이 없어 건너뜀") }
            _state.update {
                it.copy(view = view0.copy(notice = "코칭 문장을 만들지 못해 앱 판정만 보여 드립니다.",
                    fallback = strings(fb.optJSONObject("fallback")?.optJSONArray("lines"))))
            }
            stage(StageId.USER) { it.copy(status = StageStatus.DONE, seconds = 0.0, summary = "엔진 판정 문장으로 대체 표시 (LLM 실패)") }
            return "LLM 실패 → 앱 판정으로 대체: ${e.message}"
        }
        stage(StageId.LLM) {
            it.copy(status = StageStatus.DONE, seconds = out.seconds,
                summary = "${out.backend} · ${"%.1f".format(out.seconds)}초 · 종료 ${out.finishReason ?: "-"}" +
                    (out.completionTokens?.let { n -> " · ${out.promptTokens ?: "?"}+$n 토큰" } ?: ""),
                details = listOf("모델 원문" to out.text))
        }
        _state.update { it.copy(rawOutput = out.text) }

        // ④ 검증. 파싱 실패나 Grounding으로 요약·관찰이 비면 실패 정보를 입력에 붙여 한 번 다시 생성한다
        // (docs/decisions/2026-11-30-coaching-retry-with-feedback.md)
        live(LiveStep.CHECK, "코칭 속 수치를 기록과 맞춰 보고 있어요")
        val (first, verifySec) = timed(StageId.VERIFY, "파싱·Grounding 중") { pipeline.finish(workDir, out.text) }
        var finished = first
        var finalOut = out
        val attempts = mutableListOf(attemptLog(1, out, first, null))
        first.optJSONObject("retry")?.let { r ->
            val reason = r.getString("reason")
            val label = RETRY_LABEL[reason] ?: reason
            stage(StageId.VERIFY) {
                it.copy(status = StageStatus.RUNNING, seconds = verifySec, summary = "$label → 실패 정보를 넣어 다시 생성",
                    details = verifyDetails(first))
            }
            // 기다리는 동안 사용자 화면에는 앱 판정을 먼저 보여 준다
            _state.update { it.copy(view = coachingView(view0, first).copy(notice = "코칭 문장을 다시 만드는 중입니다. 그동안 앱 판정을 보여 드립니다.")) }
            live(LiveStep.WRITE, if (reason == "parse_failed") "문장을 다시 다듬고 있어요" else "기록과 맞지 않는 수치를 고쳐 쓰고 있어요", rewriting = true)
            val user2 = pipeline.retryUser(prepared.getString("user"), r.getString("feedback"))
            val out2 = runCatching {
                val tick = ticker(StageId.LLM, "${llm.name} 다시 생성 중 ($label)")
                try {
                    llm.generate(prepared.getString("system"), user2, demo?.id) { p ->
                        // 재생성 중에는 "고쳐 쓰는 중"이 핵심 메시지라 세부 문구는 앞에 덧붙이기만 한다
                        _state.update { st -> st.live?.let { st.copy(live = it.copy(detail = "고쳐 쓰는 중 · " + writingDetail(p))) } ?: st }
                    }
                } finally {
                    tick.cancel()
                }
            }.getOrElse { e ->
                attempts += JSONObject().put("attempt", 2).put("reason", reason).put("error", "${e.javaClass.simpleName}: ${e.message}")
                null
            }
            if (out2 != null) {
                live(LiveStep.CHECK, "고쳐 쓴 코칭의 수치를 다시 맞춰 보고 있어요", rewriting = true)
                val second = pipeline.finish(workDir, out2.text, attempt = 2)
                attempts += attemptLog(2, out2, second, reason).put("user_feedback", r.getString("feedback"))
                // 두 번째가 더 나쁘면(첫 번째는 읽혔는데 두 번째는 못 읽음) 첫 번째를 쓴다
                if (second.getBoolean("ok") || !first.getBoolean("ok")) {
                    finished = second
                    finalOut = out2
                }
            }
            stage(StageId.LLM) {
                it.copy(status = StageStatus.DONE, seconds = out.seconds + (out2?.seconds ?: 0.0),
                    summary = "${out.backend} · 1차 ${"%.1f".format(out.seconds)}초 + 재생성 " +
                        (out2?.let { o -> "${"%.1f".format(o.seconds)}초" } ?: "실패"),
                    details = listOfNotNull("모델 원문 (1차)" to out.text, out2?.let { o -> "모델 원문 (재생성)" to o.text },
                        "재생성 입력에 붙인 피드백" to r.getString("feedback")))
            }
            _state.update { it.copy(rawOutput = finalOut.text) }
        }
        val g = finished.optJSONObject("grounding")
        val retried = attempts.size > 1
        val retryNote = if (!retried) "" else if (finished === first) " · 재생성 결과가 더 나빠 1차 사용" else " · 재생성 결과 사용"
        stage(StageId.VERIFY) {
            if (!finished.getBoolean("ok")) it.copy(status = StageStatus.FAILED, seconds = verifySec,
                summary = "파싱 실패 → 엔진 판정 문장으로 대체$retryNote", details = verifyDetails(finished))
            else it.copy(status = StageStatus.DONE, seconds = verifySec,
                summary = "Grounding ${g?.optString("status")} · 수치 ${g?.optInt("numbers_checked")}개 검사, 근거 없음 ${g?.optInt("numbers_unsupported")} · 삭제 문장 ${g?.optJSONArray("removed")?.length() ?: 0}개" +
                    (if (finished.optBoolean("summary_emptied")) " · summary 비어 대체" else "") + retryNote,
                details = verifyDetails(finished))
        }

        // ⑤ 사용자 화면
        val view = coachingView(view0, finished)
        _state.update { it.copy(view = view, live = null) }  // 진행 표시를 닫으면 사용자 화면이 검증된 문장을 펼친다
        stage(StageId.USER) {
            it.copy(status = StageStatus.DONE, seconds = 0.0,
                summary = when {
                    view.summary != null -> "LLM 코칭 표시 (관찰 ${view.observations.size}, 추천 ${view.recommendations.size})"
                    else -> "엔진 판정 문장으로 대체 표시"
                })
        }
        val llmSec = attempts.sumOf { it.optDouble("generate_s", 0.0) }
        saveRunLog(sourceLabel, today, s, prepared, finalOut, finished, engineSec, attempts, demo?.id,
            File(workDir, "analysis.json").takeIf { demo != null && it.isFile }?.readText())
        return "완료: 엔진 ${"%.1f".format(engineSec)}초 · LLM ${"%.1f".format(llmSec)}초 (${out.backend})" +
            if (retried) " · 재생성 1회" else ""
    }

    private fun verifyDetails(f: JSONObject): List<Pair<String, String>> =
        if (!f.getBoolean("ok")) listOf("오류" to f.optString("error"))
        else listOf("삭제된 문장" to (f.optJSONObject("grounding")?.optJSONArray("removed")?.let { lines(it) }?.ifEmpty { "없음" } ?: "없음"))

    private fun attemptLog(n: Int, o: LlmOutput, f: JSONObject, reason: String?): JSONObject =
        JSONObject().put("attempt", n).put("reason", reason).put("generate_s", o.seconds)
            .put("first_token_s", o.firstTokenSeconds).put("llm_stats", o.stats)
            .put("output_text", o.text).put("finished", f)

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
            visuals = parseVisuals(p.optJSONArray("visuals")),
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
                           finished: JSONObject, engineSec: Double, attempts: List<JSONObject>,
                           demoId: String?, analysisJson: String?) {
        val stamp = LocalDateTime.now().format(DateTimeFormatter.ofPattern("yyyyMMdd_HHmmss"))
        val log = JSONObject()
            .put("source", source).put("today", today).put("llm_mode", s.llmMode.name).put("backend", out.backend)
            .put("load_s", engine.loadSeconds).put("engine_s", engineSec).put("generate_s", out.seconds)
            .put("finish_reason", out.finishReason)
            .put("first_token_s", out.firstTokenSeconds)
            .put("engine_options", engine.options.label())
            .put("llm_stats", out.stats)  // 입력·출력 토큰 수와 tok/s, 접두 캐시(LlmEngine.Output.stats)
            .put("warm_prefill_s", lastWarmPrefillSeconds)
            .put("prepared", prepared).put("output_text", out.text).put("finished", finished)
            .put("attempts", JSONArray(attempts))  // 생성마다 원문·검증 결과. 재생성이 없으면 1개
            .put("demo_id", demoId)
        // 시연(합성) 시나리오만 analysis를 남긴다: PC 출력과 같은 Grounding·judge 묶음을 만들 때 쓴다(scripts/make_device_judge_cases.py)
        // 문자열 그대로 둔다. JSONObject로 넣으면 org.json이 100.0을 100으로 바꿔 PC 프롬프트와 바이트가 달라진다
        if (analysisJson != null) log.put("analysis_json", analysisJson)
        File(getApplication<Application>().filesDir, "runs").apply { mkdirs() }.resolve("$stamp.json").writeText(log.toString(2))
    }

    // ---------- 헬스케어 상담 ----------

    /**
     * 상담 질문 하나. 코칭이나 다른 답을 만드는 중이면 받지 않는다(화면도 입력을 막는다).
     * 실데이터는 기기 LLM으로만 답한다. 에뮬레이터는 예시 기록일 때만 개발 서버로 답한다.
     */
    fun sendChat(text: String) {
        val q = text.trim()
        val s = _state.value
        if (q.isEmpty() || s.llmBusy || engine.isGenerating) return
        val history = s.chat
        _state.update {
            it.copy(chat = it.chat + HealthChat.Msg(HealthChat.Role.USER, q), chatBusy = true, chatStartedAtMs = System.currentTimeMillis())
        }
        viewModelScope.launch(Dispatchers.IO) {
            val reply = runCatching { chatReply(s, history, q) }.getOrElse { e ->
                HealthChat.Msg(HealthChat.Role.BOT,
                    if (e is LlmBusyException) e.message!! else "답을 만들지 못했어요. 잠시 뒤 다시 물어봐 주세요.",
                    HealthChat.Kind.ERROR, note = "${e.javaClass.simpleName}: ${e.message}")
            }
            _state.update { it.copy(chat = it.chat + reply, chatBusy = false) }
        }
    }

    fun clearChat() {
        if (!_state.value.chatBusy) _state.update { it.copy(chat = emptyList()) }
    }

    private fun chatReply(s: UiState, history: List<HealthChat.Msg>, q: String): HealthChat.Msg {
        HealthChat.safetyReply(q)?.let { return it }
        val user = HealthChat.buildUser(s, history, q)
        val t0 = System.nanoTime()
        val raw = if (!isEmulator) {
            engine.load()  // 미리 올리기가 진행 중이면 끝날 때까지 기다린다(load는 동기화돼 있다)
            engine.generate(HealthChat.SYSTEM, user, maxOutputTokens = HealthChat.MAX_OUTPUT_TOKENS).text
        } else {
            val demo = demos[s.demoIndex].takeIf { s.source == DataSource.DEMO }
                ?: error("에뮬레이터에서는 예시 기록으로만 상담을 시험할 수 있어요")
            val llm = serverLlm ?: ServerLlm(s.serverUrl).also { serverLlm = it }
            llm.ensureReady()
            llm.generate(HealthChat.SYSTEM, user, demo.id).text
        }
        val sec = (System.nanoTime() - t0) / 1e9
        val c = HealthChat.check(raw, user)
        return if (c.text.isBlank()) HealthChat.Msg(HealthChat.Role.BOT, HealthChat.EMPTY_AFTER_CHECK, note = HealthChat.note(c), seconds = sec)
        else HealthChat.Msg(HealthChat.Role.BOT, c.text, note = HealthChat.note(c), seconds = sec)
    }

    // ---------- 메뉴 추천 (docs/decisions/2026-12-08-menu-recommendation-search.md) ----------

    private val foodSearch by lazy { FoodSearch(getApplication()) }
    private val placeSearch by lazy { PlaceSearch(getApplication()) }
    private val menuPrefs by lazy { MenuPrefs(getApplication()) }

    /** 메뉴 추천 첫 화면: 이번 끼니 취향 질문(최대 3개)을 엔진에서 받는다. */
    fun openMenuQuestions() {
        if (_state.value.menu?.running == true) return
        _state.update { it.copy(menu = MenuState(running = false, ask = MenuAsk())) }
        viewModelScope.launch(Dispatchers.IO) {
            val ask = runCatching { parseMenuAsk(pipeline.menuQuestions(todayRepo.nowIso(), menuPrefs.history())) }
                .getOrElse { e -> MenuAsk(loading = false, error = e.message ?: e.javaClass.simpleName) }
            _state.update { s -> if (s.menu?.ask != null) s.copy(menu = s.menu.copy(ask = ask)) else s }
        }
    }

    /**
     * 질문 답으로 찾는다. picked: 사용자가 직접 고른 답(기기에 저장), defaults: 자주 고른 답이라 묻지 않은 값(저장하지 않음).
     * 답이 없어도(건너뛰기) 그대로 돈다.
     */
    fun submitMenuAnswers(activity: Activity?, picked: Map<String, String>, defaults: Map<String, String>) {
        menuPrefs.record(picked, todayRepo.nowIso())
        runMenu(activity, defaults + picked)
    }

    /** 오늘 화면과 같은 데이터 파일(없으면 읽는다)로 이번 끼니 메뉴를 찾는다. answers: 취향 답(null이면 지난번 답). */
    fun runMenu(activity: Activity?, answers: Map<String, String>? = null) {
        if (_state.value.llmBusy) return
        val use = answers ?: _state.value.menu?.answers.orEmpty()
        _state.update { it.copy(menu = MenuState(answers = use)) }
        val useLlm = !isEmulator && engine.modelFile().isFile
        val skipReason = if (isEmulator) "에뮬레이터에서는 AI 단계를 건너뛰어요" else "기기 모델 파일이 없어 AI 단계를 건너뛰어요"
        viewModelScope.launch(Dispatchers.IO) {
            val app = getApplication<Application>()
            // 위치는 권한이 있을 때만 한 번 잰다. 에뮬레이터는 adb emu geo fix로 넣은 좌표를 쓴다
            val location = if (placeSearch.configured && LocationProvider.hasPermission(app)) async { LocationProvider.current(app) } else null
            val placeSkip = "위치 권한이 없어 건너뛰어요"
            val runner = MenuRunner(
                pipeline, foodSearch,
                llm = if (!useLlm) null else { system, user, maxTokens, onPartial ->
                    engine.load()
                    engine.generate(system, user, onPartial, maxOutputTokens = maxTokens).text
                },
                llmSkipReason = skipReason,
                places = placeSearch, location = location, placeSkipReason = placeSkip,
                update = { f -> _state.update { s -> s.menu?.let { s.copy(menu = f(it)) } ?: s } },
            )
            runner.bindState { _state.value.menu ?: MenuState() }
            runCatching {
                val file = todayRepo.dataFile(activity, refresh = false)
                runner.run(file, todayRepo.nowIso(), todayRepo.profile, use)
            }.onFailure { e ->
                _state.update { s ->
                    s.copy(menu = (s.menu ?: MenuState()).let { m ->
                        m.copy(running = false, error = if (e is LlmBusyException) e.message else (e.message ?: e.javaClass.simpleName),
                            steps = m.steps.map { if (it.status == StageStatus.RUNNING) it.copy(status = StageStatus.FAILED) else it })
                    })
                }
            }
        }
    }

    override fun onCleared() {
        engine.close()
        super.onCleared()
    }
}
