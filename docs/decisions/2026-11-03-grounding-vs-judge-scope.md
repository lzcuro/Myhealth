# 평가 역할 분담: 값 환각은 Grounding, LLM judge는 추천의 질과 가독성

- 날짜: 2026-11-03
- 상태: 채택
- 관련: `src/baymax/grounding/validate_evidence.py`, `src/baymax/eval/coaching_checks.py`, `config/evidence_glossary.yaml`

## 결정 (사용자)

- 값과 수치에 의한 환각은 **Grounding이 모두 잡는 것**을 목표로 한다. 사용자에게 나가기 전에 지우거나 고치고, Eval-B 자동 검사는 Grounding 전·후를 센다.
- LLM judge는 **추천의 질과 가독성**만 평가한다. 근거가 맞는지는 judge가 판정하지 않는다.

## Grounding이 맡을 범위

| 확인 | 지금 | 할 일 |
| --- | --- | --- |
| ref 존재, 숫자·날짜가 인용 ref의 값 | 있음 | 그대로 |
| 기여 식품명이 인용 ref의 식품 | 있음 | 그대로 |
| 식품명 속 숫자 | 있음 (2026-11-03) | 그대로 |
| 문장의 영양소와 인용 ref·insight의 영양소 | 없음 | 추가 |
| 방향(초과·미달·높음·낮음)과 insight facts.status | 없음 | 추가 |
| 끼니(아침·점심·저녁)와 기여 식품 ref의 meal_type | 없음 (날짜만) | 추가 |
| 숫자 바로 뒤 단위와 ref 단위 | 없음 | 추가 |
| 컨텍스트에 없는 insight를 말하는 문장 | 없음 | 추가 |
| 기록에 없는 식품을 먹었다고 말함 | 없음 | 보류 (2026-11-03) |

맞지 않을 때의 처리는 지금 규칙을 따른다. 같은 insight 묶음에서 맞는 ref를 찾으면 보충하고, 없으면 문장을 지운다.

## judge가 맡을 범위

- 추천의 질: 기록에 맞춘 구체성, 실천 가능성, insight와의 연결, 우선순위.
- 가독성: 문장 길이, 반복, 내부 용어(ref·필드명) 노출, 자연스러운 한국어.
- 용어집(`config/evidence_glossary.yaml`)은 judge가 추천이 insight와 이어지는지 읽을 때 참고로 쓴다.
