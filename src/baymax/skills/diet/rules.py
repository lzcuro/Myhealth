"""evaluate_insight_rules. 명세서 8, config/insight_rules.yaml.

Analysis JSON이 만들어진 다음에만 실행한다. 새 수치를 만들지 않고, 이미 있는 값과 evidence ref만 연결한다.
config에 없는 규칙과 조건이 비어 있는(when: null) 규칙은 실행하지 않는다.
"""

from __future__ import annotations

from typing import Any

from baymax.config import DietConfig


def _enabled(cfg: DietConfig, rule_id: str) -> dict[str, Any] | None:
    rule = cfg.rules.get(rule_id)
    return rule if rule and rule.get("when") else None


def _food_refs(refs: set[str], prefix: str) -> list[str]:
    return sorted((r for r in refs if r.startswith(prefix + "-")), key=lambda r: int(r.rsplit("-", 1)[1]))


def evaluate_insight_rules(analysis: dict[str, Any], cfg: DietConfig) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    refs = {e["ref"] for e in analysis["evidence"]}
    insights: list[dict[str, Any]] = []

    def emit(rule_id: str, priority: int, severity: str, facts: dict[str, Any], evidence_refs: list[str]) -> None:
        if not _enabled(cfg, rule_id):
            return
        insights.append({
            "id": f"ins-{len(insights) + 1:02d}",
            "rule_id": rule_id,
            "priority": priority,
            "severity": severity,
            "facts": facts,
            "evidence_refs": [r for r in evidence_refs if r in refs],
        })

    stim = analysis.get("stimulants")
    if stim:
        caf = stim["caffeine"]
        for d in caf["daily_values"]:
            if d["over_limit"]:
                emit("CAFFEINE_OVER_LIMIT_DAY", 1, "warning",
                     {"date": d["date"], "known_subtotal_mg": d["known_subtotal_mg"], "over_by_mg": d["over_by_mg"],
                      "is_lower_bound": d["over_by_is_lower_bound"], "limit_source_id": caf["limit_source_id"]},
                     [f"ev-caffeine-{d['date']}-known_subtotal", f"ev-caffeine-{d['date']}-over_by", "ev-caffeine-limit",
                      *_food_refs(refs, f"ev-food-caffeine-{d['date']}")])
        repeat = _enabled(cfg, "CAFFEINE_REPEAT_PATTERN")
        if repeat and caf["over_limit_day_count"] >= repeat["repeat_min_days"]:
            emit("CAFFEINE_REPEAT_PATTERN", 1, "warning",
                 {"over_limit_day_count": caf["over_limit_day_count"], "dates": caf["over_limit_dates"],
                  "max_consecutive_over_days": caf["max_consecutive_over_days"]},
                 ["ev-caffeine-over-days-count", "ev-caffeine-over-dates", "ev-caffeine-max-consecutive"])
        if caf["unknown_item_days"]:
            emit("CAFFEINE_DATA_INCOMPLETE", 4, "info",
                 {"unknown_item_days": caf["unknown_item_days"],
                  "unknown_titles": sorted({i["title"] for i in stim["items"] if i["caffeine_status"] == "unknown"})},
                 ["ev-caffeine-unknown-days", "ev-caffeine-unknown-days-count"])

    summary = analysis.get("weekly_summary")
    if summary:
        sodium = summary["sodium"]
        if sodium["days_above_count"]:
            emit("SODIUM_ABOVE_REFERENCE_DAYS", 2, "warning",
                 {"days_above": sodium["days_above"], "days_above_count": sodium["days_above_count"],
                  "days_assessed": sodium["days_assessed"], "limit_id": sodium["limit_id"]},
                 ["ev-sodium-days-above", "ev-sodium-days-above-count", "ev-sodium-limit", "ev-avg-sodium_mg",
                  *[f"ev-day-{d}-sodium_mg" for d in sodium["days_above"]],
                  *[r for d in sodium["days_above"] for r in _food_refs(refs, f"ev-food-sodium-{d}")]])

        shares = summary["energy_share_pct"]
        for k, ref in shares["reference"].items():
            if ref["status"] in ("below", "above"):
                emit("ENERGY_SHARE_OUT_OF_REFERENCE", 3, "info",
                     {"nutrient": k, "share_pct": shares["values"][k], "status": ref["status"],
                      "reference_id": ref["reference_id"]},
                     [f"ev-share-{k}", f"ev-share-ref-{k}-min", f"ev-share-ref-{k}-max",
                      *_food_refs(refs, f"ev-food-share-{k}")])
        macro_keys = ("protein", "carbohydrate", "fat")
        if all(shares["values"].get(k) is not None for k in macro_keys):
            emit("MACRO_SHARE_AVAILABLE", 9, "info",
                 {"values": {k: shares["values"][k] for k in macro_keys}, "basis": shares["basis"],
                  "days_used": shares["days_used"]},
                 [f"ev-share-{k}" for k in macro_keys])

        for n, s in summary["nutrients"].items():
            if s["target"] is not None and s["observed_day_average"] is not None and s["observed_day_average"] < s["target"]:
                emit("NUTRIENT_BELOW_TARGET", 3, "info", {"nutrient": n, "observed_day_average": s["observed_day_average"],
                                                          "target": s["target"]}, [f"ev-avg-{n}"])
            ref = s["reference"]
            if ref and ref["status"] == "below":
                emit("NUTRIENT_BELOW_REFERENCE", 3, "info",
                     {"nutrient": n, "observed_day_average": s["observed_day_average"], "observed_days": s["observed_days"],
                      "reference_min": ref["min"], "reference_id": ref["reference_id"]},
                     [f"ev-avg-{n}", f"ev-ref-{n}-min"])

    dq = analysis["data_quality"]
    if dq["days_without_records"] or dq["low_meal_coverage_days"]:
        emit("DIET_RECORD_GAPS", 5, "info",
             {"days_without_records": dq["days_without_records"], "low_meal_coverage_days": dq["low_meal_coverage_days"]},
             ["ev-days-without-records", "ev-low-meal-coverage-days", "ev-days-with-records", "ev-days-in-period"])

    insights.sort(key=lambda x: (x["priority"], x["id"]))
    for i, insight in enumerate(insights, 1):
        insight["id"] = f"ins-{i:02d}"
    alerts = [i for i in insights if i["severity"] == "warning"]
    return insights, alerts
