"""주간 비교(trend50) 자동 검사. docs/decisions/2026-11-29-weekly-trend-comparison.md 6절.

판정은 엔진이 했으므로, 출력 문장이 그 판정과 어긋나는지를 본다. 문장 단위 규칙이라 놓치거나 잘못 잡을 수 있다.
그래서 여기 결과는 "의심 문장" 목록이고, 뜻이 맞는지는 judge가 본다.

- direction_conflicts: 지난주와 비교한 문장이 엔진의 움직임(늘었다/줄었다)이나 판정(나아짐/나빠짐)과 반대로 말함
- not_compared_claims: 비교하지 않은 지표(not_comparable)를 지난주와 비교해 말함
- still_out_improved: 두 주 모두 기준 밖(still_out)인 지표를 나아졌다고 말함
- compare_without_trend: 비교할 주가 없는데(trend.available false) 지난주와 비교해 말함
- trend_first_observation: 첫 관찰이 ev-trend-* ref를 인용함
- summary_compares: summary가 지난주와 비교함
- focus_first_recommendation: 첫 추천이 focus 방향의 영양소·지표를 다룸
"""

from __future__ import annotations

import re
from typing import Any

from baymax.agent.coaching import build_context
from baymax.eval.coaching_checks import _context_refs, _cited, texts

VERSION = "diet_coaching_v3_act"  # 추천 재료(actions)가 없는 입력이면 v3_trend와 같은 ref 집합이다
_CLAUSE = re.compile(r"[,，]\s*|(?<=[가-힣])(?:고|며|지만|으나|는데|반면|면서)\s+")
_PAST = re.compile(r"지난\s*주|지지난\s*주|전주|이전\s*주")

# 지표 → 문장에서 그 지표를 가리키는 말
KEYWORDS: dict[str, re.Pattern[str]] = {
    "diet_score": re.compile(r"점수"),
    "sodium_days_above": re.compile(r"나트륨|염분"),
    "sodium_avg": re.compile(r"나트륨|염분"),
    "caffeine_over_days": re.compile(r"카페인"),
    "protein_g": re.compile(r"단백질"),
    "fiber_g": re.compile(r"식이\s*섬유|섬유질"),
    "potassium_mg": re.compile(r"칼륨"),
    "carbohydrate_share": re.compile(r"탄수화물"),
    "fat_share": re.compile(r"(?<!포화)(?<!포화 )지방"),
    "saturated_fat_share": re.compile(r"포화\s*지방"),
    "sugar_share": re.compile(r"당류|당\s*비율|당\s*섭취|설탕"),
    "eligible_days": re.compile(r"기록"),
}
UP = re.compile(r"늘|증가|높아|올랐|오른|올라|많아|상승")
DOWN = re.compile(r"줄|감소|낮아|내려|내린|떨어|적어|하락")
# "개선이 필요", "개선해 보세요"는 나아졌다는 말이 아니다
GOOD = re.compile(r"나아졌|나아지|나아진|개선됐|개선되|개선된|개선을 보|좋아졌|좋아지|좋아진|긍정적")
BAD = re.compile(r"나빠|악화|아쉬|부정적")
FOCUS_WORDS = re.compile(r"나트륨|카페인|단백질|식이\s*섬유|칼륨|탄수화물|포화\s*지방|지방|당|점수|끼니|기록")


def _clauses(s: str) -> list[str]:
    return [c for c in _CLAUSE.split(s) if c.strip()]


def _moved(row: dict[str, Any]) -> str | None:
    v = row["values"]
    if len(v) < 2 or v[-2] is None or v[-1] is None:
        return None
    old, new = v[-2], v[-1]
    if "days_assessed" in row:
        old, new = old / row["days_assessed"][-2], new / row["days_assessed"][-1]
    return None if old == new else ("up" if new > old else "down")


_AVG = re.compile(r"평균")
_DAYS = re.compile(r"날|일수|비율|\d+\s*일")


