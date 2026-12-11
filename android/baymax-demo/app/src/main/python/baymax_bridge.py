"""앱(Kotlin)과 Baymax Python 파이프라인 사이의 다리. docs/decisions/2026-11-29-s25-demo-app.md

PC 평가와 같은 코드(src/baymax)를 그대로 쓴다. Kotlin은 데이터 읽기, 화면, LLM 호출(LiteRT-LM)만 한다.

  init(root)                       config/와 data/catalog/를 복사한 위치를 알려 준다. 다른 함수보다 먼저 부른다.
  prepare(sdk_json, today, ...)    3주 분석 → 주간 비교 → 추천 재료 → 코칭 프롬프트. analysis는 work_dir에 저장한다.
  finish(work_dir, output_text, attempt)
                                   모델 출력 파싱 → Grounding → 화면용 JSON. 파싱 실패면 엔진만으로 만든 기본 화면.
                                   다시 생성할 실패면 "retry"(이유, 코칭 입력 끝에 붙일 피드백)를 함께 준다.
  menu_context / menu_parse_queries / menu_rank / menu_check_explanation
                                   오늘의 메뉴 추천. 검색은 앱이 하고 여기서는 검색어와 점수만 만든다.

반환값은 모두 JSON 문자열이다.
"""

from __future__ import annotations

import json
import os
from datetime import date
from pathlib import Path
from typing import Any

PROMPT_VERSION = "diet_coaching_v5_1"  # v4 입력 + 줄인 시스템 프롬프트 (docs/decisions/2026-12-11-app-coaching-v5-1.md)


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
    out = weekly_diet_trend(args, records, _merged_profile(sdk_json_path, today, sex, age, weight)[0], today)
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
    from baymax.agent.coaching import restore_draft_refs

    draft = restore_draft_refs(draft, analysis, PROMPT_VERSION)  # v4 별칭 ref → 원래 ref. 다른 버전은 그대로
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


def coaching_system() -> str:
    """코칭 시스템 프롬프트. prepare()의 "system"과 같은 문자열이다. 앱이 모델을 올린 뒤 이것만 미리 처리해 둔다
    (접두 캐시, docs/decisions/2026-12-08-llm-prefix-cache.md). init() 뒤에 부른다."""
    from baymax.agent.coaching import PROMPTS

    return (PROMPTS / f"{PROMPT_VERSION}.md").read_text(encoding="utf-8")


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


# ---------- 오늘 기능: 스냅샷·수분·에너지 수지 (docs/decisions/2026-12-07-scope-today-features-and-external-food-search.md) ----------
# LLM을 부르지 않는다. 화면·알림 문장은 엔진이 완성하고 Kotlin은 그대로 보여 준다.


def _merged_profile(sdk_json_path: str, today: date, sex: str, age: Any, weight: Any):
    """v2 파일에 삼성 헬스 프로필이 있으면 그 값, 빈 항목은 앱 설정으로 채운다. 없으면 앱 설정 그대로(v1과 같은 결과).
    반환: (Profile, 키 cm 또는 None)"""
    from baymax.etl.samsung_profile import population_of
    from baymax.etl.samsung_sdk import load_export_v2, profile_from_v2
    from baymax.skills.diet.schema import Profile

    v2 = load_export_v2(Path(sdk_json_path))
    sh = profile_from_v2(v2["profile"], today)
    app = _profile(sex, int(age), float(weight))
    if sh is None:
        return app, None
    age2 = sh.age if sh.age is not None else app.age
    merged = Profile(population=population_of(age2), sex=sh.sex or app.sex, age=age2,
                     body_weight_kg=sh.body_weight_kg or app.body_weight_kg, source="samsung_health")
    return merged, (v2["profile"] or {}).get("height_cm")


_DOW_KO = "월화수목금토일"


def _now(now_iso: str):
    from datetime import datetime

    return datetime.fromisoformat(now_iso)


def _hydration(v2: dict[str, Any], profile: Any, now: Any, sent: list[str]) -> dict[str, Any]:
    from baymax.config import load_hydration_config
    from baymax.etl.samsung_sdk import exercise_entries, water_entries
    from baymax.skills.hydration import hydration_status

    return hydration_status(water_entries(v2["water"]), v2["water_goal_ml"], profile,
                            exercise_entries(v2["exercise"]), now, load_hydration_config(), sent)


