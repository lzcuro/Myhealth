"""앱(Kotlin)과 Baymax Python 파이프라인 사이의 다리. docs/decisions/2026-11-29-s25-demo-app.md

PC 평가와 같은 코드(src/baymax)를 그대로 쓴다. Kotlin은 데이터 읽기, 화면, LLM 호출(LiteRT-LM)만 한다.

  init(root)                       config/와 data/catalog/를 복사한 위치를 알려 준다. 다른 함수보다 먼저 부른다.
  prepare(sdk_json, today, ...)    3주 분석 → 주간 비교 → 추천 재료 → 코칭 프롬프트. analysis는 work_dir에 저장한다.
  finish(work_dir, output_text, attempt)
                                   모델 출력 파싱 → Grounding → 화면용 JSON. 파싱 실패면 엔진만으로 만든 기본 화면.
                                   다시 생성할 실패면 "retry"(이유, 코칭 입력 끝에 붙일 피드백)를 함께 준다.

반환값은 모두 JSON 문자열이다.
"""

from __future__ import annotations

import json
import os
from datetime import date
from pathlib import Path
from typing import Any

PROMPT_VERSION = "diet_coaching_v3_act"  # v3_trend + 추천 재료 (docs/decisions/2026-11-30-recommendation-material.md)


def init(root: str) -> str:
    os.environ["BAYMAX_ROOT"] = root
    import baymax.config as config  # noqa: F401  ROOT가 여기서 정해진다

    if str(config.ROOT) != root:
        raise RuntimeError(f"baymax.config was imported before init(): {config.ROOT}")
    return json.dumps({"root": root, "config_ok": (Path(root) / "config" / "weekly_trend.yaml").is_file()})


def _profile(sex: str, age: int, weight: float):
    from baymax.etl.samsung_profile import population_of
    from baymax.skills.diet.schema import Profile

    return Profile(population=population_of(age), sex=sex or None, age=age, body_weight_kg=weight or None,
                   source="app_settings")


def _fmt_value(v: Any, unit: str, assessed: Any = None) -> str:
    if v is None:
        return "-"
    if isinstance(v, float) and v.is_integer() and unit in ("days", "points"):
        v = int(v)
    if assessed is not None:
        return f"{assessed}일 중 {v}일"
    return {"points": f"{v}점", "days": f"{v}일", "mg/day": f"{v}mg", "g/day": f"{v}g", "%": f"{v}%"}.get(unit, f"{v}{unit}")


_STATUS_KO = {"within": "기준 안", "below": "기준보다 낮음", "above": "기준보다 높음"}


def _cards(analysis: dict[str, Any]) -> dict[str, Any]:
    """화면의 지난주 대비 목록. 숫자는 엔진 값 그대로이고 LLM 문장이 아니다."""
    from baymax.config import load_weekly_trend_config

    trend = analysis.get("trend") or {}
    out: dict[str, Any] = {"available": bool(trend.get("available")), "improved": [], "worsened": [],
                           "still_out": [], "not_compared": []}
    if not trend:
        return out
    cfg = {m["id"]: m for m in load_weekly_trend_config()["metrics"]}
    rows = {m["metric_id"]: m for m in trend["metrics"]}
    weeks = trend["weeks"]
    out["weeks"] = [{"label": w["label"], "start": w["start_date"], "end": w["end_date"],
                     "eligible_days": w["eligible_days"], "comparable": w["comparable"]} for w in weeks]
    if not out["available"]:
        return out

    def line(row: dict[str, Any]) -> str:
        m = cfg[row["metric_id"]]
        assessed = row.get("days_assessed") or [None] * len(row["values"])
        old = _fmt_value(row["values"][-2], m["unit"], assessed[-2])
        new = _fmt_value(row["values"][-1], m["unit"], assessed[-1])
        text = f"{m['label_ko']}: {old} → {new}"
        tags = []
        if row.get("reference_status") and row["reference_status"][-1]:
            tags.append(_STATUS_KO[row["reference_status"][-1]])
        if row["streak"] == "two_weeks_improved":
            tags.append("두 주 연속 나아짐")
        elif row["streak"] == "two_weeks_worsened":
            tags.append("두 주 연속 나빠짐")
        return text + (f" ({', '.join(tags)})" if tags else "")

    for metric_id in trend["highlights"]:
        row = rows[metric_id]
        out[row["change"]].append(line(row))
    caf = rows.get("caffeine_over_days")
    if caf and caf["change"] == "not_comparable" and any(v is not None for v in caf["values"][-2:]):
        out["not_compared"].append("카페인: 카페인 음료 기록이 없는 주가 있어 비교하지 않았습니다.")
    return out


