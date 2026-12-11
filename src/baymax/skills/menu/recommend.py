"""오늘의 메뉴 추천. docs/decisions/2026-12-08-menu-recommendation-search.md

흐름: menu_context(오늘 남은 여유·검색어) → [앱이 LLM 검색어 제안을 받고 레시피 DB를 검색] → rank_menus(점수)
     → [LLM이 이유를 쓰면 check_explanation으로 숫자·진단 문장을 지움]

- 엔진은 네트워크를 쓰지 않는다. 후보의 영양성분은 앱이 DB에서 받아 넘긴 값만 쓴다.
- 화면의 숫자는 DB 값(1인분)과 엔진이 계산한 참조 여유뿐이다. LLM 문장에는 숫자를 남기지 않는다.
- 기록 없는 끼니를 굶은 끼니로 보지 않는다. 오늘 기록이 없으면 "부족"을 말하지 않고 끼니 몫으로만 잡는다.
- "더 먹어도 된다", 감량 약속, 진단·처방 문구를 만들지 않는다.
"""

from __future__ import annotations

import json
import math
import re
from collections import Counter
from datetime import datetime, time, timedelta
from typing import Any

from baymax.skills.diet.schema import FoodRecord, Profile

MEAL_ORDER = ("breakfast", "lunch", "dinner")

# LLM 문장에서 지우는 표현(진단·처방, 보상형). HealthChat 하네스와 같은 원칙
_BANNED = ("진단", "처방", "치료", "질환", "질병", "약을", "복용", "더 먹어도", "살이 빠", "감량", "다이어트 성공")
_KO_QUERY = re.compile(r"^[가-힣][가-힣 ]*[가-힣]$|^[가-힣]$")


def _hm(s: str) -> time:
    h, m = s.split(":")
    return time(int(h), int(m))


def pick_slot(now: datetime, cfg: dict[str, Any]) -> dict[str, Any]:
    """지금 시각 다음 끼니. 마지막 끼니가 지났으면 내일 아침(next_day=True)."""
    for s in cfg["slots"]:
        if now.time() < _hm(s["until"]):
            return {"meal": s["meal"], "label_ko": s["label_ko"], "next_day": False}
    n = cfg["next_day_slot"]
    return {"meal": n["meal"], "label_ko": n["label_ko"], "next_day": True}


def _sum(rs: list[FoodRecord], key: str) -> float | None:
    vals = [r.nutrients.get(key) for r in rs if r.nutrients.get(key) is not None]
    return float(sum(vals)) if vals else None


