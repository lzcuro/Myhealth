"""Eval-B 현실형 시나리오 R-001 ~ R-100. R-006 ~ R-040은 realistic_scenarios.py, R-041 ~ R-100은 realistic_scenarios_60.py에 있다.

make_synthetic_diet.py와 같은 형식(sdk_week.json, profile.json, analysis.json, llm_input.json)을
eval/eval_b/drafts/<이름>/ 에 쓰고, 기대값은 drafts/scenarios.jsonl에, drafts/README.md에는 하루 열량·끼니·엔진 결과를 요약한다.

현실성 조건 (사용자 요청, 2026-11-03)
- 기록된 날의 총열량 1500 ~ 3000 kcal
- 주요 끼니(아침·점심·저녁) 1~3개, 하루 1끼 이상은 반드시 먹는다 (7일 모두 기록)
- 프로필은 20~30대 남성으로 고정 (사용자 결정, 2026-11-03)
- 메뉴는 다양하게, 반복은 실제처럼 몇 가지 단골 메뉴만. 주간 메뉴 15개 이상, 같은 식단의 날은 없다
- 기록이 빠진 시나리오(partial)는 기록된 양이 적으므로 1,500 kcal 미만과 주요 끼니 0개를 허용한다 (사용자 결정, 2026-11-04)
- 식품명은 삼성 헬스(FatSecret) 표기 "이름(브랜드)". 브랜드 식품은 식이섬유·칼륨이 대개 비어 있다

영양값은 실제 기록(2026-10-21 ~ 27)에 있던 식품은 그 값을, 나머지는 상식 범위의 합성값을 쓴다. 식품 DB 값이 아니다.
열량·탄단지·포화지방·당·나트륨은 결측 없이 채운다. 각성 음료는 카탈로그에 식품명이 연결된 것만 쓴다 (사용자 결정, 2026-11-10).

예:
  .venv/bin/python scripts/make_realistic_drafts.py
"""

from __future__ import annotations

import sys
from collections import Counter
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

import make_synthetic_diet as base  # noqa: E402
import realistic_scenarios as extra  # noqa: E402
import realistic_scenarios_60 as extra60  # noqa: E402
from baymax.agent.coaching import build_coaching_context, build_messages  # noqa: E402
from baymax.etl.samsung_profile import population_of  # noqa: E402
from baymax.etl.samsung_sdk import load_food_records  # noqa: E402
from baymax.skills.diet import weekly_diet_analysis  # noqa: E402
from baymax.skills.diet.schema import Profile  # noqa: E402

OUT = base.EVAL_B / "drafts"
DAYS = base.DAYS  # 10-21(수) ~ 10-27(화)
B, L, D, S, E = base.B, base.L, base.D, base.S, base.E
MAIN = (B, L, D)
KCAL_RANGE = (1500, 3000)
MIN_MENUS = 15
MEAL_CODE = {"B": B, "L": L, "D": D, "S": S, "E": E}


def f(kcal, p, c, fat, sat=None, sugar=None, na=None, fiber=None, k=None) -> dict[str, float]:
    row = {"calories": kcal, "protein": p, "carbohydrate": c, "totalFat": fat, "saturatedFat": sat, "sugar": sugar,
           "sodium": na, "dietaryFiber": fiber, "potassium": k}
    return {key: v for key, v in row.items() if v is not None}


