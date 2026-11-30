# 식단 코칭에 주간 비교를 넣는다: 최근 3주를 엔진이 비교하고, LLM은 나아진 점·나빠진 점과 방향을 쓴다

날짜: 2026-11-29
상태: 채택 (구현 중. 1·2·3단계와 5단계의 시나리오 50건 완료, 4단계 코칭 입력과 평가 run 남음)

## 배경

- 지금 코칭은 버튼을 누른 시점의 rolling 7일 한 주만 본다. 사용자는 이번 주가 지난주보다 나아졌는지 알 수 없고, 코칭도 매주 처음 보는 사람에게 말하듯 쓴다.
- `2026-11-29-weekly-action-goal-loop.md`(초안)는 목표를 고르고 다음 주에 판정하는 고리를 제안했다. 그런데 목표 판정도 결국 "지난주 대비 한 지표"의 비교다. 비교를 먼저 만들면, 목표 선택·저장·기간 관리 없이도 식습관 변화를 알려 줄 수 있다. 목표 루프는 나중에 이 비교 위에 얹는다.
- 원칙은 바꾸지 않는다. 숫자와 판정(개선·악화)은 엔진이 만들고, LLM은 옮겨 쓰고, Grounding이 숫자를 검사한다. 판정 방향을 LLM에 맡기면 E4B Mobile에서 이미 나온 "반대 방향 조언" 오류(`2026-11-29-e4b-mobile-primary-candidate.md`)가 그대로 생긴다.

## 결정

### 1. 범위와 기간

- 입구는 그대로 식단 코칭 버튼 하나다. 버튼을 누르면 최근 3주를 분석한다. 버튼을 누른 날까지의 rolling 7일(W0), 그 전 7일(W-1), 그 전 7일(W-2)이다. 각 주는 지금의 `weekly_diet_analysis`로 따로 분석한다.
- 기존 `weekly_diet_analysis`의 출력은 바꾸지 않는다. 비교는 새 함수가 분석 결과 2~3개를 받아 만든다.
- 3주가 모두 있으면 추세(연속 개선·연속 악화)까지 보여 준다. W-2가 없거나 비교할 수 없으면 W-1 대비만 보여 준다. W0이나 W-1이 비교할 수 없는 주면(`trend.available: false`) 지금 코칭(v3)과 같다. W-1을 건너뛰고 W-2와 비교하지 않는다.
- 앱의 데이터 읽기 기간은 7일에서 21일로 늘어난다. 읽는 데이터는 여전히 식단(`DataTypes.NUTRITION`)뿐이다.

### 2. 비교 지표 (`config/weekly_trend.yaml`)

지표마다 좋아지는 방향, 변화 없음으로 볼 폭, 비교 조건을 둔다. 기준값(나트륨 2,300 mg 등)은 복사하지 않는다. 각 주 분석에 이미 들어 있는 판정과 값을 쓴다(AGENTS.md 작업 규칙 1).

| 지표 id | 값 (각 주 분석에서) | 좋아지는 방향 | 변화 없음 (초기값) | 비교 조건 |
| --- | --- | --- | --- | --- |
| `diet_score` | `diet_score.score` | 높을수록 | ±5점 | 두 주 모두 `status: scored` |
| `sodium_days_above` | `weekly_summary.sodium.days_above_count` / `days_assessed` | 적을수록 | 7일 환산 ±1일 | 두 주 모두 `days_assessed` ≥ 최소 일수 |
| `sodium_avg` | `nutrients.sodium_mg.observed_day_average` | 낮을수록 | ±5% | 같음 |
| `caffeine_over_days` | `stimulants.caffeine.over_limit_day_count` | 적을수록 | 0 (하루라도 바뀌면 변화) | 두 주 모두 `decision_status`가 `over_limit` 또는 `below_limit` |
| `nutrient_reference` (`protein_g`, `fiber_g`, `potassium_mg`) | `nutrients.<n>.observed_day_average`, `reference.status` | 기준 미만이면 높을수록 | ±5% | 두 주 모두 `reference.assessed` |
| `energy_share` (`carbohydrate`, `fat`, `saturated_fat`, `sugar`) | `energy_share_pct.values.<n>`, `energy_share_pct.reference.<n>.status` | 범위 안으로 | ±2%p (포화지방 ±1%p) | 두 주 모두 기준 판정이 있음 |
| `eligible_days` | `data_quality.eligible_days` | 많을수록 | ±1일 | 항상 |

