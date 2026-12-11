"""BF16 GGUF 하나에서 양자화 단계를 만들고 모델 카드를 쓴다 (eval/experiments/e03_quant_ladder_gemma4_e4b.yaml).

모든 단계에서 임베딩(token_embd, per_layer_token_embd)은 --embed-type으로 고정한다.
본체 비트 수만 바뀌게 하려는 것이다. 양자화는 llama-cpp-python에 들어 있는 llama.cpp의
llama_model_quantize를 쓴다(백엔드와 같은 빌드). 만든 파일마다 텐서 형식 비중과 평균 비트를 재서
모델 카드에 남긴다. 텐서 검사에는 gguf 패키지(llama.cpp gguf-py)가 필요하다.

사용:
  .venv/bin/python scripts/quantize_ladder.py \
      --bf16 models/gemma-4-E4B-it/gemma-4-E4B-it-BF16.gguf --base-card config/models/gemma4-e4b-bf16.yaml \
      --types q8_0 q6_k q5_k_m q4_k_m q4_0 q3_k_m
"""

from __future__ import annotations

import argparse
import collections
import ctypes
import hashlib
import sys
from datetime import date
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]

FTYPES = {"q8_0": "Q8_0", "q6_k": "Q6_K", "q5_k_m": "Q5_K_M", "q4_k_m": "Q4_K_M", "q4_0": "Q4_0", "q3_k_m": "Q3_K_M"}
EMBED_TYPES = {"q6_k": 14, "q8_0": 8}  # ggml_type


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 24), b""):
            h.update(chunk)
    return h.hexdigest()


def tensor_stats(path: Path) -> dict[str, Any]:
    """텐서 형식별 파라미터 비중, 평균 비트, 임베딩 텐서 형식."""
    from gguf import GGUFReader

    r = GGUFReader(str(path))
    by_type: collections.Counter[str] = collections.Counter()
    n = b = 0
    embed: dict[str, str] = {}
    for t in r.tensors:
        ne = int(t.n_elements)
        by_type[t.tensor_type.name] += ne
        n += ne
        b += int(t.n_bytes)
        if t.name in ("token_embd.weight", "per_layer_token_embd.weight", "output.weight"):
            embed[t.name] = t.tensor_type.name
    return {
        "params": n,
        "bits_per_weight": round(b * 8 / n, 3),
        "type_share": {k: round(v / n, 4) for k, v in by_type.most_common()},
        "embedding_types": embed,
    }


def quantize(src: Path, dst: Path, qtype: str, embed_type: str, nthread: int) -> None:
    import llama_cpp

    params = llama_cpp.llama_model_quantize_default_params()
    params.ftype = getattr(llama_cpp, f"LLAMA_FTYPE_MOSTLY_{FTYPES[qtype]}")
    params.token_embedding_type = EMBED_TYPES[embed_type]
    params.nthread = nthread
    rc = llama_cpp.llama_model_quantize(str(src).encode(), str(dst).encode(), ctypes.byref(params))
    if rc != 0:
        raise RuntimeError(f"llama_model_quantize failed ({qtype}): {rc}")


def card_for(base: dict[str, Any], qtype: str, path: Path, embed_type: str, stats: dict[str, Any]) -> dict[str, Any]:
    import llama_cpp

    prefix = base["id"].rsplit("-", 1)[0]  # gemma4-e4b-bf16 -> gemma4-e4b
    w = base["weights"]
    return {
        "id": f"{prefix}-{qtype}",
        "family": base["family"],
        "adapter": base["adapter"],
        "role": "quantization_ladder",
        "parameters": base["parameters"],
        "quantization": qtype,
        "format": "gguf",
        "backend": "llama_cpp",
        "device_backend": base.get("device_backend"),
        "weights": {
            "source": w["source"],
            "revision": w.get("revision"),
            "source_sha256": w.get("source_sha256"),
            "bf16_sha256": w["sha256"],
            "conversion": (
                f"{base['id']}의 BF16 GGUF를 llama-cpp-python {llama_cpp.__version__}의 llama_model_quantize로 "
                f"{FTYPES[qtype]}(LLAMA_FTYPE_MOSTLY_{FTYPES[qtype]})로 양자화했다. "
                f"token_embedding_type={embed_type.upper()}로 token_embd와 per_layer_token_embd를 고정했다. "
                "scripts/quantize_ladder.py"
            ),
            "path": str(path.relative_to(ROOT)),
            "sha256": sha256(path),
            "size_bytes": path.stat().st_size,
            "license": w["license"],
            "created_at": date.today().isoformat(),
        },
        "tensors": stats,
        "context_length": base["context_length"],
        "prompt_version": base["prompt_version"],
        "notes": "양자화 단계 실험용이다. 가중치는 models/ 아래에 두고 커밋하지 않는다.",
    }


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--bf16", type=Path, required=True)
    p.add_argument("--base-card", type=Path, required=True, help="BF16 모델 카드. id는 <접두어>-bf16")
    p.add_argument("--types", nargs="+", choices=sorted(FTYPES), required=True)
    p.add_argument("--embed-type", choices=sorted(EMBED_TYPES), default="q6_k")
    p.add_argument("--nthread", type=int, default=32)
    p.add_argument("--force", action="store_true", help="이미 있는 GGUF도 다시 만든다")
    a = p.parse_args()

    base = yaml.safe_load(a.base_card.read_text(encoding="utf-8"))
    bf16 = a.bf16.resolve()
    stem = bf16.name.replace("-BF16.gguf", "")
    for qtype in a.types:
        dst = bf16.parent / f"{stem}-{FTYPES[qtype]}-embd{a.embed_type.upper()}.gguf"
        if a.force or not dst.exists():
            print(f"[{qtype}] quantize -> {dst.name}", file=sys.stderr)
            quantize(bf16, dst, qtype, a.embed_type, a.nthread)
        stats = tensor_stats(dst)
        card = card_for(base, qtype, dst, a.embed_type, stats)
        out = ROOT / "config" / "models" / f"{card['id']}.yaml"
        out.write_text(yaml.safe_dump(card, allow_unicode=True, sort_keys=False, width=120), encoding="utf-8")
        print(f"[{qtype}] {stats['bits_per_weight']} bpw, {card['weights']['size_bytes'] / 1e9:.2f} GB, "
              f"embed={stats['embedding_types']} -> {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
