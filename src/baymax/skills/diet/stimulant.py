"""extract_stimulant_content. 명세서 6.

삼성 헬스 식품명이 카탈로그 match_titles(사용자 확인)와 정확히 일치하고,
제품과 성분이 verified일 때만 mg를 낸다. 그 외 각성 성분 후보는 unknown이며 mg를 만들지 않는다.
브랜드만 맞는 제품은 suggested_catalog_ids로 제안만 한다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from baymax.skills.diet.normalize import normalize_title
from baymax.skills.diet.schema import FoodRecord

COMPOUNDS = ("caffeine", "taurine")


@dataclass(frozen=True)
class CompoundAmount:
    amount_mg: float | None
    status: str  # verified | unknown
    evidence_ref: str | None


@dataclass(frozen=True)
class StimulantMatch:
    record_id: str
    # exact_match | no_match | product_not_verified | quantity_missing | unit_mismatch | not_candidate
    match_status: str
    catalog_id: str | None
    compounds: dict[str, CompoundAmount]
    needs_user_clarification: bool
    suggested_catalog_ids: tuple[str, ...] = field(default=())

    @property
    def is_candidate(self) -> bool:
        return self.match_status != "not_candidate"


def _keyword_pattern(keyword: str) -> re.Pattern[str]:
    kw = re.escape(keyword.lower())
    # 영문 키워드는 단어 경계로만 맞춘다 ("tea"가 "steak"에 걸리지 않게).
    return re.compile(rf"\b{kw}\b" if keyword.isascii() else kw)


class StimulantCatalog:
    def __init__(self, catalog: dict[str, Any]):
        self._keywords = [_keyword_pattern(k) for k in catalog.get("candidate_keywords", [])]
        self._titles: dict[str, tuple[dict[str, Any], float]] = {}
        self._by_brand: dict[str, list[str]] = {}
        for product in catalog.get("products", []):
            for entry in product.get("match_titles", []):
                self._titles[normalize_title(entry["title"])] = (product, float(entry.get("servings_per_logged_item", 1)))
            self._by_brand.setdefault(product["brand"], []).append(product["catalog_id"])
        self._brand_aliases = [
            (normalize_title(alias), brand)
            for brand, aliases in catalog.get("brand_aliases", {}).items()
            for alias in [brand, *aliases]
        ]

    def is_candidate(self, title: str) -> bool:
        key = normalize_title(title)
        return key in self._titles or any(p.search(key) for p in self._keywords)

    def suggest(self, record: FoodRecord) -> tuple[str, ...]:
        """브랜드가 같은 카탈로그 제품. 사용자 확인용이며 함량 계산에 쓰지 않는다."""
        text = normalize_title(record.title)
        brands = {brand for alias, brand in self._brand_aliases if alias in text}
        return tuple(cid for brand in sorted(brands) for cid in self._by_brand.get(brand, []))

    def extract(self, record: FoodRecord) -> StimulantMatch:
        if not self.is_candidate(record.title):
            return StimulantMatch(record.record_id, "not_candidate", None, {}, False)

        hit = self._titles.get(normalize_title(record.title))
        if hit is None:
            return self._unknown(record, "no_match", None, self.suggest(record))
        product, servings_per_item = hit
        if product["verification"]["status"] != "verified":
            return self._unknown(record, "product_not_verified", product["catalog_id"])

        basis = product["serving_basis"]
        if record.quantity is None:
            servings = servings_per_item / basis["amount"]
        elif record.quantity.unit == basis["unit"]:
            servings = record.quantity.amount / basis["amount"]
        else:
            return self._unknown(record, "unit_mismatch", product["catalog_id"])

        compounds = {}
        for name in COMPOUNDS:
            entry = product.get("compounds", {}).get(name)
            if entry and entry.get("status") == "verified":
                compounds[name] = CompoundAmount(
                    round(entry["amount_mg_per_basis"] * servings, 3), "verified", product["catalog_id"]
                )
            else:
                compounds[name] = CompoundAmount(None, "unknown", None)
        needs = compounds["caffeine"].status == "unknown"
        return StimulantMatch(record.record_id, "exact_match", product["catalog_id"], compounds, needs)

    @staticmethod
    def _unknown(record: FoodRecord, status: str, catalog_id: str | None,
                 suggested: tuple[str, ...] = ()) -> StimulantMatch:
        compounds = {name: CompoundAmount(None, "unknown", None) for name in COMPOUNDS}
        return StimulantMatch(record.record_id, status, catalog_id, compounds, True, suggested)
