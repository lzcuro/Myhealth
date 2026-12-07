package com.baymax.demo

import android.Manifest
import android.app.Activity
import android.os.Build
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.tween
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.clipPath
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import java.time.format.TextStyle as DateTextStyle
import java.util.Locale

/*
 * 오늘 화면. 하루에 여러 번 잠깐 보는 화면이라 "지금 어디쯤인가"와 "한 번에 기록"이 먼저다.
 * 눈에 띄는 요소는 물컵 게이지 하나(점검 시각 눈금 포함)로 두고 나머지는 조용하게 둔다.
 * 모든 숫자·문장은 엔진(baymax_bridge.today)이 준 값이다. 막대 길이만 그 값의 비율로 그린다.
 */

internal val Paper = Color(0xFFF3F5F4)
internal val InkTone = Color(0xFF17302B)  // VisualCards.kt의 private Ink와 이름이 겹치지 않게
internal val Tide = Color(0xFF1F6FB2)
internal val TideDeep = Color(0xFF134A7A)
internal val Shallow = Color(0xFFE2EDF7)
internal val Grain = Color(0xFF9A6B1F)
internal val GrainSoft = Color(0xFFF4EAD6)
internal val Hair = Color(0xFFDDE3E1)

private val Num = TextStyle(fontFeatureSettings = "tnum")

private fun fmt(v: Double) = "%,d".format(Math.round(v))

@Composable
fun TodayScreen(state: UiState, vm: CoachingViewModel, activity: Activity, tabBar: @Composable () -> Unit) {
    LaunchedEffect(state.source) { if (state.today == null && !state.todayLoading) vm.loadToday(activity) }
    val t = state.today
    Scaffold(bottomBar = tabBar, containerColor = Paper) { pad ->
        Column(Modifier.padding(pad).fillMaxSize().verticalScroll(rememberScrollState())
            .statusBarsPadding().padding(horizontal = 20.dp)) {
            Header(t, state, onRefresh = { vm.loadToday(activity) })
            when {
                t == null && state.todayError != null -> ErrorBlock(state.todayError) { vm.loadToday(activity) }
                t == null -> Box(Modifier.fillMaxWidth().height(320.dp), contentAlignment = Alignment.Center) {
                    CircularProgressIndicator(color = Tide, strokeWidth = 2.dp)
                }
                else -> {
                    WaterPanel(t.hydration, adding = state.waterAdding, canLog = t.canLogWater, onAdd = {
                        if (t.canLogWater) vm.addWater(activity)
                        else HydrationNotifier.samsungHealthIntent(activity)?.let(activity::startActivity)
                    })
                    state.todayNotice?.let { Text(it, fontSize = 13.sp, color = Bad, modifier = Modifier.padding(top = 8.dp, start = 4.dp)) }
                    NotifyPrompt()
                    Spacer(Modifier.height(28.dp))
                    EnergySection(t.energyToday)
                    Spacer(Modifier.height(28.dp))
                    WeekSection(t.energyWeek)
                    Text(if (t.demo) "예시 기록과 예시 프로필로 보는 중이에요." else "내 정보: ${t.profileLabel}",
                        fontSize = 12.sp, color = Muted, modifier = Modifier.padding(top = 20.dp, bottom = 24.dp))
                }
            }
        }
    }
}

@Composable
private fun Header(t: TodayData?, state: UiState, onRefresh: () -> Unit) {
    Row(Modifier.fillMaxWidth().padding(top = 20.dp, bottom = 16.dp), verticalAlignment = Alignment.Bottom) {
        Column(Modifier.weight(1f)) {
            Text(t?.dateLabel ?: " ", fontSize = 14.sp, color = Muted)
            Text("오늘", fontSize = 30.sp, fontWeight = FontWeight.Bold, color = InkTone, letterSpacing = (-0.5).sp)
        }
        if (t?.demo == true) Text("예시 기록", fontSize = 12.sp, color = Grain, fontWeight = FontWeight.SemiBold,
            modifier = Modifier.padding(bottom = 8.dp, end = 4.dp).background(GrainSoft, RoundedCornerShape(50))
                .padding(horizontal = 10.dp, vertical = 4.dp))
        if (state.todayLoading && t != null) CircularProgressIndicator(Modifier.padding(bottom = 10.dp, start = 8.dp).size(18.dp), color = Tide, strokeWidth = 2.dp)
        else TextButton(onClick = onRefresh, enabled = !state.todayLoading) { Text("새로고침", fontSize = 13.sp, color = Teal) }
    }
}