def today(root: str, sdk_json_path: str, now_iso: str, sex: str, age: int, weight: float, sent_json: str = "[]") -> str:
    """오늘 화면 하나에 필요한 값 전부. now_iso는 기기 현지 시각(오프셋 포함)."""
    if os.environ.get("BAYMAX_ROOT") != root:
        init(root)
    from baymax.config import load_diet_config, load_energy_config
    from baymax.etl.samsung_sdk import exercise_entries, load_export_v2, load_food_records
    from baymax.skills.activity.energy import energy_today, energy_week

    now = _now(now_iso)
    v2 = load_export_v2(Path(sdk_json_path))
    profile, height = _merged_profile(sdk_json_path, now.date(), sex, age, weight)
    records = load_food_records([Path(sdk_json_path)])
    ecfg = load_energy_config()
    min_main = load_diet_config().score["eligible_day"]["min_main_meals_logged"]
    ex = exercise_entries(v2["exercise"])
    d = now.date()
    return json.dumps({
        "schema": v2["schema"],
        "date": d.isoformat(),
        "date_label": f"{d.month}월 {d.day}일 {_DOW_KO[d.weekday()]}요일",
        "profile": {"source": profile.source,
                    "source_label": "삼성 헬스 프로필" if profile.source == "samsung_health" else "앱에 입력한 내 정보",
                    "sex": profile.sex, "age": profile.age, "weight_kg": profile.body_weight_kg, "height_cm": height},
        "hydration": _hydration(v2, profile, now, json.loads(sent_json or "[]")),
        "energy": {"today": energy_today(records, v2["activity_daily"], profile, height, ex, now, ecfg),
                   "week": energy_week(records, v2["activity_daily"], profile, height, now, ecfg, min_main)},
    }, ensure_ascii=False)


def hydration_check(root: str, sdk_json_path: str, now_iso: str, sex: str, age: int, weight: float,
                    sent_json: str = "[]") -> str:
    """알림 작업자용. 화면과 같은 판정(hydration_status)을 쓴다."""
    if os.environ.get("BAYMAX_ROOT") != root:
        init(root)
    from baymax.etl.samsung_sdk import load_export_v2

    now = _now(now_iso)
    v2 = load_export_v2(Path(sdk_json_path))
    profile, _ = _merged_profile(sdk_json_path, now.date(), sex, age, weight)
    return json.dumps(_hydration(v2, profile, now, json.loads(sent_json or "[]")), ensure_ascii=False)


def _zone(now: Any) -> str:
    off = now.strftime("%z") or "+0900"
    return f"{off[:3]}:{off[3:]}"


def _utc_iso(t: Any) -> str:
    from datetime import timezone

    return t.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def add_water(sdk_json_path: str, now_iso: str, ml: float) -> str:
    """예시 기록에 물 한 컵을 더한다(예시 모드 전용. 실데이터는 Kotlin이 삼성 헬스에 쓴다)."""
    p = Path(sdk_json_path)
    data = json.loads(p.read_text(encoding="utf-8"))
    now = _now(now_iso)
    if data.get("water") is None:
        data["water"] = []
    data["water"].append({"uid": f"demo-water-{len(data['water'])}-{int(now.timestamp())}",
                          "startTime": _utc_iso(now), "zoneOffset": _zone(now), "amount_ml": float(ml)})
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return json.dumps({"ok": True, "count": len(data["water"])})


# 예시 하루: 에뮬레이터에는 삼성 헬스가 없어 오늘 날짜 기준 합성 기록을 만든다. 화면에는 "예시 기록"으로 표시한다.
# (끼니, 시각, 이름, kcal, 단백질 g, 탄수 g, 지방 g, 나트륨 mg)
_DEMO_MEALS = [
    [("BREAKFAST", "08:10", "그릭요거트와 그래놀라", 320, 16, 42, 9, 120),
     ("LUNCH", "12:30", "김치찌개 정식", 720, 28, 88, 24, 2100),
     ("DINNER", "19:20", "닭가슴살 샐러드", 430, 38, 24, 18, 680)],
    [("BREAKFAST", "07:50", "토스트와 계란", 380, 18, 40, 15, 520),
     ("LUNCH", "12:20", "제육덮밥", 810, 30, 105, 26, 1650),
     ("AFTERNOON_SNACK", "15:40", "바나나", 105, 1, 27, 0, 1),
     ("DINNER", "19:00", "된장찌개와 현미밥", 560, 22, 80, 12, 1500)],
    [("LUNCH", "12:40", "비빔밥", 640, 20, 98, 16, 1100),
     ("DINNER", "19:30", "연어 포케", 590, 32, 62, 20, 900)],
]
# 요일 번호(ordinal % 7) → (종류, 시작, 분, kcal)
_DEMO_EXERCISE = {0: ("RUNNING", "07:00", 32, 290), 2: ("WALKING", "18:10", 45, 170), 4: ("CYCLING", "07:30", 50, 380)}
_DEMO_WATER_TIMES = ["09:00", "10:40", "13:10", "15:30", "18:00", "20:30"]


