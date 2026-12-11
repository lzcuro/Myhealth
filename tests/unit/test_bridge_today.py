"""오늘 기능 엔진(수분·에너지 수지)과 브리지 today(). docs/decisions/2026-12-07-scope-today-features-and-external-food-search.md

- v1 파일(새 키 없음)이면 오늘 기능은 "데이터 없음"을 돌려준다.
- 기록 없음을 안 마신 것·0kcal로 보지 않는다.
- "지방 N g 연소"나 보상형 문구를 만들지 않는다.
"""

import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from baymax.config import load_energy_config, load_hydration_config
from baymax.skills.activity.energy import energy_today, energy_week
from baymax.skills.diet.schema import Profile
from baymax.skills.hydration import hydration_status
from tests.conftest import full_day, rec

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "android/baymax-demo/app/src/main"
DEMO_V1 = APP / "assets/demo/trend_032.json"
KST = timezone(timedelta(hours=9))
ADULT = Profile(population="adult", sex="M", age=30, body_weight_kg=70.0, source="test")
NOW = datetime(2026, 12, 7, 15, 20, tzinfo=KST)


@pytest.fixture
def bridge(monkeypatch):
    monkeypatch.syspath_prepend(str(APP / "python"))
    sys.modules.pop("baymax_bridge", None)
    import baymax_bridge

    monkeypatch.setenv("BAYMAX_ROOT", str(ROOT))
    return baymax_bridge


@pytest.fixture
def hcfg():
    return load_hydration_config()


@pytest.fixture
def ecfg():
    return load_energy_config()


def cups(day: date, times: list[str], ml: float = 250.0):
    return [(datetime.combine(day, datetime.strptime(t, "%H:%M").time(), KST), ml) for t in times]


def history(days: int = 7):
    out = []
    for i in range(1, days + 1):
        out += cups(NOW.date() - timedelta(days=i), ["10:00", "14:00"])
    return out


# ---------- 수분 ----------

def test_no_permission_is_not_available(hcfg):
    h = hydration_status(None, None, ADULT, None, NOW, hcfg)
    assert h["status"] == "not_available" and not h["notify"]


def test_reference_goal_and_behind(hcfg):
    h = hydration_status(history() + cups(NOW.date(), ["09:00"]), None, ADULT, [], NOW, hcfg)
    assert h["goal_source"] == "reference" and h["goal_ml"] == 1200
    assert h["checkpoint"] == "midday" and h["status"] == "behind" and h["notify"]
    assert "250mL" in h["message"]


def test_samsung_goal_wins_and_exercise_bonus(hcfg):
    ex = [{"start": NOW.replace(hour=7), "duration_min": 65, "type": "RUNNING", "title": None, "calories_kcal": 500}]
    h = hydration_status(history(), 2000.0, ADULT, ex, NOW, hcfg)
    assert h["goal_source"] == "samsung_health"
    assert h["exercise_bonus_ml"] == 500 and h["goal_ml"] == 2500


def test_no_records_today_is_not_called_drinking_too_little(hcfg):
    h = hydration_status(history(), None, ADULT, [], NOW, hcfg)
    assert h["status"] == "no_records"
    assert "덜 마" not in h["title"] and "기록" in h["title"]


def test_sparse_history_asks_to_record(hcfg):
    h = hydration_status(cups(NOW.date() - timedelta(days=1), ["10:00"]), None, ADULT, [], NOW, hcfg)
    assert h["status"] == "record_sparse" and h["logged_days_recent"] == 1
    # 기록 권유 알림은 하루 한 번
    assert h["notify"]
    again = hydration_status(cups(NOW.date() - timedelta(days=1), ["10:00"]), None, ADULT, [], NOW, hcfg, ["morning"])
    assert not again["notify"]


def test_same_checkpoint_not_notified_twice_and_daily_cap(hcfg):
    w = history() + cups(NOW.date(), ["09:00"])
    assert not hydration_status(w, None, ADULT, [], NOW, hcfg, ["midday"])["notify"]
    assert not hydration_status(w, None, ADULT, [], NOW, hcfg, ["a", "b", "c"])["notify"]


def test_quiet_hours(hcfg):
    late = NOW.replace(hour=22)
    h = hydration_status(history() + cups(NOW.date(), ["09:00"]), None, ADULT, [], late, hcfg)
    assert h["status"] == "behind" and not h["notify"]
    assert h["next_check_at"].startswith((NOW.date() + timedelta(days=1)).isoformat())


