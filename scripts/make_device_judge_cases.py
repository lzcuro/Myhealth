#!/usr/bin/env python3
"""S25 기기 출력과 PC 출력(재생 파일)을 같은 judge 지침으로 채점할 묶음을 만든다.

같은 시연(합성) 시나리오 8개에서
  - 기기: 앱 실행 기록(files/runs/*.json, `--ez batch_demos true` 일괄 실행). 사용자가 본 최종본(재생성 포함)을 채점한다.
  - PC: 앱 재생 파일(assets/replay/<id>.json)의 원문을 지금 Grounding으로 다시 거른 것. PC 평가처럼 재생성은 없다.
두 출력을 섞고 사례 id를 가려(blind) 한 묶음으로 만든다. 어느 쪽인지는 key.json에만 적는다.

외부 judge(웹 GPT)로 보내는 범위는 make_trend_judge_cases.py와 같다(2026-11-10-llm-judge-web-gpt-synthetic-only.md):
합성 시나리오만 받는다. 실행 기록에 demo_id가 없거나(실데이터) 시연 시나리오 목록 밖이면 멈춘다.

출력 (<out>/): manifest.json, preamble.md, cases.jsonl, batch_XX.md, key.json, compare.md, device_runs/(기록 사본)

사용: python scripts/make_device_judge_cases.py <기기 기록 디렉터리> --out <dir> [--per-batch 4] [--seed 0]
  기기 기록 가져오기: adb exec-out run-as com.baymax.demo cat files/runs/<파일>.json > <디렉터리>/<파일>.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from make_judge_cases import CONTEXT_MARK, _dump, _scenario, case_text, load_scenarios  # noqa: E402
from make_trend_judge_cases import JUDGE_PROMPTS, load_compositions, trend_focus  # noqa: E402

from baymax.agent.coaching import build_messages, prompt_files  # noqa: E402
from baymax.agent.parse import ParseError, parse_coaching_draft  # noqa: E402
from baymax.grounding import validate_evidence  # noqa: E402

APP = ROOT / "android" / "baymax-demo" / "app" / "src" / "main"
REPLAY = APP / "assets" / "replay"
DEMOS = ("trend_032", "trend_002", "trend_009", "trend_012", "trend_029", "trend_037", "trend_036", "trend_048")


_WHOLE_FLOAT = re.compile(r"(?<=[\[,:])(-?\d+)\.0(?=[,\]}])")


def _same_prompt(a: str, b: str) -> bool:
    """앱 기록의 analysis는 Android org.json을 거쳐 100.0이 100으로 바뀐다(이전 기록). 그 차이만 같게 본다."""
    def norm(x: str) -> str:
        return _WHOLE_FLOAT.sub(lambda m: m.group(1), x)

    return a == b or norm(a) == norm(b)


def _analysis(r: dict) -> dict:
    """analysis_json(원문 문자열)이 있으면 그것을, 없으면 org.json을 거친 analysis를 쓴다."""
    return json.loads(r["analysis_json"]) if "analysis_json" in r else r["analysis"]


def _sha(paths) -> str:
    return hashlib.sha256(b"".join(Path(p).read_bytes() for p in paths)).hexdigest()


def load_device_runs(d: Path) -> dict[str, dict]:
    """시나리오마다 가장 늦은 기기(LiteRT-LM) 기록."""
    out: dict[str, tuple[str, dict]] = {}
    for f in sorted(d.glob("*.json")):
        r = json.loads(f.read_text(encoding="utf-8"))
        demo = r.get("demo_id")
        if not demo:
            raise SystemExit(f"{f.name}: demo_id 없음 — 실데이터 기록일 수 있다. 외부 judge로 보내지 않는다")
        if demo not in DEMOS or not str(r.get("source", "")).startswith("시연"):
            raise SystemExit(f"{f.name}: 시연 시나리오가 아님 ({demo}, {r.get('source')})")
        if r.get("llm_mode") != "DEVICE" or not ("analysis" in r or "analysis_json" in r):
            continue
        if demo not in out or f.name > out[demo][0]:
            out[demo] = (f.name, r)
    return {k: v[1] | {"_file": v[0]} for k, v in out.items()}


def pc_output(demo: str, analysis: dict) -> dict:
    rep = json.loads((REPLAY / f"{demo}.json").read_text(encoding="utf-8"))
    rec = {"output_text": rep["output_text"], "run_id": rep.get("run_id"), "model": rep.get("model"),
           "prompt_version": rep.get("prompt_version"), "completion_tokens": rep.get("completion_tokens")}
    try:
        draft = parse_coaching_draft(rep["output_text"])
    except (ParseError, ValueError) as e:
        return rec | {"ok": False, "error": f"parse_failed: {e}"}
    grounded, report = validate_evidence(draft, analysis)
    return rec | {"ok": True, "draft": grounded,
                  "grounding": {"status": report.status, "removed": [x["text"] for x in report.removed],
                                "numbers_checked": report.numbers_checked, "numbers_unsupported": report.numbers_unsupported}}


def _draft_md(d: dict | None) -> list[str]:
    if not d:
        return ["(채점 대상 없음: 파싱 실패 또는 요약이 빔)"]
    lines = [f"**요약** {d.get('summary') or '(비어 있음)'}", ""]
    for o in d.get("observations", []):
        lines.append(f"- **{o.get('title', '')}** {o.get('claim', '')}")
    lines.append("")
    for i, r in enumerate(d.get("recommendations", []), 1):
        lines.append(f"{i}. {r.get('action', '')}")
    return lines


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("device_runs", type=Path)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--per-batch", type=int, default=4)
    p.add_argument("--seed", type=int, default=0)
    a = p.parse_args()

    runs = load_device_runs(a.device_runs)
    missing = [d for d in DEMOS if d not in runs]
    if missing:
        print(f"기기 기록이 없는 시나리오: {missing}", file=sys.stderr)
    drafts, comps = load_scenarios(), load_compositions()

    cases, compare, key, skipped, sys_prompts, meta = [], [], {}, [], set(), {}
    for demo in [d for d in DEMOS if d in runs]:
        r = runs[demo]
        analysis = _analysis(r)
        version = r["prepared"]["prompt_version"]
        sys_msg, user_msg = build_messages(analysis, version)
        # 앱이 모델에 준 입력과 지금 PC 코드가 만드는 입력이 같아야 PC 출력과 비교할 수 있다
        if not _same_prompt(user_msg["content"], r["prepared"]["user"]) or sys_msg["content"] != r["prepared"]["system"]:
            raise SystemExit(f"{demo}: 앱 입력과 PC 프롬프트가 다름 — 앱 빌드 뒤 프롬프트·엔진이 바뀌었다")
        ctx = user_msg["content"].split(CONTEXT_MARK, 1)[1].strip()
        sys_prompts.add(sys_msg["content"])

        comp = comps[demo]
        w0 = drafts[comp["weeks"][-1]]
        base = _scenario(w0)
        focus_text = (analysis.get("trend") or {}).get("focus")
        scenario = {"id": demo, "intent": comp["intent"], "must_include_insights": base["must_include_insights"],
                    "forbidden": base["forbidden"],
                    "judge_focus": trend_focus(analysis["trend"], focus_text) + [f"이번 주 관찰: {x}" for x in base["judge_focus"]]}

        fin = r["finished"]
        dev_draft = fin.get("draft") if fin.get("ok") and (fin.get("draft") or {}).get("summary") else None
        pc = pc_output(demo, analysis)
        pc_draft = pc.get("draft") if pc.get("ok") and (pc.get("draft") or {}).get("summary") else None
        meta[demo] = {"device_file": r["_file"], "device_backend": r["backend"],
                      "device_generate_s": [round(x.get("generate_s", 0), 1) for x in r.get("attempts", [])],
                      "device_retry": [x.get("reason") for x in r.get("attempts", [])[1:]],
                      "device_grounding": fin.get("grounding"), "device_error": fin.get("error"),
                      "pc_run": pc.get("run_id"), "pc_grounding": pc.get("grounding"), "pc_error": pc.get("error")}
        for src, d in (("device", dev_draft), ("pc", pc_draft)):
            if d is None:
                skipped.append({"scenario": demo, "source": src, "reason": "parse_failed_or_empty"})
                continue
            cases.append({"scenario": scenario, "analysis_context": ctx, "coaching_output": d, "_src": src})
        compare.append((demo, comp.get("name", ""), dev_draft, pc_draft, meta[demo]))

    rng = random.Random(a.seed)
    rng.shuffle(cases)
    for i, c in enumerate(cases, 1):
        cid = f"c{i:02d}"
        key[cid] = {"scenario": c["scenario"]["id"], "source": c.pop("_src")}
        c["case_id"] = cid
        c["name"] = c["scenario"]["id"]

    out = a.out
    if out.exists():
        for old in out.glob("batch_*.md"):
            old.unlink()
    out.mkdir(parents=True, exist_ok=True)
    (out / "device_runs").mkdir(exist_ok=True)
    for demo in runs:
        shutil.copy2(a.device_runs / runs[demo]["_file"], out / "device_runs" / runs[demo]["_file"])

    if len(sys_prompts) != 1:
        trend_sys = [s for s in sys_prompts if "trend" in s or "지난주" in s]
        sys_prompts = {trend_sys[0]} if trend_sys else {sorted(sys_prompts)[0]}
    guide = "\n\n".join(x.read_text(encoding="utf-8").rstrip() for x in JUDGE_PROMPTS)
    preamble = (guide + "\n\n<coaching_system_prompt>\n" + sys_prompts.pop().strip()
                + "\n</coaching_system_prompt>\n\n"
                + "같은 시나리오에 출력이 두 개씩 섞여 있다(서로 다른 실행). 사례마다 따로 채점하고 서로 비교하지 않는다.\n\n"
                + "지침을 이해했으면 \"준비됨\"이라고만 답하라. 사례는 다음 메시지부터 보낸다.\n")
    (out / "preamble.md").write_text(preamble, encoding="utf-8")
    with (out / "cases.jsonl").open("w", encoding="utf-8") as fh:
        for c in cases:
            fh.write(_dump(c) + "\n")
    n = a.per_batch
    for i in range(0, len(cases), n):
        chunk = cases[i:i + n]
        head = f"사례 {len(chunk)}건이다. 입력 순서대로 JSON 배열 하나로 채점하라.\n\n"
        (out / f"batch_{i // n + 1:02d}.md").write_text(head + "\n\n".join(map(case_text, chunk)) + "\n", encoding="utf-8")
    (out / "key.json").write_text(json.dumps({"cases": key, "skipped": skipped}, ensure_ascii=False, indent=2), encoding="utf-8")

    md = ["# S25 기기 출력 vs PC 출력 (시연 시나리오)", "",
          "judge 묶음은 두 출력을 섞고 id를 가렸다. 어느 쪽인지는 `key.json`. 아래는 사람이 나란히 읽기 위한 것.", "",
          "| 시나리오 | 기기 생성(초) | 기기 재생성 | 기기 Grounding | PC Grounding |", "|---|---|---|---|---|"]
    for demo, _, _, _, m in compare:
        g = lambda x, e: (f"{x['status']} ({x['numbers_unsupported']}/{x['numbers_checked']})" if x else (e or "-"))  # noqa: E731
        md.append(f"| {demo} | {' + '.join(map(str, m['device_generate_s']))} | {', '.join(m['device_retry']) or '-'} "
                  f"| {g(m['device_grounding'], m['device_error'])} | {g(m['pc_grounding'], m['pc_error'])} |")
    md.append("")
    for demo, name, dev, pc, m in compare:
        md += [f"## {demo} · {name}", "", "### 기기 (S25, LiteRT-LM)", "", *_draft_md(dev), "",
               "### PC (재생 파일)", "", *_draft_md(pc), ""]
    (out / "compare.md").write_text("\n".join(md), encoding="utf-8")

    manifest = {
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "device": {"model_file": "gemma-4-E4B-it.litertlm", "runtime": "LiteRT-LM 0.20.0 (Android)",
                   "backends": sorted({m["device_backend"] for m in meta.values()})},
        "pc_replay": {"runs": sorted({str(m["pc_run"]) for m in meta.values()})},
        "prompt_version": sorted({runs[d]["prepared"]["prompt_version"] for d in runs}),
        "prompt_sha256": _sha(prompt_files(next(iter(runs.values()))["prepared"]["prompt_version"])),
        "judge_prompts": [str(x.relative_to(ROOT)) for x in JUDGE_PROMPTS],
        "seed": a.seed, "cases": len(cases), "skipped": skipped, "scenarios": meta,
    }
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"cases {len(cases)} (blind), skipped {len(skipped)}, batches {-(-len(cases) // n)} -> {out}")


if __name__ == "__main__":
    main()
