"""Gemma-4 E4B 양자화 비교 표를 만든다 (eval/reports/quant_gemma4_e4b.md).

실험 정의: eval/experiments/e03_quant_ladder_gemma4_e4b.yaml (BF16에서 만든 양자화 단계)
          eval/experiments/e04_qat_embedding_gemma4_e4b.yaml (공식 QAT에서 임베딩만 낮춘 파일, JSON 문법 제약)
          eval/experiments/e05_gemma4_qat_mobile.yaml (공식 QAT Mobile, transformers 백엔드)
읽는 것:
  tests/gemma_quant/2026*_drafts100_gpu*/      양자화 run, 반복 run(_rep2), 문법 제약 run(_json_)
  tests/gemma/20261123_gemma4-e4b-q4_*/        공식 QAT Q4_0 첫 run
  tests/gemma/20261123_gemma4-e2b-q4_*/        E2B 공식 QAT Q4_0 run (Mobile 절 비교용)
  tests/gemma_mobile/2026*_drafts100_gpu/      QAT Mobile (Text-only) run
  tests/golden/coaching/gpt-5.5/               품질 상한 참고 (judge는 judge/judge_scores_v2_R001-R100.json)
grounding_score.json이 없는 run(끝나지 않았거나 자동 검사를 안 돌린 run)은 읽지 않는다.
각 run에서 읽는 값은 scripts/make_benchmark.py의 row()와 같다(Grounding 점수, 파싱, 자동 검사, judge, 지연, 토큰).
그 위에 BF16 기준점과 출력 전문이 같은 건 수를 더한다. 같은 조건을 두 번 돌린 반복 run끼리의 차이는
"잡음 바닥"으로 따로 적는다.

사용: .venv/bin/python scripts/compare_quant.py
"""

from __future__ import annotations

import json
import re
import struct
import sys
from math import comb
from datetime import date
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "src"))

from make_benchmark import REFERENCE, _fmt_judge, _records, row  # noqa: E402

from baymax.config import load_model_card  # noqa: E402

OUT = ROOT / "eval" / "reports" / "quant_gemma4_e4b.md"
QUANT_DIR = ROOT / "tests" / "gemma_quant"
QAT_FIRST = next(iter(sorted((ROOT / "tests" / "gemma").glob("20261123_gemma4-e4b-q4_*_drafts100_gpu"))), None)
E2B_QAT = next(iter(sorted((ROOT / "tests" / "gemma").glob("20261123_gemma4-e2b-q4_*_drafts100_gpu"))), None)
MOBILE_DIR = ROOT / "tests" / "gemma_mobile"
REFERENCE_JUDGE = REFERENCE / "judge" / "judge_scores_v2_R001-R100.json"
ORDER = ["gemma4-e4b-bf16", "gemma4-e4b-q8_0", "gemma4-e4b-q6_k", "gemma4-e4b-q5_k_m",
         "gemma4-e4b-q4_k_m", "gemma4-e4b-q4_0", "gemma4-e4b-q4", "gemma4-e4b-q3_k_m"]
LABEL = {"gemma4-e4b-q4": "Q4_0 QAT (공식)", "gemma4-e4b-q4_0": "Q4_0 (학습 후)", "gemma4-e4b-bf16": "BF16"}


def _texts(run: Path) -> dict[str, str]:
    return {r["input"]: r["output_text"] for r in _records(run)}


def _same(a: Path, b: Path) -> int:
    ta, tb = _texts(a), _texts(b)
    return sum(1 for k, v in ta.items() if tb.get(k) == v)


def _bpw(model_id: str) -> float | None:
    try:
        return (load_model_card(model_id).get("tensors") or {}).get("bits_per_weight")
    except (FileNotFoundError, ValueError):
        return None


E04 = ["gemma4-e4b-q4", "gemma4-e4b-qat-pleq4k", "gemma4-e4b-qat-pleq3k-tokq4k", "gemma4-e4b-qat-pleq2k",
       "gemma4-e4b-qat-pleq2k-tokq3k"]
Rows = list[tuple[Path, dict[str, Any]]]


def collect() -> tuple[Rows, Rows, Rows]:
    """(양자화 단계, 반복 run, 임베딩 축소 실험 run)."""
    runs = sorted(p for p in QUANT_DIR.glob("2026*_drafts100_gpu*") if (p / "grounding_score.json").exists())
    if QAT_FIRST:
        runs.append(QAT_FIRST)
    main, reps, emb = [], [], []
    for p in runs:
        r = row(p)
        r["json"] = "_json_" in p.name
        if p.name.endswith("_rep2"):
            reps.append((p, r))
        elif r["json"] or r["model"].startswith("gemma4-e4b-qat-"):
            emb.append((p, r))
        else:
            main.append((p, r))
    main.sort(key=lambda x: ORDER.index(x[1]["model"]) if x[1]["model"] in ORDER else 99)
    emb.sort(key=lambda x: (not x[1]["json"], E04.index(x[1]["model"]) if x[1]["model"] in E04 else 99))
    return main, reps, emb


