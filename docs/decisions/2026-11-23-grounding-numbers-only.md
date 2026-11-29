# Grounding은 지어낸 수치만 본다. 문장의 뜻은 LLM judge가 본다

- 날짜: 2026-11-23
- 상태: 채택
- 관련: `src/baymax/grounding/validate_evidence.py`, `src/baymax/eval/coaching_checks.py`, `scripts/check_coaching.py`,
  `scripts/run_coaching.py`, `eval/eval_b/judge/judge_prompt_v2.md`, `scripts/make_judge_cases.py`,
  `tests/unit/test_grounding.py`, `tests/unit/test_grounding_golden_fp.py`
- 바꾸는 결정 (파일은 그대로 두고 이 문서가 우선한다):
  - `2026-11-03-grounding-vs-judge-scope.md`: "값 환각은 Grounding이 모두 잡는다, judge는 근거를 판정하지 않는다"
    → Grounding은 수치 값만 본다. 값과 대상의 결합, 판정 방향은 judge가 본다.
  - `2026-11-02-grounding-same-insight-refs.md`, `2026-11-04-grounding-delete-only-missing-values.md`,
    `2026-11-04-grounding-units-and-field-dates.md`: ref 보충·재할당 → 하지 않는다. ref는 모델이 쓴 그대로 둔다.
  - `2026-11-04-grounding-binding-checks.md`, `2026-11-19-grounding-fp-from-golden.md`의 Grounding 부분:
    영양소 판정 방향, insight 없는 판정, 기여 식품의 날짜·끼니, 기록에 없는 식품 → Grounding에서 뺀다.
  - `2026-11-10-grounding-essential-values-only.md`: 필수 수치만 본다는 원칙은 이어 간다. 섭취 날짜·기록 식품·기준 대비 판정은
    Grounding에서 빼고, "정수 반올림 불허"는 허용으로 바꾼다.
  - `2026-11-10-causal-wording-volume-non-essential.md`: Grounding의 `causal_wording_kept` 기록은 없앤다. Eval에서
    `causal_claim`을 세지 않는 결정은 그대로다.
  - 명세서 9.4의 Medical, Completeness wording, Taurine, Causality 처리 → Grounding에서 빼고 judge로 넘긴다 (아래 "영향").

## 배경

Grounding을 만든 목적은 **양자화 LLM의 환각 정도를 재는 것**이다. Grounding이 많이 걸러 낸 출력일수록 환각이 많다고 본다.

그런데 지금까지의 Grounding은 숫자 대조와 함께, 문장의 뜻을 정규식으로 추정했다(판정 방향, 식품·날짜·끼니의 짝, 기록에 없는 식품,
의료 표현, 미확인 카페인 단정). 이 추정에서 문제가 생겼다.

- **오탐이 지표를 오염시켰다.** GPT-5.5 골든 100건에서 지운 19문장은 모두 입력과 맞는 문장이었다. 숫자를 지어낸 문장은 한 건도 없었다.
  - 16건: "카페인은 기준을 넘은 날이 0일"의 "넘"을 초과 주장으로 읽음
  - 2건: "10-22 점심과 10-26 저녁의 차돌박이"에서 마지막 날짜와 끼니를 짝지음
  - 1건: "먹은 직후"의 "직후"를 식품으로 읽음
- **문구 예외로 고치면 같은 원인이 형태만 바꿔 다시 나왔다.** 2026-11-19 수정 뒤에도 다음과 같았다.
  - 맞는 문장이 지워짐: "드신 즉시", "먹은 순서대로", "10-22와 10-26의 점심·저녁에 드신 차돌박이"
  - 틀린 문장이 통과함: 초과일이 3일인 주의 "카페인이 기준을 넘은 날은 없었습니다", 끼니를 뒤바꾼 "차돌박이(10-22 저녁, 10-26 점심)"
