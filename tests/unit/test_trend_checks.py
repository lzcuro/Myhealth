"""trend50 자동 검사(eval/trend_checks.py)."""

from __future__ import annotations

import json

import pytest

from baymax.config import ROOT
from baymax.eval.trend_checks import failed_flags, trend_checks

S = ROOT / "eval" / "eval_b" / "trend" / "scenarios"
pytestmark = pytest.mark.skipif(not (S / "trend_032" / "analysis.json").is_file(),
                                reason="scripts/build_trend_scenarios.py를 먼저 실행")


def _a(cid):
    return json.loads((S / cid / "analysis.json").read_text(encoding="utf-8"))


def _draft(summary, claim, action, refs=("ev-trend-protein_g-w0",)):
    return {"period_label": "", "summary": summary,
            "observations": [{"title": "t", "claim": claim, "evidence_refs": list(refs)}],
            "recommendations": [{"priority": 1, "action": action, "reason_evidence_refs": []}]}


def test_good_output_has_no_flags():
    # trend_032: 점수·나트륨 개선, 단백질 악화(감소), 탄수화물 비율 still_out, 카페인 비교 안 함, focus 단백질 늘리기
    d = _draft("지난주보다 나트륨이 기준을 넘은 날이 줄었고, 단백질 하루 평균은 지난주보다 줄었습니다.",
               "단백질 하루 평균이 지난주 89.6g에서 이번 주 49.3g으로 줄었습니다.",
               "끼니마다 단백질 식품을 한 가지씩 더해 보세요.")
    r = trend_checks(d, _a("trend_032"))
    assert r["direction_conflicts"] == [] and r["not_compared_claims"] == [] and r["still_out_improved"] == []
    assert r["trend_first_observation"] and r["summary_compares"] and r["focus_first_recommendation"]
    assert failed_flags(r) == []


def test_flags_reversed_direction_and_not_compared_and_still_out():
    d = _draft("지난주보다 단백질 섭취가 늘었습니다.",
               "카페인은 지난주보다 줄었습니다. 탄수화물 비율은 지난주보다 개선됐습니다.",
               "나트륨을 줄여 보세요.", refs=("ev-score",))
    r = trend_checks(d, _a("trend_032"))
    assert [x["metric"] for x in r["direction_conflicts"]] == ["protein_g"]
    assert [x["metric"] for x in r["not_compared_claims"]] == ["caffeine_over_days"]
    assert [x["metric"] for x in r["still_out_improved"]] == ["carbohydrate_share"]
    assert r["trend_first_observation"] is False
    assert r["focus_first_recommendation"] is False
    assert {"direction_conflicts", "not_compared_claims", "still_out_improved", "no_trend_first_observation",
            "no_focus_first_recommendation"} <= set(failed_flags(r))


def test_compare_without_trend():
    d = _draft("지난주보다 나트륨이 줄었습니다.", "이번 주 기록입니다.", "기록을 이어 가세요.", refs=())
    r = trend_checks(d, _a("trend_048"))
    assert r["available"] is False
    assert r["compare_without_trend"] == ["지난주보다 나트륨이 줄었습니다."]


def test_needs_improvement_is_not_improved_claim():
    d = _draft("지난주보다 단백질이 줄었습니다.", "탄수화물 비율이 지난주보다 높아진 점은 개선이 필요합니다.",
               "단백질을 늘려 보세요.")
    r = trend_checks(d, _a("trend_032"))
    assert r["still_out_improved"] == []


def test_sodium_days_and_average_are_told_apart():
    # trend_007: 초과일 비율은 3/7 → 2/4(늘었지만 변화 없음), 하루 평균은 줄어 개선
    d = _draft("지난주보다 나트륨 하루 평균이 줄었습니다.",
               "나트륨 하루 평균이 지난주 2607.7mg에서 이번 주 2422.2mg으로 줄어 나아진 방향입니다.",
               "나트륨을 줄여 보세요.", refs=("ev-trend-sodium_avg-w0",))
    assert trend_checks(d, _a("trend_007"))["direction_conflicts"] == []
    # 평균이 늘었다고 하면 잡는다
    d["observations"][0]["claim"] = "나트륨 하루 평균이 지난주보다 늘었습니다."
    assert [x["metric"] for x in trend_checks(d, _a("trend_007"))["direction_conflicts"]] == ["sodium_avg"]
