"""generate_diet_coaching의 입력 구성. 명세서 9.1.

주간 코칭 하나만 만든다. 사용자 질의별 응답은 아직 설계하지 않았다.
LLM에는 원시 식품 기록 대신 기간·기록 상태·점수·insights와 그들이 인용하는 evidence만 넘긴다.
타우린은 기준이 없어 코칭에 쓸 판정이 없으므로 넘기지 않는다.
숫자와 날짜는 evidence에만 둔다. 같은 값이 다른 블록에도 있으면 모델이 evidence가 아닌 쪽을 인용한다.
evidence는 그것을 쓰는 블록 옆에 {ref: [value, unit]}로 붙인다. 작은 모델은 먼 목록에서 ref를 잇는 데 약하다.
채팅 템플릿은 adapters/에서 입힌다. 여기서는 모델과 무관한 role/content 메시지만 만든다.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

PROMPTS = Path(__file__).resolve().parent / "prompts"
PROMPT_VERSION = "diet_coaching_v1"
WEEKLY_TASK = "이 기간의 주간 식단 코칭을 작성해줘."

MAX_INSIGHT_PRIORITY = 5  # MACRO_SHARE_AVAILABLE(9)은 ENERGY_SHARE_OUT_OF_REFERENCE와 같은 이야기라 뺀다
MAX_INSIGHTS = 5  # 카페인 초과일은 날마다 insight가 생긴다

_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
RECORD_REFS = ("ev-period-start", "ev-period-end", "ev-days-in-period", "ev-days-with-records", "ev-eligible-days",
               "ev-days-without-records", "ev-low-meal-coverage-days")


def _evidence(by_ref: dict[str, dict[str, Any]], refs: list[str]) -> dict[str, list[Any]]:
    """{ref: [값, 단위]}. 기여 식품은 {ref: [값, 단위, 날짜, 끼니, 식품명]}."""
    out = {}
    for r in refs:
        if r not in by_ref:
            continue
        e = by_ref[r]
        out[r] = [e["value"], e["unit"], e["date"], e["meal_type"], e["food"]] if "food" in e else [e["value"], e["unit"]]
    return out


def _categorical(value: Any) -> bool:
    if isinstance(value, bool):
        return True
    if isinstance(value, str):
        return not _ISO_DATE.fullmatch(value)
    if isinstance(value, list):
        return bool(value) and all(isinstance(v, str) and not _ISO_DATE.fullmatch(v) for v in value)
    return False


def _facts(facts: dict[str, Any]) -> dict[str, Any]:
    """숫자·날짜는 evidence로 넘기므로 범주 값만 남긴다. 설정 id도 문장에 쓸 일이 없어 뺀다."""
    return {k: v for k, v in facts.items() if not k.endswith("_id") and _categorical(v)}


def build_coaching_context(analysis: dict[str, Any]) -> dict[str, Any]:
    by_ref = {e["ref"]: e for e in analysis["evidence"]}
    context: dict[str, Any] = {
        "goal": analysis["goal"]["value"],
        "records": {"evidence": _evidence(by_ref, list(RECORD_REFS))},
    }

    score = analysis["diet_score"]
    components = score["components"]
    context["diet_score"] = {
        "status": score["status"],
        "band_ko": score["band_ko"],
        "evidence": _evidence(by_ref, ["ev-score", *[f"ev-score-{n}" for n, c in components.items() if c["status"] == "assessed"]]),
        "not_assessed": {n: c["reason"] for n, c in components.items() if c["status"] != "assessed"},
    }

    selected = [i for i in analysis["insights"] if i["priority"] <= MAX_INSIGHT_PRIORITY][:MAX_INSIGHTS]
    context["insights"] = [
        {"priority": i["priority"], "rule_id": i["rule_id"], "severity": i["severity"],
         **({"facts": f} if (f := _facts(i["facts"])) else {}), "evidence": _evidence(by_ref, i["evidence_refs"])}
        for i in selected
    ]

    if "stimulants" in analysis:
        caf = analysis["stimulants"]["caffeine"]
        context["caffeine"] = {"decision_status": caf["decision_status"],
                               "evidence": _evidence(by_ref, ["ev-caffeine-limit", "ev-caffeine-over-days-count",
                                                              "ev-caffeine-unknown-days"])}

    context["charts"] = list(analysis.get("charts", {}))
    return context


PROMPT_VERSIONS = ("diet_coaching_v1", "diet_coaching_v3", "diet_coaching_v3_trend", "diet_coaching_v3_act", "diet_coaching_v4",
                   "diet_coaching_v5", "diet_coaching_v5_1")
# 입력을 v4 짧은 id로 받는 버전. v5·v5_1은 v4와 입력이 같고 시스템 프롬프트만 줄였다
# (docs/decisions/2026-12-10-coaching-v5-concise-prompt.md).
SHORT_ID_VERSIONS = ("diet_coaching_v4", "diet_coaching_v5", "diet_coaching_v5_1")


def build_context(analysis: dict[str, Any], version: str = PROMPT_VERSION) -> dict[str, Any]:
    if version == "diet_coaching_v1":
        return build_coaching_context(analysis)
    if version == "diet_coaching_v3":
        from baymax.agent.coaching_v3 import build_coaching_context_v3

        return build_coaching_context_v3(analysis)
    if version == "diet_coaching_v3_trend":
        from baymax.agent.coaching_v3 import build_coaching_context_v3_trend

        return build_coaching_context_v3_trend(analysis)
    if version == "diet_coaching_v3_act":
        from baymax.agent.coaching_v3 import build_coaching_context_v3_act

        return build_coaching_context_v3_act(analysis)
    if version in SHORT_ID_VERSIONS:
        from baymax.agent.coaching_v4 import build_coaching_context_v4

        return build_coaching_context_v4(analysis)
    raise ValueError(f"unknown prompt version: {version}")


def prompt_files(version: str = PROMPT_VERSION) -> list[Path]:
    """프롬프트 버전을 이루는 파일. manifest 해시에 넣는다.

    v3_trend는 v3의 해석 문장(diet_coaching_v3.context.yaml)도 읽으므로 같이 넣는다.
    """
    files = sorted(PROMPTS.glob(f"{version}.*"))
    if version == "diet_coaching_v3_trend":
        files = sorted([*files, PROMPTS / "diet_coaching_v3.context.yaml"])
    if version == "diet_coaching_v3_act":  # v3·v3_trend의 해석 문장도 읽는다
        files = sorted([*files, PROMPTS / "diet_coaching_v3.context.yaml", PROMPTS / "diet_coaching_v3_trend.context.yaml"])
    if version in SHORT_ID_VERSIONS:  # 입력은 v3_act와 같은 해석 문장으로 만든다
        files = sorted([*files, *(PROMPTS / f"diet_coaching_{v}.context.yaml" for v in ("v3", "v3_trend", "v3_act"))])
    return files


def restore_draft_refs(draft: dict[str, Any], analysis: dict[str, Any], version: str) -> dict[str, Any]:
    """모델이 별칭 ref로 쓴 초안을 원래 ref로 되돌린다(v4·v5·v5_1). 다른 버전은 그대로 돌려준다. 파싱 직후, Grounding 전에 부른다."""
    if version not in SHORT_ID_VERSIONS:
        return draft
    from baymax.agent.coaching_v4 import restore_refs

    return restore_refs(draft, analysis)


def build_messages(analysis: dict[str, Any], version: str = PROMPT_VERSION) -> list[dict[str, str]]:
    ctx = build_context(analysis, version)
    # v3_trend인데 비교할 주가 없으면(trend 블록 없음) 시스템 프롬프트도 v3 그대로 쓴다. 입력이 v3와 같아진다.
    system_version = "diet_coaching_v3" if version == "diet_coaching_v3_trend" and "trend" not in ctx else version
    system = (PROMPTS / f"{system_version}.md").read_text(encoding="utf-8")
    context = json.dumps(ctx, ensure_ascii=False, separators=(",", ":"))
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": f"{WEEKLY_TASK}\n\n분석 요약:\n{context}"},
    ]
