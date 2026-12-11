"""llama.cpp 백엔드 (llama-cpp-python). PC에서 GGUF 양자화 모델을 돌린다.

설치: pip install -e ".[llm]"
CUDA 컴파일러 없이 설치하면 CPU로 돈다. GPU 빌드 방법은 README의 "코칭 초안 생성"에 있고, 실행 때 n_gpu_layers=-1을 준다.
"""

from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any

from baymax.agent.backends.base import Backend, GenerationConfig, GenerationResult


class LlamaCppBackend(Backend):
    name = "llama_cpp"
    adds_bos = True  # create_completion이 프롬프트 토큰화 때 BOS를 붙인다.

    def __init__(self, model_path: str | Path, *, n_ctx: int = 8192, n_threads: int | None = None,
                 n_gpu_layers: int = 0, seed: int = 0, verbose: bool = False) -> None:
        from llama_cpp import Llama  # 선택 의존성이라 여기서 불러온다.

        self.model_path = Path(model_path)
        if not self.model_path.is_file():
            raise FileNotFoundError(self.model_path)
        self.n_ctx = n_ctx
        self.n_threads = n_threads or min(32, os.cpu_count() or 8)
        self.n_gpu_layers = n_gpu_layers
        self._llm = Llama(model_path=str(self.model_path), n_ctx=n_ctx, n_threads=self.n_threads,
                          n_gpu_layers=n_gpu_layers, seed=seed, verbose=verbose)
        self._grammars: dict[str, Any] = {}

    def _grammar(self, constrain: str | None) -> Any:
        if constrain is None:
            return None
        if constrain != "json":
            raise ValueError(f"unsupported constrain: {constrain}")
        if constrain not in self._grammars:
            from llama_cpp.llama_grammar import JSON_GBNF, LlamaGrammar

            self._grammars[constrain] = LlamaGrammar.from_string(JSON_GBNF, verbose=False)
        return self._grammars[constrain]

    def generate(self, prompt: str, config: GenerationConfig) -> GenerationResult:
        grammar = self._grammar(config.constrain)
        kwargs: dict[str, Any] = {}
        lazy = None
        if grammar is not None and config.temperature == 0.0:
            # greedy에서는 1순위 토큰만 먼저 문법에 대 보고, 거절될 때만 전체 어휘를 거른다.
            # 결과는 문법을 샘플러 체인에 넣은 것(grammar=)과 같고, 어휘 26만 개를 매 토큰 거르지 않아 빠르다.
            from llama_cpp import LogitsProcessorList

            lazy = _LazyGrammar(self._llm, grammar)
            kwargs["logits_processor"] = LogitsProcessorList([lazy])
        elif grammar is not None:
            kwargs["grammar"] = grammar
        t0 = time.perf_counter()
        try:
            out = self._llm.create_completion(
                prompt,
                max_tokens=config.max_tokens,
                temperature=config.temperature,
                top_p=config.top_p,
                top_k=config.top_k,
                seed=config.seed,
                stop=list(config.stop) or None,
                **kwargs,
            )
        finally:
            if lazy is not None:
                lazy.close()
        latency = time.perf_counter() - t0
        usage = out.get("usage", {})
        choice = out["choices"][0]
        return GenerationResult(text=choice["text"], prompt_tokens=usage.get("prompt_tokens", 0),
                                completion_tokens=usage.get("completion_tokens", 0), latency_s=round(latency, 3),
                                finish_reason=choice.get("finish_reason"))

    def describe(self) -> dict[str, Any]:
        import llama_cpp

        return {"backend": self.name, "llama_cpp_python": llama_cpp.__version__, "model_path": str(self.model_path),
                "n_ctx": self.n_ctx, "n_threads": self.n_threads, "n_gpu_layers": self.n_gpu_layers}

    def close(self) -> None:
        llm, self._llm = getattr(self, "_llm", None), None
        if llm is not None:
            llm.close()


class _LazyGrammar:
    """temperature 0 전용 문법 제약 logits processor.

    매 단계 1순위 토큰이 문법에 맞는지 한 칸짜리 후보로 먼저 확인한다. 맞으면 그 토큰만 남기고,
    아니면 그때만 전체 어휘에 문법을 적용해 허용된 토큰 중 1순위를 남긴다. 고른 토큰 하나만 남기므로
    뒤에 오는 샘플러(penalty, greedy)와 상관없이 그 토큰이 나온다. 문법 상태는 llama.cpp의 grammar
    sampler가 들고, 이미 생성된 토큰을 input_ids에서 읽어 accept한다.
    """

    def __init__(self, llm: Any, grammar: Any) -> None:
        import llama_cpp

        self._c = llama_cpp
        self._smpl = llama_cpp.llama_sampler_init_grammar(
            llm._model.vocab, grammar._grammar.encode("utf-8"), grammar._root.encode("utf-8"))
        if not self._smpl:
            raise RuntimeError("grammar sampler init failed")
        self._llm = llm
        self._start: int | None = None
        self._one = (llama_cpp.llama_token_data * 1)()
        self._all = None
        self.full_passes = 0

    def _apply(self, buf: Any, n: int) -> None:
        arr = self._c.llama_token_data_array(data=buf, size=n, selected=-1, sorted=False)
        self._c.llama_sampler_apply(self._smpl, self._c.ctypes.byref(arr))

    def __call__(self, input_ids: Any, scores: Any) -> Any:
        import numpy as np

        n = len(input_ids)
        if self._start is None:
            self._start = n  # 첫 호출 때 input_ids는 프롬프트뿐이다
        for tok in input_ids[self._start:n]:
            self._c.llama_sampler_accept(self._smpl, int(tok))
        self._start = n

        best = int(np.argmax(scores))
        self._one[0].id, self._one[0].logit, self._one[0].p = best, float(scores[best]), 0.0
        self._apply(self._one, 1)
        if not np.isfinite(self._one[0].logit):
            self.full_passes += 1
            m = len(scores)
            if self._all is None or len(self._all) != m:
                self._all = (self._c.llama_token_data * m)()
            view = np.ctypeslib.as_array(self._all).view(
                np.dtype([("id", np.int32), ("logit", np.float32), ("p", np.float32)]))
            view["id"] = np.arange(m, dtype=np.int32)
            view["logit"] = scores
            view["p"] = 0.0
            self._apply(self._all, m)
            best = int(np.argmax(view["logit"]))
            if not np.isfinite(view["logit"][best]):
                raise RuntimeError("grammar allows no token")
        out = np.full_like(scores, -np.inf)
        out[best] = scores[best]
        return out

    def close(self) -> None:
        if self._smpl:
            self._c.llama_sampler_free(self._smpl)
            self._smpl = None
