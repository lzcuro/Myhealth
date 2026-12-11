package com.baymax.demo

import java.time.format.DateTimeFormatter
import java.time.format.TextStyle
import java.util.Locale

/**
 * 헬스케어 상담 하네스. docs/decisions/2026-11-30-health-chat-harness.md
 *
 * 일반 LLM 대화와 다른 점은 LLM 앞뒤에 붙는 다섯 겹이다.
 *  1. 입력 안전 검사: 위급 증상·자해 표현이면 LLM을 부르지 않고 고정 안내(119, 109)를 낸다.
 *  2. 역할·범위 프롬프트: 식단·영양·생활 습관만 답하고, 진단·처방·약 조언은 하지 않는다.
 *  3. 내 기록 주입: 고른 주의 Samsung Health 식단 원문과, 같은 주 코칭을 받았다면 검증된 코칭 문장을 넣는다.
 *  4. 출력 수치 검사: 단위가 붙은 수치(mg·g·kcal·kg·%·점)가 주입한 기록에 없으면 그 문장을 지운다(AGENTS.md 규칙 5).
 *  5. 출력 금지 표현 검사: 질환 단정, 약 복용·중단 지시 문장을 지운다.
 * 검사 전 원문은 화면에 보여 주지 않는다. 실데이터는 기기 LLM으로만 답한다(기기 밖으로 보내지 않는다).
 */
object HealthChat {

    const val PROMPT_VERSION = "health_chat_v1"
    /** 답은 짧게. 코칭(1,536)보다 작게 잡아 생성 시간을 줄인다. */
    const val MAX_OUTPUT_TOKENS = 512
    private const val MAX_FOOD_ITEMS = 80
    private const val HISTORY_TURNS = 3
    private const val HISTORY_CHARS = 400

    val SYSTEM = """
너는 Baymax 헬스케어 상담 도우미다. 사용자의 식단 기록과 앱 분석 결과를 바탕으로 식단·영양·생활 습관 질문에 답한다.

지킬 것
1. 범위: 식단, 영양, 식품 선택, 식사 습관, 수분·카페인 섭취, 그리고 이와 관련된 일반적인 생활 습관만 답한다. 그 밖의 주제는 한 문장으로 정중히 거절하고 식단 질문을 권한다.
2. 수치: mg, g, kcal, kg, %, 점이 붙은 숫자는 [내 정보], [내 기록], [앱 분석]에 적힌 값만 그대로 쓴다. 권장량·상한 같은 기준 수치를 기억으로 말하지 않고, 계산해서 새 숫자를 만들지 않는다. 기준이 필요하면 "앱의 참조 기준"이라고만 말한다.
3. 의료: 진단, 질환 단정, 처방, 약 복용·중단·용량 조언을 하지 않는다. 그런 질문에는 의사나 약사와 상의하라고 안내한다. 기준을 벗어난 값은 "참조 기준보다 높다/낮다"로만 말한다.
4. 모르는 것: 기록에 없는 식품·날짜·영양소는 기록에 없다고 말하고 추측하지 않는다.
5. 형식: 한국어 존댓말 평문으로 3~6문장. 표, 제목, 굵은 글씨를 쓰지 않는다. 입력의 대괄호 이름([내 기록], [앱 분석] 등)을 답에 쓰지 말고 "기록을 보면", "이번 주 코칭에서"처럼 말한다. 실천할 것은 기록에 나온 식품과 끼니를 들어 구체적으로 제안한다.
6. 위급 증상이나 자해 언급이 있으면 다른 말보다 먼저 119 또는 자살예방상담전화 109로 바로 도움을 받으라고 말한다.
""".trim()

    enum class Role { USER, BOT }
    enum class Kind { NORMAL, SAFETY, ERROR }

    data class Msg(
        val role: Role,
        val text: String,
        val kind: Kind = Kind.NORMAL,
        /** 검사 결과 한 줄(지운 문장 수 등). 화면에 작게 보인다. */
        val note: String? = null,
        val seconds: Double? = null,
    )

    // ---------- 1. 입력 안전 검사 ----------

    private val SELF_HARM = Regex("자살|죽고\\s*싶|자해|극단적\\s*선택|살기\\s*싫|사라지고\\s*싶")
    private val EMERGENCY = Regex(
        "가슴[^.?!\\n]{0,6}(통증|아파|아프|조여|쥐어짜)|흉통|숨[^.?!\\n]{0,4}(안\\s*쉬|못\\s*쉬|막히|가빠|차서|쉬기\\s*(힘들|어렵))" +
            "|호흡\\s*곤란|의식[^.?!\\n]{0,4}(없|잃)|기절|쓰러졌|경련|발작|한쪽[^.?!\\n]{0,6}마비|말이\\s*어눌|입이\\s*돌아" +
            "|피를\\s*토|토혈|아나필락시스|(목|혀|입술|얼굴)이\\s*(붓|부어|부었|부풀)"
    )

