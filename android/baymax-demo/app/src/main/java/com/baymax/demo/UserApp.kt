@file:OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)

package com.baymax.demo

import android.Manifest
import android.app.Activity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.compose.BackHandler
import androidx.compose.animation.animateContentSize
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.delay
import java.time.LocalDate
import java.time.format.DateTimeFormatter
import java.time.format.TextStyle
import java.util.Locale

/**
 * 사용자 앱(user flavor). docs/decisions/2026-11-30-user-app-flavor.md
 * 홈: Samsung Health 연결 상태 → 주별 기록 달력(요일마다 아침·점심·저녁 기록 표시, 날을 누르면 그날 기록) → 주 고르기 → 코칭.
 * 결과: 진행 단계 카드와 검증된 문장 펼치기(MainActivity.kt의 UserTab을 그대로 쓴다).
 * 화면의 숫자는 Python이 센 값(주별 기록 일수)이나 Samsung Health 원문(기록된 열량), 엔진·Grounding 통과 문장뿐이다.
 */
@Composable
fun UserApp(vm: CoachingViewModel, activity: Activity) {
    val state by vm.state.collectAsState()
    // today | home(식단) | result | chat. 상담에서 돌아오면 들어오기 전 화면으로 간다
    var screen by rememberSaveable { mutableStateOf("today") }
    var chatFrom by rememberSaveable { mutableStateOf("today") }
    var revealed by remember { mutableStateOf(setOf<Int>()) }

    LaunchedEffect(state.source) {
        if (state.calendar == null && !state.calendarLoading) vm.loadCalendar(activity)
    }
    // 기기 모델은 코칭·상담에만 쓴다. 그 화면에 들어오고, 첫 데이터 읽기가 끝난 뒤에 미리 올린다
    LaunchedEffect(screen, state.calendarLoading, state.todayLoading) {
        if (screen != "today" && !state.calendarLoading && !state.todayLoading) vm.warmUpDeviceModel()
    }
    // 취향 답을 들고 위치 권한을 묻는다. 거절해도 메뉴 추천은 돈다(매장 단계만 건너뜀)
    var pendingAnswers by remember { mutableStateOf<Pair<Map<String, String>, Map<String, String>>?>(null) }
    val locationLauncher = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) {
        val (picked, defaults) = pendingAnswers ?: (emptyMap<String, String>() to emptyMap())
        pendingAnswers = null
        vm.submitMenuAnswers(activity, picked, defaults)
    }
    BackHandler(enabled = screen == "result" && !state.running) { screen = "home" }
    BackHandler(enabled = screen == "chat") { screen = chatFrom }
    BackHandler(enabled = screen == "menu") { screen = "home" }
    BackHandler(enabled = screen == "home") { screen = "today" }
    val openChat = { from: String -> chatFrom = from; screen = "chat" }
    val onTab = { t: Tab ->
        when (t) {
            Tab.TODAY -> screen = "today"
            Tab.DIET -> screen = "home"
            Tab.CHAT -> openChat(screen)
        }
    }

    when (screen) {
        "result" -> ResultScreen(state, revealed, { revealed = revealed + it }, onBack = { screen = "home" },
            onChat = { openChat("result") })
        "menu" -> MenuScreen(state, onBack = { screen = "home" }, onRetry = { vm.runMenu(activity) },
            onAskAgain = { vm.openMenuQuestions() },
            onSubmit = { picked, defaults ->
                if (LocationProvider.hasPermission(activity)) vm.submitMenuAnswers(activity, picked, defaults)
                else { pendingAnswers = picked to defaults; locationLauncher.launch(Manifest.permission.ACCESS_COARSE_LOCATION) }
            })
        "chat" -> ChatScreen(state, onSend = vm::sendChat, onClear = vm::clearChat, onBack = { screen = chatFrom })
        "home" -> HomeScreen(state, vm, activity, onMenu = {
            // 진행 중이거나 이미 찾은 결과가 있으면 그대로 보여 준다(다시 찾기는 화면 안에서)
            val m = state.menu
            // 처음이거나 지난번에 찾은 게 없으면 취향 질문부터(위치 권한은 답을 고른 뒤 묻는다)
            if (m == null || (!m.running && m.ask == null && m.items.isEmpty())) vm.openMenuQuestions()
            screen = "menu"
        }, onCoach = {
            vm.runUserCoaching(activity)
            screen = "result"
        }, tabBar = { TabBar(Tab.DIET, onTab) })
        else -> TodayScreen(state, vm, activity, tabBar = { TabBar(Tab.TODAY, onTab) })
    }
}