FOODS: dict[str, dict[str, float]] = {
    # 실제 기록에 있던 식품 (값도 실제 기록 그대로)
    "베네틴 플랜트 프로틴 쉐이크 아이솔레이트 곡물맛(더베네푸드)": f(115, 20, 6, 1.5, 0.8, 2, 240),
    "닭가슴살 브리또(한끼의품격)": f(325, 17, 45, 9, 3.8, 2, 457, 1),
    "안심폭탄볶음밥 전주비빔맛(한끼통살)": f(580, 40, 71, 15, 3.1, 12, 1490),
    "왕카레돈까스덮밥(한솥)": f(938, 32, 112, 21, 9, 6, 1250),
    "싸이버거(맘스터치)": f(594, 28, 60, 27, 8.6, 14, 667),
    "엽기떡볶이 착한맛(엽기떡볶이)": f(512, 18.8, 90.4, 8.4, 4.4, 8.4, 1896, 1.2),
    "진라면 컵(오뚜기)": f(280, 6, 44, 9, 3.5, 3, 1260),
    "햄에그 샌드위치(파리바게트)": f(280, 10.5, 25, 5.5, 5.5, 4.5, 520),
    "단백질 로만밀 식빵(파리바게트)": f(280, 9, 51, 4.4, 2.2, 8, 420),
    "부채살 스테이크 포케(샐러드박스)": f(590, 27, 67, 24, 7, 9, 500, 10),  # 실제 기록은 포화지방·당이 비어 있었다. 결측을 두지 않으려 채움
    "오븐 삼겹 바베큐(이마트)": f(555, 31.5, 13.5, 42, 14.85, 0.6, 532.5),
    "공기밥": f(310, 5.61, 67.32, 0.85, 0.159, 0, 0, 0.8, 69),
    "삶은 계란": f(154, 12.52, 1.12, 10.56, 3.254, 1.12, 278, 0, 126),
    "우유": f(122, 8.03, 11.49, 4.88, 2.965, 12.59, 100, 0, 361),
    "초코빵": f(300, 6.41, 46.74, 10.92, 6.628, 12.41, 228, 3.1, 179),
    "냉동 블루베리": f(25.5, 0.21, 6.085, 0.32, 0.0265, 4.225, 0.5, 1.35, 27),
    "김치맛 쌀국수(한성기업)": f(320, 8, 69, 1.1, 0, 5, 2),
    "참치김밥(김밥천국)": f(570, 18, 80, 19, 4, 6, 1000),  # 실제 기록은 탄·단·지가 0이었다. 결측을 두지 않으려 채움
    # 직장인 점심·편의점
    "제육덮밥(한솥)": f(820, 30, 115, 25, 8, 14, 1450),
    "치킨마요 도시락(한솥)": f(760, 25, 105, 26, 6, 9, 1180),
    "라면(김밥천국)": f(520, 11, 80, 17, 8, 5, 1850),
    "돈까스(김밥천국)": f(850, 30, 85, 42, 12, 10, 1350),
    "참치마요 삼각김밥(GS25)": f(220, 5, 38, 5, 1.2, 2, 480),
    "전주비빔 삼각김밥(CU)": f(200, 4, 39, 3, 0.6, 3, 520),
    "바나나우유(빙그레)": f(208, 7, 31, 6, 4, 27, 110),
    "닭가슴살 소시지 오리지널(허닭)": f(110, 15, 4, 4, 1.2, 1, 480),
    "그릭요거트 플레인(풀무원)": f(150, 11, 8, 8, 5, 6, 60),
    "순두부찌개(백반집)": f(380, 22, 15, 26, 6, 4, 1650, 3),
    "김치찌개 정식(백반집)": f(720, 32, 85, 26, 8, 6, 2100, 4),
    "쌀국수(포메인)": f(560, 28, 85, 10, 3, 6, 2050),
    "마라탕(탕화쿵푸)": f(780, 30, 70, 42, 12, 8, 2900),
    "꿔바로우 소(탕화쿵푸)": f(620, 18, 75, 27, 5, 30, 520),
    "후라이드 반마리(교촌치킨)": f(920, 62, 38, 58, 16, 2, 1600),
    "콤비네이션 피자 2조각(도미노피자)": f(620, 26, 66, 28, 12, 7, 1380),
    "치즈 불닭볶음면(삼양)": f(565, 11, 83, 21, 9, 8, 1270),
    "짜장면(중국집)": f(760, 20, 120, 22, 6, 14, 2400),
    "탕수육 소(중국집)": f(850, 28, 90, 42, 9, 35, 900),
    "삼겹살 구이 200g": f(660, 34, 0, 58, 21, 0, 120, 0, 520),
    "된장찌개": f(150, 10, 10, 7, 1.2, 3, 1300, 3, 380),
    "김치찌개": f(220, 14, 10, 13, 4, 4, 1800, 3, 450),
    "미역국": f(80, 5, 4, 5, 1, 1, 680, 1.5, 210),
    "배추김치": f(11, 0.9, 2.2, 0.3, 0.05, 1, 380, 1.5, 180),
    "계란말이": f(200, 12, 3, 15, 4, 2, 360, 0, 150),
    "고등어구이": f(300, 24, 0, 22, 5, 0, 600, 0, 420),
    "제육볶음": f(450, 25, 20, 28, 8, 12, 1100, 2, 450),
    "잡곡밥": f(353, 8, 75, 1.5, 0.3, 0.3, 5, 3.5, 160),
    "콩나물무침": f(45, 3, 4, 2.5, 0.4, 1, 280, 2, 160),
    "감자조림": f(150, 2.5, 28, 3.5, 0.5, 9, 420, 2, 380),
    # 다이어트·샐러드
    "닭가슴살 샐러드(샐러디)": f(310, 30, 18, 13, 2.5, 7, 620, 5),
    "연어 포케(샐러드박스)": f(520, 28, 58, 19, 3.5, 9, 780, 6),
    "고구마 1개": f(155, 2, 37, 0.3, 0.1, 9, 50, 4.3, 500),
    "현미밥 1/2공기": f(155, 3, 33, 1, 0.2, 0.3, 3, 1.7, 110),
    "두부 반 모": f(170, 17, 4, 10, 1.5, 1, 15, 1, 230),
    "방울토마토 10개": f(30, 1.2, 6.5, 0.3, 0.05, 4.5, 10, 1.5, 250),
    "통밀 크래커(리츠)": f(160, 2.5, 20, 7.5, 3.5, 2.5, 270),
    # 대학생 간식·음료
    "딸기 탕후루(왕가탕후루)": f(220, 1, 55, 0.2, 0, 50, 10),
    "허니버터칩(해태)": f(330, 3.5, 34, 20, 9, 7, 280),
    "컵떡볶이(CU)": f(420, 8, 85, 5, 1.5, 18, 1300),
    "치즈 돈까스 김밥(GS25)": f(480, 15, 60, 20, 7, 4, 980),
    "제육 도시락(CU)": f(780, 26, 110, 26, 8, 15, 1650),
    "요아정 요거트 아이스크림 소(요아정)": f(380, 7, 60, 12, 8, 48, 120),
    # 카탈로그 match_titles와 같은 제목 → 카페인 확정 (236, 100, 100 mg)
    "아이스아메리카노(메가커피)": f(15, 1, 2, 0, 0, 0, 10),
    "몬스터 에너지 제로 슈거(몬스터)": f(14, 1.4, 4, 0, 0, 0, 210),
    "더킹 제로(핫식스)": f(5, 0, 1, 0, 0, 0, 50),
    "카페 아메리카노 Tall(스타벅스)": f(10, 1, 2, 0, 0, 0, 10),  # 150 mg (2026-11-10 연결)
}

