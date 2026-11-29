# "각각" 나열 문장의 영양소 묶기

날짜: 2026-11-24

## 문제

Gemma-4 E4B BF16, Q8_0, Q6_K가 같은 문장에서 수치 환각으로 걸렸다.

> 단백질(49.5g/day), 섬유질(10.2g/day), 칼륨(1175.0mg/day)이 각각 참조 기준(65g/day, 25g/day, 3500mg/day)보다 낮게 관찰되었습니다.

65g과 25g은 analysis의 단백질·식이섬유 참조 기준(`ev-ref-protein_g-min`, `ev-ref-fiber_g-min`)에 있는 값이다. 절을 쉼표로 나눈 뒤 숫자를 같은 절이나 앞 절의 영양소에 묶다 보니, 두 값이 "칼륨"(mg)에 묶여 근거 없음으로 판정됐다. 지어낸 수치가 없는데 양자화 실험의 기준점(BF16)이 수치 환각 1건으로 기록됐다.

## 결정

- 문장에 "각각"이 있으면 그 문장의 영양 수치는 문장 안 영양소 중 하나의 같은 단위 evidence 값과 맞으면 근거가 있다고 본다(`_tokens`의 `respectively`).
- 어느 영양소의 값에도 없는 수치는 여전히 걸린다. 일수("일")에는 적용하지 않는다.
- 이 규칙을 넣은 뒤 `tests/` 아래 모든 run을 다시 매겼다(`run_coaching.py --regrade`, `check_coaching.py`). 바뀐 것은 Gemma-4 E4B BF16 두 run, Q8_0, Q6_K의 이 문장 한 건씩이다. 다른 모델과 GPT-5.5 참고 run의 결과는 그대로다.

## 남은 오탐

- Kanana `combo_few_food_refs`의 65g은 "각각" 없이 절을 넘어 나열한 문장이라 그대로 걸린다(`2026-11-23-grounding-score.md` 이후 알려진 오탐).
- EXAONE `real_started_saturday`의 "기록 누락 3일"이 나트륨에 묶이는 오탐도 그대로다.

## 관련

- `src/baymax/grounding/validate_evidence.py` `_tokens`
- 테스트: `tests/unit/test_grounding.py::test_respectively_list_binds_to_any_nutrient_in_sentence`
- 이전 결정: `2026-11-23-grounding-numbers-only.md`, `2026-11-23-grounding-spaced-dates-and-nutrient-position.md`
