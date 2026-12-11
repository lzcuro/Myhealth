"""Gemma 4 채팅 템플릿.

google/gemma-4-E4B-it의 chat_template.jinja(2026-07-09판)를 system·user·assistant 텍스트 메시지에 대해
렌더링한 결과와 같은 문자열을 만든다. 도구 호출·이미지·오디오 턴은 다루지 않는다.

  <bos><|turn>system\n{system}<turn|>\n<|turn>user\n{user}<turn|>\n<|turn>model\n

thinking=True이면 공식 템플릿처럼 system 턴 맨 앞에 <|think|>\n을 넣는다.
모델 출력에 <|channel>thought ... <channel|> 사고 블록이 붙을 수 있어 clean_output에서 지운다.
"""

from __future__ import annotations

import re

from baymax.agent.adapters.base import ChatAdapter

_ROLE = {"system": "system", "user": "user", "assistant": "model"}
_THOUGHT = re.compile(r"<\|channel>.*?(?:<channel\|>|$)", re.DOTALL)
_CONTROL = re.compile(r"<\|turn>|<turn\|>|<eos>|<bos>")


class GemmaAdapter(ChatAdapter):
    name = "gemma"
    bos = "<bos>"
    stop = ("<turn|>", "<|turn>")

    def render(self, messages: list[dict[str, str]], *, add_bos: bool, thinking: bool = False) -> str:
        parts = [self.bos] if add_bos else []
        if thinking:
            if messages and messages[0]["role"] == "system":
                messages = [{"role": "system", "content": "<|think|>\n" + messages[0]["content"]}, *messages[1:]]
            else:
                messages = [{"role": "system", "content": "<|think|>\n"}, *messages]
        for m in messages:
            role = _ROLE.get(m["role"])
            if role is None:
                raise ValueError(f"unsupported role: {m['role']}")
            parts.append(f"<|turn>{role}\n{m['content'].strip()}<turn|>\n")
        parts.append("<|turn>model\n")
        return "".join(parts)

    def clean_output(self, text: str) -> str:
        return _CONTROL.sub("", _THOUGHT.sub("", text)).strip()