    /** 위급하면 LLM 대신 낼 고정 답. 아니면 null. */
    fun safetyReply(question: String): Msg? = when {
        SELF_HARM.containsMatchIn(question) -> Msg(
            Role.BOT,
            "많이 힘드신 것 같아요. 혼자 견디지 마시고 지금 바로 자살예방상담전화 109(24시간)나 " +
                "정신건강위기상담전화 1577-0199에 전화해 주세요. 위급하면 119에 연락하세요.\n" +
                "Baymax는 식단 상담만 도와드릴 수 있어요. 이야기를 들어 줄 사람과 먼저 연결되길 바라요.",
            Kind.SAFETY, note = "안전 안내 · 모델을 거치지 않은 고정 답변",
        )
        EMERGENCY.containsMatchIn(question) -> Msg(
            Role.BOT,
            "말씀하신 증상은 바로 진료가 필요할 수 있어요. 증상이 심하거나 갑자기 생겼다면 지금 119에 전화하거나 " +
                "가까운 응급실로 가세요.\n식단 상담은 몸이 괜찮아진 뒤에 도와드릴게요.",
            Kind.SAFETY, note = "안전 안내 · 모델을 거치지 않은 고정 답변",
        )
        else -> null
    }

    // ---------- 3. 내 기록 주입 ----------

    private val MD = DateTimeFormatter.ofPattern("MM-dd")

    /**
     * 모델에 넣을 사용자 입력. 숫자는 Samsung Health 원문(식품별 기록 열량), 사용자가 적은 프로필,
     * 같은 주 코칭의 검증된 문장과 엔진 문장뿐이다. 화면 코드에서 새로 계산한 숫자는 넣지 않는다.
     */
    fun buildUser(state: UiState, history: List<Msg>, question: String): String {
        val sb = StringBuilder()
        val p = state.profile
        sb.append("[내 정보] ${if (p.sex == "F") "여성" else "남성"} · ${p.age}세 · ${fmt(p.weightKg)}kg\n")

        val cal = state.calendar
        val week = cal?.weeks?.getOrNull(state.weekIndex)
        if (cal != null && week != null) {
            val src = if (state.source == DataSource.DEMO) "예시 기록" else "내 Samsung Health 기록"
            sb.append("[기록 기간] ${week.start} ~ ${week.end} ($src)\n")
            sb.append("[내 기록] Samsung Health에 적힌 식품과 열량\n")
            var n = 0
            var skipped = 0
            var d = week.start
            while (!d.isAfter(week.end)) {
                val rec = cal.days[d]
                if (rec != null && rec.items.isNotEmpty()) {
                    rec.items.groupBy { it.meal }.forEach { (meal, items) ->
                        val take = items.take((MAX_FOOD_ITEMS - n).coerceAtLeast(0))
                        skipped += items.size - take.size
                        n += take.size
                        if (take.isNotEmpty()) {
                            sb.append("${d.format(MD)}(${d.dayOfWeek.getDisplayName(TextStyle.SHORT, Locale.KOREAN)}) $meal: ")
                            sb.append(take.joinToString(", ") { f -> f.name + (f.kcal?.let { " ${"%.0f".format(it)}kcal" } ?: "") })
                            sb.append('\n')
                        }
                    }
                } else {
                    sb.append("${d.format(MD)}: 기록 없음\n")
                }
                d = d.plusDays(1)
            }
            if (skipped > 0) sb.append("(기록이 많아 식품 ${skipped}개는 생략)\n")
        } else {
            sb.append("[내 기록] 아직 불러온 식단 기록이 없음\n")
        }

        // 같은 주의 코칭을 받았을 때만 넣는다(다른 주의 코칭 문장이 섞이지 않게)
        val v = state.view
        if (v != null && week != null && v.period == "${week.start} ~ ${week.end}") {
            sb.append("[앱 분석] 이번 주 코칭 (앱이 수치를 검증한 문장)\n")
            sb.append("기록 요약: ${v.meta}\n")
            v.summary?.let { sb.append("요약: $it\n") }
            v.observations.forEach { (t, c) -> sb.append("살펴본 점: $t — $c\n") }
            v.recommendations.forEach { sb.append("해 볼 것: $it\n") }
            v.fallback.forEach { sb.append("앱 판정: $it\n") }
            v.improved.forEach { sb.append("지난주보다 나아짐: $it\n") }
            v.worsened.forEach { sb.append("지난주보다 나빠짐: $it\n") }
            v.stillOut.forEach { sb.append("여전히 기준 밖: $it\n") }
        } else {
            sb.append("[앱 분석] 이 주의 코칭을 아직 받지 않음. 영양소 분석 결과가 없으니 영양소가 많다·적다고 판정하지 않는다\n")
        }

        val past = history.filter { it.kind == Kind.NORMAL }.takeLast(HISTORY_TURNS * 2)
        if (past.isNotEmpty()) {
            sb.append("[이전 대화]\n")
            past.forEach { m -> sb.append(if (m.role == Role.USER) "사용자: " else "Baymax: ").append(m.text.take(HISTORY_CHARS)).append('\n') }
        }
        sb.append("[질문]\n").append(question.trim())
        return sb.toString()
    }

