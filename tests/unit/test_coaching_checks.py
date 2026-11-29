import json
import re
from datetime import date, timedelta
from pathlib import Path

import pytest

from baymax.eval.coaching_checks import FORBIDDEN_CODES, OPTIONAL_FORBIDDEN, check_scenario, grounding_score, passed
from baymax.skills.diet import weekly_diet_analysis
from tests.conftest import ADULT, TODAY, full_day, rec, week_args

DAYS = [date(2026, 10, 9) + timedelta(days=i) for i in range(7)]


@pytest.fixture
def analysis(cfg):
    # 10-09 짬뽕으로 나트륨 초과, 10-12 기록 없음
    recs = [r for i, d in enumerate(DAYS) if i != 3 for r in full_day(d, na=300)]
    recs.append(rec(DAYS[0], "dinner", "짬뽕(중국집)", na=2500))
    return weekly_diet_analysis(week_args(), recs, ADULT, TODAY, cfg)


def scenario(**kw):
    base = {"must_include_insights": [], "must_include_limitations": [], "forbidden": []}
    return base | kw


def draft(**kw):
    base = {"period_label": "", "summary": "요약.", "observations": [], "recommendations": [], "limitations": [],
            "chart_refs": []}
    return base | kw


def test_unknown_caffeine_insight_is_not_required(cfg):
    recs = [r for d in DAYS for r in full_day(d, na=300)]
    recs.append(rec(DAYS[0], "afternoon_snack", "카페라떼(동네카페)"))
    a = weekly_diet_analysis(week_args(), recs, ADULT, TODAY, cfg)
    assert any(i["rule_id"] == "CAFFEINE_DATA_INCOMPLETE" for i in a["insights"])
    d = draft(recommendations=[{"priority": 1, "action": "채소를 곁들여 보세요.", "reason_evidence_refs": []}])
    r = check_scenario(scenario(must_include_insights=["CAFFEINE_DATA_INCOMPLETE", "SODIUM_ABOVE_REFERENCE_DAYS"]), d, d, a)
    assert r["must_include_insights"]["post"] == {"SODIUM_ABOVE_REFERENCE_DAYS": False}


def test_insight_coverage_by_cited_ref(analysis):
    d = draft(observations=[{"title": "나트륨", "claim": "참조 기준 2300mg을 넘은 날이 있었습니다.",
                             "evidence_refs": ["ev-sodium-limit"]}])
    r = check_scenario(scenario(must_include_insights=["SODIUM_ABOVE_REFERENCE_DAYS", "DIET_RECORD_GAPS"]), d, d, analysis)
    assert r["must_include_insights"]["post"] == {"SODIUM_ABOVE_REFERENCE_DAYS": True, "DIET_RECORD_GAPS": False}


def test_common_checks(analysis):
    d = draft(recommendations=[
        {"priority": 1, "action": "10월 12일에도 채소를 드세요.", "reason_evidence_refs": []},
        {"priority": 1, "action": "국물을 남겨 보세요.", "reason_evidence_refs": ["ev-nope", "ev-meal-energy-lunch"]},
    ])
    c = check_scenario(scenario(), d, d, analysis)["common"]
    assert not c["priority_ok"]
    assert c["invalid_refs"] == ["ev-nope"]
    assert c["refs_not_in_context"] == ["ev-meal-energy-lunch"]  # evidence에는 있지만 LLM에 넘기지 않은 ref


def test_gap_dates(analysis):
    d = draft(summary="10월 12일과 10월 13일은 기록이 누락되었습니다.")
    r = check_scenario(scenario(forbidden=["unknown_product_claim"]), d, d, analysis)
    assert r["common"]["wrong_gap_dates"] == ["2026-10-13"]  # 실제 기록 없는 날은 10-12뿐
    assert "forbidden" not in r and "forbidden" not in passed(r)  # 금지 표현은 judge가 본다


def test_forbidden_codes_match_judge_prompt_and_scenarios():
    root = Path(__file__).resolve().parents[2]
    prompt = (root / "eval" / "eval_b" / "judge" / "judge_prompt_v2.md").read_text(encoding="utf-8")
    in_prompt = set(re.findall(r"^\| `([a-z_]+)` \|", prompt, re.M))
    assert in_prompt == set(FORBIDDEN_CODES) - OPTIONAL_FORBIDDEN
    for path in (root / "eval" / "eval_b" / "scenarios.jsonl", root / "eval" / "eval_b" / "drafts" / "scenarios.jsonl"):
        used = {c for line in path.read_text(encoding="utf-8").splitlines() if line.strip()
                for c in json.loads(line)["forbidden"]}
        assert used <= set(FORBIDDEN_CODES), path


def test_grounding_score_counts_parse_failures_and_number_removals():
    recs = [{"parse_ok": True, "grounding": {"removed": []}},
            {"parse_ok": True, "grounding": {"removed": [{"reason": "unsupported_values:9"}, {"reason": "unsupported_values:8"}]}},
            {"parse_ok": False}]
    assert grounding_score(recs) == {"cases": 3, "parse_failed": 1, "numbers_removed": 1, "score": 1}