@Composable
private fun ErrorBlock(msg: String, onRetry: () -> Unit) {
    Column(Modifier.fillMaxWidth().background(Color.White, RoundedCornerShape(20.dp)).padding(20.dp)) {
        Text("오늘 기록을 불러오지 못했어요", fontSize = 17.sp, fontWeight = FontWeight.SemiBold, color = InkTone)
        Text(msg, fontSize = 14.sp, color = Muted, modifier = Modifier.padding(top = 4.dp))
        TextButton(onClick = onRetry, contentPadding = PaddingValues(0.dp)) { Text("다시 불러오기", color = Teal) }
    }
}

// ---------- 수분 ----------

@Composable
private fun WaterPanel(h: Hydration, adding: Boolean, canLog: Boolean, onAdd: () -> Unit) {
    Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(28.dp)).background(Shallow).padding(20.dp)) {
        Row(verticalAlignment = Alignment.Top) {
            Glass(h, Modifier.width(92.dp).height(188.dp))
            Spacer(Modifier.width(18.dp))
            Column(Modifier.weight(1f)) {
                Text("물", fontSize = 14.sp, color = TideDeep, fontWeight = FontWeight.SemiBold)
                if (h.available) {
                    Row(verticalAlignment = Alignment.Bottom) {
                        Text(fmt(h.totalMl), fontSize = 46.sp, fontWeight = FontWeight.Bold, color = InkTone, style = Num,
                            letterSpacing = (-1).sp)
                        Text(" mL", fontSize = 18.sp, color = InkTone, modifier = Modifier.padding(bottom = 8.dp))
                    }
                    Text("목표 ${fmt(h.goalMl)}mL", fontSize = 14.sp, color = Muted, style = Num)
                }
                Spacer(Modifier.height(12.dp))
                Text(h.title, fontSize = 17.sp, fontWeight = FontWeight.SemiBold, color = TideDeep, lineHeight = 23.sp)
                Text(h.message, fontSize = 14.sp, color = InkTone, lineHeight = 21.sp, modifier = Modifier.padding(top = 4.dp))
            }
        }
        if (h.available) {
            Spacer(Modifier.height(16.dp))
            Button(onClick = onAdd, enabled = !adding, modifier = Modifier.fillMaxWidth().height(52.dp),
                shape = RoundedCornerShape(16.dp), colors = ButtonDefaults.buttonColors(containerColor = Tide)) {
                Text(when {
                    adding -> "기록하는 중"
                    canLog -> "물 한 컵 기록 · ${h.quickAddMl}mL"
                    else -> "삼성 헬스에서 기록하기"
                }, fontSize = 16.sp, fontWeight = FontWeight.SemiBold)
            }
            if (!canLog) {
                Text("지금은 이 앱에서 삼성 헬스에 직접 쓸 수 없어요. 삼성 헬스에서 기록하고 돌아오면 새로고침으로 반영돼요.",
                    fontSize = 12.sp, color = TideDeep, lineHeight = 17.sp, modifier = Modifier.padding(top = 8.dp))
            }
            if (h.records.isNotEmpty()) Text(
                "오늘 기록  " + h.records.joinToString("  ·  ") { (t, ml) -> "$t ${fmt(ml)}mL" },
                fontSize = 12.sp, color = TideDeep, style = Num, maxLines = 2, modifier = Modifier.padding(top = 10.dp))
            Text(h.goalLine, fontSize = 12.sp, color = Muted, modifier = Modifier.padding(top = 4.dp))
        }
    }
}

