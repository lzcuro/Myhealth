"""시각화 카드: Analysis JSON의 엔진 값을 앱이 바로 그릴 차트 카드로 바꾼다 (docs/decisions/2026-11-30-visual-cards.md).

LLM 코칭은 문장이라 "나트륨이 기준을 넘은 날이 언제인가" 같은 세부를 다 담지 못한다. 그 세부를 엔진 값으로 그린다.

원칙
- 숫자와 판정은 analysis에 이미 있는 것만 쓴다. 여기서 새로 판정하지 않는다.
  나트륨 초과일은 weekly_summary.sodium.days_above, 카페인 초과일은 daily_series[].caffeine_over_limit,
  에너지 비율 판정은 weekly_summary.energy_share_pct.reference[].status, 주간 변화는 trend.metrics[].change다.
- 표시 문자열(단위, 천 단위 쉼표, 요일, 한국어 이름, 설명 한 줄)도 여기서 만든다. 앱(Kotlin)은 그리기만 한다.
- LLM 출력과 무관하다. 분석이 끝나면 바로 만들 수 있어, 코칭을 쓰는 동안에도 보여 줄 수 있다.

카드 종류 (type)
  daily_bars   7일 막대 + 기준선. 기준을 넘은 날은 강조하고, 그날 많이 보탠 식품을 적는다.
  trend_line   지지난주·지난주·이번 주 세 점. 엔진의 변화 판정(나아짐·나빠짐·기준 밖 그대로)을 붙인다.
  range_bars   영양소마다 총열량 대비 비율과 참조 범위.
  meal_split   끼니별 열량 비율 한 줄 막대.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from baymax.config import load_weekly_trend_config

_DOW = "월화수목금토일"
_NUTRIENT_KO = {"protein": "단백질", "carbohydrate": "탄수화물", "fat": "지방", "saturated_fat": "포화지방", "sugar": "당류"}
_MEAL_KO = {"breakfast": "아침", "morning_snack": "오전 간식", "lunch": "점심", "afternoon_snack": "오후 간식",
            "dinner": "저녁", "evening_snack": "저녁 간식", "unknown": "기타"}
_MEAL_ORDER = list(_MEAL_KO)
_CHANGE_KO = {"improved": "나아짐", "worsened": "나빠짐", "still_out": "기준 밖 그대로", "maintained": "비슷함",
              "unchanged": "그대로"}
_STATUS_KO = {"above": "기준보다 높음", "below": "기준보다 낮음", "within": "기준 안"}
_UNIT_KO = {"points": "점", "days": "일", "mg/day": "mg", "g/day": "g", "%": "%"}
_WEEK_KO = {"W-2": "2주 전", "W-1": "지난주", "W0": "이번 주"}
MAX_TREND_CARDS = 3


def _num(v: float | int | None, unit: str = "") -> str | None:
    if v is None:
        return None
    s = f"{v:,.0f}" if abs(v) >= 100 or float(v).is_integer() else f"{v:,.1f}"
    return s + unit


def _md(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.month}월 {d.day}일({_DOW[d.weekday()]})"


def _day_points(rows: list[dict[str, Any]], key: str, unit: str, over: set[str],
                recorded: set[str]) -> list[dict[str, Any]]:
    out = []
    for r in rows:
        d = date.fromisoformat(r["date"])
        v = r.get(key)
        out.append({"date": r["date"], "label": str(d.day), "sub": _DOW[d.weekday()], "value": v,
                    "display": _num(v, unit), "over": r["date"] in over, "recorded": r["date"] in recorded})
    return out


def _recorded(analysis: dict[str, Any]) -> set[str]:
    return {r["date"] for r in analysis.get("daily_series", []) if r.get("record_status") == "has_records"}


def sodium_card(analysis: dict[str, Any]) -> dict[str, Any] | None:
    chart = analysis.get("charts", {}).get("daily_energy_sodium")
    sodium = analysis.get("weekly_summary", {}).get("sodium") or {}
    if not chart or not any(r.get("sodium_mg") is not None for r in chart["data"]):
        return None
    above = list(sodium.get("days_above") or [])
    limit = sodium.get("daily_limit_mg")
    if above:
        caption = f"참조 기준을 넘은 날: {', '.join(_md(d) for d in above)}"
    elif limit is not None and sodium.get("days_assessed"):
        caption = "참조 기준을 넘은 날이 없어요"
    else:
        caption = "두 끼 이상 기록한 날이 적어 기준과 비교하지 않았어요"
    notes = []
    for day, items in (sodium.get("contributors") or {}).items():
        foods = ", ".join(f"{i['title']} {_num(i['amount'], 'mg')}" for i in items)
        notes.append(f"{_md(day)}: {foods}")
    return {"type": "daily_bars", "id": "sodium_daily", "title": "날마다 나트륨", "unit": "mg",
            "reference": {"value": limit, "label": f"참조 기준 {_num(limit, 'mg')}"} if limit is not None else None,
            "points": _day_points(chart["data"], "sodium_mg", "mg", set(above), _recorded(analysis)),
            "caption": caption, "notes": notes,
            "footnote": "기록된 식사 기준이에요. 기준은 하루 합계와 비교했어요."}


def caffeine_card(analysis: dict[str, Any]) -> dict[str, Any] | None:
    rows = analysis.get("daily_series", [])
    chart = analysis.get("charts", {}).get("caffeine_daily")
    if not chart or not any((r.get("caffeine_mg_known_subtotal") or 0) > 0 for r in rows):
        return None  # 카페인 음료 기록이 없으면 그리지 않는다(판정하지 않은 주)
    over = {r["date"] for r in rows if r.get("caffeine_over_limit")}
    limit = next((d.get("configured_limit_mg") for d in chart["data"] if d.get("configured_limit_mg") is not None), None)
    pts = _day_points(chart["data"], "caffeine_known_subtotal_mg", "mg", over, _recorded(analysis))
    return {"type": "daily_bars", "id": "caffeine_daily", "title": "날마다 카페인", "unit": "mg",
            "reference": {"value": limit, "label": f"참조 기준 {_num(limit, 'mg')}"} if limit is not None else None,
            "points": pts,
            "caption": (f"참조 기준을 넘은 날: {', '.join(_md(d) for d in sorted(over))}" if over else "참조 기준을 넘은 날이 없어요"),
            "notes": [], "footnote": "제품 카탈로그에서 함량을 확인한 음료만 더했어요."}


def trend_cards(analysis: dict[str, Any]) -> list[dict[str, Any]]:
    trend = analysis.get("trend") or {}
    if not trend.get("available"):
        return []
    cfg = {m["id"]: m for m in load_weekly_trend_config()["metrics"]}
    rows = {m["metric_id"]: m for m in trend["metrics"]}
    weeks = [_WEEK_KO.get(w["label"], w["label"]) for w in trend["weeks"]]
    order = list(trend.get("highlights") or []) + [m for m in rows if m not in (trend.get("highlights") or [])]
    out = []
    for mid in order:
        r, c = rows.get(mid), cfg.get(mid)
        if not r or not c or r["change"] not in ("improved", "worsened", "still_out"):
            continue
        if sum(v is not None for v in r["values"]) < 2 or mid in ("eligible_days",):
            continue
        unit = _UNIT_KO.get(c.get("unit", ""), "")
        out.append({"type": "trend_line", "id": f"trend_{mid}", "title": c["label_ko"], "unit": unit,
                    "change": r["change"], "change_ko": _CHANGE_KO[r["change"]],
                    "points": [{"label": w, "value": v, "display": _num(v, unit)} for w, v in zip(weeks, r["values"])]})
        if len(out) >= MAX_TREND_CARDS:
            break
    return out


def energy_share_card(analysis: dict[str, Any]) -> dict[str, Any] | None:
    es = analysis.get("weekly_summary", {}).get("energy_share_pct") or {}
    values, refs = es.get("values") or {}, es.get("reference") or {}
    rows = []
    for n, label in _NUTRIENT_KO.items():
        v = values.get(n)
        if v is None:
            continue
        ref = refs.get(n) or {}
        rows.append({"label": label, "value": v, "display": _num(v, "%"), "min": ref.get("min"), "max": ref.get("max"),
                     "status": ref.get("status"), "status_ko": _STATUS_KO.get(ref.get("status") or "", "")})
    if not rows:
        return None
    top = max([r["value"] for r in rows] + [r["max"] or 0 for r in rows])
    return {"type": "range_bars", "id": "energy_share", "title": "총열량에서 온 비율", "axis_max": max(60, min(100, top + 10)),
            "rows": rows, "footnote": "색 띠는 참조 범위예요. 기록된 식사의 열량 기준이에요."}


def meal_card(analysis: dict[str, Any]) -> dict[str, Any] | None:
    chart = analysis.get("charts", {}).get("meal_distribution")
    if not chart or not chart.get("data"):
        return None
    segs = sorted(chart["data"], key=lambda x: _MEAL_ORDER.index(x["meal_type"]) if x["meal_type"] in _MEAL_ORDER else 99)
    return {"type": "meal_split", "id": "meal_distribution", "title": "끼니별 열량",
            "segments": [{"label": _MEAL_KO.get(s["meal_type"], "기타"), "share": s["share_pct"],
                          "display": _num(s["share_pct"], "%")} for s in segs if s.get("share_pct")]}


def build_visuals(analysis: dict[str, Any]) -> list[dict[str, Any]]:
    """사용자 화면에 그릴 카드 목록. 이번 주 판정과 관련된 것부터: 나트륨(초과일이 있으면 맨 앞) → 주간 변화 →
    에너지 비율 → 카페인 → 끼니 분포."""
    sodium = sodium_card(analysis)
    sodium_first = bool(sodium and (analysis.get("weekly_summary", {}).get("sodium") or {}).get("days_above"))
    cards: list[dict[str, Any] | None] = []
    if sodium_first:
        cards.append(sodium)
    cards += trend_cards(analysis)
    cards.append(energy_share_card(analysis))
    if not sodium_first:
        cards.append(sodium)
    cards += [caffeine_card(analysis), meal_card(analysis)]
    return [c for c in cards if c]
