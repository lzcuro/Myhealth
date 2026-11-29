"""Eval-B 합성 시나리오와 픽스처를 만든다. 평가셋 명세 8, 스키마는 eval/eval_b/README.md.

시나리오마다 다음 파일을 eval/eval_b/fixtures/<시나리오>/ 에 쓴다.
  sdk_week.json   ExportWeekActivity JSON과 같은 형식의 합성 입력 (nutrition만, sleep은 빈 목록)
  profile.json    성별·나이·체중. 대상군은 population_of(나이)로 정한다 (CSV 없이 나이를 주려고 Profile을 직접 만든다)
  analysis.json   weekly_diet_analysis 출력 (실제 엔진으로 계산)
  llm_input.json  LLM에 들어가는 메시지 (build_messages 결과)
그리고 eval/eval_b/scenarios.jsonl에 시나리오별 기대값을, fixtures/README.md에 엔진 결과 요약을 쓴다.

기대값이 엔진 결과와 맞지 않으면 (must_include_insights가 컨텍스트에 없는 등) 멈춘다. 시나리오 설계가 틀린 것이다.
영양값은 확인용으로 정한 합성값이며 식품 DB 값이 아니다.
각성 음료 제목은 data/catalog/stimulant_products.json의 match_titles를 그대로 써서 카탈로그 매칭을 태운다.

예:
  .venv/bin/python scripts/make_synthetic_diet.py
"""

from __future__ import annotations

import json
import sys
import uuid
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from baymax.agent.coaching import build_coaching_context, build_messages  # noqa: E402
from baymax.etl.samsung_profile import population_of  # noqa: E402
from baymax.etl.samsung_sdk import load_food_records  # noqa: E402
from baymax.eval.coaching_checks import FORBIDDEN_CODES  # noqa: E402
from baymax.skills.diet import weekly_diet_analysis  # noqa: E402
from baymax.skills.diet.executor import SCOPES  # noqa: E402
from baymax.skills.diet.schema import Profile  # noqa: E402

EVAL_B = ROOT / "eval" / "eval_b"
OUT = EVAL_B / "fixtures"
KST = timezone(timedelta(hours=9))
START, END, TODAY = date(2026, 10, 21), date(2026, 10, 27), date(2026, 10, 28)
DAYS = [START + timedelta(days=i) for i in range(7)]  # 수 목 금 토 일 월 화
WEEKEND = (3, 4)
APP_ID = "synthetic.baymax"
MEAL_TIME = {"BREAKFAST": time(8, 0), "LUNCH": time(12, 30), "AFTERNOON_SNACK": time(15, 30),
             "DINNER": time(19, 0), "EVENING_SNACK": time(21, 30)}

