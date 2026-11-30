@file:OptIn(ExperimentalMaterial3Api::class)

package com.baymax.demo

import android.app.Activity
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
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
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
    var onResult by rememberSaveable { mutableStateOf(false) }
    var revealed by remember { mutableStateOf(setOf<Int>()) }

    LaunchedEffect(state.source) {
        if (state.calendar == null && !state.calendarLoading) vm.loadCalendar(activity)
    }
    BackHandler(enabled = onResult && !state.running) { onResult = false }

    if (onResult) {
        ResultScreen(state, revealed, { revealed = revealed + it }, onBack = { onResult = false })
    } else {
        HomeScreen(state, vm, activity, onCoach = {
            vm.runUserCoaching(activity)
            onResult = true
        })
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
private fun HomeScreen(state: UiState, vm: CoachingViewModel, activity: Activity, onCoach: () -> Unit) {
    val cal = state.calendar
    val week = cal?.weeks?.getOrNull(state.weekIndex)
    var openDay by remember { mutableStateOf<DayRecord?>(null) }
    var editProfile by remember { mutableStateOf(false) }

    Scaffold(
        topBar = {
            Column(Modifier.fillMaxWidth().background(Color.White).padding(start = 20.dp, end = 20.dp, top = 18.dp, bottom = 12.dp)) {
                Text("Baymax", fontSize = 26.sp, fontWeight = FontWeight.Bold, color = Teal)
                Text("이번 주 식단을 돌아보고 다음 주를 준비해요", fontSize = 14.sp, color = Muted)
            }
        },
        bottomBar = {
            Surface(shadowElevation = 8.dp, color = Color.White) {
                Column(Modifier.fillMaxWidth().navigationBarsPadding().padding(16.dp)) {
                    val canRun = week != null && week.daysWithRecords > 0 && !state.running
                    Button(onClick = onCoach, enabled = canRun, modifier = Modifier.fillMaxWidth().height(54.dp),
                        shape = RoundedCornerShape(14.dp)) {
                        Text(if (week == null) "분석할 주를 골라 주세요" else "${range(week.start, week.end)} 코칭 받기",
                            fontSize = 16.sp, fontWeight = FontWeight.SemiBold)
                    }
                }
            }
        },
        containerColor = Color(0xFFF8FAFC),
    ) { pad ->
        LazyColumn(Modifier.padding(pad).fillMaxSize(), contentPadding = PaddingValues(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp)) {
            item { SourceCard(state, onRetry = { vm.loadCalendar(activity) }) }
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
private fun ResultScreen(state: UiState, revealed: Set<Int>, onRevealed: (Int) -> Unit, onBack: () -> Unit) {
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
            if (!state.running && state.view?.summary != null) {
                Spacer(Modifier.height(16.dp))
                TextButton(onClick = onBack, modifier = Modifier.fillMaxWidth()) { Text("다른 주 코칭 받기") }
            }
            Spacer(Modifier.height(24.dp))
        }
    }
}
