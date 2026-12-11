"""에너지 수지(섭취 vs 소모). docs/decisions/2026-12-07-scope-today-features-and-external-food-search.md 결정 3

- 섭취는 기록 합만 쓴다. 기록 없는 끼니·날을 0kcal로 보지 않는다.
- 소모는 기기 총소모량 → 기초대사량(Mifflin-St Jeor) + 활동 순으로 고른다(config/energy.yaml).
- 지방 환산은 주간 누적에만, "실제 연소량이 아닌 환산값" 표시와 함께 낸다. "지방 N g 연소"라고 쓰지 않는다.
- "운동했으니 더 먹어도 된다" 같은 보상 문구, 감량 약속을 만들지 않는다.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Any

from baymax.skills.diet.schema import FoodRecord, Profile

MAIN_MEALS = ("breakfast", "lunch", "dinner")
MEAL_KO = {"breakfast": "아침", "lunch": "점심", "dinner": "저녁", "morning_snack": "오전 간식",
           "afternoon_snack": "오후 간식", "evening_snack": "저녁 간식", "unknown": ""}
_EXERCISE_KO = {"RUNNING": "달리기", "WALKING": "걷기", "CYCLING": "자전거", "SWIMMING": "수영", "HIKING": "등산",
                "YOGA": "요가", "WEIGHT_MACHINE": "근력 운동", "CIRCUIT_TRAINING": "서킷 트레이닝"}


def _kcal(v: float) -> str:
    return f"{int(round(v)):,}kcal"


def bmr_kcal(profile: Profile | None, height_cm: float | None, cfg: dict[str, Any]) -> float | None:
    if not profile or profile.body_weight_kg is None or profile.age is None or profile.sex not in ("M", "F") or not height_cm:
        return None
    b = cfg["bmr"]
    return (b["weight_coef"] * profile.body_weight_kg + b["height_coef"] * height_cm + b["age_coef"] * profile.age
            + b["sex_const"][profile.sex])


def _day_fraction(day: date, now: datetime) -> float:
    if day < now.date():
        return 1.0
    return (now.hour * 60 + now.minute) / 1440


def burned_for(day: date, row: dict[str, Any] | None, bmr: float | None, now: datetime,
               cfg: dict[str, Any]) -> tuple[float | None, str | None]:
    if row is None:
        return None, None
    for src in cfg["burned_priority"]:
        if src == "device_total" and row.get("total_calories_burned_kcal") is not None:
            return float(row["total_calories_burned_kcal"]), "device_total"
        if src == "bmr_plus_active" and bmr is not None and row.get("active_calories_burned_kcal") is not None:
            return bmr * _day_fraction(day, now) + float(row["active_calories_burned_kcal"]), "bmr_plus_active"
    return None, None


def _by_day(records: list[FoodRecord]) -> dict[date, list[FoodRecord]]:
    out: dict[date, list[FoodRecord]] = defaultdict(list)
    for r in records:
        out[r.local_date].append(r)
    return out


def _intake(rs: list[FoodRecord]) -> float | None:
    vals = [r.nutrients.get("energy_kcal") for r in rs if r.nutrients.get("energy_kcal") is not None]
    return float(sum(vals)) if vals else None


def _main_meals(rs: list[FoodRecord]) -> list[str]:
    have = {r.meal_type for r in rs}
    return [m for m in MAIN_MEALS if m in have]


def _exercise_ko(t: str | None) -> str:
    return _EXERCISE_KO.get(t or "", "운동")


def activity_lines(row: dict[str, Any] | None) -> list[dict[str, str]]:
    if not row:
        return []
    out = []
    if row.get("steps") is not None:
        out.append({"label": "걸음", "value": f"{int(row['steps']):,}", "unit": "보"})
    if row.get("active_time_min") is not None:
        out.append({"label": "활동 시간", "value": f"{int(round(row['active_time_min']))}", "unit": "분"})
    if row.get("distance_m") is not None:
        out.append({"label": "이동 거리", "value": f"{row['distance_m'] / 1000:.1f}", "unit": "km"})
    return out


def energy_today(records: list[FoodRecord], activity: list[dict[str, Any]] | None, profile: Profile | None,
                 height_cm: float | None, exercise: list[dict[str, Any]] | None, now: datetime,
                 cfg: dict[str, Any]) -> dict[str, Any]:
    today = now.date()
    rs = _by_day(records).get(today, [])
    row = next((a for a in (activity or []) if a.get("date") == today.isoformat()), None)
    bmr = bmr_kcal(profile, height_cm, cfg)
    intake = _intake(rs)
    burned, burned_src = burned_for(today, row, bmr, now, cfg)

    reasons = []
    if activity is None:
        reasons.append("삼성 헬스에서 활동 읽기를 허용하면 쓴 에너지를 보여 드려요.")
    elif row is None:
        reasons.append("오늘 활동 기록이 아직 없어요.")
    elif burned is None:
        reasons.append("소모량을 계산할 값(총소모량 또는 키·체중·나이)이 없어요.")
    if intake is None:
        reasons.append("오늘 식단을 기록하면 먹은 것과 비교해 드려요.")

    # 음식 환산: 활동으로 쓴 kcal ↔ 오늘 기록한 음식 중 가장 열량이 큰 한 가지
    food_line = None
    active = row.get("active_calories_burned_kcal") if row else None
    fe = cfg["food_equivalent"]
    items = [r for r in rs if (r.nutrients.get("energy_kcal") or 0) >= fe["min_item_kcal"]]
    if active and items:
        big = max(items, key=lambda r: r.nutrients["energy_kcal"])
        pct = round(100 * active / big.nutrients["energy_kcal"])
        meal = MEAL_KO.get(big.meal_type, "")
        name = big.name or big.title
        food_line = (f"오늘 활동으로 쓴 {_kcal(active)}는 {meal + ' ' if meal else ''}{name}"
                     f"({_kcal(big.nutrients['energy_kcal'])})의 {pct}%예요.")

    ex_today = [e for e in (exercise or []) if e["start"].date() == today]
    balance = (intake - burned) if (intake is not None and burned is not None) else None
    if balance is None:
        balance_line = None
    elif abs(balance) < 50:
        balance_line = "지금까지 먹은 것과 쓴 것이 비슷해요."
    else:
        balance_line = f"지금까지 먹은 것이 쓴 것보다 {_kcal(abs(balance))} {'많아요' if balance > 0 else '적어요'}."

    return {
        "date": today.isoformat(),
        "assessable": balance is not None,
        "reasons": reasons,
        "intake_kcal": round(intake, 1) if intake is not None else None,
        "intake_items": len(rs),
        "main_meals_logged": [MEAL_KO[m] for m in _main_meals(rs)],
        "burned_kcal": round(burned, 1) if burned is not None else None,
        "burned_source": burned_src,
        "burned_label": {"device_total": "워치·폰이 잰 총소모량",
                         "bmr_plus_active": "기초대사량(추정) + 활동 소모"}.get(burned_src or ""),
        "bmr_kcal": round(bmr, 1) if bmr is not None else None,
        "active_kcal": active,
        "balance_kcal": round(balance, 1) if balance is not None else None,
        "balance_line": balance_line,
        "food_line": food_line,
        "partial_note": "하루가 끝나지 않아 지금까지의 값이에요." if balance is not None else None,
        "activity": activity_lines(row),
        "exercise": [{"title": e.get("title") or _exercise_ko(e.get("type")),
                      "minutes": int(round(e["duration_min"])) if e.get("duration_min") is not None else None,
                      "kcal": e.get("calories_kcal")} for e in ex_today],
    }


def energy_week(records: list[FoodRecord], activity: list[dict[str, Any]] | None, profile: Profile | None,
                height_cm: float | None, now: datetime, cfg: dict[str, Any], min_main_meals: int) -> dict[str, Any]:
    """오늘을 뺀 지난 7일(끝난 날만). 섭취·소모 둘 다 판정 가능한 날만 더한다."""
    wk = cfg["week"]
    end = now.date() - timedelta(days=1)
    start = end - timedelta(days=wk["days"] - 1)
    by_day = _by_day(records)
    rows = {a["date"]: a for a in (activity or [])}
    bmr = bmr_kcal(profile, height_cm, cfg)
    days = []
    for i in range(wk["days"]):
        d = start + timedelta(days=i)
        rs = by_day.get(d, [])
        mains = _main_meals(rs)
        intake = _intake(rs) if len(mains) >= min_main_meals else None
        burned, _ = burned_for(d, rows.get(d.isoformat()), bmr, now, cfg)
        days.append({"date": d.isoformat(), "intake_kcal": round(intake, 1) if intake is not None else None,
                     "burned_kcal": round(burned, 1) if burned is not None else None,
                     "all_main_meals": len(mains) == len(MAIN_MEALS),
                     "assessable": intake is not None and burned is not None})
    ok = [d for d in days if d["assessable"]]
    base = {"start": start.isoformat(), "end": end.isoformat(), "days": days, "assessable_days": len(ok),
            "min_days": wk["min_assessable_days"], "weight_trend": None, "fat_label": cfg["fat_equivalent"]["label"]}
    if len(ok) < wk["min_assessable_days"]:
        return {**base, "assessable": False,
                "summary_line": f"지난 7일 중 식단(두 끼 이상)과 활동 기록이 함께 있는 날은 {len(ok)}일이에요. "
                                f"{wk['min_assessable_days']}일이 되면 한 주 합계를 보여 드려요."}
    bal = sum(d["intake_kcal"] - d["burned_kcal"] for d in ok)
    fe = cfg["fat_equivalent"]
    fat_rounded = int(round(abs(bal) / fe["kcal_per_kg"] * 1000 / 10) * 10)
    direction = "많았어요" if bal > 0 else "적었어요"
    return {
        **base, "assessable": True, "balance_kcal": round(bal, 1), "fat_equivalent_g": fat_rounded,
        "fat_is_equivalent": True, "fat_direction": "surplus" if bal > 0 else "deficit",
        "summary_line": f"{len(ok)}일을 더하면 먹은 것이 쓴 것보다 {_kcal(abs(bal))} {direction}.",
        "fat_line": f"체지방으로 환산하면 약 {fat_rounded}g 분량이에요.",
        "caveat": "기록하지 않은 끼니는 빠져 있어 실제로 먹은 것보다 적게 잡혔을 수 있어요."
        if any(not d["all_main_meals"] for d in ok) else None,
    }