- **원인은 구조에 있다.**
  - 판정 검사는 부정 표현이 있으면 검증하지 않고 건너뛰었다.
  - 식품 검사는 식품 앞 20자의 날짜·끼니만 보았다.
  - 확인하지 못한 것을 틀린 것으로 처리해 문장을 지웠다.

## 결정 (사용자)

**환각의 정의: analysis에서 관측하지 못한 수치를 지어내는 행위.** 이 프로젝트에서 가장 위험한 환각은 수치를 지어내는 것이므로,
Grounding은 이것만 통제한다.

Grounding(`validate_evidence`)이 하는 일은 셋뿐이다.

1. 출력 문장에서 숫자와 단위를 뽑는다.
2. Analysis JSON evidence 가운데 같은 영양소·단위의 값과 비교한다.
3. 일치하는 값이 없으면 지어낸 수치로 보고 그 문장을 지운다.

문장의 뜻을 정규식으로 추정하던 검사는 모두 LLM judge에 넘긴다. 판정 방향, 식품·끼니의 짝, 숫자 없는 수량 주장, 어조,
의료 표현, 미확인 카페인 단정이 여기에 들어간다.

### 세부 규칙

| 항목 | 규칙 |
| --- | --- |
| 검사하는 숫자 | 단위가 mg·g·kcal·%·점인 숫자는 언제나 본다. "일"은 영양소를 말한 절에서만 본다("나트륨이 기준을 넘은 날은 3일"). 단위 없는 숫자, 끼니·잔·ml·건, "7일 중 5일은 기록이 부족"은 보지 않는다 |
| 가리는 것 | 날짜(2026-10-22, 10월 22일, 10/22)와 식품·제품명 속 숫자("닭가슴살 100g", "몬스터 355ml"). 식품명 속 영양소 단어("단백질 쉐이크")도 영양소로 세지 않는다 |
| 숫자의 영양소 | 그 절의 영양소 단어를 쓴다. 없으면 같은 문장의 앞 절, 문장 전체, 필드(관찰 제목+본문) 순으로 찾는다. 끝내 없으면 같은 단위의 evidence 전체와 비교한다 |
| evidence의 영양소 | ref 이름에서 읽는다 (`ev-avg-sodium_mg` → sodium). 지방과 포화지방은 서로 다른 영양소다 |
| 단위만 보는 경우 | kcal과 점. 열량·점수는 영양소 단어와 함께 나와도 그 영양소의 값이 아니다 |
| "N일 중" | N은 기간·판정 일수다. 영양소가 없는 일수 evidence(`ev-days-in-period` 등)도 근거로 본다 |
| 범위 | "15~30%"의 15도 뒤의 단위(%)로 본다 |
| 같은 값 | evidence 값 그대로, 소수 첫째 자리 반올림, 정수 반올림 (3760.2 → "3760.2", "3,760"). 반올림한 값은 지어낸 수치가 아니다 |
| ref | 고치지 않는다. 모델이 쓴 `evidence_refs`, `reason_evidence_refs`를 그대로 둔다. 없는 ref는 자동 검사(`invalid_refs`)가 센다 |
| 출력 조립 | 한계 문장은 엔진이 만든 것으로 바꾸고(`2026-11-04-rule-based-limitations.md`), 없는 차트 id는 뺀다. 문장 검사가 아니라 이전과 같다 |

### 보지 않는 것 (judge가 본다)

다음 문장은 숫자 값이 맞으면 Grounding을 통과한다. `tests/unit/test_grounding.py`의 `test_meaning_is_not_checked`가
통과하는 것을 고정한다.

- 판정 방향 반대("나트륨 섭취량이 부족했습니다"), insight 없는 판정
- 맞는 값을 다른 대상에 붙임: 기준값을 섭취량으로, 평균을 하루 값으로, 다른 날의 값으로, 판정한 일수를 넘은 일수로
- 날짜: 기간 밖 날짜, 식품·끼니의 짝, 기록에 없는 식품
- 숫자 없는 수량 주장("하루도 넘지 않았다", "넘은 날이 없었다")
- 의료 표현, 미확인 카페인 단정, 타우린 판정, 인과 표현, 수면 언급

