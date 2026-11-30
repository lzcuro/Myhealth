@file:OptIn(ExperimentalMaterial3Api::class)

package com.baymax.demo

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.viewModels
import androidx.compose.animation.animateContentSize
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Tab
import androidx.compose.material3.TabRow
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.tooling.preview.Preview
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

/**
 * 시연·QA 화면. docs/decisions/2026-11-30-emulator-qa-setup.md
 * 탭 "사용자 화면"은 사용자가 보는 결과, "파이프라인"은 ① 데이터 → ② 분석 엔진 → ③ LLM → ④ 검증 → ⑤ 화면의 단계별 상태와 중간 산출물.
 */
class MainActivity : ComponentActivity() {
    private val vm: CoachingViewModel by viewModels()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            BaymaxTheme {
                val state by vm.state.collectAsState()
                AppScreen(
                    state = state,
                    demos = vm.demos,
                    isEmulator = vm.isEmulator,
                    onSource = vm::setSource,
                    onDemo = vm::setDemo,
                    onLlmMode = vm::setLlmMode,
                    onServerUrl = vm::setServerUrl,
                    onProfile = vm::setProfile,
                    onPreload = vm::preloadDeviceModel,
                    onRun = { vm.runCoaching(this) },
                )
            }
        }
    }
}

private val Teal = Color(0xFF0F766E)
private val Good = Color(0xFF15803D)
private val Bad = Color(0xFFB45309)
private val Muted = Color(0xFF64748B)

@Composable
fun BaymaxTheme(content: @Composable () -> Unit) = MaterialTheme(
    colorScheme = lightColorScheme(primary = Teal, secondary = Teal, surface = Color.White, background = Color(0xFFF8FAFC)),
    content = content,
)

