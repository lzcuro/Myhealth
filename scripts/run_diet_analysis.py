"""SDK 내보내기 JSON으로 weekly_diet_analysis를 실행하고 Analysis JSON을 저장한다.

예:
  .venv/bin/python scripts/run_diet_analysis.py --start 2026-10-21 --end 2026-10-27 --today 2026-10-28
결과는 data/interim/ 에 쓴다 (gitignore).
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from baymax.etl.samsung_profile import load_profile  # noqa: E402
from baymax.etl.samsung_sdk import load_food_records  # noqa: E402
from baymax.skills.diet import weekly_diet_analysis  # noqa: E402
from baymax.skills.diet.executor import SCOPES  # noqa: E402
from baymax.skills.diet.period import rolling_period  # noqa: E402


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--input", nargs="*", type=Path, help="SDK 내보내기 JSON. 생략하면 data/raw 아래 전부")
    p.add_argument("--profile-csv", type=Path, help="user_profile CSV. 생략하면 data/raw 아래에서 찾는다")
    p.add_argument("--today", type=date.fromisoformat, default=date.today())
    p.add_argument("--start", type=date.fromisoformat)
    p.add_argument("--end", type=date.fromisoformat)
    p.add_argument("--days", type=int, default=7, help="--start가 없을 때 최근 N일")
    p.add_argument("--goal", default="general_wellness")
    p.add_argument("--out", type=Path)
    a = p.parse_args()

    raw = ROOT / "data" / "raw"
    inputs = a.input or sorted(raw.rglob("samsung-health-week*.json"))
    profile_csv = a.profile_csv or next(iter(sorted(raw.rglob("com.samsung.health.user_profile.*.csv"))), None)
    if not inputs:
        sys.exit("SDK 내보내기 JSON을 찾지 못했다")

    period = rolling_period(a.end or a.today, a.days)
    start, end = a.start or period.start, a.end or period.end
    args = {
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "analysis_scope": list(SCOPES),
        "coaching_goal": a.goal,
        "goal_source": "default" if a.goal == "general_wellness" else "explicit_query",
        "include_chart_data": (end - start).days >= 1,
    }
    analysis = weekly_diet_analysis(args, load_food_records(inputs), load_profile(profile_csv, a.today), a.today)

    out = a.out or ROOT / "data" / "interim" / f"diet_analysis_{start}_{end}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(analysis, ensure_ascii=False, indent=2), encoding="utf-8")
    s = analysis["diet_score"]
    print(f"{out.relative_to(ROOT) if out.is_relative_to(ROOT) else out}")
    print(f"score={s['score']} ({s['band_ko']}) status={s['status']} insights={len(analysis['insights'])}")


if __name__ == "__main__":
    main()
