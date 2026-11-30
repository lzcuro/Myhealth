package com.baymax.demo

import android.content.Context
import com.google.ai.edge.litertlm.Backend
import com.google.ai.edge.litertlm.Content
import com.google.ai.edge.litertlm.Contents
import com.google.ai.edge.litertlm.ConversationConfig
import com.google.ai.edge.litertlm.Engine
import com.google.ai.edge.litertlm.EngineConfig
import com.google.ai.edge.litertlm.SamplerConfig
import java.io.File

/**
 * LiteRT-LM으로 Gemma 4 E4B(.litertlm)를 돌린다. initialize()와 sendMessage()는 블로킹이므로
 * 반드시 백그라운드 스레드(Dispatchers.IO)에서 부른다.
 * PC 평가와 같게 greedy(topK=1, temperature=0), 출력 최대 1536토큰.
 */
class LlmEngine(private val context: Context) {

    data class Output(val text: String, val finishReason: String?, val seconds: Double)

    private var engine: Engine? = null
    var backendName: String = "-"
        private set
    var loadSeconds: Double = 0.0
        private set

    val isLoaded get() = engine != null

    /** 앱 전용 외부 저장소. adb push /sdcard/Android/data/com.baymax.demo/files/ 로 넣는다. */
    fun modelFile(): File = File(context.getExternalFilesDir(null), MODEL_FILE)

    /** GPU로 먼저 올리고, 실패하면 CPU로 올린다. */
    fun load(preferGpu: Boolean = true): String {
        if (engine != null) return backendName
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
                        backend = if (name == "GPU") Backend.GPU() else Backend.CPU(),
                        maxNumTokens = MAX_NUM_TOKENS,
                        cacheDir = context.cacheDir.absolutePath,
                    )
                )
                e.initialize()
                engine = e
                backendName = name
                loadSeconds = (System.nanoTime() - t0) / 1e9
                return name
            } catch (t: Throwable) {
                last = t
            }
        }
        throw IllegalStateException("모델을 올리지 못했습니다: ${last?.message}", last)
    }

    fun generate(system: String, user: String): Output {
        val e = checkNotNull(engine) { "모델이 아직 올라가지 않았습니다" }
        val config = ConversationConfig(
            systemInstruction = Contents.of(system),
            samplerConfig = SamplerConfig(topK = 1, topP = 1.0, temperature = 0.0, seed = 0),
            maxOutputToken = MAX_OUTPUT_TOKENS,
        )
        val t0 = System.nanoTime()
        e.createConversation(config).use { conversation ->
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
        // 입력 + 출력이 들어갈 KV 캐시 크기. diet_coaching_v3_act 입력은 trend50에서 최대 약 4,500토큰(채팅 템플릿 포함)이고
        // 출력 상한 1,536을 더하면 6,000을 넘는다. 여유를 두고 7,168로 잡는다.
        const val MAX_NUM_TOKENS = 7168
        const val MAX_OUTPUT_TOKENS = 1536
    }
}