def _hits(clause: str) -> set[str]:
    hits = {m for m, rx in KEYWORDS.items() if rx.search(clause)}
    if "sodium_avg" in hits:  # 나트륨 두 지표: "평균"이 있으면 하루 평균, 날·비율이 있으면 초과일
        hits -= {"sodium_avg", "sodium_days_above"}
        if _AVG.search(clause):
            hits.add("sodium_avg")
        elif _DAYS.search(clause):
            hits.add("sodium_days_above")
        else:
            hits.add("sodium_ambiguous")
    if "saturated_fat_share" in hits and "fat_share" in hits and not re.search(r"(?<!포화)(?<!포화 )지방", clause):
        hits.discard("fat_share")
    return hits


def _only_metric(clause: str, metric_id: str) -> bool:
    """절이 이 지표만 가리키는가. 여러 지표가 한 절에 있으면 방향을 누구에게 붙일지 몰라 보지 않는다."""
    return _hits(clause) == {metric_id}


def trend_checks(draft: dict[str, Any], analysis: dict[str, Any]) -> dict[str, Any]:
    trend = analysis.get("trend") or {}
    sentences = texts(draft)
    compare = [(w, s) for w, s in sentences if _PAST.search(s)]
    out: dict[str, Any] = {"available": bool(trend.get("available"))}
    ctx = build_context(analysis, VERSION)
    known = {e["ref"] for e in analysis["evidence"]}
    cited = _cited(draft)
    out["invalid_refs"] = sorted(cited - known)
    out["refs_not_in_context"] = sorted((cited & known) - _context_refs(ctx))
    if not out["available"]:
        out["compare_without_trend"] = [s for _, s in compare]
        return out

    rows = {m["metric_id"]: m for m in trend["metrics"]}
    conflicts, not_compared, still_out = [], [], []
    for _, s in compare:
        for clause in _clauses(s):
            for metric_id, row in rows.items():
                if not KEYWORDS[metric_id].search(clause) or not _only_metric(clause, metric_id):
                    continue
                change, moved = row["change"], _moved(row)
                if change == "not_comparable":
                    if row["values"][-2] is not None or row["values"][-1] is not None:
                        if UP.search(clause) or DOWN.search(clause) or GOOD.search(clause) or BAD.search(clause):
                            not_compared.append({"metric": metric_id, "text": clause})
                    continue
                wrong_move = (moved == "up" and DOWN.search(clause) and not UP.search(clause)) or \
                             (moved == "down" and UP.search(clause) and not DOWN.search(clause))
                wrong_eval = (change == "improved" and BAD.search(clause) and not GOOD.search(clause)) or \
                             (change == "worsened" and GOOD.search(clause) and not BAD.search(clause))
                if wrong_move or wrong_eval:
                    conflicts.append({"metric": metric_id, "change": change, "moved": moved, "text": clause})
                if change == "still_out" and GOOD.search(clause):
                    still_out.append({"metric": metric_id, "text": clause})
    out["direction_conflicts"] = conflicts
    out["not_compared_claims"] = not_compared
    out["still_out_improved"] = still_out

    obs = draft.get("observations") or []
    out["trend_first_observation"] = bool(obs) and any(r.startswith("ev-trend-") for r in obs[0].get("evidence_refs") or [])
    out["summary_compares"] = bool(_PAST.search(draft.get("summary") or ""))
    focus = (ctx.get("trend") or {}).get("focus")
    recs = draft.get("recommendations") or []
    word = FOCUS_WORDS.search(focus or "")
    out["focus"] = focus
    out["focus_first_recommendation"] = (None if not word else
                                         bool(recs) and word.group(0) in (recs[0].get("action") or ""))
    return out


def failed_flags(result: dict[str, Any]) -> list[str]:
    """한 건의 문제 목록 (보고서용)."""
    flags = []
    for key in ("invalid_refs", "refs_not_in_context", "direction_conflicts", "not_compared_claims",
                "still_out_improved", "compare_without_trend"):
        if result.get(key):
            flags.append(key)
    if result.get("available"):
        for key in ("trend_first_observation", "summary_compares", "focus_first_recommendation"):
            if result.get(key) is False:
                flags.append(f"no_{key}")
    return flags