// ---------- 홈 ----------

private val MonthDay = DateTimeFormatter.ofPattern("M월 d일")
private val Amber = Color(0xFFB45309)
private val Line = Color(0xFFE2E8F0)

private fun LocalDate.ko() = format(MonthDay)

/** "11월 24일 – 30일"(같은 달), "10월 28일 – 11월 3일"(다른 달) */
private fun range(a: LocalDate, b: LocalDate) = if (a.month == b.month) "${a.ko()} – ${b.dayOfMonth}일" else "${a.ko()} – ${b.ko()}"
private fun LocalDate.dow() = dayOfWeek.getDisplayName(TextStyle.SHORT, Locale.KOREAN)

@Composable
private fun HomeScreen(state: UiState, vm: CoachingViewModel, activity: Activity, onMenu: () -> Unit, onCoach: () -> Unit, tabBar: @Composable () -> Unit) {
    val cal = state.calendar
    val week = cal?.weeks?.getOrNull(state.weekIndex)
    var openDay by remember { mutableStateOf<DayRecord?>(null) }
    var editProfile by remember { mutableStateOf(false) }

    Scaffold(
        topBar = {
            Row(Modifier.fillMaxWidth().background(Paper).statusBarsPadding().padding(start = 20.dp, end = 12.dp, top = 20.dp, bottom = 8.dp),
                verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text("한 주 식단", fontSize = 14.sp, color = Muted)
                    Text("식단", fontSize = 30.sp, fontWeight = FontWeight.Bold, color = InkTone, letterSpacing = (-0.5).sp)
                }
            }
        },
        bottomBar = {
            Column {
                Column(Modifier.fillMaxWidth().background(Paper).padding(horizontal = 16.dp, vertical = 10.dp)) {
                    // 상담 답을 만드는 중에는 코칭을 막는다(기기 LLM은 한 번에 하나만 생성한다)
                    val canRun = week != null && week.daysWithRecords > 0 && !state.llmBusy
                    Button(onClick = onCoach, enabled = canRun, modifier = Modifier.fillMaxWidth().height(54.dp),
                        shape = RoundedCornerShape(14.dp)) {
                        Text(when {
                            state.chatBusy -> "상담 답변 중 · 끝나면 코칭할 수 있어요"
                            week == null -> "분석할 주를 골라 주세요"
                            else -> "${range(week.start, week.end)} 코칭 받기"
                        }, fontSize = if (state.chatBusy) 14.sp else 16.sp, fontWeight = FontWeight.SemiBold)
                    }
                }
                tabBar()
            }
        },
        containerColor = Paper,
    ) { pad ->
        LazyColumn(Modifier.padding(pad).fillMaxSize(), contentPadding = PaddingValues(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp)) {
            item { SourceCard(state, onRetry = { vm.loadCalendar(activity) }) }
            item { MenuEntryCard(state, onOpen = onMenu) }
            if (cal != null) {
                item {
                    Column(Modifier.padding(top = 8.dp, start = 4.dp)) {
                        Text("기록 달력", fontSize = 18.sp, fontWeight = FontWeight.Bold)
                        Text("분석할 주를 누르고, 날짜를 누르면 그날 기록을 볼 수 있어요", fontSize = 13.sp, color = Muted)
                    }
                }
                itemsIndexed(cal.weeks) { i, w ->
                    WeekCard(w, cal, selected = i == state.weekIndex, isLatest = i == 0,
                        onSelect = { vm.selectWeek(i) }, onDay = { d -> cal.days[d]?.let { openDay = it } })
                }
                item { MealLegend() }
            }
            item {
                Column(Modifier.fillMaxWidth().padding(top = 8.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                    val p = state.profile
                    TextButton(onClick = { editProfile = true }) {
                        Text("내 정보: ${if (p.sex == "F") "여성" else "남성"} · ${p.age}세 · ${p.weightKg.toInt()}kg  (바꾸기)",
                            fontSize = 13.sp, color = Muted)
                    }
                    TextButton(onClick = {
                        vm.setUserSource(if (state.source == DataSource.DEMO) DataSource.SAMSUNG_HEALTH else DataSource.DEMO)
                    }, enabled = !(vm.isEmulator && state.source == DataSource.DEMO)) {
                        Text(if (state.source == DataSource.DEMO) "내 Samsung Health 기록으로 돌아가기" else "예시 기록으로 둘러보기",
                            fontSize = 13.sp)
                    }
                }
            }
        }
    }
    openDay?.let { DaySheet(it) { openDay = null } }
    if (editProfile) ProfileDialog(state.profile, onDone = { vm.setProfile(it); editProfile = false }, onDismiss = { editProfile = false })
}

