"""주간 비교. docs/decisions/2026-11-29-weekly-trend-comparison.md

weekly_diet_analysis 결과 2~3개(오래된 주 → 이번 주)를 받아 지표마다 지난주 대비 판정을 낸다.
지표·방향·변화 없음 폭은 config/weekly_trend.yaml에 있다. 숫자와 판정은 여기서 끝내고, LLM은 옮겨 쓰기만 한다.

판정
  improved / worsened / unchanged   값 비교
  maintained                        두 주 모두 기준 안
  still_out                         두 주 모두 기준 밖이고, 기준 쪽으로 의미 있게 움직이지 않음
  not_comparable                    비교 조건을 못 맞춤 (기록이 적은 주, 카페인 미판정, 값 없음)
"""

from __future__ import annotations

from typing import Any

SCHEMA_VERSION = "0.1.0"

IMPROVED = "improved"
WORSENED = "worsened"
UNCHANGED = "unchanged"
MAINTAINED = "maintained"
STILL_OUT = "still_out"
NOT_COMPARABLE = "not_comparable"

TWO_WEEKS_IMPROVED = "two_weeks_improved"
TWO_WEEKS_WORSENED = "two_weeks_worsened"
NO_STREAK = "none"

_NO_PRIORITY = 10**6


def week_labels(n: int) -> list[str]:
    """오래된 주부터. 3주면 ["W-2", "W-1", "W0"]."""
    return [f"W-{n - 1 - i}" if i < n - 1 else "W0" for i in range(n)]


def _ref_label(label: str) -> str:
    return label.lower()  # ev-trend-...-w-1, -w0


def _get(obj: Any, path: str) -> Any:
    for key in path.split("."):
        if not isinstance(obj, dict) or key not in obj:
            return None
        obj = obj[key]
    return obj


def _week_comparable(analysis: dict[str, Any], cfg: dict[str, Any]) -> bool:
    period = analysis.get("period") or {}
    days = _get(analysis, "data_quality.days_in_period") or cfg["week_days"]
    need = cfg["min_eligible_days_per_7"] * days / 7
    eligible = _get(analysis, "data_quality.eligible_days")
    return bool(period) and eligible is not None and eligible >= need


def _requires_ok(analysis: dict[str, Any], metric: dict[str, Any]) -> bool:
    return all(_get(analysis, r["path"]) in r["in"] for r in metric.get("requires") or [])


def _observe(analysis: dict[str, Any], metric: dict[str, Any], comparable: bool) -> dict[str, Any] | None:
    """한 주의 지표 관찰값. 비교할 수 없으면 None."""
    if metric.get("comparable_week_only") and not comparable:
        return None
    if not _requires_ok(analysis, metric):
        return None
    kind = metric["kind"]
    if kind == "day_rate":
        count = _get(analysis, metric["count_path"])
        assessed = _get(analysis, metric["assessed_path"])
        if count is None or not assessed:
            return None
        return {"value": count, "days_assessed": assessed, "per_7": count * 7 / assessed}
    value = _get(analysis, metric["value_path"])
    if value is None:
        return None
    obs: dict[str, Any] = {"value": value}
    if kind in ("reference_min", "reference_range"):
        status = _get(analysis, metric["status_path"])
        if status not in ("within", "above", "below"):
            return None
        obs["reference_status"] = status
    return obs


def _beyond(old: float, new: float, metric: dict[str, Any]) -> bool:
    """변화가 unchanged 폭보다 큰가."""
    delta = abs(new - old)
    if "unchanged_rel" in metric:
        if old == 0:
            return new != 0
        return delta > metric["unchanged_rel"] * abs(old)
    if "unchanged_days_per_7" in metric:
        return delta > metric["unchanged_days_per_7"]
    return delta > metric.get("unchanged_abs", 0)


def _numeric(old: float, new: float, metric: dict[str, Any], better: str) -> str:
    if not _beyond(old, new, metric):
        return UNCHANGED
    up = new > old
    return IMPROVED if up == (better == "higher") else WORSENED