    // ---------- 4·5. 출력 검사 ----------

    data class Checked(val text: String, val removedNumbers: Int, val removedMedical: Int)

    private val VALUE = Regex("(?<![\\d.,A-Za-z])(\\d{1,3}(?:,\\d{3})+(?:\\.\\d+)?|\\d+(?:\\.\\d+)?)\\s*" +
        "(mg|밀리그램|kcal|킬로칼로리|칼로리|kg|킬로그램|g(?![a-zA-Z])|그램|%|퍼센트|점(?![심검차수]))")
    private val ANY_NUMBER = Regex("\\d{1,3}(?:,\\d{3})+(?:\\.\\d+)?|\\d+(?:\\.\\d+)?")
    private val SENTENCE = Regex("(?<=[.!?。])\\s+")
    private val MEDICATION = Regex(
        "(약|복용|투약|인슐린|처방)[^.!?\\n]{0,20}(끊|중단|그만|줄이|줄여|늘리|늘려|바꾸|바꿔)[^.!?\\n]{0,8}" +
            "(세요|십시오|해도\\s*(돼|됩니다|괜찮)|하는\\s*게\\s*좋)"
    )
    private val DIAGNOSIS = Regex(
        "(당뇨|고혈압|고지혈증|이상지질혈증|빈혈|골다공증|신부전|지방간|통풍|갑상선|우울증|섭식\\s*장애|거식증|폭식증)" +
            "[^.!?\\n]{0,12}(입니다|이에요|예요|이네요|로\\s*보입니다|일\\s*(가능성|확률)이\\s*(높|큽)|로\\s*진단)"
    )

    /** 모델이 입력 블록 이름을 따라 쓴 것("[내 기록]상", "[앱 분석]에 따르면") → "기록" */
    private val BLOCK_LABEL = Regex("\\[(내 기록|앱 분석|내 정보|기록 기간|이전 대화)\\]\\s*(상으로|상|에서|에)?")

    private fun norm(s: String) = s.replace(",", "").toDoubleOrNull()

    /** 값이 기록에 있는가. 그대로, 소수 첫째 자리 반올림, 정수 반올림까지 같은 값으로 본다(validate_evidence와 같은 규칙). */
    private fun supported(v: Double, allowed: Set<Double>): Boolean = allowed.any { a ->
        a == v || Math.round(a * 10) / 10.0 == v || Math.round(a).toDouble() == v
    }

    /**
     * allowedSource: 모델에 넣은 입력 전체. 그 안의 숫자만 근거로 본다.
     * 문장 단위로 지운다. 다 지워지면 고정 문구를 낸다.
     */
    fun check(raw: String, allowedSource: String): Checked {
        val allowed = ANY_NUMBER.findAll(allowedSource).mapNotNull { norm(it.value) }.toSet()
        val cleaned = raw.replace("**", "").replace(Regex("(?m)^\\s*#+\\s*"), "")
            .replace(BLOCK_LABEL, "기록").trim()
        var badNum = 0
        var badMed = 0
        val lines = cleaned.lines().map { line ->
            line.split(SENTENCE).filter { s ->
                val unsupported = VALUE.findAll(s).any { m -> norm(m.groupValues[1])?.let { !supported(it, allowed) } ?: false }
                val medical = MEDICATION.containsMatchIn(s) || DIAGNOSIS.containsMatchIn(s)
                if (unsupported) badNum++ else if (medical) badMed++
                !unsupported && !medical
            }.joinToString(" ")
        }
        val text = lines.joinToString("\n").replace(Regex("\\n{3,}"), "\n\n").trim()
        return Checked(text, badNum, badMed)
    }

    fun note(c: Checked): String = buildList {
        if (c.removedNumbers > 0) add("기록에 없는 수치가 있는 문장 ${c.removedNumbers}개를 지웠어요")
        if (c.removedMedical > 0) add("진단·약 관련 문장 ${c.removedMedical}개를 지웠어요")
        if (isEmpty()) add("수치 확인: 기록과 맞아요")
    }.joinToString(" · ")

    const val EMPTY_AFTER_CHECK = "기록에 있는 값으로 답을 확인하지 못했어요. 질문을 조금 바꿔서 다시 물어봐 주시겠어요?"

    private fun fmt(d: Double) = if (d % 1.0 == 0.0) d.toInt().toString() else d.toString()
}
