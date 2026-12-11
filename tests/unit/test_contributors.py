from datetime import date, timedelta

from baymax.agent.coaching import build_coaching_context
from baymax.grounding import validate_evidence
from baymax.skills.diet import weekly_diet_analysis
from baymax.skills.diet.analysis import select_contributors
from baymax.skills.diet.evidence import get_path
from tests.conftest import ADULT, TODAY, full_day, rec, week_args

DAYS = [date(2026, 10, 9) + timedelta(days=i) for i in range(7)]
RULE = {"max_items": 3, "cumulative_share": 0.5, "min_item_share": {"day": 0.15, "period": 0.10}, "max_days": 2}


def foods(*amounts, meal="lunch"):
    return [(rec(DAYS[0], meal, f"식품{i}(브랜드)"), a) for i, a in enumerate(amounts)]


def titles(picked):
    return [p["title"] for p in picked]


def test_stops_once_half_is_covered():
    assert titles(select_contributors(foods(500, 100, 100, 100, 100), "day", RULE)) == ["식품0(브랜드)"]  # 55.6%
    assert titles(select_contributors(foods(400, 300, 200, 100), "day", RULE)) == ["식품0(브랜드)", "식품1(브랜드)"]


def test_small_items_are_not_named():
    # 고르게 먹은 날: 첫 식품도 15% 미만이면 아무것도 짚지 않는다
    assert select_contributors(foods(*[100] * 8), "day", RULE) == []
    # 30%, 다음 10%: 10%는 사소해서 멈춘다
    assert titles(select_contributors(foods(300, 100, 100, 100, 100, 100, 100, 100), "day", RULE)) == ["식품0(브랜드)"]
    # 기간 범위는 문턱이 10%라 같은 분포에서 10% 식품도 담고, 누적 50%(30+10+10)에서 멈춘다
    assert len(select_contributors(foods(300, 100, 100, 100, 100, 100, 100, 100), "period", RULE)) == 3


def test_max_items_and_stable_ties():
    picked = select_contributors(foods(200, 200, 200, 200, 200), "day", {**RULE, "cumulative_share": 0.9})
    assert titles(picked) == ["식품0(브랜드)", "식품1(브랜드)", "식품2(브랜드)"]
    assert picked[0] == {"date": "2026-10-09", "meal_type": "lunch", "title": "식품0(브랜드)", "amount": 200, "share_pct": 20.0}
    assert select_contributors(foods(0, 0), "day", RULE) == []


def sodium_week(cfg, high_days=(0,)):
    recs = []
    for i, d in enumerate(DAYS):
        recs += full_day(d, na=300)
        if i in high_days:
            recs.append(rec(d, "dinner", "짬뽕(중국집)", na=2500 + i * 100))
    return weekly_diet_analysis(week_args(), recs, ADULT, TODAY, cfg)


def test_sodium_contributors_flow_to_evidence_and_insight(cfg):
    a = sodium_week(cfg)
    assert a["weekly_summary"]["sodium"]["contributors"] == {
        "2026-10-09": [{"date": "2026-10-09", "meal_type": "dinner", "title": "짬뽕(중국집)", "amount": 2500, "share_pct": 73.5}]}
    ev = next(e for e in a["evidence"] if e["ref"] == "ev-food-sodium-2026-10-09-1")
    assert ev["food"] == "짬뽕(중국집)" and ev["date"] == "2026-10-09" and get_path(a, ev["path"]) == ev["value"]
    sodium = next(i for i in a["insights"] if i["rule_id"] == "SODIUM_ABOVE_REFERENCE_DAYS")
    assert "ev-food-sodium-2026-10-09-1" in sodium["evidence_refs"]
    ctx = next(i for i in build_coaching_context(a)["insights"] if i["rule_id"] == "SODIUM_ABOVE_REFERENCE_DAYS")
    assert ctx["evidence"]["ev-food-sodium-2026-10-09-1"] == [2500, "mg", "2026-10-09", "dinner", "짬뽕(중국집)"]


def test_only_top_days_get_contributors(cfg):
    a = sodium_week(cfg, high_days=(0, 2, 4))  # 2500, 2700, 2900
    assert a["weekly_summary"]["sodium"]["days_above"] == ["2026-10-09", "2026-10-11", "2026-10-13"]
    assert list(a["weekly_summary"]["sodium"]["contributors"]) == ["2026-10-11", "2026-10-13"]


def test_below_reference_has_no_contributors(cfg):
    a = weekly_diet_analysis(week_args(), [r for d in DAYS for r in full_day(d, c=10, p=40, f=40)], ADULT, TODAY, cfg)
    shares = a["weekly_summary"]["energy_share_pct"]
    assert shares["reference"]["carbohydrate"]["status"] == "below"
    assert "carbohydrate" not in shares["contributors"]


def draft(action, refs):
    return {"period_label": "", "summary": "요약.", "observations": [], "limitations": [], "chart_refs": [],
            "recommendations": [{"priority": 1, "action": action, "reason_evidence_refs": refs}]}


def test_grounding_checks_contributor_amount(cfg):
    a = sodium_week(cfg)
    out, report = validate_evidence(draft("10월 9일 저녁 짬뽕(2,500mg)은 국물을 남겨 보세요.", ["ev-food-sodium-2026-10-09-1"]), a)
    assert report.status == "passed" and len(out["recommendations"]) == 1
    # 기여 식품의 양이 입력에 없으면 지운다. ref는 고치지 않는다 (2026-11-23 결정)
    out, report = validate_evidence(draft("짬뽕(2,600mg)은 국물을 남겨 보세요.", ["ev-sodium-limit"]), a)
    assert out["recommendations"] == [] and report.removed[0]["reason"] == "unsupported_values:2,600"
