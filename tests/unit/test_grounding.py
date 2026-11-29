"""Grounding: 지어낸 수치만 지운다 (docs/decisions/2026-11-23-grounding-numbers-only.md).

숫자와 단위를 뽑아 같은 영양소·단위의 evidence 값과 비교한다. 문장의 뜻은 보지 않으므로,
뜻이 틀린 문장이 수치만 맞으면 통과하는 것도 함께 고정한다 (그 판단은 LLM judge가 한다).
"""

import json
from datetime import date, timedelta
from pathlib import Path

import pytest

from baymax.agent.coaching import build_coaching_context, build_messages
from baymax.agent.parse import ParseError, parse_coaching_draft
from baymax.grounding import count_unsupported_numbers, number_stats, validate_evidence
from baymax.skills.diet import weekly_diet_analysis
from tests.conftest import ADULT, TODAY, full_day, rec, week_args

DAYS = [date(2026, 10, 9) + timedelta(days=i) for i in range(7)]


@pytest.fixture
def analysis(cfg):
    recs = [r for d in DAYS for r in full_day(d, na=1000)]  # 하루 3000 mg
    recs.append(rec(DAYS[0], "afternoon_snack", "몬스터 에너지(몬스터)", na=0))
    return weekly_diet_analysis(week_args(), recs, ADULT, TODAY, cfg)


def draft(**kw):
    base = {"period_label": "최근 7일 (10월 9일~10월 15일)", "summary": "", "observations": [], "recommendations": [],
            "limitations": [], "chart_refs": []}
    return base | kw


def obs_of(text, refs=(), title="관찰"):
    return draft(summary="요약.", observations=[{"title": title, "claim": text, "evidence_refs": list(refs)}])


def recs_of(*texts):
    return draft(summary="요약.", recommendations=[{"priority": i + 1, "action": t, "reason_evidence_refs": []}
                                                 for i, t in enumerate(texts)])


def _value(a, ref):
    return {e["ref"]: e["value"] for e in a["evidence"]}[ref]


def kept_claims(d, a):
    return [o["claim"] for o in validate_evidence(d, a)[0]["observations"]]


# --- 1·2·3: 숫자와 단위를 뽑고, 같은 영양소·단위의 evidence와 비교하고, 없으면 지운다

def test_supported_numbers_pass(analysis):
    d = draft(summary="기록된 식사 기준 하루 평균 나트륨은 3,000mg입니다.",
              observations=[{"title": "나트륨", "claim": "참조 기준 2300mg을 넘은 날이 7일입니다.",
                             "evidence_refs": ["ev-sodium-limit", "ev-sodium-days-above-count"]}])
    out, report = validate_evidence(d, analysis)
    assert report.status == "passed", report.removed
    assert out == {**d, "limitations": out["limitations"], "chart_refs": []}
    assert (report.numbers_checked, report.numbers_unsupported) == (3, 0)


def test_tc11_unsupported_number_removed(analysis):
    d = draft(summary="하루 평균 나트륨은 3,512mg입니다. 기록이 꾸준했습니다.",
              observations=[{"title": "단백질", "claim": "단백질은 하루 95g이었습니다.", "evidence_refs": ["ev-avg-protein_g"]}])
    assert count_unsupported_numbers(d, analysis) == 2
    out, report = validate_evidence(d, analysis)
    assert out["summary"] == "기록이 꾸준했습니다."
    assert out["observations"] == []
    assert [x["reason"] for x in report.removed] == ["unsupported_values:3,512", "unsupported_values:95"]
    assert count_unsupported_numbers(out, analysis) == 0


def test_value_of_other_nutrient_removed(analysis):
    protein = _value(analysis, "ev-avg-protein_g")
    out, report = validate_evidence(obs_of(f"나트륨은 {protein}g입니다."), analysis)
    assert out["observations"] == [] and report.removed[0]["reason"] == f"unsupported_values:{protein}"
    assert kept_claims(obs_of(f"단백질은 {protein}g입니다."), analysis)


def test_value_must_have_same_unit(analysis):
    assert count_unsupported_numbers(draft(summary="나트륨은 7mg입니다."), analysis) == 1  # 7은 일수로만 있다
    assert count_unsupported_numbers(draft(summary="2300mg이 기준입니다. 2300kcal이 기준입니다."), analysis) == 1


