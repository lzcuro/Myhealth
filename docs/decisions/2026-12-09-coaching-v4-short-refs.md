# 코칭 프롬프트 v4: evidence ref를 짧은 id로 바꿔 입력·출력 토큰을 줄인다

날짜: 2026-12-09
상태: PC 생성·자동 검사·judge 완료(trend50, v4 평균 7.18/10). 앱 적용은 `2026-12-10-app-coaching-v4.md`.

## 배경

- S25 GPU에서 코칭 한 번은 58초이고 그중 출력 생성이 40초(약 19 tok/s)다. 출력 토큰 수가 거의 그대로 시간이 된다(`2026-12-08-llm-prefix-cache.md`).
- v3_act 출력 765~916토큰(PC, trend_032·036·012)을 나눠 보면 한국어 문장 36~40%, evidence ref 19~27%, JSON 들여쓰기·줄바꿈 23~26%다.
- ref 하나(`ev-trend-sodium_days_above-w-1` 등)가 Gemma 토크나이저로 평균 10토큰을 넘는다. trend50 입력의 user 부분 평균 1,493토큰 가운데 ref가 332토큰(22%)이다.

## 결정

1. **ref → 짧은 id** (`src/baymax/agent/coaching_v4.py`)
   - `ev-trend-*`는 `t1, t2…`, `ev-food-*`는 `f1, f2…`, 나머지는 `e1, e2…`. 숫자는 한 자리가 한 토큰이라 id 하나가 2~3토큰이다.
   - 종류 글자(t, f, e)는 남긴다. 시스템 프롬프트 규칙("첫 관찰은 주간 비교 근거", "기록 식품 근거")이 종류로 ref를 가리킨다.
   - 번호는 입력에 처음 나온 순서다. 같은 analysis면 늘 같은 id가 나오므로 따로 저장하지 않는다.
   - 해석 문장 속 ref 언급(`(ev-days-without-records)`, `ev-food-* 는`)도 id로 바꾼다.
   - 입력 내용(판정 문장, 값, 범위 설명, 추천 재료)은 v3_act와 같다(`tests/unit/test_coaching_v4.py`가 id만 지운 구조를 비교한다).
2. **출력의 id는 파싱 직후 원래 ref로 되돌린다** (`coaching.restore_draft_refs`). Grounding, 평가 검사, 화면은 원래 ref만 본다. 모르는 id는 그대로 둬서 평가의 "없는 ref" 검사가 잡는다. `run_coaching.py`는 모델이 쓴 그대로의 초안을 `draft_raw_refs`에 남긴다. `baymax_bridge.finish()`도 같은 함수를 부른다(v3_act에서는 아무것도 바꾸지 않는다).
3. **시스템 프롬프트** `diet_coaching_v4.md`: v3_act에서 ref 설명을 id로 고치고, 9번 규칙에 "id는 `evidence_refs`·`reason_evidence_refs`에만 쓰고 문장 안(괄호 포함)에는 쓰지 않는다"를 더했다. 출력 형식 절 끝에 "`title`·`summary`·`claim`·`action` 문장 끝이나 괄호에 `(t1, e3)` 같은 id 목록을 붙이지 않는다"를 더했다(아래 결과의 노출 때문). 출력 형식(코드 펜스, 들여쓴 JSON)은 v3_act와 같다.
4. **출력을 한 줄 JSON으로 받는 안은 버린다.** 들여쓰기·줄바꿈·코드 펜스 없이 쓰게 하면 Gemma 4 E4B가 `observations` 배열 뒤에서 객체를 닫아 `recommendations`가 빠졌다. 원인 분리(같은 5건, trend_001~004·006):

   | 조합 | 파싱 |
   | --- | --- |
   | 짧은 id + 한 줄 형식 (첫 v4) | 1/6 (trend_001~006) |
   | 짧은 id + 들여쓴 형식 | 5/5 |
   | 긴 ref + 한 줄 형식 | 1/5 |
   | 짧은 id + 한 줄에 관찰·추천 하나씩 | 1/5 |

   출력 공백을 줄이려면 디코딩 단계에서 JSON 문법을 강제해야 한다(LiteRT-LM `ResponseFormat`). 별도로 본다.