def prepare(root: str, sdk_json_path: str, today_iso: str, sex: str, age: int, weight: float, work_dir: str) -> str:
    if os.environ.get("BAYMAX_ROOT") != root:
        init(root)
    from baymax.agent.coaching import build_messages
    from baymax.etl.samsung_sdk import load_food_records
    from baymax.skills.diet.executor import SCOPES, weekly_diet_trend
    from baymax.skills.diet.actions import attach_actions, build_action_material
    from baymax.skills.diet.trend import attach_trend
    from baymax.visuals import build_visuals

    today = date.fromisoformat(today_iso)
    records = load_food_records([Path(sdk_json_path)])
    args = {"start_date": today_iso, "end_date": today_iso, "analysis_scope": list(SCOPES),
            "coaching_goal": "general_wellness", "goal_source": "default", "include_chart_data": True}
    out = weekly_diet_trend(args, records, _profile(sex, int(age), float(weight)), today)
    analysis = attach_trend(out["analyses"][-1], out["trend"])
    previous = out["analyses"][-2] if len(out["analyses"]) >= 2 else None
    analysis = attach_actions(analysis, build_action_material(analysis, previous))
    wd = Path(work_dir)
    wd.mkdir(parents=True, exist_ok=True)
    (wd / "analysis.json").write_text(json.dumps(analysis, ensure_ascii=False), encoding="utf-8")
    messages = build_messages(analysis, PROMPT_VERSION)
    dq = analysis["data_quality"]
    return json.dumps({
        "system": messages[0]["content"],
        "user": messages[1]["content"],
        "prompt_version": PROMPT_VERSION,
        "period": analysis["period"],
        "record_count": len(records),
        "eligible_days": dq["eligible_days"],
        "score": analysis["diet_score"].get("score"),
        "cards": _cards(analysis),
        "engine": _engine_detail(analysis),
        "input_chars": len(messages[0]["content"]) + len(messages[1]["content"]),
        "visuals": build_visuals(analysis),  # 엔진 값 차트 카드(LLM과 무관). docs/decisions/2026-11-30-visual-cards.md
    }, ensure_ascii=False)


