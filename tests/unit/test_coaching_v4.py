"""diet_coaching_v4 입력·출력 불변 조건 (docs/decisions/2026-12-09-coaching-v4-short-refs.md)."""

import json
import re
from pathlib import Path

import pytest

from baymax.agent.coaching import build_context, build_messages, restore_draft_refs
from baymax.agent.coaching_v4 import alias_refs, alias_to_ref, ref_aliases, restore_refs

ROOT = Path(__file__).resolve().parents[2]
TREND = sorted((ROOT / "eval" / "eval_b" / "trend" / "scenarios").glob("*/analysis_act.json"))
DRAFTS = sorted((ROOT / "eval" / "eval_b" / "drafts").glob("*/analysis.json"))[:20]
INPUTS = TREND + DRAFTS
ALIAS = re.compile(r"^[tfe][1-9][0-9]*$")


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _strip_ids(node):
    """키 이름(ref/별칭)을 순서대로 지운 구조. v3_act와 v4가 값·문장까지 같은지 본다."""
    if isinstance(node, dict):
        return [(None if (k.startswith("ev-") or ALIAS.match(k)) else k, _strip_ids(v)) for k, v in node.items()]
    if isinstance(node, list):
        return [_strip_ids(v) for v in node]
    if isinstance(node, str):
        return re.sub(r"ev-food-\*|f\*|\bev-[A-Za-z0-9_\-]*[A-Za-z0-9_]|\b[tfe][1-9][0-9]*\b", "<id>", node)
    return node


@pytest.mark.parametrize("path", INPUTS, ids=lambda p: p.parent.name)
def test_same_content_as_v3_act_with_short_ids(path):
    analysis = _load(path)
    v3 = build_context(analysis, "diet_coaching_v3_act")
    v4 = build_context(analysis, "diet_coaching_v4")
    assert _strip_ids(v3) == _strip_ids(v4)
    text = json.dumps(v4, ensure_ascii=False)
    assert "ev-" not in text  # 해석 문장 속 ref 언급까지 별칭으로 바뀐다
    aliases = ref_aliases(v3)
    assert len(set(aliases.values())) == len(aliases)
    assert all(ALIAS.match(a) for a in aliases.values())
    assert all(a.startswith("t") == r.startswith("ev-trend-") for r, a in aliases.items())
    assert all(a.startswith("f") == r.startswith("ev-food-") for r, a in aliases.items())


@pytest.mark.parametrize("path", TREND[:10], ids=lambda p: p.parent.name)
def test_restore_round_trip(path):
    analysis = _load(path)
    table = alias_to_ref(analysis)
    some = list(table)[:3]
    draft = {"observations": [{"title": "x", "claim": "y", "evidence_refs": some + ["zz9"]}],
             "recommendations": [{"priority": 1, "action": "a", "reason_evidence_refs": some[:1]}]}
    restored = restore_refs(draft, analysis)
    assert restored["observations"][0]["evidence_refs"] == [table[a] for a in some] + ["zz9"]  # 모르는 값은 그대로
    assert restored["recommendations"][0]["reason_evidence_refs"] == [table[some[0]]]
    assert draft["observations"][0]["evidence_refs"][0] == some[0]  # 원본 초안은 바꾸지 않는다
    assert alias_refs(restored, analysis)["observations"][0]["evidence_refs"][:3] == some
    assert restore_draft_refs(draft, analysis, "diet_coaching_v3_act") is draft


def test_system_prompt_has_no_long_refs():
    system = build_messages(_load(TREND[0]), "diet_coaching_v4")[0]["content"]
    assert "ev-" not in system
    v3 = build_messages(_load(TREND[0]), "diet_coaching_v3_act")[0]["content"]
    example = lambda p: p.split("```json", 1)[1].split("```", 1)[0]  # noqa: E731
    assert example(v3).count("\n") == example(system).count("\n")  # 출력 형식(들여쓴 JSON)은 v3_act와 같다