- 일수 지표는 판정한 날 대비 비율로 비교한다. 7일 중 3일과 5일 중 3일은 다르다.
- 기준 이상을 이미 지키는 영양소는 평균이 줄어도 악화가 아니다. 두 주 모두 기준 이상이면 `maintained`다.
- 에너지 비율이 범위 밖에서 반대쪽 범위 밖으로 넘어가면(예: 지방 above → below), 개선이 아니라 `still_out`이다.
- 두 주 모두 같은 쪽 기준 밖이면 값을 본다. 기준 쪽으로 폭보다 크게 움직이면 `improved`, 반대로 움직이면 `worsened`, 폭 안이면 `still_out`이다. 화면과 LLM 입력에는 `reference_status`를 같이 넘겨 "나아졌지만 아직 기준 밖"을 구분한다.
- 단백질 에너지 비율은 `nutrition_reference.yaml`에 범위 기준이 없어 뺐다. 단백질은 하루 평균(`protein_g`)으로 본다.
- 변화 없음 폭은 초기값이다. 3주 합성 시나리오(5절)를 돌려 본 뒤 바꾼다.

### 3. 판정

엔진은 지표마다 W-1→W0(필요하면 W-2→W-1도) 판정을 낸다.

| 판정 | 뜻 |
| --- | --- |
| `improved` | 좋아지는 방향으로 변화 없음 폭보다 크게 바뀜, 또는 기준 범위 밖 → 안 |
| `worsened` | 반대 방향으로 크게 바뀜, 또는 범위 안 → 밖 |
| `unchanged` | 폭 안의 변화 |
| `maintained` | 두 주 모두 기준 안 (기준이 있는 지표) |
| `still_out` | 두 주 모두 기준 밖이고, 기준 쪽으로 의미 있게 움직이지 않음 |
| `not_comparable` | 비교 조건을 못 맞춤 |

- 주 단위 비교 조건: 그 주의 eligible day가 `diet_score.yaml`의 `min_eligible_days_per_7` 이상이어야 한다(점수를 내는 조건과 같다). 못 미치는 주는 지표 비교에서 빼고, `eligible_days` 지표만 보여 준다. 기록이 줄어서 생긴 "개선"을 막는다.
- `not_comparable`을 개선·악화로 말하지 않는다. 카페인 음료 기록이 없는 주(`no_stimulant_items`)는 카페인 "개선"이 아니다.
- 추세(`streak`): W-2→W-1과 W-1→W0이 같은 방향이면 `two_weeks_improved` 또는 `two_weeks_worsened`다. 그 밖은 `none`이다.

### 4. 엔진이 고르는 것과 LLM이 쓰는 것

- 엔진이 `highlights`를 고른다. `improved` 최대 2개, `worsened` 최대 2개, 그리고 `still_out` 중 이번 주 insight priority가 가장 높은 것 1개다. 순서는 이번 주 insight priority를 따르고, 없으면 카탈로그의 지표 순서를 따른다.
- 엔진이 이번 주 방향(`focus`) 하나를 정한다. `worsened` 중 첫 번째, 없으면 `still_out` 중 첫 번째, 둘 다 없으면 이번 주 insight 1순위다. 방향 문장은 v3의 `direction` 문구를 그대로 쓴다.
- 화면의 "나아진 점 / 아쉬운 점 / 그대로인 점" 목록은 엔진이 카탈로그 문장 틀에 값을 채워 그린다. LLM 문장이 아니다.
- LLM은 summary(3주 흐름 한두 문장), observations(바뀐 지표와 이번 주 관찰), recommendations(`focus` 중심)를 쓴다.
- 출력 JSON 형식, 파서, Grounding 규칙은 바꾸지 않는다. 비교 evidence(`ev-trend-*`)를 이번 주 분석의 `evidence` 목록에 합친 analysis를 `validate_evidence(draft, analysis)`에 넘긴다. evidence 항목은 기존과 같은 `{ref, path, value, unit}` 형식으로 만든다.

### 5. 구현 단위

