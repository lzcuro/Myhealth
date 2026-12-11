@file:OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)

package com.baymax.demo

import android.content.Intent
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.viewModels
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.animateContentSize
import androidx.compose.animation.expandVertically
import androidx.compose.animation.fadeIn
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.border
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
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
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.tooling.preview.Preview
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

/**
 * 시연·QA 화면. docs/decisions/2026-11-30-emulator-qa-setup.md
 * 탭 "사용자 화면"은 사용자가 보는 결과, "파이프라인"은 ① 데이터 → ② 분석 엔진 → ③ LLM → ④ 검증 → ⑤ 화면의 단계별 상태와 중간 산출물.
 */
class MainActivity : ComponentActivity() {
    private val vm: CoachingViewModel by viewModels()

    fun vmRunBatch() = vm.runDemoBatch(this)
    fun vmRunBench(o: LlmEngine.Options, repeat: Int) = vm.runBench(this, o, repeat)

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        if (BuildConfig.ADMIN) startBatchIfAsked(intent)
        else if (intent.getBooleanExtra("hydration_now", false)) HydrationNotifier.runNow(this)
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (!BuildConfig.ADMIN) {
            // 사용자 앱 (user flavor): 기록 달력 → 주 고르기 → 코칭. 설정·파이프라인은 보이지 않는다
            if (savedInstanceState == null) vm.setUserSource(DataSource.SAMSUNG_HEALTH.takeUnless { vm.isEmulator } ?: DataSource.DEMO)
            // 기기 모델은 앱을 열 때 올리지 않는다. 식단·상담 화면에 들어가면 올린다(UserApp). 2026-12-08 S26 측정:
            // 열자마자 올리면 GPU 메모리 약 7GB를 잡는 동안 시스템이 다른 앱을 수십 개 종료해 첫 화면이 끊겼다
            // 수분 알림: 30분마다 엔진이 판정한다(알림 권한이 없으면 작업자가 아무것도 올리지 않는다)
            HydrationNotifier.schedule(this)
            if (intent?.getBooleanExtra("hydration_now", false) == true) HydrationNotifier.runNow(this)
            setContent { BaymaxTheme { UserApp(vm, this) } }
            return
        }
        if (savedInstanceState == null) startBatchIfAsked(intent)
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

private fun MainActivity.startBatchIfAsked(intent: Intent?) {
    if (intent?.getBooleanExtra("batch_demos", false) == true) vmRunBatch()
    if (intent?.getBooleanExtra("bench", false) == true) vmRunBench(
        LlmEngine.Options(
            gpu = intent.getBooleanExtra("gpu", false),
            threads = intent.getIntExtra("threads", 0).takeIf { it > 0 },
            activation = intent.getStringExtra("act"),
            speculative = intent.getStringExtra("spec"),
            maxTokens = intent.getIntExtra("max_tokens", 0).takeIf { it > 0 },
            prefix = intent.getBooleanExtra("prefix", true),
        ),
        repeat = intent.getIntExtra("repeat", 1),
    )
}

internal val Teal = Color(0xFF0F766E)
internal val Good = Color(0xFF15803D)
internal val Bad = Color(0xFFB45309)
internal val Muted = Color(0xFF64748B)
internal val TealSoft = Color(0xFFCCFBF1)

@Composable
fun BaymaxTheme(content: @Composable () -> Unit) = MaterialTheme(
    colorScheme = lightColorScheme(
        primary = Teal, secondary = Teal, surface = Color.White, background = Color(0xFFF8FAFC),
        // 선택된 칩 배경. 기본값(보라)이 앱 색과 어긋나 청록 계열로 맞춘다
        secondaryContainer = TealSoft, onSecondaryContainer = Color(0xFF134E4A),
    ),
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
    onPreload: (Boolean) -> Unit = {},
    onRun: () -> Unit = {},
) {
    var tab by rememberSaveable { mutableIntStateOf(0) }
    var settingsOpen by rememberSaveable { mutableStateOf(true) }
    // 한 번 펼친 코칭은 탭을 오가도 다시 타이핑하지 않는다
    var revealed by remember { mutableStateOf(setOf<Int>()) }
    val scroll = rememberScrollState()
    val scope = rememberCoroutineScope()
    // 코칭을 누르면 설정을 접고 결과(사용자 화면)가 첫 화면에 보이게 한다
    val run = {
        settingsOpen = false
        tab = 0
        scope.launch { scroll.animateScrollTo(0) }
        onRun()
    }
    Scaffold(topBar = {
        TopAppBar(title = { Text("Baymax 식단 코칭", fontWeight = FontWeight.Bold) })
    }) { pad ->
        Column(
            Modifier.padding(pad).fillMaxSize().background(MaterialTheme.colorScheme.background)
                .verticalScroll(scroll).padding(horizontal = 16.dp, vertical = 8.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Settings(state, demos, isEmulator, settingsOpen, { settingsOpen = !settingsOpen },
                onSource, onDemo, onLlmMode, onServerUrl, onProfile, onPreload)
            Button(onClick = run, enabled = !state.running, modifier = Modifier.fillMaxWidth().height(52.dp)) {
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
            if (tab == 0) UserTab(state, revealed) { revealed = revealed + it } else PipelineTab(state)
            Spacer(Modifier.height(24.dp))
        }
    }
}

@Composable
private fun Settings(
    state: UiState, demos: List<Demo>, isEmulator: Boolean, open: Boolean, onToggle: () -> Unit,
    onSource: (DataSource) -> Unit, onDemo: (Int) -> Unit, onLlmMode: (LlmMode) -> Unit,
    onServerUrl: (String) -> Unit, onProfile: (Profile) -> Unit, onPreload: (Boolean) -> Unit,
) {
    Card(colors = CardDefaults.cardColors(containerColor = Color.White), modifier = Modifier.animateContentSize()) {
        Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Row(Modifier.fillMaxWidth().clickable(onClick = onToggle), verticalAlignment = Alignment.CenterVertically) {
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
                    ChipRow {
                        OutlinedButton(onClick = { onPreload(true) }, enabled = !state.running) { Text("기기 모델 미리 올리기 (GPU)") }
                        OutlinedButton(onClick = { onPreload(false) }, enabled = !state.running) { Text("CPU로 올리기 (비교)") }
                    }
                    Hint("기본은 GPU(FLOAT32 연산·추측 디코딩)입니다. GPU를 못 쓰면 CPU로 올립니다.")
                    if (isEmulator) Hint("에뮬레이터 CPU로는 몇 분 이상 걸립니다. 화면 QA는 재생·개발 서버를 쓰세요.")
                }
                LlmMode.REPLAY -> Hint("PC에서 같은 시나리오로 생성한 출력을 그대로 씁니다. 분석·검증 단계는 실제로 돕니다.")
            }

            Label("프로필")
            ChipRow {
                listOf("M" to "남성", "F" to "여성").forEach { (code, label) ->
                    FilterChip(selected = state.profile.sex == code, onClick = { onProfile(state.profile.copy(sex = code)) },
                        label = { Text(label) })
                }
            }
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                NumberField("나이", state.profile.age.toString(), Modifier.weight(1f)) {
                    it.toIntOrNull()?.let { a -> onProfile(state.profile.copy(age = a)) }
                }
                NumberField("체중 kg", state.profile.weightKg.toString(), Modifier.weight(1f), KeyboardType.Decimal) {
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
private fun NumberField(label: String, value: String, modifier: Modifier, type: KeyboardType = KeyboardType.Number,
                        onChange: (String) -> Unit) {
    var text by remember(value) { mutableStateOf(value) }
    OutlinedTextField(text, { text = it; onChange(it) }, label = { Text(label) }, singleLine = true, modifier = modifier,
        keyboardOptions = KeyboardOptions(keyboardType = type))
}

@Composable internal fun Label(t: String) = Text(t, fontSize = 13.sp, fontWeight = FontWeight.SemiBold)
@Composable internal fun Hint(t: String) = Text(t, fontSize = 12.sp, color = Muted)

@Composable
private fun ChipRow(content: @Composable () -> Unit) =
    // 화면 폭이 좁거나 글꼴이 크면(S25 기본 글꼴 크기) 다음 줄로 넘긴다. 가로 스크롤이면 마지막 칩이 잘려 안 보였다
    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) { content() }

// ---------- 사용자 화면 ----------

/** 검증된 문장을 펼치는 속도(글자/초). Gemini·토스처럼 읽는 속도보다 조금 빠르게. */
private const val REVEAL_CPS = 110

@Composable
internal fun UserTab(state: UiState, revealed: Set<Int> = emptySet(), onRevealed: (Int) -> Unit = {}) {
    val v = state.view
    val live = state.live
    if (v == null) {
        if (live != null) LiveProgressCard(live, state.llmMode == LlmMode.DEVICE)
        else Hint("코칭 버튼을 누르면 결과가 여기에 나옵니다.")
        return
    }
    // 글자 단위로 펼칠 문장들(Grounding 통과본만). 순서: 요약 → 살펴본 점(제목·본문) → 해 볼 것
    val segments = buildList {
        v.summary?.let { add(it) }
        v.observations.forEach { (t, c) -> add(t); add(c) }
        addAll(v.recommendations)
    }
    val key = segments.hashCode()
    val total = segments.sumOf { it.length }.toFloat()
    val animate = live == null && v.summary != null && key !in revealed
    val clock = remember(key) { Animatable(if (animate) 0f else total) }
    LaunchedEffect(key, animate) {
        if (animate) {
            clock.animateTo(total, tween((total * 1000 / REVEAL_CPS).toInt().coerceIn(600, 9000), easing = LinearEasing))
            onRevealed(key)
        }
    }
    var offset = 0
    /** 이 문장을 지금 보여 줄 만큼. 아직 차례가 아니면 null(자리도 차지하지 않는다). */
    fun shown(text: String): String? {
        val start = offset
        offset += text.length
        val n = (clock.value - start).toInt().coerceIn(0, text.length)
        return when {
            n == 0 && text.isNotEmpty() -> null
            n < text.length -> text.take(n) + "▍"
            else -> text
        }
    }
    val revealing = clock.value < total

    Column(verticalArrangement = Arrangement.spacedBy(12.dp), modifier = Modifier.animateContentSize()) {
        Column {
            Text(v.period, fontSize = 20.sp, fontWeight = FontWeight.Bold)
            Text(v.meta, fontSize = 13.sp, color = Muted)
        }
        if (live != null) LiveProgressCard(live, state.llmMode == LlmMode.DEVICE)
        when {
            // 생성·검증 중: 검증 전 문장은 보여 주지 않고 자리만 잡아 둔다
            live != null && v.summary == null && v.fallback.isEmpty() -> SectionCard("이번 주 코칭") { SkeletonLines(4) }
            v.summary != null || v.notice != null -> SectionCard("이번 주 코칭") {
                v.summary?.let { s ->
                    shown(s)?.let {
                        Text(it, fontSize = 15.sp, fontWeight = FontWeight.Medium, lineHeight = 23.sp,
                            modifier = Modifier.fillMaxWidth().background(Color(0xFFF0FDFA), RoundedCornerShape(8.dp)).padding(12.dp))
                    }
                }
                v.notice?.let { Text(it, color = Bad, fontSize = 13.sp) }
                v.fallback.forEach { Text("• $it", fontSize = 14.sp) }
                if (v.observations.isNotEmpty()) {
                    val parts = v.observations.map { (t, c) -> shown(t) to shown(c) }
                    if (parts.any { it.first != null }) HorizontalDivider(Modifier.padding(vertical = 4.dp))
                    parts.forEach { (t, c) ->
                        if (t != null) Column {
                            Text(t, fontWeight = FontWeight.SemiBold, fontSize = 14.sp)
                            c?.let { Text(it, fontSize = 14.sp, lineHeight = 20.sp) }
                        }
                    }
                }
            }
        }
        if (v.recommendations.isNotEmpty()) {
            val recs = v.recommendations.map { shown(it) }
            if (recs.any { it != null }) SectionCard("이번 주에 해 볼 것") {
                recs.forEachIndexed { i, r ->
                    if (r != null) Row(verticalAlignment = Alignment.Top) {
                        Box(Modifier.size(22.dp).background(Teal, CircleShape), contentAlignment = Alignment.Center) {
                            Text("${i + 1}", color = Color.White, fontSize = 12.sp, fontWeight = FontWeight.Bold)
                        }
                        Spacer(Modifier.width(8.dp))
                        Text(r, fontSize = 14.sp, lineHeight = 20.sp)
                    }
                }
            }
        }
        if (!revealing) v.groundingLine?.let { Hint("근거 검사: $it") }
        // 엔진 값 차트: 코칭 문장이 담지 못한 세부(기준을 넘은 날, 3주 흐름, 비율과 참조 범위).
        // AI 코칭이 다 펼쳐진 뒤에 이어서 보여 준다(코칭이 먼저 읽히도록). LLM이 실패하면 대체 화면과 함께 바로 보인다
        AnimatedVisibility(visible = v.visuals.isNotEmpty() && live == null && !revealing,
            enter = fadeIn(tween(500)) + expandVertically(tween(500))) {
            Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Text("한눈에 보기", fontSize = 18.sp, fontWeight = FontWeight.Bold, modifier = Modifier.padding(top = 8.dp, start = 4.dp))
                v.visuals.forEach { VisualCardView(it) }
            }
        }
        // 엔진 값. 코칭이 진행 카드 자리에서 바로 펼쳐지도록 아래에 둔다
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
    }
}

/** 지금 어느 단계인지. 끝난 단계 ✓, 지금 단계는 돌아가는 표시와 세부 문구, 남은 단계는 흐리게. */
@Composable
internal fun LiveProgressCard(live: Live, onDevice: Boolean) {
    var now by remember { mutableStateOf(System.currentTimeMillis()) }
    LaunchedEffect(live.step, live.rewriting) {
        while (true) {
            now = System.currentTimeMillis(); delay(500)
        }
    }
    val pulse by rememberInfiniteTransition(label = "pulse").animateFloat(
        0.45f, 1f, infiniteRepeatable(tween(900), RepeatMode.Reverse), label = "pulse")
    Card(colors = CardDefaults.cardColors(containerColor = Color.White), shape = RoundedCornerShape(16.dp),
        modifier = Modifier.fillMaxWidth().border(1.dp, TealSoft, RoundedCornerShape(16.dp))) {
        Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Text(if (live.rewriting) "코칭을 다듬고 있어요" else "이번 주 코칭을 준비하고 있어요",
                fontWeight = FontWeight.Bold, fontSize = 16.sp)
            LiveStep.entries.forEach { step ->
                val order = step.ordinal.compareTo(live.step.ordinal)
                Row(verticalAlignment = Alignment.Top) {
                    Box(Modifier.padding(top = 1.dp).size(20.dp), contentAlignment = Alignment.Center) {
                        when {
                            order < 0 -> Box(Modifier.size(20.dp).background(Teal, CircleShape), contentAlignment = Alignment.Center) {
                                Text("✓", color = Color.White, fontSize = 11.sp, fontWeight = FontWeight.Bold)
                            }
                            order == 0 -> CircularProgressIndicator(Modifier.size(18.dp), color = Teal, strokeWidth = 2.dp)
                            else -> Box(Modifier.size(14.dp).border(1.5.dp, Color(0xFFCBD5E1), CircleShape))
                        }
                    }
                    Spacer(Modifier.width(10.dp))
                    Column(Modifier.weight(1f)) {
                        Text(step.title, fontSize = 14.sp,
                            fontWeight = if (order == 0) FontWeight.SemiBold else FontWeight.Normal,
                            color = if (order > 0) Color(0xFF94A3B8) else Color.Unspecified)
                        if (order == 0) {
                            val sec = ((now - live.startedAtMs) / 1000).coerceAtLeast(0)
                            Text(live.detail + if (sec >= 3) " · ${sec}초" else "", fontSize = 13.sp, color = Teal,
                                modifier = Modifier.alpha(pulse))
                        }
                    }
                }
            }
            if (onDevice && live.step == LiveStep.WRITE) Hint("코칭은 이 휴대폰 안에서만 만들어요. 1분쯤 걸려요.")
        }
    }
}

/** 생성 중 자리표시. 흐린 막대가 천천히 밝아졌다 어두워진다. */
@Composable
internal fun SkeletonLines(n: Int) {
    val a by rememberInfiniteTransition(label = "skeleton").animateFloat(
        0.35f, 0.8f, infiniteRepeatable(tween(1000), RepeatMode.Reverse), label = "skeleton")
    Column(verticalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.alpha(a)) {
        repeat(n) { i ->
            Box(Modifier.fillMaxWidth(if (i == n - 1) 0.6f else 1f).height(14.dp)
                .background(Color(0xFFE2E8F0), RoundedCornerShape(7.dp)))
        }
    }
}

@Composable
internal fun SectionCard(title: String, content: @Composable () -> Unit) {
    Card(colors = CardDefaults.cardColors(containerColor = Color.White), shape = RoundedCornerShape(12.dp)) {
        Column(Modifier.fillMaxWidth().padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text(title, fontWeight = FontWeight.Bold, fontSize = 16.sp)
            content()
        }
    }
}

@Composable
internal fun Bullets(title: String, items: List<String>, color: Color) {
    if (items.isEmpty()) return
    Text(title, color = color, fontWeight = FontWeight.SemiBold, fontSize = 14.sp, modifier = Modifier.padding(top = 4.dp))
    items.forEach {
        Row(verticalAlignment = Alignment.Top) {
            Box(Modifier.padding(top = 7.dp).size(6.dp).background(color, CircleShape))
            Spacer(Modifier.width(8.dp))
            Text(it, fontSize = 14.sp, lineHeight = 20.sp)
        }
    }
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

@Preview(showBackground = true, heightDp = 1000)
@Composable
private fun PreviewLive() = BaymaxTheme {
    Column(Modifier.padding(16.dp)) {
        UserTab(previewState.copy(
            running = true,
            view = previewState.view?.copy(summary = null, observations = emptyList(), recommendations = emptyList(), groundingLine = null),
            live = Live(LiveStep.WRITE, "살펴본 점 2번째를 쓰고 있어요", System.currentTimeMillis() - 41_000),
            llmMode = LlmMode.DEVICE,
        ))
    }
}
