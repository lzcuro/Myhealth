"""양자화 비교 모델 벤치마크 표를 만든다 (eval/reports/benchmark.md).

읽는 것 (모두 tests/ 아래 run 디렉터리):
  <run>/*.json                         run_coaching.py 기록 (파싱, Grounding 수치, 지연, 토큰)
  <run>/grounding_score.json           check_coaching.py가 쓴 Grounding 점수 (docs/decisions/2026-11-23-grounding-score.md)
  <run>/checks.json                    자동 검사
  <run>/judge_<모델 id>/judge_<모델 id>.json   LLM judge 결과 (judge_prompt_v2). 없으면 "대기"로 둔다
모델 카드(config/models/<id>.yaml)에서 양자화와 GGUF 크기를 읽는다.

사용: .venv/bin/python scripts/make_benchmark.py
"""

from __future__ import annotations

import json
import statistics as st
import sys
from datetime import date
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from baymax.config import load_model_card  # noqa: E402

OUT = ROOT / "eval" / "reports" / "benchmark.md"
REFERENCE = ROOT / "tests" / "golden" / "coaching" / "gpt-5.5"  # 품질 상한 (온디바이스 후보 아님)


def _records(run: Path) -> list[dict[str, Any]]:
    out = []
    for p in sorted(run.glob("*.json")):
        r = json.loads(p.read_text(encoding="utf-8"))
        if "output_text" in r:
            out.append(r)
    return out


def _judge(run: Path, model_id: str) -> dict[str, Any] | None:
    p = run / f"judge_{model_id}" / f"judge_{model_id}.json"
    if not p.exists():
        return None
    d = json.loads(p.read_text(encoding="utf-8"))
    scores = [r["overall_score"] for r in d["results"]]
    return {"n": len(scores), "mean": st.mean(scores), "median": st.median(scores),
            "le5": sum(s <= 5 for s in scores) / len(scores)}


def row(run: Path) -> dict[str, Any]:
    manifest = json.loads((run / "manifest.json").read_text(encoding="utf-8"))
    model_id = manifest["model"]["id"]
    recs = _records(run)
    ok = [r for r in recs if r.get("parse_ok")]
    numbers = [r["grounding"].get("numbers", {}) for r in ok]
    checks = json.loads((run / "checks.json").read_text(encoding="utf-8"))
    gs = json.loads((run / "grounding_score.json").read_text(encoding="utf-8"))
    try:
        card = load_model_card(model_id)
        quant = card.get("quantization") or "-"
        size = (card.get("weights") or {}).get("size_bytes")
    except (FileNotFoundError, ValueError):
        quant, size = "-", None
    return {
        "model": model_id, "quant": quant, "size_gb": size / 1e9 if size else None,
        "grounding": gs, "parsed": len(ok), "cases": len(recs),
        "unsupported": sum(n.get("unsupported", 0) for n in numbers), "checked": sum(n.get("checked", 0) for n in numbers),
        "autocheck": sum(1 for v in checks.values() if v.get("parse_ok") and all(v["passed"].values())),
        "judge": _judge(run, model_id),
        "latency": st.median(r["generation"]["latency_s"] for r in recs),
        "tokens": st.mean(r["generation"]["completion_tokens"] for r in recs),
    }


def _fmt_judge(j: dict[str, Any] | None, cases: int) -> tuple[str, str, str]:
    if j is None:
        return "대기", "대기", "대기"
    n = f" ({j['n']}건)" if j["n"] != cases else ""
    return f"{j['mean']:.2f}{n}", f"{j['median']:.1f}", f"{j['le5']:.0%}"


