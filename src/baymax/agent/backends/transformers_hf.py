"""Hugging Face transformers 백엔드. safetensors 체크포인트(Gemma 4 QAT Mobile 등)를 PC GPU에서 돌린다.

설치: pip install -e ".[hf]"

모델 카드 `load.text_only`가 true이면 멀티모달 체크포인트에서 언어 모델만 올린다(Gemma4ForCausalLM).
비전·오디오 타워 가중치는 읽지 않는다. 텍스트 입력에서는 두 방식의 언어 모델 가중치가 같다.

Gemma 4 QAT Mobile 체크포인트를 transformers 5.24.1에서 읽을 때의 우회 두 가지:
1. per_layer 임베딩의 dequant scale이 층마다 하나씩([vocab, 층 수]) 저장돼 있는데 QuantizedEmbedding은
   [vocab, 1]로 만든다. 그대로 읽으면 크기가 달라 실패하고, ignore_mismatched_sizes를 주면 scale을 새로 초기화한다.
   dequant 코드는 블록별 scale을 이미 지원하므로, 만들 때 체크포인트의 scale 열 수로 만든다(_scale_blocks).
2. text_only로 읽으면 모듈 이름이 language_model.* 가 아니라 model.* 이 되므로, quantization_config의
   모듈별 비트 정규식과 체크포인트 키 접두어를 같이 바꾼다.
"""

from __future__ import annotations

import json
import struct
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from baymax.agent.backends.base import Backend, GenerationConfig, GenerationResult


def _safetensors_shapes(model_dir: Path) -> dict[str, list[int]]:
    shapes: dict[str, list[int]] = {}
    for f in sorted(model_dir.glob("*.safetensors")):
        with f.open("rb") as fh:
            n = struct.unpack("<Q", fh.read(8))[0]
            header = json.loads(fh.read(n))
        shapes.update({k: v["shape"] for k, v in header.items() if k != "__metadata__"})
    return shapes


@contextmanager
def _scale_blocks(shapes: dict[str, list[int]]) -> Iterator[None]:
    """QuantizedEmbedding이 체크포인트와 같은 열 수의 embedding_scale을 만들도록 잠시 바꾼다.

    (num_embeddings, embedding_quantized 열 수)로 체크포인트의 scale 열 수를 찾는다.
    """
    import torch
    from transformers.integrations import gemma_quant

    blocks: dict[tuple[int, int, int], int] = {}
    for key, shape in shapes.items():
        if key.endswith(".embedding_scale") and shape[1] != 1:
            q = shapes.get(key[: -len("embedding_scale")] + "embedding_quantized")
            if q:
                blocks[(shape[0], q[1])] = shape[1]
    cls = gemma_quant.QuantizedEmbedding
    orig = cls.__init__

    def init(self, *args: Any, **kwargs: Any) -> None:
        orig(self, *args, **kwargs)
        n = blocks.get((self.num_embeddings, self.embedding_quantized.shape[1]))
        if n:
            self.embedding_scale = torch.nn.Parameter(torch.ones(self.num_embeddings, n, dtype=torch.float32))

    cls.__init__ = init
    try:
        yield
    finally:
        cls.__init__ = orig


def _text_only_quant_config(qc: dict[str, Any]) -> dict[str, Any]:
    qc = json.loads(json.dumps(qc))
    qc["module_quant_configs"] = {
        k.replace(r"language_model\.", r"model\."): v
        for k, v in (qc.get("module_quant_configs") or {}).items()
        if "vision_tower" not in k and "audio_tower" not in k
    }
    qc["modules_to_not_convert"] = [
        m for m in qc.get("modules_to_not_convert") or []
        if not any(t in m for t in ("vision", "audio"))
    ]
    return qc


def _cache_dequantized_linears(model: Any) -> None:
    """QuantizedLinear가 매 forward마다 하던 가중치 dequant를 dtype별로 한 번만 하게 한다.

    같은 연산(_dequantize_weights)의 결과를 재사용하므로 출력은 같다. PC에서 속도만 바꾸고, GPU 메모리는 늘어난다.
    SRQ 활성값 반올림은 그대로 둔다.
    """
    import torch.nn.functional as F
    from transformers.integrations.gemma_quant import QuantizedLinear, apply_srq

    for module in model.modules():
        if not isinstance(module, QuantizedLinear):
            continue
        cache: dict[Any, Any] = {}

        def forward(x: Any, m: Any = module, cache: dict[Any, Any] = cache) -> Any:
            w = cache.get(x.dtype)
            if w is None:
                w = cache[x.dtype] = m._dequantize_weights(x.dtype)
            x = apply_srq(x, m.input_activation_scale)
            return apply_srq(F.linear(x, w, m.bias), m.output_activation_scale)

        module.forward = forward


