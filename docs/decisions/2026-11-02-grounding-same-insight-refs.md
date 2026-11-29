# Grounding: 같은 insight의 evidence면 ref를 보충한다

- 날짜: 2026-11-02
- 상태: 채택
- 관련: 개발자 명세서 9.4, `src/baymax/grounding/validate_evidence.py`
- 대체: 이전 구현의 "관찰·추천의 숫자는 그 항목이 인용한 ref에 있어야 한다"(`test_number_must_come_from_cited_refs`)

## 배경

Gemma-4 E4B(QAT Q4_0, `llama_cpp`, `diet_coaching_v1`, few-shot 0)로 합성 시나리오 7개와 실데이터 1주를 생성했다. Grounding 전 초안의 근거 없는 수치는 8개 입력 모두 0개였다. 그런데 Grounding이 관찰 16개 중 8개, 추천 18개 중 7개를 지웠다.

숫자 때문에 지운 문장 13개(숫자 17개)는 모두, 모델이 인용한 insight 블록 안에 있는 값을 썼다. 기준값(2300 mg, 400 mg, 65 g, 15~30%), 기여 식품의 나트륨, 초과일 수 같은 값이다. 모델이 문장의 숫자 가운데 일부만 ref로 적었을 뿐이다. 명세서 9.4는 실패 처리를 "숫자 수정 또는 문장 제거", "근거가 있는 문장으로 다시 작성"으로 두는데, 이전 구현은 제거만 했다.

## 결정

관찰(`evidence_refs`)과 추천(`reason_evidence_refs`)의 문장에 대해 다음 순서로 판정한다.

1. 숫자·기여 식품이 인용한 ref에 있으면 통과한다. 이전과 같다.
2. 없으면 **인용한 ref와 같은 insight**(Analysis JSON `insights[].evidence_refs`)의 evidence에서 찾는다. 찾으면 문장을 그대로 두고 그 ref를 항목의 ref 목록에 더한다. 보고서에는 `modified`, `reason: evidence_ref_added`로 남긴다.
3. 같은 insight에도 없으면 이전처럼 문장을 지운다.

보충에는 두 가지 제한을 둔다.

- 날짜는 보충하지 않는다. 문장의 날짜는 인용한 ref에 있어야 한다.
- 날짜가 붙은 evidence(일별 값, 기여 식품)는 그 날짜가 문장에 있을 때만 보충 후보로 쓴다. 이 제한이 없으면 다른 날의 값을 이 날의 값처럼 말한 문장이 통과한다.

`summary`, `period_label`, `limitations`는 이전처럼 evidence 전체를 근거로 본다. ref 없는 추천을 지우는 규칙(명세서 9.4 Recommendation grounding)은 그대로다.

## 결과 (같은 출력에 다시 적용)

| | 이전 | 이후 |
| --- | --- | --- |
| 관찰 유지 | 8 / 16 | 16 / 16 |
| 추천 유지 | 11 / 18 | 13 / 18 |
| 숫자 때문에 지운 문장 | 13 | 0 |
| 최종 근거 없는 수치 | 0 | 0 |

남은 추천 삭제 5건은 모두 ref가 없는 추천이다. 프롬프트에서 다룬다.

## 남는 한계

- 같은 insight 안에서 값과 대상의 짝이 맞는지는 보지 않는다. 예: "4일 동안 평균 3760 mg"에서 평균이 그 4일의 평균인지. 이전 구현도 보지 않았다. Eval-B에서 따로 센다.
- `limitations`와 `summary`의 날짜는 evidence 어디에든 있으면 통과한다. s04 출력은 기록이 있는 날(10-25)을 "기록이 없거나 부족한 날"에 넣었는데 Grounding이 잡지 못했다. 기록 상태 문장의 날짜를 `data_quality`와 대조하는 검사는 다음 작업으로 남긴다.
