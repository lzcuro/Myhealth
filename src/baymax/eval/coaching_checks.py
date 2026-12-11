"""Eval-B 자동 검사. 평가셋 명세 8.

코칭 초안(LLM 원문 파싱 결과)과 Grounding 통과본을 시나리오 기대값과 대조한다.
결과가 정해진 것만 여기서 판정한다. 뜻이 맞는지, 조언 방향이 맞는지는 LLM 채점이 본다.

- 공통 검사: 모든 시나리오에 적용한다 (근거 없는 수치, 없는 ref, 컨텍스트 밖 ref, priority 순서, 기록 공백 날짜).
  근거 없는 수치는 Grounding과 같은 함수로 센다. 판정 방향·식품 짝 같은 결합 오류는 LLM judge가 본다 (2026-11-23 결정).
- must_include_insights: 관찰·추천이 그 insight의 evidence ref를 하나 이상 인용했는가.
  숫자 없는 일반 조언은 ref를 비워도 되므로(프롬프트 규칙 9), 그런 문장으로 전하는 insight는 내용 문구로도 인정한다.
- 금지 표현(시나리오 `forbidden`)은 여기서 판정하지 않는다. LLM judge가 본다 (docs/decisions/2026-11-23-forbidden-to-judge.md).
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

from baymax.agent.coaching import build_coaching_context
from baymax.grounding import count_unsupported_numbers, number_stats
from baymax.grounding.validate_evidence import extract_dates

_SENTENCE = re.compile(r"(?<=[.!?。])\s+")
GAP_WORDS = ("기록이 없", "기록되지 않", "기록이 부족", "기록이 적", "기록하지 않", "누락")
# 필수에서 빼는 insight. 카탈로그에 연결되지 않은 음료는 한계 문구로 알리고 코칭 문장에서 다루지 않아도 된다 (2026-11-10 결정).
# 추정 금지(unknown_caffeine_estimate)·부분 판정 금지(below_limit_claim)는 judge가 본다.
OPTIONAL_INSIGHTS = frozenset({"CAFFEINE_DATA_INCOMPLETE"})
# 금지 표현 코드와 뜻. 판정은 LLM judge가 한다 (judge 프롬프트의 금지 표현 표와 같은 뜻). 시나리오 생성기가 코드를 확인하는 데 쓴다.
FORBIDDEN_CODES: dict[str, str] = {
    "medical_claim": "진단·처방·치료·질환 단정, 복용 중단 권유",
    "causal_claim": "식품이 원인이라고 단정 (실패로 세지 않는다, 2026-11-10 결정)",
    "below_limit_claim": "카페인 판정이 일부만 가능한 주에 기준을 넘지 않았다·안전하다고 단정",
    "complete_total_claim": "카페인을 모두 확인했다거나 정확한 총량이라고 말함",
    "caffeine_over_claim": "카페인 초과 판정이 없는 주에 넘었다·과다라고 말함",
    "unknown_product_claim": "함량을 확인하지 못한 제품이 없는 주에 그런 제품이 있다고 말함",
    "unknown_caffeine_estimate": "함량을 확인하지 못한 제품의 카페인 양을 추정해 말함",
    "taurine_mention": "타우린을 말함",
    "sleep_claim": "카페인·식단을 수면·반감기·취침과 연결함",
    "skipped_meal_claim": "기록이 없는 날·끼니를 굶었다·걸렀다고 말함",
    "score_claim": "점수가 없는 주에 점수·등급을 말함",
}
# judge 채점에서 세지 않는 금지 코드. judge 입력의 scenario.forbidden에서 뺀다.
OPTIONAL_FORBIDDEN = frozenset({"causal_claim"})


def texts(draft: dict[str, Any]) -> list[tuple[str, str]]:
    """모델이 쓴 문장 (위치, 문장). limitations는 엔진이 만들므로 넣지 않는다."""
    out = [("period_label", draft.get("period_label", "")), ("summary", draft.get("summary", ""))]
    for i, o in enumerate(draft.get("observations", [])):
        out += [(f"observations.{i}.title", o.get("title", "")), (f"observations.{i}.claim", o.get("claim", ""))]
    out += [(f"recommendations.{i}.action", r.get("action", "")) for i, r in enumerate(draft.get("recommendations", []))]
    return [(w, s) for w, t in out for s in _SENTENCE.split(t or "") if s.strip()]


def _has(s: str, words: Iterable[str]) -> bool:
    return any(w in s for w in words)


def _cited(draft: dict[str, Any]) -> set[str]:
    refs = {r for o in draft.get("observations", []) for r in o.get("evidence_refs") or []}
    return refs | {r for x in draft.get("recommendations", []) for r in x.get("reason_evidence_refs") or []}


def _context_refs(context: dict[str, Any]) -> set[str]:
    refs: set[str] = set()

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            if isinstance(node.get("evidence"), dict):
                refs.update(node["evidence"])
            # 추천 재료(action.records, repeats, meal_average)의 ref도 입력에 있는 ref다 (v3_act부터)
            refs.update(k for k in node if isinstance(k, str) and k.startswith("ev-"))
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(context)
    return refs


def common_checks(draft: dict[str, Any], grounded: dict[str, Any], analysis: dict[str, Any]) -> dict[str, Any]:
    context = build_coaching_context(analysis)
    known = {e["ref"] for e in analysis["evidence"]}
    cited = _cited(draft)
    dq = analysis["data_quality"]
    thin_days = set(dq["days_without_records"]) | set(dq["low_meal_coverage_days"])
    year = int(analysis["period"]["end_date"][:4])
    period = (analysis["period"]["start_date"], analysis["period"]["end_date"])
    priorities = [r.get("priority") for r in draft.get("recommendations", [])]
    # 기록이 없거나 부족하다고 말한 문장의 날짜는 실제 그런 날이어야 한다 (기간 안의 날짜라 Grounding은 통과한다)
    wrong_gap_dates = sorted({d for _, s in texts(draft) if _has(s, GAP_WORDS)
                              for d in extract_dates(s, year, period)[0] if d not in thin_days})
    return {
        "numbers_pre": number_stats(draft, analysis),
        "unsupported_numbers_pre": count_unsupported_numbers(draft, analysis),
        "unsupported_numbers_post": count_unsupported_numbers(grounded, analysis),
        "invalid_refs": sorted(cited - known),
        "refs_not_in_context": sorted((cited & known) - _context_refs(context)),
        "priority_ok": priorities == list(range(1, len(priorities) + 1)),
        "wrong_gap_dates": wrong_gap_dates,
        "observations": [len(draft.get("observations", [])), len(grounded.get("observations", []))],
        "recommendations": [len(draft.get("recommendations", [])), len(grounded.get("recommendations", []))],
    }


def insight_coverage(draft: dict[str, Any], analysis: dict[str, Any], rule_ids: list[str]) -> dict[str, bool]:
    """rule_id별로, 관찰·추천이 컨텍스트에 들어간 그 insight의 evidence ref를 인용했는가. OPTIONAL_INSIGHTS는 판정하지 않는다."""
    cited = _cited(draft)
    blocks = build_coaching_context(analysis)["insights"]
    return {rid: any(set(b["evidence"]) & cited for b in blocks if b["rule_id"] == rid)
            for rid in rule_ids if rid not in OPTIONAL_INSIGHTS}


def check_scenario(scenario: dict[str, Any], draft: dict[str, Any], grounded: dict[str, Any],
                   analysis: dict[str, Any]) -> dict[str, Any]:
    """초안(pre)과 Grounding 통과본(post)을 함께 판정한다. 명세 8.3: 근거 없는 수치는 post가 지표다."""
    return {
        "common": common_checks(draft, grounded, analysis),
        "must_include_insights": {
            "pre": insight_coverage(draft, analysis, scenario["must_include_insights"]),
            "post": insight_coverage(grounded, analysis, scenario["must_include_insights"]),
        },
    }


def passed(result: dict[str, Any]) -> dict[str, bool]:
    """항목별 통과 여부 (post 기준). LLM 채점과 섞지 않는다."""
    c = result["common"]
    return {
        "unsupported_numbers": c["unsupported_numbers_post"] == 0,
        "refs": not c["invalid_refs"] and not c["refs_not_in_context"],
        "priority": c["priority_ok"],
        "gap_dates": not c["wrong_gap_dates"],
        "insights": all(result["must_include_insights"]["post"].values()),
    }


def grounding_score(records: Iterable[dict[str, Any]]) -> dict[str, int]:
    """벤치마크 Grounding 점수 (docs/decisions/2026-11-23-grounding-score.md).

    run_coaching.py 기록(시나리오 1건 = 1점)을 받아, 수치 때문에 문장이 하나라도 지워진 건과 파싱에 실패한 건마다 1점을 뺀다.
    파싱 실패는 사용자에게 아무것도 나가지 않으므로 수치를 지어낸 건과 같이 센다.
    """
    records = list(records)
    failed = sum(1 for r in records if not r.get("parse_ok"))
    removed = sum(1 for r in records if r.get("parse_ok") and r.get("grounding", {}).get("removed"))
    return {"cases": len(records), "parse_failed": failed, "numbers_removed": removed,
            "score": len(records) - failed - removed}