## 지표

환각 지표는 **근거 없는 수치 수 / 검사한 수치 수**다(`number_stats`). 지운 문장 수는 출력 길이와 한 문장의 숫자 수에 따라 달라지고,
숫자를 쓰지 않는 모델도 0이 되므로 함께 보고만 한다. `count_unsupported_numbers`는 `validate_evidence`가 문장을 지우는 기준과
같은 함수를 쓴다. 이전에는 ref 없이 evidence 전체와 대조하는 느슨한 기준이라 삭제 기준과 달랐다.

- `GroundingReport.numbers_checked`, `numbers_unsupported`: Grounding 전 초안 기준
- `run_coaching.py` 기록의 `grounding.numbers`, `summary.md`의 "근거 없는 수치 / 검사한 수치 (전)" 칸
- `coaching_checks.common_checks`의 `numbers_pre`

## 영향

- **GPT-5.5 골든**: 다시 생성하지 않고 Grounding만 다시 적용했다(`--regrade`).
  - 검사한 수치 632개, 근거 없는 수치 0개, 지운 문장 0개
  - 사용자에게 보이는 문장은 100건 모두 이전 최종본과 같다. ref 보충이 없어져 3건의 ref만 모델이 쓴 대로 돌아갔다
  - judge는 ref를 채점하지 않으므로 기존 judge 점수(v1)는 그대로 유효하다
  - 자동 검사는 98/100으로 같다. 남은 2건은 `sleep_claim`이다
- **gemma 결과**: 2026-11-04 이전 run은 그 뒤 시나리오 `analysis.json`이 다시 만들어져(2026-11-10) 값이 달라졌으므로 다시 적용해도
  비교할 수 없다. 예: `real_family_homecook`의 평균 나트륨이 run에서는 4394.3, 지금 입력에서는 4387.9다.
  2026-11-13 run은 원문 출력이 없다. 같은 기준으로 비교하려면 지금 입력으로 다시 생성한다.
- **자동 검사**(`coaching_checks`):
  - Grounding 삭제 사유에 기대던 `binding` 항목을 없앴다
  - 금지 표현 문구 목록(`MEDICAL_TERMS` 등)은 Grounding에서 이 모듈로 옮겼다. 금지 표현 검사(`forbidden`)는 그대로다
- **judge**: `judge_prompt_v2.md`를 추가했다. v1과 다른 점은 셋이다.
  - "보지 않는 것"을 숫자 값으로 좁혔다. 날짜·식품·끼니는 이제 judge가 본다
  - 해석 오류(1번)에 위 "보지 않는 것" 목록을 넣었다
  - 수치 검증기가 숫자 값만 본다고 judge에 알렸다
  - `make_judge_cases.py`는 v2를 쓴다. **v1 점수와 v2 점수는 섞어 비교하지 않는다.** 모델끼리 비교할 때는 같은 판으로 다시 채점한다
- **제품 경로의 위험**: 의료 표현과 미확인 카페인 단정이 사용자에게 나가기 전에 더는 지워지지 않는다. 지금은 프롬프트 규칙만 막는다.
  - AGENTS.md의 금지 항목(진단·처방 문장 금지, 상한은 출처의 참조 비교로만)은 그대로이며, 지키는지는 평가(judge, 자동 검사 `forbidden`)로만 확인한다
  - 앱(6주차~)에 출시하기 전에 제품 필터를 다시 둘지 따로 정한다
- **명세서 9.4와 다른 점**: Medical, Completeness wording, Causality, Taurine 처리를 Grounding에서 빼고, Recommendation grounding(ref 없는 추천)은
  2026-11-03 결정대로 지우지 않는다. 9.4에서 남는 것은 Evidence reference 중 수치 부분과 Numeric consistency다.
