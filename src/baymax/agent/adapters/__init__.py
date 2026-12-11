"""모델 계열별 채팅 템플릿. 모델 카드의 `adapter` 값으로 고른다."""

from baymax.agent.adapters.base import ChatAdapter
from baymax.agent.adapters.exaone import ExaoneAdapter
from baymax.agent.adapters.gemma import GemmaAdapter
from baymax.agent.adapters.hyperclovax import HyperClovaXAdapter
from baymax.agent.adapters.kanana import KananaAdapter
from baymax.agent.adapters.qwen import QwenAdapter

ADAPTERS: dict[str, type[ChatAdapter]] = {
    "gemma": GemmaAdapter, "qwen": QwenAdapter, "exaone": ExaoneAdapter,
    "hyperclovax": HyperClovaXAdapter, "kanana": KananaAdapter,
}


def get_adapter(name: str) -> ChatAdapter:
    try:
        return ADAPTERS[name]()
    except KeyError:
        raise ValueError(f"unknown adapter: {name} (available: {sorted(ADAPTERS)})") from None


__all__ = ["ADAPTERS", "ChatAdapter", "ExaoneAdapter", "GemmaAdapter", "HyperClovaXAdapter", "KananaAdapter",
           "QwenAdapter", "get_adapter"]
