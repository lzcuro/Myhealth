package com.baymax.demo

import android.content.Context
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL

/**
 * LLM 단계 실행 방식. docs/decisions/2026-11-30-emulator-qa-setup.md
 *  - DEVICE: 기기 안 LiteRT-LM (시연·실데이터 경로)
 *  - SERVER: 개발 서버(scripts/serve_coaching_llm.py, PC 평가와 같은 모델). 시연 데이터에서만 쓴다
 *  - REPLAY: PC run에서 저장한 출력(assets/replay/<시나리오>.json). 화면 QA용, 즉시 끝난다
 */
enum class LlmMode(val label: String) {
    DEVICE("기기 (LiteRT-LM)"),
    SERVER("개발 서버"),
    REPLAY("재생 (PC 출력)"),
}

data class LlmOutput(
    val text: String,
    val seconds: Double,
    val finishReason: String?,
    val backend: String,
    val promptTokens: Int? = null,
    val completionTokens: Int? = null,
    val firstTokenSeconds: Double? = null,
    /** 기기 LLM만: 입력·출력 토큰 수, tok/s, 접두 캐시 상태(LlmEngine.Output.stats) */
    val stats: JSONObject? = null,
)

interface CoachLlm {
    val name: String
    /** 모델 준비. 이미 됐으면 바로 돌아온다. 블로킹이므로 IO 스레드에서 부른다. */
    fun ensureReady()
    /** onPartial: 지금까지 생성된 원문 전체(검증 전). 진행 표시에만 쓰고 화면에 문장으로 내보내지 않는다. */
    fun generate(system: String, user: String, scenarioId: String?, onPartial: ((String) -> Unit)? = null): LlmOutput
}

class DeviceLlm(private val engine: LlmEngine) : CoachLlm {
    override val name get() = "기기 ${engine.backendName}"
    override fun ensureReady() {
        if (!engine.isLoaded) engine.load()
    }

    override fun generate(system: String, user: String, scenarioId: String?, onPartial: ((String) -> Unit)?): LlmOutput {
        val o = engine.generate(system, user, onPartial)
        return LlmOutput(o.text, o.seconds, o.finishReason, "기기 ${engine.backendName}", firstTokenSeconds = o.firstTokenSeconds,
            stats = o.stats)
    }
}

class ServerLlm(private val baseUrl: String) : CoachLlm {
    override val name get() = "개발 서버 $baseUrl"
    private var health: String? = null

    override fun ensureReady() {
        if (health != null) return
        val conn = open("/health", "GET")
        try {
            check(conn.responseCode == 200) { "개발 서버 응답 ${conn.responseCode}" }
            health = conn.inputStream.bufferedReader().readText()
        } finally {
            conn.disconnect()
        }
    }

    override fun generate(system: String, user: String, scenarioId: String?, onPartial: ((String) -> Unit)?): LlmOutput {
        // 실데이터는 기기 밖으로 보내지 않는다. 시연 시나리오에서만 이 경로를 쓴다
        requireNotNull(scenarioId) { "개발 서버는 시연 데이터에서만 쓸 수 있습니다" }
        val conn = open("/generate", "POST")
        try {
            conn.doOutput = true
            conn.setRequestProperty("Content-Type", "application/json; charset=utf-8")
            conn.outputStream.use {
                it.write(JSONObject().put("system", system).put("user", user).toString().toByteArray())
            }
            check(conn.responseCode == 200) { "개발 서버 응답 ${conn.responseCode}" }
            val r = JSONObject(conn.inputStream.bufferedReader().readText())
            return LlmOutput(
                text = r.getString("text"),
                seconds = r.optDouble("seconds"),
                finishReason = r.optString("finish_reason").ifEmpty { null },
                backend = "개발 서버",
                promptTokens = r.optInt("prompt_tokens").takeIf { r.has("prompt_tokens") && !r.isNull("prompt_tokens") },
                completionTokens = r.optInt("completion_tokens").takeIf { r.has("completion_tokens") && !r.isNull("completion_tokens") },
            )
        } finally {
            conn.disconnect()
        }
    }

    private fun open(path: String, method: String) =
        (URL(baseUrl.trimEnd('/') + path).openConnection() as HttpURLConnection).apply {
            requestMethod = method
            connectTimeout = 5_000
            readTimeout = 300_000
        }
}

class ReplayLlm(private val context: Context) : CoachLlm {
    override val name = "재생"
    override fun ensureReady() = Unit

    override fun generate(system: String, user: String, scenarioId: String?, onPartial: ((String) -> Unit)?): LlmOutput {
        requireNotNull(scenarioId) { "재생은 시연 데이터에서만 쓸 수 있습니다" }
        val names = context.assets.list("replay") ?: emptyArray()
        check("$scenarioId.json" in names) { "$scenarioId 의 저장된 출력이 없습니다 (scripts/export_replay.py)" }
        val r = JSONObject(context.assets.open("replay/$scenarioId.json").bufferedReader().readText())
        val text = r.getString("output_text")
        val t0 = System.nanoTime()
        if (onPartial != null) {
            // 화면 QA용: 저장된 출력을 약 4초에 걸쳐 조금씩 흘려 진행 표시가 기기와 같게 보이게 한다
            val step = maxOf(4, text.length / 160)
            for (end in step until text.length step step) {
                onPartial(text.substring(0, end))
                Thread.sleep(25)
            }
            onPartial(text)
        }
        return LlmOutput(
            text = text,
            seconds = (System.nanoTime() - t0) / 1e9,
            finishReason = "replay",
            backend = "재생 (${r.optString("prompt_version")})",
            promptTokens = r.optInt("prompt_tokens").takeIf { r.has("prompt_tokens") },
            completionTokens = r.optInt("completion_tokens").takeIf { r.has("completion_tokens") },
        )
    }
}
