package com.baymax.demo

import android.graphics.Typeface
import android.os.Bundle
import android.text.InputType
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.widget.ArrayAdapter
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.Spinner
import android.widget.TextView
import androidx.appcompat.app.AppCompatActivity
import androidx.lifecycle.lifecycleScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.format.DateTimeFormatter

/**
 * 시연 화면: 식단 코칭 버튼 → 3주 분석·주간 비교(엔진) → LLM 코칭 → Grounding → 결과.
 * docs/decisions/2026-11-29-s25-demo-app.md
 */
class MainActivity : AppCompatActivity() {

    private val pipeline by lazy { PythonPipeline(applicationContext) }
    private val llm by lazy { LlmEngine(applicationContext) }
    private var pythonReady = false
    private var busy = false

    private lateinit var status: TextView
    private lateinit var result: LinearLayout
    private lateinit var sexInput: EditText
    private lateinit var ageInput: EditText
    private lateinit var weightInput: EditText
    private lateinit var demoSpinner: Spinner

    private val demos = listOf(
        "trend_032" to "섞인 변화: 점수·나트륨 나아짐, 단백질 나빠짐",
        "trend_002" to "3주 동안 계속 나아짐",
        "trend_037" to "저탄수 식단 주 → 라면 주",
        "trend_036" to "도시락 주 → 야근 주",
        "trend_048" to "첫 주 사용자 (비교 없음)",
    )

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(buildLayout())
        val model = llm.modelFile()
        status.text = if (model.isFile) "모델 파일 확인: ${model.name} (${model.length() / 1_000_000} MB)"
        else "모델 파일이 없습니다. PC에서 adb push로 넣어 주세요:\n${model.absolutePath}"
    }

    override fun onDestroy() {
        llm.close()
        super.onDestroy()
    }

    // ---------- 동작 ----------

    private fun profile() = Profile(
        sex = sexInput.text.toString().trim().uppercase().ifEmpty { "M" },
        age = ageInput.text.toString().toIntOrNull() ?: 30,
        weightKg = weightInput.text.toString().toDoubleOrNull() ?: 70.0,
    )

    private fun loadModel() = runTask("모델을 올리는 중 (10~30초)") {
        val backend = llm.load()
        "모델 준비 완료: $backend, ${"%.1f".format(llm.loadSeconds)}초"
    }

    private fun coachMyRecords() = runTask("Samsung Health에서 최근 21일 식단을 읽는 중") {
        val file = File(filesDir, "work/samsung-health-21d.json")
        when (val r = HealthReader(this).readNutrition(21, file)) {
            is HealthReader.Result.NoPermission -> "식단 읽기 권한이 없습니다. Samsung Health에서 허용해 주세요."
            is HealthReader.Result.Ok -> coach(r.file, LocalDate.now().toString(), "내 기록 ${r.count}건")
        }
    }

    private fun coachDemo() {
        val (id, label) = demos[demoSpinner.selectedItemPosition]
        runTask("시연 데이터를 준비하는 중: $label") {
            val file = File(filesDir, "work/demo_$id.json")
            file.parentFile?.mkdirs()
            assets.open("demo/$id.json").use { input -> file.outputStream().use { input.copyTo(it) } }
            // 합성 시나리오의 이번 주는 2026-10-21 ~ 2026-10-27이다
            coach(file, "2026-10-27", "시연 데이터 $id")
        }
    }

    /** 백그라운드에서 전체 파이프라인을 돈다. 반환값은 마지막 상태 문장. */
    private suspend fun coach(sdkJson: File, today: String, source: String): String {
        if (!pythonReady) {
            setStatus("분석 엔진(Python)을 준비하는 중")
            pipeline.init()
            pythonReady = true
        }
        if (!llm.isLoaded) {
            setStatus("모델을 올리는 중 (10~30초)")
            llm.load()
        }
        val workDir = File(filesDir, "work/run")
        val t0 = System.nanoTime()
        val prepared = pipeline.prepare(sdkJson, today, profile(), workDir)
        val engineSeconds = (System.nanoTime() - t0) / 1e9
        withContext(Dispatchers.Main) { renderEngine(prepared, source) }

        val ticker = startTicker("코칭 문장을 만드는 중")
        val output = try {
            llm.generate(prepared.getString("system"), prepared.getString("user"))
        } finally {
            ticker.cancel()
        }
        val finished = pipeline.finish(workDir, output.text)
        withContext(Dispatchers.Main) { renderCoaching(finished, output) }
        saveRunLog(source, today, prepared, output, finished, engineSeconds)
        return "완료: 엔진 ${"%.1f".format(engineSeconds)}초, 생성 ${"%.1f".format(output.seconds)}초 " +
            "(${llm.backendName}, 종료 ${output.finishReason ?: "-"})"
    }

    private fun runTask(start: String, block: suspend () -> String) {
        if (busy) return
        busy = true
        status.text = start
        lifecycleScope.launch(Dispatchers.IO) {
            val message = runCatching { block() }.getOrElse { "오류: ${it.javaClass.simpleName}: ${it.message}" }
            withContext(Dispatchers.Main) {
                status.text = message
                busy = false
            }
        }
    }

    private suspend fun setStatus(text: String) = withContext(Dispatchers.Main) { status.text = text }

    private fun startTicker(label: String): Job = lifecycleScope.launch(Dispatchers.Main) {
        val t0 = System.nanoTime()
        while (isActive) {
            status.text = "$label… ${((System.nanoTime() - t0) / 1e9).toInt()}초 (${llm.backendName})"
            delay(1000)
        }
    }

    private fun saveRunLog(source: String, today: String, prepared: JSONObject, output: LlmEngine.Output,
                           finished: JSONObject, engineSeconds: Double) {
        val stamp = LocalDateTime.now().format(DateTimeFormatter.ofPattern("yyyyMMdd_HHmmss"))
        val log = JSONObject()
            .put("source", source).put("today", today)
            .put("backend", llm.backendName).put("load_s", llm.loadSeconds)
            .put("engine_s", engineSeconds).put("generate_s", output.seconds)
            .put("finish_reason", output.finishReason)
            .put("model_file", llm.modelFile().name).put("model_bytes", llm.modelFile().length())
            .put("prepared", prepared).put("output_text", output.text).put("finished", finished)
        File(filesDir, "runs").apply { mkdirs() }.resolve("$stamp.json").writeText(log.toString(2))
    }

    // ---------- 화면 ----------

    private fun renderEngine(p: JSONObject, source: String) {
        result.removeAllViews()
        val period = p.getJSONObject("period")
        heading("${period.getString("start_date")} ~ ${period.getString("end_date")}")
        body("$source · 기록 ${p.getInt("record_count")}건 · 주요 끼니 두 끼 이상 기록한 날 ${p.getInt("eligible_days")}일" +
            (if (p.isNull("score")) "" else " · 식단 점수 ${p.get("score")}점"))
        val cards = p.getJSONObject("cards")
        if (!cards.getBoolean("available")) {
            heading("지난주 대비")
            body("비교할 지난주 기록이 부족해 이번 주만 코칭합니다.")
            return
        }
        heading("지난주 대비 (앱 계산)")
        listSection("나아진 점", cards.getJSONArray("improved"))
        listSection("아쉬운 점", cards.getJSONArray("worsened"))
        listSection("기준 밖 그대로", cards.getJSONArray("still_out"))
        listSection("비교하지 않은 것", cards.getJSONArray("not_compared"))
    }

    private fun renderCoaching(f: JSONObject, output: LlmEngine.Output) {
        heading("코칭 (온디바이스 LLM)")
        if (!f.getBoolean("ok")) {
            body("모델 출력을 읽지 못해 앱 판정만 보여 드립니다.")
            fallback(f)
        } else {
            val d = f.getJSONObject("draft")
            val summary = d.optString("summary")
            if (summary.isNotBlank()) body(summary, bold = true) else {
                body("요약 문장이 근거 검사에서 지워졌습니다.")
                fallback(f)
            }
            val obs = d.optJSONArray("observations") ?: JSONArray()
            if (obs.length() > 0) heading("관찰")
            for (i in 0 until obs.length()) {
                val o = obs.getJSONObject(i)
                body("• ${o.optString("title")}: ${o.optString("claim")}")
            }
            val recs = d.optJSONArray("recommendations") ?: JSONArray()
            if (recs.length() > 0) heading("이번 주 추천")
            for (i in 0 until recs.length()) body("${i + 1}. ${recs.getJSONObject(i).optString("action")}")
            val removed = f.getJSONObject("grounding").getJSONArray("removed")
            heading("근거 검사")
            body(if (removed.length() == 0) "모든 수치가 앱 계산값과 맞습니다."
                 else "근거 없는 수치가 있는 문장 ${removed.length()}개를 지웠습니다.")
        }
        val raw = TextView(this).apply {
            text = output.text
            textSize = 11f
            typeface = Typeface.MONOSPACE
            visibility = View.GONE
        }
        result.addView(Button(this).apply {
            text = "모델 원문 보기"
            setOnClickListener { raw.visibility = if (raw.visibility == View.GONE) View.VISIBLE else View.GONE }
        })
        result.addView(raw)
    }

    private fun fallback(f: JSONObject) {
        val lines = f.optJSONObject("fallback")?.optJSONArray("lines") ?: return
        for (i in 0 until lines.length()) body("• ${lines.getString(i)}")
    }

    private fun listSection(title: String, items: JSONArray) {
        if (items.length() == 0) return
        body(title, bold = true)
        for (i in 0 until items.length()) body("  • ${items.getString(i)}")
    }

    private fun heading(text: String) = result.addView(TextView(this).apply {
        this.text = text
        textSize = 18f
        setTypeface(typeface, Typeface.BOLD)
        setPadding(0, 32, 0, 8)
    })

    private fun body(text: String, bold: Boolean = false) = result.addView(TextView(this).apply {
        this.text = text
        textSize = 15f
        if (bold) setTypeface(typeface, Typeface.BOLD)
        setPadding(0, 4, 0, 4)
    })

    private fun buildLayout(): View {
        val column = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(40, 40, 40, 80)
        }
        column.addView(TextView(this).apply {
            text = "Baymax 식단 코칭 (S25 시연)"
            textSize = 22f
            setTypeface(typeface, Typeface.BOLD)
        })
        status = TextView(this).apply { textSize = 14f; setPadding(0, 16, 0, 16) }
        column.addView(status)

        val profileRow = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        sexInput = field("성별 M/F", "M", InputType.TYPE_CLASS_TEXT)
        ageInput = field("나이", "30", InputType.TYPE_CLASS_NUMBER)
        weightInput = field("체중 kg", "70", InputType.TYPE_CLASS_NUMBER or InputType.TYPE_NUMBER_FLAG_DECIMAL)
        listOf(sexInput, ageInput, weightInput).forEach {
            profileRow.addView(it, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
        }
        column.addView(profileRow)

        column.addView(Button(this).apply { text = "모델 불러오기"; setOnClickListener { loadModel() } })
        column.addView(Button(this).apply {
            text = "내 삼성 헬스 기록으로 코칭 (최근 21일)"
            setOnClickListener { coachMyRecords() }
        })
        demoSpinner = Spinner(this).apply {
            adapter = ArrayAdapter(this@MainActivity, android.R.layout.simple_spinner_dropdown_item, demos.map { it.second })
        }
        column.addView(demoSpinner)
        column.addView(Button(this).apply { text = "시연 데이터로 코칭"; setOnClickListener { coachDemo() } })

        result = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        column.addView(result)
        return ScrollView(this).apply { addView(column, MATCH_PARENT, WRAP_CONTENT) }
    }

    private fun field(hint: String, value: String, type: Int) = EditText(this).apply {
        this.hint = hint
        setText(value)
        inputType = type
    }
}