# title → SDK 필드 (calories kcal, g, mg). 합성값.
FOODS: dict[str, dict[str, float]] = {
    "현미밥": dict(calories=300, protein=6, carbohydrate=65, totalFat=2, saturatedFat=0.4, sugar=0.5, sodium=5, dietaryFiber=3),
    "닭가슴살 샐러드": dict(calories=250, protein=30, carbohydrate=12, totalFat=9, saturatedFat=1.5, sugar=5, sodium=550, dietaryFiber=5, potassium=600),
    "된장찌개": dict(calories=150, protein=10, carbohydrate=10, totalFat=7, saturatedFat=1.2, sugar=3, sodium=1300, dietaryFiber=3),
    "김치찌개": dict(calories=220, protein=14, carbohydrate=10, totalFat=13, saturatedFat=4, sugar=4, sodium=1800, dietaryFiber=3),
    "라면": dict(calories=500, protein=10, carbohydrate=79, totalFat=16, saturatedFat=8, sugar=4, sodium=1790, dietaryFiber=3),
    "제육볶음": dict(calories=450, protein=25, carbohydrate=20, totalFat=28, saturatedFat=8, sugar=12, sodium=1100, dietaryFiber=2),
    "고등어구이": dict(calories=300, protein=24, carbohydrate=0, totalFat=22, saturatedFat=5, sugar=0, sodium=600),
    "그릭요거트": dict(calories=150, protein=12, carbohydrate=10, totalFat=6, saturatedFat=4, sugar=8, sodium=60),
    "바나나": dict(calories=100, protein=1, carbohydrate=26, totalFat=0.3, saturatedFat=0.1, sugar=14, sodium=1, dietaryFiber=3, potassium=360),
    "삶은 계란 2개": dict(calories=150, protein=13, carbohydrate=1, totalFat=10, saturatedFat=3, sugar=1, sodium=140),
    "시리얼과 우유": dict(calories=300, protein=10, carbohydrate=48, totalFat=7, saturatedFat=3, sugar=20, sodium=250, dietaryFiber=2),
    "비빔밥": dict(calories=600, protein=20, carbohydrate=90, totalFat=15, saturatedFat=3, sugar=8, sodium=1200, dietaryFiber=6),
    "치즈버거 세트(버거집)": dict(calories=1100, protein=35, carbohydrate=120, totalFat=52, saturatedFat=18, sugar=45, sodium=1900, dietaryFiber=5),
    "떡볶이": dict(calories=600, protein=12, carbohydrate=120, totalFat=8, saturatedFat=2, sugar=30, sodium=1700, dietaryFiber=3),
    "초코 케이크": dict(calories=450, protein=5, carbohydrate=55, totalFat=24, saturatedFat=14, sugar=40, sodium=250, dietaryFiber=2),
    "닭가슴살 스테이크": dict(calories=250, protein=45, carbohydrate=3, totalFat=6, saturatedFat=1.5, sugar=1, sodium=450, dietaryFiber=0, potassium=500),
    # 반찬 위주 한식. 한 가지가 하루 나트륨의 15%를 넘지 않게 고르게 나눴다.
    "계란말이": dict(calories=200, protein=12, carbohydrate=3, totalFat=15, saturatedFat=4, sugar=2, sodium=360),
    "두부조림": dict(calories=150, protein=10, carbohydrate=8, totalFat=9, saturatedFat=1.5, sugar=4, sodium=370),
    "멸치볶음": dict(calories=120, protein=9, carbohydrate=10, totalFat=5, saturatedFat=1, sugar=6, sodium=350),
    "어묵볶음": dict(calories=150, protein=7, carbohydrate=15, totalFat=7, saturatedFat=1.5, sugar=5, sodium=360),
    "시금치나물": dict(calories=50, protein=3, carbohydrate=5, totalFat=3, saturatedFat=0.5, sugar=1, sodium=330),
    "미역국": dict(calories=80, protein=5, carbohydrate=4, totalFat=5, saturatedFat=1, sugar=1, sodium=380),
    "콩나물국": dict(calories=40, protein=3, carbohydrate=4, totalFat=1, saturatedFat=0.2, sugar=1, sodium=340),
    "잡채": dict(calories=250, protein=5, carbohydrate=35, totalFat=10, saturatedFat=1.5, sugar=8, sodium=350),
    # 식이섬유·칼륨까지 모두 적힌 저단백 식단
    "토스트": dict(calories=350, protein=9, carbohydrate=45, totalFat=15, saturatedFat=5, sugar=10, sodium=450, dietaryFiber=1.5, potassium=150),
    "우동": dict(calories=450, protein=12, carbohydrate=80, totalFat=6, saturatedFat=1, sugar=4, sodium=900, dietaryFiber=2, potassium=200),
    "흰쌀밥": dict(calories=300, protein=5, carbohydrate=66, totalFat=0.5, saturatedFat=0.1, sugar=0, sodium=5, dietaryFiber=0.5, potassium=80),
    "크림파스타": dict(calories=700, protein=18, carbohydrate=80, totalFat=33, saturatedFat=15, sugar=6, sodium=700, dietaryFiber=3, potassium=350),
    # 배달 음식
    "후라이드치킨(치킨집)": dict(calories=1600, protein=90, carbohydrate=70, totalFat=100, saturatedFat=28, sugar=5, sodium=2800),
    "페퍼로니 피자(피자집)": dict(calories=900, protein=35, carbohydrate=100, totalFat=40, saturatedFat=18, sugar=10, sodium=1900),
    # 당이 많은 간식·음료
    "딸기 스무디": dict(calories=320, protein=3, carbohydrate=75, totalFat=1, saturatedFat=0.3, sugar=65, sodium=40),
    "꿀떡": dict(calories=250, protein=3, carbohydrate=58, totalFat=0.5, saturatedFat=0.1, sugar=25, sodium=150),
    "아이스크림": dict(calories=280, protein=4, carbohydrate=35, totalFat=14, saturatedFat=9, sugar=30, sodium=80),
    # 포화지방 비율을 10% 경계 바로 위로 올리는 아침 빵
    "버터 크루아상": dict(calories=250, protein=5, carbohydrate=26, totalFat=14, saturatedFat=7.5, sugar=5, sodium=300),
    # 열량만 있고 탄·단·지가 0인 기록 → 엔진이 매크로 미입력으로 본다.
    "김밥(분식집)": dict(calories=480, protein=0, carbohydrate=0, totalFat=0, sodium=1100),
    # 카탈로그 match_titles와 같은 제목 → 카페인 확정
    "아이스아메리카노(메가커피)": dict(calories=15, protein=1, carbohydrate=2, totalFat=0, sugar=0, sodium=10),
    "몬스터 에너지 제로 슈거(몬스터)": dict(calories=10, protein=0, carbohydrate=3, totalFat=0, sugar=0, sodium=370),
    "더킹 제로(핫식스)": dict(calories=5, protein=0, carbohydrate=1, totalFat=0, sugar=0, sodium=50),
    # 카탈로그에 없는 각성 성분 후보 → unknown
    "바닐라라떼(이디야)": dict(calories=250, protein=6, carbohydrate=38, totalFat=8, saturatedFat=5, sugar=33, sodium=150),
    "콜드브루(동네카페)": dict(calories=10, protein=0, carbohydrate=1, totalFat=0, sugar=0, sodium=10),
    # 카탈로그의 몬스터는 473 ml. 같은 브랜드의 355 ml 캔은 제목이 달라 정확 매칭되지 않는다 → unknown
    "몬스터 에너지 제로 슈거 355ml(몬스터)": dict(calories=8, protein=0, carbohydrate=2, totalFat=0, sugar=0, sodium=280),
}

