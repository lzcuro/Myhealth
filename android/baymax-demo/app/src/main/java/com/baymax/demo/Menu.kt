package com.baymax.demo

import android.content.Context
import kotlinx.coroutines.Deferred
import org.json.JSONArray
import org.json.JSONObject
import java.io.File

/**
 * 오늘의 메뉴 추천. docs/decisions/2026-12-08-menu-recommendation-search.md
 *
 * ① 오늘 기록 살펴보기(엔진) → ② AI가 검색어 고르기(기기 LLM) → ③ 레시피 DB 검색(앱, HTTP) →
 * ④ 남은 여유에 맞춰 고르기(엔진 점수) → ⑤ AI가 이유 정리하기(기기 LLM, 숫자·진단 문장은 지운다)
 *
 * 화면의 숫자는 DB 값(1인분)과 엔진의 참조 여유뿐이다. LLM은 검색어와 숫자 없는 설명만 만든다.
 * 에뮬레이터·모델 파일이 없는 기기에서는 ②⑤를 건너뛰고 엔진 결과만 보여 준다.
 */
enum class MenuStepId(val title: String) {
    READ("오늘 기록 살펴보기"),
    THINK("AI가 검색어 고르기"),
    SEARCH("레시피 DB 검색"),
    RANK("남은 여유에 맞춰 고르기"),
    PLACES("주변 음식점 찾기"),
    EXPLAIN("AI가 이유 정리하기"),
}

data class MenuStep(val id: MenuStepId, val status: StageStatus = StageStatus.WAITING, val detail: String = "",
                    val seconds: Double? = null, val skipped: Boolean = false)

/** by: 검색어를 누가 냈나(규칙·AI·기록). */
data class MenuSearch(val query: String, val why: String, val by: String, val status: StageStatus = StageStatus.WAITING,
                      val count: Int? = null, val fromCache: Boolean = false, val error: String? = null)

data class MenuValue(val label: String, val value: String, val unit: String)

data class MenuItem(val rank: Int, val name: String, val category: String, val kind: String, val query: String,
                    val values: List<MenuValue>, val tags: List<String>, val basis: String, val source: String,
                    val places: List<PlaceSearch.Place> = emptyList())

/** 취향 질문 하나(엔진 menu_questions). */
data class MenuOption(val id: String, val label: String)
data class MenuQuestion(val id: String, val text: String, val options: List<MenuOption>)
/** 자주 고른 답이라 묻지 않고 쓰는 값. "바꾸기"를 누르면 질문으로 되돌린다. */
data class MenuDefault(val question: MenuQuestion, val answer: String, val label: String)

/** 결과를 찾기 전 취향 질문 단계. loading이면 질문을 불러오는 중. */
data class MenuAsk(val loading: Boolean = true, val slotLabel: String = "", val questions: List<MenuQuestion> = emptyList(),
                   val defaults: List<MenuDefault> = emptyList(), val error: String? = null)

data class MenuState(
    val running: Boolean = true,
    /** null이 아니면 질문 화면을 보여 준다(running=false) */
    val ask: MenuAsk? = null,
    /** 이번 추천에 쓴 취향(화면 표시용 라벨) */
    val prefLabels: List<String> = emptyList(),
    /** 이번 추천에 쓴 답. "다시 찾기"는 같은 답으로 돈다 */
    val answers: Map<String, String> = emptyMap(),
    val startedAtMs: Long = System.currentTimeMillis(),
    val title: String = "메뉴 추천",
    val budgetLine: String = "",
    val note: String = "",
    val reasons: List<String> = emptyList(),
    val steps: List<MenuStep> = MenuStepId.entries.map { MenuStep(it) },
    val searches: List<MenuSearch> = emptyList(),
    val items: List<MenuItem> = emptyList(),
    val summary: String = "",
    val explanation: String? = null,
    val explanationRemoved: Int = 0,
    val sourceName: String = "식품의약품안전처 조리식품 레시피 DB",
    val sourceSite: String = FoodSearch.SITE,
    val considered: Int = 0,
    // 주변 음식점(카카오맵). 검색어는 메뉴를 찾은 일반 음식 검색어다
    val placeSearches: List<MenuSearch> = emptyList(),
    val placeRadiusM: Int = 0,
    val placeNote: String? = null,
    val error: String? = null,
    val totalSeconds: Double? = null,
) {
    val current: MenuStep? get() = steps.firstOrNull { it.status == StageStatus.RUNNING }
    val searching: MenuSearch? get() = searches.firstOrNull { it.status == StageStatus.RUNNING }
    val placeSearching: MenuSearch? get() = placeSearches.firstOrNull { it.status == StageStatus.RUNNING }
}

