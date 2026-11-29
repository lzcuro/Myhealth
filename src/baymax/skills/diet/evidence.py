"""Analysis JSON의 값을 evidence 목록으로 노출한다. 명세서 7.2.

LLM이 말할 수 있는 숫자와 날짜는 이 목록에 있는 값뿐이다.
각 항목의 path는 Analysis JSON 안의 실제 위치이고 value는 그 위치의 값과 같다.
"""

from __future__ import annotations

from typing import Any

UNITS = {
    "energy_kcal": "kcal", "protein_g": "g", "carbohydrate_g": "g", "fat_g": "g", "saturated_fat_g": "g",
    "trans_fat_g": "g", "sugar_g": "g", "fiber_g": "g", "sodium_mg": "mg", "potassium_mg": "mg",
    "cholesterol_mg": "mg",
}
SHARE_UNITS = {"protein": "g", "carbohydrate": "g", "fat": "g", "saturated_fat": "g", "sugar": "g"}
DAILY_FIELDS = ("energy_kcal", "protein_g", "carbohydrate_g", "fat_g", "sugar_g", "sodium_mg")


def get_path(obj: Any, path: str) -> Any:
    for part in path.split("."):
        if isinstance(obj, list):
            obj = obj[int(part)]
        else:
            obj = obj[part]
    return obj


class _Collector:
    def __init__(self, analysis: dict[str, Any]):
        self.analysis = analysis
        self.items: list[dict[str, Any]] = []

    def add(self, ref: str, path: str, unit: str, day: str | None = None) -> None:
        try:
            value = get_path(self.analysis, path)
        except (KeyError, IndexError, TypeError):
            return
        if value is None or value == []:
            return
        item = {"ref": ref, "path": path, "value": value, "unit": unit}
        if day:
            item["date"] = day  # 일별 값은 그 날짜를 함께 인용할 수 있다
        self.items.append(item)

    def add_foods(self, prefix: str, path: str, unit: str) -> None:
        """기여 식품. 값은 기여량이고, 그 식품의 날짜·끼니·이름을 함께 인용할 수 있다."""
        try:
            foods = get_path(self.analysis, path)
        except (KeyError, IndexError, TypeError):
            return
        for i, f in enumerate(foods):
            self.items.append({"ref": f"{prefix}-{i + 1}", "path": f"{path}.{i}.amount", "value": f["amount"],
                               "unit": unit, "date": f["date"], "meal_type": f["meal_type"], "food": f["title"]})