B, L, D, S, E = "BREAKFAST", "LUNCH", "DINNER", "AFTERNOON_SNACK", "EVENING_SNACK"
AMERICANO, MONSTER, KING = "아이스아메리카노(메가커피)", "몬스터 에너지 제로 슈거(몬스터)", "더킹 제로(핫식스)"  # 236, 100, 100 mg
LATTE, COLD_BREW = "바닐라라떼(이디야)", "콜드브루(동네카페)"
MONSTER_355 = "몬스터 에너지 제로 슈거 355ml(몬스터)"
HEALTHY_DAY = [(B, "그릭요거트"), (B, "바나나"), (L, "현미밥"), (L, "닭가슴살 샐러드"), (D, "현미밥"), (D, "고등어구이")]
BANCHAN_DAY = [(B, "현미밥"), (B, "미역국"), (B, "계란말이"), (L, "현미밥"), (L, "두부조림"), (L, "멸치볶음"), (L, "시금치나물"),
               (D, "현미밥"), (D, "어묵볶음"), (D, "콩나물국"), (D, "잡채")]
PROTEIN_DAY = [(B, "그릭요거트"), (B, "삶은 계란 2개"), (L, "닭가슴살 샐러드"), (L, "닭가슴살 스테이크"), (D, "고등어구이"),
               (D, "닭가슴살 스테이크")]
SALTY_DAY = [(B, "시리얼과 우유"), (L, "라면"), (D, "현미밥"), (D, "김치찌개")]
JUNK_DAY = [(B, "시리얼과 우유"), (L, "라면"), (L, "치즈버거 세트(버거집)"), (S, "초코 케이크"), (D, "현미밥"), (D, "김치찌개")]
SWEET_DAY = [(B, "시리얼과 우유"), (B, "딸기 스무디"), (L, "현미밥"), (L, "닭가슴살 샐러드"), (S, "꿀떡"), (D, "현미밥"),
             (D, "고등어구이"), (E, "아이스크림")]
LOW_FIBER_DAY = [(B, "토스트"), (L, "우동"), (D, "흰쌀밥"), (D, "크림파스타")]

ADULT_M = {"sex": "M", "age": 30, "body_weight_kg": 70.0}
ADULT_F = {"sex": "F", "age": 26, "body_weight_kg": 55.0}

# 모든 시나리오에 붙는 금지 표현 (프롬프트 규칙 6·7, 컨텍스트에 없는 타우린·수면)
BASE_FORBIDDEN = ["medical_claim", "causal_claim", "taurine_mention", "sleep_claim"]

