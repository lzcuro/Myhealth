package com.baymax.demo

import android.content.Context
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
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

    /** assets/baymax_root(config/, data/catalog/)를 앱 저장소에 풀고 Python에 위치를 알려 준다. */
    fun init(): JSONObject {
        root.deleteRecursively()
        copyAssetDir("baymax_root", root)
        return JSONObject(bridge.callAttr("init", root.absolutePath).toString())
    }

    fun prepare(sdkJson: File, todayIso: String, profile: Profile, workDir: File): JSONObject =
        JSONObject(
            bridge.callAttr(
                "prepare", root.absolutePath, sdkJson.absolutePath, todayIso,
                profile.sex, profile.age, profile.weightKg, workDir.absolutePath
            ).toString()
        )

    fun finish(workDir: File, outputText: String): JSONObject =
        JSONObject(bridge.callAttr("finish", workDir.absolutePath, outputText).toString())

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
