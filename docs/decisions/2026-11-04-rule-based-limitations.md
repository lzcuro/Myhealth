# 분석의 한계는 엔진이 만든다

- 날짜: 2026-11-04
- 상태: 채택
- 관련: `src/baymax/skills/diet/limitations.py`, `src/baymax/agent/prompts/diet_coaching_v1.md`, `src/baymax/grounding/validate_evidence.py`, `src/baymax/eval/coaching_checks.py`
- 대체: 명세서 9.3의 Coaching Draft `limitations`를 LLM이 쓰는 부분, `2026-11-03-eval-b-scenario-schema.md`의 한계 코드 판정 방식, `2026-11-03-evidence-glossary.md`·`2026-11-04-grounding-units-and-field-dates.md`의 `records.notes` 전달

## 배경

한계는 해석이 필요 없는 사실이고 필요한 값이 모두 Analysis JSON에 있다. 그런데 모델에게 쓰게 하니, 기록 공백·탄단지 누락·미확인 제품이 없는 16건 가운데 11건을 없는 문제나 빈말로 채웠다. 없는 미확인 제품 언급은 그중 5건이었고, 모두 `limitations` 첫 문장이었다.

## 결정

- `build_limitations(analysis)`가 코드와 문장을 만들어 `analysis["limitations"]`에 넣는다. 코드는 `record_gaps`, `not_scored`, `missing_macros`, `stimulant_unknown`, `age_unknown`이다. 한계가 없으면 빈 목록이다.
- 모델 출력에서 `limitations`를 뺀다. Grounding 통과본의 `limitations`는 엔진 문장으로 채운다.
- 컨텍스트에서 `records.notes`와 개수 ref를 뺀다. 개수 ref는 evidence에 남아 숫자 대조의 근거로 쓴다. `CAFFEINE_DATA_INCOMPLETE`, `DIET_RECORD_GAPS` insight는 추천에 쓸 수 있도록 남긴다.
- 프롬프트 규칙 5에서 "알린다"를 뺀다. 규칙 13(한계는 앱이 표시, 지어내지 않음), 규칙 14(필드 이름·ref를 문장에 쓰지 않음)를 더하고, 출력 절에 칸별 설명을 넣는다.
- 미확인 제품이 없는 입력에서 모델이 미확인 제품을 말하면 Grounding이 그 문장을 지운다 (`no_unknown_products`).
- Eval-B의 `limitations` 항목은 모델 평가에서 뺀다. `must_include_limitations`는 엔진 기대값으로 바꿔 생성기가 확인한다.

## 근거

같은 시드로 32건을 비교했다. 자동 검사 전체 통과는 양쪽 모두 한계 항목을 뺀 기준이다.

| 항목 | 모델이 작성 | 엔진이 작성 |
| --- | --- | --- |
| 자동 검사 전체 통과 | 22 | 26 |
| 금지 표현 통과 | 27 | 32 |
| 없는 미확인 제품 언급 | 5 | 0 |
| insight 포함 통과 | 28 | 27 |
| 없는 ref 인용 없음 | 31 | 31 |
| 평균 프롬프트 토큰 | 2,138 | 2,254 |
| 평균 생성 토큰 | 603 | 530 |

금지 표현 통과가 오른 데에는 `limitations`가 모델 문장 검사에서 빠진 영향도 있다. 모델이 없는 미확인 제품을 summary로 옮겨 쓰지는 않았다 (Grounding 전 0건).