@Composable
fun AppScreen(
    state: UiState,
    demos: List<Demo>,
    isEmulator: Boolean,
    onSource: (DataSource) -> Unit = {},
    onDemo: (Int) -> Unit = {},
    onLlmMode: (LlmMode) -> Unit = {},
    onServerUrl: (String) -> Unit = {},
    onProfile: (Profile) -> Unit = {},
    onPreload: () -> Unit = {},
    onRun: () -> Unit = {},
) {
    var tab by rememberSaveable { mutableIntStateOf(0) }
    Scaffold(topBar = {
        TopAppBar(title = { Text("Baymax 식단 코칭", fontWeight = FontWeight.Bold) })
    }) { pad ->
        Column(
            Modifier.padding(pad).fillMaxSize().background(MaterialTheme.colorScheme.background)
                .verticalScroll(rememberScrollState()).padding(horizontal = 16.dp, vertical = 8.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Settings(state, demos, isEmulator, onSource, onDemo, onLlmMode, onServerUrl, onProfile, onPreload)
            Button(onClick = onRun, enabled = !state.running, modifier = Modifier.fillMaxWidth().height(52.dp)) {
                if (state.running) {
                    CircularProgressIndicator(Modifier.size(18.dp), color = Color.White, strokeWidth = 2.dp)
                    Spacer(Modifier.width(8.dp))
                }
                Text(if (state.running) "코칭 중" else "이번 주 식단 코칭 받기", fontSize = 16.sp)
            }
            if (state.status.isNotEmpty()) Text(state.status, color = Muted, fontSize = 13.sp)
            TabRow(selectedTabIndex = tab) {
                Tab(selected = tab == 0, onClick = { tab = 0 }, text = { Text("사용자 화면") })
                Tab(selected = tab == 1, onClick = { tab = 1 }, text = { Text("파이프라인") })
            }
            if (tab == 0) UserTab(state) else PipelineTab(state)
            Spacer(Modifier.height(24.dp))
        }
    }
}

@Composable
private fun Settings(
    state: UiState, demos: List<Demo>, isEmulator: Boolean,
    onSource: (DataSource) -> Unit, onDemo: (Int) -> Unit, onLlmMode: (LlmMode) -> Unit,
    onServerUrl: (String) -> Unit, onProfile: (Profile) -> Unit, onPreload: () -> Unit,
) {
    var open by rememberSaveable { mutableStateOf(true) }
    Card(colors = CardDefaults.cardColors(containerColor = Color.White), modifier = Modifier.animateContentSize()) {
        Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Row(Modifier.fillMaxWidth().clickable { open = !open }, verticalAlignment = Alignment.CenterVertically) {
                Text("설정", fontWeight = FontWeight.Bold, modifier = Modifier.weight(1f))
                Text(
                    "${state.source.label} · ${state.llmMode.label}" + if (isEmulator) " · 에뮬레이터" else "",
                    color = Muted, fontSize = 12.sp,
                )
                Text(if (open) "  ▲" else "  ▼", color = Muted)
            }
            if (!open) return@Column
            Label("데이터")
            ChipRow {
                DataSource.entries.forEach { s ->
                    FilterChip(selected = state.source == s, onClick = { onSource(s) }, label = { Text(s.label) },
                        enabled = !(s == DataSource.SAMSUNG_HEALTH && isEmulator))
                }
            }
            if (isEmulator) Hint("에뮬레이터에는 Samsung Health가 없어 시연 시나리오만 쓸 수 있습니다.")
            if (state.source == DataSource.DEMO) DemoPicker(demos, state.demoIndex, onDemo)

            Label("LLM")
            ChipRow {
                LlmMode.entries.forEach { m ->
                    FilterChip(selected = state.llmMode == m, onClick = { onLlmMode(m) }, label = { Text(m.label) })
                }
            }
            when (state.llmMode) {
                LlmMode.SERVER -> {
                    OutlinedTextField(state.serverUrl, onServerUrl, label = { Text("개발 서버 주소") }, singleLine = true,
                        modifier = Modifier.fillMaxWidth())
                    Hint("시연 데이터에서만 씁니다. 서버: scripts/serve_coaching_llm.py, PC에서 SSH 터널 필요 (README).")
                }
                LlmMode.DEVICE -> {
                    OutlinedButton(onClick = onPreload, enabled = !state.running) { Text("기기 모델 미리 올리기") }
                    if (isEmulator) Hint("에뮬레이터 CPU로는 몇 분 이상 걸립니다. 화면 QA는 재생·개발 서버를 쓰세요.")
                }
                LlmMode.REPLAY -> Hint("PC에서 같은 시나리오로 생성한 출력을 그대로 씁니다. 분석·검증 단계는 실제로 돕니다.")
            }

            Label("프로필")
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                NumberField("성별", state.profile.sex, Modifier.weight(1f), KeyboardType.Text) {
                    onProfile(state.profile.copy(sex = it.trim().uppercase().take(1).ifEmpty { "M" }))
                }
                NumberField("나이", state.profile.age.toString(), Modifier.weight(1f)) {
                    it.toIntOrNull()?.let { a -> onProfile(state.profile.copy(age = a)) }
                }
                NumberField("체중 kg", state.profile.weightKg.toString(), Modifier.weight(1f)) {
                    it.toDoubleOrNull()?.let { w -> onProfile(state.profile.copy(weightKg = w)) }
                }
            }
        }
    }
}

@Composable
private fun DemoPicker(demos: List<Demo>, index: Int, onDemo: (Int) -> Unit) {
    var expanded by remember { mutableStateOf(false) }
    Box {
        OutlinedButton(onClick = { expanded = true }, modifier = Modifier.fillMaxWidth()) {
            Text("${demos[index].id} · ${demos[index].label}", modifier = Modifier.weight(1f))
            Text("▼")
        }
        DropdownMenu(expanded = expanded, onDismissRequest = { expanded = false }) {
            demos.forEachIndexed { i, d ->
                DropdownMenuItem(text = { Text("${d.id} · ${d.label}") }, onClick = { onDemo(i); expanded = false })
            }
        }
    }
}

@Composable
private fun NumberField(label: String, value: String, modifier: Modifier, type: KeyboardType = KeyboardType.Decimal,
                        onChange: (String) -> Unit) {
    var text by remember(value) { mutableStateOf(value) }
    OutlinedTextField(text, { text = it; onChange(it) }, label = { Text(label) }, singleLine = true, modifier = modifier,
        keyboardOptions = KeyboardOptions(keyboardType = type))
}

@Composable private fun Label(t: String) = Text(t, fontSize = 13.sp, fontWeight = FontWeight.SemiBold)
@Composable private fun Hint(t: String) = Text(t, fontSize = 12.sp, color = Muted)

