from datetime import date, timedelta

import pytest

from baymax.skills.diet import weekly_diet_analysis
from baymax.skills.diet.evidence import get_path
from baymax.skills.diet.executor import InvalidArguments
from baymax.skills.diet.schema import Profile
from tests.conftest import ADULT, TODAY, full_day, rec, week_args

START = date(2026, 10, 9)
DAYS = [START + timedelta(days=i) for i in range(7)]
COFFEE = "아메리카노 톨(카페B)"  # 카탈로그 150 mg / 기록 1건
MONSTER = "몬스터 에너지(몬스터)"  # 후보지만 카탈로그 미등록 → unknown


def run(records, cfg, profile=ADULT, **kw):
    return weekly_diet_analysis(week_args(**kw), records, profile, TODAY, cfg)


def day(analysis, d):
    return next(x for x in analysis["daily_series"] if x["date"] == d.isoformat())


def caffeine_day(analysis, d):
    return next(x for x in analysis["stimulants"]["caffeine"]["daily_values"] if x["date"] == d.isoformat())


def test_tc02_missing_days_are_null_not_zero(cfg):
    a = run([r for d in DAYS[:5] for r in full_day(d)], cfg)
    assert a["data_quality"]["days_with_records"] == 5
    assert a["data_quality"]["days_without_records"] == ["2026-10-14", "2026-10-15"]
    missing = day(a, DAYS[5])
    assert missing["record_status"] == "no_record" and missing["energy_kcal"] is None
    assert missing["caffeine_mg_known_subtotal"] is None
    assert a["weekly_summary"]["nutrients"]["energy_kcal"] == {
        "observed_day_average": 1500.0, "observed_days": 5, "basis": "eligible_days", "target": None,
        "target_achievement_pct": None, "status": "not_assessed", "reference": None}  # 열량은 활동량별 → 기준 없음


def test_tc05_known_over_limit_with_unknown_is_confirmed_lower_bound(cfg):
    d = DAYS[0]
    recs = full_day(d) + [rec(d, "afternoon_snack", COFFEE)] * 3 + [rec(d, "afternoon_snack", MONSTER)]
    c = caffeine_day(run(recs, cfg), d)
    assert c["known_subtotal_mg"] == 450 and c["over_limit"] is True
    assert c["total_status"] == "incomplete" and c["over_by_mg"] == 50 and c["over_by_is_lower_bound"] is True


def test_tc06_known_below_limit_with_unknown_is_partially_assessable(cfg):
    d = DAYS[0]
    a = run(full_day(d) + [rec(d, "afternoon_snack", COFFEE), rec(d, "afternoon_snack", MONSTER)], cfg)
    c = caffeine_day(a, d)
    assert c["over_limit"] is None and c["decision_status"] == "partially_assessable"
    assert a["stimulants"]["caffeine"]["decision_status"] == "partially_assessable"
    assert any(i["rule_id"] == "CAFFEINE_DATA_INCOMPLETE" for i in a["insights"])


def test_tc07_all_verified_below_limit(cfg):
    d = DAYS[0]
    a = run(full_day(d) + [rec(d, "afternoon_snack", COFFEE)], cfg)
    c = caffeine_day(a, d)
    assert c["known_subtotal_mg"] == 150 and c["over_limit"] is False and c["decision_status"] == "below_limit"


def test_low_meal_coverage_day_judged_on_recorded_items(cfg):
    d = DAYS[0]
    c = caffeine_day(run([rec(d, "breakfast", COFFEE)], cfg), d)
    assert c["decision_status"] == "below_limit" and c["over_limit"] is False


def test_repeat_pattern_needs_two_over_days(cfg):
    recs = [r for d in DAYS[:2] for r in full_day(d) + [rec(d, "afternoon_snack", COFFEE)] * 3]
    a = run(recs, cfg)
    rules = [i["rule_id"] for i in a["insights"]]
    assert rules.count("CAFFEINE_OVER_LIMIT_DAY") == 2 and "CAFFEINE_REPEAT_PATTERN" in rules
    assert a["stimulants"]["caffeine"]["max_consecutive_over_days"] == 2


def test_tc08_taurine_tracked_without_threshold(cfg):
    from baymax.skills.diet.schema import Quantity
    d = DAYS[0]
    a = run(full_day(d) + [rec(d, "afternoon_snack", "에너지 드링크 A 250ml(브랜드A)", quantity=Quantity(1, "can"))], cfg)
    t = a["stimulants"]["taurine"]
    assert t["threshold_mg"] is None and t["decision_status"] == "intake_tracked_no_threshold_configured"
    assert t["daily_values"][0]["known_subtotal_mg"] == 1000
    assert "over_limit" not in t["daily_values"][0]


def test_tc09_null_target_not_assessed(cfg):
    a = run([r for d in DAYS for r in full_day(d)], cfg)
    assert all(s["status"] == "not_assessed" for s in a["weekly_summary"]["nutrients"].values())
    assert not any(i["rule_id"] == "NUTRIENT_BELOW_TARGET" for i in a["insights"])


