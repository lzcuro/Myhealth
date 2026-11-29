"""Kanana 1.5 채팅 템플릿 (Llama 3.1 형식).

kakaocorp/kanana-1.5-2.1b-instruct-2505의 tokenizer_config.json chat_template(v3-llama3.1, 2025-05-22판)을
system·user·assistant 텍스트 메시지에 대해 렌더링한 결과와 같은 문자열을 만든다. 도구 호출 턴은 다루지 않는다.
공식 템플릿은 메시지 앞에 내용이 빈 system 블록을 항상 넣고, 사용자 system 메시지는 그 뒤에 따로 붙인다. 내용은 그대로 둔다.

  <|begin_of_text|><|start_header_id|>system<|end_header_id|>\n\n\n<|eot_id|>
  <|start_header_id|>system<|end_header_id|>\n\n{system}<|eot_id|><|start_header_id|>user<|end_header_id|>\n\n{user}<|eot_id|>
  <|start_header_id|>assistant<|end_header_id|>\n\n

추론 모드가 없다.
"""

from __future__ import annotations

import re

from baymax.agent.adapters.base import ChatAdapter

_ROLES = {"system", "user", "assistant"}
_CONTROL = re.compile(r"<\|(?:begin_of_text|eot_id|eom_id|start_header_id|end_header_id|end_of_text)\|>")


class KananaAdapter(ChatAdapter):
    name = "kanana"
    bos = "<|begin_of_text|>"
    stop = ("<|eot_id|>", "<|start_header_id|>")

    def render(self, messages: list[dict[str, str]], *, add_bos: bool, thinking: bool = False) -> str:
        if thinking:
            raise ValueError("Kanana 1.5에는 추론 모드가 없다")
        parts = [self.bos] if add_bos else []
        parts.append("<|start_header_id|>system<|end_header_id|>\n\n\n<|eot_id|>")
        for m in messages:
            if m["role"] not in _ROLES:
                raise ValueError(f"unsupported role: {m['role']}")
            parts.append(f"<|start_header_id|>{m['role']}<|end_header_id|>\n\n{m['content']}<|eot_id|>")
        parts.append("<|start_header_id|>assistant<|end_header_id|>\n\n")
        return "".join(parts)

    def clean_output(self, text: str) -> str:
        return _CONTROL.sub("", text).strip()