5. **평가 도구**
   - `coaching_checks._context_refs`가 `evidence` 칸만 모아서 추천 재료(`action.records`, `repeats`, `meal_average`)의 ref를 "입력 밖 ref"로 셌다. 입력 어디든 키로 나온 `ev-*`를 모으게 고쳤다. v3_act run의 "입력 밖 ref" 36건은 모두 이것이었다.
   - `trend_checks`의 입력 기준을 v3_trend → v3_act로 바꿨다. 추천 재료가 없는 입력에서는 같은 ref 집합이다.
   - `make_trend_judge_cases.py`가 v3_act·v4 run을 받는다. v4 사례는 judge에 v3_act 이름의 입력·시스템 프롬프트와 원래 ref로 되돌린 출력을 보인다. judge 지침이 `ev-trend-<지표>-w-1` 같은 이름으로 주를 읽기 때문이다. 그래서 두 run의 judge 입력은 모델 출력 문장만 다르다. preamble에 v4 모델이 짧은 id 판을 받았다는 것과, 문장 속 짧은 id는 ref 노출로 본다는 것을 적는다.

## PC 결과 (trend50, Gemma 4 E4B QAT mobile text-only, transformers FP32, greedy, GPU 1)

run: `tests/gemma_mobile/20261209_gemma4-e4b-mobile-text_transformers_hf_diet_coaching_{v3_act,v4}_fs0_trend50_gpu/` (커밋하지 않음). `…_v4_…_gpu_draft1/`은 노출 금지 문구를 넣기 전의 첫 판이다.

| 항목 | v3_act | v4 첫 판 | v4 |
| --- | --- | --- | --- |
| 입력 토큰 (채팅 템플릿 포함, 평균) | 3,379 | 3,197 | 3,269 |
| 입력 user 부분 (평균 / 최대) | 1,493 / 2,714 | 1,232 / 2,171 | 1,232 / 2,171 |
| 시스템 프롬프트 | 1,873 | 1,900 | 2,024 |
| 출력 토큰 (평균 / 중앙 / 최대) | 737 / 805 / 1,195 | 616 / 643 / 951 | 611 / 665 / 875 |
| 같은 시나리오 출력 차이 (v3_act 대비) | | 평균 −121, 46/50건 짧음 | 평균 −125, 48/50건 짧음 |
| 파싱 실패 | 0 | 0 | 0 |
| Grounding passed / modified / emptied | 48 / 2 / 0 | 47 / 3 / 0 | 47 / 3 / 0 |
| 근거 없는 수치 (Grounding 전 합계) | 5 | 3 | 3 |
| Grounding 점수 (`grounding_score`) | 48 | 47 | 47 |
| 핵심 인사이트 포함 (Grounding 후, 카페인 미확인 제외) | 22/33 | 25/33 | 27/33 |
| 주간 비교: 방향 반대·비교 안 한 지표·기준 밖을 나아졌다고·비교할 주 없이 비교 | 0·0·0·0 | 0·0·0·0 | 0·0·0·0 |
| 첫 관찰이 trend 인용 / summary가 지난주와 비교 | 42/45, 37/45 | 42/45, 40/45 | 42/45, 40/45 |
| 첫 추천이 focus 방향 | 13/34 | 13/34 | 12/34 |
| 없는 ref / 입력 밖 ref | 5 / 0 | 0 / 0 | 1 / 0 |
| 문장 속 ref·id 노출 (사례 / 문장) | 1 / 3 | 6 / 28 | 0 / 0 |
| 식품·끼니 없는 일반 추천 (추천 수 대비) | 9/134 | 11/130 | 6/129 |

- 노출은 `[tfe]숫자` 또는 `ev-`가 문장에 있는지로 셌다(분석용 집계이고 후처리가 아니다). 일반 추천은 "좋은 습관·균형 잡힌·유지하세요·…줄이기"로 끝나는 추천 수다.
- 출력 차이 약 −125토큰은 대부분 ref 길이다(출력의 ref 약 15개 × 8토큰). S25 GPU 출력 속도(약 19 tok/s)로 약 6~7초다. 입력 user 부분 −261토큰은 접두 캐시 뒤 첫 글자 시간에 그대로 들어간다. 시스템 프롬프트 +151토큰은 앱 시작 때 한 번 처리한다.
- 첫 판의 문제는 문장 끝에 `(t1, t3)`, `(f1: 236.0mg, 2026-10-22, 아침)`처럼 id를 붙이는 것이었다. 9번 규칙만으로는 막지 못했고, 출력 형식 절의 문구로 0건이 됐다.
- v4의 없는 ref 1건은 trend_036의 `f33`(입력의 f id는 f1~f32)이다. v3_act의 5건은 `ev-caffeine-2026-10-22-1`처럼 있을 법한 이름을 지어낸 것이다.
- 지연 시간은 같은 GPU를 다른 작업과 나눠 써서 비교하지 않는다.

## 남은 일

- (2026-12-10) judge와 앱 적용은 `2026-12-10-app-coaching-v4.md`. 기기 생성 시간 측정은 남았다.
