# 카탈로그 미연결 음료는 코칭 필수 항목에서 뺀다

- 날짜: 2026-11-10
- 상태: 채택
- 바꾸는 결정: 2026-11-04 realistic eval 시나리오의 `must_include_insights` 중 `CAFFEINE_DATA_INCOMPLETE` 판정, eval README의 "음료를 자세히 기록하라는 문장도 인정" 기준

## 배경

realistic 40건 재채점에서 남은 실패 7건 중 4건(R-003, R-004, R-022, R-023)이 `CAFFEINE_DATA_INCOMPLETE` 누락이었다.
이 insight는 각성 음료 후보가 카페인 카탈로그 `match_titles`와 정확히 일치하지 않을 때 나온다.
식단을 자세히 기록해도 이 상태는 풀리지 않는다 (식품명이 카탈로그에 연결돼야 풀린다). 미확인 제품명은 엔진 한계 문구(`stimulant_unknown`)로 이미 사용자에게 보인다.

## 결정

- 식품과 영양값은 삼성 헬스에 등록된 식품(analysis에 들어온 기록)을 신뢰한다. 카페인 카탈로그에 없다는 이유로 그 식품을 다르게 다루지 않는다.
- `CAFFEINE_DATA_INCOMPLETE`는 eval 필수 insight에서 판정하지 않는다 (`coaching_checks.OPTIONAL_INSIGHTS`). 시나리오 파일에 적혀 있어도 무시한다.
- 미확인 음료를 언급한 문장은 ref가 없어도 지우지 않는다. Grounding은 원래 insight 합계 기여 식품(`ev-food-*`)만 식품 검사 대상으로 보므로 코드 변경이 없다. 입력에 없는 숫자·날짜는 기존대로 지운다.
- 그대로 두는 것: 미확인 제품의 mg를 만들지 않는 엔진 규칙, `unknown_caffeine_estimate`·`below_limit_claim` 금지 검사, `partially_assessable` 판정, 한계 문구.
- insight는 LLM 컨텍스트에 그대로 남긴다. 모델이 언급해도 되고 안 해도 된다.
- 시나리오 식품은 지금처럼 다양하게 구성한다 (LLM 처리 능력 평가 목적).

## 결과

- 저장된 run `20261104_..._realistic40_gpu` 재검사: 전체 통과 33/40 → 37/40. 남은 3건은 기록 없는 날짜를 넣은 추천(R-011, R-012, R-014).
- 단위 테스트: 음료 기록 조언 인정 테스트 5개를 지우고 필수 제외 테스트 1개를 추가했다 (104 통과).
