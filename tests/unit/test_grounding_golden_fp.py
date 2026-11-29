"""GPT-5.5 골든 출력에서 찾은 Grounding·검사기 오탐 (2026-11-19 결정).

2026-11-23부터 Grounding은 수치만 본다 (docs/decisions/2026-11-23-grounding-numbers-only.md).
그때 지워지던 골든 문장 19개 가운데 대표 문장이 계속 남는지 본다. 금지 표현 검사기의 오탐 수정은
금지 표현을 judge로 넘기면서(docs/decisions/2026-11-23-forbidden-to-judge.md) 없어졌다.
"""

import json
from pathlib import Path

import pytest

from baymax.grounding import validate_evidence

DRAFTS = Path(__file__).resolve().parents[2] / "eval" / "eval_b" / "drafts"


def _analysis(name):
    return json.loads((DRAFTS / name / "analysis.json").read_text(encoding="utf-8"))


def _draft(claim=None, action=None, refs=()):
    d = {"period_label": "", "summary": "요약.", "observations": [], "recommendations": [], "limitations": [], "chart_refs": []}
    if claim:
        d["observations"] = [{"title": "관찰", "claim": claim, "evidence_refs": list(refs)}]
    if action:
        d["recommendations"] = [{"priority": 1, "action": action, "reason_evidence_refs": list(refs)}]
    return d


def _removed(analysis, d):
    return [x["reason"] for x in validate_evidence(d, analysis)[1].removed]


@pytest.mark.parametrize("name,claim,action", [
    ("quiet_salad_poke", "카페인은 참조 기준 400.0mg/day를 넘은 날이 0일로 판정됐습니다.", None),
    ("quiet_salad_poke", "카페인은 참조 기준 400.0 mg/day를 넘은 날이 0 days로 판정됐습니다.", None),
    ("real_low_carb_diet", "포화지방 비율은 기간 전체 총열량 대비 19.4%로 참조 기준 10%보다 높았고, "
                           "2026-10-22 점심과 2026-10-26 저녁의 차돌박이 구이 1인분이 각각 27.0g으로 크게 기여한 기록에 포함됐어요.", None),
    ("real_low_carb_diet", None, "2026-10-22 점심과 2026-10-26 저녁에 기록된 차돌박이 구이 1인분이 포화지방 합계에 크게 기여했으니, "
                                 "다음에는 기름이 적은 부위로 바꾸거나 채소 반찬을 먼저 곁들여 양을 조절해보세요."),
    ("record_middle_gap", None, "기록이 없었던 2026-10-24 같은 날은 먹은 직후가 어렵다면 하루 끝에 주요 끼니만 간단히 남기는 방식으로 이어가보세요."),
])
def test_golden_sentences_kept(name, claim, action):
    assert _removed(_analysis(name), _draft(claim, action)) == []
