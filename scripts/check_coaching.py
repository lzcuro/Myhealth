"""코칭 실행 결과(run_coaching.py 출력)에 Eval-B 자동 검사를 적용한다. LLM 채점(금지 표현 포함)은 하지 않는다.

예:
  .venv/bin/python scripts/check_coaching.py data/interim/coaching_runs/<run>/

run 디렉터리의 <시나리오 이름>.json을 eval/eval_b/scenarios.jsonl의 name과 맞춘다. 시나리오에 없는 입력(실데이터)은 건너뛴다.
Analysis JSON은 각 기록의 input 경로에서 읽는다 (모델이 실제로 받은 입력).
결과는 run 디렉터리의 checks.json과 checks.md에 쓴다.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from baymax.eval.coaching_checks import check_scenario, grounding_score, passed  # noqa: E402

SCENARIOS = ROOT / "eval" / "eval_b" / "scenarios.jsonl"
COLUMNS = ("unsupported_numbers", "refs", "priority", "gap_dates", "insights")


def _mark(ok: bool) -> str:
    return "O" if ok else "**X**"


def _report(results: dict[str, dict[str, Any]], scenarios: dict[str, dict[str, Any]], score: dict[str, int]) -> str:
    lines = ["# Eval-B 자동 검사", "",
             f"**Grounding 점수: {score['score']} / {score['cases']}** (파싱 실패 {score['parse_failed']}건, "
             f"수치로 문장이 걸러진 건 {score['numbers_removed']}건을 1점씩 뺀다. docs/decisions/2026-11-23-grounding-score.md)", "",
             "O 통과, X 실패. 근거 없는 수치·insight 포함은 Grounding 통과본(post) 기준이다. 금지 표현은 LLM judge가 본다.", "",
             "| 시나리오 | 파싱 | " + " | ".join(COLUMNS) + " |", "| --- | --- | " + " | ".join("---" for _ in COLUMNS) + " |"]
    for name, r in results.items():
        if not r["parse_ok"]:
            lines.append(f"| {scenarios[name]['id']} {name} | **X** | " + " | ".join("-" for _ in COLUMNS) + " |")
            continue
        p = r["passed"]
        lines.append(f"| {scenarios[name]['id']} {name} | O | " + " | ".join(_mark(p[c]) for c in COLUMNS) + " |")
    for name, r in results.items():
        if not r["parse_ok"]:
            continue
        c, details = r["checks"], []
        cm = c["common"]
        if cm["unsupported_numbers_pre"]:
            n = cm["numbers_pre"]
            details.append(f"- 근거 없는 수치: 전 {cm['unsupported_numbers_pre']}/{n['checked']}, 후 {cm['unsupported_numbers_post']}")
        if cm["invalid_refs"] or cm["refs_not_in_context"]:
            details.append(f"- ref: 없는 ref {cm['invalid_refs']}, 컨텍스트 밖 ref {cm['refs_not_in_context']}")
        if not cm["priority_ok"]:
            details.append("- 추천 priority가 1부터 차례로 붙지 않았다")
        if cm["wrong_gap_dates"]:
            details.append(f"- 기록이 없거나 부족하다고 잘못 말한 날짜: {cm['wrong_gap_dates']}")
        for rid, ok in c["must_include_insights"]["post"].items():
            if not ok:
                pre = c["must_include_insights"]["pre"][rid]
                details.append(f"- insight 누락: {rid}" + (" (Grounding 전에는 있었다)" if pre else ""))
        if details:
            lines += ["", f"## {scenarios[name]['id']} {name}", "", *details]
    return "\n".join(lines) + "\n"


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("run_dir", type=Path)
    p.add_argument("--scenarios", type=Path, default=SCENARIOS)
    a = p.parse_args()

    scenarios = {s["name"]: s for s in map(json.loads, a.scenarios.read_text(encoding="utf-8").splitlines())}
    results: dict[str, dict[str, Any]] = {}
    records = []
    for path in sorted(a.run_dir.glob("*.json")):
        if path.stem not in scenarios:
            continue
        rec = json.loads(path.read_text(encoding="utf-8"))
        records.append(rec)
        if not rec.get("parse_ok"):
            results[path.stem] = {"parse_ok": False}
            continue
        analysis = json.loads((ROOT / rec["input"]).read_text(encoding="utf-8"))
        checks = check_scenario(scenarios[path.stem], rec["draft"], rec["grounded_draft"], analysis)
        results[path.stem] = {"parse_ok": True, "checks": checks, "passed": passed(checks)}

    score = grounding_score(records)
    (a.run_dir / "checks.json").write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (a.run_dir / "grounding_score.json").write_text(json.dumps(score, ensure_ascii=False) + "\n", encoding="utf-8")
    report = _report(results, scenarios, score)
    (a.run_dir / "checks.md").write_text(report, encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()
