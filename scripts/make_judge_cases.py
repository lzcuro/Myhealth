#!/usr/bin/env python3
"""코칭 run 출력을 LLM judge 입력으로 묶는다 (eval/eval_b/judge/judge_prompt_v2.md 형식).

v2는 Grounding이 수치만 보게 되면서(2026-11-23) 뜻 오류를 judge의 해석 항목으로 옮긴 판이다. v1 점수와 섞어 비교하지 않는다.

외부로 보내는 범위는 docs/decisions/2026-11-10-llm-judge-web-gpt-synthetic-only.md를 따른다.
합성 시나리오(eval/eval_b/drafts)의 출력만 받고, 사례마다 다음 셋만 넣는다.
  - scenario: id, intent, must_include_insights, forbidden(채점하는 금지 표현 코드), judge_focus
  - analysis_context: 모델이 받은 분석 요약 (llm_input.json의 user 메시지)
  - coaching_output: grounded_draft (사용자에게 보이는 최종본)
모델 이름·양자화 수준·생성 로그·Grounding 리포트·analysis.json 전체는 넣지 않는다.

출력 (<run>/judge_<모델 id>/, 예: judge_gemma4-e4b-q4. 모델 id는 manifest.json에서 읽는다):
  preamble.md       첫 메시지: 채점 지침 + 코칭 시스템 프롬프트
  cases.jsonl       사례별 구조화 입력 (API 호출용)
  batch_XX.md       웹에 붙여 넣을 묶음 (--per-batch 건씩)
  skipped.json      파싱 실패 등으로 보내지 않은 사례 (judge 없이 실패로 센다)

사용: python scripts/make_judge_cases.py data/interim/coaching_runs/<run> [--per-batch 5]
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

from baymax.agent.coaching import build_messages, prompt_files  # noqa: E402
from baymax.eval.coaching_checks import OPTIONAL_FORBIDDEN  # noqa: E402

DRAFTS = ROOT / "eval" / "eval_b" / "drafts"
JUDGE_PROMPT = ROOT / "eval" / "eval_b" / "judge" / "judge_prompt_v2.md"
SCENARIO_KEYS = ("id", "intent", "must_include_insights", "forbidden", "judge_focus")
CONTEXT_MARK = "분석 요약:\n"


def _scenario(s: dict) -> dict:
    """judge에 보내는 시나리오. 세지 않는 금지 코드(causal_claim)는 뺀다."""
    out = {k: s[k] for k in SCENARIO_KEYS}
    out["forbidden"] = [c for c in s["forbidden"] if c not in OPTIONAL_FORBIDDEN]
    return out


def _dump(obj) -> str:
    return json.dumps(obj, ensure_ascii=False)


def load_scenarios() -> dict[str, dict]:
    out = {}
    for line in (DRAFTS / "scenarios.jsonl").read_text(encoding="utf-8").splitlines():
        if line.strip():
            s = json.loads(line)
            out[s["fixture"].split("/")[0]] = s
    return out


def llm_messages(name: str, version: str = "diet_coaching_v1") -> tuple[str, str]:
    """모델이 받은 시스템 프롬프트와 분석 요약. v1은 drafts의 llm_input.json, 다른 버전은 지금 코드로 다시 만든다."""
    if version == "diet_coaching_v1":
        sys_msg, user_msg = json.loads((DRAFTS / name / "llm_input.json").read_text(encoding="utf-8"))[:2]
    else:
        analysis = json.loads((DRAFTS / name / "analysis.json").read_text(encoding="utf-8"))
        sys_msg, user_msg = build_messages(analysis, version)
    assert sys_msg["role"] == "system" and user_msg["role"] == "user", name
    body = user_msg["content"]
    if CONTEXT_MARK not in body:
        raise ValueError(f"{name}: 분석 요약 표시를 찾지 못함")
    return sys_msg["content"], body.split(CONTEXT_MARK, 1)[1].strip()


def case_text(c: dict) -> str:
    return "\n".join([
        f'<case id="{c["case_id"]}">',
        f"<scenario>{_dump(c['scenario'])}</scenario>",
        f"<analysis_context>{c['analysis_context']}</analysis_context>",
        f"<coaching_output>{_dump(c['coaching_output'])}</coaching_output>",
        "</case>",
    ])


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("run_dir", type=Path)
    p.add_argument("--per-batch", type=int, default=5)
    a = p.parse_args()

    scen = load_scenarios()
    manifest = json.loads((a.run_dir / "manifest.json").read_text(encoding="utf-8"))
    run_at = datetime.fromisoformat(manifest["created_at"]).timestamp()
    version = manifest["prompt_version"]
    if version != "diet_coaching_v1":
        now = hashlib.sha256(b"".join(x.read_bytes() for x in prompt_files(version))).hexdigest()
        if now != manifest["prompt_sha256"]:
            raise SystemExit(f"{version} 프롬프트 파일이 run 뒤에 바뀜 — 모델이 받은 입력과 다를 수 있다")
    cases, skipped, sys_prompts = [], [], set()
    for f in sorted(a.run_dir.glob("*.json")):
        if f.name in ("manifest.json", "checks.json", "grounding_score.json"):
            continue
        r = json.loads(f.read_text(encoding="utf-8"))
        if "output_text" not in r:
            continue
        name = Path(r["input"]).parent.name
        if Path(r["input"]).parent.parent.resolve() != DRAFTS.resolve():
            raise SystemExit(f"{f.name}: 합성 시나리오(eval/eval_b/drafts)가 아닌 입력 — 외부 judge로 보내지 않는다")
        s = scen[name]
        src_file = "llm_input.json" if version == "diet_coaching_v1" else "analysis.json"
        if (DRAFTS / name / src_file).stat().st_mtime > run_at:
            raise SystemExit(f"{name}: {src_file}이 run({manifest['created_at']}) 뒤에 바뀜 — 모델이 받은 입력과 다를 수 있다")
        sys_p, ctx = llm_messages(name, version)
        sys_prompts.add(sys_p)
        out = r.get("grounded_draft")
        if not r.get("parse_ok") or not out:
            skipped.append({"case_id": s["id"], "name": name, "reason": "parse_failed" if not r.get("parse_ok") else "no_output"})
            continue
        cases.append({"case_id": s["id"], "name": name,
                      "scenario": _scenario(s),
                      "analysis_context": ctx, "coaching_output": out})
    if len(sys_prompts) != 1:
        raise SystemExit(f"코칭 시스템 프롬프트가 {len(sys_prompts)}종 — 한 run은 한 프롬프트여야 한다")
    cases.sort(key=lambda c: c["case_id"])

    out_dir = a.run_dir / f"judge_{manifest['model']['id']}"
    out_dir.mkdir(exist_ok=True)
    for old in out_dir.glob("batch_*.md"):
        old.unlink()
    preamble = (JUDGE_PROMPT.read_text(encoding="utf-8").rstrip() + "\n\n<coaching_system_prompt>\n"
                + sys_prompts.pop().strip() + "\n</coaching_system_prompt>\n\n"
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
