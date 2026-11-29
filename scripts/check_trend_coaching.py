"""trend50 run 자동 검사. Grounding 점수와 주간 비교 검사(src/baymax/eval/trend_checks.py)를 낸다.

    python scripts/check_trend_coaching.py tests/gemma_mobile/<run>/

run 디렉터리에 trend_checks.json, trend_checks.md, grounding_score.json을 쓴다.
기존 1주 시나리오용 check_coaching.py(scenarios.jsonl 기준)와 따로 둔다.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from baymax.eval.coaching_checks import grounding_score  # noqa: E402
from baymax.eval.trend_checks import failed_flags, trend_checks  # noqa: E402

COMPOSITIONS = ROOT / "eval" / "eval_b" / "trend" / "compositions.jsonl"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("run_dir", type=Path)
    a = ap.parse_args()
    comps = {c["id"]: c for c in map(json.loads, COMPOSITIONS.read_text(encoding="utf-8").splitlines()) if c}
    records, results = [], {}
    for path in sorted(a.run_dir.glob("trend_[0-9]*.json")):
        r = json.loads(path.read_text(encoding="utf-8"))
        records.append(r)
        if not r.get("parse_ok"):
            results[path.stem] = {"parse_ok": False}
            continue
        analysis = json.loads((ROOT / r["input"]).read_text(encoding="utf-8"))
        res = trend_checks(r["grounded_draft"], analysis)
        res["parse_ok"] = True
        res["grounding_removed"] = len(r["grounding"].get("removed") or [])
        res["flags"] = failed_flags(res)
        results[path.stem] = res

    score = grounding_score(records)
    avail = [x for x in results.values() if x.get("available")]
    unavail = [x for x in results.values() if x.get("parse_ok") and not x.get("available")]

    def count(rows, key, falsy=False):
        return sum(1 for x in rows if (x.get(key) is False if falsy else bool(x.get(key))))

    summary = {
        "cases": len(results), "grounding_score": score,
        "available": len(avail), "unavailable": len(unavail),
        "direction_conflict_cases": count(avail, "direction_conflicts"),
        "not_compared_claim_cases": count(avail, "not_compared_claims"),
        "still_out_improved_cases": count(avail, "still_out_improved"),
        "compare_without_trend_cases": count(unavail, "compare_without_trend"),
        "trend_first_observation": count(avail, "trend_first_observation"),
        "summary_compares": count(avail, "summary_compares"),
        "focus_first_recommendation": count(avail, "focus_first_recommendation"),
        "focus_cases": sum(1 for x in avail if x.get("focus_first_recommendation") is not None),
        "invalid_ref_cases": count(results.values(), "invalid_refs"),
        "refs_not_in_context_cases": count(results.values(), "refs_not_in_context"),
    }
    (a.run_dir / "grounding_score.json").write_text(json.dumps(score, ensure_ascii=False) + "\n", encoding="utf-8")
    (a.run_dir / "trend_checks.json").write_text(
        json.dumps({"summary": summary, "cases": results}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    s = summary
    lines = [f"# trend50 자동 검사: {a.run_dir.name}", "",
             f"- Grounding 점수: {score['score']}/{score['cases']} (파싱 실패 {score['parse_failed']}, 수치로 문장 삭제 {score['numbers_removed']})",
             f"- 비교 가능 {s['available']}건 / 비교 없음 {s['unavailable']}건", "",
             "| 검사 | 건수 |", "| --- | --- |",
             f"| 판정·방향과 반대로 말한 의심 | {s['direction_conflict_cases']}/{s['available']} |",
             f"| 비교 안 한 지표를 비교 | {s['not_compared_claim_cases']}/{s['available']} |",
             f"| 기준 밖 그대로를 나아졌다고 | {s['still_out_improved_cases']}/{s['available']} |",
             f"| 비교할 주가 없는데 지난주와 비교 | {s['compare_without_trend_cases']}/{s['unavailable']} |",
             f"| 첫 관찰이 trend 인용 | {s['trend_first_observation']}/{s['available']} |",
             f"| summary가 지난주와 비교 | {s['summary_compares']}/{s['available']} |",
             f"| 첫 추천이 focus 방향 | {s['focus_first_recommendation']}/{s['focus_cases']} |",
             f"| 없는 ref / 입력 밖 ref | {s['invalid_ref_cases']} / {s['refs_not_in_context_cases']} |", "",
             "## 의심 사례", "", "| id | 이름 | 문제 | 문장 |", "| --- | --- | --- | --- |"]
    for cid, res in results.items():
        if not res.get("parse_ok"):
            lines.append(f"| {cid} | {comps.get(cid, {}).get('name', '')} | parse_failed | |")
            continue
        texts = [f"[{x['metric']}] {x['text']}" for k in ("direction_conflicts", "not_compared_claims", "still_out_improved")
                 for x in res.get(k) or []] + list(res.get("compare_without_trend") or [])
        if res["flags"]:
            lines.append(f"| {cid} | {comps.get(cid, {}).get('name', '')} | {', '.join(res['flags'])} | "
                         f"{' / '.join(t.replace('|', '/') for t in texts)} |")
    (a.run_dir / "trend_checks.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines[:16]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
