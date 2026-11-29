# 코칭 입력 v3: 엔진이 내린 판정을 해석 문장으로 넘기고, 모델은 옮기기만 한다

날짜: 2026-11-29
상태: 실험 (E4B Mobile run과 judge 결과를 본 뒤 채택 여부를 정한다)

## 배경

E4B Mobile(v1 입력) judge에서 5점을 받은 17건 가운데 다수는 analysis JSON에 답이 있는데 모델이 다르게 읽은 경우였다 (`2026-11-29-e4b-mobile-primary-candidate.md`).

| 오류 | 건수 | v1 입력에서 원인으로 보이는 것 |
| --- | --- | --- |
| 점수 없는 주에 점수 언급 | 5 | `status: insufficient_data`와 함께 항목별 점수(evidence)가 그대로 들어갔다 |
| 카페인 미판정인데 "기준 이하" | 3 | `decision_status: no_stimulant_items`와 함께 `ev-caffeine-over-days-count: 0`이 들어갔다 |
| 기간 값을 한 끼·하루에 붙임 | 4 | 값의 범위(기간 전체/하루 평균/그날 합계)가 시스템 프롬프트의 ref 목록에만 있었다 |
| 반대 방향 조언 | 2 | 추천 방향이 입력에 없고 `facts.status: above/below`를 모델이 해석해야 했다 |

판정은 엔진이 이미 끝냈는데, 모델이 상태 코드와 숫자에서 판정을 다시 추론해야 하는 입력이었다. 규칙 검사로 출력 문장을 사후에 거르는 방식은 쓰지 않는다. 문장 패턴 검사는 정상 문장을 잘못 거른 이력이 있다 (`2026-11-23-grounding-numbers-only.md`).

## 결정

1. 프롬프트 `diet_coaching_v3`를 추가한다. 시스템 프롬프트 `prompts/diet_coaching_v3.md`, 해석 문장 `prompts/diet_coaching_v3.context.yaml`, 구성 코드 `agent/coaching_v3.py`. v1은 그대로 둔다(기존 run 재현용). 이름 `v2`는 2026-11-03 용어집 시험에 쓰고 지웠으므로 건너뛴다.
2. 입력에서 바꾸는 것:
   - 상태 코드 대신 엔진 판정의 한국어 해석(`meaning`)을 준다. 점수·카페인·기록 상태·insight마다.
   - 추천 방향(`direction`: "나트륨 줄이기", "단백질 늘리기")을 준다.
   - evidence 값에 범위 설명을 붙인다: `[값, 단위, 범위]`. 기여 식품은 끼니를 한국어로: `[양, 단위, 날짜, 끼니, 식품명]`.
   - 판정하지 않은 것의 숫자는 보내지 않는다. 점수를 내지 않은 주의 항목 점수, 카페인을 판정하지 않은 주의 카페인 기준·초과 일수.
   - 그 주에 해당하는 해석만 붙인다. 기록에 문제가 없는 주에는 기록 해석을 붙이지 않는다(붙였더니 시험 4건 중 3건에서 summary가 기록 상태로 채워졌다).
3. 바꾸지 않는 것: Analysis JSON, insight 선택(priority ≤ 5, 최대 5개), evidence ref와 값, 출력 JSON 형식, 파서, Grounding, judge 프롬프트. 그래서 v1 run과 같은 사례끼리 비교할 수 있다.
4. 해석 문장에는 숫자·날짜를 넣지 않는다(`tests/unit/test_coaching_v3.py`). 숫자는 evidence에만 있다는 v1의 원칙을 지킨다.
5. 시스템 프롬프트는 73줄에서 45줄로 줄였다. v1의 "ref 뜻" 목록과 상태 코드 설명은 입력의 해석 문장으로 옮겼다. 합성 시나리오 평균 입력 길이(시스템+사용자)는 4,846자에서 3,974자다(−18%).

## 확인 방법

- E4B Mobile (Text-only)로 합성 시나리오 100건을 v3로 돌리고(`tests/gemma_mobile/20261129_gemma4-e4b-mobile-text_*_diet_coaching_v3_*`), judge_prompt_v2로 채점해 v1 run과 사례별로 맞댄다.
- 기대: 위 표의 14건이 줄고, 수치 환각 0과 파싱 100은 유지된다.
- judge 입력의 `analysis_context`는 v3 입력이다. judge는 v1과 다른 컨텍스트를 보므로, 같은 출력이라도 점수가 조금 다를 수 있다.

## 알려진 한계

- 해석 문장은 엔진 판정과 함께 관리해야 한다. 규칙·상태값을 추가하면 `diet_coaching_v3.context.yaml`도 고친다(테스트가 빠진 rule_id·상태값을 잡는다).
- Kotlin 이식 때 이 YAML을 같이 읽어야 앱과 평가의 입력이 같다.
