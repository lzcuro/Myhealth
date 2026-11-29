"""추론 백엔드. 모델 카드의 `backend` 값으로 고른다.

엔진별 모듈은 선택 의존성이므로 load_backend가 필요할 때 불러온다.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from baymax.agent.backends.base import Backend, GenerationConfig, GenerationResult
from baymax.config import ROOT


def load_backend(card: dict[str, Any], **options: Any) -> Backend:
    """모델 카드로 백엔드를 연다. options는 엔진별 실행 설정(n_ctx, n_threads 등)이다."""
    backend = card["backend"]
    if backend == "llama_cpp":
        from baymax.agent.backends.llama_cpp import LlamaCppBackend

        weights = card.get("weights") or {}
        if not weights.get("path"):
            raise ValueError(f"model card {card['id']} has no weights.path")
        path = Path(weights["path"])
        return LlamaCppBackend(path if path.is_absolute() else ROOT / path, **options)
    if backend == "transformers_hf":
        from baymax.agent.backends.transformers_hf import TransformersBackend

        weights = card.get("weights") or {}
        if not weights.get("path"):
            raise ValueError(f"model card {card['id']} has no weights.path")
        path = Path(weights["path"])
        load = card.get("load") or {}
        return TransformersBackend(path if path.is_absolute() else ROOT / path,
                                   text_only=bool(load.get("text_only")), **options)
    raise ValueError(f"backend not implemented: {backend}")


__all__ = ["Backend", "GenerationConfig", "GenerationResult", "load_backend"]