| 순서 | 무엇 | 위치 |
| --- | --- | --- |
| 1 | 지표 카탈로그 | `config/weekly_trend.yaml` |
| 2 | 비교 함수: `build_weekly_trend(analyses)`(오래된 주 → 이번 주, 2~3개, 순수 함수)와 3주 분석 실행 함수 | `src/baymax/skills/diet/trend.py`, `executor.py` |
| 3 | 단위 테스트: 방향, 변화 없음 폭, 비율 비교, `not_comparable`, `still_out`, 2주만 있는 경우. GPT 골든 코칭은 만들지 않는다 | `tests/unit/test_trend.py` |
| 4 | 코칭 입력은 v3로 고정한다. 새 입력 버전(v4)을 만들지 않고, v3 구성 코드에 `trend` 블록을 같은 형식으로 더한다. `trend.available`이 false면 지금 v3 입력과 같다 | `agent/coaching_v3.py`, `prompts/diet_coaching_v3.context.yaml` |
| 5 | 3주 합성 시나리오 50건과 평가 (아래 6절) | `eval/eval_b/trend/`, `scripts/build_trend_scenarios.py` |

- v3 고정 이유: 같은 모델에서 v3 입력이 v1보다 judge를 0.3~0.4 올렸다. 비교 기능의 효과와 입력 형식 변화를 섞지 않는다.
- `trend` 블록 설명이 들어간 시스템 프롬프트는 별도 파일(`prompts/diet_coaching_v3_trend.md`)로 둔다. `diet_coaching_v3.md`는 고치지 않아 기존 v3 run을 그대로 재현할 수 있다.
- 4단계 구현 (`--prompt diet_coaching_v3_trend`):
  - 시스템 프롬프트 `diet_coaching_v3_trend.md`는 v3에 `trend` 입력 설명과 쓰는 법 4번(summary는 지난주 대비로 시작, 첫 관찰은 `ev-trend-*` 비교, 첫 추천은 `focus`)을 더했다. v3의 "insights가 비어 있으면 관찰은 `[]`" 규칙은 trend 규칙과 부딪혀(시험 run에서 insight 없는 주의 관찰이 0개) "insights와 trend가 모두 없으면"으로 바꿨다.
  - `trend` 블록의 해석 문장은 `diet_coaching_v3_trend.context.yaml`에 둔다. 지표별 주어, 늘었다·줄었다(엔진이 값으로 정함), 나아짐·나빠짐, 이번 주 기준 상태, 두 주 연속을 붙인다. 숫자는 넣지 않는다.
  - 코칭 입력의 `trend` 블록은 `insights` 앞에 둔다. `highlights` 지표만 넣고, 지난주·이번 주 값(연속 추세면 지지난 주 값도)의 evidence를 붙인다.
  - `trend.available`이 false면 사용자 입력과 시스템 프롬프트 모두 v3와 같다(`tests/unit/test_coaching_v3_trend.py`).
  - 시나리오의 `analysis.json`은 W0 분석에 `trend`와 `ev-trend-*` evidence를 붙인 것(`trend.attach_trend`)이라, Grounding이 지난주 값도 근거로 본다.
- 자동 검사는 `scripts/check_trend_coaching.py`(`src/baymax/eval/trend_checks.py`)다. 문장 규칙이라 의심 목록이고, 뜻은 judge가 본다.

`trend` 출력 모양 (초안):

```json
{
  "schema_version": "0.1.0",
  "weeks": [
    {"label": "W-2", "start_date": "...", "end_date": "...", "eligible_days": 7, "comparable": true},
    {"label": "W-1", "...": "..."},
    {"label": "W0", "...": "..."}
  ],
  "metrics": [
    {"metric_id": "sodium_days_above", "values": [7, 7, 0], "days_assessed": [7, 7, 7],
     "change": "improved", "previous_change": "unchanged", "streak": "none",
     "evidence_refs": ["ev-trend-sodium_days_above-w-1", "ev-trend-sodium_days_above-w0"]}
  ],
  "highlights": ["sodium_days_above", "diet_score", "protein_g"],
  "focus": "protein_g",
  "evidence": [{"ref": "ev-trend-sodium_days_above-w0", "path": "trend.metrics.0.values.2", "value": 0, "unit": "days"}]
}
```

### 6. 평가

