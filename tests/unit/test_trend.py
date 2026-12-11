"""주간 비교(skills/diet/trend.py). docs/decisions/2026-11-29-weekly-trend-comparison.md"""

from __future__ import annotations

import copy
from datetime import date

import pytest

from baymax.config import load_weekly_trend_config
from baymax.skills.diet.trend import (
    IMPROVED,
    MAINTAINED,
    NOT_COMPARABLE,
    STILL_OUT,
    TWO_WEEKS_IMPROVED,
    TWO_WEEKS_WORSENED,
    UNCHANGED,
    WORSENED,
    build_weekly_trend,
    week_labels,
)

CFG = load_weekly_trend_config()


def week(start: str = "2026-10-21", end: str = "2026-10-27", *, eligible: int = 7, score: float | None = 80,
         na_above: int = 3, na_assessed: int | None = None, na_avg: float = 2500.0,
         caffeine: str = "below_limit", caffeine_over: int = 0, protein: float = 70.0,
         protein_status: str = "within", fat: float = 25.0, fat_status: str = "within",
         insights: list | None = None) -> dict:
    return {
        "period": {"start_date": start, "end_date": end, "timezone": "Asia/Seoul"},
        "data_quality": {"days_in_period": 7, "eligible_days": eligible},
        "diet_score": {"status": "scored" if score is not None else "insufficient_data", "score": score},
        "weekly_summary": {
            "nutrients": {
                "sodium_mg": {"observed_day_average": na_avg},
                "protein_g": {"observed_day_average": protein,
                              "reference": {"status": protein_status, "assessed": True}},
            },
            "energy_share_pct": {"values": {"fat": fat}, "reference": {"fat": {"status": fat_status}}},
            "sodium": {"days_above_count": na_above, "days_assessed": eligible if na_assessed is None else na_assessed},
        },
        "stimulants": {"caffeine": {"decision_status": caffeine, "over_limit_day_count": caffeine_over}},
        "insights": insights or [],
    }


def row(trend: dict, metric_id: str) -> dict:
    return next(m for m in trend["metrics"] if m["metric_id"] == metric_id)


def test_week_labels():
    assert week_labels(3) == ["W-2", "W-1", "W0"]
    assert week_labels(2) == ["W-1", "W0"]
    assert week_labels(1) == ["W0"]


def test_number_direction_and_unchanged_band():
    t = build_weekly_trend([week(score=70), week(score=80)], CFG)
    assert row(t, "diet_score")["change"] == IMPROVED
    t = build_weekly_trend([week(score=80), week(score=70)], CFG)
    assert row(t, "diet_score")["change"] == WORSENED
    # 폭(±5점) 안
    t = build_weekly_trend([week(score=80), week(score=84)], CFG)
    assert row(t, "diet_score")["change"] == UNCHANGED
    # 낮을수록 좋은 지표: 나트륨 평균 5% 넘게 감소
    t = build_weekly_trend([week(na_avg=3000), week(na_avg=2800)], CFG)
    assert row(t, "sodium_avg")["change"] == IMPROVED
    t = build_weekly_trend([week(na_avg=3000), week(na_avg=2900)], CFG)
    assert row(t, "sodium_avg")["change"] == UNCHANGED


def test_day_rate_compares_ratio_not_count():
    # 7일 중 3일 → 5일 중 3일: 같은 3일이지만 7일 환산 3 → 4.2일, 1일 넘게 나빠짐
    t = build_weekly_trend([week(na_above=3, na_assessed=7), week(eligible=5, na_above=3, na_assessed=5)], CFG)
    r = row(t, "sodium_days_above")
    assert r["values"] == [3, 3]
    assert r["days_assessed"] == [7, 5]
    assert r["change"] == WORSENED
    # 7일 중 3일 → 7일 중 2일: 1일 차이는 변화 없음
    t = build_weekly_trend([week(na_above=3), week(na_above=2)], CFG)
    assert row(t, "sodium_days_above")["change"] == UNCHANGED


