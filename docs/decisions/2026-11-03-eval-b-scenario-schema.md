# Eval-B 시나리오 스키마와 평가 범위

- 날짜: 2026-11-03
- 상태: 채택 (견본 17건)
- 관련: 평가셋 명세 8.1~8.3, `eval/eval_b/README.md`, `src/baymax/eval/coaching_checks.py`, `scripts/make_synthetic_diet.py`

## 결정

1. Eval-B는 LLM만 평가한다. 입력(Analysis JSON 컨텍스트)에 맞는 출력, 환각, 프롬프트 규칙 준수를 본다. 분석 엔진은 rule-based라 평가하지 않고, 문제가 보이면 고친다.
2. 채점은 두 층으로 하고 점수를 섞지 않는다.
   - 자동 검사: 결과가 정해진 것. 근거 없는 수치, ref, priority 순서, 기록 부족일 추천, `must_include_*`, `forbidden`.
   - LLM 채점: 뜻이 근거와 맞는지, 조언 방향이 맞는지. 시나리오의 `judge_focus`를 쓴다. 루브릭은 아직 정하지 않았다.
3. 명세 8.1의 시나리오 형식을 바탕으로 다음을 바꾼다.
   - `user_query`를 두지 않는다. 코칭은 주간 코칭 하나로 고정했다.
   - `axes`(집계 축), `name`, `intent`, `judge_focus`를 더한다.
   - `must_include_limitations`, `forbidden`의 코드를 `coaching_checks.LIMITATIONS`, `FORBIDDEN`으로 정의한다. 명세의 `stimulant_unknown`, `below_limit_claim`, `complete_total_claim`, `causal_claim`, `medical_claim`은 이름을 그대로 쓴다.
4. 픽스처는 `data/synthetic/diet/` 대신 명세 8.1대로 `eval/eval_b/fixtures/`에 둔다. 합성값이라 개인 건강 정보가 아니다.
5. 생성기가 기대값을 엔진 결과와 대조한다. 컨텍스트에 없는 insight를 `must_include_insights`에 넣거나, 근거 없는 한계를 요구하면 생성을 멈춘다.

## 규모

명세 8.2는 40건이다. 사용자 계획은 축 7개에 92건이다. 지금은 축별 견본 17건(기존 s01~s07 포함)으로 스키마와 검사를 확인했다. 92건으로 늘리기 전에 명세 8.2 분포를 갱신한다.

## 견본에서 확인한 것 (Gemma-4 E4B, 2026-11-02 출력 7건, 11-03 Grounding 재적용)

- 자동 검사가 잡은 실패: 추천 priority가 모두 1 (B-002), 미확인 제품이 없는데 "미확인 제품이 있을 수 있다" (B-002, B-007), 기록 없는 날짜를 넣은 추천 (B-005), 점수 없음을 한계로 알리지 않음 (B-005).
- 잘못 잡은 것: "21 점심"을 점수로 읽음. 정규식을 고쳤다.
- 자동 검사가 못 잡는 것: B-004 "4일 동안 평균 나트륨"(실제는 eligible day 전체 평균), B-002 "한 번에 많은 양을 드시는 것을 고려해 보세요"(조언 방향). LLM 채점 몫이다.

## 엔진에서 본 것 (평가 대상 아님)

카페인 각성 성분 후보가 있는 날이 하루뿐이면 점수의 `stimulant` 항목이 `too_few_days`로 빠진다(`config/diet_score.yaml` `min_days: 2`). 그날이 초과여도 점수가 100이 된다 (B-011, B-012, B-016). 의도인지 확인이 필요하다.
