from __future__ import annotations

import dataclasses
import itertools
from datetime import date, datetime, time, timedelta, timezone

import pytest

from baymax.config import load_diet_config
from baymax.skills.diet.schema import FoodRecord, Profile, Quantity

KST = timezone(timedelta(hours=9))
TODAY = date(2026, 10, 15)
ADULT = Profile(population="adult", sex="M", age=30, body_weight_kg=70.0, source="test")
_ids = itertools.count(1)

VERIFIED = {"status": "verified", "source_type": "test_fixture", "source_note": "test", "recorded_at": "2026-10-01"}
ENERGY_DRINK = {
    "catalog_id": "stim-test-001",
    "category": "energy_drink",
    "brand": "브랜드A",
    "product_name": "에너지 드링크 A",
    "serving_basis": {"amount": 1, "unit": "can", "metric_amount": 250, "metric_unit": "ml"},
    "compounds": {"caffeine": {"amount_mg_per_basis": 100, "status": "verified"},
                  "taurine": {"amount_mg_per_basis": 1000, "status": "verified"}},
    "verification": VERIFIED,
    "match_titles": [{"title": "에너지 드링크 A 250ml(브랜드A)", "servings_per_logged_item": 1}],
}
COFFEE = {
    "catalog_id": "stim-test-002",
    "category": "coffee",
    "brand": "카페B",
    "product_name": "아메리카노 톨",
    "serving_basis": {"amount": 1, "unit": "serving", "metric_amount": 355, "metric_unit": "ml"},
    "compounds": {"caffeine": {"amount_mg_per_basis": 150, "status": "verified"}},
    "verification": VERIFIED,
    "match_titles": [{"title": "아메리카노 톨(카페B)", "servings_per_logged_item": 1},
                     {"title": "아메리카노 톨 2잔(카페B)", "servings_per_logged_item": 2}],
}
UNVERIFIED = {
    "catalog_id": "stim-test-003",
    "category": "coffee",
    "brand": "카페C",
    "product_name": "아메리카노",
    "serving_basis": {"amount": 1, "unit": "serving", "metric_amount": 700, "metric_unit": "ml"},
    "compounds": {"caffeine": {"amount_mg_per_basis": 230, "status": "needs_check"}},
    "verification": {**VERIFIED, "status": "needs_check"},
    "match_titles": [{"title": "아메리카노(카페C)", "servings_per_logged_item": 1}],
}


@pytest.fixture
def cfg():
    base = load_diet_config()
    return dataclasses.replace(base, catalog={**base.catalog, "products": [ENERGY_DRINK, COFFEE, UNVERIFIED]})


def rec(day: date, meal: str = "lunch", title: str = "공기밥", kcal: float | None = 500, p: float | None = 20,
        c: float | None = 70, f: float | None = 15, na: float | None = 500, quantity: Quantity | None = None,
        **nutrients) -> FoodRecord:
    values = {"energy_kcal": kcal, "protein_g": p, "carbohydrate_g": c, "fat_g": f, "saturated_fat_g": None,
              "trans_fat_g": None, "sugar_g": None, "fiber_g": None, "sodium_mg": na, "potassium_mg": None,
              "cholesterol_mg": None, **nutrients}
    at = datetime.combine(day, time(12, 0), KST)
    return FoodRecord(record_id=f"r{next(_ids)}", source="test", logged_at=at, local_date=day, meal_type=meal,
                      title=title, name=title, brand=None, nutrients=values, quantity=quantity, updated_at=at)


def full_day(day: date, **kw) -> list[FoodRecord]:
    return [rec(day, m, **kw) for m in ("breakfast", "lunch", "dinner")]


def week_args(start: str = "2026-10-09", end: str = "2026-10-15", scope=None, chart: bool = True) -> dict:
    return {"start_date": start, "end_date": end,
            "analysis_scope": scope or ["nutrient_balance", "meal_distribution", "stimulant_intake", "daily_trend"],
            "coaching_goal": "general_wellness", "goal_source": "default", "include_chart_data": chart}
