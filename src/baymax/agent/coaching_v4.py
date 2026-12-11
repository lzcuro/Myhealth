"""diet_coaching_v4: v3_act 입력의 evidence ref를 짧은 별칭으로 바꿔 입력 토큰을 줄인다.
결정: docs/decisions/2026-12-09-coaching-v4-short-refs.md

입력 내용(판정 문장, 값, 범위 설명, 추천 재료)과 출력 형식은 v3_act와 같다. 바뀌는 것은 다음이다.
  - ref 이름 → 별칭. `ev-trend-*`는 t1, t2…, `ev-food-*`는 f1, f2…, 나머지는 e1, e2…
    Gemma 토크나이저에서 ref 하나가 평균 10토큰을 넘었고, 별칭은 2~3토큰이다. 종류 글자(t, f, e)는 남긴다.
    시스템 프롬프트 규칙(첫 관찰은 주간 비교 근거, 기록 식품 근거)이 종류로 ref를 가리키기 때문이다.
  - 시스템 프롬프트(diet_coaching_v4.md)는 ref 설명을 별칭으로 고치고, 별칭을 문장에 쓰지 말라는 규칙을 더했다.
    출력을 한 줄 JSON으로 받는 안은 버렸다. Gemma 4 E4B가 관찰 배열 뒤에서 객체를 닫아 추천이 빠졌다(결정 문서).
별칭은 입력에 처음 나온 순서로 매긴다. 같은 analysis면 언제 만들어도 같은 별칭이므로 따로 저장하지 않는다.
모델 출력의 별칭은 파싱 직후 restore_refs로 원래 ref로 되돌린다. Grounding, 평가 검사, 화면은 원래 ref만 본다.
"""

from __future__ import annotations

import re
from typing import Any

from baymax.agent.coaching_v3 import build_coaching_context_v3_act

PROMPT_VERSION = "diet_coaching_v4"
REF_FIELDS = ("evidence_refs", "reason_evidence_refs")
_KINDS = (("ev-trend-", "t"), ("ev-food-", "f"))
_REF_IN_TEXT = re.compile(r"ev-[A-Za-z0-9_\-]*[A-Za-z0-9_]")
_FOOD_PATTERN = "ev-food-*"


def _kind(ref: str) -> str:
    return next((letter for prefix, letter in _KINDS if ref.startswith(prefix)), "e")


def _collect(obj: Any, order: list[str]) -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k.startswith("ev-") and k not in order:
                order.append(k)
            _collect(v, order)
    elif isinstance(obj, list):
        for v in obj:
            _collect(v, order)


def ref_aliases(context: dict[str, Any]) -> dict[str, str]:
    """{원래 ref: 별칭}. context(v3_act 입력)에서 evidence 키로 나온 순서대로 종류별 번호를 붙인다."""
    order: list[str] = []
    _collect(context, order)
    counts: dict[str, int] = {}
    out = {}
    for ref in order:
        k = _kind(ref)
        counts[k] = counts.get(k, 0) + 1
        out[ref] = f"{k}{counts[k]}"
    return out


def _rename(obj: Any, aliases: dict[str, str]) -> Any:
    if isinstance(obj, dict):
        return {aliases.get(k, k): _rename(v, aliases) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_rename(v, aliases) for v in obj]
    if isinstance(obj, str) and "ev-" in obj:
        # 해석 문장 안의 ref 언급(예: "(ev-days-without-records)", "ev-food-* 는")도 별칭으로 맞춘다
        text = obj.replace(_FOOD_PATTERN, "f*")
        return _REF_IN_TEXT.sub(lambda m: aliases.get(m.group(0), m.group(0)), text)
    return obj


def build_coaching_context_v4(analysis: dict[str, Any]) -> dict[str, Any]:
    context = build_coaching_context_v3_act(analysis)
    return _rename(context, ref_aliases(context))


def alias_to_ref(analysis: dict[str, Any]) -> dict[str, str]:
    """{별칭: 원래 ref}. 모델이 받은 입력과 같은 방법으로 다시 만든다."""
    return {a: r for r, a in ref_aliases(build_coaching_context_v3_act(analysis)).items()}


def _map_refs(draft: dict[str, Any], table: dict[str, str]) -> dict[str, Any]:
    out = dict(draft)
    for section in ("observations", "recommendations"):
        items = draft.get(section)
        if not isinstance(items, list):
            continue
        new_items = []
        for item in items:
            if isinstance(item, dict):
                item = dict(item)
                for f in REF_FIELDS:
                    if isinstance(item.get(f), list):
                        item[f] = [table.get(r, r) if isinstance(r, str) else r for r in item[f]]
            new_items.append(item)
        out[section] = new_items
    return out


def restore_refs(draft: dict[str, Any], analysis: dict[str, Any]) -> dict[str, Any]:
    """모델 출력의 별칭을 원래 ref로 바꾼다. 모르는 값은 그대로 둔다(평가의 '없는 ref' 검사가 잡는다)."""
    return _map_refs(draft, alias_to_ref(analysis))


def alias_refs(draft: dict[str, Any], analysis: dict[str, Any]) -> dict[str, Any]:
    """restore_refs의 반대. judge에게 모델이 받은 입력(별칭)과 같은 이름으로 출력을 보여 줄 때 쓴다."""
    return _map_refs(draft, ref_aliases(build_coaching_context_v3_act(analysis)))
