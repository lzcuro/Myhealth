package com.baymax.demo

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.drawText
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import org.json.JSONArray
import org.json.JSONObject

/**
 * 시각화 카드 그리기. 카드 내용(값, 표시 문자열, 판정, 설명)은 모두 Python baymax.visuals가 엔진 값으로 만든다.
 * 여기서는 그리기만 하고 숫자를 계산하거나 판정하지 않는다(축 눈금 비율만 정한다).
 * docs/decisions/2026-11-30-visual-cards.md
 */
sealed class VisualCard(val title: String) {
    data class DayPoint(val label: String, val sub: String, val value: Double?, val display: String?, val over: Boolean, val recorded: Boolean)
    data class WeekPoint(val label: String, val value: Double?, val display: String?)
    data class RangeRow(val label: String, val value: Double, val display: String, val min: Double?, val max: Double?, val status: String?, val statusKo: String)
    data class Segment(val label: String, val share: Double, val display: String)

    class DailyBars(title: String, val refValue: Double?, val refLabel: String?, val points: List<DayPoint>,
                    val caption: String, val notes: List<String>, val footnote: String?) : VisualCard(title)
    class TrendLine(title: String, val change: String, val changeKo: String, val points: List<WeekPoint>) : VisualCard(title)
    class RangeBars(title: String, val axisMax: Double, val rows: List<RangeRow>, val footnote: String?) : VisualCard(title)
    class MealSplit(title: String, val segments: List<Segment>) : VisualCard(title)
}

private fun JSONObject.dbl(k: String): Double? = if (isNull(k) || !has(k)) null else optDouble(k)
private fun JSONObject.str(k: String): String? = if (isNull(k) || !has(k)) null else optString(k)
private fun <T> JSONArray?.map(f: (JSONObject) -> T): List<T> = if (this == null) emptyList() else (0 until length()).map { f(getJSONObject(it)) }

fun parseVisuals(a: JSONArray?): List<VisualCard> = a.map { c ->
    val t = c.optString("title")
    when (c.optString("type")) {
        "daily_bars" -> VisualCard.DailyBars(t, c.optJSONObject("reference")?.dbl("value"), c.optJSONObject("reference")?.str("label"),
            c.optJSONArray("points").map { p -> VisualCard.DayPoint(p.optString("label"), p.optString("sub"), p.dbl("value"), p.str("display"), p.optBoolean("over"), p.optBoolean("recorded")) },
            c.optString("caption"), c.optJSONArray("notes")?.let { n -> (0 until n.length()).map(n::getString) } ?: emptyList(), c.str("footnote"))
        "trend_line" -> VisualCard.TrendLine(t, c.optString("change"), c.optString("change_ko"),
            c.optJSONArray("points").map { p -> VisualCard.WeekPoint(p.optString("label"), p.dbl("value"), p.str("display")) })
        "range_bars" -> VisualCard.RangeBars(t, c.optDouble("axis_max", 100.0),
            c.optJSONArray("rows").map { r -> VisualCard.RangeRow(r.optString("label"), r.optDouble("value"), r.optString("display"), r.dbl("min"), r.dbl("max"), r.str("status"), r.optString("status_ko")) },
            c.str("footnote"))
        "meal_split" -> VisualCard.MealSplit(t, c.optJSONArray("segments").map { s -> VisualCard.Segment(s.optString("label"), s.optDouble("share"), s.optString("display")) })
        else -> null
    }
}.filterNotNull()

// 색: 한 계열은 앱 청록. 기준 초과는 상태색(serious)이고 늘 글자(날짜·값·"기준 초과")와 함께 쓴다.
private val Serious = Color(0xFFF18A59)
private val Ink = Color(0xFF191919)
private val Grid = Color(0xFFE2E8F0)
private val NoData = Color(0xFFF1F5F9)
// 끼니 분포: 검증된 범주색 순서(dataviz reference palette 1~6, 밝은 배경 PASS). 대비 3:1 미만 색이 있어 범례에 이름·값을 늘 적는다
private val Categorical = listOf(Color(0xFF257DE0), Color(0xFFF47230), Color(0xFF00B894), Color(0xFFF2A600), Color(0xFFEE7FAC), Color(0xFF008A17))

@Composable
fun VisualCardView(c: VisualCard) = SectionCard(c.title) {
    when (c) {
        is VisualCard.DailyBars -> DailyBarsChart(c)
        is VisualCard.TrendLine -> TrendLineChart(c)
        is VisualCard.RangeBars -> RangeBarsChart(c)
        is VisualCard.MealSplit -> MealSplitChart(c)
    }
}