def _engine_detail(analysis: dict[str, Any]) -> dict[str, Any]:
    """파이프라인 화면(개발·QA용)에 보일 엔진 판정 요약. 숫자는 엔진 값 그대로다."""
    trend = analysis.get("trend") or {}
    rows = {m["metric_id"]: m for m in trend.get("metrics", [])}
    actions = analysis.get("actions") or {}
    by_ref = {e["ref"]: e for e in analysis.get("evidence", [])}

    def action_line(ins_id: str, item: dict[str, Any]) -> str:
        if item["kind"] == "reduce":
            foods = [f"{by_ref[r]['food']}({by_ref[r]['date'][5:]} {by_ref[r]['meal_type']})" for r in item["records"]]
            return f"{ins_id} 줄이기 {item['nutrient']}: {', '.join(foods) or '관찰의 기여 식품'} / 방법: {', '.join(item['ways'])}"
        avg = by_ref[item["meal_average"]]["value"]
        return (f"{ins_id} 늘리기 {item['nutrient']}: {item['meal_type']} 한 끼 평균 {avg} / 기록 {', '.join(item['meal_foods'])}"
                f" / 권할 식품 {', '.join(item['add_foods'])}")

    changes = []
    for mid, items in (actions.get("changes") or {}).items():
        for c in items:
            n_old, n_new = (by_ref[r]["value"] for r in c["refs"])
            changes.append(f"{mid}: {c['food']} 지난주 {n_old}회 → 이번 주 {n_new}회")
    return {
        "insights": [f"{i['id']} {i['rule_id']} (priority {i['priority']})" for i in analysis.get("insights", [])],
        "trend_available": bool(trend.get("available")),
        "weeks": [f"{w['label']} {w['start_date']}~{w['end_date']} eligible {w['eligible_days']}일"
                  + ("" if w["comparable"] else " (비교 불가)") for w in trend.get("weeks", [])],
        "highlights": [f"{m} {rows[m]['change']} {rows[m]['values']}" for m in trend.get("highlights", [])],
        "focus": (trend.get("focus") or {}).get("metric_id") or (trend.get("focus") or {}).get("insight_id"),
        "actions": [action_line(k, v) for k, v in (actions.get("items") or {}).items()],
        "changes": changes,
        "evidence_count": len(analysis.get("evidence", [])),
    }


def _fallback(analysis: dict[str, Any]) -> dict[str, Any]:
    """LLM 없이 엔진 판정 문장만으로 만든 화면 (아키텍처 결정 4절의 실패 대체 경로)."""
    from baymax.agent.coaching_v3 import build_coaching_context_v3

    ctx = build_coaching_context_v3(analysis)
    lines = [ctx["diet_score"]["meaning"]]
    if "caffeine" in ctx:
        lines.append(ctx["caffeine"]["meaning"])
    lines += [i["meaning"] + (f" (방향: {i['direction']})" if i.get("direction") else "") for i in ctx["insights"]]
    # 해석 문장 가운데 모델에게 주는 지시("…말하지 않는다")는 사용자 화면에서 뺀다
    def user_facing(text: str) -> str:
        keep = [s for s in text.replace(". ", ".\n").split("\n") if "않는다" not in s and "ev-" not in s]
        return " ".join(keep).strip()
    return {"lines": [t for t in map(user_facing, lines) if t]}


def finish(work_dir: str, output_text: str, attempt: int = 1) -> str:
    """attempt: 몇 번째 생성의 출력인가(1부터). MAX_RETRIES번 다시 만든 뒤에는 retry를 주지 않는다."""
    from baymax.agent import retry
    from baymax.agent.parse import ParseError, parse_coaching_draft
    from baymax.grounding.validate_evidence import validate_evidence

    analysis = json.loads((Path(work_dir) / "analysis.json").read_text(encoding="utf-8"))
    can_retry = int(attempt) <= retry.MAX_RETRIES
    try:
        draft = parse_coaching_draft(output_text)
    except (ParseError, ValueError) as e:
        result = {"ok": False, "error": f"parse_failed: {e}", "fallback": _fallback(analysis)}
        if can_retry and output_text.strip():  # 출력이 아예 없으면(LLM 단계 실패) 다시 만들 입력도 없다
            result["retry"] = {"reason": retry.PARSE_FAILED,
                               "feedback": retry.feedback(retry.PARSE_FAILED, parse_error=str(e))}
        return json.dumps(result, ensure_ascii=False)
    grounded, report = validate_evidence(draft, analysis)
    removed = [r.get("text") if isinstance(r, dict) else str(r) for r in getattr(report, "removed", [])]
    result = {
        "ok": True,
        "draft": grounded,
        "grounding": {"status": getattr(report, "status", None), "removed": removed,
                      "numbers_checked": getattr(report, "numbers_checked", None),
                      "numbers_unsupported": getattr(report, "numbers_unsupported", None)},
        "summary_emptied": bool(draft.get("summary")) and not grounded.get("summary"),
    }
    if result["summary_emptied"] or not grounded.get("summary"):
        result["fallback"] = _fallback(analysis)
    reason = retry.retry_reason(None, draft, grounded)
    if can_retry and reason:
        result["retry"] = {"reason": reason, "feedback": retry.feedback(reason, removed=report.removed)}
    return json.dumps(result, ensure_ascii=False)


