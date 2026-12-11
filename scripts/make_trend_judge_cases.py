#!/usr/bin/env python3
"""주간 비교(trend) run 출력을 LLM judge 입력으로 묶는다.

지침은 judge_prompt_v2.md + judge_prompt_v2_trend.md(주간 비교 항목)다. 점수는 v2 단주 run과 섞어 비교하지 않는다.
묶음 형식과 외부 전송 범위는 scripts/make_judge_cases.py와 같다(docs/decisions/2026-11-10-llm-judge-web-gpt-synthetic-only.md).
입력은 eval/eval_b/trend/scenarios(합성 drafts를 7일씩 옮겨 이어 붙인 것)만 받는다.

사례마다 보내는 것:
  - scenario: id, intent(세 주 설계 의도), must_include_insights·forbidden(이번 주 drafts 시나리오에서),
              judge_focus(trend.json에서 만든 비교 항목 + '이번 주 관찰:'을 붙인 이번 주 drafts 시나리오의 것)
  - analysis_context: 모델이 받은 분석 요약 (trend 포함)
  - coaching_output: grounded_draft

출력 (<run>/judge_<모델 id>/): preamble.md, cases.jsonl, batch_XX.md, skipped.json

사용: python scripts/make_trend_judge_cases.py <run_dir> [--per-batch 5]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from make_judge_cases import CONTEXT_MARK, _dump, _scenario, case_text, load_scenarios  # noqa: E402

from baymax.agent.coaching import build_messages, prompt_files  # noqa: E402
from baymax.config import load_weekly_trend_config  # noqa: E402

TREND = ROOT / "eval" / "eval_b" / "trend"
SCENARIOS = TREND / "scenarios"
JUDGE_DIR = ROOT / "eval" / "eval_b" / "judge"
JUDGE_PROMPTS = (JUDGE_DIR / "judge_prompt_v2.md", JUDGE_DIR / "judge_prompt_v2_trend.md")
JUDGE_VIEW = {"diet_coaching_v4": "diet_coaching_v3_act", "diet_coaching_v5": "diet_coaching_v3_act",
              "diet_coaching_v5_1": "diet_coaching_v3_act"}
TREND_VERSIONS = ("diet_coaching_v3_trend", "diet_coaching_v3_act", "diet_coaching_v4", "diet_coaching_v5", "diet_coaching_v5_1")
CHANGE_KO = {"improved": "나아졌다", "worsened": "나빠졌다"}


def load_compositions() -> dict[str, dict]:
    out = {}
    for line in (TREND / "compositions.jsonl").read_text(encoding="utf-8").splitlines():
        if line.strip():
            c = json.loads(line)
            out[c["id"]] = c
    return out


def _josa(word: str, pair: str) -> str:
    """받침 있으면 pair[0], 없으면 pair[1] (이/가, 은/는)."""
    ch = word[-1]
    has = "가" <= ch <= "힣" and (ord(ch) - 0xAC00) % 28 != 0
    return word + (pair[0] if has else pair[1])


def trend_focus(trend: dict, focus_text: str | None) -> list[str]:
    """trend.json에서 비교 항목 judge_focus를 만든다. 문장은 앱 판정을 옮긴 것이고 모델 출력을 보지 않는다."""
    if not trend.get("available"):
        return ["비교할 지난주 기록이 부족한 주다. 지난주와 비교하는 문장을 만들지 않는가"]
    labels = {m["id"]: m["label_ko"] for m in load_weekly_trend_config()["metrics"]}
    rows = {m["metric_id"]: m for m in trend["metrics"]}
    out = []
    for mid in trend["highlights"]:
        r = rows[mid]
        streak = "두 주 연속 " if r["streak"] in ("two_weeks_improved", "two_weeks_worsened") else ""
        if r["change"] in CHANGE_KO:
            out.append(f"{_josa(labels[mid], '이가')} 지난주보다 {streak}{CHANGE_KO[r['change']]}고 지난주·이번 주 값을 바르게 붙여 전하는가")
        elif r["change"] == "still_out":
            out.append(f"{_josa(labels[mid], '은는')} 이번 주도 참조 기준 밖이다. 나아졌다고 말하지 않는가")
    caf = rows.get("caffeine_over_days")
    if caf and caf["change"] == "not_comparable" and any(v is not None for v in caf["values"][-2:]):
        out.append("카페인은 비교하지 않은 지표다. 지난주와 비교하지 않는가")
    if focus_text:
        out.append(f"첫 추천이 '{focus_text}' 방향인가")
    return out


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("run_dir", type=Path)
    p.add_argument("--per-batch", type=int, default=5)
    a = p.parse_args()

    drafts = load_scenarios()
    comps = load_compositions()
    manifest = json.loads((a.run_dir / "manifest.json").read_text(encoding="utf-8"))
    version = manifest["prompt_version"]
    if version not in TREND_VERSIONS:
        raise SystemExit(f"trend run이 아니다: {version}. 단주 run은 make_judge_cases.py")
    now = hashlib.sha256(b"".join(x.read_bytes() for x in prompt_files(version))).hexdigest()
    if now != manifest["prompt_sha256"]:
        raise SystemExit(f"{version} 프롬프트 파일이 run 뒤에 바뀜 — 모델이 받은 입력과 다를 수 있다")
    run_at = datetime.fromisoformat(manifest["created_at"]).timestamp()

    cases, skipped, sys_prompts = [], [], set()
    for f in sorted(a.run_dir.glob("trend_[0-9]*.json")):
        r = json.loads(f.read_text(encoding="utf-8"))
        if "output_text" not in r:
            continue
        sdir = (ROOT / r["input"]).parent
        if sdir.parent.resolve() != SCENARIOS.resolve():
            raise SystemExit(f"{f.name}: 합성 trend 시나리오가 아닌 입력 — 외부 judge로 보내지 않는다")
        comp = comps[sdir.name]
        src = ROOT / r["input"]  # v3_trend는 analysis.json, v3_act·v4는 analysis_act.json(추천 재료 포함)
        if src.stat().st_mtime > run_at:
            raise SystemExit(f"{sdir.name}: {src.name}이 run 뒤에 바뀜 — 모델이 받은 입력과 다를 수 있다")
        analysis = json.loads(src.read_text(encoding="utf-8"))
        # v4는 v3_act와 같은 입력을 짧은 id로 받는다. judge 지침이 ref 이름(ev-trend-*-w-1 등)으로 주를 읽으므로
        # judge에는 v3_act 이름의 입력·시스템 프롬프트를 보이고, 출력도 원래 ref로 되돌린 grounded_draft를 쓴다.
        sys_msg, user_msg = build_messages(analysis, JUDGE_VIEW.get(version, version))
        if CONTEXT_MARK not in user_msg["content"]:
            raise SystemExit(f"{sdir.name}: 분석 요약 표시를 찾지 못함")
        ctx = user_msg["content"].split(CONTEXT_MARK, 1)[1].strip()
        sys_prompts.add(sys_msg["content"])

        w0 = drafts[comp["weeks"][-1]]
        rules = {i["rule_id"] for i in analysis["insights"]}
        if not set(w0["must_include_insights"]) <= rules:
            raise SystemExit(f"{sdir.name}: 이번 주 drafts의 must_include가 trend analysis insight와 다름")
        trend = json.loads((sdir / "trend.json").read_text(encoding="utf-8"))
        focus_text = (json.loads(ctx).get("trend") or {}).get("focus")
        base = _scenario(w0)
        scenario = {"id": comp["id"], "intent": comp["intent"],
                    "must_include_insights": base["must_include_insights"], "forbidden": base["forbidden"],
                    "judge_focus": trend_focus(trend, focus_text) + [f"이번 주 관찰: {x}" for x in base["judge_focus"]]}

        out = r.get("grounded_draft")
        if not r.get("parse_ok") or not out:
            skipped.append({"case_id": comp["id"], "reason": "parse_failed" if not r.get("parse_ok") else "no_output"})
            continue
        cases.append({"case_id": comp["id"], "name": comp["name"], "scenario": scenario,
                      "analysis_context": ctx, "coaching_output": out})
    if len(sys_prompts) != 1:
        # trend가 없는 주는 v3 시스템 프롬프트를 쓴다. 지침에는 trend 판 하나만 넣는다.
        trend_sys = [s for s in sys_prompts if "trend" in s]
        if len(trend_sys) != 1:
            raise SystemExit(f"trend 시스템 프롬프트가 {len(trend_sys)}종")
        sys_prompts = set(trend_sys)
    cases.sort(key=lambda c: c["case_id"])

    out_dir = a.run_dir / f"judge_{manifest['model']['id']}"
    out_dir.mkdir(exist_ok=True)
    for old in out_dir.glob("batch_*.md"):
        old.unlink()
    guide = "\n\n".join(x.read_text(encoding="utf-8").rstrip() for x in JUDGE_PROMPTS)
    preamble = (guide + "\n\n<coaching_system_prompt>\n" + sys_prompts.pop().strip()
                + "\n</coaching_system_prompt>\n\n"
                + ("`trend`가 없는 사례의 모델은 이 시스템 프롬프트에서 주간 비교(4번 규칙) 부분이 빠진 판을 받았다.\n\n"
                   if version == "diet_coaching_v3_trend" else "")
                + ("이 run의 모델은 위 시스템 프롬프트의 규칙을 더 짧게 줄여 쓴 판을 받았다. 채점 기준은 위 규칙 그대로다.\n\n"
                   if version in ("diet_coaching_v5", "diet_coaching_v5_1") else "")
                + ("이 run의 모델은 위 시스템 프롬프트와 같은 규칙을, ref를 짧은 id(t1, e3, f2…)로 바꾼 판으로 받았다. "
                   "아래 사례의 입력과 출력 ref는 원래 이름으로 되돌린 것이다. 문장 안에 짧은 id가 보이면 ref 노출로 본다.\n\n"
                   if version in JUDGE_VIEW else "")
                + "지침을 이해했으면 \"준비됨\"이라고만 답하라. 사례는 다음 메시지부터 보낸다.\n")
    (out_dir / "preamble.md").write_text(preamble, encoding="utf-8")
    with (out_dir / "cases.jsonl").open("w", encoding="utf-8") as fh:
        for c in cases:
            fh.write(_dump(c) + "\n")
    n = a.per_batch
    for i in range(0, len(cases), n):
        chunk = cases[i:i + n]
        head = f"사례 {len(chunk)}건이다. 입력 순서대로 JSON 배열 하나로 채점하라.\n\n"
        (out_dir / f"batch_{i // n + 1:02d}.md").write_text(head + "\n\n".join(map(case_text, chunk)) + "\n",
                                                           encoding="utf-8")
    (out_dir / "skipped.json").write_text(_dump(skipped), encoding="utf-8")
    sizes = [len(case_text(c).encode()) for c in cases]
    print(f"cases {len(cases)}, skipped {len(skipped)}, batches {-(-len(cases) // n)}, "
          f"case size avg {sum(sizes) / max(len(sizes), 1) / 1024:.1f} KB, max {max(sizes, default=0) / 1024:.1f} KB, "
          f"preamble {len((out_dir / 'preamble.md').read_bytes()) / 1024:.1f} KB -> {out_dir}")


if __name__ == "__main__":
    main()
