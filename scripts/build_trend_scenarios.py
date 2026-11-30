"""3주 합성 시나리오(주간 비교 평가)를 만든다. docs/decisions/2026-11-29-weekly-trend-comparison.md

기존 1주 시나리오(eval/eval_b/drafts/<이름>/sdk_week.json)를 날짜만 7일 단위로 옮겨 이어 붙인다.
원본은 읽기만 하고 고치지 않는다. 기존 100건과 섞이지 않게 eval/eval_b/trend/ 아래에만 쓴다.

입력  eval/eval_b/trend/compositions.jsonl   id, weeks(오래된 주 → 이번 주, 1~3개), 기대 판정
출력  eval/eval_b/trend/scenarios/<id>/
        sdk_3weeks.json     이어 붙인 SDK 형식 기록 (uid에 주 표시를 붙여 같은 원본을 두 번 써도 겹치지 않는다)
        profile.json        모든 시나리오에 같은 프로필 (주마다 기준 id가 바뀌지 않게)
        analysis_w-2.json, analysis_w-1.json, analysis_w0.json   weekly_diet_analysis (rolling 7일 × 3)
        analysis_act.json   analysis.json + 추천 재료(actions). diet_coaching_v3_act 입력
        trend.json          build_weekly_trend
        analysis.json       이번 주(W0) 분석에 trend를 붙인 것. 코칭 입력과 Grounding이 읽는다 (run_coaching --inputs)
      eval/eval_b/trend/check.md  기대 판정과 엔진 판정 비교 (--out의 상위 디렉터리)

    python scripts/build_trend_scenarios.py          # 만들고 검사. 기대와 다르면 종료 코드 1
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from baymax.config import load_diet_config, load_weekly_trend_config  # noqa: E402
from baymax.etl.samsung_profile import population_of  # noqa: E402
from baymax.etl.samsung_sdk import load_food_records  # noqa: E402
from baymax.skills.diet.executor import SCOPES, weekly_diet_trend  # noqa: E402
from baymax.skills.diet.schema import Profile  # noqa: E402
from baymax.skills.diet.actions import attach_actions, build_action_material  # noqa: E402
from baymax.skills.diet.trend import attach_trend, week_labels  # noqa: E402

DRAFTS = ROOT / "eval" / "eval_b" / "drafts"
TREND = ROOT / "eval" / "eval_b" / "trend"
TODAY = date(2026, 10, 27)          # 원본 시나리오의 기간 끝 (10/21~10/27). W0이 원본 날짜 그대로다.
SOURCE_START = date(2026, 10, 21)
PROFILE = {"sex": "M", "age": 30, "body_weight_kg": 70.0}  # 원본 시나리오는 모두 19~38세 남성이다.
TIME_FIELDS = ("startTime", "endTime", "updateTime", "createTime")


def tool_args() -> dict:
    return {"start_date": SOURCE_START.isoformat(), "end_date": TODAY.isoformat(), "analysis_scope": list(SCOPES),
            "coaching_goal": "general_wellness", "goal_source": "default", "include_chart_data": True}


def _shift_iso(value: str, days: int) -> str:
    """'2026-10-20T23:00:00.000Z' 같은 SDK 시각을 days만큼 옮긴다. 형식은 그대로 둔다."""
    z = value.endswith("Z")
    dt = datetime.fromisoformat(value[:-1] + "+00:00" if z else value) + timedelta(days=days)
    out = dt.isoformat(timespec="milliseconds" if "." in value else "seconds")
    return out.replace("+00:00", "Z") if z else out


def shifted_week(name: str, weeks_back: int, label: str) -> list[dict]:
    src = json.loads((DRAFTS / name / "sdk_week.json").read_text(encoding="utf-8"))
    out = []
    for raw in src["nutrition"]:
        r = dict(raw)
        for f in TIME_FIELDS:
            if r.get(f):
                r[f] = _shift_iso(r[f], -7 * weeks_back)
        r["uid"] = f"{raw['uid']}-{label.lower()}"
        out.append(r)
    return out


def compose(weeks: list[str]) -> dict:
    labels = week_labels(len(weeks))
    nutrition: list[dict] = []
    for i, (name, label) in enumerate(zip(weeks, labels)):
        nutrition += shifted_week(name, len(weeks) - 1 - i, label)
    start = SOURCE_START - timedelta(days=14)
    return {"start": f"{start.isoformat()}T00:00:00+09:00",
            "end": f"{(TODAY + timedelta(days=1)).isoformat()}T00:00:00+09:00",
            "sleep": [], "nutrition": sorted(nutrition, key=lambda r: r["startTime"])}


def check(comp: dict, trend: dict) -> list[str]:
    rows = {m["metric_id"]: m for m in trend["metrics"]}
    problems = []
    if "expect_available" in comp and trend["available"] != comp["expect_available"]:
        problems.append(f"available {trend['available']} != {comp['expect_available']}")
    for metric_id, exp in comp["expect"].items():
        exp = {"change": exp} if isinstance(exp, str) else exp
        for key, want in exp.items():
            got = rows[metric_id][key]
            if got != want:
                problems.append(f"{metric_id}.{key} {got} != {want}")
    return problems


def _dump(path: Path, obj) -> None:
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--compositions", type=Path, default=TREND / "compositions.jsonl")
    ap.add_argument("--out", type=Path, default=TREND / "scenarios")
    a = ap.parse_args()

    comps = [json.loads(line) for line in a.compositions.read_text(encoding="utf-8").splitlines() if line.strip()]
    ids = [c["id"] for c in comps]
    if len(ids) != len(set(ids)) or not all(i.startswith("trend_") for i in ids):
        raise SystemExit("composition ids must be unique and start with trend_")
    cfg, trend_cfg = load_diet_config(), load_weekly_trend_config()
    profile = Profile(population=population_of(PROFILE["age"]), sex=PROFILE["sex"], age=PROFILE["age"],
                      body_weight_kg=PROFILE["body_weight_kg"], source="synthetic")
    a.out.mkdir(parents=True, exist_ok=True)

    lines = ["# 3주 합성 시나리오 검사", "",
             "`scripts/build_trend_scenarios.py`가 만든다. 기대 판정(`compositions.jsonl`)과 엔진 판정(`trend.json`) 비교.", "",
             "| id | 이름 | 주 | 비교 가능 | highlights | 결과 |", "| --- | --- | --- | --- | --- | --- |"]
    failed = 0
    for comp in comps:
        d = a.out / comp["id"]
        d.mkdir(exist_ok=True)
        export = compose(comp["weeks"])
        _dump(d / "sdk_3weeks.json", export)
        _dump(d / "profile.json", PROFILE)
        out = weekly_diet_trend(tool_args(), load_food_records([d / "sdk_3weeks.json"]), profile, TODAY,
                                cfg, trend_cfg)
        for label, analysis in zip(week_labels(len(out["analyses"])), out["analyses"]):
            _dump(d / f"analysis_{label.lower()}.json", analysis)
        _dump(d / "trend.json", out["trend"])
        with_trend = attach_trend(out["analyses"][-1], out["trend"])
        _dump(d / "analysis.json", with_trend)
        # 추천 재료를 더한 입력 (diet_coaching_v3_act). analysis.json은 v3_trend run 입력이라 그대로 둔다
        _dump(d / "analysis_act.json",
              attach_actions(with_trend, build_action_material(with_trend, out["analyses"][-2] if len(out["analyses"]) >= 2 else None)))
        problems = check(comp, out["trend"])
        failed += bool(problems)
        result = "OK" if not problems else "**" + "; ".join(problems) + "**"
        lines.append(f"| {comp['id']} | {comp['name']} | {' → '.join(comp['weeks'])} | {out['trend']['available']} "
                     f"| {', '.join(out['trend']['highlights']) or '-'} | {result} |")
        if problems:
            print(f"{comp['id']} {comp['name']}: " + "; ".join(problems))

    lines += ["", f"{len(comps) - failed}/{len(comps)} 일치"]
    report = a.out.parent / "check.md"
    report.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{len(comps) - failed}/{len(comps)} match -> {report}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