def test_tc10_missing_fat_skips_fat_share_only(cfg):
    d = DAYS[0]
    a = run([rec(d, "breakfast"), rec(d, "lunch"), rec(d, "dinner", f=None)], cfg)
    row = day(a, d)
    assert row["fat_g"] is None
    assert row["energy_share_pct"]["fat"] is None  # 지방이 있는 기록의 열량 coverage 2/3 < 0.8
    assert row["energy_share_coverage"]["fat"] == 0.667
    assert row["energy_share_pct"]["carbohydrate"] == 56.0


def test_energy_share_uses_recorded_calories(cfg):
    # 기록 열량 500 kcal 기준: 단백질 20g*4=80 → 16%, 탄수화물 70g*4=280 → 56%, 지방 15g*9=135 → 27%
    a = run([r for d in DAYS for r in full_day(d, saturated_fat_g=6, sugar_g=30)], cfg)
    s = a["weekly_summary"]["energy_share_pct"]
    assert s["basis"] == "recorded_energy_kcal"
    assert s["values"] == {"protein": 16.0, "carbohydrate": 56.0, "fat": 27.0, "saturated_fat": 10.8, "sugar": 24.0}
    status = {k: r["status"] for k, r in s["reference"].items()}
    assert status == {"carbohydrate": "within", "fat": "within", "saturated_fat": "above", "sugar": "above"}
    rules = {(i["rule_id"], i["facts"].get("nutrient")) for i in a["insights"]}
    assert ("ENERGY_SHARE_OUT_OF_REFERENCE", "saturated_fat") in rules and ("ENERGY_SHARE_OUT_OF_REFERENCE", "sugar") in rules


def test_saturated_fat_limit_is_exclusive():
    from baymax.skills.diet.analysis import reference_status
    ref = {"min": None, "max": 10, "max_exclusive": True}
    assert reference_status(9.9, ref) == "within" and reference_status(10.0, ref) == "above"
    assert reference_status(30.0, {"min": 15, "max": 30}) == "within"


def test_daily_amount_reference(cfg):
    a = run([r for d in DAYS for r in full_day(d)], cfg)
    protein = a["weekly_summary"]["nutrients"]["protein_g"]
    assert protein["observed_day_average"] == 60.0
    assert protein["reference"]["reference_id"] == "REF_KDRI2020_PROTEIN_M_30_49" and protein["reference"]["status"] == "below"
    assert any(i["rule_id"] == "NUTRIENT_BELOW_REFERENCE" and i["facts"]["nutrient"] == "protein_g" for i in a["insights"])
    # 식이섬유는 기록에 없으므로 판정하지 않는다
    fiber = a["weekly_summary"]["nutrients"]["fiber_g"]
    assert fiber["observed_days"] == 0 and fiber["reference"]["assessed"] is False and fiber["reference"]["status"] is None


def test_references_follow_sex_and_age(cfg):
    female = Profile(population="adult", sex="F", age=25, body_weight_kg=None, source="test")
    a = run([r for d in DAYS for r in full_day(d)], cfg, profile=female)
    assert a["weekly_summary"]["nutrients"]["fiber_g"]["reference"]["min"] == 20
    assert a["weekly_summary"]["nutrients"]["protein_g"]["reference"]["min"] == 55
    older = Profile(population="adult", sex="M", age=45, body_weight_kg=None, source="test")
    b = run([r for d in DAYS for r in full_day(d)], cfg, profile=older)
    assert b["weekly_summary"]["energy_share_pct"]["reference"] == {}  # 정리 자료 기준은 20~39세
    assert b["weekly_summary"]["nutrients"]["protein_g"]["reference"]["min"] == 65


def test_unknown_population_gets_no_limits(cfg):
    unknown = Profile(population=None, sex="F", age=30, body_weight_kg=None, source="test")
    a = run([r for d in DAYS for r in full_day(d)], cfg, profile=unknown)
    assert a["stimulants"]["caffeine"]["decision_status"] == "no_limit_configured"
    assert a["weekly_summary"]["sodium"]["daily_limit_mg"] is None
    assert a["weekly_summary"]["energy_share_pct"]["reference"] == {}
    assert a["weekly_summary"]["nutrients"]["protein_g"]["reference"] is None


def test_day_without_stimulant_items_is_not_called_below_limit(cfg):
    a = run([r for d in DAYS for r in full_day(d)], cfg)
    c = caffeine_day(a, DAYS[0])
    assert c["decision_status"] == "no_stimulant_items" and c["over_limit"] is None
    assert c["total_status"] == "no_stimulant_items"
    assert a["stimulants"]["caffeine"]["decision_status"] == "no_stimulant_items"
    assert a["diet_score"]["components"]["stimulant"]["status"] == "not_assessed"


def test_child_without_weight_gets_no_mg_per_kg_limit(cfg):
    child = Profile(population="child_adolescent", sex="M", age=15, body_weight_kg=None, source="test")
    assert run(full_day(DAYS[0]), cfg, profile=child)["stimulants"]["caffeine"]["daily_limit_mg"] is None
    child_w = Profile(population="child_adolescent", sex="M", age=15, body_weight_kg=50.0, source="test")
    assert run(full_day(DAYS[0]), cfg, profile=child_w)["stimulants"]["caffeine"]["daily_limit_mg"] == 125.0


