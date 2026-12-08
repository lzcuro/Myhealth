@file:OptIn(ExperimentalLayoutApi::class)

package com.baymax.demo

import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.animateContentSize
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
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
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import android.content.Intent
import android.net.Uri
import androidx.compose.ui.Alignment
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.delay

/**
 * 오늘의 메뉴 추천 화면. 다른 AI 앱처럼 "검색 중"과 검색한 출처를 보여 준다.
 * 숫자는 레시피 DB 값(1인분)과 엔진의 참조 여유 문장만 쓴다. AI 설명은 숫자·진단 문장을 지운 뒤 보여 준다.
 */
private val Leaf = Color(0xFF2F7D5B)
private val LeafSoft = Color(0xFFE3F1EA)
private val AiTone = Color(0xFF5B4BB7)
private val AiSoft = Color(0xFFECE9FA)
private val Pref = Color(0xFFB0551E)
private val PrefSoft = Color(0xFFFBEADF)

/** 식단 탭 맨 위의 들어가는 카드. */
@Composable
fun MenuEntryCard(state: UiState, onOpen: () -> Unit) {
    val m = state.menu
    Surface(color = Color.White, shape = RoundedCornerShape(16.dp), border = BorderStroke(1.dp, Hair),
        modifier = Modifier.fillMaxWidth().clickable(enabled = !state.running && !state.chatBusy, onClick = onOpen)) {
        Row(Modifier.padding(16.dp), verticalAlignment = Alignment.CenterVertically) {
            Box(Modifier.size(44.dp).background(LeafSoft, CircleShape), contentAlignment = Alignment.Center) {
                Text("찾", color = Leaf, fontWeight = FontWeight.Bold, fontSize = 16.sp)
            }
            Spacer(Modifier.width(12.dp))
            Column(Modifier.weight(1f)) {
                Text(if (m != null && m.items.isNotEmpty()) m.title else "다음 끼니 뭐 먹을까?", fontSize = 16.sp, fontWeight = FontWeight.Bold, color = InkTone)
                Text(when {
                    m?.running == true -> "찾는 중이에요"
                    m != null && m.items.isNotEmpty() -> m.items.joinToString(" · ") { it.name }
                    else -> "취향 몇 가지를 묻고, 오늘 남은 영양에 맞는 메뉴와 근처 음식점을 찾아 드려요"
                }, fontSize = 13.sp, color = Muted, maxLines = 2)
            }
            Text("›", fontSize = 22.sp, color = Muted)
        }
    }
}

@Composable
fun MenuScreen(state: UiState, onBack: () -> Unit, onRetry: () -> Unit, onAskAgain: () -> Unit,
               onSubmit: (picked: Map<String, String>, defaults: Map<String, String>) -> Unit) {
    val m = state.menu
    Scaffold(
        topBar = {
            Row(Modifier.fillMaxWidth().background(Paper).statusBarsPadding().padding(horizontal = 4.dp, vertical = 8.dp),
                verticalAlignment = Alignment.CenterVertically) {
                TextButton(onClick = onBack) { Text("‹ 식단", fontSize = 16.sp) }
                Text(m?.title ?: "메뉴 추천", fontSize = 18.sp, fontWeight = FontWeight.Bold, textAlign = TextAlign.Center,
                    modifier = Modifier.weight(1f))
                Spacer(Modifier.width(72.dp))
            }
        },
        containerColor = Paper,
    ) { pad ->
        if (m == null) return@Scaffold
        m.ask?.let { ask ->
            AskPanel(ask, Modifier.padding(pad), onSubmit, onRetry = onAskAgain)
            return@Scaffold
        }
        Column(Modifier.padding(pad).fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp)) {
            if (m.budgetLine.isNotEmpty()) BudgetCard(m)
            ProgressCard(m)
            if (m.searches.isNotEmpty()) SourcesCard(m.sourceName, "${m.sourceSite}", m.searches, "식", Leaf, LeafSoft,
                "밖으로 보내는 것은 메뉴 이름 검색어뿐이에요. 내 기록·프로필은 보내지 않아요.")
            if (m.placeSearches.isNotEmpty()) SourcesCard("${PlaceSearch.SOURCE_NAME} 주변 음식점", "반경 ${"%.1f".format(m.placeRadiusM / 1000.0)}km · dapi.kakao.com",
                m.placeSearches, "지", Tide, Shallow, "밖으로 보내는 것은 음식 검색어와 약 100m 단위로 반올림한 위치뿐이에요.")
            m.error?.let { ErrorCard(it, onRetry) }
            m.placeNote?.let { if (!m.running) Text(it, fontSize = 12.sp, color = Muted, modifier = Modifier.padding(horizontal = 4.dp)) }
            if (m.items.isNotEmpty()) {
                if (m.explanation != null || m.steps.first { it.id == MenuStepId.EXPLAIN }.status == StageStatus.RUNNING) ExplanationCard(m)
                m.items.forEach { MenuCard(it) }
            }
            if (!m.running && m.error == null) {
                Text(m.summary, fontSize = 13.sp, color = Muted, modifier = Modifier.padding(horizontal = 4.dp))
                Text("열량·나트륨 여유는 참조 추정이에요. 개인 처방이 아니에요.", fontSize = 12.sp, color = Muted,
                    modifier = Modifier.padding(horizontal = 4.dp))
                Row(Modifier.fillMaxWidth()) {
                    TextButton(onClick = onAskAgain, modifier = Modifier.weight(1f)) { Text("취향 다시 고르기") }
                    TextButton(onClick = onRetry, modifier = Modifier.weight(1f)) { Text("같은 취향으로 다시 찾기") }
                }
            }
            Spacer(Modifier.height(24.dp))
        }
    }
}