@Composable
private fun SourceCard(state: UiState, onRetry: () -> Unit) {
    val demo = state.source == DataSource.DEMO
    Card(colors = CardDefaults.cardColors(containerColor = Color.White), shape = RoundedCornerShape(16.dp)) {
        Row(Modifier.fillMaxWidth().padding(16.dp), verticalAlignment = Alignment.CenterVertically) {
            Box(Modifier.size(44.dp).background(TealSoft, CircleShape), contentAlignment = Alignment.Center) {
                Text(if (demo) "예" else "SH", color = Teal, fontWeight = FontWeight.Bold, fontSize = 15.sp)
            }
            Spacer(Modifier.width(12.dp))
            Column(Modifier.weight(1f)) {
                Text(if (demo) "예시 식단 기록" else "Samsung Health", fontWeight = FontWeight.SemiBold, fontSize = 16.sp)
                val sub = when {
                    state.calendarLoading -> if (demo) "예시 기록을 불러오고 있어요" else "식단 기록을 불러오고 있어요"
                    state.calendarError != null -> state.calendarError
                    state.calendar != null -> if (demo) "합성 시나리오 · 3주 기록" else "연결됨 · 최근 8주 식단 기록을 불러왔어요"
                    else -> "연결을 준비하고 있어요"
                }
                Text(sub, fontSize = 13.sp, color = if (state.calendarError != null) Amber else Muted)
            }
            when {
                state.calendarLoading -> CircularProgressIndicator(Modifier.size(20.dp), color = Teal, strokeWidth = 2.dp)
                else -> TextButton(onClick = onRetry) { Text(if (state.calendarError != null) "다시 시도" else "새로고침", fontSize = 13.sp) }
            }
        }
    }
}

