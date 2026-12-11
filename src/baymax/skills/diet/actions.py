"""추천 재료: 바꿀 끼니·식품(1)과 지난주와 달라진 식품(2)을 기록에서 고른다.

결정: docs/decisions/2026-11-30-recommendation-material.md, 설정: config/action_material.yaml

LLM은 무엇을 권할지 정하지 않는다. 엔진이 insight마다 기록의 어느 식품·끼니를 바꿀지 고르고, LLM은 그것을 문장으로 옮긴다.
판정(초과·미달·나아짐)은 insight와 trend가 이미 했다. 여기서는 판정을 새로 하지 않고 기록 식품을 고르기만 한다.

  build_action_material(analysis, previous=None) -> {"schema_version", "items", "changes", "evidence"}
    items[insight_id]   줄이기: 그 영양소를 가장 많이 보탠 기록 식품, 이번 주 같은 식품 기록 횟수, 방법
                        늘리기: 그 영양소가 가장 적은 끼니, 그 끼니의 하루 평균, 그 끼니에 기록된 식품, 더할 식품군
    changes[metric_id]  trend highlight 지표의 기여 식품이 지난주와 이번 주에 몇 번 기록됐는지 (횟수가 바뀐 것만)
  attach_actions(analysis, material) -> analysis 사본 (actions 필드 + ev-act-*/ev-chg-* evidence)
"""

from __future__ import annotations

from collections import Counter, defaultdict
from functools import lru_cache
from typing import Any

from baymax.config import ROOT, _load_yaml

SCHEMA_VERSION = "action_material.v1"


@lru_cache(maxsize=1)
def load_action_config() -> dict[str, Any]:
    return _load_yaml(ROOT / "config" / "action_material.yaml")


def _unit(nutrient: str) -> str:
    return "mg" if nutrient.endswith("_mg") else "g"


def _target(insight: dict[str, Any], cfg: dict[str, Any]) -> tuple[str, str] | None:
    """insight → (영양소 필드, reduce|add). 연결이 없으면 None."""
    rule = cfg["insights"].get(insight["rule_id"])
    if not rule:
        return None
    facts = insight.get("facts", {})
    if rule.get("nutrient_from_facts"):
        n = facts.get("nutrient")
        if not n:
            return None
        nutrient = n if n.endswith(("_g", "_mg")) else f"{n}_g"
    else:
        nutrient = rule["nutrient"]
    kind = rule.get("kind") or rule["kind_from_status"].get(facts.get("status", ""))
    if kind not in ("reduce", "add") or nutrient not in cfg[kind]:
        return None
    return nutrient, kind


def _amount(record: dict[str, Any], nutrient: str) -> float | None:
    v = record.get("nutrients", {}).get(nutrient)
    return float(v) if isinstance(v, (int, float)) else None


def _reduce(insight: dict[str, Any], nutrient: str, log: list[dict[str, Any]], cfg: dict[str, Any],
            evidence: list[dict[str, Any]]) -> dict[str, Any] | None:
    if cfg["reduce"][nutrient].get("ways_only"):
        return {"kind": "reduce", "nutrient": nutrient, "records": [], "repeats": [],
                "ways": list(cfg["reduce"][nutrient]["ways"])}
    ranked = sorted((r for r in log if (_amount(r, nutrient) or 0) > 0),
                    key=lambda r: (-_amount(r, nutrient), r["date"], r["record_id"]))
    picked, seen = [], set()
    for r in ranked:  # 같은 식품을 두 번 고르지 않는다. 반복은 횟수로 따로 준다
        if r["title"] in seen:
            continue
        seen.add(r["title"])
        picked.append(r)
        if len(picked) == cfg["max_records"]:
            break
    if not picked:
        return None
    counts = Counter(r["title"] for r in log)
    unit = _unit(nutrient)
    records, repeats = [], []
    for k, r in enumerate(picked, 1):
        ref = f"ev-act-{insight['id']}-{nutrient}-{k}"
        evidence.append({"ref": ref, "path": f"food_log.{r['record_id']}.nutrients.{nutrient}",
                         "value": _amount(r, nutrient), "unit": unit, "date": r["date"],
                         "meal_type": r["meal_type"], "food": r["title"]})
        records.append(ref)
        if counts[r["title"]] >= 2:
            rref = f"ev-act-{insight['id']}-{k}-times"
            evidence.append({"ref": rref, "path": f"food_log.count.{r['title']}", "value": counts[r["title"]],
                             "unit": "times", "food": r["title"]})
            repeats.append(rref)
    return {"kind": "reduce", "nutrient": nutrient, "records": records, "repeats": repeats,
            "ways": list(cfg["reduce"][nutrient]["ways"])}