@Composable
private fun BudgetCard(m: MenuState) {
    Surface(color = Color.White, shape = RoundedCornerShape(16.dp), modifier = Modifier.fillMaxWidth()) {
        Column(Modifier.padding(16.dp)) {
            Text(m.budgetLine, fontSize = 16.sp, fontWeight = FontWeight.SemiBold, color = InkTone)
            Text(m.note, fontSize = 12.sp, color = Muted, modifier = Modifier.padding(top = 4.dp))
            if (m.prefLabels.isNotEmpty()) {
                FlowRow(Modifier.padding(top = 10.dp), horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Text("고른 취향", fontSize = 12.sp, color = Muted, modifier = Modifier.padding(top = 3.dp))
                    m.prefLabels.forEach { Badge(it, Pref, PrefSoft) }
                }
            }
            m.reasons.forEach {
                Row(Modifier.padding(top = 8.dp)) {
                    Text("•", color = Grain, modifier = Modifier.padding(end = 6.dp))
                    Text(it, fontSize = 13.sp, color = InkTone)
                }
            }
        }
    }
}

/** 단계 목록. 지금 단계는 깜빡이는 점과 세부 문구, 끝난 단계는 걸린 시간. */
@Composable
private fun ProgressCard(m: MenuState) {
    var now by remember { mutableLongStateOf(System.currentTimeMillis()) }
    LaunchedEffect(m.running) { while (m.running) { now = System.currentTimeMillis(); delay(500) } }
    Surface(color = Color.White, shape = RoundedCornerShape(16.dp), modifier = Modifier.fillMaxWidth().animateContentSize()) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(if (m.running) "찾는 중" else if (m.error != null) "멈췄어요" else "찾았어요",
                    fontSize = 15.sp, fontWeight = FontWeight.Bold, color = InkTone, modifier = Modifier.weight(1f))
                val sec = m.totalSeconds ?: ((now - m.startedAtMs) / 1000.0)
                Text("%.0f초".format(sec), fontSize = 12.sp, color = Muted)
            }
            m.steps.forEach { s -> StepRow(s, m) }
        }
    }
}