@Composable
private fun ChipRow(content: @Composable () -> Unit) =
    Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) { content() }

// ---------- 사용자 화면 ----------

@Composable
private fun UserTab(state: UiState) {
    val v = state.view
    if (v == null) {
        Hint(if (state.running) "분석 중입니다." else "코칭 버튼을 누르면 결과가 여기에 나옵니다.")
        return
    }
    Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Column {
            Text(v.period, fontSize = 20.sp, fontWeight = FontWeight.Bold)
            Text(v.meta, fontSize = 13.sp, color = Muted)
        }
        SectionCard("지난주 대비") {
            if (!v.compareAvailable) Text("비교할 지난주 기록이 부족해 이번 주만 코칭합니다.")
            else {
                Bullets("나아진 점", v.improved, Good)
                Bullets("아쉬운 점", v.worsened, Bad)
                Bullets("기준 밖 그대로", v.stillOut, Bad)
                Bullets("비교하지 않은 것", v.notCompared, Muted)
                Hint("앱이 계산한 값입니다.")
            }
        }
        when {
            v.summary != null || v.notice != null -> SectionCard("이번 주 코칭") {
                v.summary?.let { Text(it, fontWeight = FontWeight.SemiBold, lineHeight = 22.sp) }
                v.notice?.let { Text(it, color = Bad, fontSize = 13.sp) }
                v.fallback.forEach { Text("• $it", fontSize = 14.sp) }
                if (v.observations.isNotEmpty()) {
                    HorizontalDivider(Modifier.padding(vertical = 4.dp))
                    v.observations.forEach { (title, claim) ->
                        Column {
                            Text(title, fontWeight = FontWeight.SemiBold, fontSize = 14.sp)
                            Text(claim, fontSize = 14.sp, lineHeight = 20.sp)
                        }
                    }
                }
            }
            state.running -> SectionCard("이번 주 코칭") { Hint("코칭 문장을 만드는 중입니다.") }
        }
        if (v.recommendations.isNotEmpty()) SectionCard("이번 주에 해 볼 것") {
            v.recommendations.forEachIndexed { i, r ->
                Row(verticalAlignment = Alignment.Top) {
                    Box(Modifier.size(22.dp).background(Teal, CircleShape), contentAlignment = Alignment.Center) {
                        Text("${i + 1}", color = Color.White, fontSize = 12.sp, fontWeight = FontWeight.Bold)
                    }
                    Spacer(Modifier.width(8.dp))
                    Text(r, fontSize = 14.sp, lineHeight = 20.sp)
                }
            }
        }
        v.groundingLine?.let { Hint("근거 검사: $it") }
    }
}

@Composable
private fun SectionCard(title: String, content: @Composable () -> Unit) {
    Card(colors = CardDefaults.cardColors(containerColor = Color.White), shape = RoundedCornerShape(12.dp)) {
        Column(Modifier.fillMaxWidth().padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text(title, fontWeight = FontWeight.Bold, fontSize = 16.sp)
            content()
        }
    }
}

@Composable
private fun Bullets(title: String, items: List<String>, color: Color) {
    if (items.isEmpty()) return
    Text(title, color = color, fontWeight = FontWeight.SemiBold, fontSize = 14.sp)
    items.forEach { Text("• $it", fontSize = 14.sp) }
}

// ---------- 파이프라인 ----------

@Composable
private fun PipelineTab(state: UiState) {
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        state.stages.forEach { StageCard(it) }
        Hint("실행 기록은 앱 내부 files/runs/에 남습니다 (README: 기록 가져오기).")
    }
}