/** 7일 막대 + 점선 기준선. 기준을 넘은 날은 상태색 막대와 값 표시. 막대를 누르면 그날 값을 보여 준다. */
@Composable
private fun DailyBarsChart(c: VisualCard.DailyBars) {
    var picked by remember(c) { mutableStateOf<Int?>(null) }
    val measurer = rememberTextMeasurer()
    val maxV = (c.points.mapNotNull { it.value } + listOfNotNull(c.refValue)).maxOrNull()?.takeIf { it > 0 } ?: 1.0
    val top = maxV * 1.18
    val sel = picked?.let { c.points.getOrNull(it) }
    Row(verticalAlignment = Alignment.CenterVertically) {
        Text(sel?.let { "${it.label}일(${it.sub}) ${it.display ?: "기록 없음"}" } ?: "막대를 누르면 그날 값을 볼 수 있어요",
            fontSize = 13.sp, color = if (sel != null) Ink else Muted, modifier = Modifier.weight(1f))
        c.refLabel?.let {
            Canvas(Modifier.size(18.dp, 10.dp)) {
                drawLine(Muted, Offset(0f, size.height / 2), Offset(size.width, size.height / 2), 2.dp.toPx(),
                    pathEffect = PathEffect.dashPathEffect(floatArrayOf(6f, 5f)))
            }
            Text(" $it", fontSize = 12.sp, color = Muted)
        }
    }
    Canvas(Modifier.fillMaxWidth().height(150.dp).padding(top = 6.dp).pointerInput(c) {
        detectTapGestures { o -> picked = (o.x / (size.width / c.points.size)).toInt().coerceIn(0, c.points.size - 1) }
    }) {
        val slot = size.width / c.points.size
        val barW = minOf(slot * 0.5f, 28.dp.toPx())
        val y = { v: Double -> (size.height * (1 - v / top)).toFloat() }
        drawLine(Grid, Offset(0f, size.height), Offset(size.width, size.height), 1.dp.toPx())
        c.points.forEachIndexed { i, p ->
            val cx = slot * i + slot / 2
            val v = p.value
            if (v == null || !p.recorded) {
                drawRoundRect(NoData, Offset(cx - barW / 2, size.height - 4.dp.toPx()), Size(barW, 4.dp.toPx()), CornerRadius(2.dp.toPx()))
                return@forEachIndexed
            }
            val yTop = y(v)
            val color = if (p.over) Serious else Teal
            val alpha = if (picked == null || picked == i) 1f else 0.45f
            // 위쪽만 둥글게: 둥근 사각형 + 아래쪽을 덮는 사각형
            val h = size.height - yTop
            drawRoundRect(color.copy(alpha = alpha), Offset(cx - barW / 2, yTop), Size(barW, h), CornerRadius(4.dp.toPx()))
            if (h > 4.dp.toPx()) drawRect(color.copy(alpha = alpha), Offset(cx - barW / 2, yTop + 4.dp.toPx()), Size(barW, h - 4.dp.toPx()))
            if (p.over && p.display != null) {
                val t = measurer.measure(p.display, TextStyle(fontSize = 10.sp, color = Ink, fontWeight = FontWeight.SemiBold))
                drawText(t, topLeft = Offset((cx - t.size.width / 2f).coerceIn(0f, size.width - t.size.width), (yTop - t.size.height - 2.dp.toPx()).coerceAtLeast(0f)))
            }
        }
        c.refValue?.let { r ->
            drawLine(Muted, Offset(0f, y(r)), Offset(size.width, y(r)), 1.5.dp.toPx(),
                pathEffect = PathEffect.dashPathEffect(floatArrayOf(10f, 8f)), cap = StrokeCap.Round)
        }
    }
    Row(Modifier.fillMaxWidth()) {
        c.points.forEach { p ->
            Column(Modifier.weight(1f), horizontalAlignment = Alignment.CenterHorizontally) {
                Text(p.label, fontSize = 12.sp, fontWeight = if (p.over) FontWeight.Bold else FontWeight.Normal)
                Text(p.sub, fontSize = 11.sp, color = Muted)
            }
        }
    }
    val anyOver = c.points.any { it.over }
    Row(verticalAlignment = Alignment.Top, modifier = Modifier.padding(top = 4.dp)) {
        if (anyOver) Text("▲ ", color = Serious, fontSize = 13.sp)
        Text(c.caption, fontSize = 14.sp, fontWeight = if (anyOver) FontWeight.SemiBold else FontWeight.Normal)
    }
    if (c.notes.isNotEmpty()) {
        Text("그날 많이 보탠 식품", fontSize = 12.sp, color = Muted, modifier = Modifier.padding(top = 2.dp))
        c.notes.forEach { Text("• $it", fontSize = 13.sp, lineHeight = 19.sp) }
    }
    c.footnote?.let { Hint(it) }
}

