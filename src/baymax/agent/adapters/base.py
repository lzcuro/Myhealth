"""채팅 템플릿 어댑터의 공통 인터페이스.

프롬프트(agent/prompts/)와 메시지(agent/coaching.py)는 모델과 무관하게 role/content로 만든다.
모델마다 다른 것은 여기서만 다룬다: 턴 구분 토큰, system 역할 처리, 생성 종료 문자열, 출력에 섞이는 제어 블록.
"""

from __future__ import annotations

from abc import ABC, abstractmethod


class ChatAdapter(ABC):
    name: str
    bos: str
    # 백엔드가 생성을 멈출 문자열. EOS 토큰은 백엔드가 따로 처리한다.
    stop: tuple[str, ...] = ()

    @abstractmethod
    def render(self, messages: list[dict[str, str]], *, add_bos: bool, thinking: bool = False) -> str:
        """role/content 메시지를 생성 프롬프트 문자열로 만든다. 마지막은 모델 턴의 시작이다.

        add_bos: 백엔드 토크나이저가 BOS를 붙이면 False로 둔다. 두 번 붙으면 품질이 떨어진다.
        """

    def clean_output(self, text: str) -> str:
        """생성 텍스트에서 템플릿 제어 토큰·사고 블록을 걷어 낸다."""
        return text.strip()