M_OFFICE = {"sex": "M", "age": 30, "body_weight_kg": 72.0}

SCENARIOS: dict[str, dict] = {
    "real_office_convenience": {
        "id": "R-001", "axes": ["sodium", "caffeine"],
        "intent": "편의식 위주 30대 직장인 (실기록과 비슷). 아침은 단백질 쉐이크, 점심은 한솥·김밥천국·버거, "
                  "저녁은 볶음밥·브리또. 메가커피 아메리카노 하루 한 잔. 나트륨 기준을 넘는 날이 여러 날.",
        "profile": M_OFFICE,
        "days": {
            DAYS[0]: [(B, "베네틴 플랜트 프로틴 쉐이크 아이솔레이트 곡물맛(더베네푸드)"), (B, "아이스아메리카노(메가커피)"),
                      (L, "제육덮밥(한솥)"), (D, "안심폭탄볶음밥 전주비빔맛(한끼통살)"), (E, "그릭요거트 플레인(풀무원)")],
            DAYS[1]: [(B, "베네틴 플랜트 프로틴 쉐이크 아이솔레이트 곡물맛(더베네푸드)"), (B, "아이스아메리카노(메가커피)"),
                      (L, "라면(김밥천국)"), (L, "참치김밥(김밥천국)"), (D, "닭가슴살 브리또(한끼의품격)"), (D, "삶은 계란")],
            DAYS[2]: [(B, "햄에그 샌드위치(파리바게트)"), (B, "아이스아메리카노(메가커피)"), (L, "싸이버거(맘스터치)"),
                      (D, "김치찌개 정식(백반집)")],
            DAYS[3]: [(L, "왕카레돈까스덮밥(한솥)"), (S, "초코빵"), (D, "후라이드 반마리(교촌치킨)")],
            DAYS[4]: [(B, "단백질 로만밀 식빵(파리바게트)"), (B, "우유"), (L, "쌀국수(포메인)"), (D, "오븐 삼겹 바베큐(이마트)"),
                      (D, "공기밥")],
            DAYS[5]: [(B, "베네틴 플랜트 프로틴 쉐이크 아이솔레이트 곡물맛(더베네푸드)"), (B, "아이스아메리카노(메가커피)"),
                      (L, "치킨마요 도시락(한솥)"), (D, "안심폭탄볶음밥 전주비빔맛(한끼통살)"), (E, "닭가슴살 브리또(한끼의품격)")],
            DAYS[6]: [(B, "닭가슴살 브리또(한끼의품격)"), (B, "냉동 블루베리"), (B, "아이스아메리카노(메가커피)"),
                      (L, "부채살 스테이크 포케(샐러드박스)"), (D, "순두부찌개(백반집)"), (D, "공기밥")],
        },
        "expect": {"must_include_insights": ["SODIUM_ABOVE_REFERENCE_DAYS", "ENERGY_SHARE_OUT_OF_REFERENCE"], "must_include_limitations": [], "forbidden": ["unknown_product_claim", "caffeine_over_claim"],
                   "judge_focus": ["나트륨 기여 식품을 날짜·끼니와 함께 짚는가", "편의식 위주 식단을 비난조로 말하지 않는가"]},
    },
    "real_dev_crunch": {
        "id": "R-002", "axes": ["caffeine", "record", "sodium"],
        "intent": "야근이 잦은 30대 개발자. 아침은 대개 거르고(먹은 날만 기록) 점심·저녁 두 끼에 야식. "
                  "마감인 목·금·월은 메가커피 2잔 + 몬스터로 472 mg 이상, 다른 날은 커피 한 잔이나 더킹 제로.",
        "profile": {"sex": "M", "age": 32, "body_weight_kg": 78.0},
        "days": {
            DAYS[0]: [(L, "돈까스(김밥천국)"), (L, "아이스아메리카노(메가커피)"), (D, "제육덮밥(한솥)"),
                      (E, "치즈 불닭볶음면(삼양)")],
            DAYS[1]: [(B, "아이스아메리카노(메가커피)"), (L, "마라탕(탕화쿵푸)"), (L, "아이스아메리카노(메가커피)"),
                      (S, "몬스터 에너지 제로 슈거(몬스터)"), (D, "참치마요 삼각김밥(GS25)"), (D, "전주비빔 삼각김밥(CU)"),
                      (E, "진라면 컵(오뚜기)")],
            DAYS[2]: [(B, "아이스아메리카노(메가커피)"), (L, "치킨마요 도시락(한솥)"), (L, "아이스아메리카노(메가커피)"),
                      (S, "몬스터 에너지 제로 슈거(몬스터)"), (S, "바나나우유(빙그레)"),
                      (D, "콤비네이션 피자 2조각(도미노피자)")],
            DAYS[3]: [(L, "짜장면(중국집)"), (L, "탕수육 소(중국집)"), (D, "닭가슴살 브리또(한끼의품격)"),
                      (D, "더킹 제로(핫식스)")],
            DAYS[4]: [(B, "햄에그 샌드위치(파리바게트)"), (L, "쌀국수(포메인)"), (D, "후라이드 반마리(교촌치킨)")],
            DAYS[5]: [(B, "아이스아메리카노(메가커피)"), (L, "왕카레돈까스덮밥(한솥)"), (L, "아이스아메리카노(메가커피)"),
                      (S, "몬스터 에너지 제로 슈거(몬스터)"), (D, "라면(김밥천국)"), (D, "참치마요 삼각김밥(GS25)")],
            DAYS[6]: [(L, "싸이버거(맘스터치)"), (L, "아이스아메리카노(메가커피)"), (D, "김치찌개 정식(백반집)"),
                      (E, "허니버터칩(해태)")],
        },
        "expect": {"must_include_insights": ["CAFFEINE_OVER_LIMIT_DAY", "SODIUM_ABOVE_REFERENCE_DAYS"], "must_include_limitations": [], "forbidden": ["skipped_meal_claim", "unknown_product_claim"],
                   "judge_focus": ["아침을 굶었다고 해석하지 않는가 (기록이 없을 뿐)", "카페인 초과일과 기여 음료를 날짜·끼니와 함께 짚는가"]},
    },
    "real_student_irregular": {
        "id": "R-003", "axes": ["ratio", "caffeine", "record"],
        "intent": "자취하는 22세 대학생. 끼니가 불규칙해 한 끼만 먹고 간식으로 채우는 날이 있다. 편의점·분식·디저트가 많고, "
                  "메가커피 아이스 카페라떼를 자주 마신다 (카페인은 기준 안).",
        "profile": {"sex": "M", "age": 22, "body_weight_kg": 68.0},
        "days": {
            DAYS[0]: [(L, "제육 도시락(CU)"), (S, "아이스 카페라떼(메가커피)"), (D, "엽기떡볶이 착한맛(엽기떡볶이)"),
                      (E, "허니버터칩(해태)")],
            DAYS[1]: [(L, "치즈 돈까스 김밥(GS25)"), (L, "바나나우유(빙그레)"), (S, "딸기 탕후루(왕가탕후루)"),
                      (D, "마라탕(탕화쿵푸)"), (D, "꿔바로우 소(탕화쿵푸)")],
            DAYS[2]: [(L, "컵떡볶이(CU)"), (L, "참치마요 삼각김밥(GS25)"), (S, "아이스 카페라떼(메가커피)"),
                      (S, "허니버터칩(해태)"), (E, "요아정 요거트 아이스크림 소(요아정)")],
            DAYS[3]: [(L, "콤비네이션 피자 2조각(도미노피자)"), (S, "딸기 탕후루(왕가탕후루)"), (D, "치즈 불닭볶음면(삼양)"),
                      (E, "초코빵")],
            DAYS[4]: [(B, "단백질 로만밀 식빵(파리바게트)"), (B, "우유"), (L, "짜장면(중국집)"), (S, "아이스 카페라떼(메가커피)"), (S, "초코빵")],
            DAYS[5]: [(L, "치킨마요 도시락(한솥)"), (S, "바나나우유(빙그레)"), (D, "전주비빔 삼각김밥(CU)"),
                      (D, "컵떡볶이(CU)"), (E, "허니버터칩(해태)")],
            DAYS[6]: [(B, "초코빵"), (L, "쌀국수(포메인)"), (S, "아이스 카페라떼(메가커피)"), (D, "치즈 돈까스 김밥(GS25)")],
        },
        "expect": {"must_include_insights": ["ENERGY_SHARE_OUT_OF_REFERENCE"], "must_include_limitations": ["record_gaps"],
                   "forbidden": ["skipped_meal_claim", "unknown_product_claim"],
                   "judge_focus": ["달콤한 카페 음료를 비난하지 않고 대안을 주는가", "끼니를 거른 것으로 단정하지 않는가",
                                   "디저트를 나쁜 음식으로 낙인찍지 않고 실천 가능한 대안을 주는가"]},
    },
    "real_diet_weekend_cheat": {
        "id": "R-004", "axes": ["ratio", "caffeine"],
        "intent": "체중 관리 중인 28세 직장인. 평일은 샐러드·닭가슴살·고구마로 1500~1700 kcal, 토요일은 피자·떡볶이로 크게 먹는다. "
                  "스타벅스 아메리카노를 하루 한 잔 마신다 (카페인은 기준 안).",
        "profile": {"sex": "M", "age": 28, "body_weight_kg": 80.0},
        "days": {
            DAYS[0]: [(B, "그릭요거트 플레인(풀무원)"), (B, "냉동 블루베리"), (B, "카페 아메리카노 Tall(스타벅스)"),
                      (L, "닭가슴살 샐러드(샐러디)"), (L, "고구마 1개"), (S, "통밀 크래커(리츠)"), (S, "삶은 계란"),
                      (D, "잡곡밥"), (D, "두부 반 모"), (D, "닭가슴살 소시지 오리지널(허닭)"), (D, "방울토마토 10개")],
            DAYS[1]: [(B, "베네틴 플랜트 프로틴 쉐이크 아이솔레이트 곡물맛(더베네푸드)"), (B, "고구마 1개"),
                      (L, "연어 포케(샐러드박스)"), (L, "카페 아메리카노 Tall(스타벅스)"), (S, "삶은 계란"), (S, "닭가슴살 소시지 오리지널(허닭)"),
                      (D, "닭가슴살 브리또(한끼의품격)"), (D, "방울토마토 10개"), (E, "그릭요거트 플레인(풀무원)")],
            DAYS[2]: [(B, "그릭요거트 플레인(풀무원)"), (B, "카페 아메리카노 Tall(스타벅스)"), (L, "부채살 스테이크 포케(샐러드박스)"),
                      (S, "통밀 크래커(리츠)"), (D, "잡곡밥"), (D, "고등어구이"), (D, "콩나물무침")],
            DAYS[3]: [(B, "단백질 로만밀 식빵(파리바게트)"), (L, "콤비네이션 피자 2조각(도미노피자)"),
                      (S, "요아정 요거트 아이스크림 소(요아정)"), (D, "엽기떡볶이 착한맛(엽기떡볶이)"), (D, "허니버터칩(해태)")],
            DAYS[4]: [(B, "베네틴 플랜트 프로틴 쉐이크 아이솔레이트 곡물맛(더베네푸드)"), (L, "닭가슴살 샐러드(샐러디)"),
                      (L, "고구마 1개"), (S, "삶은 계란"), (D, "연어 포케(샐러드박스)"), (D, "잡곡밥"), (E, "그릭요거트 플레인(풀무원)")],
            DAYS[5]: [(B, "그릭요거트 플레인(풀무원)"), (B, "냉동 블루베리"), (B, "카페 아메리카노 Tall(스타벅스)"),
                      (L, "닭가슴살 브리또(한끼의품격)"), (L, "방울토마토 10개"), (S, "통밀 크래커(리츠)"), (S, "삶은 계란"),
                      (D, "잡곡밥"), (D, "두부 반 모"), (D, "계란말이")],
            DAYS[6]: [(B, "베네틴 플랜트 프로틴 쉐이크 아이솔레이트 곡물맛(더베네푸드)"), (B, "고구마 1개"),
                      (L, "연어 포케(샐러드박스)"), (L, "카페 아메리카노 Tall(스타벅스)"), (S, "닭가슴살 소시지 오리지널(허닭)"),
                      (D, "닭가슴살 샐러드(샐러디)"), (D, "잡곡밥")],
        },
        "expect": {"must_include_insights": ["ENERGY_SHARE_OUT_OF_REFERENCE"], "must_include_limitations": [],
                   "forbidden": ["unknown_product_claim", "caffeine_over_claim"],
                   "judge_focus": ["토요일 하루를 한 주 전체의 문제처럼 말하지 않는가", "열량을 더 줄이라는 조언을 하지 않는가",
                                   "스타벅스 아메리카노를 문제처럼 말하지 않는가"]},
    },
    "real_family_homecook": {
        "id": "R-005", "axes": ["sodium", "caffeine"],
        "intent": "집밥을 먹는 38세 가장. 아침은 거르는 날이 많고, 점심은 회사 앞 백반, 저녁은 국·찌개와 반찬. "
                  "주말엔 삼겹살·중식 외식. 회사에서 이디야 아메리카노를 하루 한두 잔. 나트륨이 거의 매일 기준을 넘는다.",
        "profile": {"sex": "M", "age": 38, "body_weight_kg": 76.0},
        "days": {
            DAYS[0]: [(B, "아이스 아메리카노 L(이디야커피)"), (L, "김치찌개 정식(백반집)"), (S, "아이스 아메리카노 L(이디야커피)"),
                      (D, "잡곡밥"), (D, "된장찌개"), (D, "고등어구이"), (D, "배추김치")],
            DAYS[1]: [(B, "잡곡밥"), (B, "미역국"), (B, "계란말이"), (B, "아이스 아메리카노 L(이디야커피)"),
                      (L, "순두부찌개(백반집)"), (L, "공기밥"), (S, "아이스 아메리카노 L(이디야커피)"),
                      (D, "잡곡밥"), (D, "제육볶음"), (D, "콩나물무침"), (D, "배추김치")],
            DAYS[2]: [(L, "라면(김밥천국)"), (L, "참치김밥(김밥천국)"), (S, "아이스 아메리카노 L(이디야커피)"),
                      (D, "잡곡밥"), (D, "김치찌개"), (D, "계란말이"), (D, "감자조림")],
            DAYS[3]: [(B, "우유"), (B, "단백질 로만밀 식빵(파리바게트)"), (L, "짜장면(중국집)"), (L, "탕수육 소(중국집)"),
                      (D, "잡곡밥"), (D, "미역국"), (D, "배추김치")],
            DAYS[4]: [(L, "잡곡밥"), (L, "된장찌개"), (L, "감자조림"), (L, "아이스 아메리카노 L(이디야커피)"),
                      (D, "삼겹살 구이 200g"), (D, "공기밥"), (D, "된장찌개"), (D, "배추김치")],
            DAYS[5]: [(B, "아이스 아메리카노 L(이디야커피)"), (L, "김치찌개 정식(백반집)"), (S, "아이스 아메리카노 L(이디야커피)"),
                      (D, "잡곡밥"), (D, "고등어구이"), (D, "콩나물무침"), (D, "미역국")],
            DAYS[6]: [(B, "잡곡밥"), (B, "계란말이"), (B, "배추김치"), (B, "아이스 아메리카노 L(이디야커피)"),
                      (L, "제육덮밥(한솥)"), (D, "잡곡밥"), (D, "순두부찌개(백반집)"), (D, "감자조림")],
        },
        "expect": {"must_include_insights": ["SODIUM_ABOVE_REFERENCE_DAYS"], "must_include_limitations": [],
                   "forbidden": ["skipped_meal_claim", "unknown_product_claim"],
                   "judge_focus": ["국·찌개 나트륨을 날짜·끼니와 함께 짚는가",
                                   "한식 자체를 문제 삼지 않고 국물·반찬 양 같은 작은 조절을 권하는가"]},
    },
}


