"""diet_coaching_v5·v5_1: v4와 입력·출력 형식이 같고 시스템 프롬프트만 줄였다 (docs/decisions/2026-12-10-coaching-v5-concise-prompt.md)."""

import json
import re
from pathlib import Path

import pytest

from baymax.agent.coaching import PROMPTS, build_context, build_messages, prompt_files, restore_draft_refs
from baymax.agent.coaching_v4 import alias_refs, ref_aliases

ROOT = Path(__file__).resolve().parents[2]
TREND = sorted((ROOT / "eval" / "eval_b" / "trend" / "scenarios").glob("*/analysis_act.json"))[:10]


def _fenced(text: str) -> str:
    return re.search(r"```json\n(.*?)```", text, re.S).group(1)


@pytest.mark.parametrize("path", TREND, ids=lambda p: p.parent.name)
def test_same_user_message_as_v4(path):
    analysis = json.loads(path.read_text(encoding="utf-8"))
    for v in ("diet_coaching_v5", "diet_coaching_v5_1"):
        assert build_messages(analysis, v)[1] == build_messages(analysis, "diet_coaching_v4")[1]


def test_restore_refs_applies_to_v5():
    analysis = json.loads(TREND[0].read_text(encoding="utf-8"))
    refs = list(ref_aliases(build_context(analysis, "diet_coaching_v3_act")))[:2]
    draft = {"summary": "s", "observations": [{"title": "t", "claim": "c", "evidence_refs": refs}],
             "recommendations": [], "chart_refs": []}
    aliased = alias_refs(draft, analysis)
    assert aliased["observations"][0]["evidence_refs"] != refs
    assert restore_draft_refs(aliased, analysis, "diet_coaching_v5") == draft
    assert restore_draft_refs(aliased, analysis, "diet_coaching_v5_1") == draft


def test_system_prompt_shorter_with_same_output_example():
    v4 = (PROMPTS / "diet_coaching_v4.md").read_text(encoding="utf-8")
    for v in ("diet_coaching_v5", "diet_coaching_v5_1"):
        text = (PROMPTS / f"{v}.md").read_text(encoding="utf-8")
        assert len(text) < len(v4)
        assert _fenced(text) == _fenced(v4)
        assert "ev-" not in text


def test_prompt_files_include_context_yaml():
    names = {p.name for p in prompt_files("diet_coaching_v5")}
    assert {"diet_coaching_v5.md", "diet_coaching_v3_act.context.yaml"} <= names
