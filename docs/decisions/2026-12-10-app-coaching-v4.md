# 앱 코칭 프롬프트를 v4(짧은 근거 id)로 바꾼다

날짜: 2026-12-10
상태: 적용(`baymax_bridge.PROMPT_VERSION = "diet_coaching_v4"`, 재생 출력 교체). 기기(S25) 생성 시간 측정 전.
이전 결정: `2026-11-30-recommendation-material.md`(앱 v3_act). v4 설계와 PC 결과: `2026-12-09-coaching-v4-short-refs.md`.

## 배경

- v4는 v3_act와 입력 내용·출력 형식이 같고, evidence ref만 `t1`·`f1`·`e1` 같은 짧은 id로 바꿨다. 모델 출력의 id는 파싱 직후 원래 ref로 되돌리므로 Grounding·화면·평가 도구는 그대로다.
- trend50 PC 결과(`2026-12-09-coaching-v4-short-refs.md`): 입력 user 부분 평균 1,493 → 1,232토큰, 출력 평균 737 → 611토큰(같은 시나리오 48/50건 짧음). 핵심 인사이트 포함 22 → 27/33, 근거 없는 수치(Grounding 전) 5 → 3, 문장 속 ref 노출 3문장 → 0. 나머지 자동 검사는 같은 수준이다.

## judge (trend50, 웹 GPT, `judge_prompt_v2.md` + `judge_prompt_v2_trend.md`)

v4 사례는 judge에 v3_act 이름의 입력과 원래 ref로 되돌린 출력을 보였다(`make_trend_judge_cases.py`의 `JUDGE_VIEW`).

| | v3_trend (2026-11-29) | v4 (2026-12-09) |
| --- | --- | --- |
| 평균 / 10 | 6.6 | 7.18 (중앙 7.5, 최소 4, 최대 9) |
| 5점 이하 | 10/50 | 9/50 |
| 10점 | 0 | 0 |
| 비교 해석 오류가 있는 사례 | 3 | 3 (trend_001·008·012) |
| 같은 시나리오 비교 (v4 기준) | | 높음 25, 같음 12, 낮음 13 |

- v3_act trend50 run(2026-12-09)은 judge로 채점하지 않았다. 그래서 v3_trend → v4 향상분 가운데 추천 재료(v3_act)의 몫과 짧은 id(v4)의 몫은 나누지 못한다. 자동 검사에서 v4가 v3_act보다 나쁜 항목은 없었고(첫 추천 focus 방향 13 → 12/34는 1건 차이), judge 평균은 v3_trend보다 0.58 높다. 이 두 결과로 앱을 바꾼다.
- 감점이 남은 곳(5점 이하 9건): 주 값을 바꿔 붙이기(trend_001 "지난주 7일 중 1일", trend_012 summary의 "89점에서 71.4점"), 주간 평균을 하루·한 끼·한 잔의 값처럼 쓰기(trend_005·010·014·015·017), 비율 지표를 "동일"로 쓰기(trend_008), 방향 이름뿐인 추천(trend_050). 숫자 자체는 입력에 있는 값이라 Grounding이 통과시킨다. 프롬프트 v4와 무관하게 v3_trend 때부터 있던 유형이다.

## 결정

1. `android/baymax-demo/app/src/main/python/baymax_bridge.py`의 `PROMPT_VERSION`을 `diet_coaching_v4`로 바꾼다. 앱의 다른 곳은 바꾸지 않는다.
   - `prepare()`가 v4 입력을 만들고, `finish()`가 `restore_draft_refs`로 짧은 id를 원래 ref로 되돌린 뒤 Grounding한다(2026-12-09에 이미 넣은 호출).
   - 접두 캐시(`2026-12-08-llm-prefix-cache.md`)는 `coaching_system()`이 같은 `PROMPT_VERSION`을 읽으므로 v4 시스템 프롬프트(2,024토큰)를 미리 처리한다.
   - 재생성 피드백(`retry_user`)은 프롬프트 버전과 무관하다.
2. 재생 출력(`assets/replay/trend_{002,009,012,029,032,036,037,048}.json`)을 v4 trend50 run의 같은 시나리오 출력으로 바꾼다(`scripts/export_replay.py`). 8건 모두 `finish()`에서 파싱되고 Grounding은 passed 7, modified 1(trend_048)이며 화면 문장에 ref·id가 없다. 재생 출력에 이전 버전(v3_act) 문장을 남기면 짧은 id 복원 경로를 에뮬레이터에서 볼 수 없다.
3. 비교할 주가 없는 입력(첫 주 사용자)은 v4에서도 `trend` 블록이 빠지고 같은 시스템 프롬프트를 쓴다. trend50 안의 첫 주 사례(trend_048 등)는 위 결과에 들어 있다. 단주 Eval-B 기본 세트로는 v4를 돌리지 않았다.

## 남은 일

- S25 GPU에서 trend_032로 생성 시간을 잰다(관리자 앱 bench, `llm_stats`의 `prefill_tokens`·`decode_tokens`·`decode_tps`). 예상: 입력 처리는 user 부분 약 −260토큰, 출력은 약 −125토큰(약 6~7초).
- 단주 Eval-B 기본 세트에서 v4 run 한 번(파싱·Grounding·노출 확인).
- 남은 감점 유형(주간 평균을 하루 값처럼 쓰기, 주 값 바꿔 붙이기)은 별도로 본다.