def test_fat_and_saturated_fat_values_are_not_interchangeable(cfg):
    a = weekly_diet_analysis(week_args(), [r for d in DAYS for r in full_day(d, na=300)], ADULT, TODAY, cfg)
    fat = a["weekly_summary"]["energy_share_pct"]["values"]["fat"]
    assert fat != a["weekly_summary"]["energy_share_pct"]["values"]["saturated_fat"]
    assert kept_claims(obs_of(f"포화지방 비율이 {fat}%입니다."), a) == []
    assert kept_claims(obs_of(f"지방 비율이 {fat}%입니다."), a)
    assert kept_claims(obs_of(f"불포화지방이 아닌 지방 비율이 {fat}%입니다."), a)  # "불포화지방"은 포화지방이 아니다


def test_nutrient_comes_from_clause_then_sentence_then_field(analysis):
    protein = _value(analysis, "ev-avg-protein_g")
    # 앞 절의 영양소를 잇는다
    assert kept_claims(obs_of(f"나트륨 평균은 3,000mg이었고, 기준 2300mg을 넘었습니다."), analysis)
    # 영양소가 없는 문장은 관찰 제목·본문의 영양소를 쓴다
    assert kept_claims(obs_of(f"나트륨이 높았습니다. (주간 평균 {protein}mg)"), analysis) == ["나트륨이 높았습니다."]
    assert kept_claims(obs_of(f"주간 평균은 {protein}g이었습니다.", title="단백질"), analysis)
    assert kept_claims(obs_of(f"주간 평균은 {protein}g이었습니다.", title="나트륨"), analysis) == []
    # 숫자 뒤의 수식어("고지방 음식")는 앞 숫자의 영양소를 바꾸지 않는다. 숫자 뒤에만 영양소가 있으면 그것을 쓴다
    assert kept_claims(obs_of("나트륨 기준 2300mg을 넘었으니, 2300mg 이하로 고지방 음식과 함께 줄여 보세요."), analysis)
    assert kept_claims(obs_of(f"하루 평균 3,000mg의 나트륨을 드셨어요."), analysis)
    assert kept_claims(obs_of(f"하루 평균 {protein}mg의 나트륨을 드셨어요."), analysis) == []
    # 영양소를 찾지 못하면 같은 단위의 evidence 전체와 비교한다
    assert count_unsupported_numbers(recs_of(f"하루 {protein}g 정도를 목표로 해 보세요."), analysis) == 0


def test_binding_for_possessive_parallel_and_spaced_words(cfg):
    a = weekly_diet_analysis(week_args(), [r for d in DAYS for r in full_day(d, na=300, f=30, saturated_fat_g=20)],
                             ADULT, TODAY, cfg)
    v = {e["ref"]: e["value"] for e in a["evidence"]}
    protein, fat, sat = v["ev-avg-protein_g"], v["ev-share-fat"], v["ev-share-saturated_fat"]
    fat_max, sat_max = v["ev-share-ref-fat-max"], v["ev-share-ref-saturated_fat-max"]
    ok = [
        f"하루 평균 {protein}g의 단백질을 드셨어요.",  # 숫자 뒤 "의 + 영양소"
        f"지방과 포화지방 비율은 각각 {fat}%와 {sat}%였어요.",  # 나란히 쓴 영양소
        f"지방과 포화지방을 {fat_max}% 이하, {sat_max}% 이하로 낮추기 위해 고지방 음식을 줄여 보세요.",
        f"포화 지방 비율은 {sat}%였어요.",  # 띄어 쓴 포화 지방
    ]
    for t in ok:
        assert number_stats(obs_of(t), a)["unsupported"] == 0, t
    assert number_stats(obs_of(f"포화 지방 비율은 {fat}%였어요."), a)["unsupported"] == 1  # 지방 값을 포화지방으로


def test_sentences_glued_without_space_are_split(analysis):
    # "…었습니다.나트륨"처럼 붙은 두 문장. 앞 문장(근거 없음)만 지운다
    d = obs_of("단백질은 9999g이었습니다.나트륨은 3,000mg이었습니다.")
    assert kept_claims(d, analysis) == ["나트륨은 3,000mg이었습니다."]