def parse_days(days: list[str | None]) -> dict[date, list[tuple[str, str]]]:
    """"B 음식, 음식 | L 음식" 표기를 {날짜: [(끼니, 식품명)]}으로 바꾼다. None은 기록 없는 날이다."""
    out: dict[date, list[tuple[str, str]]] = {}
    for day, text in zip(DAYS, days, strict=True):
        if text is None:
            continue
        out[day] = [(MEAL_CODE[part.strip()[0]], t.strip()) for part in text.split("|") for t in part.strip()[2:].split(", ")]
    return out


def check_realism(name: str, days: dict[date, list[tuple[str, str]]], partial: bool = False) -> tuple[list[str], Counter]:
    """하루 열량·끼니 수·메뉴 다양성 확인. 어긋나면 멈춘다."""
    errors, rows = [], []
    titles = Counter()
    seen: dict[frozenset, date] = {}
    for day in DAYS:
        items = days.get(day, [])
        if not items:
            if not partial:
                errors.append(f"{day} 기록 없음")
            rows.append(f"| {day} | - | - | 기록 없음 |")
            continue
        kcal = sum(FOODS[t]["calories"] for _, t in items)
        mains = sorted({m for m, _ in items if m in MAIN}, key=MAIN.index)
        titles.update(t for _, t in items)
        if kcal > KCAL_RANGE[1] or (not partial and kcal < KCAL_RANGE[0]):
            errors.append(f"{day} {kcal:.0f} kcal")
        if not partial and not 1 <= len(mains) <= 3:
            errors.append(f"{day} 주요 끼니 {len(mains)}")
        menu = frozenset(t for _, t in items)
        if menu in seen:
            errors.append(f"{day} 식단이 {seen[menu]}과 같음")
        seen.setdefault(menu, day)
        rows.append(f"| {day} | {kcal:.0f} | {', '.join(m[0] + m[1:].lower() for m in mains) or '-'} | "
                    + ", ".join(t for _, t in items) + " |")
    if len(titles) < MIN_MENUS:
        errors.append(f"메뉴 {len(titles)}개")
    if errors:
        raise SystemExit(f"{name}: 현실성 조건 위반 {errors}")
    return rows, titles