def _clean_name(title: str) -> str:
    """기록 이름 → 검색어. 괄호·숫자·단위를 뗀다. 레시피 이름과 맞을 만한 한글 이름만 남긴다."""
    t = re.sub(r"\(.*?\)|\[.*?\]", " ", title or "")
    t = re.sub(r"[0-9]+(\.[0-9]+)?\s*(g|ml|mL|kcal|개|인분|공기)?", " ", t)
    t = re.sub(r"[^가-힣 ]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def past_food_queries(records: list[FoodRecord], now: datetime, max_n: int, max_len: int, days: int = 21) -> list[str]:
    """최근 days일 동안 자주 먹은 음식 이름(오늘 것은 뺀다)."""
    start = now.date() - timedelta(days=days)
    names = Counter()
    for r in records:
        if start <= r.local_date < now.date():
            n = _clean_name(r.name or r.title)
            if n and len(n) <= max_len and _KO_QUERY.match(n):
                names[n] += 1
    return [n for n, c in names.most_common() if c >= 2][:max_n]


def _kcal(v: float) -> str:
    return f"{int(round(v)):,}kcal"


def _mg(v: float) -> str:
    return f"{int(round(v)):,}mg"


def _question_map(cfg: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {q["id"]: q for q in cfg.get("preferences", {}).get("questions", [])}


def _parse_at(v: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(str(v)).replace(tzinfo=None)
    except ValueError:
        return None


def menu_questions(now: datetime, cfg: dict[str, Any], history: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """이번 끼니에 물을 취향 질문(최대 max_questions개).

    history: 앱이 기기에 저장한 지난 답 [{q, a, at}]. 최근 habit_days일 동안 같은 답이 habit_min번 이상이면
    묻지 않고 그 답을 defaults로 돌려준다(앱은 그대로 menu_context에 넘긴다).
    """
    pc = cfg["preferences"]
    qmap = _question_map(cfg)
    slot = pick_slot(now, cfg)
    since = now.replace(tzinfo=None) - timedelta(days=pc["habit_days"])
    counts: dict[str, Counter] = {}
    for h in history or []:
        at = _parse_at(h.get("at"))
        if at is None or at < since or h.get("q") not in qmap:
            continue
        counts.setdefault(h["q"], Counter())[str(h.get("a"))] += 1
    questions, defaults = [], []
    for qid in pc["order"][slot["meal"]]:
        q = qmap.get(qid)
        if not q:
            continue
        opts = {o["id"]: o for o in q["options"]}
        top = counts.get(qid, Counter()).most_common(1)
        if top and top[0][1] >= pc["habit_min"] and top[0][0] in opts:
            o = opts[top[0][0]]
            # 앱에서 "바꾸기"를 누르면 이 질문을 다시 묻는다(선택지를 함께 준다)
            defaults.append({"id": qid, "text": q["text_ko"], "answer": o["id"], "label": o["label_ko"],
                             "options": [{"id": x["id"], "label": x["label_ko"]} for x in q["options"]]})
            continue
        if len(questions) < pc["max_questions"]:
            questions.append({"id": qid, "text": q["text_ko"],
                              "options": [{"id": o["id"], "label": o["label_ko"]} for o in q["options"]]})
    return {"schema": "menu_questions.v1", "slot": slot, "questions": questions, "defaults": defaults}


def resolve_answers(answers: dict[str, str] | None, cfg: dict[str, Any]) -> list[dict[str, Any]]:
    """{질문 id: 선택지 id} → 설정의 선택지(모르는 id는 버린다). 설정 순서대로."""
    out = []
    for qid, q in _question_map(cfg).items():
        a = (answers or {}).get(qid)
        o = next((o for o in q["options"] if o["id"] == a), None)
        if o is not None:
            out.append({"id": qid, "answer": o["id"], "label": o["label_ko"], "text": q["text_ko"],
                        "queries": list(o.get("queries", [])), "match": o.get("match"), "avoid": o.get("avoid"),
                        "energy_factor": o.get("energy_factor")})
    return out


def _rule_hit(rule: dict[str, Any] | None, name: str, category: str) -> bool:
    if not rule:
        return False
    return category in rule.get("categories", []) or any(t in name for t in rule.get("name_any", []))


def menu_context(records: list[FoodRecord], profile: Profile | None, height_cm: float | None, now: datetime,
                 cfg: dict[str, Any], bmr: float | None, sodium_limit_mg: float | None,
                 protein_ref_g: float | None, answers: dict[str, str] | None = None) -> dict[str, Any]:
    """이번 끼니의 참조 여유와 검색어. 숫자는 모두 기록 합·참조값에서 나온다.

    answers: 취향 질문 답 {질문 id: 선택지 id}. 답의 검색어를 앞에 두고, '가볍게·든든하게'는 끼니 참조 열량에 곱한다.
    """
    slot = pick_slot(now, cfg)
    prefs = resolve_answers(answers, cfg)
    factor = 1.0
    for a in prefs:
        if a["energy_factor"]:
            factor *= float(a["energy_factor"])
    meal = slot["meal"]
    shares = cfg["energy"]["meal_share"]
    left = MEAL_ORDER[MEAL_ORDER.index(meal):]
    share_left = sum(shares[m] for m in left)
    today = [] if slot["next_day"] else [r for r in records if r.local_date == now.date()]
    has_today = bool(today)
    kcal_today = _sum(today, "energy_kcal")
    na_today = _sum(today, "sodium_mg")
    p_today = _sum(today, "protein_g")

    target_day = round(bmr * cfg["energy"]["pal"], 1) if bmr else None
    meal_kcal = None
    if target_day:
        full = target_day * shares[meal]
        if kcal_today is not None:
            remaining = target_day - kcal_today
            meal_kcal = remaining * shares[meal] / share_left
            meal_kcal = min(max(meal_kcal, target_day * cfg["energy"]["min_meal_share"]), full * 1.3)
        else:
            meal_kcal = full
        meal_kcal = round(meal_kcal * factor, 1)

    meal_na = None
    if sodium_limit_mg:
        meal_na = round(max(sodium_limit_mg - (na_today or 0.0), 0.0) / len(left), 1)
    meal_protein = None
    if protein_ref_g:
        meal_protein = round(max(protein_ref_g - (p_today or 0.0), 0.0) / len(left), 1)

    # 부족·초과 판정은 오늘 기록이 있을 때만(기록 없음 ≠ 안 먹음)
    flags: list[str] = []
    reasons: list[str] = []
    if has_today and sodium_limit_mg and na_today is not None and na_today >= cfg["sodium"]["high_ratio"] * sodium_limit_mg:
        flags.append("sodium_high")
        reasons.append(f"오늘 기록된 나트륨이 하루 참조값({_mg(sodium_limit_mg)})의 절반을 넘었어요. 덜 짠 메뉴를 먼저 찾았어요.")
    done_share = 1.0 - share_left / sum(shares.values())
    if has_today and protein_ref_g and done_share > 0:
        expected = protein_ref_g * done_share
        if (p_today or 0.0) < cfg["protein"]["low_ratio"] * expected:
            flags.append("protein_low")
            reasons.append("오늘 기록된 단백질이 지금까지의 권장 몫보다 적어요. 단백질 메뉴를 함께 찾았어요.")
    if has_today and target_day and kcal_today is not None and target_day - kcal_today < target_day * shares[meal] * 0.6:
        flags.append("energy_low")
        reasons.append("오늘 기록된 열량이 많은 편이라 가벼운 메뉴도 함께 찾았어요.")

    q = cfg["queries"]
    queries: list[dict[str, str]] = []

    def add(term: str, why: str) -> None:
        if term and term not in [x["q"] for x in queries] and len(queries) < q["total_max"]:
            queries.append({"q": term, "why": why})

    avoids = [a["avoid"] for a in prefs if a["avoid"]]

    def add_rule(term: str, why: str) -> None:
        # 피하고 싶다고 답한 쪽의 규칙 검색어는 뺀다(취향 검색어는 그대로)
        if not any(_rule_hit(r, term, "") for r in avoids):
            add(term, why)

    # 취향 검색어: 답마다 번갈아 pref_queries_max개까지
    pref_max = cfg["preferences"]["pref_queries_max"]
    pref_terms: list[tuple[str, str]] = []
    for i in range(max((len(a["queries"]) for a in prefs), default=0)):
        for a in prefs:
            if i < len(a["queries"]) and len(pref_terms) < pref_max:
                pref_terms.append((a["queries"][i], f"취향: {a['label']}"))
    for t, why in pref_terms:
        add(t, why)
    for f, why in (("protein_low", "단백질 보충"), ("sodium_high", "덜 짠 메뉴"), ("energy_low", "가벼운 메뉴")):
        if f in flags:
            for t in q[f]:
                add_rule(t, why)
    for t in q["base"][meal]:
        add_rule(t, f"{slot['label_ko']} 기본")
    for t in past_food_queries(records, now, q["past_foods_max"], q["max_len"]):
        add_rule(t, "자주 먹은 음식")

    parts = [f"{slot['label_ko']} 한 끼 참조 열량 약 {_kcal(meal_kcal)}" if meal_kcal else None,
             f"나트륨 여유 약 {_mg(meal_na)}" if meal_na is not None else None]
    budget_line = " · ".join(p for p in parts if p) or "참조 열량을 계산할 프로필이 없어 영양 균형으로만 골라요."
    note = ("오늘 기록된 식사만 반영했어요." if has_today
            else ("내일 아침 기준이에요." if slot["next_day"] else "오늘 기록이 아직 없어 한 끼 몫으로 잡았어요."))
    light = [a["label"] for a in prefs if a["energy_factor"]]
    if light and meal_kcal:
        note += f" '{light[0]}'를 골라 한 끼 몫을 조정했어요."
    return {
        "schema": "menu_context.v1",
        "slot": slot,
        "has_today_records": has_today,
        "today": {"kcal": kcal_today, "sodium_mg": na_today, "protein_g": p_today},
        "budget": {"day_kcal": target_day, "meal_kcal": meal_kcal, "meal_sodium_mg": meal_na,
                   "meal_protein_g": meal_protein, "meals_left": len(left)},
        "flags": flags,
        "reasons": reasons,
        "queries": queries,
        "budget_line": budget_line,
        "note": note,
        "title": f"{slot['label_ko']} 메뉴 추천",
        "source": cfg["source"],
        "places": cfg["places"],
        "preferences": [{k: a[k] for k in ("id", "answer", "label", "text", "match", "avoid")} for a in prefs],
        "llm_query_prompt": query_prompt(slot, flags, queries, q["llm_max"], [a["label"] for a in prefs if a["answer"] != "any"]),
    }


QUERY_SYSTEM = (
    "너는 식단 앱의 메뉴 검색 도우미다. 공공 레시피 DB에서 찾을 한국 음식 이름을 고른다.\n"
    "규칙: 음식 이름만 쓴다. 숫자·영어·설명·브랜드를 쓰지 않는다. 한 이름은 2~8글자. "
    "이미 있는 검색어와 겹치지 않게 고른다. 출력은 JSON 한 줄: {\"queries\": [\"이름\", ...]}"
)

_COUNT_KO = {1: "한", 2: "두", 3: "세", 4: "네", 5: "다섯"}
_FLAG_KO = {"protein_low": "오늘 단백질 기록이 적다", "sodium_high": "오늘 나트륨 기록이 많다",
            "energy_low": "오늘 열량 기록이 많은 편이다"}


def query_prompt(slot: dict[str, Any], flags: list[str], queries: list[dict[str, str]], n: int,
                 likes: list[str] | None = None) -> dict[str, str]:
    situation = ", ".join(_FLAG_KO[f] for f in flags) or "특별히 치우친 점은 없다"
    have = ", ".join(x["q"] for x in queries)
    taste = ", ".join(likes or []) or "고른 취향 없음"
    user = (f"끼니: {slot['label_ko']}\n오늘 기록: {situation}\n사용자가 고른 취향: {taste}\n이미 있는 검색어: {have}\n"
            f"이 끼니에 어울리고 위 상황과 취향에 맞는 한국 음식 이름을 {_COUNT_KO.get(n, '몇')} 개 골라 JSON으로만 답해.")
    return {"system": QUERY_SYSTEM, "user": user}


def parse_queries(text: str, existing: list[str], max_n: int, max_len: int) -> dict[str, Any]:
    """LLM 출력 → 검색어. JSON이 아니면 따옴표 안의 이름을 줍는다. 규칙에 안 맞는 이름은 버리고 이유를 남긴다."""
    raw: list[str] = []
    m = re.search(r"\{.*\}", text or "", re.S)
    if m:
        try:
            v = json.loads(m.group(0)).get("queries")
            if isinstance(v, list):
                raw = [str(x) for x in v]
        except (ValueError, AttributeError):
            raw = []
    if not raw:
        raw = re.findall(r"\"([^\"]{1,20})\"", text or "")
        raw = [x for x in raw if x != "queries"]
    kept, dropped = [], []
    for x in raw:
        t = re.sub(r"\s+", " ", x).strip()
        if not t or not _KO_QUERY.match(t) or len(t) > max_len:
            dropped.append(x)
        elif t not in existing and t not in kept:
            kept.append(t)
    return {"queries": kept[:max_n], "dropped": dropped + kept[max_n:]}


def _num(v: Any) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) and f >= 0 else None


def _lin(x: float, zero_at: float) -> float:
    return max(0.0, 1.0 - x / zero_at)


def score_candidate(c: dict[str, Any], budget: dict[str, Any], flags: list[str], macro_refs: dict[str, dict[str, Any]],
                    cfg: dict[str, Any]) -> dict[str, Any]:
    s = cfg["score"]
    w = s["weights"]
    parts: dict[str, float] = {}
    kcal = c["kcal"]
    if budget.get("meal_kcal"):
        parts["energy"] = _lin(abs(kcal - budget["meal_kcal"]) / budget["meal_kcal"], s["energy_zero_at"])
    cap = budget.get("meal_sodium_mg")
    if cap is not None and c.get("sodium_mg") is not None:
        r = c["sodium_mg"] / cap if cap > 0 else (0.0 if c["sodium_mg"] == 0 else float("inf"))
        parts["sodium"] = 1.0 if r <= 1 else _lin(r - 1, s["sodium_zero_at_ratio"] - 1)
    need = budget.get("meal_protein_g")
    if need and c.get("protein_g") is not None:
        parts["protein"] = min(1.0, c["protein_g"] / need)
    macro = []
    for key, factor in (("carbohydrate_g", 4), ("fat_g", 9)):
        ref = macro_refs.get(key)
        if ref and c.get(key) is not None and kcal > 0:
            share = 100 * c[key] * factor / kcal
            lo, hi = ref.get("min"), ref.get("max")
            d = max((lo - share) if lo is not None else 0, (share - hi) if hi is not None else 0, 0)
            macro.append(_lin(d, s["macro_zero_at_pp"]))
    if macro:
        parts["macro"] = sum(macro) / len(macro)
    used = sum(w[k] for k in parts)
    total = round(100 * sum(w[k] * v for k, v in parts.items()) / used, 1) if used else 0.0

    tags = []
    if parts.get("energy", 0) >= 0.6:
        tags.append("남은 열량에 맞아요")
    if "sodium" in parts:
        tags.append("나트륨 여유 안이에요" if parts["sodium"] >= 1 else "나트륨이 여유보다 많아요")
    if "protein_low" in flags and parts.get("protein", 0) >= 0.5:
        tags.append("단백질을 채워요")
    if parts.get("macro", 0) >= 0.9:
        tags.append("탄수화물·지방 비율이 참조 범위 안이에요")
    return {"score": total, "parts": {k: round(v, 3) for k, v in parts.items()}, "tags": tags}


def _apply_preferences(c: dict[str, Any], prefs: list[dict[str, Any]], cfg: dict[str, Any]) -> None:
    """취향 답의 match/avoid로 일치율을 매겨 점수에 섞는다. 규칙 있는 답이 없으면 점수는 그대로다."""
    ruled = [a for a in prefs if a.get("match") or a.get("avoid")]
    if not ruled:
        return
    vals, liked, avoided = [], [], []
    for a in ruled:
        if _rule_hit(a.get("avoid"), c["name"], c["category"]):
            vals.append(0.0)
            avoided.append(a["label"])
        elif _rule_hit(a.get("match"), c["name"], c["category"]):
            vals.append(1.0)
            liked.append(a["label"])
        else:
            vals.append(0.5)
    w = cfg["preferences"]["weight"]
    pref = sum(vals) / len(vals)
    c["parts"]["pref"] = round(pref, 3)
    c["score"] = round(c["score"] * (1 - w / 100) + pref * w, 1)
    if liked:
        c["tags"].insert(0, "취향 " + "·".join(liked) + " ✓")
    if avoided:
        c["tags"].append("고른 취향과 조금 달라요: " + "·".join(avoided))


def _values_line(c: dict[str, Any]) -> list[dict[str, str]]:
    out = [{"label": "열량", "value": f"{c['kcal']:g}", "unit": "kcal"}]
    for key, label, unit in (("carbohydrate_g", "탄수화물", "g"), ("protein_g", "단백질", "g"), ("fat_g", "지방", "g"),
                             ("sodium_mg", "나트륨", "mg")):
        if c.get(key) is not None:
            out.append({"label": label, "value": f"{c[key]:g}", "unit": unit})
    return out


def rank_menus(context: dict[str, Any], candidates: list[dict[str, Any]], macro_refs: dict[str, dict[str, Any]],
               cfg: dict[str, Any]) -> dict[str, Any]:
    """candidates: 앱이 DB에서 받은 행. {query, name, category, kcal, carbohydrate_g, protein_g, fat_g, sodium_mg, id}"""
    cat = cfg["categories"]
    seen: set[str] = set()
    pool, dropped = [], {"no_energy": 0, "excluded_category": 0, "duplicate": 0, "inconsistent": 0}
    tol = cfg["score"]["energy_consistency_tolerance"]
    for raw in candidates:
        name = str(raw.get("name") or "").strip()
        if not name or name in seen:
            dropped["duplicate"] += 1
            continue
        kcal = _num(raw.get("kcal"))
        if not kcal:
            dropped["no_energy"] += 1
            continue
        category = str(raw.get("category") or "")
        if category in cat["excluded"]:
            dropped["excluded_category"] += 1
            continue
        macros = [_num(raw.get(k)) for k in ("carbohydrate_g", "protein_g", "fat_g")]
        if all(m is not None for m in macros):
            # DB 행 안에서 열량과 탄수화물·단백질·지방(4·4·9kcal/g)이 크게 어긋나면 값을 믿을 수 없어 버린다
            est = 4 * macros[0] + 4 * macros[1] + 9 * macros[2]
            if abs(est - kcal) / kcal > tol:
                dropped["inconsistent"] += 1
                continue
        seen.add(name)
        c = {"name": name, "category": category, "query": raw.get("query"), "id": raw.get("id"), "kcal": kcal,
             **{k: _num(raw.get(k)) for k in ("carbohydrate_g", "protein_g", "fat_g", "sodium_mg")}}
        c.update(score_candidate(c, context["budget"], context["flags"], macro_refs, cfg))
        _apply_preferences(c, context.get("preferences") or [], cfg)
        c["kind"] = "main" if category in cat["main"] else "side"
        pool.append(c)

    pool.sort(key=lambda c: (-c["score"], c["name"]))
    top_n, per_q = cfg["score"]["top_n"], cfg["score"]["per_query_max"]
    picked: list[dict[str, Any]] = []
    for kind in ("main", "side"):
        for c in pool:
            if len(picked) >= top_n:
                break
            if c["kind"] != kind or c in picked:
                continue
            if sum(1 for p in picked if p["query"] == c["query"]) >= per_q:
                continue
            picked.append(c)
    src = cfg["source"]
    items = [{
        "rank": i + 1, "name": c["name"], "category": c["category"], "kind": c["kind"], "query": c["query"],
        "id": c["id"], "score": c["score"], "parts": c["parts"], "tags": c["tags"],
        "values": _values_line(c), "basis": src["basis_ko"], "source": src["short_ko"],
    } for i, c in enumerate(picked)]
    slot = context["slot"]["label_ko"]
    if items:
        basis = "남은 여유와 고른 취향에" if any(a.get("match") or a.get("avoid") for a in context.get("preferences") or []) else "남은 여유에"
        summary = f"{slot}으로 {len(items)}가지를 골랐어요. {src['short_ko']}의 {len(pool)}개 메뉴 중 {basis} 가까운 순서예요."
    else:
        summary = f"{src['short_ko']}에서 {slot}에 맞는 메뉴를 찾지 못했어요."
    return {
        "schema": "menu_rank.v1",
        "items": items,
        "considered": len(pool),
        "dropped": dropped,
        "summary_line": summary,
        "has_side_only": bool(items) and all(i["kind"] == "side" for i in items),
        "llm_explain_prompt": explain_prompt(context, items),
    }


EXPLAIN_SYSTEM = (
    "너는 식단 앱의 메뉴 추천 설명 도우미다. 엔진이 고른 메뉴가 왜 오늘 이 끼니에 맞는지 한국어 두세 문장으로 쓴다.\n"
    "규칙: 숫자를 쓰지 않는다. 진단·치료·처방, 질병 이름, 체중 감량 약속, '더 먹어도 된다' 같은 말을 쓰지 않는다. "
    "주어진 이유 표시에 없는 영양 효과를 지어내지 않는다. 기록이 없는 끼니를 굶었다고 말하지 않는다."
)


def explain_prompt(context: dict[str, Any], items: list[dict[str, Any]]) -> dict[str, str]:
    situation = " ".join(context["reasons"]) or "오늘 기록에서 특별히 치우친 점은 없다."
    lines = "\n".join(f"- {i['name']} ({i['category']}): {', '.join(i['tags']) or '균형이 무난함'}" for i in items)
    taste = ", ".join(a["label"] for a in context.get("preferences") or [] if a.get("answer") != "any") or "고른 취향 없음"
    user = (f"끼니: {context['slot']['label_ko']}\n오늘 상황: {_strip_numbers(situation)}\n사용자가 고른 취향: {taste}\n"
            f"고른 메뉴와 이유 표시:\n{lines}\n"
            "숫자 없이 두세 문장으로 설명해.")
    return {"system": EXPLAIN_SYSTEM, "user": user}


def _strip_numbers(s: str) -> str:
    return re.sub(r"\([^)]*\d[^)]*\)", "", s)


def check_explanation(text: str, max_sentences: int = 3) -> dict[str, Any]:
    """LLM 설명에서 숫자·영어·금지 표현이 있는 문장을 지운다."""
    sentences = [s.strip() for s in re.split(r"(?<=[.!?。])\s+|\n+", (text or "").strip()) if s.strip()]
    kept, removed = [], []
    for s in sentences:
        if re.search(r"[0-9０-９]", s) or re.search(r"[A-Za-z]{2,}", s) or any(b in s for b in _BANNED):
            removed.append(s)
        else:
            kept.append(s)
    return {"text": " ".join(kept[:max_sentences]), "removed": len(removed) + max(0, len(kept) - max_sentences)}