/**
 * 실행 순서만 가진다. 화면 상태 갱신은 update로 넘긴다(ViewModel의 StateFlow).
 * llm이 null이면 AI 단계를 건너뛴다. llm(system, user, maxTokens, onPartial) → 원문.
 */
class MenuRunner(
    private val pipeline: PythonPipeline,
    private val search: FoodSearch,
    private val llm: ((String, String, Int, (String) -> Unit) -> String)?,
    private val llmSkipReason: String,
    private val places: PlaceSearch,
    /** 반올림 전 위치. 앞 단계와 동시에 재고, 매장 찾기 단계에서만 기다린다. null이면 건너뛴다(placeSkipReason). */
    private val location: Deferred<Coord?>?,
    private val placeSkipReason: String,
    private val update: ((MenuState) -> MenuState) -> Unit,
) {
    private fun step(id: MenuStepId, f: (MenuStep) -> MenuStep) =
        update { s -> s.copy(steps = s.steps.map { if (it.id == id) f(it) else it }) }

    private inline fun <T> timed(id: MenuStepId, detail: String, block: () -> T): T {
        val t0 = System.nanoTime()
        step(id) { it.copy(status = StageStatus.RUNNING, detail = detail) }
        val r = block()
        step(id) { it.copy(status = StageStatus.DONE, seconds = (System.nanoTime() - t0) / 1e9) }
        return r
    }

    private fun skip(id: MenuStepId, why: String) = step(id) { it.copy(status = StageStatus.DONE, detail = why, skipped = true) }

    suspend fun run(file: File, nowIso: String, profile: Profile, answers: Map<String, String> = emptyMap()) {
        val t0 = System.nanoTime()
        // ① 엔진: 참조 여유·규칙·취향 검색어
        val ctx = timed(MenuStepId.READ, "오늘 먹은 것과 남은 여유를 계산하고 있어요") { pipeline.menuContext(file, nowIso, profile, answers) }
        val src = ctx.getJSONObject("source")
        val rule = ctx.getJSONArray("queries").objects().map { q ->
            val why = q.getString("why")
            MenuSearch(q.getString("q"), why, when {
                why == "자주 먹은 음식" -> "기록"
                why.startsWith("취향") -> "취향"
                else -> "규칙"
            })
        }
        val prefLabels = ctx.optJSONArray("preferences")?.objects().orEmpty().filter { it.getString("answer") != "any" }.map { it.getString("label") }
        update {
            it.copy(title = ctx.getString("title"), budgetLine = ctx.getString("budget_line"), note = ctx.getString("note"),
                prefLabels = prefLabels,
                reasons = ctx.getJSONArray("reasons").strings(), searches = rule,
                sourceName = src.getString("name_ko"), sourceSite = src.getString("site"))
        }

        // ② 기기 LLM: 검색어 제안
        if (llm != null) {
            val p = ctx.getJSONObject("llm_query_prompt")
            val out = timed(MenuStepId.THINK, "오늘 상황에 맞는 메뉴 이름을 떠올리고 있어요") {
                llm.invoke(p.getString("system"), p.getString("user"), QUERY_TOKENS) { partial ->
                    step(MenuStepId.THINK) { s -> s.copy(detail = "떠올린 이름: " + partial.take(60)) }
                }
            }
            val parsed = pipeline.menuParseQueries(ctx, out)
            val ai = parsed.getJSONArray("queries").strings().map { MenuSearch(it, "AI 제안", "AI") }
            step(MenuStepId.THINK) { it.copy(detail = if (ai.isEmpty()) "쓸 만한 이름이 없어 규칙 검색어만 써요" else "AI가 ${ai.size}개를 더했어요") }
            update { it.copy(searches = it.searches + ai) }
        } else skip(MenuStepId.THINK, llmSkipReason)

        // ③ 앱: 레시피 DB 검색(검색어만 보낸다)
        val candidates = JSONArray()
        timed(MenuStepId.SEARCH, src.getString("short_ko") + "에서 찾고 있어요") {
            val queries = currentSearches()
            queries.forEachIndexed { i, q ->
                updateSearch(q.query) { it.copy(status = StageStatus.RUNNING) }
                step(MenuStepId.SEARCH) { it.copy(detail = "'${q.query}' 검색 중 (${i + 1}/${queries.size})") }
                val r = search.search(q.query)
                r.recipes.forEach { candidates.put(it.toJson(q.query)) }
                updateSearch(q.query) {
                    it.copy(status = if (r.error != null) StageStatus.FAILED else StageStatus.DONE, count = r.recipes.size,
                        fromCache = r.fromCache, error = r.error)
                }
            }
            val failed = currentSearches().count { it.status == StageStatus.FAILED }
            if (failed == queries.size && queries.isNotEmpty()) error("레시피 DB에 연결하지 못했어요. 인터넷 연결을 확인해 주세요.")
        }

        // ④ 엔진: 점수
        val rank = timed(MenuStepId.RANK, "${candidates.length()}개 메뉴를 남은 여유와 비교하고 있어요") {
            pipeline.menuRank(ctx, candidates, file, nowIso, profile)
        }
        val items = rank.getJSONArray("items").objects().map { o ->
            MenuItem(o.getInt("rank"), o.getString("name"), o.getString("category"), o.getString("kind"), o.optString("query"),
                o.getJSONArray("values").objects().map { v -> MenuValue(v.getString("label"), v.getString("value"), v.getString("unit")) },
                o.getJSONArray("tags").strings(), o.getString("basis"), o.getString("source"))
        }
        update { it.copy(items = items, summary = rank.getString("summary_line"), considered = rank.getInt("considered")) }

        // ④-2 앱: 주변 음식점(카카오 로컬 API). 보내는 것은 음식 검색어와 반올림 좌표뿐이다
        val pc = ctx.getJSONObject("places")
        val radius = pc.getInt("radius_m")
        val here = if (location != null && places.configured && items.isNotEmpty()) {
            step(MenuStepId.PLACES) { it.copy(status = StageStatus.RUNNING, detail = "지금 위치를 확인하고 있어요") }
            location.await()
        } else null
        if (here != null) {
            val queries = items.map { it.query }.distinct()
            update { it.copy(placeRadiusM = radius, placeSearches = queries.map { q -> MenuSearch(q, "주변 음식점", "지도") }) }
            val found = mutableMapOf<String, List<PlaceSearch.Place>>()
            timed(MenuStepId.PLACES, "${pc.getString("source_ko")} 반경 ${radius / 1000.0}km에서 찾고 있어요") {
                queries.forEachIndexed { i, q ->
                    updatePlace(q) { it.copy(status = StageStatus.RUNNING) }
                    step(MenuStepId.PLACES) { it.copy(detail = "'$q' 음식점 검색 중 (${i + 1}/${queries.size})") }
                    val r = places.search(q, here, radius, pc.getInt("size"))
                    found[q] = r.places
                    updatePlace(q) {
                        it.copy(status = if (r.error != null) StageStatus.FAILED else StageStatus.DONE, count = r.places.size,
                            fromCache = r.fromCache, error = r.error)
                    }
                }
            }
            val per = pc.getInt("per_item")
            val failed = snapshot().placeSearches.all { it.status == StageStatus.FAILED }
            update { s ->
                s.copy(items = s.items.map { it.copy(places = found[it.query].orEmpty().take(per)) },
                    placeNote = when {
                        failed -> "주변 음식점을 불러오지 못했어요: " + (s.placeSearches.firstOrNull()?.error ?: "")
                        found.values.all { it.isEmpty() } -> "반경 ${radius / 1000.0}km 안에서 맞는 음식점을 찾지 못했어요."
                        else -> null
                    })
            }
        } else {
            val why = when {
                items.isEmpty() -> "고른 메뉴가 없어요"
                !places.configured -> "카카오 API 키가 없어 건너뛰어요"
                location != null -> "지금 위치를 알 수 없어 건너뛰어요"
                else -> placeSkipReason
            }
            skip(MenuStepId.PLACES, why)
            update { it.copy(placeNote = if (items.isEmpty()) null else why) }
        }

        // ⑤ 기기 LLM: 숫자 없는 설명 → 숫자·진단 문장을 지운다
        if (llm != null && items.isNotEmpty()) {
            val p = rank.getJSONObject("llm_explain_prompt")
            val out = timed(MenuStepId.EXPLAIN, "고른 이유를 정리하고 있어요") {
                llm.invoke(p.getString("system"), p.getString("user"), EXPLAIN_TOKENS) { partial ->
                    update { s -> s.copy(explanation = partial) }
                }
            }
            val checked = pipeline.menuCheckExplanation(out)
            update { it.copy(explanation = checked.getString("text").ifBlank { null }, explanationRemoved = checked.getInt("removed")) }
        } else skip(MenuStepId.EXPLAIN, if (items.isEmpty()) "고른 메뉴가 없어요" else llmSkipReason)

        update { it.copy(running = false, totalSeconds = (System.nanoTime() - t0) / 1e9) }
    }

    private var snapshot: () -> MenuState = { MenuState() }
    fun bindState(get: () -> MenuState) { snapshot = get }
    private fun currentSearches() = snapshot().searches
    private fun updatePlace(q: String, f: (MenuSearch) -> MenuSearch) =
        update { s -> s.copy(placeSearches = s.placeSearches.map { if (it.query == q) f(it) else it }) }
    private fun updateSearch(q: String, f: (MenuSearch) -> MenuSearch) =
        update { s -> s.copy(searches = s.searches.map { if (it.query == q) f(it) else it }) }

    companion object {
        const val QUERY_TOKENS = 96
        const val EXPLAIN_TOKENS = 256
    }
}