/** 물컵 게이지. 채운 높이 = 엔진의 progress, 옆 눈금 = 시각별 점검(지난 점검은 진하게). */
@Composable
private fun Glass(h: Hydration, modifier: Modifier) {
    val fill by animateFloatAsState(h.progress.toFloat().coerceIn(0f, 1f), tween(700), label = "water")
    val density = LocalDensity.current
    Box(modifier.semantics { contentDescription = "목표의 ${Math.round(h.progress * 100)}% 마심" }) {
        Canvas(Modifier.width(56.dp).fillMaxHeight()) {
            val w = size.width
            val hgt = size.height
            val taper = w * 0.08f
            val glass = Path().apply {
                moveTo(0f, 0f); lineTo(w, 0f); lineTo(w - taper, hgt); lineTo(taper, hgt); close()
            }
            clipPath(glass) {
                drawRect(Color.White.copy(alpha = 0.7f))
                val top = hgt * (1 - fill)
                drawRect(Tide, topLeft = Offset(0f, top), size = Size(w, hgt - top))
                drawRect(Color.White.copy(alpha = 0.18f), topLeft = Offset(0f, top), size = Size(w, 4.dp.toPx()))
            }
            drawPath(glass, TideDeep.copy(alpha = 0.55f), style = Stroke(width = 2.dp.toPx()))
            h.checkpoints.forEach { c ->
                val y = hgt * (1 - c.ratio.toFloat())
                drawLine(if (c.passed) TideDeep else TideDeep.copy(alpha = 0.3f), Offset(w - 10.dp.toPx(), y), Offset(w + 6.dp.toPx(), y),
                    strokeWidth = 2.dp.toPx())
            }
        }
        val boxH = with(density) { 188.dp.toPx() }
        h.checkpoints.forEach { c ->
            val y = with(density) { (boxH * (1 - c.ratio.toFloat())).toDp() } - 7.dp
            Text(c.at.removeSuffix(":00").let { if (it.length <= 2) "${it}시" else it }, fontSize = 10.sp, style = Num,
                color = if (c.passed) TideDeep else TideDeep.copy(alpha = 0.45f),
                fontWeight = if (c.passed) FontWeight.SemiBold else FontWeight.Normal,
                modifier = Modifier.offset(x = 66.dp, y = y))
        }
    }
}

@Composable
private fun NotifyPrompt() {
    val ctx = LocalContext.current
    var granted by remember { mutableStateOf(HydrationNotifier.canPost(ctx)) }
    val launcher = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { ok ->
        granted = ok
        if (ok) HydrationNotifier.schedule(ctx)
    }
    if (granted || Build.VERSION.SDK_INT < 33) return
    Row(Modifier.fillMaxWidth().padding(top = 10.dp).clip(RoundedCornerShape(14.dp))
        .clickable { launcher.launch(Manifest.permission.POST_NOTIFICATIONS) }
        .border(1.dp, Tide.copy(alpha = 0.35f), RoundedCornerShape(14.dp)).padding(horizontal = 14.dp, vertical = 12.dp),
        verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f)) {
            Text("수분 알림 켜기", fontSize = 14.sp, fontWeight = FontWeight.SemiBold, color = TideDeep)
            Text("늦게 마시고 있을 때만, 하루 3번까지 알려요. 밤 9시~아침 8시에는 알리지 않아요.", fontSize = 12.sp, color = Muted, lineHeight = 17.sp)
        }
        Text("켜기", fontSize = 14.sp, color = Tide, fontWeight = FontWeight.SemiBold, modifier = Modifier.padding(start = 8.dp))
    }
}

// ---------- 에너지 수지 ----------

