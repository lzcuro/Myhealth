"""Analysis JSON으로 코칭 초안을 생성하고, 파싱·Grounding 결과까지 저장한다. 출력 확인용이며 채점은 하지 않는다.

예:
  # 합성 시나리오 전부
  .venv/bin/python scripts/run_coaching.py --model gemma4-e4b-q4
  # 실데이터 분석 결과 하나
  .venv/bin/python scripts/run_coaching.py --model gemma4-e4b-q4 --inputs data/interim/diet_analysis_2026-10-21_2026-10-27.json

결과는 data/interim/coaching_runs/<YYYYMMDD>_<모델>_<백엔드>_<프롬프트>_fs0[_json]/ 에 쓴다 (gitignore).
  manifest.json      모델 해시, 백엔드·생성 설정, git commit
  <입력 이름>.json   프롬프트 토큰 수, 지연시간, 원문 출력, 파싱 결과, Grounding 보고서와 통과본
  summary.md         사람이 읽는 요약
실데이터 출력은 개인 건강 기록에서 나온 문장이므로 이 디렉터리 밖으로 옮기지 않는다.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from baymax.agent.adapters import get_adapter  # noqa: E402
from baymax.agent.backends import GenerationConfig, load_backend  # noqa: E402
from baymax.agent.coaching import (PROMPT_VERSION, PROMPT_VERSIONS, build_messages, prompt_files,  # noqa: E402
                                   restore_draft_refs)
from baymax.agent.parse import ParseError, parse_coaching_draft  # noqa: E402
from baymax.config import load_model_card  # noqa: E402
from baymax.grounding import count_unsupported_numbers, validate_evidence  # noqa: E402

SYNTHETIC = ROOT / "eval" / "eval_b" / "fixtures"


def _git_commit() -> str | None:
    try:
        out = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True)
        dirty = subprocess.run(["git", "status", "--porcelain"], cwd=ROOT, capture_output=True, text=True).stdout
        return out.stdout.strip() + ("-dirty" if dirty.strip() else "")
    except (OSError, subprocess.CalledProcessError):
        return None


def _input_name(path: Path) -> str:
    return path.parent.name if path.name in ("analysis.json", "analysis_act.json") else path.stem


def run_one(path: Path, backend, adapter, gen: GenerationConfig, thinking: bool,
            version: str = PROMPT_VERSION) -> dict[str, Any]:
    analysis = json.loads(path.read_text(encoding="utf-8"))
    prompt = adapter.render(build_messages(analysis, version), add_bos=not backend.adds_bos, thinking=thinking)
    result = backend.generate(prompt, gen)
    text = adapter.clean_output(result.text)
    record: dict[str, Any] = {"input": str(path.relative_to(ROOT) if path.is_relative_to(ROOT) else path),
                              "generation": result.to_dict(), "output_text": text}
    return check(record, analysis, version)


def check(record: dict[str, Any], analysis: dict[str, Any], version: str = PROMPT_VERSION) -> dict[str, Any]:
    """record["output_text"]를 파싱하고 Grounding을 적용한다. 이전 결과 필드는 덮어쓴다.

    v4는 별칭 ref를 원래 ref로 되돌린 뒤 검사한다. 모델이 쓴 별칭 그대로의 초안은 draft_raw_refs에 남긴다."""
    for k in ("parse_error", "draft", "draft_raw_refs", "unsupported_numbers", "grounding", "grounded_draft"):
        record.pop(k, None)
    try:
        draft = parse_coaching_draft(record["output_text"])
    except ParseError as e:
        record.update(parse_ok=False, parse_error=str(e))
        return record
    restored = restore_draft_refs(draft, analysis, version)
    if restored is not draft:
        record["draft_raw_refs"] = draft
        draft = restored
    grounded, report = validate_evidence(draft, analysis)
    record.update(parse_ok=True, draft=draft, unsupported_numbers=count_unsupported_numbers(draft, analysis),
                  grounding={"status": report.status, "removed": report.removed, "modified": report.modified,
                             "numbers": {"checked": report.numbers_checked, "unsupported": report.numbers_unsupported}},
                  grounded_draft=grounded,
                  final_counts={"observations": [len(draft["observations"]), len(grounded["observations"])],
                                "recommendations": [len(draft["recommendations"]), len(grounded["recommendations"])]})
    return record


def regrade(run_dir: Path) -> None:
    """저장된 출력에 현재 파싱·Grounding만 다시 적용한다. 모델은 다시 돌리지 않는다."""
    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    records = {}
    for path in sorted(run_dir.glob("*.json")):
        r = json.loads(path.read_text(encoding="utf-8"))
        if "output_text" not in r:  # manifest.json, checks.json
            continue
        analysis = json.loads((ROOT / r["input"]).read_text(encoding="utf-8"))
        records[path.stem] = check(r, analysis, manifest["prompt_version"])
        path.write_text(json.dumps(r, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        _print(path.stem, r)
    manifest["regraded"] = {"at": datetime.now().isoformat(timespec="seconds"), "git_commit": _git_commit()}
    (run_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (run_dir / "summary.md").write_text(_summary(records, manifest), encoding="utf-8")


def _print(name: str, r: dict[str, Any]) -> None:
    g, fc = r["generation"], r.get("final_counts", {})
    print(f"{name}: parse={'ok' if r['parse_ok'] else 'FAIL'} unsupported={r.get('unsupported_numbers', '-')} "
          f"grounding={r.get('grounding', {}).get('status', '-')} obs={fc.get('observations')} rec={fc.get('recommendations')} "
          f"tokens={g['prompt_tokens']}+{g['completion_tokens']} {g['latency_s']}s", flush=True)


def _arrow(r: dict[str, Any], key: str) -> str:
    c = r.get("final_counts", {}).get(key)
    return f"{c[0]} → {c[1]}" if c else "-"


def _numbers(r: dict[str, Any]) -> str:
    n = r.get("grounding", {}).get("numbers")
    return f"{n['unsupported']} / {n['checked']}" if n else str(r.get("unsupported_numbers", "-"))


def _summary(records: dict[str, dict[str, Any]], manifest: dict[str, Any]) -> str:
    lines = [f"# 코칭 출력 확인 — {manifest['run_id']}", "",
             f"- 모델: `{manifest['model']['id']}` ({manifest['model']['weights_sha256'][:12]}…)",
             f"- 백엔드: `{manifest['backend']['backend']}`, 생성 설정: `{json.dumps(manifest['generation'], ensure_ascii=False)}`",
             f"- 프롬프트: `{manifest['prompt_version']}`, thinking: {manifest['thinking']}",
             *([f"- Grounding 재적용: {manifest['regraded']['at']} ({manifest['regraded']['git_commit']})"]
               if "regraded" in manifest else []), "",
             "관찰·추천 칸은 `Grounding 전 → 후` 개수다. 각 섹션 본문은 사용자에게 나갈 최종본(Grounding 통과본)이다.", "",
             "| 입력 | 프롬프트 토큰 | 생성 토큰 | 지연(s) | 종료 | 파싱 | 근거 없는 수치 / 검사한 수치 (전) | Grounding | 관찰 | 추천 |",
             "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for name, r in records.items():
        g = r["generation"]
        lines.append(f"| {name} | {g['prompt_tokens']} | {g['completion_tokens']} | {g['latency_s']} | {g['finish_reason']} | "
                     f"{'OK' if r['parse_ok'] else 'FAIL'} | {_numbers(r)} | "
                     f"{r.get('grounding', {}).get('status', '-')} | {_arrow(r, 'observations')} | {_arrow(r, 'recommendations')} |")
    for name, r in records.items():
        lines += ["", f"## {name}", ""]
        if not r["parse_ok"]:
            lines += [f"파싱 실패: {r['parse_error']}", "", "```", r["output_text"], "```"]
            continue
        d = r["grounded_draft"]
        lines += [f"**{d.get('period_label')}** — {d.get('summary')}", "", "관찰:"]
        lines += [f"- {o.get('title')}: {o.get('claim')} `{o.get('evidence_refs')}`" for o in d.get("observations", [])]
        lines += ["", "추천:"]
        lines += [f"- ({x.get('priority')}) {x.get('action')} `{x.get('reason_evidence_refs')}`" for x in d.get("recommendations", [])]
        lines += ["", "한계 (엔진 생성):"] + [f"- {x}" for x in d.get("limitations", [])]
        lines += ["", f"차트: {d.get('chart_refs')}"]
        g = r["grounding"]
        if g["removed"] or g["modified"]:
            lines += ["", "Grounding 처리:"]
            lines += [f"- 삭제 [{x['reason']}] {x['where']}: {x['text']}" for x in g["removed"]]
            lines += [f"- ref 보충 {x['where']}: +{x['refs']}" if "refs" in x
                      else f"- 유지 [{x['reason']}] {x['where']}: {x['text']}" for x in g["modified"]]
    return "\n".join(lines) + "\n"


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--model", default="gemma4-e4b-q4")
    p.add_argument("--inputs", nargs="*", type=Path, help="Analysis JSON. 생략하면 eval/eval_b/fixtures/*/analysis.json")
    p.add_argument("--max-tokens", type=int, default=1536)
    p.add_argument("--temperature", type=float, default=0.0)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--constrain", choices=["json"], help="문법 제약으로 JSON만 생성")
    p.add_argument("--thinking", action="store_true")
    p.add_argument("--prompt", default=PROMPT_VERSION, choices=PROMPT_VERSIONS, help="프롬프트 버전")
    p.add_argument("--n-ctx", type=int, default=8192)
    p.add_argument("--n-threads", type=int)
    p.add_argument("--n-gpu-layers", type=int, default=0)
    p.add_argument("--out", type=Path)
    p.add_argument("--regrade", type=Path, metavar="RUN_DIR", help="저장된 출력에 Grounding만 다시 적용")
    p.add_argument("--resume", action="store_true",
                   help="--out의 중단된 run을 잇는다. manifest의 입력·설정을 쓰고, 출력이 있는 입력은 건너뛴다")
    a = p.parse_args()
    if a.regrade:
        regrade(a.regrade.resolve())
        return

    old = None
    if a.resume:
        if not a.out or not (a.out / "manifest.json").is_file():
            sys.exit("--resume은 manifest.json이 있는 --out 디렉터리가 필요하다")
        old = json.loads((a.out / "manifest.json").read_text(encoding="utf-8"))
        g = old["generation"]
        if a.model != old["model"]["id"] or a.thinking != old["thinking"] or a.prompt != old["prompt_version"]:
            sys.exit(f"--model/--thinking/--prompt가 manifest와 다르다: {old['model']['id']}, "
                     f"thinking={old['thinking']}, prompt={old['prompt_version']}")
        a.inputs = [ROOT / x for x in old["inputs"]]
        a.max_tokens, a.temperature, a.seed, a.constrain = g["max_tokens"], g["temperature"], g["seed"], g["constrain"]
    inputs = [x.resolve() for x in a.inputs] if a.inputs else sorted(SYNTHETIC.glob("*/analysis.json"))
    if not inputs:
        sys.exit("입력 Analysis JSON이 없다. scripts/make_synthetic_diet.py를 먼저 실행한다")

    card = load_model_card(a.model)
    adapter = get_adapter(card["adapter"])
    gen = GenerationConfig(max_tokens=a.max_tokens, temperature=a.temperature, seed=a.seed, stop=adapter.stop,
                           constrain=a.constrain)
    suffix = "_json" if a.constrain else ""
    run_id = f"{datetime.now():%Y%m%d}_{card['id']}_{card['backend']}_{a.prompt}_fs0{suffix}{'_think' if a.thinking else ''}"
    out = a.out or ROOT / "data" / "interim" / "coaching_runs" / run_id
    out.mkdir(parents=True, exist_ok=True)

    with load_backend(card, n_ctx=a.n_ctx, n_threads=a.n_threads, n_gpu_layers=a.n_gpu_layers, seed=a.seed) as backend:
        prompt_text = b"".join(x.read_bytes() for x in prompt_files(a.prompt))
        if old is not None:
            if old["prompt_sha256"] != hashlib.sha256(prompt_text).hexdigest():
                sys.exit("프롬프트가 manifest와 다르다")
            if old["model"]["weights_sha256"] != card["weights"]["sha256"]:
                sys.exit("가중치 해시가 manifest와 다르다")
        manifest = {
            "run_id": run_id, "created_at": datetime.now().isoformat(timespec="seconds"), "git_commit": _git_commit(),
            "model": {"id": card["id"], "weights_sha256": card["weights"]["sha256"], "quantization": card["quantization"]},
            "backend": backend.describe(), "adapter": adapter.name, "generation": gen.to_dict(), "thinking": a.thinking,
            "prompt_version": a.prompt, "prompt_sha256": hashlib.sha256(prompt_text).hexdigest(),
            "inputs": [str(x.relative_to(ROOT) if x.is_relative_to(ROOT) else x) for x in inputs],
        }
        records = {}
        if old is not None:
            done = [x for x in inputs if (out / f"{_input_name(x)}.json").is_file()]
            for x in done:
                records[_input_name(x)] = json.loads((out / f"{_input_name(x)}.json").read_text(encoding="utf-8"))
            old.setdefault("resumed", []).append({
                "at": manifest["created_at"], "git_commit": manifest["git_commit"], "backend": manifest["backend"],
                "skipped": len(done), "remaining": len(inputs) - len(done)})
            run_id = old["run_id"]
            manifest = old
        (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        for path in inputs:
            name = _input_name(path)
            if name in records:
                continue
            r = run_one(path, backend, adapter, gen, a.thinking, a.prompt)
            records[name] = r
            (out / f"{name}.json").write_text(json.dumps(r, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            _print(name, r)

    (out / "summary.md").write_text(_summary(records, manifest), encoding="utf-8")
    print(out.relative_to(ROOT) if out.is_relative_to(ROOT) else out)


if __name__ == "__main__":
    main()