/** 세 주 꺾은선. 색과 함께 변화 판정 글자(나아짐·나빠짐)를 붙인다. 값은 점마다 적는다(3개뿐). */
@Composable
private fun TrendLineChart(c: VisualCard.TrendLine) {
    val measurer = rememberTextMeasurer()
    val color = when (c.change) { "improved" -> Good; "worsened" -> Serious; else -> Muted }
    val vals = c.points.mapNotNull { it.value }
    Row(verticalAlignment = Alignment.CenterVertically) {
        Text("지난 3주", fontSize = 13.sp, color = Muted, modifier = Modifier.weight(1f))
        Text(c.changeKo, fontSize = 12.sp, fontWeight = FontWeight.SemiBold, color = if (c.change == "worsened") Color(0xFF9A3412) else Ink,
            modifier = Modifier.background(color.copy(alpha = 0.16f), RoundedCornerShape(50)).padding(horizontal = 8.dp, vertical = 3.dp))
    }
    if (vals.isEmpty()) return
    val lo = vals.min(); val hi = vals.max()
    val pad = ((hi - lo).takeIf { it > 0 } ?: maxOf(1.0, hi * 0.2)) * 0.35
    Canvas(Modifier.fillMaxWidth().height(110.dp).padding(top = 8.dp)) {
        val slot = size.width / c.points.size
        val top = 22.dp.toPx(); val bottom = size.height - 6.dp.toPx()
        fun y(v: Double) = (bottom - (v - (lo - pad)) / ((hi + pad) - (lo - pad)) * (bottom - top)).toFloat()
        drawLine(Grid, Offset(0f, size.height), Offset(size.width, size.height), 1.dp.toPx())
        val pts = c.points.mapIndexedNotNull { i, p -> p.value?.let { Triple(i, Offset(slot * i + slot / 2, y(it)), p) } }
        pts.zipWithNext().forEach { (a, b) -> drawLine(color, a.second, b.second, 2.dp.toPx(), cap = StrokeCap.Round) }
        pts.forEach { (i, o, p) ->
            val last = i == c.points.lastIndex
            drawCircle(Color.White, if (last) 7.dp.toPx() else 6.dp.toPx(), o)
            drawCircle(if (last) color else color.copy(alpha = 0.6f), if (last) 5.dp.toPx() else 4.dp.toPx(), o)
            p.display?.let {
                val t = measurer.measure(it, TextStyle(fontSize = 12.sp, color = Ink, fontWeight = if (last) FontWeight.Bold else FontWeight.Normal))
                drawText(t, topLeft = Offset(o.x - t.size.width / 2f, (o.y - t.size.height - 6.dp.toPx()).coerceAtLeast(0f)))
            }
        }
    }
    Row(Modifier.fillMaxWidth()) {
        c.points.forEach { p ->
            Text(p.label + if (p.value == null) " (기록 부족)" else "", fontSize = 12.sp, color = Muted,
                modifier = Modifier.weight(1f), textAlign = androidx.compose.ui.text.style.TextAlign.Center)
        }
    }
}

/** 영양소마다 0~axis 막대: 참조 범위는 옅은 띠, 값은 막대와 글자. 기준 밖은 상태색 + "기준보다 높음/낮음" 글자. */
@Composable
private fun RangeBarsChart(c: VisualCard.RangeBars) {
    c.rows.forEach { r ->
        val out = r.status == "above" || r.status == "below"
        Column(Modifier.padding(vertical = 3.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(r.label, fontSize = 13.sp, modifier = Modifier.weight(1f))
                Text(r.display, fontSize = 13.sp, fontWeight = FontWeight.SemiBold)
                if (r.statusKo.isNotEmpty()) Text("  ${r.statusKo}", fontSize = 12.sp,
                    color = if (out) Color(0xFF9A3412) else Muted, fontWeight = if (out) FontWeight.SemiBold else FontWeight.Normal)
            }
            Canvas(Modifier.fillMaxWidth().height(14.dp).padding(top = 4.dp)) {
                val x = { v: Double -> (size.width * (v / c.axisMax)).toFloat().coerceIn(0f, size.width) }
                drawRoundRect(NoData, Offset.Zero, size, CornerRadius(4.dp.toPx()))
                if (r.min != null || r.max != null) {
                    val a = x(r.min ?: 0.0); val b = x(r.max ?: c.axisMax)
                    drawRect(TealSoft, Offset(a, 0f), Size(b - a, size.height))
                }
                val w = x(r.value)
                drawRoundRect(if (out) Serious else Teal, Offset(0f, size.height * 0.25f), Size(w, size.height * 0.5f), CornerRadius(3.dp.toPx()))
            }
        }
    }
    Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(top = 2.dp)) {
        Box(Modifier.size(14.dp, 8.dp).background(TealSoft))
        Text(" 참조 범위", fontSize = 12.sp, color = Muted)
    }
    c.footnote?.let { Hint(it) }
}

/** 끼니별 열량 비율 한 줄 막대(조각 사이 2dp 틈) + 이름·값 범례. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun MealSplitChart(c: VisualCard.MealSplit) {
    Row(Modifier.fillMaxWidth().height(18.dp), horizontalArrangement = Arrangement.spacedBy(2.dp)) {
        c.segments.forEachIndexed { i, s ->
            Box(Modifier.weight(s.share.toFloat().coerceAtLeast(0.5f)).height(18.dp)
                .background(Categorical[i % Categorical.size], RoundedCornerShape(4.dp)))
        }
    }
    FlowRow(horizontalArrangement = Arrangement.spacedBy(12.dp), modifier = Modifier.padding(top = 6.dp)) {
        c.segments.forEachIndexed { i, s ->
            Row(verticalAlignment = Alignment.CenterVertically) {
                Box(Modifier.size(10.dp).background(Categorical[i % Categorical.size], CircleShape))
                Spacer(Modifier.width(4.dp))
                Text("${s.label} ${s.display}", fontSize = 13.sp)
            }
        }
    }
}