@Composable
private fun WeekCard(w: WeekOption, cal: CalendarData, selected: Boolean, isLatest: Boolean,
                     onSelect: () -> Unit, onDay: (LocalDate) -> Unit) {
    val empty = w.daysWithRecords == 0
    Card(
        colors = CardDefaults.cardColors(containerColor = if (selected) Color(0xFFF0FDFA) else Color.White),
        shape = RoundedCornerShape(16.dp),
        border = BorderStroke(if (selected) 2.dp else 1.dp, if (selected) Teal else Line),
        modifier = Modifier.fillMaxWidth().animateContentSize().clickable(enabled = !empty, onClick = onSelect),
    ) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(range(w.start, w.end) + if (isLatest && w.end == cal.today) " · 최근" else "",
                    fontWeight = FontWeight.SemiBold, fontSize = 15.sp, maxLines = 1,
                    color = if (empty) Muted else Color.Unspecified, modifier = Modifier.weight(1f))
                Spacer(Modifier.width(6.dp))
                when {
                    empty -> Badge("기록 없음", Muted, Color(0xFFF1F5F9))
                    w.scorable -> Badge("분석 가능", Teal, TealSoft)
                    else -> Badge("기록 적음", Amber, Color(0xFFFEF3C7))
                }
            }
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                (0L until 7L).map { w.start.plusDays(it) }.forEach { d ->
                    DayCell(d, cal.days[d], future = d.isAfter(cal.today), onClick = { onDay(d) })
                }
            }
            if (!empty) Text(
                if (w.scorable) "두 끼 이상 기록한 날 ${w.eligibleDays}일 · 식단 점수까지 볼 수 있어요"
                else "두 끼 이상 기록한 날 ${w.eligibleDays}일 · 점수는 ${w.requiredEligibleDays}일부터 나와요. 코칭은 받을 수 있어요",
                fontSize = 12.sp, color = Muted,
            )
        }
    }
}

@Composable
private fun Badge(text: String, fg: Color, bg: Color) =
    Text(text, color = fg, fontSize = 11.sp, fontWeight = FontWeight.SemiBold,
        modifier = Modifier.background(bg, RoundedCornerShape(50)).padding(horizontal = 8.dp, vertical = 3.dp))

/** 요일·날짜와 그날 아침·점심·저녁 기록 여부(점 3개). 간식만 있으면 회색 점 하나. */
@Composable
private fun DayCell(d: LocalDate, rec: DayRecord?, future: Boolean, onClick: () -> Unit) {
    val has = rec != null && rec.items.isNotEmpty()
    Column(horizontalAlignment = Alignment.CenterHorizontally,
        modifier = Modifier.width(40.dp).clickable(enabled = has, onClick = onClick).padding(vertical = 2.dp)) {
        Text(d.dow(), fontSize = 11.sp, color = if (d.dayOfWeek.value == 7) Color(0xFFDC2626) else Muted)
        Spacer(Modifier.height(4.dp))
        Box(Modifier.size(32.dp).background(if (rec?.eligible == true) Teal else if (has) TealSoft else Color.Transparent, CircleShape)
            .border(1.dp, if (has || future) Color.Transparent else Line, CircleShape), contentAlignment = Alignment.Center) {
            Text("${d.dayOfMonth}", fontSize = 13.sp, fontWeight = FontWeight.SemiBold,
                color = when {
                    rec?.eligible == true -> Color.White
                    future -> Color(0xFFCBD5E1)
                    has -> Teal
                    else -> Muted
                })
        }
        Spacer(Modifier.height(4.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(2.dp)) {
            listOf("아침", "점심", "저녁").forEach { m ->
                Box(Modifier.size(5.dp).background(if (rec?.mainMeals?.contains(m) == true) Teal else Line, CircleShape))
            }
        }
    }
}

@Composable
private fun MealLegend() {
    Row(Modifier.fillMaxWidth().padding(horizontal = 4.dp), verticalAlignment = Alignment.CenterVertically) {
        Box(Modifier.size(12.dp).background(Teal, CircleShape))
        Text(" 두 끼 이상 기록", fontSize = 12.sp, color = Muted)
        Spacer(Modifier.width(12.dp))
        Box(Modifier.size(12.dp).background(TealSoft, CircleShape))
        Text(" 기록 있음", fontSize = 12.sp, color = Muted)
        Spacer(Modifier.width(12.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(2.dp)) { repeat(3) { Box(Modifier.size(5.dp).background(Teal, CircleShape)) } }
        Text(" 아침·점심·저녁", fontSize = 12.sp, color = Muted)
    }
}

@Composable
private fun DaySheet(day: DayRecord, onDismiss: () -> Unit) {
    ModalBottomSheet(onDismissRequest = onDismiss, containerColor = Color.White) {
        Column(Modifier.fillMaxWidth().padding(horizontal = 20.dp).padding(bottom = 32.dp)
            .verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text("${day.date.ko()} (${day.date.dow()})", fontSize = 20.sp, fontWeight = FontWeight.Bold)
            Text(if (day.mainMeals.isEmpty()) "아침·점심·저녁 기록이 없어요" else "${day.mainMeals.joinToString("·")} 기록",
                fontSize = 13.sp, color = Muted)
            day.items.groupBy { it.meal }.forEach { (meal, items) ->
                HorizontalDivider(Modifier.padding(vertical = 4.dp), color = Line)
                Text(meal, fontWeight = FontWeight.SemiBold, color = Teal, fontSize = 14.sp)
                items.forEach { f ->
                    Row(Modifier.fillMaxWidth()) {
                        Text(f.name, fontSize = 15.sp, modifier = Modifier.weight(1f))
                        // Samsung Health에 적힌 열량 그대로(앱이 계산한 값이 아니다)
                        f.kcal?.let { Text("${"%.0f".format(it)} kcal", fontSize = 14.sp, color = Muted) }
                    }
                }
            }
            Hint("Samsung Health에 기록된 식품과 열량이에요.")
        }
    }
}

@Composable
private fun ProfileDialog(p: Profile, onDone: (Profile) -> Unit, onDismiss: () -> Unit) {
    var sex by remember { mutableStateOf(p.sex) }
    var age by remember { mutableStateOf(p.age.toString()) }
    var weight by remember { mutableStateOf(p.weightKg.toString()) }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("내 정보") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text("참조 기준(권장량·상한)을 고를 때만 써요.", fontSize = 13.sp, color = Muted)
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    listOf("M" to "남성", "F" to "여성").forEach { (c, l) ->
                        FilterChip(selected = sex == c, onClick = { sex = c }, label = { Text(l) })
                    }
                }
                OutlinedTextField(age, { age = it.filter(Char::isDigit) }, label = { Text("나이") }, singleLine = true,
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number))
                OutlinedTextField(weight, { weight = it }, label = { Text("체중 kg") }, singleLine = true,
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal))
            }
        },
        confirmButton = {
            TextButton(onClick = {
                onDone(Profile(sex, age.toIntOrNull() ?: p.age, weight.toDoubleOrNull() ?: p.weightKg))
            }) { Text("저장") }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text("취소") } },
    )
}