- 3주 합성 시나리오를 기존 시나리오에서 만든다. 기존 `sdk_week.json` 세 개의 날짜를 W-2·W-1·W0으로 옮겨 이어 붙이고, 프로필 하나로 엔진을 다시 돌린다. 시나리오마다 프로필(연령대)이 달라 기준 id가 바뀔 수 있으므로, 원래 분석을 이어 붙이지 않는다.
- 구성 목록(`eval/eval_b/trend/compositions.jsonl`)에 주별 원본 시나리오와 기대 판정을 사람이 적는다. 엔진 판정이 기대와 같은지를 검사한다. GPT로 골든 코칭을 만들지 않는다.
- 50건을 만든다. 판정 6가지, 2주만 있는 경우, 기록이 적은 주가 고르게 들어가게 한다.
- 이어 붙일 때 프로필은 하나(M·30세·70 kg)로 고정한다. 원본 시나리오는 모두 19~38세 남성이라 기준 id가 크게 바뀌지 않지만, 주마다 기준이 달라지는 것을 막는다.
- 1~2주 구성은 앞 주를 빈 기록으로 둔다. 앱에서 새 사용자가 버튼을 누를 때와 같은 경로(`weekly_diet_trend`)다.
- 기존 1주 시나리오 100건과 섞지 않는다. 디렉터리는 `eval/eval_b/trend/`(기존은 `eval/eval_b/drafts/`), 시나리오 id는 `trend_` 접두어, run 디렉터리 이름에는 `drafts100` 대신 `trend50`을 쓴다. 원본 시나리오는 이름으로만 참조하고 복사하거나 고치지 않는다.
- 자동 검사: 출력 문장이 엔진 판정과 반대 방향을 말한 경우(악화인데 "줄었다", "좋아졌다")와, `not_comparable` 지표를 개선·악화로 말한 경우를 잡는다.
- Grounding 점수, judge(`judge_prompt_v2`, `analysis_context`는 `trend` 블록이 붙은 v3 입력)를 같이 본다.
  - (2026-11-30 구현) judge 지침은 `judge_prompt_v2.md`에 주간 비교 항목 `judge_prompt_v2_trend.md`를 덧붙인다: 비교 방향 뒤집기, still_out을 개선으로, 주 값 바꿔 붙이기(Grounding이 못 잡는 "지난주 7일 중 1일" 같은 오류), 비교하지 않은 지표 비교, 변화 원인 단정을 해석 오류(5점 이하)로 보고 `trend_errors`에 인용한다. `judge_focus`는 `trend.json`에서 만든 비교 항목 + 이번 주 drafts 시나리오의 항목이다. 묶음은 `scripts/make_trend_judge_cases.py`, 집계는 `scripts/score_trend_judge.py`. 외부 전송 범위는 `2026-11-10-llm-judge-web-gpt-synthetic-only.md`와 같다(합성 drafts를 날짜만 옮긴 시나리오). 점수는 단주 v2 run과 섞어 비교하지 않는다.
- 기존 100건(1주)은 v3 그대로 비교 기준으로 둔다. `trend.available`이 false면 입력이 지금 v3와 같아야 한다(단위 테스트).
- 입력 길이를 v3와 비교해 기록한다. 기기 지연 때문에 `trend` 블록은 `highlights` 지표만 넣는다.

## 흐름 예시

기존 합성 시나리오 셋을 W-2·W-1·W0으로 이어 붙였다고 가정한다(`combo_poor_caffeine_sodium` → `combo_real_like_extra_caffeine` → `ratio_protein_only_low`). 값은 각 시나리오의 실제 엔진 출력이다. 실제 구성에서는 날짜를 옮기고 프로필 하나로 다시 돌리므로 값이 조금 다를 수 있다. 코칭 문장은 예시일 뿐 모델 출력이 아니다.

| 지표 | W-2 | W-1 | W0 | W-1→W0 | 추세 |
| --- | --- | --- | --- | --- | --- |
| 식단 점수 | 55 | 75 | 92 | `improved` | `two_weeks_improved` |
| 나트륨 기준 초과일 | 7/7일 | 7/7일 | 0/7일 | `improved` | `none` |
| 나트륨 하루 평균 | 4,645.0 mg | 3,253.1 mg | 1,943.3 mg | `improved` | `two_weeks_improved` |
| 카페인 상한 초과일 | 4일 | 3일 | 판정 안 함 (카페인 음료 기록 없음) | `not_comparable` | |
| 단백질 하루 평균 (기준 65 g) | 78.1 g | 89.6 g | 49.3 g | `worsened` (기준 안 → 미만) | |
| 탄수화물 에너지 비율 | 47.2% (below) | 46.4% (below) | 74.5% (above) | `still_out` | |
| 지방 에너지 비율 | 36.3% (above) | 31.2% (above) | 14.6% (below) | `still_out` | |
| eligible day | 7 | 7 | 7 | `unchanged` | |

