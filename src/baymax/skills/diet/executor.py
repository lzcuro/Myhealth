"""weekly_diet_analysis 실행기. 명세서 3.2, 4.3, 7.2, 10.

Agent가 넘긴 tool arguments를 검증하고 내부 모듈을 정해진 순서로 실행한다.
기간 → 기록 필터 → 각성 성분 → 분석 JSON → 점수 → evidence → Insight Rules → 차트.
"""

from __future__ import annotations

import hashlib
import json
from datetime import date
from typing import Any

from baymax.config import DietConfig, load_diet_config
from baymax.skills.diet.analysis import build_nutrition_analysis
from baymax.skills.diet.evidence import build_evidence
from baymax.skills.diet.limitations import build_limitations
from baymax.skills.diet.period import DEFAULT_TIMEZONE, resolve_period
from baymax.skills.diet.rules import evaluate_insight_rules
from baymax.skills.diet.schema import FoodRecord, Profile
from baymax.skills.diet.score import compute_diet_score
from baymax.skills.diet.stimulant import StimulantCatalog

SCHEMA_VERSION = "1.0"
SKILL = "weekly_diet_analysis"
SCOPES = ("nutrient_balance", "meal_distribution", "stimulant_intake", "daily_trend")
GOALS = ("general_wellness", "muscle_gain", "weight_management", "sports_performance", "stimulant_monitoring",
         "nutrient_balance")
GOAL_SOURCES = ("explicit_query", "saved_profile", "default")
# scope → Analysis JSON 섹션. data_quality, diet_score, insights, evidence는 항상 포함한다.
SCOPE_SECTIONS = {
    "nutrient_balance": "weekly_summary",
    "meal_distribution": "meal_distribution",
    "stimulant_intake": "stimulants",
    "daily_trend": "daily_series",
}


class InvalidArguments(ValueError):
    pass


def validate_arguments(args: dict[str, Any]) -> dict[str, Any]:
    required = ("start_date", "end_date", "analysis_scope", "coaching_goal", "goal_source", "include_chart_data")
    missing = [k for k in required if k not in args]
    if missing:
        raise InvalidArguments(f"missing: {missing}")
    scope = args["analysis_scope"]
    if not scope or any(s not in SCOPES for s in scope):
        raise InvalidArguments(f"analysis_scope: {scope}")
    if args["coaching_goal"] not in GOALS or args["goal_source"] not in GOAL_SOURCES:
        raise InvalidArguments("coaching_goal/goal_source")
    if not isinstance(args["include_chart_data"], bool):
        raise InvalidArguments("include_chart_data")
    return {**args, "start_date": date.fromisoformat(args["start_date"]), "end_date": date.fromisoformat(args["end_date"])}


def _request_id(args: dict[str, Any], records: list[FoodRecord]) -> str:
    payload = json.dumps({"args": {k: str(v) for k, v in sorted(args.items())},
                          "records": sorted(r.record_id for r in records)}, ensure_ascii=False)
    return "req-" + hashlib.sha1(payload.encode()).hexdigest()[:12]


def _charts(analysis: dict[str, Any]) -> dict[str, Any]:
    charts: dict[str, Any] = {}
    daily = analysis.get("daily_series")
    if daily is None:
        return charts
    if "stimulants" in analysis:
        limit = analysis["stimulants"]["caffeine"]["daily_limit_mg"]
        charts["caffeine_daily"] = {
            "chart_id": "caffeine_daily", "type": "line", "title": "일별 카페인 섭취량", "x_key": "date",
            "series": [{"key": "caffeine_known_subtotal_mg", "label": "확인된 섭취량", "unit": "mg"},
                       {"key": "configured_limit_mg", "label": "일일 기준", "unit": "mg"}],
            "data": [{"date": d["date"], "caffeine_known_subtotal_mg": d["caffeine_mg_known_subtotal"],
                      "configured_limit_mg": limit, "status": d["caffeine_total_status"]} for d in daily],
        }
    sodium_limit = analysis.get("weekly_summary", {}).get("sodium", {}).get("daily_limit_mg")
    charts["daily_energy_sodium"] = {
        "chart_id": "daily_energy_sodium", "type": "bar", "title": "일별 열량·나트륨 (기록된 식사 기준)", "x_key": "date",
        "series": [{"key": "energy_kcal", "label": "열량", "unit": "kcal"},
                   {"key": "sodium_mg", "label": "나트륨", "unit": "mg"},
                   {"key": "sodium_reference_mg", "label": "나트륨 참조 기준", "unit": "mg"}],
        "data": [{"date": d["date"], "energy_kcal": d["energy_kcal"], "sodium_mg": d["sodium_mg"],
                  "sodium_reference_mg": sodium_limit, "status": d["record_status"],
                  "eligible_for_scoring": d["eligible_for_scoring"]} for d in daily],
    }
    shares = analysis.get("weekly_summary", {}).get("energy_share_pct")
    if shares and any(v is not None for v in shares["values"].values()):
        charts["energy_share"] = {
            "chart_id": "energy_share", "type": "bar", "title": "총열량 대비 비율 (기록된 식사 기준)",
            "basis": shares["basis"],
            "data": [{"nutrient": k, "share_pct": v, **{b: shares["reference"].get(k, {}).get(b) for b in ("min", "max")}}
                     for k, v in shares["values"].items()],
        }
    md = analysis.get("meal_distribution")
    if md:
        charts["meal_distribution"] = {
            "chart_id": "meal_distribution", "type": "stacked_bar", "title": "끼니별 열량 분포",
            "data": [{"meal_type": m, "energy_kcal": md["energy_kcal_by_meal"][m],
                      "share_pct": md["energy_share_pct_by_meal"][m]}
                     for m, c in md["record_count_by_meal"].items() if c],
        }
    return charts