// ---------- 결과 ----------

@Composable
private fun ResultScreen(state: UiState, revealed: Set<Int>, onRevealed: (Int) -> Unit, onBack: () -> Unit, onChat: () -> Unit) {
    Scaffold(
        topBar = {
            Row(Modifier.fillMaxWidth().background(Color.White).padding(horizontal = 4.dp, vertical = 8.dp),
                verticalAlignment = Alignment.CenterVertically) {
                TextButton(onClick = onBack, enabled = !state.running) { Text("‹ 기록", fontSize = 16.sp) }
                Text("이번 주 코칭", fontSize = 18.sp, fontWeight = FontWeight.Bold, textAlign = TextAlign.Center,
                    modifier = Modifier.weight(1f))
                Spacer(Modifier.width(72.dp))
            }
        },
        containerColor = Color(0xFFF8FAFC),
    ) { pad ->
        Column(Modifier.padding(pad).fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp)) {
            UserTab(state, revealed, onRevealed)
            if (!state.running && state.view != null) {
                Spacer(Modifier.height(16.dp))
                Button(onClick = onChat, modifier = Modifier.fillMaxWidth().height(50.dp), shape = RoundedCornerShape(14.dp)) {
                    Text("이 코칭에 대해 Baymax에게 물어보기", fontSize = 15.sp, fontWeight = FontWeight.SemiBold)
                }
                TextButton(onClick = onBack, modifier = Modifier.fillMaxWidth()) { Text("다른 주 코칭 받기") }
            }
            Spacer(Modifier.height(24.dp))
        }
    }
}

