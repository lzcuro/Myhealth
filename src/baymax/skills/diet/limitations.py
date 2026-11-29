"""사용자에게 보여 줄 분석의 한계. 코드가 Analysis JSON에서 만든다.

LLM에 맡기면 한계가 없는 주에도 칸을 채우려고 없는 문제를 지어낸다.
docs/decisions/2026-11-04-rule-based-limitations.md
"""

from __future__ import annotations

from typing import Any


def _dates(days: list[str]) -> str:
    return ", ".join(f"{int(d[5:7])}월 {int(d[8:10])}일" for d in days)


def build_limitations(analysis: dict[str, Any]) -> list[dict[str, str]]:
    """[{"code": 한계 코드, "text": 문장}]. 한계가 없으면 빈 목록이다."""
    dq = analysis["data_quality"]
    score = analysis.get("diet_score", {})
    items = analysis.get("stimulants", {}).get("items", [])
    out: list[dict[str, str]] = []

    def add(code: str, text: str) -> None:
        out.append({"code": code, "text": text})

    if dq["days_without_records"]:
        add("record_gaps", f"{_dates(dq['days_without_records'])}은 식단 기록이 없어 분석에서 빠졌습니다.")
    if dq["low_meal_coverage_days"]:
        add("record_gaps", f"{_dates(dq['low_meal_coverage_days'])}은 주요 끼니 기록이 적어 평균과 비율 계산에서 빠졌습니다.")
    if score.get("status") == "insufficient_data":
        why = "기록이" if score.get("reason") == "too_few_eligible_days" else "판정할 수 있는 항목이"
        add("not_scored", f"{why} 부족해 이번 주 식단 점수를 매기지 못했습니다.")
    if dq["records_with_missing_macros"]:
        add("missing_macros", f"탄수화물·단백질·지방 값이 빠진 식사 기록이 {dq['records_with_missing_macros']}건 있습니다.")
    titles = sorted({i["title"] for i in items if i["caffeine_status"] == "unknown"})
    if titles:
        add("stimulant_unknown", f"카페인 함량을 확인하지 못한 제품이 있습니다: {', '.join(titles)}.")
    if analysis.get("profile", {}).get("population") is None:
        add("age_unknown", "프로필에 나이가 없어 나이별 참조 기준을 적용하지 못했습니다.")
    return out
