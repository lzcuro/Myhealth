"""HyperCLOVA X SEED Text Instruct 채팅 템플릿 (ChatML).

naver-ellm/HyperCLOVAX-SEED-Text-Instruct-1.5B-GGUF(2026-02-06판)의 GGUF 메타데이터 tokenizer.chat_template을
system·user·assistant 텍스트 메시지에 대해 렌더링한 결과와 같은 문자열을 만든다. 원본 저장소(naver-hyperclovax)는 로그인이 필요해
GGUF에 든 템플릿을 기준으로 삼았다. 내용은 그대로 두고, BOS는 넣지 않는다.

  <|im_start|>system\n{system}<|im_end|>\n<|im_start|>user\n{user}<|im_end|>\n<|im_start|>assistant\n

추론 모드가 없다. 생성 종료는 <|im_end|>와 HyperCLOVA X의 턴 종료 토큰(<|endofturn|>, <|stop|>)으로 본다.
"""

from __future__ import annotations

import re

from baymax.agent.adapters.base import ChatAdapter

_ROLES = {"system", "user", "assistant"}
_CONTROL = re.compile(r"<\|im_start\|>|<\|im_end\|>|<\|endofturn\|>|<\|stop\|>|<\|endoftext\|>")


class HyperClovaXAdapter(ChatAdapter):
    name = "hyperclovax"
    bos = ""
    stop = ("<|im_end|>", "<|endofturn|>", "<|stop|>", "<|im_start|>")

    def render(self, messages: list[dict[str, str]], *, add_bos: bool, thinking: bool = False) -> str:
        if thinking:
            raise ValueError("HyperCLOVA X SEED Text Instruct에는 추론 모드가 없다")
        parts = []
        for m in messages:
            if m["role"] not in _ROLES:
                raise ValueError(f"unsupported role: {m['role']}")
            parts.append(f"<|im_start|>{m['role']}\n{m['content']}<|im_end|>\n")
        parts.append("<|im_start|>assistant\n")
        return "".join(parts)

    def clean_output(self, text: str) -> str:
        return _CONTROL.sub("", text).strip()
