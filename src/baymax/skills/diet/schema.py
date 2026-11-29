"""식단 Skill의 표준 입력(FoodRecord)과 사용자 프로필. 명세서 5.2.

어댑터(etl/)는 소스별 원본을 이 형태로 바꾼다. 이후 단계는 소스를 알지 못한다.
영양소 값 None은 "모름"이고 0은 "0으로 기록됨"이다. 둘을 바꾸지 않는다.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime

MAIN_MEALS = ("breakfast", "lunch", "dinner")
SNACKS = ("morning_snack", "afternoon_snack", "evening_snack")
MEAL_TYPES = MAIN_MEALS + SNACKS + ("unknown",)

# 분석에 쓰는 영양소와 단위. 단위가 확인되지 않은 필드는 여기에 넣지 않는다.
NUTRIENTS = (
    "energy_kcal",
    "protein_g",
    "carbohydrate_g",
    "fat_g",
    "saturated_fat_g",
    "trans_fat_g",
    "sugar_g",
    "fiber_g",
    "sodium_mg",
    "potassium_mg",
    "cholesterol_mg",
)
MACROS = ("protein_g", "carbohydrate_g", "fat_g")
# 총열량 대비 비율을 내는 영양소와 에너지 환산 계수 (Atwater). 판정 기준이 아니라 물리 상수다.
KCAL_PER_G = {"protein_g": 4, "carbohydrate_g": 4, "fat_g": 9, "saturated_fat_g": 9, "sugar_g": 4}
ENERGY_SHARE_NUTRIENTS = tuple(KCAL_PER_G)


@dataclass(frozen=True)
class Quantity:
    amount: float
    unit: str


@dataclass(frozen=True)
class FoodRecord:
    record_id: str
    source: str
    logged_at: datetime  # 기록의 현지 시각. 끼니 슬롯 기본값(08/12/18/20시)일 수 있다.
    local_date: date
    meal_type: str
    title: str  # 원본 식품명 그대로. 카탈로그 정확 매칭에 쓴다.
    name: str
    brand: str | None
    nutrients: dict[str, float | None]
    quantity: Quantity | None  # 원본에 섭취 분량이 없으면 None
    updated_at: datetime | None
    notes: tuple[str, ...] = field(default=())


@dataclass(frozen=True)
class Profile:
    population: str | None  # adult | pregnancy | child_adolescent | None(미상)
    sex: str | None
    age: int | None
    body_weight_kg: float | None
    source: str