@Composable
private fun StepRow(s: MenuStep, m: MenuState) {
    val ai = s.id == MenuStepId.THINK || s.id == MenuStepId.EXPLAIN
    Row(verticalAlignment = Alignment.Top) {
        Box(Modifier.size(20.dp), contentAlignment = Alignment.Center) {
            when (s.status) {
                StageStatus.RUNNING -> CircularProgressIndicator(Modifier.size(14.dp), strokeWidth = 2.dp, color = if (ai) AiTone else Leaf)
                StageStatus.DONE -> Text(if (s.skipped) "–" else "✓", color = if (s.skipped) Muted else Leaf, fontWeight = FontWeight.Bold)
                StageStatus.FAILED -> Text("!", color = Bad, fontWeight = FontWeight.Bold)
                StageStatus.WAITING -> Box(Modifier.size(8.dp).background(Hair, CircleShape))
            }
        }
        Spacer(Modifier.width(10.dp))
        Column(Modifier.weight(1f)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(s.id.title, fontSize = 14.sp, color = if (s.status == StageStatus.WAITING) Muted else InkTone,
                    fontWeight = if (s.status == StageStatus.RUNNING) FontWeight.SemiBold else FontWeight.Normal)
                if (ai) Badge("AI", AiTone, AiSoft)
                Spacer(Modifier.weight(1f))
                s.seconds?.let { Text("%.1f초".format(it), fontSize = 11.sp, color = Muted) }
            }
            val detail = when {
                s.id == MenuStepId.SEARCH && s.status == StageStatus.RUNNING ->
                    m.searching?.let { "검색 중 · '${it.query}' · ${m.sourceSite}" } ?: s.detail
                s.id == MenuStepId.PLACES && s.status == StageStatus.RUNNING ->
                    m.placeSearching?.let { "검색 중 · '${it.query}' 음식점 · ${PlaceSearch.SOURCE_NAME} · 반경 ${"%.1f".format(m.placeRadiusM / 1000.0)}km" } ?: s.detail
                else -> s.detail
            }
            if (detail.isNotEmpty() && (s.status == StageStatus.RUNNING || s.skipped)) {
                if (s.status == StageStatus.RUNNING) Pulsing { Text(detail, fontSize = 12.sp, color = Muted, maxLines = 2) }
                else Text(detail, fontSize = 12.sp, color = Muted)
            }
        }
    }
}

@Composable
private fun Pulsing(content: @Composable () -> Unit) {
    val a by rememberInfiniteTransition(label = "pulse").animateFloat(0.45f, 1f,
        infiniteRepeatable(tween(700), RepeatMode.Reverse), label = "a")
    Box(Modifier.alpha(a)) { content() }
}

@Composable
private fun Badge(text: String, fg: Color, bg: Color) {
    Text(text, fontSize = 10.sp, fontWeight = FontWeight.Bold, color = fg,
        modifier = Modifier.padding(start = 6.dp).background(bg, RoundedCornerShape(4.dp)).padding(horizontal = 5.dp, vertical = 1.dp))
}

/** 검색한 출처: DB 이름·사이트, 검색어마다 상태와 찾은 수. 검색어만 밖으로 나간다는 것을 함께 적는다. */
@Composable
private fun SourcesCard(name: String, site: String, searches: List<MenuSearch>, mark: String, fg: Color, bg: Color, privacy: String) {
    var open by remember { mutableStateOf(true) }
    val done = searches.count { it.status == StageStatus.DONE }
    val found = searches.sumOf { it.count ?: 0 }
    Surface(color = Color.White, shape = RoundedCornerShape(16.dp), modifier = Modifier.fillMaxWidth().animateContentSize()) {
        Column(Modifier.padding(16.dp)) {
            Row(Modifier.fillMaxWidth().clickable { open = !open }, verticalAlignment = Alignment.CenterVertically) {
                Box(Modifier.size(28.dp).background(bg, RoundedCornerShape(8.dp)), contentAlignment = Alignment.Center) {
                    Text(mark, color = fg, fontWeight = FontWeight.Bold, fontSize = 13.sp)
                }
                Spacer(Modifier.width(10.dp))
                Column(Modifier.weight(1f)) {
                    Text(name, fontSize = 14.sp, fontWeight = FontWeight.SemiBold, color = InkTone)
                    Text("$site · 검색어 ${done}/${searches.size} · ${found}건", fontSize = 12.sp, color = Muted)
                }
                Text(if (open) "접기" else "펼치기", fontSize = 12.sp, color = Teal)
            }
            AnimatedVisibility(open, enter = fadeIn()) {
                Column {
                    FlowRow(Modifier.padding(top = 12.dp), horizontalArrangement = Arrangement.spacedBy(6.dp),
                        verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        searches.forEach { QueryChip(it) }
                    }
                    Text(privacy, fontSize = 11.sp, color = Muted,
                        modifier = Modifier.padding(top = 10.dp))
                }
            }
        }
    }
}