def test_done(hcfg):
    h = hydration_status(history() + cups(NOW.date(), ["09:00", "10:00", "11:00", "12:00", "13:00"]), None, ADULT, [], NOW, hcfg)
    assert h["status"] == "done" and not h["notify"]


# ---------- 에너지 수지 ----------

def act(d: date, total=2100.0, active=350.0):
    return {"date": d.isoformat(), "steps": 8000, "total_calories_burned_kcal": total,
            "active_calories_burned_kcal": active, "active_time_min": 40.0, "distance_m": 5600.0}


def test_today_balance_and_food_equivalent(ecfg):
    rs = [rec(NOW.date(), "breakfast", "토스트", kcal=400), rec(NOW.date(), "lunch", "제육덮밥", kcal=800)]
    e = energy_today(rs, [act(NOW.date(), total=1500, active=400)], ADULT, 174, [], NOW, ecfg)
    assert e["assessable"] and e["balance_kcal"] == -300 and e["burned_source"] == "device_total"
    assert "제육덮밥" in e["food_line"] and "50%" in e["food_line"]


def test_today_without_diet_is_not_zero_intake(ecfg):
    e = energy_today([], [act(NOW.date())], ADULT, 174, [], NOW, ecfg)
    assert not e["assessable"] and e["intake_kcal"] is None and e["balance_kcal"] is None


def test_bmr_fallback_when_device_total_missing(ecfg):
    row = act(NOW.date())
    row["total_calories_burned_kcal"] = None
    e = energy_today([rec(NOW.date(), kcal=500)], [row], ADULT, 174, [], NOW, ecfg)
    # Mifflin-St Jeor: 10*70 + 6.25*174 - 5*30 + 5 = 1642.5, 15:20까지 = 1642.5 * 920/1440
    assert e["burned_source"] == "bmr_plus_active" and e["bmr_kcal"] == 1642.5
    assert e["burned_kcal"] == round(1642.5 * 920 / 1440 + 350, 1)


def test_week_skips_days_without_two_meals_or_activity(ecfg):
    rs, acts = [], []
    for i in range(1, 8):
        d = NOW.date() - timedelta(days=i)
        if i != 3:
            rs += full_day(d, kcal=600)  # 하루 1800
        if i != 5:
            acts.append(act(d, total=2100))
    w = energy_week(rs, acts, ADULT, 174, NOW, ecfg, 2)
    assert w["assessable_days"] == 5 and w["balance_kcal"] == -1500
    assert w["fat_equivalent_g"] == 190 and w["fat_is_equivalent"]
    assert w["fat_label"] == "실제 연소량이 아닌 환산값"


def test_week_needs_min_days(ecfg):
    d = NOW.date() - timedelta(days=1)
    w = energy_week(full_day(d), [act(d)], ADULT, 174, NOW, ecfg, 2)
    assert not w["assessable"] and "fat_line" not in w


# ---------- 브리지 ----------

def test_v1_file_has_no_today_data(bridge):
    t = json.loads(bridge.today(str(ROOT), str(DEMO_V1), "2026-10-27T15:00:00+09:00", "M", 30, 70.0))
    assert t["schema"] == "sdk_export.v1"
    assert t["hydration"]["status"] == "not_available"
    assert t["profile"]["source"] == "app_settings"
    assert not t["energy"]["today"]["assessable"]


def test_demo_today_round_trip_and_no_banned_phrases(bridge, tmp_path):
    p = tmp_path / "demo.json"
    now = "2026-12-07T15:20:00+09:00"
    bridge.make_demo_today(str(p), now)
    t = json.loads(bridge.today(str(ROOT), str(p), now, "M", 30, 70.0))
    assert t["profile"]["source"] == "samsung_health" and t["profile"]["height_cm"] == 174.0
    before = t["hydration"]["total_ml"]
    bridge.add_water(str(p), now, 250)
    after = json.loads(bridge.hydration_check(str(ROOT), str(p), now, "M", 30, 70.0))
    assert after["total_ml"] == before + 250
    text = json.dumps(t, ensure_ascii=False)
    for banned in ("연소했", "g 연소", "더 먹어도", "빠질", "감량"):
        assert banned not in text


def test_prepare_unchanged_for_v1(bridge, tmp_path):
    """v1 파일이면 프로필은 앱 설정 그대로다(식단 코칭 프롬프트가 바뀌지 않는다)."""
    p, h = bridge._merged_profile(str(DEMO_V1), date(2026, 10, 27), "M", 30, 70.0)
    assert p.source == "app_settings" and h is None