def test_numbers_in_food_titles_are_observed(cfg):
    recs = [r for d in DAYS for r in full_day(d, na=500)] + [rec(DAYS[0], "dinner", "삼겹살 구이 200g", na=100)]
    a = weekly_diet_analysis(week_args(), recs, ADULT, TODAY, cfg)
    assert kept_claims(obs_of("삼겹살 200g은 적정 양이에요."), a)  # 이름을 줄여 써도 200g은 기록에 있는 값
    assert kept_claims(obs_of("삼겹살 300g은 적정 양이에요."), a) == []


def test_rounding_to_integer_or_one_decimal_is_same_value(cfg):
    a = _snack_week(cfg)
    avg = _value(a, "ev-avg-sodium_mg")
    assert avg != round(avg)
    for v in (avg, round(avg, 1), round(avg)):
        assert kept_claims(obs_of(f"하루 평균 나트륨은 {v:,}mg이었습니다."), a), v
    assert kept_claims(obs_of(f"하루 평균 나트륨은 {round(avg) + 1}mg이었습니다."), a) == []


def test_range_shares_the_unit_after_it(analysis):
    lo, hi = _value(analysis, "ev-share-ref-carbohydrate-min"), _value(analysis, "ev-share-ref-carbohydrate-max")
    assert number_stats(draft(summary=f"탄수화물 참조 범위는 {lo}~{hi}%입니다."), analysis) == {"checked": 2, "unsupported": 0, "rate": 0.0}
    assert count_unsupported_numbers(draft(summary=f"탄수화물 참조 범위는 {lo + 1}~{hi}%입니다."), analysis) == 1


def test_days_are_checked_only_with_a_nutrient(analysis):
    assert _value(analysis, "ev-sodium-days-above-count") == 7
    assert kept_claims(obs_of("나트륨이 참조 기준을 넘은 날은 7일이었습니다."), analysis)
    assert kept_claims(obs_of("나트륨이 참조 기준을 넘은 날은 4일이었습니다."), analysis) == []
    # "N일 중"의 N은 기간 일수다
    assert kept_claims(obs_of("7일 중 나트륨이 높은 날을 살펴보았습니다."), analysis)
    # "1일 기준"은 일수가 아니다
    assert kept_claims(obs_of("나트륨 1일 기준 2300mg을 넘었습니다."), analysis)


def test_zero_over_days_is_a_number():
    drafts = Path(__file__).resolve().parents[2] / "eval" / "eval_b" / "drafts"
    calm, over = (json.loads((drafts / n / "analysis.json").read_text(encoding="utf-8"))
                  for n in ("quiet_salad_poke", "caffeine_three_consecutive"))
    assert _value(calm, "ev-caffeine-over-days-count") == 0 and _value(over, "ev-caffeine-over-days-count") == 3
    claim = "카페인이 참조 기준 400mg을 넘은 날은 0일입니다."
    assert kept_claims(obs_of(claim), calm)
    assert kept_claims(obs_of(claim), over) == []


@pytest.mark.parametrize("text", [
    "하루 3끼를 꾸준히 기록해 보세요.",
    "7일 중 5일은 주요 끼니 기록이 부족했습니다.",
    "커피는 하루 2잔 이하로 드셔 보세요.",
    "빠진 기록이 7건입니다.",
    "이번 주 7일 모두 함량을 모르는 음료가 기록되어 있습니다.",
    "오후 3시 이후에는 물을 드셔 보세요.",
])
def test_numbers_without_checked_unit_are_not_checked(analysis, text):
    assert number_stats(recs_of(text), analysis)["checked"] == 0
    assert validate_evidence(recs_of(text), analysis)[0]["recommendations"][0]["action"] == text


def test_dates_and_digits_in_food_names_are_masked(cfg):
    recs = [r for d in DAYS for r in full_day(d, na=1000)]
    recs.append(rec(DAYS[0], "afternoon_snack", "몬스터 에너지 제로 슈거 355ml(몬스터)", na=0))
    recs.append(rec(DAYS[1], "lunch", "닭가슴살 100g", na=0))
    a = weekly_diet_analysis(week_args(), recs, ADULT, TODAY, cfg)
    text = ("2026-10-09 몬스터 에너지 제로 슈거 355ml(몬스터)와 10월 10일 닭가슴살 100g을 드셨어요. "
            "10/11에는 나트륨이 높았어요. 단백질 쉐이크 대신 닭가슴살 100g도 좋아요.")
    assert number_stats(draft(summary=text), a)["checked"] == 0
    assert validate_evidence(draft(summary=text), a)[0]["summary"] == text


