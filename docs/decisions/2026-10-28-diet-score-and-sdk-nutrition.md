# 식단 데이터 엔진: SDK 입력, 참조 기준, 각성 성분 매칭, 식단 점수

- 날짜: 2026-10-28
- 상태: 채택
- 관련: `docs/decisions/2026-10-15-spec-over-proposal.md`, 개발자 명세서 5~8, 11
- 근거 자료: 식단 코칭 정리 자료 (2026-10-28, 20~30대 권장 섭취량 표와 카페인 함량 표)

## 처리 구조

| 단계 | 위치 | 역할 |
| --- | --- | --- |
| Data adapter | `src/baymax/etl/samsung_sdk.py`, `samsung_profile.py` | SDK JSON 필드 추출, 단위 통일, 결측 처리, 현지 날짜 귀속, uid 중복 제거 |
| Standard meal schema | `src/baymax/skills/diet/schema.py` | `FoodRecord`, `Profile` |
| Nutrition engine | `src/baymax/skills/diet/` (`analysis`, `stimulant`, `score`, `evidence`, `rules`, `executor`) | 일별·끼니별·기간 집계, 참조 기준 비교, 카페인 판정, 점수, 규칙 경고 |

LLM은 엔진 출력(Analysis JSON)만 받는다. 엔진의 모든 값은 같은 입력에서 같은 결과를 낸다.

## SDK 입력 결측 정책

- JSON에 키가 없으면 `None`이다. ExportWeekActivity는 SDK 값이 null이면 키를 쓰지 않는다.
- `vitaminA`, `vitaminC`, `calcium`, `iron`은 SDK 단위(mg인지 %DV인지)를 확인하지 못했다. 분석 필드로 옮기지 않고, 참조 기준도 `active: false`로 둔다.
- 열량이 0보다 큰데 단백질·탄수화물·지방이 모두 0이면 매크로 미입력으로 보고 셋 다 `None`이다. 하나만 0이면 그대로 둔다.
- `local_date`는 `startTime + zoneOffset`의 날짜다. `startTime`은 끼니 슬롯 기본값(08/12/18/20시)이거나 입력 시각일 수 있어, 끼니는 시각이 아니라 `mealType`으로 나눈다.
- SDK JSON에는 섭취 분량 필드가 없다 (`quantity = None`).

## 하루를 대표하는 날 (eligible day)

아침·점심·저녁 중 2개 이상 기록된 날만 하루 합계·평균·점수에 쓴다. 한 끼만 기록된 날의 합계는 하루 섭취량을 대표하지 못한다. 기록 없는 날은 0이 아니라 `no_record`다.

## 참조 기준 (`config/nutrition_reference.yaml`)

정리 자료의 20~30대 기준을 옮겼다. 대상군·성별·나이가 프로필과 모두 맞을 때만 연결한다.

| 영양소 | 방식 | 기준 |
| --- | --- | --- |
| 탄수화물 | 총열량 대비 % | 50~65 |
| 지방 | 총열량 대비 % | 15~30 |
| 포화지방 | 총열량 대비 % | 10 미만 |
| 당류 | 총열량 대비 % | 20 이하 |
| 식이섬유 | g/일 | 남 25, 여 20 이상 |
| 칼륨 | mg/일 | 3,500 이상 |
| 단백질 | g/일 | 2020 KDRI 권장섭취량 (정리 자료에 수치 없음, 원문 대조 필요) |
| 나트륨 | mg/일 | 2,300 이하, `consumption_limits.yaml` |
| 카페인 | mg/일 | 400 이하 (성인), `consumption_limits.yaml` |

열량은 활동량별 산정이라 판정하지 않는다. 불포화지방산·콜레스테롤은 고정 기준이 없어 판정하지 않는다.

### 총열량 대비 비율 계산

영양소 n의 비율 = Σ(n g × kcal/g) / Σ(기록된 열량) × 100이다. 두 합 모두 n과 열량이 함께 기록된 식품만 더한다. kcal/g는 단백질·탄수화물 4, 지방·포화지방 9, 당류 4다.

- 분모는 기록된 총열량(`energy_kcal`)이다. 2026-10-28 이전 초안의 3대 영양소 환산 열량(`derived_from_macros`) 대신 쓴다. 정리 자료의 기준이 "총열량의 n%"이기 때문이다.
- n이 기록된 식품의 열량이 전체 기록 열량의 80% 미만이면 비율을 내지 않는다. 결측을 0으로 채우면 비율이 낮게 왜곡되기 때문이다.
- 기간 비율은 eligible day의 기록을 모아 같은 식으로 계산한다.

## 각성 성분 카탈로그

