#!/usr/bin/env python3
"""주간 비교 judge 결과를 집계한다 (scripts/make_trend_judge_cases.py로 만든 묶음을 웹 judge에 채점받은 뒤).

judge 응답(배치마다 JSON 배열)을 <run>/judge_<모델 id>/judge_<모델 id>.json 하나에 이어 붙여 저장한 뒤 실행한다.
파싱 실패로 보내지 않은 사례(skipped.json)는 0점·5점 이하로 센다.

출력: judge_<모델 id>/judge_scores.json, judge_scores.md

사용: python scripts/score_trend_judge.py <run_dir>
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("run_dir", type=Path)
    a = p.parse_args()

    model = json.loads((a.run_dir / "manifest.json").read_text(encoding="utf-8"))["model"]["id"]
    d = a.run_dir / f"judge_{model}"
    cases = [json.loads(x) for x in (d / "cases.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    skipped = json.loads((d / "skipped.json").read_text(encoding="utf-8"))
    raw = json.loads((d / f"judge_{model}.json").read_text(encoding="utf-8"))
    got = {r["case_id"]: r for r in raw}
    missing = [c["case_id"] for c in cases if c["case_id"] not in got]
    extra = sorted(set(got) - {c["case_id"] for c in cases})
    if missing or extra:
        raise SystemExit(f"judge 결과와 사례가 맞지 않음: 빠짐 {missing}, 남음 {extra}")

    rows = []
    for c in cases:
        r = got[c["case_id"]]
        s = int(r["overall_score"])
        if not 1 <= s <= 10:
            raise SystemExit(f"{c['case_id']}: 점수 범위 밖 {s}")
        rows.append({"case_id": c["case_id"], "score": s, "trend_errors": r.get("trend_errors", []),
                     "trend_available": '"trend":' in c["analysis_context"], "reason": r.get("reason", "")})
    rows += [{"case_id": x["case_id"], "score": 0, "trend_errors": [], "trend_available": None,
              "reason": x["reason"]} for x in skipped]
    rows.sort(key=lambda r: r["case_id"])

    n = len(rows)
    scores = [r["score"] for r in rows]
    avail = [r for r in rows if r["trend_available"]]
    summary = {
        "model": model, "n": n, "skipped": len(skipped),
        "mean": round(sum(scores) / n, 2),
        "mean_trend_available": round(sum(r["score"] for r in avail) / max(len(avail), 1), 2),
        "le5_rate": round(sum(s <= 5 for s in scores) / n, 3),
        "score10_rate": round(sum(s == 10 for s in scores) / n, 3),
        "cases_with_trend_errors": sum(bool(r["trend_errors"]) for r in rows),
    }
    (d / "judge_scores.json").write_text(json.dumps({"summary": summary, "cases": rows}, ensure_ascii=False, indent=2)
                                         + "\n", encoding="utf-8")
    lines = [f"# 주간 비교 judge: {model}", "",
             f"- 사례 {n} (파싱 실패 {len(skipped)}, 0점으로 셈)",
             f"- 평균 {summary['mean']} / 10 (trend 있는 {len(avail)}건 평균 {summary['mean_trend_available']})",
             f"- 5점 이하 {summary['le5_rate']:.1%}, 10점 {summary['score10_rate']:.1%}",
             f"- trend 해석 오류가 있는 사례 {summary['cases_with_trend_errors']}", "",
             "| case | 점수 | trend 오류 | 이유 |", "| --- | --- | --- | --- |"]
    for r in rows:
        errs = " / ".join(r["trend_errors"]).replace("|", "\\|")
        lines.append(f"| {r['case_id']} | {r['score']} | {errs} | {r['reason'].replace('|', chr(92) + '|')} |")
    (d / "judge_scores.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()