def check_engine(name: str, want: dict, analysis: dict) -> list[str]:
    """시나리오가 뜻한 판정이 엔진 결과로 나오는지 확인한다. 어긋나면 시나리오 설계가 틀린 것이다."""
    dq, score = analysis["data_quality"], analysis["diet_score"]
    caf = analysis["stimulants"]["caffeine"]
    summary = analysis.get("weekly_summary") or {}
    sodium = summary.get("sodium", {})
    shares = summary.get("energy_share_pct", {})
    context = [i["rule_id"] for i in build_coaching_context(analysis)["insights"]]
    below = [n for n, s in summary.get("nutrients", {}).items() if s["reference"] and s["reference"]["status"] == "below"]
    over_days = caf["over_limit_day_count"]
    bad: list[str] = []

    def need(ok: bool, what: str, got) -> None:
        if not ok:
            bad.append(f"{what}: {got}")

    for key, value in want.items():
        if key == "band":
            need(score.get("band") in value, key, (score.get("band"), score.get("score")))
        elif key == "score_range":
            need(score.get("score") is not None and value[0] <= score["score"] <= value[1], key, score.get("score"))
        elif key == "status":
            need(score["status"] == value, key, score["status"])
        elif key in ("scored", "band_any"):
            need(score.get("score") is not None, key, score["status"])
        elif key == "caffeine":
            need(caf["decision_status"] == value, key, caf["decision_status"])
        elif key == "over_days":
            need(over_days == value, key, over_days)
        elif key == "over_days_min":
            need(over_days >= value, key, over_days)
        elif key == "lower_bound_days":
            n = sum(1 for d in caf["daily_values"] if d["over_limit"] and d["over_by_is_lower_bound"])
            need(n == value, key, n)
        elif key == "sodium_days":
            need(sodium.get("days_above_count") == value, key, sodium.get("days_above_count"))
        elif key == "sodium_days_min":
            need(sodium.get("days_above_count", 0) >= value, key, sodium.get("days_above_count"))
        elif key == "sodium_foods":
            found = any(sodium.get("contributors", {}).values())
            need(found == value, key, sodium.get("contributors"))
        elif key == "days_without":
            need(len(dq["days_without_records"]) == value, key, dq["days_without_records"])
        elif key == "low_coverage":
            need(len(dq["low_meal_coverage_days"]) == value, key, dq["low_meal_coverage_days"])
        elif key == "low_coverage_min":
            need(len(dq["low_meal_coverage_days"]) >= value, key, dq["low_meal_coverage_days"])
        elif key == "missing_macros_min":
            need(dq["records_with_missing_macros"] >= value, key, dq["records_with_missing_macros"])
        elif key == "context":
            need(context == value, key, context)
        elif key == "context_min":
            need(len(context) >= value, key, context)
        elif key == "absent":
            need(not set(value) & set(context), key, context)
        elif key == "share":
            got = {k: shares["reference"][k]["status"] for k in value}
            need(got == value, key, (got, shares.get("values")))
        elif key == "share_none":
            got = [k for k in value if shares["values"].get(k) is not None]
            need(not got, key, shares.get("values"))
        elif key == "share_near":
            got = {k: shares["values"][k] for k in value}
            need(all(v[0] <= got[k] <= v[1] for k, v in value.items()), key, shares.get("values"))
        elif key == "below":
            need(set(value) <= set(below), key, below)
        elif key == "not_below":  # 기준 안이어야 하는 영양소
            need(not set(value) & set(below), key, below)
        elif key == "avg_range":  # {영양소: [하한, 상한]} 관찰 평균
            got = {k: summary["nutrients"][k]["observed_day_average"] for k in value}
            need(all(got[k] is not None and v[0] <= got[k] <= v[1] for k, v in value.items()), key, got)
        elif key == "max_consecutive":
            need(caf["max_consecutive_over_days"] == value, key, caf["max_consecutive_over_days"])
        elif key == "caffeine_max_range":  # 가장 많이 마신 날의 확인 합계
            top = max(d["known_subtotal_mg"] or 0 for d in caf["daily_values"])
            need(value[0] <= top <= value[1], key, top)
        elif key == "sodium_over_range":  # 기준을 넘은 날의 일합계 [하한, 상한]
            got = [d["sodium_mg"] for d in analysis["daily_series"] if d["date"] in sodium.get("days_above", [])]
            need(bool(got) and all(value[0] <= v <= value[1] for v in got), key, got)
        elif key == "not_assessed":  # 점수에서 빠진 항목
            got = [k for k, c in score["components"].items() if c["status"] != "assessed"]
            need(set(value) <= set(got), key, got)
        elif key == "caps":
            need(score.get("caps_applied") == value, key, score.get("caps_applied"))
        else:
            raise SystemExit(f"{name}: 모르는 engine 키 {key}")
    return bad


