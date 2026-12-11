"""식품명 정규화. 카탈로그 매칭 키와 이름·브랜드 분리에 쓴다."""

from __future__ import annotations

import re
import unicodedata

# 삼성 헬스 식품명은 "식품명(브랜드)" 형식이 많다.
_TRAILING_BRAND = re.compile(r"^(?P<name>.+?)\s*\((?P<brand>[^()]+)\)\s*$")


def normalize_title(title: str) -> str:
    text = unicodedata.normalize("NFC", title).strip().lower()
    return re.sub(r"\s+", " ", text)


def split_brand(title: str) -> tuple[str, str | None]:
    text = unicodedata.normalize("NFC", title).strip()
    m = _TRAILING_BRAND.match(text)
    if not m:
        return text, None
    return m.group("name").strip(), m.group("brand").strip()
