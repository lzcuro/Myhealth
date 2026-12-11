"""추천 재료 (docs/decisions/2026-11-30-recommendation-material.md)."""

import json
from pathlib import Path

import pytest

from baymax.agent.coaching import build_messages
from baymax.grounding.validate_evidence import validate_evidence
from baymax.skills.diet.actions import attach_actions, build_action_material

SCEN = Path(__file__).resolve().parents[2] / "eval" / "eval_b" / "trend" / "scenarios" / "trend_032"
pytestmark = pytest.mark.skipif(not SCEN.is_dir(), reason="trend 시나리오가 없다 (scripts/build_trend_scenarios.py)")


def _load():
    a = json.loads((SCEN / "analysis.json").read_text(encoding="utf-8"))
    prev = json.loads((SCEN / "analysis_w-1.json").read_text(encoding="utf-8"))
    return a, prev


def test_reduce_and_add_items():
    a, prev = _load()
    m = build_action_material(a, prev)
    kinds = {i["kind"] for i in m["items"].values()}
    assert kinds == {"reduce", "add"}
    for item in m["items"].values():
        if item["kind"] == "add":
            assert item["meal_type"] in ("breakfast", "lunch", "dinner")
            eaten = " ".join(item["meal_foods"])
            assert all(f not in eaten for f in item["add_foods"])


def test_changes_need_previous_week():
    a, prev = _load()
    assert build_action_material(a, None)["changes"] == {}
    ch = build_action_material(a, prev)["changes"]
    foods = [c["food"] for items in ch.values() for c in items]
    assert len(foods) == len(set(foods))


def test_context_and_grounding():
    a, prev = _load()
    a2 = attach_actions(a, build_action_material(a, prev))
    user = build_messages(a2, "diet_coaching_v3_act")[1]["content"]
    assert '"action"' in user and "mg/day" not in user
    # action 재료의 숫자를 쓴 추천은 Grounding을 통과한다
    rec = next(e for e in a2["evidence"] if e["ref"].startswith("ev-act-") and e.get("date"))
    draft = {"summary": "요약", "observations": [],
             "recommendations": [{"priority": 1, "action": f"{rec['food']}({rec['value']}g)는 양을 줄여 보세요.",
                                  "reason_evidence_refs": [rec["ref"]]}]}
    grounded, _ = validate_evidence(draft, a2)
    assert grounded["recommendations"]
