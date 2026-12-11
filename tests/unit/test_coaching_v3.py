"""diet_coaching_v3 입력의 불변 조건 (docs/decisions/2026-11-29-coaching-input-v3.md)."""

import json
import re
from pathlib import Path

import pytest

from baymax.agent.coaching import build_coaching_context, build_messages
from baymax.agent.coaching_v3 import build_coaching_context_v3, phrases, scope

ROOT = Path(__file__).resolve().parents[2]
DRAFTS = sorted((ROOT / "eval" / "eval_b" / "drafts").glob("*/analysis.json"))


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _refs(node, out=None):
    out = set() if out is None else out
    if isinstance(node, dict):
        if isinstance(node.get("evidence"), dict):
            out |= set(node["evidence"])
        for v in node.values():
            _refs(v, out)
    elif isinstance(node, list):
        for v in node:
            _refs(v, out)
    return out


def _meanings(node, out=None):
    out = [] if out is None else out
    if isinstance(node, dict):
        out += [v for k, v in node.items() if k in ("meaning", "direction")]
        for v in node.values():
            _meanings(v, out)
    elif isinstance(node, list):
        for v in node:
            _meanings(v, out)
    return out


@pytest.mark.parametrize("path", DRAFTS, ids=lambda p: p.parent.name)
def test_v3_context_invariants(path):
    analysis = _load(path)
    ctx = build_coaching_context_v3(analysis)
    # v1과 같은 insight를 같은 순서로 보낸다
    assert [i["priority"] for i in ctx["insights"]] == [i["priority"] for i in build_coaching_context(analysis)["insights"]]
    # 보내는 ref는 analysis에 있고, v1 컨텍스트에도 있다 (자동 검사의 '컨텍스트 밖 ref'가 v1 기준이어도 맞다)
    sent = _refs(ctx)
    assert sent <= {e["ref"] for e in analysis["evidence"]}
    assert sent <= _refs(build_coaching_context(analysis))
    # 해석 문장에는 숫자·날짜가 없다. 숫자는 evidence에만 둔다
    for text in _meanings(ctx):
        assert not re.search(r"\d", text), text
        assert "{" not in text, text  # 채우지 않은 자리표시자
    for ref, v in _evidence_items(ctx):
        if len(v) == 3:
            assert not re.search(r"\d", v[2]), (ref, v[2])
    # 판정하지 않은 것의 숫자는 보내지 않는다
    if analysis["diet_score"]["status"] != "scored":
        assert "evidence" not in ctx["diet_score"]
    caf = analysis.get("stimulants", {}).get("caffeine", {}).get("decision_status")
    if caf == "no_stimulant_items":
        assert "evidence" not in ctx["caffeine"]
    # 기여 식품이 아닌 evidence는 모두 범위 설명이 붙는다
    for ref in sent:
        if not ref.startswith("ev-food-"):
            assert scope(ref), ref


def test_v3_covers_all_rules_and_statuses():
    p = phrases()
    rules = {i["rule_id"] for path in DRAFTS for i in _load(path)["insights"]}
    assert rules - {"MACRO_SHARE_AVAILABLE"} <= set(p["insights"])
    for status in ("over_limit", "below_limit", "partially_assessable", "no_stimulant_items", "no_limit_configured"):
        assert status in p["caffeine"]


def test_v3_messages_use_v3_prompt():
    analysis = _load(DRAFTS[0])
    sys_msg, user_msg = build_messages(analysis, "diet_coaching_v3")
    assert "`meaning`" in sys_msg["content"]
    assert '"meaning"' in user_msg["content"]
    assert build_messages(analysis) == build_messages(analysis, "diet_coaching_v1")


def _evidence_items(node, out=None):
    out = [] if out is None else out
    if isinstance(node, dict):
        if isinstance(node.get("evidence"), dict):
            out += list(node["evidence"].items())
        for v in node.values():
            _evidence_items(v, out)
    elif isinstance(node, list):
        for v in node:
            _evidence_items(v, out)
    return out