def test_low_record_week_is_not_compared():
    # eligible day 3일(최소 4일 미만) 주와는 비교하지 않는다. 초과일이 줄어도 개선이 아니다.
    t = build_weekly_trend([week(na_above=6), week(eligible=3, na_above=1, score=None)], CFG)
    assert t["available"] is False
    assert t["weeks"][-1]["comparable"] is False
    assert row(t, "sodium_days_above")["change"] == NOT_COMPARABLE
    assert row(t, "diet_score")["change"] == NOT_COMPARABLE
    # 기록 일수 지표는 기록이 적은 주에도 비교한다
    assert row(t, "eligible_days")["change"] == WORSENED


def test_caffeine_without_items_is_not_compared():
    t = build_weekly_trend([week(caffeine="over_limit", caffeine_over=3),
                            week(caffeine="no_stimulant_items", caffeine_over=0)], CFG)
    r = row(t, "caffeine_over_days")
    assert r["change"] == NOT_COMPARABLE
    assert r["values"] == [3, None]
    # 하루라도 바뀌면 변화
    t = build_weekly_trend([week(caffeine="over_limit", caffeine_over=1), week(caffeine="below_limit")], CFG)
    assert row(t, "caffeine_over_days")["change"] == IMPROVED


def test_reference_min_statuses():
    def change(old, new):
        return row(build_weekly_trend([week(**old), week(**new)], CFG), "protein_g")["change"]

    within, below = "within", "below"
    assert change({"protein": 80, "protein_status": within}, {"protein": 70, "protein_status": within}) == MAINTAINED
    assert change({"protein": 50, "protein_status": below}, {"protein": 70, "protein_status": within}) == IMPROVED
    assert change({"protein": 90, "protein_status": within}, {"protein": 50, "protein_status": below}) == WORSENED
    # 둘 다 기준 미만: 의미 있게 오르면 개선, 폭 안이면 still_out
    assert change({"protein": 40, "protein_status": below}, {"protein": 50, "protein_status": below}) == IMPROVED
    assert change({"protein": 50, "protein_status": below}, {"protein": 40, "protein_status": below}) == WORSENED
    assert change({"protein": 50, "protein_status": below}, {"protein": 51, "protein_status": below}) == STILL_OUT


def test_reference_range_crossing_to_other_side_is_still_out():
    t = build_weekly_trend([week(fat=36, fat_status="above"), week(fat=14, fat_status="below")], CFG)
    assert row(t, "fat_share")["change"] == STILL_OUT
    t = build_weekly_trend([week(fat=36, fat_status="above"), week(fat=32, fat_status="above")], CFG)
    assert row(t, "fat_share")["change"] == IMPROVED
    t = build_weekly_trend([week(fat=36, fat_status="above"), week(fat=25, fat_status="within")], CFG)
    assert row(t, "fat_share")["change"] == IMPROVED


def test_three_weeks_streak():
    t = build_weekly_trend([week(score=60), week(score=70), week(score=80)], CFG)
    r = row(t, "diet_score")
    assert (r["previous_change"], r["change"], r["streak"]) == (IMPROVED, IMPROVED, TWO_WEEKS_IMPROVED)
    t = build_weekly_trend([week(na_avg=2000), week(na_avg=2500), week(na_avg=3000)], CFG)
    assert row(t, "sodium_avg")["streak"] == TWO_WEEKS_WORSENED
    t = build_weekly_trend([week(score=60), week(score=80), week(score=70)], CFG)
    assert row(t, "diet_score")["streak"] == "none"


def test_two_weeks_only_and_single_week():
    t = build_weekly_trend([week(score=60), week(score=80)], CFG)
    assert [w["label"] for w in t["weeks"]] == ["W-1", "W0"]
    assert row(t, "diet_score")["previous_change"] is None
    assert t["available"] is True
    t = build_weekly_trend([week()], CFG)
    assert t["available"] is False
    assert all(m["change"] == NOT_COMPARABLE for m in t["metrics"])
    with pytest.raises(ValueError):
        build_weekly_trend([], CFG)
    with pytest.raises(ValueError):
        build_weekly_trend([week()] * 4, CFG)