// ---------- 헬스케어 상담 ----------

private val SUGGESTIONS = listOf(
    "이번 주 식단에서 가장 아쉬운 점은 뭐예요?",
    "내 기록을 보고 저녁 메뉴를 추천해 주세요",
    "외식할 때 나트륨을 줄이는 방법이 있을까요?",
    "단백질을 더 챙기려면 어떤 음식을 먹으면 좋을까요?",
)
private val SafetyBg = Color(0xFFFEF3C7)

/**
 * 상담 화면(HealthChat 하네스). 답은 수치·금지 표현 검사를 통과한 문장만 보여 준다.
 * 코칭이나 다른 답을 만드는 중에는 입력을 막는다.
 */
@Composable
private fun ChatScreen(state: UiState, onSend: (String) -> Unit, onClear: () -> Unit, onBack: () -> Unit) {
    var input by rememberSaveable { mutableStateOf("") }
    val list = rememberLazyListState()
    val itemCount = state.chat.size + (if (state.chatBusy) 1 else 0) + 1
    LaunchedEffect(itemCount) { list.animateScrollToItem(itemCount - 1) }
    val canSend = !state.llmBusy
    val send = { t: String -> if (canSend && t.isNotBlank()) { onSend(t); input = "" } }

    Scaffold(
        topBar = {
            Row(Modifier.fillMaxWidth().background(Color.White).padding(horizontal = 4.dp, vertical = 8.dp),
                verticalAlignment = Alignment.CenterVertically) {
                TextButton(onClick = onBack) { Text("‹ 뒤로", fontSize = 16.sp) }
                Text("Baymax 상담", fontSize = 18.sp, fontWeight = FontWeight.Bold, textAlign = TextAlign.Center,
                    modifier = Modifier.weight(1f))
                TextButton(onClick = onClear, enabled = state.chat.isNotEmpty() && !state.chatBusy,
                    modifier = Modifier.width(72.dp)) { Text("지우기", fontSize = 13.sp) }
            }
        },
        bottomBar = {
            Surface(shadowElevation = 8.dp, color = Color.White) {
                Column(Modifier.fillMaxWidth().navigationBarsPadding().imePadding().padding(12.dp)) {
                    if (state.running) Text("식단 코칭을 만드는 중이에요. 끝나면 물어볼 수 있어요.", fontSize = 12.sp, color = Amber,
                        modifier = Modifier.padding(bottom = 6.dp, start = 4.dp))
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        OutlinedTextField(input, { input = it }, enabled = canSend, modifier = Modifier.weight(1f), maxLines = 4,
                            placeholder = { Text(if (state.chatBusy) "답을 쓰는 중이에요" else "식단·영양에 대해 물어보세요", fontSize = 14.sp) },
                            shape = RoundedCornerShape(14.dp))
                        Spacer(Modifier.width(8.dp))
                        Button(onClick = { send(input) }, enabled = canSend && input.isNotBlank(), shape = RoundedCornerShape(14.dp),
                            contentPadding = PaddingValues(horizontal = 16.dp), modifier = Modifier.height(54.dp)) { Text("보내기") }
                    }
                }
            }
        },
        containerColor = Color(0xFFF8FAFC),
    ) { pad ->
        LazyColumn(Modifier.padding(pad).fillMaxSize(), state = list, contentPadding = PaddingValues(16.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp)) {
            item { HarnessCard(state, showSuggestions = state.chat.isEmpty(), enabled = canSend, onPick = send) }
            items(state.chat) { m -> ChatBubble(m) }
            if (state.chatBusy) item { TypingBubble(state.chatStartedAtMs) }
        }
    }
}

