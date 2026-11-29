"""식단 점수 0~100 (config/diet_score.yaml).

Analysis JSON의 일별 값만 읽어 결정적으로 계산한다. LLM은 이 점수를 만들거나 고치지 않는다.
판정할 수 없는 component는 0점으로 두지 않고 빼고, 남은 가중치로 다시 나눈다.
"""

from __future__ import annotations

import math
from typing import Any

from baymax.config import DietConfig
from baymax.skills.diet.schema import MAIN_MEALS


def _mean(values: list[float]) -> float:
    return sum(values) / len(values)


def _component(weight: float, day_scores: list[float], min_days: int, reason_if_empty: str) -> dict[str, Any]:
    if len(day_scores) < min_days:
        reason = reason_if_empty if not day_scores else "too_few_days"
        return {"weight": weight, "status": "not_assessed", "reason": reason, "score": None, "days_used": len(day_scores)}
    return {"weight": weight, "status": "assessed", "reason": None, "score": round(_mean(day_scores) * 100, 1),
            "days_used": len(day_scores)}


def _range_score(value: float, lo: float | None, hi: float | None, zero_at: float) -> float:
    lo = -math.inf if lo is None else lo
    hi = math.inf if hi is None else hi
    distance = max(0.0, lo - value, value - hi)
    return max(0.0, 1 - distance / zero_at)


def _band(sc: dict[str, Any], label: str) -> dict[str, Any]:
    return next(b for b in sc["bands"] if b["label"] == label)


def compute_diet_score(analysis: dict[str, Any], cfg: DietConfig) -> dict[str, Any]:
    sc = cfg.score
    comps = sc["components"]
    daily = analysis["daily_series"]
    eligible = [d for d in daily if d["eligible_for_scoring"]]
    observed = [d for d in daily if d["record_status"] == "has_records"]

    # 총열량 대비 비율: 참조 범위 안이면 1, 벗어난 거리(%p)에 비례해 감점
    eb = comps["energy_balance"]
    refs = analysis["weekly_summary"]["energy_share_pct"]["reference"]
    share_scores = []
    for d in eligible:
        per_nutrient = [
            _range_score(d["energy_share_pct"][k], r["min"], r["max"], eb["zero_at_distance_pp"])
            for k, r in refs.items() if d["energy_share_pct"].get(k) is not None
        ]
        if per_nutrient:
            share_scores.append(_mean(per_nutrient))
    energy = _component(eb["weight"], share_scores, eb["min_days"],
                        "no_reference_for_profile" if not refs else "no_energy_share_days")

    # 나트륨: 기준 이하 1, zero_at_ratio 배에서 0
    so = comps["sodium"]
    limit = analysis["weekly_summary"]["sodium"]["daily_limit_mg"]
    sodium_scores = []
    if limit:
        for d in eligible:
            if d["sodium_mg"] is None:
                continue
            ratio = d["sodium_mg"] / limit
            sodium_scores.append(1.0 if ratio <= 1 else max(0.0, 1 - (ratio - 1) / (so["zero_at_ratio"] - 1)))
    sodium = _component(so["weight"], sodium_scores, so["min_days"], "no_limit_for_population" if not limit else "no_sodium_days")

    # 각성 성분: 확정 초과일 0, 판정 가능한 미초과일 1, partially_assessable 제외
    st = comps["stimulant"]
    if analysis["stimulants"]["caffeine"]["limit_source_id"] is None:
        stim = _component(st["weight"], [], st["min_days"], "no_limit_for_population")
    else:
        stim_scores = [0.0 if d["caffeine_over_limit"] else 1.0
                       for d in observed if d["caffeine_decision_status"] in ("over_limit", "below_limit")]
        # 확정 초과일은 하루여도 판정한다. 판정 일수가 모자란다고 초과를 점수에서 빼지 않는다.
        stim = _component(st["weight"], stim_scores, 1 if 0.0 in stim_scores else st["min_days"], "no_assessable_days")

    # 끼니 규칙성: 기록된 날의 주요 끼니 기록 비율
    mr = comps["meal_regularity"]
    regular = _component(mr["weight"], [len(d["main_meals_logged"]) / len(MAIN_MEALS) for d in observed],
                         mr["min_days"], "no_records")

    components = {"energy_balance": energy, "sodium": sodium, "stimulant": stim, "meal_regularity": regular}
    assessed = {k: c for k, c in components.items() if c["status"] == "assessed"}
    weight = sum(c["weight"] for c in assessed.values())

    period_days = len(daily)
    required = math.ceil(period_days * sc["min_eligible_days_per_7"] / 7)
    result: dict[str, Any] = {
        "score_version": sc["score_version"],
        "basis": "project_defined_not_medical",
        "components": components,
        "assessed_weight": weight,
        "eligible_days": len(eligible),
        "required_eligible_days": required,
    }
    if len(eligible) < required:
        return result | {"status": "insufficient_data", "reason": "too_few_eligible_days", "score": None, "band": None, "band_ko": None}
    if weight < sc["min_assessable_weight"]:
        return result | {"status": "insufficient_data", "reason": "too_few_components", "score": None, "band": None, "band_ko": None}

    score = round(sum(c["weight"] * c["score"] for c in assessed.values()) / weight)
    conditions = {"caffeine_over_limit_day": any(d["caffeine_over_limit"] for d in observed)}
    caps_applied = []
    for cap in sc.get("caps", []):
        if conditions[cap["when"]]:
            # max_band 바로 위 밴드의 최솟값 - 1
            above = [b["min"] for b in sc["bands"] if b["min"] > _band(sc, cap["max_band"])["min"]]
            if above and score >= min(above):
                score = min(above) - 1
                caps_applied.append(cap["when"])
    band = next(b for b in sc["bands"] if score >= b["min"])
    return result | {"status": "scored", "reason": None, "score": score, "band": band["label"], "band_ko": band["label_ko"],
                     "caps_applied": caps_applied}