private fun JSONArray.objects(): List<JSONObject> = (0 until length()).map { getJSONObject(it) }
private fun JSONArray.strings(): List<String> = (0 until length()).map { getString(it) }

/**
 * 취향 질문 답 이력. 기기 SharedPreferences에만 둔다(밖으로 보내지 않는다). 엔진이 "자주 고른 답"을 고를 때 쓴다.
 * 직접 고른 답만 저장한다(기본값으로 쓴 답은 저장하지 않아 일주일이 지나면 다시 묻는다).
 */
class MenuPrefs(context: Context) {
    private val prefs = context.applicationContext.getSharedPreferences("menu_prefs", Context.MODE_PRIVATE)

    fun history(): JSONArray = runCatching { JSONArray(prefs.getString(KEY, "[]")) }.getOrDefault(JSONArray())

    fun record(answers: Map<String, String>, nowIso: String) {
        if (answers.isEmpty()) return
        val all = history().objects() + answers.map { (q, a) -> JSONObject().put("q", q).put("a", a).put("at", nowIso) }
        prefs.edit().putString(KEY, JSONArray(all.takeLast(MAX)).toString()).apply()
    }

    private companion object {
        const val KEY = "history"
        const val MAX = 120
    }
}

fun parseMenuAsk(o: JSONObject): MenuAsk {
    fun question(q: JSONObject) = MenuQuestion(q.getString("id"), q.getString("text"),
        q.getJSONArray("options").objects().map { MenuOption(it.getString("id"), it.getString("label")) })
    return MenuAsk(loading = false, slotLabel = o.getJSONObject("slot").getString("label_ko"),
        questions = o.getJSONArray("questions").objects().map(::question),
        defaults = o.getJSONArray("defaults").objects().map { MenuDefault(question(it), it.getString("answer"), it.getString("label")) })
}
