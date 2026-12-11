"""EXAONE 4.0 채팅 템플릿.

LGAI-EXAONE/EXAONE-4.0-1.2B-GGUF의 chat_template.jinja(2025-08-01판)를 system·user·assistant 텍스트 메시지에 대해
렌더링한 결과와 같은 문자열을 만든다. 도구 호출 턴은 다루지 않는다. 공식 템플릿처럼 메시지 내용은 그대로 둔다.

  [|system|]\n{system}[|endofturn|]\n[|user|]\n{user}[|endofturn|]\n[|assistant|]\n<think>\n\n</think>\n\n

thinking=False는 공식 템플릿의 기본(비추론 모드)과 같다. thinking=True이면 "<think>\n"까지만 넣는다(enable_thinking=True). BOS가 없다.
"""

from __future__ import annotations

import re

from baymax.agent.adapters.base import ChatAdapter

_ROLES = {"system", "user", "assistant"}
_THOUGHT = re.compile(r"^.*?</think>", re.DOTALL)
_CONTROL = re.compile(r"\[\|(?:system|user|assistant|tool|endofturn)\|\]|<think>|</think>")


class ExaoneAdapter(ChatAdapter):
    name = "exaone"
    bos = ""
    stop = ("[|endofturn|]", "[|user|]")

    def render(self, messages: list[dict[str, str]], *, add_bos: bool, thinking: bool = False) -> str:
        parts = []
        for m in messages:
            if m["role"] not in _ROLES:
                raise ValueError(f"unsupported role: {m['role']}")
            parts.append(f"[|{m['role']}|]\n{m['content']}[|endofturn|]\n")
        parts.append("[|assistant|]\n<think>\n" + ("" if thinking else "\n</think>\n\n"))
        return "".join(parts)

    def clean_output(self, text: str) -> str:
        if "</think>" in text:
            text = _THOUGHT.sub("", text)
        return _CONTROL.sub("", text).strip()
