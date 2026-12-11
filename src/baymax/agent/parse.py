"""모델 출력 텍스트에서 JSON 객체 하나를 꺼내 계약을 확인한다."""

from __future__ import annotations

import json
from typing import Any

DRAFT_KEYS = ("period_label", "summary", "observations", "recommendations", "chart_refs")


class ParseError(ValueError):
    pass


def extract_json_object(text: str) -> dict[str, Any]:
    """첫 번째 균형 잡힌 {...}를 파싱한다. 코드 펜스나 앞뒤 설명이 붙어도 된다."""
    start = text.find("{")
    while start != -1:
        depth, in_str, escape = 0, False, False
        for i in range(start, len(text)):
            ch = text[i]
            if in_str:
                if escape:
                    escape = False
                elif ch == "\\":
                    escape = True
                elif ch == '"':
                    in_str = False
                continue
            if ch == '"':
                in_str = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    try:
                        obj = json.loads(text[start:i + 1])
                    except json.JSONDecodeError:
                        break
                    if isinstance(obj, dict):
                        return obj
                    break
        start = text.find("{", start + 1)
    raise ParseError("no JSON object")


def parse_coaching_draft(text: str) -> dict[str, Any]:
    draft = extract_json_object(text)
    missing = [k for k in DRAFT_KEYS if k not in draft]
    if missing:
        raise ParseError(f"missing keys: {missing}")
    return draft
