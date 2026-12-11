"""추론 백엔드의 공통 인터페이스.

실험 코드는 이 인터페이스만 쓴다. 백엔드는 템플릿을 입힌 프롬프트 문자열을 받아 텍스트를 돌려준다.
템플릿은 agent/adapters/가 입히고, 백엔드는 BOS를 직접 붙이는지(adds_bos)만 알려 준다.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class GenerationConfig:
    max_tokens: int = 1024
    temperature: float = 0.0
    top_p: float = 1.0
    top_k: int = 0
    seed: int = 0
    stop: tuple[str, ...] = ()
    # "json"이면 문법 제약으로 JSON 값만 생성한다. 필드 구조까지 강제하지는 않는다.
    constrain: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class GenerationResult:
    text: str
    prompt_tokens: int
    completion_tokens: int
    latency_s: float
    finish_reason: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class Backend(ABC):
    name: str
    adds_bos: bool

    @abstractmethod
    def generate(self, prompt: str, config: GenerationConfig) -> GenerationResult:
        """템플릿이 적용된 prompt 문자열에서 이어서 생성한다."""

    def describe(self) -> dict[str, Any]:
        """manifest에 남길 백엔드 설정."""
        return {"backend": self.name}

    def close(self) -> None:
        pass

    def __enter__(self) -> Backend:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()