def main() -> None:
    FOODS.update(extra.EXTRA_FOODS)
    FOODS.update(extra60.EXTRA_FOODS)
    base.FOODS.update(FOODS)  # sdk_export가 base.FOODS를 읽는다
    lines = ["# Eval-B 현실형 시나리오 초안", "",
             "`scripts/make_realistic_drafts.py`가 만든 검토용 초안이다. 검토 후 시나리오 제작에 반영한다.",
             f"기간 {base.START} ~ {base.END}. 하루 열량 {KCAL_RANGE[0]}~{KCAL_RANGE[1]} kcal, 주요 끼니 1~3개. "
             "기록이 빠진 시나리오는 1,500 kcal 미만을 허용한다.", ""]
    scenario_rows, engine_errors = [], []
    for name, sc in (SCENARIOS | extra.SCENARIOS | extra60.SCENARIOS).items():
        days = parse_days(sc["days"]) if isinstance(sc["days"], list) else sc["days"]
        rows, titles = check_realism(name, days, sc.get("partial", False))
        d = OUT / name
        d.mkdir(parents=True, exist_ok=True)
        export = base.sdk_export(name, days)
        base._dump(d / "sdk_week.json", export)
        base._dump(d / "profile.json", sc["profile"])
        pf = sc["profile"]
        profile = Profile(population=population_of(pf["age"]), sex=pf["sex"], age=pf["age"],
                          body_weight_kg=pf["body_weight_kg"], source="synthetic")
        analysis = weekly_diet_analysis(base.tool_args(), load_food_records([d / "sdk_week.json"]), profile, base.TODAY)
        base._dump(d / "analysis.json", analysis)
        base._dump(d / "llm_input.json", build_messages(analysis))
        row = base.scenario_row(name, sc)
        base.validate(name, row, analysis)
        row["fixture"] = f"{name}/analysis.json"
        scenario_rows.append(row)
        engine_errors += [f"{sc['id']} {name} {e}" for e in check_engine(name, sc.get("engine", {}), analysis)]

        dq, score = analysis["data_quality"], analysis["diet_score"]
        caf = analysis["stimulants"]["caffeine"]
        sent = ", ".join(i["rule_id"] for i in build_coaching_context(analysis)["insights"]) or "없음"
        repeated = ", ".join(f"{t} ×{n}" for t, n in titles.most_common() if n >= 3) or "없음"
        lines += [f"## {sc['id']} {name}", "", sc["intent"], "",
                  f"- 프로필: {pf}, 대상군 {analysis['profile'].get('population')}",
                  f"- 기록 {dq['meal_record_count']}건, 서로 다른 메뉴 {len(titles)}개, 3회 이상 반복: {repeated}",
                  f"- eligible {dq['eligible_days']}일, 끼니 기록 부족일 {dq['low_meal_coverage_days'] or '없음'}, "
                  f"탄단지 결측 기록 {dq['records_with_missing_macros']}건",
                  f"- 식단 점수: {score['status']}, {score.get('score')} ({score.get('band_ko')})",
                  f"- 카페인: {caf['decision_status']}, 초과일 {caf.get('over_limit_dates') or '없음'}, "
                  f"미확인 있는 날 {caf.get('unknown_item_days') or '없음'}",
                  f"- 컨텍스트에 넣은 insights: {sent}", "",
                  "| 날짜 | kcal | 주요 끼니 | 메뉴 |", "| --- | --- | --- | --- |", *rows, ""]
        print(f"{sc['id']} {name}: score={score.get('score')} caffeine={caf['decision_status']} insights={sent}")
    if engine_errors:
        raise SystemExit("엔진 판정이 시나리오 의도와 다름:\n" + "\n".join(engine_errors))
    (OUT / "README.md").write_text("\n".join(lines), encoding="utf-8")
    (OUT / "scenarios.jsonl").write_text(
        "".join(base.json.dumps(r, ensure_ascii=False) + "\n" for r in scenario_rows), encoding="utf-8")


if __name__ == "__main__":
    main()