def weekly_diet_analysis(
    arguments: dict[str, Any],
    records: list[FoodRecord],
    profile: Profile,
    today: date,
    cfg: DietConfig | None = None,
    timezone: str = DEFAULT_TIMEZONE,
) -> dict[str, Any]:
    cfg = cfg or load_diet_config()
    args = validate_arguments(arguments)
    period = resolve_period(args["start_date"], args["end_date"], today, timezone)
    catalog = StimulantCatalog(cfg.catalog)

    body = build_nutrition_analysis(records, period, profile, cfg, catalog)
    analysis: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "request_id": _request_id(arguments, records),
        "skill": SKILL,
        "period": {"start_date": period.start.isoformat(), "end_date": period.end.isoformat(), "timezone": period.timezone},
        "goal": {"value": args["coaching_goal"], "source": args["goal_source"]},
        "profile": {"population": profile.population, "source": profile.source},
        "config_versions": {"diet_score": cfg.score["score_version"], "catalog": cfg.catalog["catalog_version"]},
        **body,
    }
    # 점수는 scope와 무관하게 전체 일별 값으로 계산한 뒤, 출력 섹션만 scope로 줄인다.
    analysis["diet_score"] = compute_diet_score(analysis, cfg)
    for scope, section in SCOPE_SECTIONS.items():
        if scope not in args["analysis_scope"]:
            analysis.pop(section, None)

    analysis["evidence"] = build_evidence(analysis)
    analysis["insights"], analysis["alerts"] = evaluate_insight_rules(analysis, cfg)
    analysis["limitations"] = build_limitations(analysis)
    if args["include_chart_data"]:
        analysis["charts"] = _charts(analysis)
    return analysis


def weekly_diet_trend(
    arguments: dict[str, Any],
    records: list[FoodRecord],
    profile: Profile,
    today: date,
    cfg: DietConfig | None = None,
    trend_cfg: dict[str, Any] | None = None,
    timezone: str = DEFAULT_TIMEZONE,
) -> dict[str, Any]:
    """최근 3주(rolling 7일 × 3)를 따로 분석하고 주간 비교를 만든다.

    docs/decisions/2026-11-29-weekly-trend-comparison.md. arguments의 start_date/end_date는 무시하고
    today로 끝나는 7일, 그 전 7일, 그 전 7일을 쓴다. analyses는 오래된 주 → 이번 주 순서다.
    """
    from datetime import timedelta

    from baymax.config import load_weekly_trend_config
    from baymax.skills.diet.trend import build_weekly_trend

    cfg = cfg or load_diet_config()
    trend_cfg = trend_cfg or load_weekly_trend_config()
    n, days = trend_cfg["week_count"], trend_cfg["week_days"]
    analyses = []
    for k in range(n - 1, -1, -1):
        end = today - timedelta(days=days * k)
        start = end - timedelta(days=days - 1)
        args = {**arguments, "start_date": start.isoformat(), "end_date": end.isoformat()}
        analyses.append(weekly_diet_analysis(args, records, profile, today, cfg, timezone))
    return {"analyses": analyses, "trend": build_weekly_trend(analyses, trend_cfg)}
