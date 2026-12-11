"""build_nutrition_analysis. 명세서 7.

정규화된 FoodRecord로 일별·끼니별·기간 집계, 총열량 대비 비율, 참조 기준 비교, 각성 성분 판정을 계산한다.
None은 0으로 바꾸지 않는다. 같은 입력이면 같은 결과를 낸다.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from typing import Any

from baymax.config import DietConfig
from baymax.skills.diet.period import Period
from baymax.skills.diet.schema import (
    ENERGY_SHARE_NUTRIENTS,
    KCAL_PER_G,
    MACROS,
    MAIN_MEALS,
    MEAL_TYPES,
    NUTRIENTS,
    FoodRecord,
    Profile,
)
from baymax.skills.diet.stimulant import COMPOUNDS, StimulantCatalog, StimulantMatch

MEAL_DISTRIBUTION_NUTRIENTS = ("energy_kcal", "protein_g", "carbohydrate_g", "fat_g", "sodium_mg")


def _r(value: float | None, digits: int = 1) -> float | None:
    return None if value is None else round(value, digits)


def share_key(nutrient: str) -> str:
    """carbohydrate_g → carbohydrate."""
    return nutrient.rsplit("_", 1)[0]


def _known_sum(values: Iterable[float | None]) -> tuple[float, int]:
    """(알려진 값의 합, 모르는 개수)."""
    total, missing = 0.0, 0
    for v in values:
        if v is None:
            missing += 1
        else:
            total += v
    return total, missing


def find_limit(cfg: DietConfig, substance: str, profile: Profile) -> dict[str, Any] | None:
    """프로필 대상군과 정확히 같은 한도만 연결한다. 대상군끼리 대체하지 않는다."""
    if profile.population is None:
        return None
    for limit in cfg.limits.values():
        if limit["substance"] != substance or limit["population"] != profile.population:
            continue
        if limit["metric"] == "total_mg":
            return {"limit_id": limit["id"], "daily_limit_mg": float(limit["value"])}
        if limit["metric"] == "mg_per_kg":
            if profile.body_weight_kg is None:
                return None
            return {"limit_id": limit["id"], "daily_limit_mg": round(limit["value"] * profile.body_weight_kg, 1)}
    return None


def find_references(cfg: DietConfig, profile: Profile) -> dict[str, dict[str, Any]]:
    """{nutrient: reference}. 대상군·성별·나이가 모두 맞는 active 기준만. 모르는 값이 있으면 연결하지 않는다."""
    if profile.population is None or profile.age is None:
        return {}
    found: dict[str, dict[str, Any]] = {}
    for ref in cfg.references.values():
        if not ref.get("active"):
            continue
        if ref["population"] != profile.population:
            continue
        if ref["sex"] != "any" and ref["sex"] != profile.sex:
            continue
        if not ref["age_min"] <= profile.age <= ref["age_max"]:
            continue
        found[ref["nutrient"]] = ref
    return found


def reference_status(value: float | None, ref: dict[str, Any]) -> str | None:
    if value is None:
        return None
    if ref.get("min") is not None and value < ref["min"]:
        return "below"
    if ref.get("max") is not None and (value >= ref["max"] if ref.get("max_exclusive") else value > ref["max"]):
        return "above"
    return "within"


def _reference_view(ref: dict[str, Any], status: str | None) -> dict[str, Any]:
    return {"reference_id": ref["id"], "min": ref.get("min"), "max": ref.get("max"),
            "max_exclusive": bool(ref.get("max_exclusive")), "status": status}


def energy_shares(records: list[FoodRecord], min_coverage: float) -> tuple[dict[str, float | None], dict[str, float | None]]:
    """총열량 대비 비율 (%)과 열량 coverage.

    영양소 n의 비율 = Σ(n_g × kcal/g) / Σ(기록된 열량), 두 합 모두 n과 열량이 함께 있는 기록만 쓴다.
    coverage = 그 기록들의 열량 / 열량이 있는 전체 기록의 열량. min_coverage 미만이면 비율은 None.
    """
    with_energy = [r for r in records if r.nutrients["energy_kcal"] is not None]
    total_kcal = sum(r.nutrients["energy_kcal"] for r in with_energy)
    shares: dict[str, float | None] = {}
    coverage: dict[str, float | None] = {}
    for n in ENERGY_SHARE_NUTRIENTS:
        known = [r for r in with_energy if r.nutrients[n] is not None]
        known_kcal = sum(r.nutrients["energy_kcal"] for r in known)
        cov = known_kcal / total_kcal if total_kcal > 0 else None
        key = share_key(n)
        coverage[key] = _r(cov, 3)
        if cov is None or cov < min_coverage or known_kcal <= 0:
            shares[key] = None
        else:
            shares[key] = round(sum(r.nutrients[n] * KCAL_PER_G[n] for r in known) / known_kcal * 100, 1)
    return shares, coverage


def select_contributors(entries: list[tuple[FoodRecord, float]], scope: str, rule: dict[str, Any]) -> list[dict[str, Any]]:
    """합계에 크게 기여한 식품. config/insight_rules.yaml contributors.

    값이 None인 기록은 entries에 넣지 않는다. 같은 기여량은 끼니 순서, 기록 시각, 이름 순으로 정해 결과를 고정한다.
    """
    total = sum(a for _, a in entries)
    if total <= 0:
        return []
    ranked = sorted(entries, key=lambda e: (-e[1], MEAL_TYPES.index(e[0].meal_type), e[0].logged_at, e[0].title))
    picked: list[dict[str, Any]] = []
    covered = 0.0
    for r, amount in ranked:
        if len(picked) >= rule["max_items"] or covered / total >= rule["cumulative_share"]:
            break
        if amount / total < rule["min_item_share"][scope]:
            break
        covered += amount
        picked.append({"date": r.local_date.isoformat(), "meal_type": r.meal_type, "title": r.title,
                       "amount": _r(amount), "share_pct": _r(amount / total * 100)})
    return picked


def _top_days(days: list[str], totals: dict[str, float], max_days: int) -> list[str]:
    return sorted(sorted(days, key=lambda d: -totals[d])[:max_days])


def _caffeine_decision(has_records: bool, candidates: int, known: float, unknown: int,
                       limit: dict[str, Any] | None) -> tuple[bool | None, str]:
    """명세서 11.1 단조성 규칙. 후보 식품이 없는 날은 미초과로 확정하지 않는다.
    끼니 기록이 부족한 날도 기록된 것으로 판정한다 (docs/decisions/2026-11-03-caffeine-judged-on-recorded-items.md)."""
    if not has_records:
        return None, "no_record"
    if limit is None:
        return None, "no_limit_configured"
    if known > limit["daily_limit_mg"]:
        return True, "over_limit"
    if candidates == 0:
        return None, "no_stimulant_items"
    if unknown > 0:
        return None, "partially_assessable"
    return False, "below_limit"


def _period_caffeine_status(limit: dict[str, Any] | None, days: list[dict[str, Any]]) -> str:
    statuses = {d["caffeine_decision_status"] for d in days}
    if limit is None:
        return "no_limit_configured"
    for status in ("over_limit", "partially_assessable", "below_limit", "no_stimulant_items"):
        if status in statuses:
            return status
    return "no_record"


def build_nutrition_analysis(
    records: list[FoodRecord], period: Period, profile: Profile, cfg: DietConfig, catalog: StimulantCatalog
) -> dict[str, Any]:
    score_cfg = cfg.score
    min_main = score_cfg["eligible_day"]["min_main_meals_logged"]
    min_share_cov = score_cfg["energy_share_min_energy_coverage"]
    min_ref_days = cfg.reference_assessment["min_observed_days"]
    caffeine_limit = find_limit(cfg, "caffeine", profile)
    taurine_limit = find_limit(cfg, "taurine", profile)
    sodium_limit = find_limit(cfg, "sodium", profile)
    references = find_references(cfg, profile)
    contrib_rule = cfg.contributors

    in_period = [r for r in records if period.start <= r.local_date <= period.end]
    by_day: dict[str, list[FoodRecord]] = defaultdict(list)
    for r in in_period:
        by_day[r.local_date.isoformat()].append(r)
    matches: dict[str, StimulantMatch] = {r.record_id: catalog.extract(r) for r in in_period}

    daily_series: list[dict[str, Any]] = []
    for day in period.days:
        key = day.isoformat()
        recs = by_day.get(key, [])
        has = bool(recs)
        main = [m for m in MAIN_MEALS if any(r.meal_type == m for r in recs)]
        eligible = len(main) >= min_main
        row: dict[str, Any] = {
            "date": key,
            "record_status": "has_records" if has else "no_record",
            "record_count": len(recs),
            "main_meals_logged": main,
            "meal_types_logged": [m for m in MEAL_TYPES if any(r.meal_type == m for r in recs)],
            "eligible_for_scoring": eligible,
        }
        missing_counts = {}
        for n in NUTRIENTS:
            total, missing = _known_sum(r.nutrients[n] for r in recs)
            row[n] = _r(total) if has and missing == 0 else None
            if has and missing:
                missing_counts[n] = missing
        row["nutrient_missing_counts"] = missing_counts

        shares, coverage = energy_shares(recs, min_share_cov) if has else ({}, {})
        row["energy_share_pct"] = shares
        row["energy_share_coverage"] = coverage

        candidates = [matches[r.record_id] for r in recs if matches[r.record_id].is_candidate]
        for compound in COMPOUNDS:
            amounts = [m.compounds[compound] for m in candidates]
            known = sum(a.amount_mg for a in amounts if a.status == "verified")
            unknown = sum(1 for a in amounts if a.status == "unknown")
            row[f"{compound}_mg_known_subtotal"] = _r(known) if has else None
            row[f"{compound}_unknown_items"] = unknown
            if not has:
                row[f"{compound}_total_status"] = "no_record"
            elif not candidates:
                row[f"{compound}_total_status"] = "no_stimulant_items"
            else:
                row[f"{compound}_total_status"] = "incomplete" if unknown else "complete"
        over, status = _caffeine_decision(has, len(candidates), row["caffeine_mg_known_subtotal"] or 0,
                                          row["caffeine_unknown_items"], caffeine_limit)
        row["caffeine_over_limit"] = over
        row["caffeine_decision_status"] = status
        if over:
            row["caffeine_over_by_mg"] = _r(row["caffeine_mg_known_subtotal"] - caffeine_limit["daily_limit_mg"])
            row["caffeine_over_by_is_lower_bound"] = row["caffeine_unknown_items"] > 0
        daily_series.append(row)

    eligible_rows = [d for d in daily_series if d["eligible_for_scoring"]]
    eligible_dates = [d["date"] for d in eligible_rows]

    # 기간 영양소: eligible day의 일합계 평균. 한 끼만 적힌 날은 하루 섭취량을 대표하지 못한다.
    nutrients_summary = {}
    for n in NUTRIENTS:
        vals = [d[n] for d in eligible_rows if d[n] is not None]
        avg = _r(sum(vals) / len(vals)) if vals else None
        entry: dict[str, Any] = {
            "observed_day_average": avg,
            "observed_days": len(vals),
            "basis": "eligible_days",
            "target": None,
            "target_achievement_pct": None,
            "status": "not_assessed",
            "reference": None,
        }
        ref = references.get(n)
        if ref and ref["metric"] == "daily_amount":
            enough = len(vals) >= min_ref_days
            entry["reference"] = {**_reference_view(ref, reference_status(avg, ref) if enough else None),
                                  "unit": ref["unit"], "assessed": enough}
        nutrients_summary[n] = entry

    # 총열량 대비 비율: eligible day의 기록을 모아 계산한다.
    share_recs = [r for r in in_period if r.local_date.isoformat() in set(eligible_dates)]
    period_shares, period_cov = energy_shares(share_recs, min_share_cov) if share_recs else ({}, {})
    share_refs = {}
    for n, ref in references.items():
        if ref["metric"] == "energy_share_pct":
            key = share_key(n)
            share_refs[key] = _reference_view(ref, reference_status(period_shares.get(key), ref))
    # 비율 분자와 같은 기록(영양소와 열량이 함께 있는 기록)에서 고른다.
    share_nutrient = {share_key(n): n for n in ENERGY_SHARE_NUTRIENTS}
    energy_share_summary = {
        "basis": "recorded_energy_kcal",
        "days_used": eligible_dates,
        "values": period_shares,
        "coverage": period_cov,
        "reference": share_refs,
        "contributors": {
            key: select_contributors(
                [(r, r.nutrients[share_nutrient[key]]) for r in share_recs
                 if r.nutrients[share_nutrient[key]] is not None and r.nutrients["energy_kcal"] is not None],
                "period", contrib_rule)
            for key, ref in share_refs.items() if ref["status"] == "above"
        },
    }

    sodium_summary: dict[str, Any] = {"limit_id": None, "daily_limit_mg": None, "days_assessed": 0,
                                      "days_above": [], "days_above_count": 0, "contributors": {}}
    if sodium_limit:
        assessed = [d for d in eligible_rows if d["sodium_mg"] is not None]
        above = [d["date"] for d in assessed if d["sodium_mg"] > sodium_limit["daily_limit_mg"]]
        totals = {d["date"]: d["sodium_mg"] for d in assessed}
        sodium_summary = {
            "limit_id": sodium_limit["limit_id"],
            "daily_limit_mg": sodium_limit["daily_limit_mg"],
            "days_assessed": len(assessed),
            "days_above": above,
            "days_above_count": len(above),
            "contributors": {
                day: select_contributors([(r, r.nutrients["sodium_mg"]) for r in by_day[day]], "day", contrib_rule)
                for day in _top_days(above, totals, contrib_rule["max_days"])
            },
        }

    # 끼니별 합계는 알려진 값만 더한다. 결측 기록 수는 따로 남긴다.
    meal_distribution: dict[str, Any] = {"basis": "sum_over_observed_records"}
    for n in MEAL_DISTRIBUTION_NUTRIENTS:
        meal_distribution[f"{n}_by_meal"] = {
            m: _r(sum(r.nutrients[n] or 0 for r in in_period if r.meal_type == m)) for m in MEAL_TYPES
        }
    meal_distribution["missing_energy_count_by_meal"] = {
        m: sum(1 for r in in_period if r.meal_type == m and r.nutrients["energy_kcal"] is None) for m in MEAL_TYPES
    }
    energy_total = sum(meal_distribution["energy_kcal_by_meal"].values())
    meal_distribution["energy_share_pct_by_meal"] = {
        m: (_r(v / energy_total * 100) if energy_total else None) for m, v in meal_distribution["energy_kcal_by_meal"].items()
    }
    meal_distribution["record_count_by_meal"] = {m: sum(1 for r in in_period if r.meal_type == m) for m in MEAL_TYPES}
    meal_distribution["days_with_meal"] = {
        m: sum(1 for d in daily_series if m in d["meal_types_logged"]) for m in MEAL_TYPES
    }

    caffeine_daily = [
        {"date": d["date"], "known_subtotal_mg": d["caffeine_mg_known_subtotal"], "total_status": d["caffeine_total_status"],
         "over_limit": d["caffeine_over_limit"], "decision_status": d["caffeine_decision_status"],
         "over_by_mg": d.get("caffeine_over_by_mg"), "over_by_is_lower_bound": d.get("caffeine_over_by_is_lower_bound")}
        for d in daily_series
    ]
    over_dates = [d["date"] for d in daily_series if d["caffeine_over_limit"]]
    caffeine_totals = {d["date"]: d["caffeine_mg_known_subtotal"] for d in daily_series}
    caffeine_contributors = {
        day: select_contributors(
            [(r, matches[r.record_id].compounds["caffeine"].amount_mg) for r in by_day[day]
             if matches[r.record_id].is_candidate and matches[r.record_id].compounds["caffeine"].status == "verified"],
            "day", contrib_rule)
        for day in _top_days(over_dates, caffeine_totals, contrib_rule["max_days"])
    }
    unknown_days = [d["date"] for d in daily_series if d["caffeine_unknown_items"]]
    observed = [d for d in daily_series if d["record_status"] == "has_records"]

    candidates = [m for m in matches.values() if m.is_candidate]
    stimulant_items = []
    for r in in_period:
        m = matches[r.record_id]
        if not m.is_candidate:
            continue
        stimulant_items.append({
            "record_id": r.record_id, "date": r.local_date.isoformat(), "meal_type": r.meal_type, "title": r.title,
            "match_status": m.match_status, "catalog_id": m.catalog_id,
            **{f"{c}_mg": m.compounds[c].amount_mg for c in COMPOUNDS},
            **{f"{c}_status": m.compounds[c].status for c in COMPOUNDS},
            "needs_user_clarification": m.needs_user_clarification,
            "suggested_catalog_ids": list(m.suggested_catalog_ids),
        })

    stimulants = {
        "caffeine": {
            "daily_limit_mg": caffeine_limit["daily_limit_mg"] if caffeine_limit else None,
            "limit_source_id": caffeine_limit["limit_id"] if caffeine_limit else None,
            "daily_values": caffeine_daily,
            "over_limit_dates": over_dates,
            "over_limit_day_count": len(over_dates),
            "max_consecutive_over_days": _max_consecutive(daily_series, "caffeine_over_limit"),
            "unknown_item_days": unknown_days,
            "unknown_item_day_count": len(unknown_days),
            "decision_status": _period_caffeine_status(caffeine_limit, observed),
            "contributors": caffeine_contributors,
        },
        "taurine": {
            "daily_values": [
                {"date": d["date"], "known_subtotal_mg": d["taurine_mg_known_subtotal"], "total_status": d["taurine_total_status"]}
                for d in daily_series
            ],
            "threshold_mg": taurine_limit["daily_limit_mg"] if taurine_limit else None,
            "decision_status": "assessed" if taurine_limit else "intake_tracked_no_threshold_configured",
        },
        "items": stimulant_items,
    }

    days_with_records = [d["date"] for d in daily_series if d["record_status"] == "has_records"]
    data_quality = {
        "days_in_period": period.length,
        "days_with_records": len(days_with_records),
        "days_without_records": [d["date"] for d in daily_series if d["record_status"] == "no_record"],
        "eligible_days": len(eligible_dates),
        "low_meal_coverage_days": [d["date"] for d in observed if not d["eligible_for_scoring"]],
        "days_confirmed_complete": 0,
        "meal_record_count": len(in_period),
        "records_with_missing_macros": sum(1 for r in in_period if any(r.nutrients[m] is None for m in MACROS)),
        "stimulant_candidate_count": len(candidates),
        "stimulant_unknown_item_count": sum(1 for m in candidates if m.compounds["caffeine"].status == "unknown"),
        "unmatched_food_count": sum(1 for m in candidates if m.match_status != "exact_match"),
        "is_full_period_complete": False,
        "dropped_fields": ["vitamin_a", "vitamin_c", "calcium", "iron"],
    }

    # 그 주의 모든 기록 식품. Grounding은 코칭 문장의 식품·날짜·끼니를 이 목록과 대조한다 (scope와 무관하게 항상 둔다).
    food_log = [
        {"record_id": r.record_id, "date": r.local_date.isoformat(), "meal_type": r.meal_type, "title": r.title,
         "nutrients": dict(r.nutrients)}
        for r in sorted(in_period, key=lambda r: (r.local_date, r.logged_at, r.record_id))
    ]

    return {
        "data_quality": data_quality,
        "food_log": food_log,
        "daily_series": daily_series,
        "weekly_summary": {"nutrients": nutrients_summary, "energy_share_pct": energy_share_summary, "sodium": sodium_summary},
        "meal_distribution": meal_distribution,
        "stimulants": stimulants,
    }


def _max_consecutive(daily_series: list[dict[str, Any]], key: str) -> int:
    best = run = 0
    for d in daily_series:
        run = run + 1 if d.get(key) else 0
        best = max(best, run)
    return best