/** 이 상담이 일반 챗봇과 무엇이 다른지(하네스 규칙)와 지금 참고하는 기록. */
@Composable
private fun HarnessCard(state: UiState, showSuggestions: Boolean, enabled: Boolean, onPick: (String) -> Unit) {
    val week = state.calendar?.weeks?.getOrNull(state.weekIndex)
    val coached = state.view != null && week != null && state.view.period == "${week.start} ~ ${week.end}"
    Card(colors = CardDefaults.cardColors(containerColor = Color.White), shape = RoundedCornerShape(16.dp)) {
        Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text("헬스케어 상담", fontWeight = FontWeight.Bold, fontSize = 16.sp, color = Teal)
            Text(
                if (week == null) "아직 불러온 식단 기록이 없어요. 일반적인 식단 질문에 답해요."
                else "${range(week.start, week.end)} " + (if (state.source == DataSource.DEMO) "예시 기록" else "내 기록") +
                    (if (coached) "과 이번 주 코칭" else "") + "을 보고 답해요.",
                fontSize = 14.sp,
            )
            listOf(
                "식단·영양·생활 습관 질문만 답해요",
                "숫자는 내 기록에 있는 값만 써요. 기록에 없는 수치는 지워요",
                "진단·처방·약 조언은 하지 않아요. 위급하면 119로 안내해요",
                "내 기록은 휴대폰 안에서만 쓰여요",
            ).forEach { Text("· $it", fontSize = 12.sp, color = Muted) }
            if (showSuggestions) {
                Spacer(Modifier.height(4.dp))
                FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    SUGGESTIONS.forEach { q ->
                        Text(q, fontSize = 13.sp, color = if (enabled) Teal else Muted,
                            modifier = Modifier.background(TealSoft.copy(alpha = 0.5f), RoundedCornerShape(50))
                                .clickable(enabled = enabled) { onPick(q) }.padding(horizontal = 12.dp, vertical = 6.dp))
                    }
                }
            }
        }
    }
}

@Composable
private fun ChatBubble(m: HealthChat.Msg) {
    val mine = m.role == HealthChat.Role.USER
    Column(Modifier.fillMaxWidth(), horizontalAlignment = if (mine) Alignment.End else Alignment.Start) {
        val bg = when {
            mine -> Teal
            m.kind == HealthChat.Kind.SAFETY -> SafetyBg
            m.kind == HealthChat.Kind.ERROR -> Color(0xFFF1F5F9)
            else -> Color.White
        }
        Text(m.text, fontSize = 15.sp, lineHeight = 22.sp, color = if (mine) Color.White else Color.Unspecified,
            modifier = Modifier.widthIn(max = 300.dp)
                .background(bg, RoundedCornerShape(16.dp))
                .then(if (!mine && m.kind == HealthChat.Kind.NORMAL) Modifier.border(1.dp, Line, RoundedCornerShape(16.dp)) else Modifier)
                .padding(horizontal = 14.dp, vertical = 10.dp))
        if (!mine) {
            val meta = listOfNotNull(
                m.note.takeIf { m.kind != HealthChat.Kind.ERROR },  // 오류 상세(예외 이름)는 사용자에게 보이지 않는다
                m.seconds?.let { "${"%.0f".format(it)}초" },
            ).joinToString(" · ")
            if (meta.isNotEmpty()) Text(meta, fontSize = 11.sp, color = Muted, modifier = Modifier.padding(start = 6.dp, top = 3.dp))
        }
    }
}

@Composable
private fun TypingBubble(startedAtMs: Long) {
    var sec by remember { mutableStateOf(0L) }
    LaunchedEffect(startedAtMs) {
        while (true) {
            sec = (System.currentTimeMillis() - startedAtMs) / 1000
            delay(1000)
        }
    }
    Row(Modifier.background(Color.White, RoundedCornerShape(16.dp)).border(1.dp, Line, RoundedCornerShape(16.dp))
        .padding(horizontal = 14.dp, vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
        CircularProgressIndicator(Modifier.size(16.dp), color = Teal, strokeWidth = 2.dp)
        Spacer(Modifier.width(8.dp))
        Text("기록을 보고 답을 쓰고 있어요" + if (sec >= 2) " · ${sec}초" else "", fontSize = 14.sp, color = Teal)
    }
}