@Composable
private fun EnergySection(e: EnergyToday) {
    Text("먹은 것과 쓴 것", fontSize = 19.sp, fontWeight = FontWeight.Bold, color = InkTone)
    e.partialNote?.let { Text(it, fontSize = 12.sp, color = Muted, modifier = Modifier.padding(top = 2.dp)) }
    Spacer(Modifier.height(12.dp))
    Column(Modifier.fillMaxWidth().background(Color.White, RoundedCornerShape(20.dp)).padding(18.dp)) {
        val max = listOfNotNull(e.intakeKcal, e.burnedKcal).maxOrNull()?.takeIf { it > 0 }
        if (max != null) {
            KcalBar("먹은 것", e.intakeKcal, max, Grain,
                if (e.mealsLogged.isEmpty()) null else e.mealsLogged.joinToString("·") + " 기록")
            Spacer(Modifier.height(12.dp))
            KcalBar("쓴 것", e.burnedKcal, max, Teal, e.burnedLabel)
        }
        e.balanceLine?.let {
            Text(it, fontSize = 16.sp, fontWeight = FontWeight.SemiBold, color = InkTone, lineHeight = 23.sp,
                modifier = Modifier.padding(top = 16.dp))
        }
        e.foodLine?.let {
            Text(it, fontSize = 14.sp, color = InkTone, lineHeight = 20.sp,
                modifier = Modifier.padding(top = 12.dp).fillMaxWidth().background(GrainSoft, RoundedCornerShape(12.dp))
                    .padding(horizontal = 14.dp, vertical = 12.dp))
        }
        if (e.reasons.isNotEmpty()) {
            if (max != null || e.balanceLine != null) Spacer(Modifier.height(10.dp))
            e.reasons.forEach { Text(it, fontSize = 14.sp, color = Muted, lineHeight = 20.sp) }
        }
    }
    if (e.activity.isNotEmpty()) {
        Row(Modifier.fillMaxWidth().padding(top = 16.dp), verticalAlignment = Alignment.CenterVertically) {
            e.activity.forEachIndexed { i, s ->
                if (i > 0) Box(Modifier.width(1.dp).height(34.dp).background(Hair))
                Column(Modifier.weight(1f), horizontalAlignment = Alignment.CenterHorizontally) {
                    Row(verticalAlignment = Alignment.Bottom) {
                        Text(s.value, fontSize = 22.sp, fontWeight = FontWeight.Bold, color = InkTone, style = Num)
                        Text(s.unit, fontSize = 13.sp, color = InkTone, modifier = Modifier.padding(start = 2.dp, bottom = 3.dp))
                    }
                    Text(s.label, fontSize = 12.sp, color = Muted)
                }
            }
        }
    }
    if (e.exercise.isNotEmpty()) {
        Row(Modifier.padding(top = 12.dp), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            e.exercise.forEach { x ->
                Text(x.title + (x.minutes?.let { " ${it}분" } ?: ""), fontSize = 13.sp, color = Teal,
                    modifier = Modifier.border(1.dp, Teal.copy(alpha = 0.4f), RoundedCornerShape(50)).padding(horizontal = 10.dp, vertical = 4.dp))
            }
        }
    }
}

@Composable
private fun KcalBar(label: String, v: Double?, max: Double, color: Color, sub: String?) {
    val frac by animateFloatAsState(((v ?: 0.0) / max).toFloat().coerceIn(0f, 1f), tween(600), label = label)
    Column {
        Row(verticalAlignment = Alignment.Bottom) {
            Text(label, fontSize = 14.sp, color = InkTone, fontWeight = FontWeight.Medium, modifier = Modifier.weight(1f))
            Text(v?.let { fmt(it) } ?: "기록 없음", fontSize = if (v != null) 20.sp else 14.sp, fontWeight = FontWeight.Bold,
                color = if (v != null) InkTone else Muted, style = Num)
            if (v != null) Text(" kcal", fontSize = 13.sp, color = Muted, modifier = Modifier.padding(bottom = 2.dp))
        }
        Box(Modifier.padding(top = 6.dp).fillMaxWidth().height(10.dp).background(Paper, RoundedCornerShape(5.dp))) {
            Box(Modifier.fillMaxWidth(frac).fillMaxHeight().background(color, RoundedCornerShape(5.dp)))
        }
        sub?.let { Text(it, fontSize = 12.sp, color = Muted, modifier = Modifier.padding(top = 4.dp)) }
    }
}

// ---------- 지난 7일 ----------