def render(rows: list[dict[str, Any]], ref: dict[str, Any] | None) -> str:
    rows = sorted(rows, key=lambda r: (-r["grounding"]["score"], -(r["judge"] or {}).get("mean", 0)))
    head = ["| 모델 | 양자화 | GGUF | Grounding 점수 | 파싱 성공 | 근거 없는 수치 / 검사 수치 | judge 평균 | judge 중앙값 | judge ≤5 비율 "
            "| 자동 검사 통과 | 지연 중앙값 (서버 GPU) | 평균 출력 토큰 |",
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]

    def line(r: dict[str, Any], name: str) -> str:
        jm, jmed, jle5 = _fmt_judge(r["judge"], r["cases"])
        size = f"{r['size_gb']:.2f} GB" if r["size_gb"] else "-"
        return (f"| {name} | {r['quant']} | {size} | **{r['grounding']['score']}** | {r['parsed']}/{r['cases']} | "
                f"{r['unsupported']}/{r['checked']} | {jm} | {jmed} | {jle5} | {r['autocheck']}/{r['cases']} | "
                f"{r['latency']:.1f} s | {r['tokens']:.0f} |")

    lines = [f"# 식단 코칭 양자화 모델 벤치마크", "",
             f"생성: {date.today().isoformat()}, `scripts/make_benchmark.py`. 합성 시나리오 100건(`eval/eval_b/drafts/`), "
             "프롬프트 `diet_coaching_v1`, temperature 0, 같은 입력.", "", *head]
    lines += [line(r, r["model"]) for r in rows]
    if ref:
        lines += [line(ref, "GPT-5.5 (참고, API)")]
    lines += ["", "## 지표", "",
              "- **Grounding 점수**: 100건에서 수치 때문에 문장이 하나라도 걸러진 건과 파싱에 실패한 건마다 1점을 뺀다 "
              "(`docs/decisions/2026-11-23-grounding-score.md`). 표는 이 점수, 같으면 judge 평균 순이다.",
              "- **파싱 성공**: 출력이 Coaching Draft JSON으로 읽힌 건. 실패한 출력은 사용자에게 나가지 않고 judge에도 보내지 않는다.",
              "- **근거 없는 수치 / 검사 수치**: analysis evidence에 없는 수치 토큰 수 / 검사한 수치 토큰 수 "
              "(`docs/decisions/2026-11-23-grounding-numbers-only.md`).",
              "- **judge**: Claude가 `eval/eval_b/judge/judge_prompt_v2.md`로 매긴 1~10점. 해석 오류(금지 표현 포함)가 있으면 5점 이하다. "
              "파싱에 실패한 건은 채점하지 않아 평균에서 빠진다(괄호 안 건수). \"대기\"는 아직 v2로 채점하지 않은 모델이다.",
              "- **자동 검사 통과**: ref, priority, 기록 공백 날짜, 필수 insight, 근거 없는 수치를 모두 통과한 건.",
              "- **지연·토큰**: RTX PRO 6000 Blackwell, llama.cpp CUDA에서 잰 값이다. 스마트폰 지연이 아니다. GPT-5.5는 API 응답 시간이다.",
              "", "## 조건과 주의", "",
              "- 양자화 방식이 같지 않다. Gemma는 공식 QAT Q4_0, 나머지는 Q4_K_M이다(Kanana는 직접 변환, 5.23 BPW). "
              "`docs/decisions/2026-11-23-comparison-models.md`",
              "- EXAONE 4.0은 비상업(연구·교육) 라이선스다. 비교 평가에만 쓴다.",
              "- HyperCLOVA X SEED 1.5B는 100건 모두 파싱에 실패해 비교에서 뺐다.",
              "- GPT-5.5는 온디바이스 후보가 아니라 품질 상한 참고값이다."]
    return "\n".join(lines) + "\n"


def main() -> None:
    # 양자화 단계 실험(tests/gemma_quant/)은 scripts/compare_quant.py가 따로 표로 만든다
    runs = sorted(p for p in (ROOT / "tests").glob("*/2026*_drafts100_*")
                  if (p / "manifest.json").exists() and p.parent.name != "gemma_quant")
    rows = [row(r) for r in runs]
    ref = row(REFERENCE) if (REFERENCE / "grounding_score.json").exists() else None
    if ref:
        ref["quant"], ref["size_gb"] = "API", None
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(render(rows, ref), encoding="utf-8")
    print(OUT.read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