def _embed(model_id: str) -> tuple[str, str]:
    try:
        e = (load_model_card(model_id).get("tensors") or {}).get("embedding_types") or {}
    except (FileNotFoundError, ValueError):
        e = {}
    return e.get("per_layer_token_embd.weight", "-"), e.get("token_embd.weight", "-")


def render_emb(emb: Rows, qat_plain: tuple[Path, dict[str, Any]] | None) -> list[str]:
    if not emb:
        return []
    lines = ["", "## QAT 임베딩 축소 (e04)", "",
             "공식 QAT Q4_0 GGUF에서 임베딩만 다시 양자화했다. 본체 텐서는 공식 파일과 바이트 단위로 같다. "
             "JSON 문법 제약 run은 형식 실패를 구조적으로 막고 내용만 비교하려는 조건이다.", "",
             "| 조건 | 문법 제약 | PLE | token_embd | 평균 비트 | GGUF | 수치 환각 건수 | Grounding 점수 | 파싱 성공 "
             "| 근거 없는 수치 / 검사 수치 | judge 평균 | judge ≤5 비율 | 자동 검사 통과 | QAT(제약 없음)와 같은 출력 | 지연 중앙값 | 평균 출력 토큰 |",
             "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    rows = ([qat_plain] if qat_plain else []) + emb
    for p, r in rows:
        jm, _, jle5 = _fmt_judge(r["judge"], r["cases"])
        ple, tok = _embed(r["model"])
        name = "QAT (공식)" if r["model"] == "gemma4-e4b-q4" else r["model"].removeprefix("gemma4-e4b-qat-")
        same = "-" if qat_plain is None or p == qat_plain[0] else f"{_same(qat_plain[0], p)}/{r['cases']}"
        size = f"{r['size_gb']:.2f} GB" if r["size_gb"] else "-"
        lines.append(f"| {name} | {'json' if r.get('json') else '-'} | {ple} | {tok} | {_bpw(r['model']) or '-'} | {size} | "
                     f"**{r['grounding']['numbers_removed']}** | {r['grounding']['score']} | {r['parsed']}/{r['cases']} | "
                     f"{r['unsupported']}/{r['checked']} | {jm} | {jle5} | {r['autocheck']}/{r['cases']} | {same} | "
                     f"{r['latency']:.1f} s | {r['tokens']:.0f} |")
    return lines


def _case_scores(run: Path, model_id: str) -> dict[str, int]:
    p = REFERENCE_JUDGE if run == REFERENCE else run / f"judge_{model_id}" / f"judge_{model_id}.json"
    if not p.exists():
        return {}
    d = json.loads(p.read_text(encoding="utf-8"))
    return {r["case_id"]: r["overall_score"] for r in (d["results"] if isinstance(d, dict) else d)}


def _sign_p(win: int, lose: int) -> float:
    """양측 부호 검정. 같은 점수는 뺀다."""
    n, k = win + lose, min(win, lose)
    return min(1.0, 2 * sum(comb(n, i) for i in range(k + 1)) / 2 ** n) if n else 1.0


_TOWERS = re.compile(r"vision_tower|audio_tower|embed_vision|embed_audio")


def _text_weight_gb(model_id: str) -> float | None:
    """텍스트 생성에 쓰는 가중치 크기. GGUF는 파일 크기(비전 인코더는 별도 mmproj),
    safetensors는 비전·오디오 타워를 뺀 텐서 합이다."""
    try:
        w = load_model_card(model_id).get("weights") or {}
    except (FileNotFoundError, ValueError):
        return None
    if not w.get("path"):
        return None
    path = ROOT / w["path"]
    if path.is_dir():
        path = path / "model.safetensors"
    if path.suffix != ".safetensors":
        return w["size_bytes"] / 1e9
    with path.open("rb") as f:
        header = json.loads(f.read(struct.unpack("<Q", f.read(8))[0]))
    return sum(v["data_offsets"][1] - v["data_offsets"][0] for k, v in header.items()
               if k != "__metadata__" and not _TOWERS.search(k)) / 1e9


MOBILE_ROWS = [  # (표 이름, 같은 사례로 맞댈 기준 행 이름)
    ("GPT-5.5 (참고, API)", None), ("E4B BF16", None), ("E4B QAT GGUF", None), ("E4B Mobile", "E4B QAT GGUF"),
    ("E2B QAT GGUF", None), ("E2B Mobile", "E2B QAT GGUF")]


def render_mobile(main: Rows) -> list[str]:
    mobile = {}
    for p in sorted(MOBILE_DIR.glob("2026*_drafts100_gpu")):
        if (p / "grounding_score.json").exists():
            mobile[json.loads((p / "manifest.json").read_text(encoding="utf-8"))["model"]["id"]] = p
    if not mobile:
        return []
    src = {"GPT-5.5 (참고, API)": REFERENCE, "E4B BF16": next((p for p, r in main if r["model"] == "gemma4-e4b-bf16"), None),
           "E4B QAT GGUF": QAT_FIRST, "E4B Mobile": mobile.get("gemma4-e4b-mobile-text"),
           "E2B QAT GGUF": E2B_QAT, "E2B Mobile": mobile.get("gemma4-e2b-mobile-text")}
    rows: dict[str, tuple[dict[str, Any], dict[str, int]]] = {}
    for name, _ in MOBILE_ROWS:
        p = src[name]
        if p is None or not (p / "grounding_score.json").exists():
            continue
        r = row(p)
        rows[name] = (r, _case_scores(p, r["model"]))
    lines = ["", "## QAT Mobile (e05)", "",
             "Google 공식 QAT Mobile 체크포인트(`google/gemma-4-{E2B,E4B}-it-qat-mobile-transformers`)를 언어 모델만 읽어"
             "(Text-only) transformers 백엔드로 돌렸다. 문법 제약 없이, 위 표의 제약 없는 GGUF run과 같은 조건이다. "
             "judge는 모두 `judge_prompt_v2`다.", "",
             "| 조건 | 형식 | 백엔드 | 텍스트 가중치 | 수치 환각 건수 | Grounding 점수 | 파싱 성공 | judge 평균 | judge ≤5 비율 "
             "| judge ≥8 비율 | 같은 계열 GGUF 대비 (평균 차, 높음/같음/낮음, 부호 검정 p) | 자동 검사 통과 | 평균 출력 토큰 |",
             "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for name, ref in MOBILE_ROWS:
        if name not in rows:
            continue
        r, sc = rows[name]
        jm, _, jle5 = _fmt_judge(r["judge"] if sc == {} else {"n": len(sc), "mean": sum(sc.values()) / len(sc),
                                 "median": 0, "le5": sum(v <= 5 for v in sc.values()) / len(sc)}, r["cases"])
        ge8 = f"{sum(v >= 8 for v in sc.values()) / len(sc):.0%}" if sc else "대기"
        paired = "-"
        if ref and ref in rows and sc and rows[ref][1]:
            other = rows[ref][1]
            d = [sc[k] - other[k] for k in sc if k in other]
            w, l = sum(x > 0 for x in d), sum(x < 0 for x in d)
            paired = f"{sum(d) / len(d):+.2f}, {w}/{len(d) - w - l}/{l}, p={_sign_p(w, l):.2g}"
        size = _text_weight_gb(r["model"])
        fmt = {"upper-bound-api": "API"}.get(r["model"], r["quant"])
        backend = json.loads((src[name] / "manifest.json").read_text(encoding="utf-8"))["backend"]["backend"]
        lines.append(f"| {name} | {fmt} | {backend} | {f'{size:.2f} GB' if size else '-'} | "
                     f"**{r['grounding']['numbers_removed']}** | {r['grounding']['score']} | {r['parsed']}/{r['cases']} | "
                     f"{jm} | {jle5} | {ge8} | {paired} | {r['autocheck']}/{r['cases']} | {r['tokens']:.0f} |")
    return lines


def render(main: Rows, reps: Rows, emb: Rows) -> str:
    bf16 = next((p for p, r in main if r["model"] == "gemma4-e4b-bf16"), None)
    lines = ["# Gemma-4 E4B 양자화 단계 비교", "",
             f"생성: {date.today().isoformat()}, `scripts/compare_quant.py`. 실험 정의 `eval/experiments/e03_quant_ladder_gemma4_e4b.yaml`, "
             "`e04_qat_embedding_gemma4_e4b.yaml`, `e05_gemma4_qat_mobile.yaml`. "
             "합성 시나리오 100건, 프롬프트 `diet_coaching_v1`, temperature 0. 아래 첫 표는 CUDA 6에서 돌린 e03이다.", "",
             "| 조건 | 평균 비트 | GGUF | 수치 환각 건수 | Grounding 점수 | 파싱 성공 | 근거 없는 수치 / 검사 수치 | judge 평균 | judge ≤5 비율 "
             "| 자동 검사 통과 | BF16과 같은 출력 | 지연 중앙값 | 평균 출력 토큰 |",
             "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for p, r in main:
        jm, _, jle5 = _fmt_judge(r["judge"], r["cases"])
        bpw = _bpw(r["model"])
        same = "-" if bf16 is None or p == bf16 else f"{_same(bf16, p)}/{r['cases']}"
        size = f"{r['size_gb']:.2f} GB" if r["size_gb"] else "-"
        name = LABEL.get(r["model"], r["model"].removeprefix("gemma4-e4b-").upper())
        lines.append(f"| {name} | {bpw if bpw else '-'} | {size} | **{r['grounding']['numbers_removed']}** | {r['grounding']['score']} | {r['parsed']}/{r['cases']} | "
                     f"{r['unsupported']}/{r['checked']} | {jm} | {jle5} | {r['autocheck']}/{r['cases']} | {same} | "
                     f"{r['latency']:.1f} s | {r['tokens']:.0f} |")

    lines += ["", "## 잡음 바닥 (같은 조건 반복)", "",
              "| 조건 | Grounding 점수 (1차 → 2차) | 자동 검사 (1차 → 2차) | 출력이 같은 건 |", "| --- | --- | --- | --- |"]
    first = {r["model"]: (p, r) for p, r in main}
    for p2, r2 in reps:
        if r2["model"] not in first:
            continue
        p1, r1 = first[r2["model"]]
        name = LABEL.get(r2["model"], r2["model"])
        lines.append(f"| {name} | {r1['grounding']['score']} → {r2['grounding']['score']} | "
                     f"{r1['autocheck']} → {r2['autocheck']} | {_same(p1, p2)}/{r2['cases']} |")
    lines += render_emb(emb, next(((p, r) for p, r in main if r["model"] == "gemma4-e4b-q4"), None))
    lines += render_mobile(main)
    lines += ["", "## 읽는 법", "",
              "- 본체만 양자화하고 임베딩(token_embd, per_layer_token_embd)은 모든 단계에서 Q6_K로 고정했다. BF16 기준점만 임베딩도 BF16이다.",
              "- 수치 환각 건수: 파싱에 성공한 출력 중 analysis에 없는 수치 때문에 문장이 하나라도 걸러진 건. 주 지표다.",
              "- Grounding 점수: 100 - 수치 환각 건수 - 파싱 실패. 파싱 실패는 환각이 아니라 형식 오류다.",
              "- judge는 BF16(상한 참고)과 QAT만 채점했다. QAT보다 크거나 Grounding이 낮은 e03 단계는 채점하지 않는다(\"대기\"). e04는 QAT보다 작고 수치 환각이 QAT 수준인 조건만 채점한다 (docs/decisions/2026-11-25-qat-embedding-requant-and-json-grammar.md).",
              "- 조건 간 차이가 잡음 바닥보다 작으면 양자화 효과로 보지 않는다.",
              "- 지연은 서버 GPU(RTX PRO 6000 Blackwell) 값이다. 스마트폰 지연이 아니다.",
              "- e04(임베딩 축소)는 2026-11-28에 Mobile 평가 뒤로 미뤘다. 끝난 run(grounding_score.json)이 없으면 절을 만들지 않는다. "
              "e04 문법 제약은 일반 JSON 문법(llama-cpp-python JSON_GBNF)이라 필드 구조까지 강제하지 않는다. "
              "필드가 빠진 출력은 여전히 파싱 실패로 센다.",
              "- QAT Mobile 절: 텍스트 가중치는 GGUF면 파일 크기, Mobile이면 safetensors에서 비전·오디오 타워를 뺀 텐서 합이다. "
              "기기 로드 메모리가 아니다(Gemma 문서의 LiteRT-LM 기준 E4B Mobile Text-only 2.2 GB, E2B 0.84 GB, PLE를 메모리에 다 올리지 않는 것으로 보인다).",
              "- Mobile run은 PC transformers(float32 dequant, 활성값 int8 SRQ 적용, KV 캐시 int8 scale은 무시)에서 돌렸다. "
              "기기 LiteRT-LM 출력과 같은지는 확인하지 않았다. 지연은 dequant 캐시·동시 실행 때문에 표에 넣지 않는다.",
              "- judge는 모델마다 다른 세션에서 채점했다. 같은 사례끼리 맞댄 부호 검정 p가 0.05보다 크면 차이를 단정하지 않는다.",
              "- Mobile(전체)은 Text-only와 출력이 글자 하나까지 같아 run을 남기지 않았다 (docs/decisions/2026-11-28-mobile-text-only-runs.md)."]
    return "\n".join(lines) + "\n"


def main() -> None:
    main_runs, reps, emb = collect()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(render(main_runs, reps, emb), encoding="utf-8")
    print(OUT.read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
