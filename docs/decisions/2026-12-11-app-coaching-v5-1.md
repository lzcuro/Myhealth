# 앱 코칭 프롬프트를 v5.1(줄인 시스템 프롬프트)로 바꾼다

날짜: 2026-12-11
상태: 적용(`baymax_bridge.PROMPT_VERSION = "diet_coaching_v5_1"`, 재생 출력 교체). 기기(S25) 생성 시간 측정 전.
이전 결정: `2026-12-10-app-coaching-v4.md`(앱 v4). v5·v5.1 설계와 PC 결과: `2026-12-10-coaching-v5-concise-prompt.md`.

## 배경

- 목적은 기기 생성 지연을 줄이는 것이다. 접두 캐시(`2026-12-08-llm-prefix-cache.md`)로 시스템 프롬프트는 모델을 올릴 때 한 번 처리하지만, 그 시간도 첫 코칭 전에 든다. 출력 토큰은 생성마다 든다.
- v5.1은 v4와 입력(user 메시지)이 바이트 단위로 같고 시스템 프롬프트만 줄였다. 짧은 id 복원(`restore_draft_refs`)도 v4와 같은 함수다.
- `2026-12-10-coaching-v5-concise-prompt.md`의 "남은 일": v5.1이 judge에서 v4보다 나쁘지 않으면 앱을 바꾼다. 결과는 v4 7.18, v5.1 7.12(같은 시나리오 차이 평균 −0.06, 표준편차 1.67)로 차이가 없다.

## 근거 (trend50 PC, 같은 결정 문서의 표)

| | v4 | v5.1 |
| --- | --- | --- |
| 시스템 프롬프트 토큰 | 2,024 | 1,473 (−27%) |
| 출력 토큰 평균 | 611 | 580 (같은 시나리오 −31, 35/50건 짧음) |
| Grounding passed / modified | 47 / 3 | 49 / 1 |
| 근거 없는 수치 (Grounding 전) | 3 | 1 |
| 핵심 인사이트 포함 | 27/33 | 26/33 |
| 첫 추천이 focus 방향 | 12/34 | 22/34 |
| 문장 속 id 노출 | 0 | 0 |
| judge 평균 | 7.18 | 7.12 |

알고 바꾸는 위험: 비교할 주가 없는 사례에서 "지난주 대비"라고 쓴 사례가 1건 생겼다(trend_043, judge 9 → 4). 첫 주 사용자가 처음 보는 코칭이라 따로 본다(아래 남은 일).

## 결정

1. `android/baymax-demo/app/src/main/python/baymax_bridge.py`의 `PROMPT_VERSION`을 `diet_coaching_v5_1`로 바꾼다. 앱의 다른 곳은 바꾸지 않는다.
   - `prepare()`의 system과 `coaching_system()`(접두 캐시)이 같은 `PROMPT_VERSION`을 읽는다. 8개 시연 시나리오에서 둘이 같은 문자열임을 확인했다.
   - `prompt_files()`가 v5_1에 v3·v3_trend·v3_act의 context.yaml을 붙이므로 해석 문장은 v4와 같다. Chaquopy는 저장소 `src/`를 통째로 넣으므로 `diet_coaching_v5_1.md`가 APK에 들어간다(확인함).
2. 재생 출력(`assets/replay/trend_{002,009,012,029,032,036,037,048}.json`)을 v5.1 trend50 run(`20261210_..._diet_coaching_v5_1_fs0_trend50_gpu`, 프롬프트 해시 `d26e7635…`가 현재 파일과 같음)의 같은 시나리오 출력으로 바꾼다.
   - 8건 모두 앱 경로(`prepare` 입력이 run 입력과 같음 → `finish`)에서 파싱된다. Grounding은 passed 7, modified 1(trend_048, 1문장 제거)이고 재생성 요청은 없다. 화면 문장에 ref·짧은 id가 없다.
3. v4 프롬프트 파일과 v4 결정은 그대로 둔다. 되돌릴 때는 `PROMPT_VERSION`과 재생 출력만 v4 run으로 바꾼다.

## 남은 일

- S25 GPU에서 trend_032로 측정한다(관리자 앱 bench, `llm_stats`의 `prefill_tokens`·`decode_tokens`·`decode_tps`, 모델 올린 뒤 접두 캐시 처리 시간). 예상: 시스템 프롬프트 처리 약 −550토큰, 출력 약 −30토큰.
- 비교할 주가 없을 때 "지난주 대비"를 쓰지 않도록 규칙 3번 문구를 고칠지 정한다. 고치면 프롬프트 버전을 올리고 trend50 자동 검사부터 다시 한다.