@pytest.mark.parametrize("text", [
    "2026 년 10 월 9 일 나트륨 섭취량이 하루 2,300mg 의 참조 기준을 초과했습니다.",  # Qwen3.5 출력처럼 띄어 쓴 날짜
    "10 월 9 일, 10 일, 11 일에는 나트륨이 2300mg 기준을 넘었다.",
    "10월 9일, 10일과 11일에는 나트륨이 2300mg 기준을 넘었다.",
])
def test_spaced_dates_and_date_lists_are_dates(analysis, text):
    assert validate_evidence(obs_of(text), analysis)[0]["observations"][0]["claim"] == text
    assert number_stats(obs_of(text), analysis)["checked"] == 1  # 2300mg만 검사한다


@pytest.mark.parametrize("text", [
    "10월 9일부터 15일까지 나트륨이 2300mg 기준을 넘었다.",  # 범위 (비교 모델 출력에서 나온 형태)
    "10 월 9 일 ~ 15 일 나트륨이 2300mg 기준을 넘었다.",
    "10월 9일에서 12일까지 나트륨이 2300mg 기준을 넘었다.",
    "2026-10-09와 10일에 나트륨이 2300mg 기준을 넘었다.",
    "2026년 10-11일 나트륨이 2300mg 기준을 넘었다.",
    "10월 9일 점심과 12 일 저녁에 나트륨이 2300mg 기준을 넘었다.",
    "12 일 점심에는 나트륨이 2300mg 기준을 넘었다.",  # 달은 앞 문장에 있었다. 기간(10-09~10-15) 안의 날로 본다
])
def test_date_ranges_and_bare_days_are_dates(analysis, text):
    assert number_stats(obs_of(text), analysis) == {"checked": 1, "unsupported": 0, "rate": 0.0}


def test_bare_day_outside_period_is_a_count(analysis):
    # "7일 중 4일에는"의 4일은 기간 밖 날짜(10-04)가 아니라 일수다
    assert number_stats(obs_of("10월 9일 기준, 7일 중 4일에는 나트륨이 기준을 넘었다."), analysis)["checked"] == 2


def test_day_count_after_date_is_not_a_date(analysis):
    # "10월 9일, 4일 동안"의 4일은 날짜가 아니라 일수다 (나트륨 초과일은 7일)
    assert kept_claims(obs_of("10월 9일, 4일 동안 나트륨이 기준을 넘었다."), analysis) == []


def test_rejected_when_nothing_left(analysis):
    _, report = validate_evidence(draft(summary="하루 9999kcal입니다."), analysis)
    assert report.status == "rejected"


def test_refs_are_left_as_written(analysis):
    d = draft(summary="요약.", observations=[{"title": "x", "claim": "좋아요.", "evidence_refs": ["ev-nope", "ev-sodium-limit"]}],
              recommendations=[{"priority": 1, "action": "물을 더 드세요.", "reason_evidence_refs": []}])
    out, report = validate_evidence(d, analysis)
    assert out["observations"] == d["observations"] and out["recommendations"] == d["recommendations"]
    assert report.status == "passed" and report.modified == []


# --- 문장의 뜻은 보지 않는다. 수치가 맞으면 통과하고, LLM judge가 판단한다

@pytest.mark.parametrize("text", [
    "나트륨 섭취량이 부족했습니다.",  # 판정 방향 반대
    "칼륨 섭취가 많았습니다.",  # insight 없는 판정
    "카페인은 하루도 참조 기준을 넘지 않았습니다.",  # 숫자 없는 수량 주장
    "고혈압 진단이 필요합니다.",  # 의료 표현
    "타우린 섭취가 과다합니다.",
    "짠 음식 때문에 나트륨이 높게 관찰됐습니다.",
    "카페인 함량을 확인하지 못한 제품이 있습니다.",
    "10월 9일 아침에 짜장면을 드셨습니다.",  # 기록에 없는 식품·끼니
    "10월 20일에 짜게 드셨어요.",  # 기간 밖 날짜
])
def test_meaning_is_not_checked(analysis, text):
    out, report = validate_evidence(obs_of(text), analysis)
    assert out["observations"][0]["claim"] == text and report.status == "passed"


