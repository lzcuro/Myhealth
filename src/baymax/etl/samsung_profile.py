"""Samsung Health 내보내기 user_profile CSV → Profile.

대상군은 나이로만 정한다. 임신 여부는 고려하지 않는다 (docs/decisions/2026-11-03-score-caffeine-cap-and-no-pregnancy.md).
나이를 모르면 미상(None)이다.
"""

from __future__ import annotations

import csv
from datetime import date
from pathlib import Path
from typing import Any

from baymax.skills.diet.schema import Profile

ADULT_AGE = 19


def _age(birth: date, today: date) -> int:
    return today.year - birth.year - ((today.month, today.day) < (birth.month, birth.day))


def population_of(age: int | None) -> str | None:
    if age is None:
        return None
    return "child_adolescent" if age < ADULT_AGE else "adult"


def read_profile_values(csv_path: Path) -> dict[str, str]:
    with Path(csv_path).open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.reader(f))
    header = rows[1]  # 첫 줄은 데이터 타입 메타 행이다.
    values: dict[str, str] = {}
    for row in rows[2:]:
        item = dict(zip(header, row))
        value = next(
            (item[k] for k in ("text_value", "float_value", "double_value", "int_value", "long_value") if item.get(k)),
            "",
        )
        values[item["key"]] = value.strip()
    return values


def load_profile(csv_path: Path | None, today: date, overrides: dict[str, Any] | None = None) -> Profile:
    values = read_profile_values(csv_path) if csv_path else {}
    overrides = overrides or {}

    birth = values.get("birth_date")
    age = _age(date(int(birth[:4]), int(birth[4:6]), int(birth[6:8])), today) if birth else None
    sex = overrides.get("sex") or values.get("gender") or None
    weight = overrides.get("body_weight_kg") or (float(values["weight"]) if values.get("weight") else None)
    population = overrides.get("population") or population_of(age)
    return Profile(
        population=population,
        sex=sex,
        age=age,
        body_weight_kg=weight,
        source="samsung_health_user_profile" if csv_path else "overrides",
    )