@Composable
private fun QueryChip(q: MenuSearch) {
    val (fg, bg) = when (q.by) { "AI" -> AiTone to AiSoft; "기록" -> Grain to GrainSoft; "지도" -> Tide to Shallow; "취향" -> Pref to PrefSoft; else -> Leaf to LeafSoft }
    val border = if (q.status == StageStatus.RUNNING) fg else Hair
    Row(Modifier.border(1.dp, border, RoundedCornerShape(20.dp)).padding(start = 4.dp, end = 10.dp, top = 4.dp, bottom = 4.dp),
        verticalAlignment = Alignment.CenterVertically) {
        Text(q.by, fontSize = 10.sp, fontWeight = FontWeight.Bold, color = fg,
            modifier = Modifier.background(bg, RoundedCornerShape(10.dp)).padding(horizontal = 6.dp, vertical = 2.dp))
        Spacer(Modifier.width(6.dp))
        Text(q.query, fontSize = 13.sp, color = InkTone)
        Spacer(Modifier.width(6.dp))
        when (q.status) {
            StageStatus.RUNNING -> CircularProgressIndicator(Modifier.size(10.dp), strokeWidth = 1.5.dp, color = fg)
            StageStatus.DONE -> Text(if (q.count == 0) "없음" else "${q.count}건" + if (q.fromCache) " · 저장됨" else "",
                fontSize = 11.sp, color = Muted)
            StageStatus.FAILED -> Text("실패", fontSize = 11.sp, color = Bad)
            StageStatus.WAITING -> Text("대기", fontSize = 11.sp, color = Hair)
        }
    }
}

@Composable
private fun ExplanationCard(m: MenuState) {
    val writing = m.steps.first { it.id == MenuStepId.EXPLAIN }.status == StageStatus.RUNNING
    Surface(color = AiSoft, shape = RoundedCornerShape(16.dp), modifier = Modifier.fillMaxWidth().animateContentSize()) {
        Column(Modifier.padding(16.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text("왜 이 메뉴인가요", fontSize = 14.sp, fontWeight = FontWeight.Bold, color = AiTone)
                Badge("AI", AiTone, Color.White)
            }
            Text(m.explanation ?: "", fontSize = 14.sp, color = InkTone, lineHeight = 21.sp, modifier = Modifier.padding(top = 6.dp))
            if (writing) Text("쓰는 중… 끝나면 숫자가 들어간 문장은 지워요", fontSize = 11.sp, color = Muted, modifier = Modifier.padding(top = 6.dp))
            else if (m.explanationRemoved > 0) Text("숫자·확인할 수 없는 표현이 들어간 문장 ${m.explanationRemoved}개를 지웠어요",
                fontSize = 11.sp, color = Muted, modifier = Modifier.padding(top = 6.dp))
        }
    }
}