def test_score_scored_and_deterministic(cfg):
    recs = [r for d in DAYS for r in full_day(d)]
    a, b = run(recs, cfg), run(recs, cfg)
    s = a["diet_score"]
    assert s["status"] == "scored" and 0 <= s["score"] <= 100
    # 탄수화물·지방 비율 범위 안, 나트륨 1500 mg 기준 이하, 끼니 3개. 카페인은 후보가 없어 제외 → 만점
    assert s["score"] == 100 and s["band"] == "very_good" and s["assessed_weight"] == 80
    assert a == b


def test_score_penalizes_sodium(cfg):
    recs = [r for d in DAYS for r in full_day(d, na=1533.4)]  # 하루 4600 mg = 기준 2배
    s = run(recs, cfg)["diet_score"]
    assert s["components"]["sodium"]["score"] == 0.0
    assert s["score"] == 69  # (35 + 0 + 20) / 80
    assert any(i["rule_id"] == "SODIUM_ABOVE_REFERENCE_DAYS" for i in run(recs, cfg)["insights"])


def test_score_counts_verified_caffeine_days(cfg):
    recs = [r for d in DAYS for r in full_day(d) + [rec(d, "afternoon_snack", COFFEE)]]
    s = run(recs, cfg)["diet_score"]
    assert s["components"]["stimulant"]["score"] == 100.0 and s["components"]["stimulant"]["days_used"] == 7


def test_score_single_over_day_is_not_very_good(cfg):
    # 커피는 하루뿐인데 그날 450 mg (150 × 3). 판정 일수가 1일이어도 초과는 점수에 들어간다.
    recs = [r for d in DAYS for r in full_day(d)] + [rec(DAYS[2], "afternoon_snack", COFFEE)] * 3
    s = run(recs, cfg)["diet_score"]
    assert s["components"]["stimulant"] == {"weight": 20, "status": "assessed", "reason": None, "score": 0.0, "days_used": 1}
    assert s["band"] == "good" and s["caps_applied"] == []  # 카페인 항목만으로 이미 90 아래 (테스트 커피 기록은 열량도 있다)


def test_score_capped_below_very_good_when_caffeine_over(cfg):
    # 7일 모두 커피, 그중 하루만 초과 → 산식으로는 97점이지만 "매우 좋음"에 들지 않는다
    recs = [r for d in DAYS for r in full_day(d) + [rec(d, "afternoon_snack", COFFEE)]]
    recs += [rec(DAYS[2], "afternoon_snack", COFFEE)] * 2
    s = run(recs, cfg)["diet_score"]
    assert s["components"]["stimulant"]["score"] == 85.7
    assert s["score"] == 89 and s["band"] == "good" and s["caps_applied"] == ["caffeine_over_limit_day"]
    assert run([r for d in DAYS for r in full_day(d)], cfg)["diet_score"]["caps_applied"] == []


def test_score_insufficient_data(cfg):
    s = run([r for d in DAYS[:3] for r in full_day(d)], cfg)["diet_score"]
    assert s["status"] == "insufficient_data" and s["score"] is None and s["required_eligible_days"] == 4


def test_scope_filters_sections_and_evidence(cfg):
    d = DAYS[0]
    a = run(full_day(d) + [rec(d, "afternoon_snack", COFFEE)] * 3, cfg, scope=["stimulant_intake"])
    assert "weekly_summary" not in a and "daily_series" not in a and "stimulants" in a
    assert any(i["rule_id"] == "CAFFEINE_OVER_LIMIT_DAY" for i in a["insights"])
    refs = {e["ref"] for e in a["evidence"]}
    assert all(r in refs for i in a["insights"] for r in i["evidence_refs"])


def test_evidence_values_match_paths(cfg):
    a = run([r for d in DAYS[:5] for r in full_day(d)], cfg)
    for e in a["evidence"]:
        assert get_path(a, e["path"]) == e["value"]


def test_tc13_chart_matches_daily_series(cfg):
    a = run([r for d in DAYS for r in full_day(d)], cfg)
    chart = a["charts"]["caffeine_daily"]["data"]
    assert [x["caffeine_known_subtotal_mg"] for x in chart] == [x["caffeine_mg_known_subtotal"] for x in a["daily_series"]]
    assert {x["configured_limit_mg"] for x in chart} == {a["stimulants"]["caffeine"]["daily_limit_mg"]}


def test_invalid_arguments(cfg):
    with pytest.raises(InvalidArguments):
        weekly_diet_analysis({**week_args(), "analysis_scope": ["sleep"]}, [], ADULT, TODAY, cfg)
    with pytest.raises(InvalidArguments):
        weekly_diet_analysis({k: v for k, v in week_args().items() if k != "goal_source"}, [], ADULT, TODAY, cfg)
