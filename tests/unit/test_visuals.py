"""시각화 카드(baymax.visuals): 엔진 값과 엔진 판정만 옮기는가. docs/decisions/2026-11-30-visual-cards.md"""

import copy
import json
import sys
from pathlib import Path

import pytest

from baymax.visuals import build_visuals, sodium_card

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "android/baymax-demo/app/src/main"


@pytest.fixture(scope="module")
def analysis():
    sys.path.insert(0, str(APP / "python"))
    import os
    import tempfile

    import baymax_bridge

    os.environ["BAYMAX_ROOT"] = str(ROOT)
    with tempfile.TemporaryDirectory() as wd:
        baymax_bridge.prepare(str(ROOT), str(APP / "assets/demo/trend_032.json"), "2026-10-27", "M", 30, 70.0, wd)
        return json.loads((Path(wd) / "analysis.json").read_text(encoding="utf-8"))


def by_id(cards):
    return {c["id"]: c for c in cards}


def test_cards_and_order(analysis):
    cards = build_visuals(analysis)
    ids = [c["id"] for c in cards]
    assert ids[0].startswith("trend_")  # 이번 주 나트륨 초과일이 없으면 주간 변화가 먼저
    assert {"energy_share", "sodium_daily", "meal_distribution"} <= set(ids)
    assert "caffeine_daily" not in ids  # 카페인 음료 기록이 없는 주는 그리지 않는다


def test_trend_values_and_judgment_come_from_engine(analysis):
    rows = {m["metric_id"]: m for m in analysis["trend"]["metrics"]}
    for c in build_visuals(analysis):
        if c["type"] == "trend_line":
            r = rows[c["id"].removeprefix("trend_")]
            assert [p["value"] for p in c["points"]] == r["values"]
            assert c["change"] == r["change"]


def test_sodium_over_days_follow_engine(analysis):
    a = copy.deepcopy(analysis)
    s = a["weekly_summary"]["sodium"]
    s["days_above"] = ["2026-10-22", "2026-10-25"]  # 엔진이 고른 날만 강조한다(값으로 다시 판정하지 않는다)
    s["contributors"] = {"2026-10-22": [{"title": "짬뽕", "amount": 2100, "meal_type": "lunch"}]}
    card = sodium_card(a)
    assert [p["date"] for p in card["points"] if p["over"]] == ["2026-10-22", "2026-10-25"]
    assert card["caption"] == "참조 기준을 넘은 날: 10월 22일(목), 10월 25일(일)"
    assert card["notes"] == ["10월 22일(목): 짬뽕 2,100mg"]
    assert by_id(build_visuals(a))["sodium_daily"] is not None and build_visuals(a)[0]["id"] == "sodium_daily"


def test_energy_share_status_is_engine_status(analysis):
    refs = analysis["weekly_summary"]["energy_share_pct"]["reference"]
    rows = {r["label"]: r for r in by_id(build_visuals(analysis))["energy_share"]["rows"]}
    assert rows["탄수화물"]["status"] == refs["carbohydrate"]["status"] == "above"
    assert rows["탄수화물"]["display"] == "74.5%"
