"""메뉴 추천 엔진. docs/decisions/2026-12-08-menu-recommendation-search.md

- 엔진은 네트워크를 쓰지 않고, 받은 DB 행에만 점수를 매긴다.
- 오늘 기록이 없으면 부족·초과를 말하지 않는다(기록 없음 ≠ 안 먹음).
- LLM 검색어는 한글 음식 이름만, LLM 설명에는 숫자·진단 문장을 남기지 않는다.
"""

import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from baymax.config import load_menu_config
from baymax.skills.diet.schema import Profile
from baymax.skills.menu import check_explanation, menu_context, menu_questions, parse_queries, rank_menus
from baymax.skills.menu.recommend import past_food_queries, pick_slot
from tests.conftest import rec

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "android/baymax-demo/app/src/main"
KST = timezone(timedelta(hours=9))
ADULT = Profile(population="adult", sex="M", age=30, body_weight_kg=70.0, source="test")
MACRO = {"carbohydrate_g": {"min": 50, "max": 65}, "fat_g": {"min": 15, "max": 30}}


@pytest.fixture
def cfg():
    return load_menu_config()


def at(h, m=0, d=date(2026, 12, 8)):
    return datetime(d.year, d.month, d.day, h, m, tzinfo=KST)


def ctx(records, now, cfg, bmr=1650.0, na=2300.0, protein=65.0):
    return menu_context(records, ADULT, 175.0, now, cfg, bmr, na, protein)


@pytest.mark.parametrize("h,meal,next_day", [(8, "breakfast", False), (11, "lunch", False), (18, "dinner", False),
                                             (22, "breakfast", True)])
def test_slot_by_time(cfg, h, meal, next_day):
    s = pick_slot(at(h), cfg)
    assert (s["meal"], s["next_day"]) == (meal, next_day)


def test_no_records_today_means_no_shortage_claims(cfg):
    c = ctx([], at(18), cfg)
    assert c["flags"] == [] and c["reasons"] == []
    assert c["budget"]["meal_kcal"] == round(1650 * 1.55 * 0.35, 1)
    assert "기록이 아직 없어" in c["note"]
    assert [q["q"] for q in c["queries"]][:3] == cfg["queries"]["base"]["dinner"]


def test_flags_from_today_records(cfg):
    d = date(2026, 12, 8)
    rs = [rec(d, "breakfast", "라면", kcal=500, p=8, na=1800), rec(d, "lunch", "짜장면", kcal=800, p=10, na=900)]
    c = ctx(rs, at(18), cfg)
    assert {"sodium_high", "protein_low"} <= set(c["flags"])
    qs = [q["q"] for q in c["queries"]]
    assert qs[:3] == cfg["queries"]["protein_low"]
    assert "샐러드" in qs
    # 나트륨 여유 = 2300 - 2700 → 0 (음수로 내려가지 않는다)
    assert c["budget"]["meal_sodium_mg"] == 0.0
    assert len(qs) <= cfg["queries"]["total_max"]


def test_meal_kcal_never_below_min_share(cfg):
    d = date(2026, 12, 8)
    c = ctx([rec(d, "lunch", kcal=3000)], at(18), cfg)
    assert c["budget"]["meal_kcal"] == round(1650 * 1.55 * cfg["energy"]["min_meal_share"], 1)
    assert "energy_low" in c["flags"]


def test_next_day_ignores_today(cfg):
    d = date(2026, 12, 8)
    c = ctx([rec(d, "dinner", kcal=900, na=2000)], at(22), cfg)
    assert c["slot"]["next_day"] and c["flags"] == [] and c["budget"]["meals_left"] == 3


def test_past_food_queries_frequency_and_cleaning():
    d = date(2026, 12, 8)
    rs = [rec(d - timedelta(days=i), title="김치찌개(1인분)") for i in (1, 2, 3)]
    rs += [rec(d - timedelta(days=1), title="Coffee 355ml"), rec(d - timedelta(days=2), title="한번만먹은음식")]
    rs += [rec(d, title="오늘먹은비빔밥"), rec(d, title="오늘먹은비빔밥")]
    assert past_food_queries(rs, at(18), 2, 10) == ["김치찌개"]


def test_parse_queries_filters(cfg):
    out = parse_queries('{"queries": ["연어덮밥", "Salad", "닭가슴살 300g", "비빔밥", "콩나물국밥", "두부조림"]}',
                        ["비빔밥"], 3, 10)
    assert out["queries"] == ["연어덮밥", "콩나물국밥", "두부조림"]
    assert "Salad" in out["dropped"] and "닭가슴살 300g" in out["dropped"]
    assert parse_queries("모르겠어요", [], 3, 10)["queries"] == []
    assert parse_queries('검색어: "버섯전골", "잡채"', [], 3, 10)["queries"] == ["버섯전골", "잡채"]


def cand(name, q="비빔밥", cat="밥", kcal=500.0, c=70.0, p=20.0, f=12.0, na=600.0):
    return {"query": q, "name": name, "category": cat, "kcal": kcal, "carbohydrate_g": c, "protein_g": p,
            "fat_g": f, "sodium_mg": na, "id": name}