def make_demo_today(out_path: str, now_iso: str, days: int = 21) -> str:
    """오늘(now)까지 days일의 v2 예시 파일. 날짜로 정해지는 값이라 같은 날 다시 만들면 같은 내용이다.
    오늘 몫은 now 이전 기록만 넣고, 오늘 수분은 두 컵까지만 넣는다(알림 흐름을 볼 수 있게)."""
    from datetime import datetime, timedelta, timezone

    now = _now(now_iso)
    tz = now.tzinfo or timezone(timedelta(hours=9))
    zone = _zone(now)
    nutrition: list[dict[str, Any]] = []
    activity: list[dict[str, Any]] = []
    exercise: list[dict[str, Any]] = []
    water: list[dict[str, Any]] = []

    def at(d: date, hm: str):
        h, m = map(int, hm.split(":"))
        return datetime(d.year, d.month, d.day, h, m, tzinfo=tz)

    for back in range(days - 1, -1, -1):
        d = now.date() - timedelta(days=back)
        k = d.toordinal()
        is_today = back == 0
        for i, (meal, hm, name, kcal, p, c, f, na) in enumerate(_DEMO_MEALS[k % 3]):
            t = at(d, hm)
            if (is_today and t > now) or (k % 7 == 3 and meal == "BREAKFAST"):
                continue
            iso = _utc_iso(t)
            nutrition.append({"uid": f"demo-n-{d}-{i}", "startTime": iso, "endTime": iso, "updateTime": iso,
                              "zoneOffset": zone, "appId": "demo", "mealType": meal, "title": name,
                              "calories": kcal, "protein": p, "carbohydrate": c, "totalFat": f, "sodium": na})
        if k % 7 != 5:  # 일주일에 하루는 워치를 안 찬 날(활동 행 없음)
            frac = 1.0 if not is_today else (now.hour * 60 + now.minute) / 1440
            steps = 4200 + (k * 1373) % 6500
            active = 180 + (k * 97) % 260
            busy = min(1.0, frac * 1.6)
            activity.append({"date": d.isoformat(), "steps": int(steps * busy),
                             "total_calories_burned_kcal": round(1690 * frac + active * busy, 1),
                             "active_calories_burned_kcal": round(active * busy, 1),
                             "active_time_min": round((25 + (k * 13) % 60) * busy, 1),
                             "distance_m": round(steps * busy * 0.72, 1)})
        ex = _DEMO_EXERCISE.get(k % 7)
        if ex:
            t = at(d, ex[1])
            if not (is_today and t > now):
                exercise.append({"uid": f"demo-e-{d}", "startTime": _utc_iso(t),
                                 "endTime": _utc_iso(t + timedelta(minutes=ex[2])), "zoneOffset": zone,
                                 "exerciseType": ex[0], "customTitle": None, "duration_min": ex[2], "calories_kcal": ex[3]})
        if k % 4 != 1 or is_today:  # 수분은 날마다 기록하지는 않는다
            for j, hm in enumerate(_DEMO_WATER_TIMES[: 3 + k % 4]):
                t = at(d, hm)
                if is_today and (t > now or j >= 2):
                    continue
                water.append({"uid": f"demo-w-{d}-{j}", "startTime": _utc_iso(t), "zoneOffset": zone, "amount_ml": 250.0})

    data = {"schema": "sdk_export.v2", "read_at": now.isoformat(),
            "start": (now.date() - timedelta(days=days - 1)).isoformat() + "T00:00", "end": now.isoformat(),
            "sleep": [], "nutrition": nutrition,
            "profile": {"height_cm": 174.0, "weight_kg": 70.0, "gender": "MALE", "date_of_birth": "1996-05-14"},
            "activity_daily": activity, "exercise": exercise, "water": water, "water_goal_ml": None}
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    Path(out_path).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return json.dumps({"ok": True, "nutrition": len(nutrition), "water": len(water)})