def test_highlights_one_per_group_and_caps():
    # 나트륨 일수·평균이 모두 개선돼도 sodium group은 하나만
    t = build_weekly_trend([week(score=60, na_above=6, na_avg=3500), week(score=80, na_above=1, na_avg=2000)], CFG)
    hl = t["highlights"]
    assert "diet_score" in hl
    assert sum(m in ("sodium_days_above", "sodium_avg") for m in hl) == 1
    improved = [m for m in hl if row(t, m)["change"] == IMPROVED]
    assert len(improved) <= CFG["highlights"]["max_improved"]


def test_highlight_order_follows_current_insight_priority():
    insights = [{"id": "ins-01", "rule_id": "ENERGY_SHARE_OUT_OF_REFERENCE", "priority": 2,
                 "facts": {"nutrient": "fat", "status": "above"}}]
    # 점수와 지방 비율이 모두 나빠짐. 지방은 이번 주 insight가 있어 먼저 온다.
    t = build_weekly_trend([week(score=90, fat=25, fat_status="within"),
                            week(score=70, fat=38, fat_status="above", insights=insights)], CFG)
    worsened = [m for m in t["highlights"] if row(t, m)["change"] == WORSENED]
    assert worsened[0] == "fat_share"
    assert t["focus"] == {"source": "metric", "metric_id": "fat_share", "direction": "decrease", "insight_id": "ins-01"}


def test_focus_falls_back_to_current_insight():
    insights = [{"id": "ins-01", "rule_id": "MACRO_SHARE_AVAILABLE", "priority": 9},
                {"id": "ins-02", "rule_id": "SODIUM_ABOVE_REFERENCE_DAYS", "priority": 2}]
    t = build_weekly_trend([week(), week(insights=insights)], CFG)
    assert t["focus"]["source"] == "insight"
    assert t["focus"]["insight_id"] == "ins-02"


def test_evidence_paths_resolve_into_trend():
    t = build_weekly_trend([week(score=60), week(score=70), week(score=80, na_assessed=6)], CFG)
    refs = [e["ref"] for e in t["evidence"]]
    assert len(refs) == len(set(refs))
    for e in t["evidence"]:
        obj = {"trend": t}
        for key in e["path"].split("."):
            obj = obj[int(key)] if isinstance(obj, list) else obj[key]
        assert obj == e["value"], e
    r = row(t, "diet_score")
    assert r["evidence_refs"] == ["ev-trend-diet_score-w-2", "ev-trend-diet_score-w-1", "ev-trend-diet_score-w0"]
    assert "ev-trend-sodium_days_above-w0-assessed" in refs
    assert "ev-trend-w0-start" in refs


def test_input_not_mutated():
    a = [week(score=60), week(score=80)]
    before = copy.deepcopy(a)
    build_weekly_trend(a, CFG)
    assert a == before


def test_executor_builds_three_rolling_weeks():
    from baymax.skills.diet.executor import SCOPES, weekly_diet_trend
    from baymax.skills.diet.schema import Profile

    args = {"start_date": "2026-10-21", "end_date": "2026-10-27", "analysis_scope": list(SCOPES),
            "coaching_goal": "general_wellness", "goal_source": "default", "include_chart_data": False}
    out = weekly_diet_trend(args, [], Profile(population="adult", sex="M", age=30, body_weight_kg=None, source="synthetic"), date(2026, 10, 27))
    periods = [(a["period"]["start_date"], a["period"]["end_date"]) for a in out["analyses"]]
    assert periods == [("2026-10-07", "2026-10-13"), ("2026-10-14", "2026-10-20"), ("2026-10-21", "2026-10-27")]
    assert out["trend"]["available"] is False  # 기록 없음