def build_evidence(analysis: dict[str, Any]) -> list[dict[str, Any]]:
    c = _Collector(analysis)
    c.add("ev-period-start", "period.start_date", "date")
    c.add("ev-period-end", "period.end_date", "date")
    c.add("ev-days-in-period", "data_quality.days_in_period", "days")
    c.add("ev-days-with-records", "data_quality.days_with_records", "days")
    c.add("ev-eligible-days", "data_quality.eligible_days", "days")
    c.add("ev-days-without-records", "data_quality.days_without_records", "dates")
    c.add("ev-low-meal-coverage-days", "data_quality.low_meal_coverage_days", "dates")
    c.add("ev-meal-record-count", "data_quality.meal_record_count", "records")
    c.add("ev-missing-macro-records", "data_quality.records_with_missing_macros", "records")
    c.add("ev-stimulant-unknown-items", "data_quality.stimulant_unknown_item_count", "records")
    c.add("ev-unmatched-foods", "data_quality.unmatched_food_count", "records")

    if "weekly_summary" in analysis:
        for n, unit in UNITS.items():
            c.add(f"ev-avg-{n}", f"weekly_summary.nutrients.{n}.observed_day_average", f"{unit}/day")
            c.add(f"ev-ref-{n}-min", f"weekly_summary.nutrients.{n}.reference.min", f"{unit}/day")
            c.add(f"ev-ref-{n}-max", f"weekly_summary.nutrients.{n}.reference.max", f"{unit}/day")
        for k in analysis["weekly_summary"]["energy_share_pct"]["values"]:
            c.add(f"ev-share-{k}", f"weekly_summary.energy_share_pct.values.{k}", "%")
            c.add(f"ev-share-ref-{k}-min", f"weekly_summary.energy_share_pct.reference.{k}.min", "%")
            c.add(f"ev-share-ref-{k}-max", f"weekly_summary.energy_share_pct.reference.{k}.max", "%")
        c.add("ev-sodium-limit", "weekly_summary.sodium.daily_limit_mg", "mg/day")
        c.add("ev-sodium-days-above", "weekly_summary.sodium.days_above", "dates")
        c.add("ev-sodium-days-above-count", "weekly_summary.sodium.days_above_count", "days")
        c.add("ev-sodium-days-assessed", "weekly_summary.sodium.days_assessed", "days")
        for day in analysis["weekly_summary"]["sodium"].get("contributors", {}):
            c.add_foods(f"ev-food-sodium-{day}", f"weekly_summary.sodium.contributors.{day}", "mg")
        for k in analysis["weekly_summary"]["energy_share_pct"].get("contributors", {}):
            c.add_foods(f"ev-food-share-{k}", f"weekly_summary.energy_share_pct.contributors.{k}", SHARE_UNITS[k])

    if "stimulants" in analysis:
        c.add("ev-caffeine-limit", "stimulants.caffeine.daily_limit_mg", "mg/day")
        c.add("ev-caffeine-over-days-count", "stimulants.caffeine.over_limit_day_count", "days")
        c.add("ev-caffeine-over-dates", "stimulants.caffeine.over_limit_dates", "dates")
        c.add("ev-caffeine-max-consecutive", "stimulants.caffeine.max_consecutive_over_days", "days")
        c.add("ev-caffeine-unknown-days", "stimulants.caffeine.unknown_item_days", "dates")
        if analysis["stimulants"]["caffeine"].get("unknown_item_days"):
            c.add("ev-caffeine-unknown-days-count", "stimulants.caffeine.unknown_item_day_count", "days")
        for i, day in enumerate(analysis["stimulants"]["caffeine"]["daily_values"]):
            d = day["date"]
            c.add(f"ev-caffeine-{d}-known_subtotal", f"stimulants.caffeine.daily_values.{i}.known_subtotal_mg", "mg", d)
            c.add(f"ev-caffeine-{d}-over_by", f"stimulants.caffeine.daily_values.{i}.over_by_mg", "mg", d)
        for day in analysis["stimulants"]["caffeine"].get("contributors", {}):
            c.add_foods(f"ev-food-caffeine-{day}", f"stimulants.caffeine.contributors.{day}", "mg")
        for i, day in enumerate(analysis["stimulants"]["taurine"]["daily_values"]):
            d = day["date"]
            c.add(f"ev-taurine-{d}-known_subtotal", f"stimulants.taurine.daily_values.{i}.known_subtotal_mg", "mg", d)

    if "daily_series" in analysis:
        for i, day in enumerate(analysis["daily_series"]):
            for f in DAILY_FIELDS:
                c.add(f"ev-day-{day['date']}-{f}", f"daily_series.{i}.{f}", UNITS[f], day["date"])

    if "meal_distribution" in analysis:
        md = analysis["meal_distribution"]
        for meal, count in md["record_count_by_meal"].items():
            if count:
                c.add(f"ev-meal-energy-{meal}", f"meal_distribution.energy_kcal_by_meal.{meal}", "kcal")
                c.add(f"ev-meal-energy-share-{meal}", f"meal_distribution.energy_share_pct_by_meal.{meal}", "%")
                c.add(f"ev-meal-days-{meal}", f"meal_distribution.days_with_meal.{meal}", "days")

    c.add("ev-score", "diet_score.score", "points")
    for name in analysis.get("diet_score", {}).get("components", {}):
        c.add(f"ev-score-{name}", f"diet_score.components.{name}.score", "points")
    return c.items