class TransformersBackend(Backend):
    name = "transformers_hf"
    adds_bos = False  # 어댑터가 <bos>를 붙이고, 토큰화 때 특수 토큰을 더하지 않는다.

    def __init__(self, model_dir: str | Path, *, text_only: bool = False, cache_dequant: bool = True,
                 device: str = "cuda:0", seed: int = 0, **_: Any) -> None:
        import torch
        import transformers
        from transformers import AutoConfig, AutoModelForMultimodalLM, AutoTokenizer

        self.model_dir = Path(model_dir)
        if not self.model_dir.is_dir():
            raise FileNotFoundError(self.model_dir)
        self.text_only = text_only
        self.device = device
        self.seed = seed
        self.dtype = torch.float32  # README의 dtype="auto"가 고르는 값. text_only도 같은 dtype으로 올린다.
        self.cache_dequant = cache_dequant
        self._transformers_version = transformers.__version__
        self._torch_version = torch.__version__
        shapes = _safetensors_shapes(self.model_dir)
        self.tokenizer = AutoTokenizer.from_pretrained(self.model_dir)
        if device.startswith("cuda"):
            torch.cuda.set_device(torch.device(device))
            torch.cuda.reset_peak_memory_stats()
        t0 = time.perf_counter()
        with _scale_blocks(shapes):
            if text_only:
                from transformers.models.gemma4.modeling_gemma4 import Gemma4ForCausalLM

                full = AutoConfig.from_pretrained(self.model_dir)
                cfg = full.text_config
                cfg.tie_word_embeddings = full.tie_word_embeddings
                qc = full.quantization_config
                cfg.quantization_config = _text_only_quant_config(qc if isinstance(qc, dict) else qc.to_dict())
                # text_config.dtype는 bfloat16이지만 전체 모델(dtype="auto")은 float32로 돈다. 같은 계산이 되도록 맞춘다.
                cfg.dtype = self.dtype
                self.model = Gemma4ForCausalLM.from_pretrained(
                    self.model_dir, config=cfg, dtype=self.dtype, device_map=device,
                    key_mapping={r"^model\.language_model\.": "model."})
            else:
                self.model = AutoModelForMultimodalLM.from_pretrained(self.model_dir, dtype=self.dtype, device_map=device)
        self.model.eval()
        if cache_dequant:
            _cache_dequantized_linears(self.model)
        self.load_s = round(time.perf_counter() - t0, 1)
        self.weights_gb = round(sum(t.numel() * t.element_size() for t in
                                    list(self.model.parameters()) + list(self.model.buffers())) / 1e9, 3)

    def generate(self, prompt: str, config: GenerationConfig) -> GenerationResult:
        import torch

        if config.constrain is not None:
            raise NotImplementedError("transformers_hf does not support grammar constraints yet")
        enc = self.tokenizer(prompt, return_tensors="pt", add_special_tokens=False).to(self.device)
        n_in = enc.input_ids.shape[1]
        kwargs: dict[str, Any] = {"max_new_tokens": config.max_tokens}
        if config.temperature == 0.0:
            kwargs["do_sample"] = False
        else:
            torch.manual_seed(config.seed)
            kwargs.update(do_sample=True, temperature=config.temperature, top_p=config.top_p,
                          top_k=config.top_k or None)
        if config.stop:
            kwargs.update(stop_strings=list(config.stop), tokenizer=self.tokenizer)
        t0 = time.perf_counter()
        with torch.inference_mode():
            out = self.model.generate(**enc, **kwargs)
        latency = time.perf_counter() - t0
        new = out[0, n_in:]
        text = self.tokenizer.decode(new, skip_special_tokens=False)
        finish = "length" if len(new) >= config.max_tokens else "stop"
        # llama.cpp처럼 stop 문자열과 그 뒤는 돌려주지 않는다.
        cut = min((i for i in (text.find(s) for s in config.stop) if i >= 0), default=-1)
        if cut >= 0:
            text, finish = text[:cut], "stop"
        for tail in ("<eos>",):
            if text.endswith(tail):
                text, finish = text[: -len(tail)], "stop"
        return GenerationResult(text=text, prompt_tokens=n_in, completion_tokens=int(len(new)),
                                latency_s=round(latency, 3), finish_reason=finish)

    def describe(self) -> dict[str, Any]:
        import torch

        peak = (round(torch.cuda.max_memory_allocated() / 1e9, 3)
                if self.device.startswith("cuda") else None)
        return {"backend": self.name, "transformers": self._transformers_version, "torch": self._torch_version,
                "model_dir": str(self.model_dir), "text_only": self.text_only, "device": self.device,
                "model_class": type(self.model).__name__, "dtype": str(self.dtype).replace("torch.", ""),
                "cache_dequant": self.cache_dequant, "loaded_weights_gb": self.weights_gb,
                "load_s": self.load_s, "cuda_peak_allocated_gb": peak}

    def close(self) -> None:
        import gc

        import torch

        self.model = None
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
