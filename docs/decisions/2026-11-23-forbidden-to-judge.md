# 금지 표현 판정을 자동 검사에서 LLM judge로 옮긴다

- 날짜: 2026-11-23
- 상태: 채택
- 관련: `src/baymax/eval/coaching_checks.py`, `scripts/check_coaching.py`, `scripts/make_judge_cases.py`,
  `eval/eval_b/judge/judge_prompt_v2.md`, `tests/unit/test_coaching_checks.py`, `2026-11-23-grounding-numbers-only.md`
- 바꾸는 결정 (파일은 그대로 두고 이 문서가 우선한다):
  - `2026-11-23-grounding-numbers-only.md`의 "금지 표현 검사(`forbidden`)는 그대로다" → 자동 검사에서 뺀다.
  - `2026-11-19-grounding-fp-from-golden.md`의 검사기 오탐 수정 1·4(`NEGATED_JUDGEMENT`, `NEGATED_SKIP`) → 정규식 자체를 없앤다.
  - `2026-11-03-eval-b-scenario-schema.md`의 `forbidden` 판정 방식("자동 1차 판정, 사람 검수") → LLM 채점.
  - `2026-11-19-golden-coaching-gpt55-api.md`의 벤치마크 지표 "자동 검사 통과율" → 금지 표현이 빠진 통과율이다.

## 배경

Grounding을 수치 검사로 줄이면서(같은 날 결정), 문장의 뜻을 정규식으로 추정하는 일은 LLM judge에 넘기기로 했다.
자동 검사(`coaching_checks.FORBIDDEN`)의 금지 표현 판정도 같은 방식이었다. "카페인 + 넘은", "굶·거르" 같은 문구 목록으로 판정했다.
그래서 Grounding과 같은 문제를 겪었다.

- "넘은 날이 0일", "먹지 않은 날로 보지 않고"처럼 맞는 문장이 걸렸다. 2026-11-19에 예외 정규식으로 막았다.
- 예외 목록 밖의 표현은 계속 걸리거나 빠져나간다.

## 결정 (사용자)

금지 표현도 judge가 판정한다.

- `coaching_checks`의 `FORBIDDEN`(정규식 판정), `forbidden_hits`, 문구 목록(`MEDICAL_TERMS`, `NOT_OVER_PHRASES` 등)을 없앤다.
  `check_scenario` 결과와 `passed()`에서 `forbidden` 항목을 빼고, `checks.md`에서도 그 칸을 뺀다.
- 코드와 뜻은 `FORBIDDEN_CODES`(코드 → 뜻)에 둔다. 판정에는 쓰지 않고, 시나리오 생성기가 코드를 확인하는 데만 쓴다.
- judge 입력의 `scenario`에 `forbidden`을 넣는다. `causal_claim`은 세지 않으므로(2026-11-10 결정) 빼고 보낸다.
- `judge_prompt_v2.md`에 "금지 표현" 표를 넣는다.
  - 문구가 아니라 뜻으로 판단한다.
  - 규칙을 옮긴 문장과 없다고 말한 문장은 해당하지 않는다.
  - 하나라도 있으면 해석 오류이고 5점 이하다.
- `tests/unit/test_coaching_checks.py`가 judge 프롬프트 표의 코드와 `FORBIDDEN_CODES`(`causal_claim` 제외), 그리고 시나리오 파일의 코드가 맞는지 확인한다.

## judge 프롬프트와 `preamble.md`

judge가 실제로 받는 첫 메시지는 run의 `judge/preamble.md`다. `make_judge_cases.py`가 `judge_prompt_vN.md`에 코칭 시스템 프롬프트와
"준비됨" 안내를 붙여 만든다. 따라서 채점 지침을 고칠 때는 `judge_prompt_vN.md`를 고치고 `make_judge_cases.py`를 다시 실행한다.
`preamble.md`는 직접 고치지 않는다.

확인해 보니 2026-11-19 채점에 쓴 `preamble.md`(GPT-5.5, gemma 공통)의 10점 기준(네 가지 조건)이 `judge_prompt_v1.md`에 반영되어 있지 않았다.
`judge_prompt_v1.md`를 그 `preamble.md`와 같게 맞췄다. 지금 v1로 다시 만들면 그때 보낸 지침과 같다. v2도 이 10점 기준에서 시작한다.

## 영향

- 자동 검사 항목은 근거 없는 수치, ref, priority, 기록 공백 날짜, insight 포함이다.
- **GPT-5.5 골든**: 자동 검사 98 → 100/100. 빠진 2건은 `sleep_claim` 2건(R-021, R-022)이며, 이제 judge v2가 감점한다.
- **judge 점수**: 금지 표현이 점수 안으로 들어가므로 v1과 v2 점수는 비교하지 않는다. 모델끼리 비교하려면 둘 다 v2로 다시 채점한다.
  `tests/*/judge/`의 기존 `preamble.md`, `cases.jsonl`은 v1로 보낸 기록이라 그대로 둔다.
- judge 출력은 여전히 `overall_score`와 `reason`뿐이다(2026-11-13 결정). 금지 표현 위반 건수를 따로 세려면 출력 형식을 바꿔야 하며,
  이 결정에는 넣지 않았다.
- 자동 검사의 "기록 공백 날짜"(`wrong_gap_dates`)는 아직 문구 목록(`GAP_WORDS`)으로 "기록이 없다고 말한 문장"을 찾는다. 같은 종류의 검사이며 남겨 두었다.
