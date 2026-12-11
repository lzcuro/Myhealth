"""사용자 앱 기록 달력(baymax_bridge.calendar). docs/decisions/2026-11-30-user-app-flavor.md

주 창은 분석 엔진의 기간(end_date=today, 7일)과 같아야 하고, 두 끼 이상 기록한 날은 diet_score.yaml의 eligible_day 규칙을 따른다.
"""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "android/baymax-demo/app/src/main"
DEMO = APP / "assets/demo/trend_032.json"


@pytest.fixture
def bridge(monkeypatch):
    monkeypatch.syspath_prepend(str(APP / "python"))
    sys.modules.pop("baymax_bridge", None)
    import baymax_bridge

    monkeypatch.setenv("BAYMAX_ROOT", str(ROOT))
    return baymax_bridge


def test_weeks_match_engine_period(bridge):
    c = json.loads(bridge.calendar(str(ROOT), str(DEMO), "2026-10-27", 4))
    assert [(w["start"], w["end"]) for w in c["weeks"]] == [
        ("2026-10-21", "2026-10-27"), ("2026-10-14", "2026-10-20"), ("2026-10-07", "2026-10-13"), ("2026-09-30", "2026-10-06")]
    assert c["weeks"][0]["required_eligible_days"] == 4
    assert c["weeks"][0]["scorable"] and not c["weeks"][3]["scorable"] and c["weeks"][3]["days_with_records"] == 0


def test_day_items_are_raw_records_in_meal_order(bridge):
    c = json.loads(bridge.calendar(str(ROOT), str(DEMO), "2026-10-27", 1))
    day = c["days"]["2026-10-24"]
    meals = [i["meal"] for i in day["items"]]
    assert meals == sorted(meals, key=["아침", "오전 간식", "점심", "오후 간식", "저녁", "저녁 간식", "기타"].index)
    assert day["main_meals"] == ["아침", "점심", "저녁"] and day["eligible"]
    assert all(set(i) == {"meal", "name", "kcal"} for i in day["items"])
