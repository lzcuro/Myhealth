"""오늘 수분 진행률과 알림 판정. docs/decisions/2026-12-07-scope-today-features-and-external-food-search.md 결정 4

- 목표: 삼성 헬스 목표 → config/hydration.yaml 참조량(성별·나이). 운동한 날은 보정한다.
- 판정은 하루 끝이 아니라 시각별 점검표로 한다.
- 기록이 없는 날을 안 마신 날로 보지 않는다. 오늘 기록이 없으면 "기록해 볼까요?"라고만 말한다.
- 화면·알림 문장은 여기서 완성한다. Kotlin은 그대로 보여 준다.
"""

from __future__ import annotations

import math
from datetime import datetime, time, timedelta
from typing import Any

from baymax.skills.diet.schema import Profile


def _hm(s: str) -> time:
    h, m = s.split(":")
    return time(int(h), int(m))


def _ml(v: float) -> str:
    return f"{int(round(v)):,}mL"


def _clock(t: time) -> str:
    ampm = "오전" if t.hour < 12 else "오후"
    h = t.hour if t.hour <= 12 else t.hour - 12
    return f"{ampm} {h}시" + (f" {t.minute}분" if t.minute else "")


def reference_goal(profile: Profile | None, cfg: dict[str, Any]) -> tuple[float, str]:
    ref = cfg["reference"]
    if profile and profile.age is not None and profile.sex in ("M", "F") and profile.age >= 19:
        for row in ref["adult"]:
            if row["min_age"] <= profile.age <= row["max_age"]:
                return float(row[profile.sex]), "reference"
    return float(ref["unknown_profile_ml"]), "reference_unknown_profile"


def _in_quiet(now: time, start: time, end: time) -> bool:
    return now >= start or now < end if start > end else start <= now < end


