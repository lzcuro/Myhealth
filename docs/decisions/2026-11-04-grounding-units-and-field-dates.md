# Grounding: 단위 대조, 필드 단위 날짜 보충, 기록 개수 evidence

- 날짜: 2026-11-04
- 상태: 채택
- 관련: `src/baymax/grounding/validate_evidence.py`, `src/baymax/skills/diet/evidence.py`, `src/baymax/agent/coaching.py`
- 대체: `2026-11-02-grounding-same-insight-refs.md`의 "날짜가 붙은 evidence는 그 날짜가 문장에 있을 때만 보충"

## 배경

- 기여 식품 ref는 날짜가 같은 문장에 있어야 보충됐다. 추천이 "10월 24일 저녁을 돌아보세요. 짬뽕 국물은 남겨 보세요."처럼 두 문장으로 나뉘면 두 번째 문장이 지워졌다.
- summary와 limitations는 ref가 없어 evidence 전체의 숫자와 대조한다. 단위를 보지 않아 "빠진 기록이 1건"이 우연히 같은 값인 다른 ref(`ev-meal-days-afternoon_snack` = 1)로 통과했다.
- 빠진 기록 수는 evidence에 없어, 맞는 값인데도 근거를 댈 수 없었다.

## 결정

- 보충 후보의 날짜는 문장이 아니라 **같은 필드**(관찰 한 건의 claim, 추천 한 건의 action)의 날짜로 판단한다.
- 숫자 바로 뒤에 mg, kcal, g, %, 일, 건·개, 점이 있으면 같은 단위의 evidence만 근거로 본다. 그 밖의 단위("잔", "회")나 단위 없는 숫자는 지금처럼 값만 대조한다. `count_unsupported_numbers`도 같은 함수를 쓴다.
- `ev-missing-macro-records`, `ev-stimulant-unknown-items`, `ev-unmatched-foods`를 evidence로 노출한다. 해당하는 입력의 `records.evidence`에만 넘긴다. 미확인 제품이 있는 날의 수 `ev-caffeine-unknown-days-count`도 노출해 `CAFFEINE_DATA_INCOMPLETE`에 묶는다 ("7일 모두 미확인"이라는 맞는 문장이 지워지던 문제). 시스템 프롬프트의 고정 표에는 넣지 않는다 (없는 문제를 한계로 옮겨 쓰는 것을 막는다).
- 프롬프트의 `ev-low-meal-coverage-days` 설명을 "주요 끼니 기록이 부족한 날짜"로 바꾼다. "1개 이하"는 모델이 문장에 옮겨 쓰는데 evidence에 없는 숫자다.

## 남은 한계

- 단위까지 같은 작은 정수는 우연히 통과할 수 있다. 완전히 막으려면 summary와 limitations도 ref를 인용해야 하는데, 출력 부담이 커서 하지 않는다.
- 날짜 토큰은 여전히 보충하지 않는다. 기여 식품이 함께 나온 날짜도 인용하지 않으면 문장이 지워진다 (R-001 포화지방 추천).
- 모델이 `notes` 키를 본떠 ref를 지어낸 사례가 1건 나왔다 (`ev-stimulant_unknown_item_count`, R-005). Grounding이 지웠다.