def test_rank_prefers_fit_and_drops_bad_rows(cfg):
    c = ctx([], at(18), cfg)   # 끼니 목표 약 895kcal, 나트륨 여유 2300/1
    rows = [cand("딱 맞는 비빔밥", kcal=880, c=130, p=35, f=22, na=700),
            cand("너무 가벼운 샐러드", q="샐러드", cat="반찬", kcal=120, c=10, p=5, f=6, na=100),
            cand("후식 푸딩", cat="후식", kcal=300),
            cand("열량 없음", kcal=None),
            cand("딱 맞는 비빔밥", kcal=880)]
    r = rank_menus(c, rows, MACRO, cfg)
    assert r["items"][0]["name"] == "딱 맞는 비빔밥"
    assert r["dropped"] == {"no_energy": 1, "excluded_category": 1, "duplicate": 1, "inconsistent": 0}
    assert all(i["source"] == cfg["source"]["short_ko"] for i in r["items"])
    assert r["items"][0]["values"][0] == {"label": "열량", "value": "880", "unit": "kcal"}


def test_rank_mains_before_sides_and_per_query_cap(cfg):
    c = ctx([], at(18), cfg)
    m = {"c": 130, "p": 35, "f": 22}   # 4·4·9 환산 858kcal
    rows = [cand(f"비빔밥{i}", kcal=880 - i, **m) for i in range(4)] + [
        cand("구이 정식", q="구이", cat="일품", kcal=700, c=100, p=30, f=18),
        cand("된장찌개", q="찜", cat="국&찌개", kcal=890, **m)]
    names = [i["name"] for i in rank_menus(c, rows, MACRO, cfg)["items"]]
    assert names == ["비빔밥0", "비빔밥1", "구이 정식"]


def test_rank_drops_rows_whose_energy_disagrees_with_macros(cfg):
    # 실제 DB 행(2026-12-08): 669.4kcal인데 탄수화물 19.35·단백질 3.91·지방 6.2g → 환산 약 149kcal
    rows = [cand("두부달걀덮밥", kcal=669.4, c=19.35, p=3.91, f=6.2, na=311.6), cand("맞는 덮밥", kcal=650, c=95, p=30, f=17)]
    r = rank_menus(ctx([], at(18), cfg), rows, MACRO, cfg)
    assert [i["name"] for i in r["items"]] == ["맞는 덮밥"] and r["dropped"]["inconsistent"] == 1


def test_rank_empty(cfg):
    r = rank_menus(ctx([], at(18), cfg), [], MACRO, cfg)
    assert r["items"] == [] and "찾지 못했어요" in r["summary_line"]


def test_sodium_tag_when_over(cfg):
    d = date(2026, 12, 8)
    c = ctx([rec(d, "lunch", na=2200)], at(18), cfg)
    r = rank_menus(c, [cand("짠 국밥", na=1500)], MACRO, cfg)
    assert "나트륨이 여유보다 많아요" in r["items"][0]["tags"]


def test_check_explanation_removes_numbers_and_banned():
    text = ("두부 비빔밥은 단백질을 채워 줘요. 열량은 421kcal라 적당해요. 고혈압 치료에 좋아요.\n"
            "구이는 덜 짜게 먹기 좋아요. 연어는 오메가가 많아요. 네 번째 문장이에요.")
    out = check_explanation(text)
    assert "421" not in out["text"] and "치료" not in out["text"]
    assert out["text"].startswith("두부 비빔밥은 단백질을 채워 줘요.")
    assert out["removed"] == 3   # 숫자 1, 금지어 1, 넷째 문장 1


def test_prompts_have_no_record_numbers(cfg):
    d = date(2026, 12, 8)
    c = ctx([rec(d, "breakfast", kcal=500, p=8, na=1800)], at(18), cfg)
    assert not any(ch.isdigit() for ch in c["llm_query_prompt"]["user"])
    r = rank_menus(c, [cand("두부덮밥")], MACRO, cfg)
    assert not any(ch.isdigit() for ch in r["llm_explain_prompt"]["user"])


@pytest.fixture
def bridge(monkeypatch):
    monkeypatch.syspath_prepend(str(APP / "python"))
    sys.modules.pop("baymax_bridge", None)
    import baymax_bridge

    monkeypatch.setenv("BAYMAX_ROOT", str(ROOT))
    return baymax_bridge


def test_bridge_end_to_end_with_demo_today(bridge, tmp_path):
    now = "2026-12-08T18:10:00+09:00"
    f = tmp_path / "demo_today.json"
    bridge.make_demo_today(str(f), now)
    ctx_json = bridge.menu_context(str(ROOT), str(f), now, "M", 30, 70.0)
    c = json.loads(ctx_json)
    assert c["slot"]["meal"] == "dinner" and c["queries"]
    q = json.loads(bridge.menu_parse_queries(ctx_json, '{"queries": ["연어덮밥"]}'))
    assert q["queries"] == ["연어덮밥"]
    rows = [cand("두부덮밥", q="연어덮밥", kcal=650, c=90, p=30, f=15, na=500)]
    r = json.loads(bridge.menu_rank(str(ROOT), ctx_json, json.dumps(rows), str(f), now, "M", 30, 70.0))
    assert r["items"][0]["name"] == "두부덮밥" and r["items"][0]["score"] > 0
    e = json.loads(bridge.menu_check_explanation("좋아요. 500kcal예요."))
    assert e == {"text": "좋아요.", "removed": 1}