엔진의 선택:

- `highlights`: `diet_score`, `sodium_days_above`(improved, 나트륨 group에서 하나), `protein_g`(worsened), `carbohydrate_share`(still_out). 포화지방 비율도 improved지만 최대 2개라 빠진다. 구현한 비교 함수로 이 세 분석을 돌린 실제 결과다.
- `focus`: `protein_g` → 방향 "단백질 늘리기".
- 카페인은 `not_comparable`이므로 "줄었다"고 말하지 않는다. 화면에는 "이번 주는 카페인 음료 기록이 없어 비교하지 않았습니다"만 나온다.

화면:

```
[식단 코칭]  최근 3주 (W0: 10월 21일 ~ 10월 27일)

나아진 점                                   ← 엔진 목록
 · 나트륨 기준을 넘은 날  7일 → 0일
 · 식단 점수  75 → 92  (2주 연속 상승)
아쉬운 점
 · 단백질 하루 평균  89.6 g → 49.3 g  (기준 미만)
비교하지 않은 것
 · 카페인: 이번 주 카페인 음료 기록 없음

요약 (LLM): 2주 연속 식단 점수가 올랐고, 이번 주에는 나트륨이 기준을 넘은 날이 없었습니다.
           다만 단백질 섭취가 지난주보다 줄어 기준에 못 미쳤습니다.
이번 주 방향: 단백질 늘리기
추천 (LLM): 1. 끼니마다 단백질 식품을 한 가지씩 더해 보세요. ...
```

LLM이 받는 `trend` 블록(v3 입력에 더함, 같은 `[값, 단위, 범위]` 형식, 해석 문장에는 숫자 없음):

```json
"trend": {
  "meaning": "최근 3주를 비교했다. 아래 지표만 바뀌었거나 이번 주에 중요하다. 판정 방향은 엔진이 정했으니 그대로 쓴다.",
  "focus": "단백질 늘리기",
  "metrics": [
    {"meaning": "나트륨 하루 합계가 참조 기준을 넘은 날이 지난주보다 줄었다.", "change": "나아짐",
     "evidence": {"ev-trend-sodium_days_above-w-1": [7, "days", "지난주 기준 초과일"],
                  "ev-trend-sodium_days_above-w0": [0, "days", "이번 주 기준 초과일"]}},
    {"meaning": "단백질 하루 평균이 지난주보다 줄어 기준에 못 미쳤다.", "change": "나빠짐",
     "evidence": {"ev-trend-protein_g-w-1": [89.6, "g/day", "지난주 하루 평균"],
                  "ev-trend-protein_g-w0": [49.3, "g/day", "이번 주 하루 평균"]}},
    {"meaning": "카페인은 이번 주 카페인 음료 기록이 없어 비교하지 않았다.", "change": "비교 안 함", "evidence": {}}
  ]
}
```

## 바꾸지 않는 것

- `weekly_diet_analysis`의 출력, 출력 JSON 형식, 파서, Grounding 규칙, 버튼 하나라는 입구.
- 비교는 기록된 식사 기준이다. 변화의 원인을 단정하지 않는다("~ 덕분에", "~ 때문에" 대신 무엇이 바뀌었는지만 말한다). 기준 비교는 지금처럼 참조 비교로만 말한다.

## 목표 루프와의 관계

`2026-11-29-weekly-action-goal-loop.md`는 초안으로 두고 이 기능 다음 단계로 미룬다. 목표 루프를 다시 열면 이 결정의 지표 카탈로그와 판정을 그대로 쓴다. 목표는 "사용자가 고른 지표 하나의 목표값"으로 정의한다.

## 열린 질문

- 변화 없음 폭(±5점, ±5%, ±1일)이 적당한지. 3주 합성 시나리오와 개인 기록으로 정한다.
- 3주 분석 3번이 기기 지연에 주는 영향. 엔진 분석은 LLM보다 훨씬 짧을 것으로 보지만, S25에서 같이 잰다.
- 미리 생성(`2026-11-29-on-device-app-architecture.md` 4절)의 캐시 키를 3주 분석 해시로 바꿀지.
