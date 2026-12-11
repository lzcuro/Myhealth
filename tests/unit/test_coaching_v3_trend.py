"""diet_coaching_v3_trend 입력. docs/decisions/2026-11-29-weekly-trend-comparison.md"""

from __future__ import annotations

import json
import re

import pytest

from baymax.agent.coaching import build_context, build_messages, prompt_files
from baymax.config import ROOT
from baymax.grounding.validate_evidence import validate_evidence

SCEN = sorted((ROOT / "eval" / "eval_b" / "trend" / "scenarios").glob("*/analysis.json"))
V = "diet_coaching_v3_trend"


def _load(path):
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.mark.skipif(not SCEN, reason="scripts/build_trend_scenarios.py를 먼저 실행")
def test_trend_block_has_no_numbers_and_refs_resolve():
    for path in SCEN:
        a = _load(path)
        ctx = build_context(a, V)
        refs = {e["ref"] for e in a["evidence"]}
        if not a["trend"]["available"]:
            assert "trend" not in ctx, path.parent.name
            continue
        block = ctx["trend"]
        assert len(block["metrics"]) == len(a["trend"]["highlights"])
        texts = [block["meaning"], block.get("focus") or ""] + [m["meaning"] for m in block["metrics"]]
        for t in texts:
            assert not re.search(r"\d", t), (path.parent.name, t)
        for m in block["metrics"]:
            assert set(m["evidence"]) <= refs
            assert m["evidence"], (path.parent.name, m)


@pytest.mark.skipif(not SCEN, reason="scripts/build_trend_scenarios.py를 먼저 실행")
def test_unavailable_trend_is_exactly_v3():
    for path in SCEN:
        a = _load(path)
        if a["trend"]["available"]:
            continue
        assert build_messages(a, V) == build_messages(a, "diet_coaching_v3"), path.parent.name


@pytest.mark.skipif(not SCEN, reason="scripts/build_trend_scenarios.py를 먼저 실행")
def test_trend_numbers_are_grounded():
    a = _load(ROOT / "eval/eval_b/trend/scenarios/trend_032/analysis.json")
    draft = {"period_label": "", "summary": "지난주 단백질 하루 평균은 89.6g이었고 이번 주는 49.3g입니다.",
             "observations": [{"title": "t", "claim": "나트륨이 기준을 넘은 날은 지난주 7일 중 7일에서 이번 주 0일로 줄었습니다.",
                               "evidence_refs": ["ev-trend-sodium_days_above-w0"]}],
             "recommendations": [{"priority": 1, "action": "단백질은 지난주 95.0g이었습니다.", "reason_evidence_refs": []}]}
    out, report = validate_evidence(draft, a)
    assert out["summary"] == draft["summary"]
    assert out["observations"][0]["claim"] == draft["observations"][0]["claim"]
    # 95.0g은 근거가 없어 그 추천 문장이 지워진다
    assert all(r["action"] != draft["recommendations"][0]["action"] for r in out["recommendations"])


def test_prompt_files_include_v3_context():
    names = [p.name for p in prompt_files(V)]
    assert names == ["diet_coaching_v3.context.yaml", "diet_coaching_v3_trend.context.yaml", "diet_coaching_v3_trend.md"]
    assert [p.name for p in prompt_files("diet_coaching_v3")] == ["diet_coaching_v3.context.yaml", "diet_coaching_v3.md"]
