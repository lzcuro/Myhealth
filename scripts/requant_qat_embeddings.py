"""공식 QAT Q4_0 GGUF에서 임베딩만 낮춘 파일을 만들고 모델 카드를 쓴다 (eval/experiments/e04_qat_embedding_gemma4_e4b.yaml).

본체(QAT Q4_0)는 다시 양자화하지 않는다. llama.cpp의 llama-quantize는 목표 형식이 원래 형식과 같은 텐서를
그대로 복사한다. 바뀌는 것은 per_layer_token_embd(PLE)와 token_embd(출력층과 공유)뿐이다.
만든 뒤 임베딩이 아닌 텐서가 공식 파일과 바이트 단위로 같은지 확인하고, 다르면 멈춘다.

per_layer_token_embd에 다른 형식을 주는 --tensor-type 덮어쓰기는 llama-cpp-python 0.3.36 안의
llama.cpp에는 없어서, 별도로 빌드한 llama-quantize(llama.cpp 44d5087 이후)를 쓴다.

사용:
  PYTHONPATH=<llama.cpp>/gguf-py .venv/bin/python scripts/requant_qat_embeddings.py \
      --quantize <llama.cpp>/build-cpu/bin/llama-quantize --variants q4_k:q6_k q3_k:q4_k q2_k:q6_k q2_k:q3_k
  (변형 표기는 <PLE 형식>:<token_embd 형식>)
"""

from __future__ import annotations

import argparse
import hashlib
import subprocess
import sys
from datetime import date
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from quantize_ladder import sha256, tensor_stats  # noqa: E402

BASE_ID = "gemma4-e4b-q4"
EMBEDDINGS = ("per_layer_token_embd.weight", "token_embd.weight")
TYPES = ("q6_k", "q5_k", "q4_k", "q3_k", "q2_k")


def model_id(ple: str, tok: str) -> str:
    s = f"gemma4-e4b-qat-ple{ple.replace('_', '')}"
    return s if tok == "q6_k" else f"{s}-tok{tok.replace('_', '')}"


def body_digest(path: Path) -> dict[str, str]:
    """임베딩이 아닌 텐서별 (형식, 데이터) 해시."""
    from gguf import GGUFReader

    out = {}
    for t in GGUFReader(str(path)).tensors:
        if t.name not in EMBEDDINGS:
            out[t.name] = t.tensor_type.name + ":" + hashlib.sha256(t.data.tobytes()).hexdigest()
    return out


def card_for(base: dict[str, Any], mid: str, ple: str, tok: str, path: Path, stats: dict[str, Any],
             quantize_bin: Path) -> dict[str, Any]:
    w = base["weights"]
    return {
        "id": mid,
        "family": base["family"],
        "adapter": base["adapter"],
        "role": "qat_embedding_requant",
        "parameters": base["parameters"],
        "quantization": f"q4_0_qat+ple_{ple}+tok_{tok}",
        "format": "gguf",
        "backend": "llama_cpp",
        "device_backend": base.get("device_backend"),
        "weights": {
            "source": w["source"],
            "base_sha256": w["sha256"],
            "conversion": (
                f"{BASE_ID}(공식 QAT Q4_0 GGUF)에서 llama-quantize --allow-requantize Q4_0 "
                f"--token-embedding-type {tok} --tensor-type per_layer_token_embd={ple}로 임베딩만 다시 양자화했다. "
                "본체 텐서는 공식 파일과 바이트 단위로 같다(확인함). "
                f"llama-quantize: {quantize_bin.name} (llama.cpp 44d5087). scripts/requant_qat_embeddings.py"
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
        "notes": "QAT 임베딩 축소 실험용이다. token_embd는 출력층과 공유한다(output.weight 없음). "
                 "가중치는 models/ 아래에 두고 커밋하지 않는다.",
    }


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--quantize", type=Path, required=True, help="llama-quantize 실행 파일")
    p.add_argument("--variants", nargs="+", required=True, help="<PLE 형식>:<token_embd 형식>, 예: q2_k:q6_k")
    p.add_argument("--nthread", type=int, default=32)
    p.add_argument("--force", action="store_true")
    a = p.parse_args()

    base = yaml.safe_load((ROOT / "config" / "models" / f"{BASE_ID}.yaml").read_text(encoding="utf-8"))
    src = ROOT / base["weights"]["path"]
    if sha256(src) != base["weights"]["sha256"]:
        raise SystemExit(f"{src}: sha256이 모델 카드와 다르다")
    ref = body_digest(src)
    for v in a.variants:
        ple, tok = v.split(":")
        if ple not in TYPES or tok not in TYPES:
            raise SystemExit(f"지원하지 않는 형식: {v} (가능: {TYPES})")
        mid = model_id(ple, tok)
        dst = src.parent / f"{src.stem}-ple{ple.upper()}-tok{tok.upper()}.gguf"
        if a.force or not dst.exists():
            print(f"[{mid}] quantize -> {dst.name}", file=sys.stderr)
            subprocess.run([str(a.quantize), "--allow-requantize", "--token-embedding-type", tok,
                            "--tensor-type", f"per_layer_token_embd={ple}", str(src), str(dst), "Q4_0", str(a.nthread)],
                           check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        got = body_digest(dst)
        diff = [k for k in ref if ref[k] != got.get(k)] + [k for k in got if k not in ref]
        if diff:
            raise SystemExit(f"[{mid}] 본체 텐서 {len(diff)}개가 공식 파일과 다르다: {diff[:5]}")
        stats = tensor_stats(dst)
        card = card_for(base, mid, ple, tok, dst, stats, a.quantize)
        out = ROOT / "config" / "models" / f"{mid}.yaml"
        out.write_text(yaml.safe_dump(card, allow_unicode=True, sort_keys=False, width=120), encoding="utf-8")
        print(f"[{mid}] body {len(ref)} tensors identical, {stats['bits_per_weight']} bpw, "
              f"{card['weights']['size_bytes'] / 1e9:.2f} GB, embed={stats['embedding_types']} -> {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