def test_value_of_other_day_passes(cfg):
    # 날짜는 검사하지 않는다. 10월 9일의 값(4900)을 10월 10일 값으로 말해도 나트륨 mg 값으로는 있다
    a = _snack_week(cfg, meal="lunch")
    assert _value(a, "ev-day-2026-10-09-sodium_mg") == 4900
    assert kept_claims(obs_of("10월 10일 나트륨은 4,900mg이었습니다."), a)



# --- Grounding 밖의 코칭 입출력

def test_parse_draft_from_fenced_output():
    text = '설명\n```json\n{"period_label": "a", "summary": "\\"인용\\" {괄호}", "observations": [], ' \
           '"recommendations": [], "limitations": [], "chart_refs": []}\n```'
    assert parse_coaching_draft(text)["summary"] == '"인용" {괄호}'
    with pytest.raises(ParseError):
        parse_coaching_draft('{"summary": "x"}')


def test_messages_have_context_without_raw_records(analysis):
    msgs = build_messages(analysis)
    assert [m["role"] for m in msgs] == ["system", "user"]
    assert "ev-sodium-limit" in msgs[1]["content"]
    assert "record_id" not in msgs[1]["content"]


def test_coaching_context_keeps_numbers_in_evidence_only(analysis):
    ctx = build_coaching_context(analysis)
    cited = {r for i in analysis["insights"] if i["priority"] <= 5 for r in i["evidence_refs"]}
    sent = {r for i in ctx["insights"] for r in i["evidence"]}
    assert sent == cited
    assert all(i["priority"] <= 5 for i in ctx["insights"])
    sodium = next(i for i in ctx["insights"] if i["rule_id"] == "SODIUM_ABOVE_REFERENCE_DAYS")
    assert "facts" not in sodium  # 날짜·개수·기준 id만 있던 facts는 evidence로 넘어간다
    assert sodium["evidence"]["ev-sodium-limit"][1] == "mg/day"
    # 인용되지 않는 일별·끼니별 evidence는 보내지 않는다
    assert "ev-meal-" not in json.dumps(ctx)


def test_limitations_come_from_engine(cfg):
    recs = [r for d in DAYS[1:] for r in full_day(d)] + [rec(DAYS[0], "lunch", "바닐라라떼(이디야)", kcal=250, p=None, c=None, f=None)]
    recs = [r for r in recs if r.local_date != DAYS[2]]
    a = weekly_diet_analysis(week_args(), recs, ADULT, TODAY, cfg)
    assert [x["code"] for x in a["limitations"]] == ["record_gaps", "record_gaps", "missing_macros", "stimulant_unknown"]
    assert a["limitations"][0]["text"] == "10월 11일은 식단 기록이 없어 분석에서 빠졌습니다."
    assert "바닐라라떼(이디야)" in a["limitations"][-1]["text"]
    out, _ = validate_evidence(draft(limitations=["모델이 지어낸 한계입니다."]), a)
    assert out["limitations"] == [x["text"] for x in a["limitations"]]
    clean = weekly_diet_analysis(week_args(), [r for d in DAYS for r in full_day(d)], ADULT, TODAY, cfg)
    assert clean["limitations"] == []


def _snack_week(cfg, title="라면(김밥천국)", meal="evening_snack"):
    recs = [r for d in DAYS for r in full_day(d, na=800)]
    recs.append(rec(DAYS[0], meal, title, na=2500))
    return weekly_diet_analysis(week_args(), recs, ADULT, TODAY, cfg)


def test_respectively_list_binds_to_any_nutrient_in_sentence(analysis):
    p, f, k = (_value(analysis, f"ev-ref-{n}-min") for n in ("protein_g", "fiber_g", "potassium_mg"))
    text = f"단백질, 섬유질, 칼륨이 각각 참조 기준({p}g/day, {f}g/day, {k}mg/day)보다 낮게 관찰되었습니다."
    assert number_stats(obs_of(text), analysis) == {"checked": 3, "unsupported": 0, "rate": 0.0}
    # "각각"이 있어도 문장 안 어느 영양소에도 없는 값은 걸린다
    assert count_unsupported_numbers(obs_of(text.replace(f"({p}g", f"({p + 7}g")), analysis) == 1