def hydration_status(water: list[tuple[datetime, float]] | None, goal_ml: float | None, profile: Profile | None,
                     exercise: list[dict[str, Any]] | None, now: datetime, cfg: dict[str, Any],
                     sent_today: list[str] | tuple[str, ...] = ()) -> dict[str, Any]:
    """now는 현지 시각(aware 또는 naive). sent_today는 오늘 이미 알린 점검 id 목록(알림 작업자가 넘긴다)."""
    today = now.date()
    if water is None:
        return {"available": False, "status": "not_available", "notify": False,
                "title": "수분 기록을 읽을 수 없어요",
                "message": "삼성 헬스에서 수분 읽기를 허용하면 오늘 마신 양을 보여 드려요.",
                "checkpoints": [], "quick_add_ml": cfg["quick_add_ml"]}

    def local_date(t: datetime):
        return t.astimezone(now.tzinfo).date() if (t.tzinfo and now.tzinfo) else t.date()

    today_rows = [(t, ml) for t, ml in water if local_date(t) == today]
    total = sum(ml for _, ml in today_rows)

    # 목표
    if goal_ml and goal_ml > 0:
        base_goal, goal_source = float(goal_ml), "samsung_health"
    else:
        base_goal, goal_source = reference_goal(profile, cfg)
    adj = cfg["exercise_adjustment"]
    ex_min = sum((e.get("duration_min") or 0) for e in (exercise or []) if local_date(e["start"]) == today)
    bonus = min(adj["max_bonus_ml"], math.floor(ex_min / 30) * adj["ml_per_30_min"])
    goal = base_goal + bonus

    # 점검 시각
    now_t = now.time()
    cps = [{**c, "t": _hm(c["at"])} for c in cfg["checkpoints"]]
    passed = [c for c in cps if c["t"] <= now_t]
    cp = passed[-1] if passed else None
    expected = goal * cp["min_ratio"] if cp else 0.0
    upcoming = next((c for c in cps if c["t"] > now_t), None)

    # 최근 기록 일수(오늘 제외)
    sp = cfg["record_sparse"]
    window = {today - timedelta(days=i) for i in range(1, sp["lookback_days"] + 1)}
    logged_days = len({local_date(t) for t, _ in water} & window)
    sparse = logged_days < sp["min_logged_days"]

    if total >= goal:
        status = "done"
    elif not today_rows:
        status = "record_sparse" if sparse else "no_records"
    elif cp and total < expected:
        status = "behind"
    else:
        status = "on_track"

    q = cfg["quick_add_ml"]
    goal_label = {"samsung_health": "삼성 헬스 목표", "reference": "한국인 영양소 섭취기준(마시는 물)",
                  "reference_unknown_profile": "기본 참조량(내 정보가 없어 가장 낮은 값)"}[goal_source]
    if status == "done":
        title, msg = "오늘 목표를 채웠어요", f"{_ml(total)} 마셨어요. 목표는 {_ml(goal)}예요."
    elif status == "behind":
        title = "물 한 컵 마실 때예요"
        msg = f"{_clock(cp['t'])}까지 {_ml(expected)} 정도 마시는 흐름인데, 지금 {_ml(total)}예요. 한 컵({_ml(q)})이면 {_ml(total + q)}가 돼요."
    elif status == "no_records":
        title = "오늘 마신 물을 기록해 볼까요?"
        msg = "오늘 기록이 아직 없어요. 마셨다면 기록해 두세요. 기록이 없으면 덜 마셨다고 보지 않아요."
    elif status == "record_sparse":
        title = "물 마신 것을 기록해 볼까요?"
        msg = f"최근 {sp['lookback_days']}일 중 {logged_days}일 기록했어요. 기록이 쌓이면 시간대에 맞춰 알려 드릴게요."
    else:
        title = "잘 마시고 있어요"
        msg = (f"지금 {_ml(total)}예요. 다음 점검은 {_clock(upcoming['t'])}, {_ml(goal * upcoming['min_ratio'])} 정도면 충분해요."
               if upcoming else f"지금 {_ml(total)}예요. 목표까지 {_ml(goal - total)} 남았어요.")

    # 알림 판정
    n = cfg["notify"]
    quiet = _in_quiet(now_t, _hm(n["quiet_start"]), _hm(n["quiet_end"]))
    sent = list(sent_today)
    notify = (cp is not None and not quiet and len(sent) < n["max_per_day"] and cp["id"] not in sent
              and (status == "behind" or (status in ("no_records", "record_sparse") and not sent)))
    if upcoming and not _in_quiet(upcoming["t"], _hm(n["quiet_start"]), _hm(n["quiet_end"])):
        next_check = datetime.combine(today, upcoming["t"], now.tzinfo)
    else:
        next_check = datetime.combine(today + timedelta(days=1), cps[0]["t"], now.tzinfo)

    return {
        "available": True,
        "date": today.isoformat(),
        "status": status,
        "total_ml": round(total, 1),
        "goal_ml": round(goal, 1),
        "base_goal_ml": round(base_goal, 1),
        "goal_source": goal_source,
        "goal_label": goal_label,
        "exercise_min": round(ex_min, 1),
        "exercise_bonus_ml": bonus,
        "expected_ml_now": round(expected, 1),
        "progress": round(min(total / goal, 1.5), 3) if goal else None,
        "checkpoint": cp["id"] if cp else None,
        "checkpoints": [{"id": c["id"], "at": c["at"], "ratio": c["min_ratio"], "passed": c["t"] <= now_t} for c in cps],
        "records_today": [{"time": t.strftime("%H:%M"), "ml": ml} for t, ml in today_rows],
        "logged_days_recent": logged_days,
        "title": title,
        "message": msg,
        "goal_line": f"목표 기준: {goal_label}" + (f" · 오늘 운동 {int(ex_min)}분으로 {_ml(bonus)} 더함" if bonus else ""),
        "headline": f"{_ml(total)} / {_ml(goal)}",
        "notify": bool(notify),
        "notify_checkpoint": cp["id"] if notify else None,
        "next_check_at": next_check.isoformat(),
        "quick_add_ml": q,
        "rule_version": cfg["version"],
    }
