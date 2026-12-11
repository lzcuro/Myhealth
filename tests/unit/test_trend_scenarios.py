"""3주 합성 시나리오 구성(eval/eval_b/trend/compositions.jsonl)의 기대 판정이 엔진과 맞는지. 파일은 쓰지 않는다."""

from __future__ import annotations

import importlib.util
import json

from baymax.config import ROOT, load_diet_config, load_weekly_trend_config
from baymax.etl.samsung_sdk import to_food_record
from baymax.skills.diet.executor import weekly_diet_trend
from baymax.skills.diet.schema import Profile

_spec = importlib.util.spec_from_file_location("build_trend_scenarios", ROOT / "scripts" / "build_trend_scenarios.py")
bts = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bts)

COMPS = [json.loads(x) for x in (bts.TREND / "compositions.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]


def test_fifty_unique_trend_ids():
    ids = [c["id"] for c in COMPS]
    assert len(ids) == 50 == len(set(ids))
    assert all(i.startswith("trend_") for i in ids)
    for c in COMPS:
        assert 1 <= len(c["weeks"]) <= 3
        assert all((bts.DRAFTS / w / "sdk_week.json").is_file() for w in c["weeks"])


def test_shift_keeps_format_and_moves_dates():
    assert bts._shift_iso("2026-10-20T23:00:00.000Z", -7) == "2026-10-13T23:00:00.000Z"
    rows = bts.shifted_week("sodium_noodle_week", 2, "W-2")
    assert all(r["uid"].endswith("-w-2") for r in rows)
    assert min(r["startTime"] for r in rows) >= "2026-10-06T15:00"  # 10/07 00:00 KST


def test_compositions_match_engine():
    cfg, trend_cfg = load_diet_config(), load_weekly_trend_config()
    pf = bts.PROFILE
    profile = Profile(population="adult", sex=pf["sex"], age=pf["age"], body_weight_kg=pf["body_weight_kg"],
                      source="synthetic")
    failures = {}
    for comp in COMPS:
        records = [to_food_record(r) for r in bts.compose(comp["weeks"])["nutrition"]]
        trend = weekly_diet_trend(bts.tool_args(), records, profile, bts.TODAY, cfg, trend_cfg)["trend"]
        problems = bts.check(comp, trend)
        if problems:
            failures[comp["id"]] = problems
    assert not failures, failures