@Composable
private fun MenuCard(item: MenuItem) {
    Surface(color = Color.White, shape = RoundedCornerShape(16.dp), modifier = Modifier.fillMaxWidth()) {
        Column(Modifier.padding(16.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Box(Modifier.size(26.dp).background(if (item.rank == 1) Leaf else LeafSoft, CircleShape), contentAlignment = Alignment.Center) {
                    Text("${item.rank}", color = if (item.rank == 1) Color.White else Leaf, fontWeight = FontWeight.Bold, fontSize = 13.sp)
                }
                Spacer(Modifier.width(10.dp))
                Text(item.name, fontSize = 17.sp, fontWeight = FontWeight.Bold, color = InkTone, modifier = Modifier.weight(1f))
                Text(item.category + if (item.kind == "side") " · 곁들임" else "", fontSize = 12.sp, color = Muted)
            }
            val kcal = item.values.firstOrNull { it.unit == "kcal" }
            Row(Modifier.padding(top = 10.dp), verticalAlignment = Alignment.Bottom) {
                kcal?.let {
                    Text(it.value, fontSize = 24.sp, fontWeight = FontWeight.Bold, color = InkTone)
                    Text(" kcal", fontSize = 13.sp, color = Muted, modifier = Modifier.padding(bottom = 3.dp))
                }
                Spacer(Modifier.width(14.dp))
                FlowRow(Modifier.weight(1f), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    item.values.filter { it.unit != "kcal" }.forEach {
                        Column {
                            Text(it.label, fontSize = 11.sp, color = Muted)
                            Text("${it.value}${it.unit}", fontSize = 13.sp, color = InkTone, fontWeight = FontWeight.Medium)
                        }
                    }
                }
            }
            if (item.tags.isNotEmpty()) {
                FlowRow(Modifier.padding(top = 10.dp), horizontalArrangement = Arrangement.spacedBy(6.dp),
                    verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    item.tags.forEach { t ->
                        val warn = t.contains("많아요")
                        Text(t, fontSize = 12.sp, color = if (warn) Bad else Leaf,
                            modifier = Modifier.background(if (warn) GrainSoft else LeafSoft, RoundedCornerShape(8.dp))
                                .padding(horizontal = 8.dp, vertical = 3.dp))
                    }
                }
            }
            HorizontalDivider(color = Hair, modifier = Modifier.padding(top = 12.dp, bottom = 8.dp))
            Text("${item.basis} 기준 · 출처 ${item.source} · 검색어 '${item.query}'", fontSize = 11.sp, color = Muted)
            if (item.places.isNotEmpty()) {
                Text("주변 '${item.query}' 음식점", fontSize = 13.sp, fontWeight = FontWeight.SemiBold, color = InkTone,
                    modifier = Modifier.padding(top = 12.dp, bottom = 4.dp))
                item.places.forEach { PlaceRow(it) }
                Text("가게마다 실제 메뉴와 영양은 달라요. 위 영양은 같은 계열 메뉴의 참고값이에요.", fontSize = 11.sp, color = Muted,
                    modifier = Modifier.padding(top = 4.dp))
            }
        }
    }
}

@Composable
private fun PlaceRow(p: PlaceSearch.Place) {
    val context = LocalContext.current
    Row(Modifier.fillMaxWidth().clickable(enabled = p.url.isNotBlank()) {
        runCatching { context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(p.url))) }
    }.padding(vertical = 6.dp), verticalAlignment = Alignment.CenterVertically) {
        Box(Modifier.size(8.dp).background(Tide, CircleShape))
        Spacer(Modifier.width(10.dp))
        Column(Modifier.weight(1f)) {
            Text(p.name, fontSize = 14.sp, color = InkTone, fontWeight = FontWeight.Medium, maxLines = 1)
            Text(listOf(p.category, p.address).filter { it.isNotBlank() }.joinToString(" · "), fontSize = 11.sp, color = Muted, maxLines = 1)
            // 이름·업종에 검색어가 없는 매장(카카오가 다른 정보로 맞춘 곳)은 메뉴를 확인해 보라고 적는다
            if (!p.matched) Text("이름만으로는 메뉴를 알 수 없어요 · 지도에서 확인", fontSize = 11.sp, color = Grain, maxLines = 1)
        }
        p.distanceM?.let { Text(if (it >= 1000) "%.1fkm".format(it / 1000.0) else "${it}m", fontSize = 12.sp, color = Muted) }
        Text("  지도 ›", fontSize = 12.sp, color = Tide)
    }
}

@Composable
private fun ErrorCard(msg: String, onRetry: () -> Unit) {
    Surface(color = GrainSoft, shape = RoundedCornerShape(16.dp), modifier = Modifier.fillMaxWidth()) {
        Column(Modifier.padding(16.dp)) {
            Text(msg, fontSize = 14.sp, color = InkTone)
            Button(onClick = onRetry, modifier = Modifier.padding(top = 10.dp), shape = RoundedCornerShape(12.dp)) { Text("다시 찾기") }
        }
    }
}

/**
 * 취향 질문(명세 F3). 질문은 엔진이 고른 최대 3개, 한 화면, 건너뛰기 가능.
 * 자주 고른 답은 묻지 않고 위에 보여 주고, "바꾸기"를 누르면 그 질문을 다시 묻는다.
 */