def compare(old: dict[str, Any] | None, new: dict[str, Any] | None, metric: dict[str, Any]) -> str:
    """두 주 관찰값의 판정."""
    if old is None or new is None:
        return NOT_COMPARABLE
    kind = metric["kind"]
    if kind == "number":
        return _numeric(old["value"], new["value"], metric, metric["better"])
    if kind == "day_rate":
        return _numeric(old["per_7"], new["per_7"], metric, metric["better"])

    s_old, s_new = old["reference_status"], new["reference_status"]
    if s_old == "within" and s_new == "within":
        return MAINTAINED
    if s_old != "within" and s_new == "within":
        return IMPROVED
    if s_old == "within" and s_new != "within":
        return WORSENED
    # 두 주 모두 기준 밖
    if s_old != s_new:  # 범위 반대쪽으로 넘어감 (reference_range)
        return STILL_OUT
    better = "higher" if s_new == "below" else "lower"
    result = _numeric(old["value"], new["value"], metric, better)
    return STILL_OUT if result == UNCHANGED else result


def _streak(previous: str | None, latest: str) -> str:
    if previous == latest == IMPROVED:
        return TWO_WEEKS_IMPROVED
    if previous == latest == WORSENED:
        return TWO_WEEKS_WORSENED
    return NO_STREAK


def _insight_link(analysis: dict[str, Any], metric: dict[str, Any]) -> dict[str, Any] | None:
    """이번 주 insight 가운데 이 지표와 연결된 것 중 priority가 가장 높은 것."""
    best = None
    for ins in analysis.get("insights") or []:
        for rel in metric.get("related_rules") or []:
            if ins.get("rule_id") != rel["rule_id"]:
                continue
            if "nutrient" in rel and (ins.get("facts") or {}).get("nutrient") != rel["nutrient"]:
                continue
            if best is None or ins.get("priority", _NO_PRIORITY) < best.get("priority", _NO_PRIORITY):
                best = ins
    return best


def _direction(metric: dict[str, Any], current: dict[str, Any] | None) -> str | None:
    """좋아지려면 이번 주에 어느 쪽으로 가야 하는가. increase / decrease. 이미 기준 안이면 None."""
    kind = metric["kind"]
    if kind in ("reference_min", "reference_range"):
        status = (current or {}).get("reference_status")
        return {"below": "increase", "above": "decrease"}.get(status or "")
    return "increase" if metric.get("better") == "higher" else "decrease"


def _evidence_for(metric_index: int, metric: dict[str, Any], labels: list[str],
                  observations: list[dict[str, Any] | None]) -> list[dict[str, Any]]:
    out = []
    base = f"trend.metrics.{metric_index}"
    for j, (label, obs) in enumerate(zip(labels, observations)):
        if obs is None:
            continue
        ref = f"ev-trend-{metric['id']}-{_ref_label(label)}"
        out.append({"ref": ref, "path": f"{base}.values.{j}", "value": obs["value"], "unit": metric["unit"]})
        if "days_assessed" in obs:
            out.append({"ref": f"{ref}-assessed", "path": f"{base}.days_assessed.{j}",
                        "value": obs["days_assessed"], "unit": "days"})
    return out


