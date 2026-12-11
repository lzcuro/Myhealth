#!/usr/bin/env python3
"""PC run의 시연 시나리오 출력을 앱의 재생 모드 자산으로 복사한다 (합성 시나리오만).

결정: docs/decisions/2026-11-30-emulator-qa-setup.md
  android/baymax-demo/app/src/main/assets/replay/<id>.json   {output_text, prompt_version, prompt_sha256, run_id, tokens}
  android/baymax-demo/app/src/main/assets/demo/<id>.json     시나리오의 sdk_3weeks.json 사본 (없을 때만)

사용: python scripts/export_replay.py <run_dir> [<run_dir> ...]
"""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "android" / "baymax-demo" / "app" / "src" / "main" / "assets"
SCENARIOS = ROOT / "eval" / "eval_b" / "trend" / "scenarios"


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("run_dirs", nargs="+", type=Path)
    a = p.parse_args()
    (ASSETS / "replay").mkdir(parents=True, exist_ok=True)
    for run in a.run_dirs:
        m = json.loads((run / "manifest.json").read_text(encoding="utf-8"))
        for f in sorted(run.glob("trend_[0-9]*.json")):
            r = json.loads(f.read_text(encoding="utf-8"))
            if "output_text" not in r:
                continue
            sdir = (ROOT / r["input"]).parent
            if sdir.parent.resolve() != SCENARIOS.resolve():
                raise SystemExit(f"{f}: 합성 trend 시나리오가 아님")
            g = r["generation"]
            out = {"output_text": r["output_text"], "prompt_version": m["prompt_version"],
                   "prompt_sha256": m["prompt_sha256"], "run_id": m["run_id"], "model": m["model"]["id"],
                   "prompt_tokens": g.get("prompt_tokens"), "completion_tokens": g.get("completion_tokens")}
            (ASSETS / "replay" / f"{sdir.name}.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n",
                                                                encoding="utf-8")
            demo = ASSETS / "demo" / f"{sdir.name}.json"
            copied = not demo.exists()
            if copied:
                shutil.copyfile(sdir / "sdk_3weeks.json", demo)
            print(f"{sdir.name}: replay ({m['prompt_version']}), demo {'copied' if copied else 'kept'}")


if __name__ == "__main__":
    main()
