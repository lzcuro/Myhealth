#!/usr/bin/env python3
"""합성 시나리오(eval/eval_b/drafts) 100건에 API 모델(upper-bound-api)로 코칭 골든 출력을 만든다.

호출 범위는 docs/decisions/2026-11-19-golden-coaching-gpt55-api.md를 따른다.
  - 보내는 것: 각 시나리오 llm_input.json의 system·user 메시지 (온디바이스 모델과 같은 입력)
  - drafts 밖의 입력은 거부한다. 실데이터는 이 경로로 보내지 않는다.

결과는 tests/golden/coaching/<모델>/에 run_coaching.py와 같은 형식으로 쓴다.
  manifest.json, <시나리오 이름>.json (원문 출력·파싱·Grounding), summary.md
그래서 check_coaching.py와 make_judge_cases.py를 그대로 쓸 수 있다.

사용:
  .venv/bin/python scripts/make_golden_coaching.py               # 없는 것만 생성 (이어하기)
  .venv/bin/python scripts/make_golden_coaching.py --only caffeine_just_over --force
  .venv/bin/python scripts/make_golden_coaching.py --regrade     # API 호출 없이 파싱·Grounding만 다시
OPENAI_API_KEY는 환경변수나 저장소 루트 .env에서 읽는다.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from baymax.agent.coaching import PROMPT_VERSION, PROMPTS, build_messages  # noqa: E402
from run_coaching import _git_commit, _print, _summary, check  # noqa: E402

DRAFTS = ROOT / "eval" / "eval_b" / "drafts"
GOLDEN = ROOT / "tests" / "golden" / "coaching"
URL = "https://api.openai.com/v1/responses"


def api_key() -> str:
    if os.environ.get("OPENAI_API_KEY"):
        return os.environ["OPENAI_API_KEY"]
    env = ROOT / ".env"
    for line in env.read_text(encoding="utf-8").splitlines() if env.exists() else []:
        k, _, v = line.partition("=")
        if k.strip() == "OPENAI_API_KEY" and v.strip():
            return v.strip().strip("'\"")
    sys.exit("OPENAI_API_KEY가 없다 (환경변수 또는 .env)")


def scenario_inputs(only: list[str] | None) -> list[Path]:
    names = []
    for line in (DRAFTS / "scenarios.jsonl").read_text(encoding="utf-8").splitlines():
        if line.strip():
            names.append(json.loads(line)["fixture"].split("/")[0])
    if only:
        unknown = set(only) - set(names)
        if unknown:
            sys.exit(f"drafts 시나리오가 아님: {sorted(unknown)}")
        names = [n for n in names if n in only]
    return [DRAFTS / n / "analysis.json" for n in names]


def messages_for(path: Path) -> list[dict[str, str]]:
    if path.parent.parent.resolve() != DRAFTS.resolve():
        raise SystemExit(f"{path}: 합성 시나리오(eval/eval_b/drafts)가 아님 — 외부 API로 보내지 않는다")
    sent = json.loads((path.parent / "llm_input.json").read_text(encoding="utf-8"))
    built = build_messages(json.loads(path.read_text(encoding="utf-8")))
    if sent != built:
        raise SystemExit(f"{path.parent.name}: llm_input.json이 현재 build_messages 결과와 다르다 — drafts를 다시 만든다")
    return sent


def call(key: str, body: dict[str, Any], retries: int = 6) -> tuple[dict[str, Any], float]:
    req = urllib.request.Request(URL, data=json.dumps(body).encode(), method="POST",
                                 headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    for attempt in range(retries):
        t0 = time.perf_counter()
        try:
            with urllib.request.urlopen(req, timeout=600) as resp:
                return json.loads(resp.read()), time.perf_counter() - t0
        except urllib.error.HTTPError as e:
            msg = e.read().decode(errors="replace")[:500]
            if e.code not in (429, 500, 502, 503, 504) or attempt == retries - 1:
                raise RuntimeError(f"HTTP {e.code}: {msg}") from None
        except (urllib.error.URLError, TimeoutError) as e:
            if attempt == retries - 1:
                raise RuntimeError(str(e)) from None
        time.sleep(min(60, 2 ** attempt * 3))
    raise AssertionError


def output_text(resp: dict[str, Any]) -> str:
    return "".join(c.get("text", "") for item in resp.get("output", []) if item.get("type") == "message"
                   for c in item.get("content", []) if c.get("type") == "output_text")


def run_one(path: Path, key: str, model: str, effort: str, max_tokens: int) -> dict[str, Any]:
    sys_msg, user_msg = messages_for(path)
    body = {"model": model, "instructions": sys_msg["content"], "input": user_msg["content"],
            "reasoning": {"effort": effort}, "max_output_tokens": max_tokens, "store": False}
    resp, latency = call(key, body)
    usage = resp.get("usage") or {}
    record: dict[str, Any] = {
        "input": str(path.relative_to(ROOT)),
        "generation": {"text": None, "prompt_tokens": usage.get("input_tokens"),
                       "completion_tokens": usage.get("output_tokens"), "latency_s": round(latency, 2),
                       "finish_reason": resp.get("status") if resp.get("status") != "completed"
                       else "stop",
                       "extra": {"model": resp.get("model"), "response_id": resp.get("id"),
                                 "reasoning_tokens": (usage.get("output_tokens_details") or {}).get("reasoning_tokens"),
                                 "incomplete_details": resp.get("incomplete_details")}},
        "output_text": output_text(resp),
    }
    record["generation"]["text"] = record["output_text"]
    return check(record, json.loads(path.read_text(encoding="utf-8")))


def load_records(out: Path) -> dict[str, dict[str, Any]]:
    recs = {}
    for f in sorted(out.glob("*.json")):
        r = json.loads(f.read_text(encoding="utf-8"))
        if "output_text" in r:
            recs[f.stem] = r
    return recs


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--model", default="gpt-5.5")
    p.add_argument("--effort", default="medium", choices=["minimal", "low", "medium", "high", "xhigh"])
    p.add_argument("--max-tokens", type=int, default=16000, help="reasoning 토큰 포함 상한")
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--only", nargs="*")
    p.add_argument("--force", action="store_true", help="이미 있는 출력도 다시 생성")
    p.add_argument("--regrade", action="store_true", help="API 호출 없이 저장된 출력에 파싱·Grounding만 다시")
    p.add_argument("--out", type=Path)
    a = p.parse_args()

    out = a.out or GOLDEN / a.model
    out.mkdir(parents=True, exist_ok=True)
    mpath = out / "manifest.json"
    if a.regrade:
        records = {}
        for name, r in load_records(out).items():
            records[name] = check(r, json.loads((ROOT / r["input"]).read_text(encoding="utf-8")))
            (out / f"{name}.json").write_text(json.dumps(r, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        manifest = json.loads(mpath.read_text(encoding="utf-8"))
        manifest["regraded"] = {"at": datetime.now().isoformat(timespec="seconds"), "git_commit": _git_commit()}
        mpath.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (out / "summary.md").write_text(_summary(records, manifest), encoding="utf-8")
        return

    inputs = scenario_inputs(a.only)
    for path in inputs:  # 보내기 전에 전부 확인한다
        messages_for(path)
    todo = [x for x in inputs if a.force or not (out / f"{x.parent.name}.json").exists()]
    key = api_key()

    prompt_sha = hashlib.sha256((PROMPTS / f"{PROMPT_VERSION}.md").read_bytes()).hexdigest()
    gen = {"api": "openai.responses", "model": a.model, "reasoning_effort": a.effort,
           "max_output_tokens": a.max_tokens, "store": False}
    if mpath.exists():
        manifest = json.loads(mpath.read_text(encoding="utf-8"))
        if manifest["generation"] != gen or manifest["prompt_sha256"] != prompt_sha:
            sys.exit(f"{mpath}의 설정과 다르다 — --out을 바꾸거나 디렉터리를 비운다")
    else:
        manifest = {"run_id": f"golden_{a.model}_{PROMPT_VERSION}", "created_at": datetime.now().isoformat(timespec="seconds"),
                    "git_commit": _git_commit(),
                    "model": {"id": "upper-bound-api", "weights_sha256": "api:" + a.model, "quantization": None},
                    "backend": {"backend": "api", "provider": "openai"}, "adapter": None, "generation": gen,
                    "thinking": True, "prompt_version": PROMPT_VERSION, "prompt_sha256": prompt_sha,
                    "decision": "docs/decisions/2026-11-19-golden-coaching-gpt55-api.md",
                    "inputs": [str(x.relative_to(ROOT)) for x in scenario_inputs(None)]}
        mpath.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"{len(todo)}건 생성 ({len(inputs) - len(todo)}건은 이미 있음) -> {out.relative_to(ROOT)}", flush=True)
    failed = []
    with ThreadPoolExecutor(a.workers) as pool:
        futs = {pool.submit(run_one, x, key, a.model, a.effort, a.max_tokens): x.parent.name for x in todo}
        for fut in as_completed(futs):
            name = futs[fut]
            try:
                r = fut.result()
            except Exception as e:  # noqa: BLE001 — 한 건 실패로 전체를 멈추지 않는다
                failed.append(name)
                print(f"{name}: API 실패 {e}", flush=True)
                continue
            (out / f"{name}.json").write_text(json.dumps(r, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            _print(name, r)

    records = load_records(out)
    (out / "summary.md").write_text(_summary(records, manifest), encoding="utf-8")
    ok = sum(r["parse_ok"] for r in records.values())
    print(f"저장 {len(records)}건, 파싱 {ok}/{len(records)}, API 실패 {len(failed)}: {failed}")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
