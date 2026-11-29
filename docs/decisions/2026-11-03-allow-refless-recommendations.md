# Grounding: ref 없는 일반 조언 추천을 남긴다

- 날짜: 2026-11-03
- 상태: 채택
- 관련: 개발자 명세서 9.4 Recommendation grounding, `src/baymax/grounding/validate_evidence.py`, `src/baymax/agent/prompts/diet_coaching_v1.md`
- 대체: `2026-11-02-grounding-same-insight-refs.md`의 "ref 없는 추천을 지우는 규칙은 그대로다"

## 배경

2026-11-02 Gemma-4 E4B 합성 시나리오 7개 중 4개(s01, s03, s05, s06)에서 추천이 Grounding 뒤 0~1개로 줄었다. 지운 추천은 모두 `reason_evidence_refs`가 비어 있었고, 숫자가 없는 일반 조언이었다("현재의 건강한 식습관을 꾸준히 유지해 주세요", "다양한 영양소 섭취에 초점을 맞추어 식단을 구성해 보세요" 등). 100점인 주나 점수가 없는 주처럼 짚을 insight가 적은 주에는 추천이 비게 된다.

## 결정

- `reason_evidence_refs`가 빈 추천은 지우지 않는다. 다만 문장 검사를 "근거 없음"으로 한다.
  - 숫자는 허용하지 않는다. evidence에 있는 값이어도 ref 없이는 지운다.
  - 날짜는 기간 시작일·종료일만 허용한다.
  - 기여 식품명(`ev-food-*`)이 나오면 지운다.
  - 의료 표현, 카페인 미초과 단정, 타우린 판정, 인과 완화 규칙은 다른 문장과 같다.
- 존재하지 않는 ref를 인용한 추천은 이전처럼 지운다.
- 개수 제한은 두지 않는다. 문제가 보이면 다시 정한다.
- 프롬프트 규칙 9에 "숫자·날짜·기록 식품명이 없는 일반 조언은 `reason_evidence_refs`를 빈 목록으로 둬도 된다"를 더했다.

명세서 9.4는 근거 없는 추천을 지우도록 했다. 숫자·식품을 담은 추천은 지금도 그 규칙을 따르고, 일반 조언만 예외로 둔다.

## 함께 바꾼 것

프롬프트의 `notes` 설명이 "영양소 누락이나 미확인 제품"으로 묶여 있어, 영양소 누락만 있는 주(s07)에도 모델이 "미확인 제품"을 한계로 적었다. `notes`의 세 항목(`records_with_missing_macros`, `stimulant_unknown_item_count`, `unmatched_food_count`)을 따로 설명했다. 미확인 제품 정보는 이후 카탈로그 자동 갱신에 쓸 예정이라 컨텍스트에서 빼지 않는다.

카페인 규칙 5(`partially_assessable`이면 "함량을 확인하지 못한 제품이 있다"고 알림)는 바꾸지 않는다.