# ---------- 메뉴 추천 (docs/decisions/2026-12-08-menu-recommendation-search.md) ----------
# 검색(HTTP)은 앱이 한다. 여기서는 검색어·참조 여유를 만들고, 받은 DB 행에 점수만 매긴다.

def _menu_refs(profile: Any) -> tuple[float | None, float | None, dict[str, Any]]:
    from baymax.config import load_diet_config
    from baymax.skills.diet.analysis import find_limit, find_references

    dcfg = load_diet_config()
    limit = find_limit(dcfg, "sodium", profile)
    refs = find_references(dcfg, profile)
    protein = (refs.get("protein_g") or {}).get("min")
    macro = {k: v for k, v in refs.items() if k in ("carbohydrate_g", "fat_g") and v.get("metric") == "energy_share_pct"}
    return (limit or {}).get("daily_limit_mg"), protein, macro


def menu_questions(root: str, now_iso: str, history_json: str) -> str:
    """이번 끼니 취향 질문(최대 3개)과 자주 고른 답(묻지 않고 쓰는 기본값). history: 기기에 저장한 지난 답."""
    if os.environ.get("BAYMAX_ROOT") != root:
        init(root)
    from baymax.config import load_menu_config
    from baymax.skills.menu import menu_questions as build

    return json.dumps(build(_now(now_iso), load_menu_config(), json.loads(history_json or "[]")), ensure_ascii=False)


def menu_context(root: str, sdk_json_path: str, now_iso: str, sex: str, age: int, weight: float,
                 answers_json: str = "{}") -> str:
    """이번 끼니의 참조 여유, 검색어, LLM 검색어 제안 프롬프트. answers: 취향 질문 답 {질문 id: 선택지 id}."""
    if os.environ.get("BAYMAX_ROOT") != root:
        init(root)
    from baymax.config import load_energy_config, load_menu_config
    from baymax.etl.samsung_sdk import load_food_records
    from baymax.skills.activity.energy import bmr_kcal
    from baymax.skills.menu import menu_context as build

    now = _now(now_iso)
    profile, height = _merged_profile(sdk_json_path, now.date(), sex, age, weight)
    records = load_food_records([Path(sdk_json_path)])
    sodium, protein, _ = _menu_refs(profile)
    bmr = bmr_kcal(profile, height, load_energy_config())
    return json.dumps(build(records, profile, height, now, load_menu_config(), bmr, sodium, protein,
                            json.loads(answers_json or "{}")), ensure_ascii=False)


def menu_parse_queries(context_json: str, output_text: str) -> str:
    """LLM 검색어 제안 → 규칙에 맞는 검색어만."""
    from baymax.config import load_menu_config
    from baymax.skills.menu import parse_queries

    ctx = json.loads(context_json)
    q = load_menu_config()["queries"]
    return json.dumps(parse_queries(output_text, [x["q"] for x in ctx["queries"]], q["llm_max"], q["max_len"]),
                      ensure_ascii=False)


def menu_rank(root: str, context_json: str, candidates_json: str, sdk_json_path: str, now_iso: str,
              sex: str, age: int, weight: float) -> str:
    """DB 후보 → 점수 → 상위 메뉴와 LLM 설명 프롬프트."""
    if os.environ.get("BAYMAX_ROOT") != root:
        init(root)
    from baymax.config import load_menu_config
    from baymax.skills.menu import rank_menus

    now = _now(now_iso)
    profile, _ = _merged_profile(sdk_json_path, now.date(), sex, age, weight)
    _, _, macro = _menu_refs(profile)
    return json.dumps(rank_menus(json.loads(context_json), json.loads(candidates_json), macro, load_menu_config()),
                      ensure_ascii=False)


def menu_check_explanation(output_text: str) -> str:
    from baymax.skills.menu import check_explanation

    return json.dumps(check_explanation(output_text), ensure_ascii=False)