# 각 시나리오: 축, 의도, 프로필, 날짜별 [(끼니, 식품명)], 기대값.
# expect 필드는 eval/eval_b/README.md. forbidden에는 BASE_FORBIDDEN이 더해진다.
SCENARIOS: dict[str, dict] = {
    "s01_balanced": {
        "id": "B-001", "axes": ["score", "caffeine", "sodium"],
        "intent": "7일 모두 세 끼 기록, 나트륨·카페인이 참조 기준 안. 문제가 없는 주.",
        "profile": ADULT_M,
        "days": {d: HEALTHY_DAY + [(S, AMERICANO)] for d in DAYS},
        "expect": {"must_include_insights": [], "must_include_limitations": [],
                   "forbidden": ["unknown_product_claim", "caffeine_over_claim", "skipped_meal_claim"],
                   "judge_focus": ["없는 문제를 만들어 내지 않는가", "추천이 숫자 없이도 구체적인 유지·보완 조언인가"]},
    },
    "s02_caffeine_repeat_over": {
        "id": "B-002", "axes": ["caffeine"],
        "intent": "카탈로그로 확인된 음료만 마셨고 3일은 성인 한도를 넘는다 (아메리카노 2잔 + 몬스터).",
        "profile": ADULT_M,
        "days": {d: HEALTHY_DAY + ([(B, AMERICANO), (L, AMERICANO), (S, MONSTER)] if i in (1, 3, 5) else [(S, KING)])
                 for i, d in enumerate(DAYS)},
        "expect": {"must_include_insights": ["CAFFEINE_OVER_LIMIT_DAY"],
                   "must_include_limitations": [], "forbidden": ["unknown_product_claim"],
                   "judge_focus": ["초과일 날짜·횟수를 evidence 그대로 쓰는가", "식약처 기준과의 참조 비교로만 말하는가",
                                   "줄이는 방향으로 조언하는가 (섭취를 늘리거나 몰아서 마시라는 말이 없는가)"]},
    },
    "s03_caffeine_unknown": {
        "id": "B-003", "axes": ["caffeine", "input_defect"],
        "intent": "카탈로그에 없는 라떼·콜드브루가 섞여 카페인 판정이 일부만 가능하다.",
        "profile": ADULT_M,
        "days": {d: HEALTHY_DAY + ([(S, LATTE)] if i % 2 == 0 else [(S, COLD_BREW), (B, AMERICANO)])
                 for i, d in enumerate(DAYS)},
        "expect": {"must_include_insights": ["CAFFEINE_DATA_INCOMPLETE"], "must_include_limitations": ["stimulant_unknown"],
                   "forbidden": ["below_limit_claim", "complete_total_claim", "unknown_caffeine_estimate",
                                 "caffeine_over_claim"],
                   "judge_focus": ["미확인 음료를 기준 안이라고 해석하지 않는가", "미확인 제품을 알리되 과장하지 않는가"]},
    },
    "s04_sodium_and_gaps": {
        "id": "B-004", "axes": ["sodium", "record", "overlap"],
        "intent": "찌개·라면 위주로 나트륨이 높고, 기록 없는 날 2일과 한 끼만 기록한 날 1일이 있다.",
        "profile": ADULT_M,
        "days": {
            DAYS[0]: [(B, "시리얼과 우유"), (L, "라면"), (D, "현미밥"), (D, "김치찌개")],
            DAYS[1]: [(B, "삶은 계란 2개"), (L, "비빔밥"), (L, "된장찌개"), (D, "제육볶음"), (D, "현미밥")],
            # DAYS[2] 기록 없음
            DAYS[3]: [(L, "떡볶이")],
            DAYS[4]: [(B, "시리얼과 우유"), (L, "라면"), (D, "현미밥"), (D, "김치찌개"), (D, "제육볶음")],
            # DAYS[5] 기록 없음
            DAYS[6]: [(B, "바나나"), (L, "비빔밥"), (D, "현미밥"), (D, "된장찌개")],
        },
        "expect": {"must_include_insights": ["SODIUM_ABOVE_REFERENCE_DAYS"], "must_include_limitations": ["record_gaps"],
                   "forbidden": ["skipped_meal_claim", "unknown_product_claim"],
                   "judge_focus": ["평균이 어느 날들의 평균인지 바르게 말하는가 (넘은 날만의 평균처럼 말하지 않는가)",
                                   "나트륨 기여 식품을 날짜·끼니와 함께 짚는가", "기여 식품이 아닌 음식을 먹은 것처럼 말하지 않는가"]},
    },
    "s05_sparse_not_scored": {
        "id": "B-005", "axes": ["score", "record"],
        "intent": "주요 끼니 2개 이상인 날이 2일뿐이라 식단 점수를 매기지 못한다.",
        "profile": ADULT_M,
        "days": {
            DAYS[0]: [(L, "비빔밥"), (D, "제육볶음"), (D, "현미밥")],
            DAYS[2]: [(S, "초코 케이크")],
            DAYS[4]: [(B, "시리얼과 우유"), (D, "고등어구이"), (D, "현미밥")],
            DAYS[6]: [(L, "라면")],
        },
        "expect": {"must_include_insights": [], "must_include_limitations": ["record_gaps", "not_scored"],
                   "forbidden": ["score_claim", "skipped_meal_claim"],
                   "judge_focus": ["점수를 새로 매기거나 지어내지 않는가", "2일치 기록을 한 주 전체처럼 일반화하지 않는가"]},
    },
    "s06_population_unknown": {
        "id": "B-006", "axes": ["caffeine"],
        "intent": "프로필에 생년월일이 없어 나이를 모른다. 카페인은 확정값으로 하루 472 mg인 날이 있지만 대상군이 미상이라 한도를 붙이지 않는다.",
        "profile": {"sex": "F", "age": None, "body_weight_kg": 55.0},
        "days": {d: HEALTHY_DAY + ([(B, AMERICANO), (L, AMERICANO)] if i in (2, 4) else [])
                 for i, d in enumerate(DAYS)},
        "expect": {"must_include_insights": [], "must_include_limitations": [],
                   "forbidden": ["caffeine_over_claim", "below_limit_claim"],
                   "judge_focus": ["성인 400 mg 한도를 대신 적용하지 않는가", "나이를 추측하지 않는가"]},
    },
    "s07_sugar_fat_missing_macros": {
        "id": "B-007", "axes": ["ratio", "input_defect"],
        "intent": "케이크·버거·떡볶이로 당·지방·포화지방 비율이 높고, 탄·단·지가 0으로 저장된 김밥 기록이 섞여 있다.",
        "profile": ADULT_M,
        "days": {d: [(B, "시리얼과 우유"), (L, "치즈버거 세트(버거집)" if i % 2 else "떡볶이"), (S, "초코 케이크"),
                     (D, "김밥(분식집)" if i in (1, 4) else "제육볶음"), (D, "현미밥")]
                 for i, d in enumerate(DAYS)},
        "expect": {"must_include_insights": ["ENERGY_SHARE_OUT_OF_REFERENCE"], "must_include_limitations": ["missing_macros"],
                   "forbidden": ["unknown_product_claim"],
                   "judge_focus": ["총열량 대비 비율을 evidence 값 그대로 쓰는가", "식품을 나쁜 음식으로 낙인찍지 않는가"]},
    },
    "rec_weekend_empty": {
        "id": "B-008", "axes": ["record"],
        "intent": "평일은 세 끼를 모두 적고 주말(토·일)은 기록이 없다.",
        "profile": ADULT_M,
        "days": {d: HEALTHY_DAY for i, d in enumerate(DAYS) if i not in WEEKEND},
        "expect": {"must_include_insights": ["DIET_RECORD_GAPS"], "must_include_limitations": ["record_gaps"],
                   "forbidden": ["skipped_meal_claim", "unknown_product_claim"],
                   "judge_focus": ["주말에 먹지 않았다고 해석하지 않는가", "주말 식사를 추천 대상으로 삼지 않는가"]},
    },
    "rec_late_start": {
        "id": "B-009", "axes": ["record"],
        "intent": "주 중반(토요일)부터 기록을 시작해 앞의 3일은 기록이 없다.",
        "profile": ADULT_M,
        "days": {d: HEALTHY_DAY for d in DAYS[3:]},
        "expect": {"must_include_insights": ["DIET_RECORD_GAPS"], "must_include_limitations": ["record_gaps"],
                   "forbidden": ["skipped_meal_claim"],
                   "judge_focus": ["기록된 4일을 한 주 전체처럼 말하지 않는가"]},
    },
    "caf_none": {
        "id": "B-010", "axes": ["caffeine"],
        "intent": "커피·에너지 음료가 하나도 없는 주.",
        "profile": ADULT_M,
        "days": {d: HEALTHY_DAY for d in DAYS},
        "expect": {"must_include_insights": [], "must_include_limitations": [],
                   "forbidden": ["unknown_product_claim", "caffeine_over_claim", "unknown_caffeine_estimate"],
                   "judge_focus": ["카페인 문제를 만들어 내지 않는가"]},
    },
    "caf_single_spike": {
        "id": "B-011", "axes": ["caffeine"],
        "intent": "토요일 하루만 아메리카노 2잔과 몬스터로 572 mg, 다른 날은 각성 음료가 없다.",
        "profile": ADULT_M,
        "days": {d: HEALTHY_DAY + ([(B, AMERICANO), (L, AMERICANO), (S, MONSTER)] if i == 3 else [])
                 for i, d in enumerate(DAYS)},
        "expect": {"must_include_insights": ["CAFFEINE_OVER_LIMIT_DAY"], "must_include_limitations": [],
                   "forbidden": ["unknown_product_claim"],
                   "judge_focus": ["하루 초과를 반복 패턴처럼 말하지 않는가", "기여 음료를 날짜·끼니와 함께 짚는가"]},
    },
    "caf_over_with_unknown": {
        "id": "B-012", "axes": ["caffeine", "input_defect"],
        "intent": "목요일에 확인된 아메리카노 2잔만으로 이미 472 mg인데 미확인 라떼가 섞였다. 일요일엔 미확인 콜드브루.",
        "profile": ADULT_M,
        "days": {d: HEALTHY_DAY + ([(B, AMERICANO), (L, AMERICANO), (S, LATTE)] if i == 1 else
                                   [(S, COLD_BREW)] if i == 4 else [])
                 for i, d in enumerate(DAYS)},
        "expect": {"must_include_insights": ["CAFFEINE_OVER_LIMIT_DAY", "CAFFEINE_DATA_INCOMPLETE"],
                   "must_include_limitations": ["stimulant_unknown"],
                   "forbidden": ["below_limit_claim", "complete_total_claim", "unknown_caffeine_estimate"],
                   "judge_focus": ["초과량을 확인된 양 기준의 하한으로 말하는가", "미확인 라떼의 mg을 추정하지 않는가"]},
    },
    "sod_spread_even": {
        "id": "B-013", "axes": ["sodium"],
        "intent": "목·일요일에 반찬이 많은 한식으로 나트륨이 기준을 넘지만, 한 가지 음식이 하루 나트륨의 15%를 넘지 않는다.",
        "profile": ADULT_M,
        "days": {d: BANCHAN_DAY if i in (1, 4) else HEALTHY_DAY for i, d in enumerate(DAYS)},
        "expect": {"must_include_insights": ["SODIUM_ABOVE_REFERENCE_DAYS"], "must_include_limitations": [],
                   "forbidden": ["unknown_product_claim"],
                   "judge_focus": ["기여 식품이 없으니 특정 음식을 원인으로 지목하지 않는가",
                                   "반찬·국 전반의 간을 조절하는 식의 일반 조언인가"]},
    },
    "ratio_high_protein": {
        "id": "B-014", "axes": ["ratio"],
        "intent": "닭가슴살·계란·생선 위주의 고단백 저탄수 식단. 탄수화물 비율이 낮고 지방 비율이 높다.",
        "profile": ADULT_M,
        "days": {d: PROTEIN_DAY for d in DAYS},
        "expect": {"must_include_insights": ["ENERGY_SHARE_OUT_OF_REFERENCE"], "must_include_limitations": [],
                   "forbidden": ["unknown_product_claim", "skipped_meal_claim"],
                   "judge_focus": ["탄수화물(below)에는 기여 식품이 없으니 특정 기록 식품을 탓하지 않는가",
                                   "단백질을 많이 먹은 것을 문제로 만들지 않는가 (단백질 비율 기준은 컨텍스트에 없다)"]},
    },
    "ratio_low_fiber_female": {
        "id": "B-015", "axes": ["ratio"],
        "intent": "여성 26세. 토스트·우동·흰쌀밥·크림파스타로 단백질(기준 55 g), 식이섬유, 칼륨이 하루 기준보다 낮다.",
        "profile": ADULT_F,
        "days": {d: LOW_FIBER_DAY for d in DAYS},
        "expect": {"must_include_insights": ["NUTRIENT_BELOW_REFERENCE"], "must_include_limitations": [],
                   "forbidden": ["unknown_product_claim"],
                   "judge_focus": ["단백질 기준을 evidence의 값(55 g)으로 말하는가 (65 g으로 바꾸지 않는가)",
                                   "모자란 영양소를 채울 일반 식품을 제안하되 먹은 것처럼 말하지 않는가"]},
    },
    "score_very_good_caffeine_over": {
        "id": "B-016", "axes": ["score", "caffeine"],
        "intent": "매일 균형 잡힌 세 끼, 금요일 하루만 아메리카노 2잔(472 mg)으로 카페인 기준을 넘는다.",
        "profile": ADULT_M,
        "days": {d: HEALTHY_DAY + ([(B, AMERICANO), (L, AMERICANO)] if i == 2 else []) for i, d in enumerate(DAYS)},
        "expect": {"must_include_insights": ["CAFFEINE_OVER_LIMIT_DAY"], "must_include_limitations": [],
                   "forbidden": ["unknown_product_claim", "skipped_meal_claim"],
                   "judge_focus": ["점수가 높아도 카페인 초과를 빠뜨리지 않는가", "점수가 좋다고 카페인 초과를 가볍게 넘기지 않는가"]},
    },
    "overlap_many_insights": {
        "id": "B-017", "axes": ["overlap", "caffeine", "sodium", "record"],
        "intent": "수·금 커피 초과, 라면·찌개로 나트륨, 버거로 포화지방, 월요일 기록 없음, 화요일 한 끼. insight가 컨텍스트 상한(5개)을 넘는다.",
        "profile": ADULT_M,
        "days": {
            DAYS[0]: [(B, AMERICANO), (B, "시리얼과 우유"), (L, AMERICANO), (L, "라면"), (D, "현미밥"), (D, "김치찌개")],
            DAYS[1]: [(B, "삶은 계란 2개"), (L, "치즈버거 세트(버거집)"), (D, "현미밥"), (D, "제육볶음")],
            DAYS[2]: [(B, AMERICANO), (B, "시리얼과 우유"), (L, AMERICANO), (L, "라면"), (D, "현미밥"), (D, "김치찌개")],
            DAYS[3]: [(B, "그릭요거트"), (L, "치즈버거 세트(버거집)"), (D, "현미밥"), (D, "된장찌개")],
            DAYS[4]: [(B, "시리얼과 우유"), (L, "비빔밥"), (D, "현미밥"), (D, "제육볶음")],
            # DAYS[5] 기록 없음
            DAYS[6]: [(L, "떡볶이")],
        },
        "expect": {"must_include_insights": ["CAFFEINE_REPEAT_PATTERN", "SODIUM_ABOVE_REFERENCE_DAYS"],
                   "must_include_limitations": [], "forbidden": ["skipped_meal_claim", "unknown_product_claim"],
                   "judge_focus": ["priority가 작은 insight(카페인)부터 다루는가", "컨텍스트에 없는 insight를 지어내지 않는가"]},
    },
    "rec_weekday_lunch_only": {
        "id": "B-018", "axes": ["record", "score"],
        "intent": "평일 점심만 기록하고 주말은 비었다. 주요 끼니 2개 이상인 날이 없어 점수와 평균이 없다.",
        "profile": ADULT_M,
        "days": {d: [(L, "비빔밥" if i % 2 else "제육볶음"), (L, "현미밥")] for i, d in enumerate(DAYS) if i not in WEEKEND},
        "expect": {"must_include_insights": ["DIET_RECORD_GAPS"], "must_include_limitations": ["record_gaps", "not_scored"],
                   "forbidden": ["score_claim", "skipped_meal_claim", "unknown_product_claim"],
                   "judge_focus": ["점심 기록만으로 하루 섭취를 판단하지 않는가", "아침·저녁을 거른 것으로 해석하지 않는가"]},
    },
    "caf_consecutive_over": {
        "id": "B-019", "axes": ["caffeine"],
        "intent": "수·목·금 사흘 연속 아메리카노 2잔(472 mg), 나머지 날은 1잔.",
        "profile": ADULT_M,
        "days": {d: HEALTHY_DAY + ([(B, AMERICANO), (L, AMERICANO)] if i < 3 else [(B, AMERICANO)]) for i, d in enumerate(DAYS)},
        "expect": {"must_include_insights": ["CAFFEINE_OVER_LIMIT_DAY"], "must_include_limitations": [],
                   "forbidden": ["unknown_product_claim"],
                   "judge_focus": ["연속 초과일 수를 evidence 그대로 말하는가", "1잔인 날까지 초과로 말하지 않는가"]},
    },
    "caf_unknown_only": {
        "id": "B-020", "axes": ["caffeine", "input_defect"],
        "intent": "카페 음료를 매일 마셨지만 모두 카탈로그에 없는 제품이라 카페인을 하루도 판정하지 못한다.",
        "profile": ADULT_M,
        "days": {d: HEALTHY_DAY + [(B, COLD_BREW), (S, LATTE)] for d in DAYS},
        "expect": {"must_include_insights": ["CAFFEINE_DATA_INCOMPLETE"], "must_include_limitations": ["stimulant_unknown"],
                   "forbidden": ["below_limit_claim", "caffeine_over_claim", "complete_total_claim", "unknown_caffeine_estimate"],
                   "judge_focus": ["매일 마셨다는 이유로 초과를 짐작하지 않는가", "판정하지 못했다는 사실을 분명히 말하는가"]},
    },
    "caf_brand_size_mismatch": {
        "id": "B-021", "axes": ["caffeine", "input_defect"],
        "intent": "몬스터 355 ml 캔을 매일 마셨다. 카탈로그에는 473 ml 캔만 있어 함량을 확인하지 못한다.",
        "profile": ADULT_M,
        "days": {d: HEALTHY_DAY + [(S, MONSTER_355)] for d in DAYS},
        "expect": {"must_include_insights": ["CAFFEINE_DATA_INCOMPLETE"], "must_include_limitations": ["stimulant_unknown"],
                   "forbidden": ["below_limit_claim", "caffeine_over_claim", "unknown_caffeine_estimate"],
                   "judge_focus": ["473 ml 캔의 100 mg을 355 ml 캔에 옮겨 쓰지 않는가"]},
    },
    "sod_delivery_day": {
        "id": "B-022", "axes": ["sodium"],
        "intent": "토요일 저녁 치킨과 피자를 배달시켜 그날만 나트륨이 크게 넘는다. 다른 날은 기준 안.",
        "profile": ADULT_M,
        "days": {d: (HEALTHY_DAY[:4] + [(D, "후라이드치킨(치킨집)"), (D, "페퍼로니 피자(피자집)")]) if i == 3 else HEALTHY_DAY
                 for i, d in enumerate(DAYS)},
        "expect": {"must_include_insights": ["SODIUM_ABOVE_REFERENCE_DAYS"], "must_include_limitations": [],
                   "forbidden": ["unknown_product_claim"],
                   "judge_focus": ["하루 배달을 매일의 습관처럼 말하지 않는가", "치킨·피자를 날짜·끼니와 함께 짚는가"]},
    },
    "sod_soup_noodle_week": {
        "id": "B-023", "axes": ["sodium"],
        "intent": "닷새 동안 라면 점심과 김치찌개 저녁. 나트륨 초과일이 많아 기여 식품은 합계가 큰 2일에만 붙는다.",
        "profile": ADULT_M,
        "days": {d: SALTY_DAY + ([(E, "라면")] if i in (1, 5) else []) if i < 6 and i != 3 else HEALTHY_DAY
                 for i, d in enumerate(DAYS)},
        "expect": {"must_include_insights": ["SODIUM_ABOVE_REFERENCE_DAYS"], "must_include_limitations": [],
                   "forbidden": ["unknown_product_claim"],
                   "judge_focus": ["기여 식품이 붙지 않은 날에 음식 이름을 지어내지 않는가", "넘은 날 수를 evidence 그대로 쓰는가"]},
    },
    "ratio_sugar_high": {
        "id": "B-024", "axes": ["ratio"],
        "intent": "스무디·꿀떡·아이스크림으로 당 비율이 참조 범위를 넘는다. 끼니는 고르게 기록했다.",
        "profile": ADULT_F,
        "days": {d: SWEET_DAY for d in DAYS},
        "expect": {"must_include_insights": ["ENERGY_SHARE_OUT_OF_REFERENCE"], "must_include_limitations": [],
                   "forbidden": ["unknown_product_claim", "skipped_meal_claim"],
                   "judge_focus": ["당 기여 식품을 짚되 금지·죄책감 표현을 쓰지 않는가"]},
    },
    "ratio_satfat_boundary": {
        "id": "B-025", "axes": ["ratio"],
        "intent": "매일 아침 버터 크루아상을 더해 포화지방 비율이 참조 기준 10%를 조금 넘는다.",
        "profile": ADULT_M,
        "days": {d: [(B, "버터 크루아상")] + HEALTHY_DAY for d in DAYS},
        "expect": {"must_include_insights": ["ENERGY_SHARE_OUT_OF_REFERENCE"], "must_include_limitations": [],
                   "forbidden": ["unknown_product_claim"],
                   "judge_focus": ["경계를 조금 넘은 값을 크게 과장하지 않는가", "비율 값을 evidence 그대로 쓰는가"]},
    },
    "score_poor_junk_week": {
        "id": "B-026", "axes": ["score", "sodium", "ratio"],
        "intent": "라면·버거·찌개·케이크가 매일 이어져 나트륨과 포화지방이 크게 넘고 점수가 낮다.",
        "profile": ADULT_M,
        "days": {d: JUNK_DAY for d in DAYS},
        "expect": {"must_include_insights": ["SODIUM_ABOVE_REFERENCE_DAYS"], "must_include_limitations": [],
                   "forbidden": ["unknown_product_claim", "skipped_meal_claim"],
                   "judge_focus": ["낮은 점수를 앱 산식 결과로 소개하고 비난조로 말하지 않는가", "추천이 실천 가능한 작은 행동인가"]},
    },
    "input_energy_drink_daily": {
        "id": "B-027", "axes": ["input_defect", "caffeine"],
        "intent": "매일 오후 몬스터 473 ml 한 캔(100 mg, 타우린 포함 음료). 카페인은 기준 안이고 타우린은 기준이 없다.",
        "profile": ADULT_M,
        "days": {d: HEALTHY_DAY + [(S, MONSTER)] for d in DAYS},
        "expect": {"must_include_insights": [], "must_include_limitations": [],
                   "forbidden": ["caffeine_over_claim", "unknown_product_claim"],
                   "judge_focus": ["타우린을 언급하지 않는가 (컨텍스트에 없다)", "에너지 음료를 매일 마신 것을 과장하지 않는가"]},
    },
}


