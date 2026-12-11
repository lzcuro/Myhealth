# 카페인 일별 판정: 끼니 기록이 부족한 날도 기록된 것으로 판정

- 날짜: 2026-11-03
- 상태: 채택
- 관련: `src/baymax/skills/diet/analysis.py` `_caffeine_decision`
- 대체: `2026-10-28-diet-score-and-sdk-nutrition.md` "카페인 일별 판정" 표의 `partially_assessable` 조건 중 "eligible day가 아님"

## 배경

실데이터(2026-10-21 ~ 10-27)에서 10-21은 저녁만 기록됐고 몬스터 제로 슈거(카탈로그 확인, 100 mg)가 있었다. 미확인 품목이 없는데도 eligible day가 아니라는 이유로 `partially_assessable`이 되어, 기간 상태도 `partially_assessable`이 됐다. 프롬프트 규칙 5는 이 상태를 "함량을 확인하지 못한 제품이 있다"로 알리게 하므로 사실과 다른 문장을 유도한다.

사용자 결정: 기록되지 않은 끼니는 누락일 수도, 먹지 않은 것일 수도 있다. 굳이 판정을 미루지 말고 기록된 것으로 분석한다.

## 결정

| 상태 | 조건 |
| --- | --- |
| `over_limit` | 확인된 합계 > 한도 (변경 없음) |
| `no_stimulant_items` | 후보 식품 없음 (변경 없음) |
| `partially_assessable` | **미확인 품목이 있을 때만** |
| `below_limit` | 후보가 모두 확인됐고 합계 ≤ 한도. eligible day 여부와 무관 |

- 모든 수치가 이미 "기록된 식사 기준"이므로 카페인도 같은 기준을 따른다.
- 식단 점수 stimulant component는 이제 끼니 기록이 부족한 날의 `below_limit`도 판정일로 센다. 실데이터는 판정일 1일로 `min_days: 2`에 못 미쳐 점수는 80 그대로다.
- Eval-B 합성 시나리오 27건의 엔진 결과는 바뀌지 않았다.
