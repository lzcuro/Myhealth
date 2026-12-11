"""Qwen3.5 채팅 템플릿 (ChatML).

Qwen/Qwen3.5-4B의 chat_template.jinja(2026-03-02판)를 system·user·assistant 텍스트 메시지에 대해 렌더링한 결과와 같은 문자열을 만든다.
도구 호출·이미지 턴은 다루지 않는다. 공식 템플릿처럼 메시지 내용의 앞뒤 공백을 지운다.

  <|im_start|>system\n{system}<|im_end|>\n<|im_start|>user\n{user}<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n

thinking=False는 공식 템플릿의 enable_thinking=False와 같다(빈 사고 블록을 미리 넣는다). thinking=True이면 "<think>\n"까지만 넣는다.
BOS가 없다. 출력에 사고 블록이 붙으면 clean_output에서 지운다.
"""

from __future__ import annotations

import re

from baymax.agent.adapters.base import ChatAdapter

_ROLES = {"system", "user", "assistant"}
_THOUGHT = re.compile(r"^.*?</think>", re.DOTALL)  # 사고 블록 (thinking=True면 여는 태그는 프롬프트에 있다)
_CONTROL = re.compile(r"<\|im_start\|>|<\|im_end\|>|<\|endoftext\|>|<think>|</think>")


class QwenAdapter(ChatAdapter):
    name = "qwen"
    bos = ""
    stop = ("<|im_end|>", "<|im_start|>")

    def render(self, messages: list[dict[str, str]], *, add_bos: bool, thinking: bool = False) -> str:
        parts = []
        for m in messages:
            if m["role"] not in _ROLES:
                raise ValueError(f"unsupported role: {m['role']}")
            parts.append(f"<|im_start|>{m['role']}\n{m['content'].strip()}<|im_end|>\n")
        parts.append("<|im_start|>assistant\n<think>\n" + ("" if thinking else "\n</think>\n\n"))
        return "".join(parts)

    def clean_output(self, text: str) -> str:
        if "</think>" in text:
            text = _THOUGHT.sub("", text)
        return _CONTROL.sub("", text).strip()