def retry_user(user: str, feedback_text: str) -> str:
    """다시 생성할 때의 코칭 입력. 시스템 프롬프트는 그대로 쓴다."""
    from baymax.agent.retry import retry_user as build

    return build(user, feedback_text)


_MEAL_KO = {"breakfast": "아침", "lunch": "점심", "dinner": "저녁", "morning_snack": "오전 간식",
            "afternoon_snack": "오후 간식", "evening_snack": "저녁 간식", "unknown": "기타"}
_MEAL_ORDER = ["breakfast", "morning_snack", "lunch", "afternoon_snack", "dinner", "evening_snack", "unknown"]  # 하루 시간 순
_MAIN_MEALS = ("breakfast", "lunch", "dinner")


def calendar(root: str, sdk_json_path: str, today_iso: str, weeks: int = 8) -> str:
    """사용자 앱의 기록 달력과 고를 수 있는 주(週). 화면은 이 값만 그린다(화면 코드에서 세거나 더하지 않는다).

    days: 날짜마다 기록 원문 {끼니, 식품명, 기록된 kcal}. kcal은 Samsung Health에 적힌 값 그대로다(합계를 내지 않는다).
    weeks: today로 끝나는 7일 창부터 거꾸로. 분석 엔진의 기간(end_date=today, 7일)과 같다.
      eligible_days는 config/diet_score.yaml의 eligible_day 규칙(아침·점심·저녁 중 min_main_meals_logged끼 이상),
      scorable은 min_eligible_days_per_7을 채웠는가.
    """
    if os.environ.get("BAYMAX_ROOT") != root:
        init(root)
    import math
    from datetime import timedelta

    from baymax.config import load_diet_config
    from baymax.etl.samsung_sdk import load_food_records

    score_cfg = load_diet_config().score
    min_main = score_cfg["eligible_day"]["min_main_meals_logged"]
    need = math.ceil(7 * score_cfg["min_eligible_days_per_7"] / 7)
    today = date.fromisoformat(today_iso)
    records = load_food_records([Path(sdk_json_path)])

    by_day: dict[str, list[Any]] = {}
    for r in records:
        by_day.setdefault(r.local_date.isoformat(), []).append(r)
    days = {}
    for d, rs in sorted(by_day.items()):
        rs = sorted(rs, key=lambda r: (_MEAL_ORDER.index(r.meal_type) if r.meal_type in _MEAL_ORDER else 99, r.logged_at))
        main = {r.meal_type for r in rs if r.meal_type in _MAIN_MEALS}
        days[d] = {"main_meals": [_MEAL_KO[m] for m in _MAIN_MEALS if m in main],
                   "eligible": len(main) >= min_main,
                   "items": [{"meal": _MEAL_KO.get(r.meal_type, "기타"), "name": r.name or r.title,
                              "kcal": r.nutrients.get("energy_kcal")} for r in rs]}
    out_weeks = []
    for w in range(weeks):
        end = today - timedelta(days=7 * w)
        start = end - timedelta(days=6)
        span = [(start + timedelta(days=i)).isoformat() for i in range(7)]
        logged = [d for d in span if d in days]
        eligible = [d for d in span if days.get(d, {}).get("eligible")]
        out_weeks.append({"start": start.isoformat(), "end": end.isoformat(), "days_with_records": len(logged),
                          "eligible_days": len(eligible), "required_eligible_days": need,
                          "scorable": len(eligible) >= need})
    return json.dumps({"today": today_iso, "days": days, "weeks": out_weeks}, ensure_ascii=False)
