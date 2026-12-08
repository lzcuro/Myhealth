package com.baymax.demo

import android.app.ActivityManager
import android.content.Context
import android.util.Log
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
import java.util.concurrent.locks.ReentrantLock

/** 다른 생성(코칭·상담)이 진행 중이라 이번 입력을 받지 않았다. 화면은 이 경우 입력을 막아 두므로 보통 오지 않는다. */
class LlmBusyException : IllegalStateException("다른 답변을 만드는 중입니다. 끝난 뒤 다시 시도해 주세요.")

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
     * maxTokens: KV 캐시 크기(입력+출력 토큰). null이면 GPU는 MAX_NUM_TOKENS → GPU_FALLBACK_NUM_TOKENS 순서, CPU는 MAX_NUM_TOKENS.
     */
    data class Options(val gpu: Boolean = false, val threads: Int? = null, val activation: String? = null, val speculative: String? = null,
                       val maxTokens: Int? = null) {
        fun label() = (if (gpu) "GPU" else "CPU") +
            listOfNotNull(threads?.let { "${it}스레드" }, activation, speculative?.let { "spec-$it" }, maxTokens?.let { "kv$it" })
                .joinToString(prefix = if (threads != null || activation != null || speculative != null || maxTokens != null) " " else "", separator = " ")
    }

    /**
     * 기본값: GPU + FLOAT32 연산 + 추측 디코딩. S25 측정(trend_032, 2026-11-30-device-inference-speed.md)에서
     * CPU 기본 128초 → 58초, 출력 정상(파싱·Grounding 통과). GPU 기본 연산(FLOAT16)은 토큰이 깨졌다.
     * GPU를 올리지 못하면 같은 옵션의 CPU(추측 디코딩 포함, 85초)로 올린다.
     */
    var options = DEFAULT
        private set

    /** 옵션이 바뀌면 엔진을 내린다. 다음 load()가 새 옵션으로 올린다. */
    @Synchronized
    fun configure(o: Options) {
        if (o != options) {
            close(); options = o
        }
    }

    private val prefs by lazy { context.getSharedPreferences("llm_engine", Context.MODE_PRIVATE) }

    private var engine: Engine? = null
    var backendName: String = "-"
        private set
    var loadSeconds: Double = 0.0
        private set

    val isLoaded get() = engine != null

    /**
     * 생성은 한 번에 하나만 한다. 코칭과 상담이 같은 엔진(GPU 메모리 약 6GB)을 쓰고, 겹치면 KV 캐시가 두 벌 생겨
     * 메모리가 모자랄 수 있다(docs/troubleshooting/2026-11-30-llm-double-load-oom.md). 기다리지 않고 바로 거절한다.
     */
    private val generating = ReentrantLock()
    val isGenerating get() = generating.isLocked

    /** 앱 전용 외부 저장소. adb push /sdcard/Android/data/com.baymax.demo/files/ 로 넣는다. */
    fun modelFile(): File = File(context.getExternalFilesDir(null), MODEL_FILE)

    /**
     * preferGpu면 GPU로 먼저 올리고, 실패하면 CPU로 올린다. 나머지 옵션(연산 정밀도, 추측 디코딩, 스레드)은 options를 따른다.
     * 동기화한다: 앱을 열 때의 미리 올리기(warmUpDeviceModel)가 끝나기 전에 코칭을 누르면 load()가 두 번 겹쳐 불렸고,
     * 엔진 두 개(GPU 메모리 약 6GB씩)가 동시에 올라가 S25(RAM 11.4GB)에서 앱과 런처가 LOW_MEMORY로 종료됐다(2026-11-30 재현).
     * 뒤에 부른 쪽은 앞의 로드가 끝나길 기다렸다가 이미 올라간 엔진을 쓴다.
     */
    @Synchronized
    fun load(preferGpu: Boolean = options.gpu): String {
        if (engine != null) return backendName
        val o = options
        val path = modelFile()
        require(path.isFile) { "모델 파일이 없습니다: ${path.absolutePath}" }
        // 시도 순서: GPU(KV 6000) → GPU(KV 5120) → CPU(KV 6000). 실험에서 KV 크기를 정했으면(o.maxTokens) 그 크기만 쓴다.
        // S26(Exynos 2600)은 GPU 메모리를 S25보다 훨씬 많이 쓴다. KV 6000이면 앱 PSS가 약 8.8GB라 여유 RAM이 모자라면
        // 로드 뒤 생성 중에 LOW_MEMORY로 죽는다. 그래서 로드 직후 여유 RAM이 MIN_AVAIL_AFTER_LOAD_MB보다 적으면
        // 내리고 다음 단계로 간다(docs/decisions/2026-12-01-gpu-kv-ladder.md).
        // 지난번에 GPU로 올라간 KV 크기부터 시도한다. S26은 매번 KV 6000을 올렸다가(약 10초, GL 메모리 약 7GB) 여유 RAM 부족으로
        // 내리고 5120을 다시 올렸고, 그동안 시스템이 다른 앱 수십 개를 종료하며 화면이 끊겼다(2026-12-08 측정).
        val remembered = prefs.getInt(KEY_GPU_KV, 0).takeIf { it in listOf(MAX_NUM_TOKENS, GPU_FALLBACK_NUM_TOKENS) }
        val gpuKvs = o.maxTokens?.let { listOf(it) } ?: listOf(MAX_NUM_TOKENS, GPU_FALLBACK_NUM_TOKENS).dropWhile { remembered != null && it != remembered }
        val order = (if (preferGpu) gpuKvs.map { "GPU" to it } else emptyList()) + ("CPU" to (o.maxTokens ?: MAX_NUM_TOKENS))
        var last: Throwable? = null
        for ((name, kv) in order) {
            val t0 = System.nanoTime()
            try {
                val e = Engine(
                    EngineConfig(
                        modelPath = path.absolutePath,
                        backend = if (name == "GPU") Backend.GPU() else Backend.CPU(threadCount = o.threads),
                        maxNumTokens = kv,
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
                var availMb = availableMemoryMb()
                // 로드 직후에는 시스템이 아직 다른 앱을 정리하는 중이라 여유 RAM이 잠시 낮게 잡힌다(2026-12-08 S26: kv5120 직후 621MB로
                // CPU로 떨어짐). 잠깐 기다리며 다시 잰다.
                var waited = 0
                while (name == "GPU" && availMb < MIN_AVAIL_AFTER_LOAD_MB && waited < RAM_SETTLE_MS) {
                    Thread.sleep(250); waited += 250
                    availMb = availableMemoryMb()
                }
                if (waited > 0) Log.i(TAG, "GPU kv$kv 로드 뒤 ${waited}ms 기다림, 여유 RAM ${availMb}MB")
                if (name == "GPU" && availMb < MIN_AVAIL_AFTER_LOAD_MB) {
                    e.close()
                    Log.w(TAG, "GPU kv$kv 로드 뒤 여유 RAM ${availMb}MB < ${MIN_AVAIL_AFTER_LOAD_MB}MB, 다음 단계로")
                    last = IllegalStateException("GPU kv$kv: 로드 뒤 여유 RAM ${availMb}MB")
                    continue
                }
                engine = e
                backendName = o.copy(gpu = name == "GPU", maxTokens = kv).label()
                loadSeconds = (System.nanoTime() - t0) / 1e9
                if (name == "GPU" && o.maxTokens == null) prefs.edit().putInt(KEY_GPU_KV, kv).apply()
                Log.i(TAG, "모델 로드: $backendName, ${"%.1f".format(loadSeconds)}초, 여유 RAM ${availMb}MB")
                return name
            } catch (t: Throwable) {
                Log.w(TAG, "$name kv$kv 로드 실패: ${t.message}")
                last = t
            }
        }
        throw IllegalStateException("모델을 올리지 못했습니다: ${last?.message}", last)
    }

    /** onPartial이 있으면 스트리밍으로 받아 지금까지의 원문 전체를 넘긴다. 출력은 sendMessage와 같다(greedy). */
    fun generate(system: String, user: String, onPartial: ((String) -> Unit)? = null,
                 maxOutputTokens: Int = MAX_OUTPUT_TOKENS): Output {
        if (!generating.tryLock()) throw LlmBusyException()
        try {
            return generateLocked(system, user, onPartial, maxOutputTokens)
        } finally {
            generating.unlock()
        }
    }

    private fun generateLocked(system: String, user: String, onPartial: ((String) -> Unit)?, maxOutputTokens: Int): Output {
        val e = checkNotNull(engine) { "모델이 아직 올라가지 않았습니다" }
        val config = ConversationConfig(
            systemInstruction = Contents.of(system),
            samplerConfig = SamplerConfig(topK = 1, topP = 1.0, temperature = 0.0, seed = 0),
            maxOutputToken = maxOutputTokens,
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

    private fun availableMemoryMb(): Long {
        val info = ActivityManager.MemoryInfo()
        (context.getSystemService(Context.ACTIVITY_SERVICE) as ActivityManager).getMemoryInfo(info)
        return info.availMem / (1024 * 1024)
    }

    @Synchronized
    fun close() {
        engine?.close()
        engine = null
    }

    companion object {
        const val MODEL_FILE = "gemma-4-E4B-it.litertlm"
        val DEFAULT = Options(gpu = true, activation = "f32", speculative = "on")
        private const val TAG = "LlmEngine"
        private const val KEY_GPU_KV = "gpu_kv"
        // 입력 + 출력이 들어갈 KV 캐시 크기. 시나리오 기준 입력+출력 최대 약 5,500토큰에 여유를 두어 6,000으로 잡는다.
        // 7,168은 S26 GPU에서 메모리가 모자라 올라가지 않았다(2026-12-01).
        const val MAX_NUM_TOKENS = 6000
        // GPU에서 6000이 올라가지 않거나 여유 RAM이 모자랄 때 쓰는 크기. S26 trend_032에서 PSS 8.0GB, 완료 확인.
        const val GPU_FALLBACK_NUM_TOKENS = 5120
        // 로드 직후 이보다 여유 RAM이 적으면 생성 중 LOW_MEMORY 종료 위험이 크다. S26 측정: 로드 직후 0.66GB → 종료,
        // 0.85GB → 완료(생성 중 최저 0.58GB).
        const val MIN_AVAIL_AFTER_LOAD_MB = 800L
        // 로드 직후 여유 RAM이 기준보다 낮으면 다시 재 보며 기다리는 최대 시간
        const val RAM_SETTLE_MS = 4000
        const val MAX_OUTPUT_TOKENS = 1536
    }
}