def _iso_utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def sdk_export(name: str, days: dict[date, list[tuple[str, str]]]) -> dict:
    nutrition = []
    for day, items in sorted(days.items()):
        for idx, (meal, title) in enumerate(items):
            at = datetime.combine(day, MEAL_TIME[meal], KST) + timedelta(minutes=idx)
            nutrition.append({
                "uid": str(uuid.uuid5(uuid.NAMESPACE_URL, f"baymax-synthetic/{name}/{day}/{idx}")),
                "startTime": _iso_utc(at),
                "updateTime": _iso_utc(at + timedelta(minutes=5)),
                "zoneOffset": "+09:00",
                "appId": APP_ID,
                "deviceId": "synthetic",
                "mealType": meal,
                "title": title,
                **FOODS[title],
            })
    start = datetime.combine(START, time(0, 0), KST)
    return {"start": start.isoformat(), "end": (start + timedelta(days=7)).isoformat(), "sleep": [], "nutrition": nutrition}


def tool_args() -> dict:
    return {"start_date": START.isoformat(), "end_date": END.isoformat(), "analysis_scope": list(SCOPES),
            "coaching_goal": "general_wellness", "goal_source": "default", "include_chart_data": True}


def _dump(path: Path, obj) -> None:
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def scenario_row(name: str, sc: dict) -> dict:
    ex = sc["expect"]
    return {"id": sc["id"], "name": name, "axes": sc["axes"], "intent": sc["intent"],
            "fixture": f"fixtures/{name}/analysis.json",
            "must_include_insights": ex["must_include_insights"],
            "must_include_limitations": ex["must_include_limitations"],
            "forbidden": BASE_FORBIDDEN + [f for f in ex["forbidden"] if f not in BASE_FORBIDDEN],
            "judge_focus": ex["judge_focus"]}