@Composable
private fun AskPanel(ask: MenuAsk, modifier: Modifier, onSubmit: (Map<String, String>, Map<String, String>) -> Unit, onRetry: () -> Unit) {
    var picked by remember(ask) { mutableStateOf(mapOf<String, String>()) }
    var reopened by remember(ask) { mutableStateOf(setOf<String>()) }
    Column(modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp)) {
        when {
            ask.loading -> Box(Modifier.fillMaxWidth().padding(48.dp), contentAlignment = Alignment.Center) { CircularProgressIndicator(color = Leaf) }
            ask.error != null -> ErrorCard("질문을 불러오지 못했어요: ${ask.error}", onRetry)
            else -> {
                Text("${ask.slotLabel}, 어떤 게 끌려요?", fontSize = 20.sp, fontWeight = FontWeight.Bold, color = InkTone,
                    modifier = Modifier.padding(top = 4.dp))
                Text("고른 답으로 검색어를 정하고 메뉴 순서를 맞춰요. 답은 이 폰에만 저장돼요.", fontSize = 13.sp, color = Muted)
                val kept = ask.defaults.filter { it.question.id !in reopened }
                if (kept.isNotEmpty()) {
                    Surface(color = PrefSoft, shape = RoundedCornerShape(12.dp), modifier = Modifier.fillMaxWidth()) {
                        Column(Modifier.padding(12.dp)) {
                            Text("요즘 자주 고른 답은 그대로 쓸게요", fontSize = 13.sp, color = Pref, fontWeight = FontWeight.SemiBold)
                            kept.forEach { d ->
                                Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                                    Text("${d.question.text} → ${d.label}", fontSize = 13.sp, color = InkTone, modifier = Modifier.weight(1f))
                                    TextButton(onClick = { reopened = reopened + d.question.id }) { Text("바꾸기", fontSize = 13.sp) }
                                }
                            }
                        }
                    }
                }
                val questions = ask.defaults.filter { it.question.id in reopened }.map { it.question } + ask.questions
                questions.forEach { q ->
                    Surface(color = Color.White, shape = RoundedCornerShape(16.dp), modifier = Modifier.fillMaxWidth()) {
                        Column(Modifier.padding(16.dp)) {
                            Text(q.text, fontSize = 16.sp, fontWeight = FontWeight.SemiBold, color = InkTone)
                            FlowRow(Modifier.padding(top = 10.dp), horizontalArrangement = Arrangement.spacedBy(8.dp),
                                verticalArrangement = Arrangement.spacedBy(8.dp)) {
                                q.options.forEach { o ->
                                    val on = picked[q.id] == o.id
                                    Text(o.label, fontSize = 14.sp, color = if (on) Color.White else InkTone,
                                        fontWeight = if (on) FontWeight.SemiBold else FontWeight.Normal,
                                        modifier = Modifier
                                            .background(if (on) Pref else Color.Transparent, RoundedCornerShape(20.dp))
                                            .border(1.dp, if (on) Pref else Hair, RoundedCornerShape(20.dp))
                                            .clickable { picked = if (on) picked - q.id else picked + (q.id to o.id) }
                                            .padding(horizontal = 14.dp, vertical = 8.dp))
                                }
                            }
                        }
                    }
                }
                val defaults = kept.associate { it.question.id to it.answer }
                Button(onClick = { onSubmit(picked, defaults) }, modifier = Modifier.fillMaxWidth().padding(top = 4.dp)) {
                    Text(when {
                        picked.isNotEmpty() -> "이 취향으로 찾기"
                        defaults.isNotEmpty() -> "자주 고른 취향으로 찾기"
                        else -> "취향 없이 찾기"
                    }, fontSize = 15.sp)
                }
                Text("주변 음식점을 찾으려고 대략적인 위치를 물을 수 있어요. 거절해도 메뉴 추천은 그대로 보여 드려요.",
                    fontSize = 12.sp, color = Muted, modifier = Modifier.padding(horizontal = 4.dp))
                Spacer(Modifier.height(24.dp))
            }
        }
    }
}
