"""Samsung Health Data SDK 내보내기(ExportWeekActivity JSON) → FoodRecord.

필드 추출, 단위 통일, 결측 처리, 시간 정규화를 여기서 끝낸다.
원본 파일은 읽기만 한다.

결측 정책 (docs/decisions/2026-10-28-diet-score-and-sdk-nutrition.md):
- JSON에 키가 없으면 None. ExportWeekActivity는 SDK가 null을 주면 키를 쓰지 않는다.
- vitaminA·vitaminC·calcium·iron은 SDK 단위를 확인하지 못해 분석 필드로 옮기지 않는다.
- 열량 > 0인데 단백질·탄수화물·지방이 모두 0이면 매크로 미입력으로 보고 셋 다 None.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from baymax.skills.diet.normalize import split_brand
from baymax.skills.diet.schema import MACROS, FoodRecord

SOURCE = "samsung_health_sdk"

MEAL_TYPE_MAP = {
    "BREAKFAST": "breakfast",
    "LUNCH": "lunch",
    "DINNER": "dinner",
    "MORNING_SNACK": "morning_snack",
    "AFTERNOON_SNACK": "afternoon_snack",
    "EVENING_SNACK": "evening_snack",
}

# SDK 필드 → (표준 필드). SDK 단위가 표준 단위와 같은 필드만 둔다.
FIELD_MAP = {
    "calories": "energy_kcal",
    "protein": "protein_g",
    "carbohydrate": "carbohydrate_g",
    "totalFat": "fat_g",
    "saturatedFat": "saturated_fat_g",
    "transFat": "trans_fat_g",
    "sugar": "sugar_g",
    "dietaryFiber": "fiber_g",
    "sodium": "sodium_mg",
    "potassium": "potassium_mg",
    "cholesterol": "cholesterol_mg",
}
UNCONFIRMED_UNIT_FIELDS = ("vitaminA", "vitaminC", "calcium", "iron")


def parse_instant(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def parse_offset(value: str) -> timezone:
    sign = -1 if value.startswith("-") else 1
    hours, minutes = value.lstrip("+-").split(":")[:2]
    return timezone(sign * timedelta(hours=int(hours), minutes=int(minutes)))


def load_raw_nutrition(paths: Iterable[Path]) -> list[dict[str, Any]]:
    """여러 내보내기 파일을 읽고 uid가 같은 기록은 updateTime이 가장 늦은 것만 남긴다 (TC-14)."""
    latest: dict[str, dict[str, Any]] = {}
    for path in paths:
        with Path(path).open(encoding="utf-8") as f:
            export = json.load(f)
        for raw in export.get("nutrition", []):
            uid = raw["uid"]
            kept = latest.get(uid)
            if kept is None or raw.get("updateTime", "") > kept.get("updateTime", ""):
                latest[uid] = raw
    return list(latest.values())


def _number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    # SDK float32 값(18.800001 등)의 꼬리를 정리한다.
    return round(float(value), 3)


def to_food_record(raw: dict[str, Any]) -> FoodRecord:
    notes: list[str] = []
    tz = parse_offset(raw["zoneOffset"])
    logged_at = parse_instant(raw["startTime"]).astimezone(tz)
    updated = raw.get("updateTime")

    nutrients = {std: _number(raw.get(sdk)) for sdk, std in FIELD_MAP.items()}
    if any(raw.get(f) is not None for f in UNCONFIRMED_UNIT_FIELDS):
        notes.append("unconfirmed_unit_fields_dropped")

    energy = nutrients["energy_kcal"]
    if energy and energy > 0 and all(nutrients[m] == 0 for m in MACROS):
        for m in MACROS:
            nutrients[m] = None
        notes.append("macros_all_zero_treated_as_missing")

    meal_type = MEAL_TYPE_MAP.get(raw.get("mealType") or "", "unknown")
    title = raw.get("title") or ""
    name, brand = split_brand(title)
    return FoodRecord(
        record_id=raw["uid"],
        source=SOURCE,
        logged_at=logged_at,
        local_date=logged_at.date(),
        meal_type=meal_type,
        title=title,
        name=name,
        brand=brand,
        nutrients=nutrients,
        quantity=None,  # ExportWeekActivity JSON에는 섭취 분량 필드가 없다.
        updated_at=parse_instant(updated) if updated else None,
        notes=tuple(notes),
    )


def load_food_records(paths: Iterable[Path]) -> list[FoodRecord]:
    records = [to_food_record(raw) for raw in load_raw_nutrition(paths)]
    return sorted(records, key=lambda r: (r.logged_at, r.record_id))


# ---------- sdk_export.v2: 프로필·활동·운동·수분 (docs/decisions/2026-12-07-today-snapshot-format.md) ----------
# None = 권한 없음 또는 v1 파일(키 없음). 빈 배열 = 기록 없음. 둘을 구분해 돌려주고 0으로 채우지 않는다.

V2_KEYS = ("profile", "activity_daily", "exercise", "water", "water_goal_ml")
GENDER_MAP = {"GENDER_MALE": "M", "MALE": "M", "M": "M", "GENDER_FEMALE": "F", "FEMALE": "F", "F": "F"}


def load_export_v2(path: Path) -> dict[str, Any]:
    """v2 키만 읽는다. v1 파일이면 모든 키가 None이다. 식단은 load_food_records가 따로 읽는다."""
    with Path(path).open(encoding="utf-8") as f:
        export = json.load(f)
    out: dict[str, Any] = {k: export.get(k) for k in V2_KEYS}
    out["schema"] = export.get("schema") or "sdk_export.v1"
    out["read_at"] = export.get("read_at")
    return out


def profile_from_v2(raw: dict[str, Any] | None, today: Any):
    """v2 profile → Profile. 없으면 None(호출한 쪽이 app_settings로 돌아간다). 한 항목이 없으면 그 항목만 None."""
    from datetime import date as _date

    from baymax.etl.samsung_profile import _age, population_of
    from baymax.skills.diet.schema import Profile

    if not raw:
        return None
    birth = raw.get("date_of_birth")
    age = None
    if birth:
        try:
            age = _age(_date.fromisoformat(str(birth)[:10]), today)
        except ValueError:
            age = None
    return Profile(population=population_of(age), sex=GENDER_MAP.get(str(raw.get("gender") or "")), age=age,
                   body_weight_kg=_number(raw.get("weight_kg")), source="samsung_health")


def _local(raw: dict[str, Any], key: str = "startTime") -> datetime:
    t = parse_instant(raw[key])
    off = raw.get("zoneOffset")
    return t.astimezone(parse_offset(off)) if off else t


def water_entries(raw: list[dict[str, Any]] | None) -> list[tuple[datetime, float]] | None:
    """[(현지 시각, mL)]. 권한 없으면 None."""
    if raw is None:
        return None
    out = [(_local(w), float(w["amount_ml"])) for w in raw if w.get("amount_ml") is not None]
    return sorted(out, key=lambda x: x[0])


def exercise_entries(raw: list[dict[str, Any]] | None) -> list[dict[str, Any]] | None:
    """[{start(현지), type, title, duration_min, calories_kcal}]. 권한 없으면 None."""
    if raw is None:
        return None
    out = []
    for e in raw:
        out.append({"start": _local(e), "type": e.get("exerciseType"), "title": e.get("customTitle"),
                    "duration_min": _number(e.get("duration_min")), "calories_kcal": _number(e.get("calories_kcal"))})
    return sorted(out, key=lambda x: x["start"])