@Composable
private fun StageCard(s: Stage) {
    var open by remember(s.id) { mutableStateOf(false) }
    val (mark, color) = when (s.status) {
        StageStatus.WAITING -> "○" to Muted
        StageStatus.RUNNING -> "◐" to Teal
        StageStatus.DONE -> "✓" to Good
        StageStatus.FAILED -> "✕" to Color(0xFFDC2626)
    }
    Card(colors = CardDefaults.cardColors(containerColor = Color.White), modifier = Modifier.animateContentSize()) {
        Column(Modifier.fillMaxWidth().padding(12.dp)) {
            Row(Modifier.fillMaxWidth().clickable(enabled = s.details.isNotEmpty()) { open = !open },
                verticalAlignment = Alignment.CenterVertically) {
                Text(mark, color = color, fontSize = 18.sp, fontWeight = FontWeight.Bold)
                Spacer(Modifier.width(8.dp))
                Column(Modifier.weight(1f)) {
                    Text(s.id.title, fontWeight = FontWeight.Bold)
                    Text(s.summary.ifEmpty { s.id.what }, fontSize = 12.sp, color = Muted)
                }
                s.seconds?.let { Text("${"%.1f".format(it)}s", fontSize = 12.sp, color = Muted) }
                if (s.details.isNotEmpty()) Text(if (open) " ▲" else " ▼", color = Muted)
            }
            if (open) s.details.forEach { (label, text) -> Detail(label, text) }
        }
    }
}

@Composable
private fun Detail(label: String, text: String) {
    var full by remember(label, text) { mutableStateOf(false) }
    val long = text.length > 600
    Column(Modifier.padding(top = 8.dp)) {
        Text(label, fontSize = 12.sp, fontWeight = FontWeight.SemiBold, color = Teal)
        SelectionContainer {
            Text(if (long && !full) text.take(600) + " …" else text.ifEmpty { "(없음)" },
                fontFamily = FontFamily.Monospace, fontSize = 11.sp, lineHeight = 15.sp,
                modifier = Modifier.fillMaxWidth().background(Color(0xFFF1F5F9), RoundedCornerShape(6.dp)).padding(8.dp))
        }
        if (long) TextButton(onClick = { full = !full }) { Text(if (full) "접기" else "전체 보기 (${text.length}자)", fontSize = 12.sp) }
    }
}

// ---------- 미리보기 (Android Studio에서 바로 보고 고친다) ----------

private val previewState = UiState(
    status = "완료: 엔진 1.2초 · LLM 0.0초 (재생)",
    view = CoachingView(
        period = "2026-10-21 ~ 2026-10-27",
        meta = "시연 trend_032 · 기록 59건 · 두 끼 이상 기록한 날 7일 · 식단 점수 92점",
        compareAvailable = true,
        improved = listOf("식단 점수: 75점 → 92점 (두 주 연속 나아짐)", "나트륨 참조 기준을 넘은 날: 7일 중 7일 → 7일 중 0일"),
        worsened = listOf("단백질 하루 평균: 89.6g → 49.3g (기준보다 낮음)"),
        stillOut = listOf("탄수화물 에너지 비율: 46.4% → 74.5% (기준보다 높음)"),
        notCompared = emptyList(),
        summary = "식단 점수가 지난주 75점에서 이번 주 92점으로 늘었고, 나트륨 기준을 넘은 날은 7일에서 0일로 줄었습니다.",
        observations = listOf("단백질 감소" to "단백질 하루 평균이 지난주 89.6g에서 이번 주 49.3g으로 줄었습니다."),
        recommendations = listOf("토스트 2장만 기록된 아침에 달걀이나 그릭요거트를 더해 보세요.", "10월 24일 점심 흰쌀밥 큰 공기는 밥 양을 줄여 보세요."),
        groundingLine = "모든 수치가 앱 계산값과 맞습니다.",
    ),
    stages = listOf(
        Stage(StageId.DATA, StageStatus.DONE, 0.1, "시연 trend_032 · 식단 기록 172건"),
        Stage(StageId.ENGINE, StageStatus.DONE, 1.2, "insight 4개 · 주간 비교 있음 · 추천 재료 3개", listOf("insight" to "ins-01 ENERGY_SHARE_OUT_OF_REFERENCE")),
        Stage(StageId.LLM, StageStatus.RUNNING, null, "개발 서버 생성 중… 12초"),
        Stage(StageId.VERIFY), Stage(StageId.USER),
    ),
)

@Preview(showBackground = true, heightDp = 1400)
@Composable
private fun PreviewUser() = BaymaxTheme { AppScreen(previewState, listOf(Demo("trend_032", "섞인 변화")), isEmulator = true) }

@Preview(showBackground = true, heightDp = 900)
@Composable
private fun PreviewPipeline() = BaymaxTheme {
    Column(Modifier.padding(16.dp)) { PipelineTab(previewState) }
}