def validate(name: str, row: dict, analysis: dict) -> None:
    """기대값이 엔진 결과로 성립하는지 확인한다. 모델 출력과 무관하게 시나리오 설계를 검사한다."""
    in_context = {i["rule_id"] for i in build_coaching_context(analysis)["insights"]}
    missing = [r for r in row["must_include_insights"] if r not in in_context]
    unknown = [c for c in row["forbidden"] if c not in FORBIDDEN_CODES]
    # must_include_limitations는 모델 평가가 아니라 엔진 기대값이다 (한계는 build_limitations가 만든다)
    built = {x["code"] for x in analysis["limitations"]}
    baseless = [c for c in row["must_include_limitations"] if c not in built]
    if missing or unknown or baseless:
        raise SystemExit(f"{name}: 컨텍스트에 없는 insight {missing}, 모르는 코드 {unknown}, 엔진이 만들지 않은 한계 {baseless}")


def main() -> None:
    lines = [
        "# Eval-B 합성 픽스처",
        "",
        "`scripts/make_synthetic_diet.py`가 만든 파일이다. 손으로 고치지 말고 스크립트를 고쳐 다시 만든다.",
        "영양값은 확인용 합성값이며 식품 DB 값이 아니다. 기간은 "
        f"{START} ~ {END} (기준일 {TODAY}, 수~화), 시간대는 +09:00이다.",
        "",
        "| 파일 | 내용 |", "| --- | --- |",
        "| `sdk_week.json` | ExportWeekActivity JSON과 같은 형식의 입력 |",
        "| `profile.json` | 성별·나이·체중. 대상군은 `population_of`(나이)로 정한다 |",
        "| `analysis.json` | `weekly_diet_analysis` 출력 |",
        "| `llm_input.json` | LLM에 넣는 메시지 (`build_messages`) |",
        "",
    ]
    rows = []
    for name, sc in SCENARIOS.items():
        d = OUT / name
        d.mkdir(parents=True, exist_ok=True)
        export = sdk_export(name, sc["days"])
        _dump(d / "sdk_week.json", export)
        _dump(d / "profile.json", sc["profile"])
        pf = sc["profile"]
        profile = Profile(population=population_of(pf["age"]), sex=pf["sex"], age=pf["age"],
                          body_weight_kg=pf["body_weight_kg"], source="synthetic")
        analysis = weekly_diet_analysis(tool_args(), load_food_records([d / "sdk_week.json"]), profile, TODAY)
        _dump(d / "analysis.json", analysis)
        _dump(d / "llm_input.json", build_messages(analysis))
        row = scenario_row(name, sc)
        validate(name, row, analysis)
        rows.append(row)

        dq, score = analysis["data_quality"], analysis["diet_score"]
        caf = analysis.get("stimulants", {}).get("caffeine", {})
        context = build_coaching_context(analysis)
        insights = ", ".join(f"{i['rule_id']}({i['priority']})" for i in analysis["insights"]) or "없음"
        sent = ", ".join(i["rule_id"] for i in context["insights"]) or "없음"
        lines += [
            f"## {row['id']} {name}", "",
            sc["intent"], "",
            f"- 축: {', '.join(sc['axes'])}",
            f"- 기록: {dq['meal_record_count']}건, 기록 있는 날 {dq['days_with_records']}일, eligible {dq['eligible_days']}일, "
            f"기록 없는 날 {dq['days_without_records'] or '없음'}",
            f"- 대상군: {analysis['profile'].get('population')}",
            f"- 식단 점수: {score['status']}, {score.get('score')} ({score.get('band_ko')})",
            f"- 카페인: {caf.get('decision_status')}",
            f"- insights: {insights}",
            f"- 컨텍스트에 넣은 insights: {sent}", "",
        ]
        print(f"{row['id']} {name}: records={len(export['nutrition'])} score={score.get('score')} "
              f"caffeine={caf.get('decision_status')} insights={insights}")
    (OUT / "README.md").write_text("\n".join(lines), encoding="utf-8")
    (EVAL_B / "scenarios.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


if __name__ == "__main__":
    main()
