"""diet_coaching_v3 입력 구성. 결정: docs/decisions/2026-11-29-coaching-input-v3.md

v1(coaching.build_coaching_context)과 같은 Analysis JSON, 같은 insight 선택, 같은 evidence ref를 쓴다.
다른 점은 엔진이 이미 내린 판정을 모델이 다시 해석하지 않게 한 것이다.
  - 상태 코드(decision_status, not_assessed 이유, rule_id, facts.status) 대신 해석 문장(meaning)을 준다.
  - 추천 방향(direction: 줄이기/늘리기)을 준다.
  - 각 evidence 값에 범위 설명(기간 전체 비율, 하루 평균, 그날 합계 등)을 붙인다. [값, 단위, 범위]
  - 기여 식품의 끼니를 한국어로 준다. [양, 단위, 날짜, 끼니, 식품명]
  - 판정하지 않은 것의 숫자는 보내지 않는다. 점수를 내지 않은 주의 항목 점수, 카페인을 판정하지 않은 주의 카페인 기준·일수.
해석 문장은 prompts/diet_coaching_v3.context.yaml에 있고 숫자·날짜를 넣지 않는다.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Any

import yaml

from baymax.agent.coaching import MAX_INSIGHT_PRIORITY, MAX_INSIGHTS, PROMPTS

PROMPT_VERSION = "diet_coaching_v3"
CONTEXT_PATH = PROMPTS / f"{PROMPT_VERSION}.context.yaml"
RECORD_REFS = ("ev-period-start", "ev-period-end", "ev-days-in-period", "ev-days-with-records", "ev-eligible-days",
               "ev-days-without-records", "ev-low-meal-coverage-days")


@lru_cache(maxsize=1)
def phrases() -> dict[str, Any]:
    return yaml.safe_load(CONTEXT_PATH.read_text(encoding="utf-8"))


def _key_part(ref: str, prefix: str, suffix: str) -> str:
    body = ref[len(prefix):]
    return body[: -len(suffix)] if suffix and body.endswith(suffix) else body


def scope(ref: str) -> str | None:
    p = phrases()
    for s in p["scopes"]:
        prefix, suffix = s["prefix"], s.get("suffix", "")
        if not ref.startswith(prefix) or (suffix and not ref.endswith(suffix)):
            continue
        part = _key_part(ref, prefix, suffix)
        nutrient = part.rsplit("-", 1)[-1] if prefix == "ev-day-" else part
        return s["text"].format(nutrient=p["nutrients"].get(nutrient, nutrient),
                                component=p["score_components"].get(part, part))
    return None


def _evidence(by_ref: dict[str, dict[str, Any]], refs: list[str]) -> dict[str, list[Any]]:
    meals = phrases()["meals"]
    out = {}
    for r in refs:
        if r not in by_ref:
            continue
        e = by_ref[r]
        if "food" in e:
            out[r] = [e["value"], e["unit"], e["date"], meals.get(e["meal_type"], e["meal_type"]), e["food"]]
        else:
            s = scope(r)
            out[r] = [e["value"], e["unit"], s] if s else [e["value"], e["unit"]]
    return out


def _records(analysis: dict[str, Any], by_ref: dict[str, dict[str, Any]]) -> dict[str, Any]:
    p = phrases()["records"]
    gaps = [k for k, ref in (("no_records", "ev-days-without-records"), ("low_coverage", "ev-low-meal-coverage-days"))
            if by_ref.get(ref, {}).get("value")]
    refs = [r for r in RECORD_REFS if r not in ("ev-days-without-records", "ev-low-meal-coverage-days")
            or by_ref.get(r, {}).get("value")]
    if not gaps:  # 기록에 문제가 없는 주는 해석을 붙이지 않는다. 붙이면 모델이 summary를 기록 상태로 채운다
        return {"evidence": _evidence(by_ref, refs)}
    return {"meaning": " ".join([p[k] for k in gaps] + [p["excluded"]]), "evidence": _evidence(by_ref, refs)}


def _score(analysis: dict[str, Any], by_ref: dict[str, dict[str, Any]]) -> dict[str, Any]:
    p = phrases()["score"]
    s = analysis["diet_score"]
    if s["status"] != "scored":
        return {"meaning": p["insufficient_data"]}
    comps = s["components"]
    out: dict[str, Any] = {"meaning": p["scored"].format(band=s["band_ko"])}
    skipped = [f"{phrases()['score_components'].get(n, n)}({p['reasons'].get(c['reason'], c['reason'])})"
               for n, c in comps.items() if c["status"] != "assessed"]
    if skipped:
        out["meaning"] += " " + p["not_assessed"].format(items=", ".join(skipped))
    out["evidence"] = _evidence(by_ref, ["ev-score", *[f"ev-score-{n}" for n, c in comps.items() if c["status"] == "assessed"]])
    return out


def _caffeine(analysis: dict[str, Any], by_ref: dict[str, dict[str, Any]]) -> dict[str, Any] | None:
    if "stimulants" not in analysis:
        return None
    status = analysis["stimulants"]["caffeine"]["decision_status"]
    p = phrases()["caffeine"]
    out: dict[str, Any] = {"meaning": p.get(status, p["no_record"])}
    if status in ("over_limit", "below_limit", "partially_assessable"):
        refs = ["ev-caffeine-limit"]
        if status == "partially_assessable":
            refs.append("ev-caffeine-unknown-days")
        out["evidence"] = _evidence(by_ref, refs)
    return out


def _insight(i: dict[str, Any], by_ref: dict[str, dict[str, Any]]) -> dict[str, Any]:
    p = phrases()
    rule = p["insights"].get(i["rule_id"], {})
    facts = i.get("facts", {})
    nutrient = p["nutrients"].get(facts.get("nutrient", ""), facts.get("nutrient", ""))
    if i["rule_id"] == "ENERGY_SHARE_OUT_OF_REFERENCE":
        d = facts.get("status", "above")
        meaning, direction = rule[d], rule[f"direction_{d}"]
    else:
        meaning, direction = rule.get("meaning", ""), rule.get("direction")
    if facts.get("is_lower_bound"):
        meaning += " " + rule["lower_bound"]
    if i["rule_id"] == "CAFFEINE_DATA_INCOMPLETE" and facts.get("unknown_titles"):
        meaning += f" 확인하지 못한 음료: {', '.join(facts['unknown_titles'])}."
    if any(r.startswith("ev-food-") for r in i["evidence_refs"]):
        meaning += " " + p["food_note"]
    out: dict[str, Any] = {"priority": i["priority"], "meaning": meaning.format(nutrient=nutrient)}
    if direction:
        out["direction"] = direction.format(nutrient=nutrient)
    out["evidence"] = _evidence(by_ref, i["evidence_refs"])
    return out


def build_coaching_context_v3(analysis: dict[str, Any]) -> dict[str, Any]:
    by_ref = {e["ref"]: e for e in analysis["evidence"]}
    selected = [i for i in analysis["insights"] if i["priority"] <= MAX_INSIGHT_PRIORITY][:MAX_INSIGHTS]
    context: dict[str, Any] = {
        "records": _records(analysis, by_ref),
        "diet_score": _score(analysis, by_ref),
    }
    if (caf := _caffeine(analysis, by_ref)) is not None:
        context["caffeine"] = caf
    context["insights"] = [_insight(i, by_ref) for i in selected]
    context["charts"] = list(analysis.get("charts", {}))
    return context


# --- diet_coaching_v3_trend: v3 입력에 주간 비교(trend) 블록을 더한다 ---
# 결정: docs/decisions/2026-11-29-weekly-trend-comparison.md
# trend가 없거나 비교할 수 없는 주(trend.available false)면 v3 입력과 같다.

TREND_PROMPT_VERSION = "diet_coaching_v3_trend"
TREND_CONTEXT_PATH = PROMPTS / f"{TREND_PROMPT_VERSION}.context.yaml"
_REFERENCE_KINDS = ("reference_min", "reference_range")


@lru_cache(maxsize=1)
def trend_phrases() -> dict[str, Any]:
    return yaml.safe_load(TREND_CONTEXT_PATH.read_text(encoding="utf-8"))


def _trend_value(row: dict[str, Any], j: int) -> float | None:
    v = row["values"][j]
    if v is None:
        return None
    if "days_assessed" in row:  # 일수 지표는 비율로 움직임을 본다
        return v / row["days_assessed"][j]
    return v


def _trend_meaning(row: dict[str, Any]) -> str:
    p = trend_phrases()
    parts = []
    old, new = _trend_value(row, -2), _trend_value(row, -1)
    if old is not None and new is not None and old != new:
        parts.append(p["subjects"][row["metric_id"]] + " " + p["moved"]["up" if new > old else "down"])
    else:
        parts.append(p["subjects"][row["metric_id"]].rstrip("이가은는 ") + ":")
    statuses = row.get("reference_status")
    if row["change"] == "still_out" and statuses and statuses[-2] != statuses[-1]:
        parts.append(p["crossed"])
    else:
        parts.append(p["changes"][row["change"]])
    if statuses and statuses[-1]:
        parts.append(p["reference_status"][statuses[-1]])
    if row["streak"] in p["streaks"]:
        parts.append(p["streaks"][row["streak"]])
    return " ".join(parts)


def _trend_evidence(row: dict[str, Any], weeks: list[str], by_ref: dict[str, dict[str, Any]]) -> dict[str, list[Any]]:
    p = trend_phrases()
    use = {weeks[-2], weeks[-1]} | ({weeks[-3]} if len(weeks) >= 3 and row["streak"] in p["streaks"] else set())
    out = {}
    for ref in row["evidence_refs"]:
        week = next((w for w in weeks if ref.endswith(f"-{w.lower()}") or ref.endswith(f"-{w.lower()}-assessed")), None)
        if week not in use or ref not in by_ref:
            continue
        key = row["metric_id"] + ("_assessed" if ref.endswith("-assessed") else "")
        e = by_ref[ref]
        out[ref] = [e["value"], e["unit"], p["scopes"][key].format(week=p["weeks"][week])]
    return out


def _trend_focus(trend: dict[str, Any], analysis: dict[str, Any], by_ref: dict[str, dict[str, Any]]) -> str | None:
    focus = trend.get("focus")
    if not focus:
        return None
    if focus["source"] == "metric":
        return trend_phrases()["focus"].get(focus["metric_id"], {}).get(focus["direction"])
    ins = next((i for i in analysis["insights"] if i["id"] == focus["insight_id"]), None)
    return _insight(ins, by_ref).get("direction") if ins else None


def build_trend_block(analysis: dict[str, Any]) -> dict[str, Any] | None:
    trend = analysis.get("trend")
    if not trend or not trend.get("available"):
        return None
    by_ref = {e["ref"]: e for e in analysis["evidence"]}
    weeks = [w["label"] for w in trend["weeks"]]
    rows = {m["metric_id"]: m for m in trend["metrics"]}
    labels = trend_phrases()["change_labels"]
    block: dict[str, Any] = {"meaning": trend_phrases()["meaning"]}
    if (focus := _trend_focus(trend, analysis, by_ref)) is not None:
        block["focus"] = focus
    block["metrics"] = [
        {"change": labels[rows[m]["change"]], "meaning": _trend_meaning(rows[m]),
         "evidence": _trend_evidence(rows[m], weeks, by_ref)}
        for m in trend["highlights"]
    ]
    return block


def build_coaching_context_v3_trend(analysis: dict[str, Any]) -> dict[str, Any]:
    context = build_coaching_context_v3(analysis)
    block = build_trend_block(analysis)
    if block is None:
        return context
    # trend는 이번 주 관찰(insights) 앞에 둔다. summary를 지난주 대비 변화로 시작하게 한다.
    out: dict[str, Any] = {}
    for k, v in context.items():
        if k == "insights":
            out["trend"] = block
        out[k] = v
    return out


# --- diet_coaching_v3_act: v3_trend 입력에 추천 재료(actions)를 더한다 ---
# 결정: docs/decisions/2026-11-30-recommendation-material.md
# insight마다 action(바꿀 기록 식품·끼니, 방법, 더할 식품군)을, trend 지표마다 foods(지난주와 기록 횟수가 바뀐 식품)를 붙인다.
# action·foods의 뜻은 시스템 프롬프트(diet_coaching_v3_act.md)에만 적는다(입력 길이).

ACT_PROMPT_VERSION = "diet_coaching_v3_act"
ACT_CONTEXT_PATH = PROMPTS / f"{ACT_PROMPT_VERSION}.context.yaml"


@lru_cache(maxsize=1)
def act_phrases() -> dict[str, Any]:
    return yaml.safe_load(ACT_CONTEXT_PATH.read_text(encoding="utf-8"))


def _ko_units(obj: Any) -> Any:
    """evidence 리스트의 단위를 한국어 문장에 쓰기 쉬운 표기로 바꾼다 (mg/day → mg). 범위 설명에 '하루 평균'이 이미 있다."""
    units = act_phrases()["units"]
    if isinstance(obj, dict):
        return {k: _ko_units(v) for k, v in obj.items()}
    if isinstance(obj, list):
        if len(obj) >= 2 and isinstance(obj[1], str) and obj[1] in units:
            return [obj[0], units[obj[1]], *obj[2:]]
        return [_ko_units(v) for v in obj]
    return obj


def _action(item: dict[str, Any], by_ref: dict[str, dict[str, Any]]) -> dict[str, Any]:
    p = act_phrases()
    meals = phrases()["meals"]
    nutrient = phrases()["nutrients"].get(item["nutrient"], item["nutrient"])
    if item["kind"] == "reduce":
        out: dict[str, Any] = {"how": p["how"]["reduce"]}
        if item["records"]:  # 없으면(카페인) 관찰의 ev-food-* 식품에 방법을 붙인다
            out["records"] = {}
        for r in item["records"]:
            e = by_ref[r]
            out["records"][r] = [e["value"], e["unit"], e["date"], meals.get(e["meal_type"], e["meal_type"]), e["food"]]
        out["ways"] = item["ways"]
        if item["repeats"]:
            out["repeats"] = {r: [by_ref[r]["value"], p["times"], p["repeat_scope"], by_ref[r]["food"]]
                              for r in item["repeats"]}
        return out
    e = by_ref[item["meal_average"]]
    meal = meals.get(item["meal_type"], item["meal_type"])
    return {"how": p["how"]["add"], "meal": meal,
            "meal_average": {item["meal_average"]: [e["value"], e["unit"].split("/")[0],
                                                    p["meal_average_scope"].format(meal=meal, nutrient=nutrient)]},
            "meal_foods": item["meal_foods"], "add_foods": item["add_foods"]}


def build_coaching_context_v3_act(analysis: dict[str, Any]) -> dict[str, Any]:
    context = build_coaching_context_v3_trend(analysis)
    material = analysis.get("actions")
    if not material:
        return _ko_units(context)
    by_ref = {e["ref"]: e for e in analysis["evidence"]}
    p = act_phrases()
    selected = [i for i in analysis["insights"] if i["priority"] <= MAX_INSIGHT_PRIORITY][:MAX_INSIGHTS]
    for ins, block in zip(selected, context["insights"]):
        if ins["id"] in material["items"]:
            block["action"] = _action(material["items"][ins["id"]], by_ref)
    if "trend" in context and material.get("changes"):
        highlights = analysis["trend"]["highlights"]
        for mid, block in zip(highlights, context["trend"]["metrics"]):
            if mid in material["changes"]:
                block["foods"] = [
                    {"food": c["food"],
                     "evidence": {r: [by_ref[r]["value"], p["times"], p["change_scope"]["w0" if r.endswith("-w0") else "w-1"]]
                                  for r in c["refs"]}}
                    for c in material["changes"][mid]
                ]
    return _ko_units(context)
