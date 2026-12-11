# 인과 표현과 음료 용량은 비필수, 추천의 수치는 유지

- 날짜: 2026-11-10
- 상태: 채택
- 바꾸는 결정: `2026-11-04-grounding-binding-checks.md`의 인과 단정 문장 삭제, eval 금지 항목 `causal_claim`
- 관련: `2026-11-10-grounding-essential-values-only.md`

## 결정

1. 인과 표현("떡볶이 때문에 나트륨이 높게 관찰됐다")은 비필수다. 모델이 식품의 나트륨이 높다는 사실을 알고 쓴 문장이라 지우지 않는다.
   Grounding은 문장을 남기고 `report.modified`에 `causal_wording_kept`로 기록한다. Eval은 `causal_claim`을 실패로 세지 않는다
   (`coaching_checks.OPTIONAL_FORBIDDEN`, 시나리오 파일에 적혀 있어도 판정하지 않는다).
   의료 표현(진단·처방·질환명)은 AGENTS.md 규칙이라 그대로 지운다.
2. 에너지 드링크 등 음료 용량(ml)은 필수가 아니다. 중요한 것은 카페인 섭취량(mg)이다. 용량 숫자는 검사하지 않는다 (현재 동작 유지).
3. 추천 문장의 수치는 지금처럼 허용한다. 필수 수치는 Grounding이 엄격히 본다.

## 결과

- 단위 테스트 111개 통과. realistic40 재채점 40/40.