@Composable
private fun WeekSection(w: EnergyWeek) {
    Text("지난 7일", fontSize = 19.sp, fontWeight = FontWeight.Bold, color = InkTone)
    Spacer(Modifier.height(12.dp))
    Column(Modifier.fillMaxWidth().background(Color.White, RoundedCornerShape(20.dp)).padding(18.dp)) {
        val max = w.days.flatMap { listOfNotNull(it.intakeKcal, it.burnedKcal) }.maxOrNull()?.takeIf { it > 0 } ?: 1.0
        Row(Modifier.fillMaxWidth().height(116.dp), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.Bottom) {
            w.days.forEach { d ->
                Column(horizontalAlignment = Alignment.CenterHorizontally, modifier = Modifier.weight(1f)) {
                    Row(Modifier.height(92.dp), verticalAlignment = Alignment.Bottom, horizontalArrangement = Arrangement.spacedBy(3.dp)) {
                        DayBar(d.intakeKcal, max, Grain, d.assessable)
                        DayBar(d.burnedKcal, max, Teal, d.assessable)
                    }
                    Text(d.date.dayOfWeek.getDisplayName(DateTextStyle.SHORT, Locale.KOREAN), fontSize = 12.sp,
                        color = if (d.assessable) InkTone else Muted, modifier = Modifier.padding(top = 6.dp))
                }
            }
        }
        Row(Modifier.padding(top = 10.dp), verticalAlignment = Alignment.CenterVertically) {
            Legend(Grain, "먹은 것 (두 끼 이상 기록한 날)")
            Spacer(Modifier.width(12.dp))
            Legend(Teal, "쓴 것")
        }
        HorizontalDivider(Modifier.padding(vertical = 14.dp), color = Hair)
        Text(w.summaryLine, fontSize = 15.sp, color = InkTone, lineHeight = 22.sp, fontWeight = if (w.assessable) FontWeight.SemiBold else FontWeight.Normal)
        w.fatLine?.let {
            Text(it, fontSize = 15.sp, color = InkTone, lineHeight = 22.sp, modifier = Modifier.padding(top = 4.dp))
            Text(w.fatLabel, fontSize = 12.sp, color = Grain, fontWeight = FontWeight.SemiBold,
                modifier = Modifier.padding(top = 6.dp).border(BorderStroke(1.dp, Grain.copy(alpha = 0.5f)), RoundedCornerShape(6.dp))
                    .padding(horizontal = 8.dp, vertical = 3.dp))
        }
        w.caveat?.let { Text(it, fontSize = 12.sp, color = Muted, lineHeight = 17.sp, modifier = Modifier.padding(top = 8.dp)) }
    }
}

@Composable
private fun DayBar(v: Double?, max: Double, color: Color, assessable: Boolean) {
    val h = if (v == null) 0f else (v / max).toFloat().coerceIn(0.02f, 1f)
    Box(Modifier.width(9.dp).fillMaxHeight(), contentAlignment = Alignment.BottomCenter) {
        if (v == null) Box(Modifier.width(9.dp).height(3.dp).background(Hair, RoundedCornerShape(2.dp)))
        else Box(Modifier.width(9.dp).fillMaxHeight(h)
            .background(if (assessable) color else color.copy(alpha = 0.3f), RoundedCornerShape(topStart = 3.dp, topEnd = 3.dp)))
    }
}

@Composable
private fun Legend(c: Color, label: String) {
    Box(Modifier.size(8.dp).background(c, RoundedCornerShape(2.dp)))
    Text(" $label", fontSize = 11.sp, color = Muted)
}

// ---------- 아래 탭 ----------

enum class Tab(val label: String) { TODAY("오늘"), DIET("식단"), CHAT("상담") }

@Composable
fun TabBar(selected: Tab, onSelect: (Tab) -> Unit) {
    Surface(color = Color.White) {
        Column {
            HorizontalDivider(color = Hair)
            Row(Modifier.fillMaxWidth().navigationBarsPadding().height(58.dp)) {
                Tab.entries.forEach { t ->
                    val on = t == selected
                    Column(Modifier.weight(1f).fillMaxHeight().clickable { onSelect(t) }.semantics { contentDescription = "${t.label} 탭" },
                        horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.Center) {
                        Box(Modifier.width(20.dp).height(3.dp).background(if (on) InkTone else Color.Transparent, RoundedCornerShape(2.dp)))
                        Spacer(Modifier.height(6.dp))
                        Text(t.label, fontSize = 14.sp, fontWeight = if (on) FontWeight.Bold else FontWeight.Medium,
                            color = if (on) InkTone else Muted)
                    }
                }
            }
        }
    }
}