def _add(insight: dict[str, Any], nutrient: str, log: list[dict[str, Any]], cfg: dict[str, Any],
         evidence: list[dict[str, Any]]) -> dict[str, Any] | None:
    per_meal: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    titles: dict[str, Counter] = defaultdict(Counter)
    for r in log:
        if r["meal_type"] not in cfg["add_meals"]:
            continue
        per_meal[r["meal_type"]][r["date"]] += _amount(r, nutrient) or 0.0
        titles[r["meal_type"]][r["title"]] += 1
    # 기록된 날의 끼니 평균. 기록 없는 날은 0으로 세지 않는다(굶은 끼니가 아니다)
    avg = {m: sum(d.values()) / len(d) for m, d in per_meal.items() if len(d) >= cfg["min_meal_days"]}
    if not avg:
        return None
    order = {m: i for i, m in enumerate(cfg["add_meals"])}
    meal = min(avg, key=lambda m: (avg[m], order[m]))
    ref = f"ev-act-{insight['id']}-{nutrient}-meal-avg"
    evidence.append({"ref": ref, "path": f"food_log.meal_average.{meal}.{nutrient}", "value": round(avg[meal], 1),
                     "unit": f"{_unit(nutrient)}/meal", "meal_type": meal,
                     "days": len(per_meal[meal])})
    eaten = " ".join(titles[meal])
    foods = [f for f in cfg["add"][nutrient]["foods"] if f not in eaten][:3]
    return {"kind": "add", "nutrient": nutrient, "meal_type": meal, "meal_average": ref,
            "meal_foods": [t for t, _ in titles[meal].most_common(2)], "add_foods": foods}


def _top_titles(log: list[dict[str, Any]], nutrient: str, k: int) -> list[str]:
    total: dict[str, float] = defaultdict(float)
    for r in log:
        total[r["title"]] += _amount(r, nutrient) or 0.0
    return [t for t, v in sorted(total.items(), key=lambda x: (-x[1], x[0])) if v > 0][:k]


def _changes(trend: dict[str, Any], log: list[dict[str, Any]], prev_log: list[dict[str, Any]], cfg: dict[str, Any],
             evidence: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """trend highlight 지표마다 기여 식품의 기록 횟수 변화. 나아진 지표는 좋은 쪽으로, 나빠진 지표는 나쁜 쪽으로 바뀐 식품."""
    ccfg = cfg["changes"]
    rows = {m["metric_id"]: m for m in trend.get("metrics", [])}
    out: dict[str, list[dict[str, Any]]] = {}
    used: set[str] = set()
    used_foods: set[str] = set()  # 한 식품은 한 지표에만 붙인다
    now_n, old_n = Counter(r["title"] for r in log), Counter(r["title"] for r in prev_log)
    for mid in trend.get("highlights", []):
        spec = ccfg["metrics"].get(mid)
        row = rows.get(mid)
        if not spec or not row or row["change"] not in ("improved", "worsened") or spec["nutrient"] in used:
            continue
        nutrient, lower = spec["nutrient"], spec["better"] == "lower"
        # 많이 보태던 식품이 줄었는지(줄이기 지표가 나아짐) 또는 늘었는지(나빠짐). 늘리기 지표는 반대.
        fewer = (row["change"] == "improved") == lower
        source = prev_log if fewer else log
        picked = []
        for t in _top_titles(source, nutrient, ccfg["top_k"]):
            if t in used_foods:
                continue
            if max(now_n[t], old_n[t]) < ccfg["min_count"]:
                continue
            if (now_n[t] < old_n[t]) if fewer else (now_n[t] > old_n[t]):
                picked.append(t)
            if len(picked) == cfg["max_changes"]:
                break
        if not picked:
            continue
        used.add(nutrient)
        used_foods.update(picked)
        items = []
        for k, t in enumerate(picked, 1):
            refs = []
            for week, n in (("w-1", old_n[t]), ("w0", now_n[t])):
                ref = f"ev-chg-{mid}-{k}-{week}"
                evidence.append({"ref": ref, "path": f"food_log.count.{week}.{t}", "value": n, "unit": "times",
                                 "food": t})
                refs.append(ref)
            items.append({"food": t, "refs": refs})
        out[mid] = items
    return out


def build_action_material(analysis: dict[str, Any], previous: dict[str, Any] | None = None,
                          cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """analysis: 이번 주(trend를 붙였으면 그 사본). previous: 지난주 analysis(없으면 달라진 식품을 만들지 않는다)."""
    cfg = cfg or load_action_config()
    log = analysis.get("food_log", [])
    evidence: list[dict[str, Any]] = []
    items: dict[str, Any] = {}
    for ins in analysis.get("insights", []):
        target = _target(ins, cfg)
        if not target:
            continue
        nutrient, kind = target
        item = (_reduce if kind == "reduce" else _add)(ins, nutrient, log, cfg, evidence)
        if item:
            items[ins["id"]] = item
    changes = {}
    trend = analysis.get("trend") or {}
    if previous is not None and trend.get("available"):
        changes = _changes(trend, log, previous.get("food_log", []), cfg, evidence)
    return {"schema_version": SCHEMA_VERSION, "items": items, "changes": changes, "evidence": evidence}


def attach_actions(analysis: dict[str, Any], material: dict[str, Any]) -> dict[str, Any]:
    refs = {e["ref"] for e in analysis.get("evidence", [])}
    clash = refs & {e["ref"] for e in material["evidence"]}
    if clash:
        raise ValueError(f"evidence ref clash: {sorted(clash)[:3]}")
    return {**analysis, "actions": material, "evidence": [*analysis.get("evidence", []), *material["evidence"]]}