- 정리 자료의 제품 정보(브랜드·제품명·용량·카페인 mg·출처)를 `data/catalog/stimulant_products.json`에 넣었다.
- 출처가 "확인 필요"이거나 수치에 `*` 주석이 있는 제품은 `verification.status: needs_check`로 두고 함량을 쓰지 않는다. 대상은 핫식스 더킹 파인버스트, 핫식스 글로우, 컴포즈커피 아메리카노다.
- "더킹 시리즈 기타 제품"처럼 제품을 특정할 수 없는 행은 넣지 않았다.
- 삼성 헬스 식품명과 제품의 연결은 `match_titles`에 사용자가 확인해 등록한 것만 쓴다. 항목 하나는 "이 식품명 기록 1건 = 이 제품 n회 제공량"이라는 확인이다. 삼성 식품 DB의 용량과 정리 자료의 용량이 다를 수 있어(예: 아이스아메리카노(메가커피) 720 g vs 710 ml), 이름이 비슷하다는 이유로 자동 연결하지 않는다.
- 브랜드만 같으면 `suggested_catalog_ids`로 후보를 제안만 한다. mg는 채우지 않는다.
- 식품명에 `candidate_keywords`가 없는 식품은 각성 성분 후보가 아니다.

### 카페인 일별 판정

명세서 11.1 단조성 규칙에 다음을 더한다.

| 상태 | 조건 |
| --- | --- |
| `over_limit` | 확인된 합계 > 한도 (미확인 품목이 있어도 확정, 초과량은 하한) |
| `no_stimulant_items` | 기록은 있지만 각성 성분 후보 식품이 없음. 미초과로 확정하지 않는다 |
| `partially_assessable` | 미확인 품목이 있거나 eligible day가 아님 |
| `below_limit` | 후보가 모두 verified이고 eligible day이며 합계 ≤ 한도 |

`no_stimulant_items`는 후보 키워드가 없는 이름으로 기록된 커피 등을 놓칠 수 있어서, 기준 미만이라고 말하지 않는다.

## 식단 점수 (`config/diet_score.yaml`)

0~100점이며 프로젝트가 정한 산식이다. 의학적 평가가 아니다.

| 항목 | 가중치 | 하루 점수 |
| --- | --- | --- |
| energy_balance | 35 | 총열량 대비 비율 기준(탄수화물·지방·포화지방·당)마다 범위 안 1, 벗어난 거리 15%p에서 0. 비율을 낼 수 있는 영양소 평균 |
| sodium | 25 | 기준 이하 1, 기준의 2배에서 0 |
| stimulant | 20 | over_limit 0, below_limit 1. 그 외 상태는 제외 |
| meal_regularity | 20 | 기록된 날의 주요 끼니 수 / 3 |

- 판정할 수 없는 항목은 0점이 아니라 제외하고, 남은 가중치로 다시 나눈다.
- 남은 가중치가 60 미만이거나, eligible day가 7일당 4일 미만이면 `insufficient_data`다.
- 구간: 90 이상 매우 좋음, 75 좋음, 60 보통, 40 나쁨, 그 아래 매우 나쁨.

## 추가한 Insight Rules

`ENERGY_SHARE_OUT_OF_REFERENCE`, `NUTRIENT_BELOW_REFERENCE`, `SODIUM_ABOVE_REFERENCE_DAYS`, `DIET_RECORD_GAPS`. 기존 `MACRO_SHARE_AVAILABLE`은 총열량 기준 비율로 계산한다.

### 사용자 확인으로 정한 연결 (2026-10-28)

- 삼성 식품 DB의 수치는 가끔 이상하다. 사용자가 매장·공식 자료로 확인한 값이 있으면 그 값을 우선한다.
- `아이스아메리카노(메가커피)` → 메가MGC커피 아메리카노 710 ml / 236 mg. 삼성 DB의 720 g은 쓰지 않는다.
- `더킹 제로(핫식스)` → 핫식스 더킹 제로 355 ml / 100 mg. 더킹 아이스피치 제로와 다른 제품이라 따로 등록했다.
- 핫식스 더킹 시리즈는 모두 355 ml / 100 mg다. 이에 따라 더킹 파인버스트의 `100 mg*`를 verified로 바꿨다. 이름이 확인되지 않은 더킹 제품은 여전히 등록하지 않는다.

## 열린 항목

- 단백질 KDRI 수치와 탄수화물 50~65%의 출처 원문 대조. 2020 KDRI의 탄수화물 에너지적정비율은 55~65%로 알려져 있어 차이가 있다.
- 몬스터 용량: 정리 자료는 473 mL / 100 mg이다. 국내 유통 캔 용량과 같은지 확인한 뒤 `match_titles`를 등록한다.
- SDK 미량영양소 단위 확인.
- ExportWeekActivity가 섭취 분량을 내보낼 수 있는지 확인.
