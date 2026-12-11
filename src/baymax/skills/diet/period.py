"""분석 기간. 명세서 4.1. 양끝 날짜 포함."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

DEFAULT_TIMEZONE = "Asia/Seoul"


class InvalidPeriod(ValueError):
    pass


@dataclass(frozen=True)
class Period:
    start: date
    end: date
    timezone: str = DEFAULT_TIMEZONE

    @property
    def days(self) -> list[date]:
        return [self.start + timedelta(days=i) for i in range((self.end - self.start).days + 1)]

    @property
    def length(self) -> int:
        return (self.end - self.start).days + 1


def rolling_period(today: date, days: int = 7, timezone: str = DEFAULT_TIMEZONE) -> Period:
    """종료일 포함 최근 N일 (TC-01)."""
    return Period(today - timedelta(days=days - 1), today, timezone)


def resolve_period(start: date, end: date, today: date, timezone: str = DEFAULT_TIMEZONE) -> Period:
    if start > end:
        raise InvalidPeriod("invalid_range")
    if start > today:
        raise InvalidPeriod("future_period")
    return Period(start, min(end, today), timezone)
