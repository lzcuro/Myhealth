package com.baymax.demo

import android.content.Context
import com.google.ai.edge.litertlm.ActivationDataType
import com.google.ai.edge.litertlm.Backend
import com.google.ai.edge.litertlm.SpeculativeDecodingConfig
import com.google.ai.edge.litertlm.SpeculativeDecodingMode
import com.google.ai.edge.litertlm.Content
import com.google.ai.edge.litertlm.Contents
import com.google.ai.edge.litertlm.ConversationConfig
import com.google.ai.edge.litertlm.Engine
import com.google.ai.edge.litertlm.EngineConfig
import com.google.ai.edge.litertlm.SamplerConfig
import kotlinx.coroutines.runBlocking
import java.io.File

/**
 * LiteRT-LM으로 Gemma 4 E4B(.litertlm)를 돌린다. initialize()와 sendMessage()는 블로킹이므로
 * 반드시 백그라운드 스레드(Dispatchers.IO)에서 부른다.
 * PC 평가와 같게 greedy(topK=1, temperature=0), 출력 최대 1536토큰.
 */
class LlmEngine(private val context: Context) {

    /** firstTokenSeconds: 첫 글자가 나올 때까지(입력 처리, prefill). 스트리밍일 때만 잰다. */
    data class Output(val text: String, val finishReason: String?, val seconds: Double, val firstTokenSeconds: Double? = null)

    /**
     * 가속 실험용 엔진 옵션 (docs/decisions/2026-11-30-device-inference-speed.md). null이면 LiteRT-LM 기본값.
     * threads: CPU 스레드 수. activation: "f32" | "f16" | "i16" | "i8". speculative: "on" | "off" | "adaptive".
     */
    data class Options(val gpu: Boolean = false, val threads: Int? = null, val activation: String? = null, val speculative: String? = null) {
        fun label() = (if (gpu) "GPU" else "CPU") + listOfNotNull(threads?.let { "${it}스레드" }, activation, speculative?.let { "spec-$it" })
            .joinToString(prefix = if (threads != null || activation != null || speculative != null) " " else "", separator = " ")
    }

    /**
     * 기본값: GPU + FLOAT32 연산 + 추측 디코딩. S25 측정(trend_032, 2026-11-30-device-inference-speed.md)에서
     * CPU 기본 128초 → 58초, 출력 정상(파싱·Grounding 통과). GPU 기본 연산(FLOAT16)은 토큰이 깨졌다.
     * GPU를 올리지 못하면 같은 옵션의 CPU(추측 디코딩 포함, 85초)로 올린다.
     */
    var options = DEFAULT
        private set

    /** 옵션이 바뀌면 엔진을 내린다. 다음 load()가 새 옵션으로 올린다. */
    fun configure(o: Options) {
        if (o != options) {
            close(); options = o
        }
    }

    private var engine: Engine? = null
    var backendName: String = "-"
        private set
    var loadSeconds: Double = 0.0
        private set

    val isLoaded get() = engine != null

    /** 앱 전용 외부 저장소. adb push /sdcard/Android/data/com.baymax.demo/files/ 로 넣는다. */
    fun modelFile(): File = File(context.getExternalFilesDir(null), MODEL_FILE)

    /** preferGpu면 GPU로 먼저 올리고, 실패하면 CPU로 올린다. 나머지 옵션(연산 정밀도, 추측 디코딩, 스레드)은 options를 따른다. */
    fun load(preferGpu: Boolean = options.gpu): String {
        if (engine != null) return backendName
        val o = options
        val path = modelFile()
        require(path.isFile) { "모델 파일이 없습니다: ${path.absolutePath}" }
        val order = if (preferGpu) listOf("GPU", "CPU") else listOf("CPU")
        var last: Throwable? = null
        for (name in order) {
            val t0 = System.nanoTime()
            try {
                val e = Engine(
                    EngineConfig(
                        modelPath = path.absolutePath,
                        backend = if (name == "GPU") Backend.GPU() else Backend.CPU(threadCount = o.threads),
                        maxNumTokens = MAX_NUM_TOKENS,
                        cacheDir = context.cacheDir.absolutePath,
                        activationDataType = when (o.activation) {
                            "f32" -> ActivationDataType.FLOAT32
                            "f16" -> ActivationDataType.FLOAT16
                            "i16" -> ActivationDataType.INT16
                            "i8" -> ActivationDataType.INT8
                            else -> null
                        },
                        speculativeDecodingConfig = when (o.speculative) {
                            "on" -> SpeculativeDecodingConfig(SpeculativeDecodingMode.ON)
                            "off" -> SpeculativeDecodingConfig(SpeculativeDecodingMode.OFF)
                            "adaptive" -> SpeculativeDecodingConfig(SpeculativeDecodingMode.ADAPTIVE)
                            else -> null
                        },
                    )
                )
                e.initialize()
                engine = e
                backendName = if (name == "GPU") o.copy(gpu = true).label() else o.copy(gpu = false).label()
                loadSeconds = (System.nanoTime() - t0) / 1e9
                return name
            } catch (t: Throwable) {
                last = t
            }
        }
        throw IllegalStateException("모델을 올리지 못했습니다: ${last?.message}", last)
    }

    /** onPartial이 있으면 스트리밍으로 받아 지금까지의 원문 전체를 넘긴다. 출력은 sendMessage와 같다(greedy). */
    fun generate(system: String, user: String, onPartial: ((String) -> Unit)? = null): Output {
        val e = checkNotNull(engine) { "모델이 아직 올라가지 않았습니다" }
        val config = ConversationConfig(
            systemInstruction = Contents.of(system),
            samplerConfig = SamplerConfig(topK = 1, topP = 1.0, temperature = 0.0, seed = 0),
            maxOutputToken = MAX_OUTPUT_TOKENS,
        )
        val t0 = System.nanoTime()
        e.createConversation(config).use { conversation ->
            if (onPartial != null) {
                val sb = StringBuilder()
                var first: Double? = null
                runBlocking {
                    conversation.sendMessageAsync(user).collect { msg ->
                        val piece = msg.contents.contents.filterIsInstance<Content.Text>().joinToString("") { it.text }
                        // 조각(delta)으로 오면 이어 붙이고, 누적본으로 오면 바꿔 넣는다
                        if (sb.isNotEmpty() && piece.length > sb.length && piece.startsWith(sb)) sb.setLength(0)
                        sb.append(piece)
                        if (first == null && sb.isNotEmpty()) first = (System.nanoTime() - t0) / 1e9
                        onPartial(sb.toString())
                    }
                }
                return Output(sb.toString(), null, (System.nanoTime() - t0) / 1e9, first)
            }
            val reply = conversation.sendMessage(user)
            // Message에는 종료 이유가 없다(0.20.0). 텍스트 조각만 이어 붙인다
            val text = reply.contents.contents.filterIsInstance<Content.Text>().joinToString("") { it.text }
            return Output(text, null, (System.nanoTime() - t0) / 1e9)
        }
    }

    fun close() {
        engine?.close()
        engine = null
    }

    companion object {
        const val MODEL_FILE = "gemma-4-E4B-it.litertlm"
        val DEFAULT = Options(gpu = true, activation = "f32", speculative = "on")
        // 입력 + 출력이 들어갈 KV 캐시 크기. diet_coaching_v3_act 입력은 trend50에서 최대 약 4,500토큰(채팅 템플릿 포함)이고
        // 출력 상한 1,536을 더하면 6,000을 넘는다. 여유를 두고 7,168로 잡는다.
        const val MAX_NUM_TOKENS = 7168
        const val MAX_OUTPUT_TOKENS = 1536
    }
}