def build_weekly_trend(analyses: list[dict[str, Any]], cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """analyses: 오래된 주 → 이번 주 순서의 weekly_diet_analysis 결과 1~3개."""
    if cfg is None:
        from baymax.config import load_weekly_trend_config

        cfg = load_weekly_trend_config()
    if not 1 <= len(analyses) <= cfg["week_count"]:
        raise ValueError(f"expected 1..{cfg['week_count']} analyses, got {len(analyses)}")

    labels = week_labels(len(analyses))
    comparable = [_week_comparable(a, cfg) for a in analyses]
    weeks = [{"label": label, "start_date": _get(a, "period.start_date"), "end_date": _get(a, "period.end_date"),
              "eligible_days": _get(a, "data_quality.eligible_days"), "comparable": ok}
             for label, a, ok in zip(labels, analyses, comparable)]
    evidence: list[dict[str, Any]] = []
    for j, (label, w) in enumerate(zip(labels, weeks)):
        for side in ("start", "end"):
            if w[f"{side}_date"]:
                evidence.append({"ref": f"ev-trend-{_ref_label(label)}-{side}", "path": f"trend.weeks.{j}.{side}_date",
                                 "value": w[f"{side}_date"], "unit": "date"})

    current = analyses[-1]
    metrics: list[dict[str, Any]] = []
    for i, metric in enumerate(cfg["metrics"]):
        obs = [_observe(a, metric, ok) for a, ok in zip(analyses, comparable)]
        n = len(obs)
        change = compare(obs[-2], obs[-1], metric) if n >= 2 else NOT_COMPARABLE
        previous = compare(obs[-3], obs[-2], metric) if n >= 3 else None
        link = _insight_link(current, metric)
        ev = _evidence_for(i, metric, labels, obs)
        evidence.extend(ev)
        row: dict[str, Any] = {
            "metric_id": metric["id"],
            "group": metric["group"],
            "values": [o["value"] if o else None for o in obs],
            "change": change,
            "previous_change": previous,
            "streak": _streak(previous, change),
            "direction": _direction(metric, obs[-1]),
            "insight_id": link["id"] if link else None,
            "insight_priority": link.get("priority") if link else None,
            "evidence_refs": [e["ref"] for e in ev],
        }
        if metric["kind"] == "day_rate":
            row["days_assessed"] = [o["days_assessed"] if o else None for o in obs]
        if metric["kind"] in ("reference_min", "reference_range"):
            row["reference_status"] = [o["reference_status"] if o else None for o in obs]
        metrics.append(row)

    order = {m["id"]: k for k, m in enumerate(cfg["metrics"])}

    def rank(row: dict[str, Any]) -> tuple[int, int]:
        p = row["insight_priority"]
        return (p if p is not None else _NO_PRIORITY, order[row["metric_id"]])

    ranked = sorted(metrics, key=rank)
    limits = cfg["highlights"]
    highlights: list[str] = []
    used_groups: set[str] = set()
    for change, cap in ((IMPROVED, limits["max_improved"]), (WORSENED, limits["max_worsened"]),
                        (STILL_OUT, limits["max_still_out"])):
        picked = 0
        for row in ranked:
            if picked >= cap:
                break
            if row["change"] == change and row["group"] not in used_groups:
                highlights.append(row["metric_id"])
                used_groups.add(row["group"])
                picked += 1

    return {
        "schema_version": SCHEMA_VERSION,
        # 이번 주와 지난주가 모두 비교할 수 있는 주여야 비교를 보여 준다. 아니면 코칭은 지금(v3)과 같다.
        "available": len(analyses) >= 2 and comparable[-1] and comparable[-2],
        "weeks": weeks,
        "metrics": metrics,
        "highlights": highlights,
        "focus": _focus(ranked, current),
        "evidence": evidence,
    }


def _focus(ranked: list[dict[str, Any]], current: dict[str, Any]) -> dict[str, Any] | None:
    """이번 주 방향 하나. worsened 첫 번째 → still_out 첫 번째 → 이번 주 insight 1순위."""
    for change in (WORSENED, STILL_OUT):
        for row in ranked:
            if row["change"] == change and row["direction"]:
                return {"source": "metric", "metric_id": row["metric_id"], "direction": row["direction"],
                        "insight_id": row["insight_id"]}
    insights = sorted(current.get("insights") or [], key=lambda x: x.get("priority", _NO_PRIORITY))
    # MACRO_SHARE_AVAILABLE은 비율을 알려 주기만 하는 info라 방향이 없다.
    actionable = [x for x in insights if x.get("rule_id") != "MACRO_SHARE_AVAILABLE"]
    if actionable:
        top = actionable[0]
        return {"source": "insight", "metric_id": None, "direction": None, "insight_id": top.get("id"),
                "rule_id": top.get("rule_id")}
    return None


def attach_trend(analysis: dict[str, Any], trend: dict[str, Any]) -> dict[str, Any]:
    """이번 주 analysis에 trend를 붙인 사본. 코칭 입력과 Grounding이 같은 analysis를 쓴다.

    trend evidence(ev-trend-*)를 analysis evidence 목록 뒤에 더한다. path는 analysis 기준(trend.…)이다.
    """
    refs = {e["ref"] for e in analysis.get("evidence", [])}
    clash = refs & {e["ref"] for e in trend["evidence"]}
    if clash:
        raise ValueError(f"evidence ref clash: {sorted(clash)[:3]}")
    return {**analysis, "trend": trend, "evidence": [*analysis.get("evidence", []), *trend["evidence"]]}