# ---------- 취향 질문 (명세 F3) ----------

def test_questions_follow_slot_order_and_cap(cfg):
    q = menu_questions(at(18), cfg, [])
    ids = [x["id"] for x in q["questions"]]
    assert ids == cfg["preferences"]["order"]["dinner"][:3]
    assert all(len(x["options"]) >= 2 for x in q["questions"]) and q["defaults"] == []
    assert [x["id"] for x in menu_questions(at(8), cfg, [])["questions"]][0] == "weight"


def test_habit_answer_becomes_default_and_next_question_is_asked(cfg):
    hist = [{"q": "broth", "a": "yes", "at": f"2026-12-0{d}T18:00:00+09:00"} for d in (5, 6, 7)]
    q = menu_questions(at(18), cfg, hist)
    assert [d["id"] for d in q["defaults"]] == ["broth"] and q["defaults"][0]["label"] == "국물"
    assert "broth" not in [x["id"] for x in q["questions"]] and len(q["questions"]) == 3
    old = [{"q": "broth", "a": "yes", "at": f"2026-11-0{d}T18:00:00+09:00"} for d in (1, 2, 3)]
    assert menu_questions(at(18), cfg, old)["defaults"] == []


def test_answers_put_preference_queries_first_and_drop_avoided_rule_terms(cfg):
    c = menu_context([], ADULT, 175.0, at(18), cfg, 1650.0, 2300.0, 65.0, {"broth": "no", "protein": "fish"})
    qs = [x["q"] for x in c["queries"]]
    assert qs[:4] == ["덮밥", "연어", "비빔밥", "생선"]
    assert c["queries"][0]["why"] == "취향: 국물 없이"
    plain = menu_context([], ADULT, 175.0, at(18), cfg, 1650.0, 2300.0, 65.0)
    assert "찜" in [x["q"] for x in plain["queries"]]
    assert {p["id"] for p in c["preferences"]} == {"broth", "protein"}
    assert "취향" in c["llm_query_prompt"]["user"] and "국물 없이" in c["llm_query_prompt"]["user"]


def test_unknown_answers_ignored_and_light_scales_meal(cfg):
    base = menu_context([], ADULT, 175.0, at(12), cfg, 1650.0, 2300.0, 65.0, {"broth": "maybe", "zzz": "x"})
    assert base["preferences"] == []
    light = menu_context([], ADULT, 175.0, at(12), cfg, 1650.0, 2300.0, 65.0, {"weight": "light"})
    assert abs(light["budget"]["meal_kcal"] - base["budget"]["meal_kcal"] * 0.85) < 0.2
    assert "가볍게" in light["note"]


def test_rank_blends_preference_match(cfg):
    c = menu_context([], ADULT, 175.0, at(18), cfg, 1650.0, 2300.0, 65.0, {"broth": "yes"})
    rows = [cand("두부덮밥", q="덮밥"), cand("두부된장찌개", q="찌개", cat="국&찌개")]
    # 같은 영양값이면 국물을 고른 사용자에게 찌개가 앞선다(국&찌개는 부식이라 주식 다음 칸이지만 점수가 더 높다)
    r = rank_menus(c, rows, MACRO, cfg)
    by = {i["name"]: i for i in r["items"]}
    assert by["두부된장찌개"]["score"] > by["두부덮밥"]["score"]
    assert by["두부된장찌개"]["tags"][0] == "취향 국물 ✓" and by["두부된장찌개"]["parts"]["pref"] == 1.0
    assert "취향" in r["summary_line"]
    no = menu_context([], ADULT, 175.0, at(18), cfg, 1650.0, 2300.0, 65.0, {"broth": "no"})
    r2 = rank_menus(no, rows, MACRO, cfg)
    assert any("고른 취향과 조금 달라요" in t for t in {i["name"]: i for i in r2["items"]}["두부된장찌개"]["tags"])
    plain = rank_menus(ctx([], at(18), cfg), rows, MACRO, cfg)
    assert all("pref" not in i["parts"] for i in plain["items"])
    assert not any(ch.isdigit() for ch in r["llm_explain_prompt"]["user"])


def test_bridge_questions_and_answers(bridge, tmp_path):
    now = "2026-12-08T12:10:00+09:00"
    f = tmp_path / "demo_today.json"
    bridge.make_demo_today(str(f), now)
    q = json.loads(bridge.menu_questions(str(ROOT), now, "[]"))
    assert q["slot"]["meal"] == "lunch" and q["questions"]
    c = json.loads(bridge.menu_context(str(ROOT), str(f), now, "M", 30, 70.0, json.dumps({"staple": "noodle"})))
    assert c["queries"][0] == {"q": "국수", "why": "취향: 면"}
