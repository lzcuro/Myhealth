import json
from datetime import date

from baymax.etl.samsung_profile import load_profile, population_of
from baymax.etl.samsung_sdk import load_food_records, to_food_record
from baymax.skills.diet.normalize import split_brand

RAW = {
    "uid": "u1", "startTime": "2026-10-21T16:30:00Z", "updateTime": "2026-10-21T17:00:00Z", "zoneOffset": "+09:00",
    "appId": "com.sec.android.app.shealth", "deviceId": "d", "mealType": "EVENING_SNACK", "title": "컵라면(브랜드)",
    "calories": 280, "protein": 6, "totalFat": 9, "carbohydrate": 44, "sodium": 1260,
    "vitaminA": 0, "vitaminC": 0, "calcium": 0, "iron": 0,
}


def test_local_date_uses_zone_offset():
    r = to_food_record(RAW)
    assert r.local_date == date(2026, 10, 22)  # UTC 16:30 → KST 01:30 다음 날
    assert r.meal_type == "evening_snack"
    assert (r.name, r.brand) == ("컵라면", "브랜드")


def test_absent_fields_are_none_and_unconfirmed_units_dropped():
    r = to_food_record(RAW)
    assert r.nutrients["sugar_g"] is None
    assert "calcium_mg" not in r.nutrients and "iron_mg" not in r.nutrients
    assert "unconfirmed_unit_fields_dropped" in r.notes


def test_all_zero_macros_with_energy_are_missing():
    r = to_food_record({**RAW, "calories": 570, "protein": 0, "totalFat": 0, "carbohydrate": 0})
    assert r.nutrients["protein_g"] is None and r.nutrients["fat_g"] is None
    assert r.nutrients["energy_kcal"] == 570


def test_single_zero_macro_is_kept():
    r = to_food_record({**RAW, "protein": 0, "totalFat": 0})
    assert r.nutrients["protein_g"] == 0 and r.nutrients["carbohydrate_g"] == 44


def test_float32_noise_is_rounded():
    assert to_food_record({**RAW, "protein": 18.800001}).nutrients["protein_g"] == 18.8


def test_tc14_duplicate_uid_keeps_latest(tmp_path):
    older = {**RAW, "calories": 100}
    newer = {**RAW, "calories": 280, "updateTime": "2026-10-22T09:00:00Z"}
    for name, item in (("a.json", older), ("b.json", newer), ("c.json", older)):
        (tmp_path / name).write_text(json.dumps({"nutrition": [item]}), encoding="utf-8")
    records = load_food_records(sorted(tmp_path.glob("*.json")))
    assert len(records) == 1 and records[0].nutrients["energy_kcal"] == 280


def test_split_brand_without_brand():
    assert split_brand("삶은 계란") == ("삶은 계란", None)


def test_population_from_age_only():
    assert population_of(24) == "adult"  # 성별·임신 여부와 무관
    assert population_of(19) == "adult"
    assert population_of(15) == "child_adolescent"
    assert population_of(None) is None


def test_profile_from_export_csv(tmp_path):
    csv = tmp_path / "profile.csv"
    csv.write_text("﻿com.samsung.health.user_profile,1,1\n"
                   "text_value,float_value,key\n20000101,,birth_date\nM,,gender\n,70.5,weight\n", encoding="utf-8")
    p = load_profile(csv, date(2026, 10, 15))
    assert (p.population, p.age, p.body_weight_kg) == ("adult", 26, 70.5)
