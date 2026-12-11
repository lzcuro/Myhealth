# 골든 코칭 출력: GPT-5.5 API로 합성 시나리오 100건을 생성한다

- 날짜: 2026-11-19
- 상태: 채택
- 관련: `scripts/make_golden_coaching.py`, `tests/golden/coaching/`, `config/models/upper-bound-api.yaml`,
  `2026-11-10-llm-judge-web-gpt-synthetic-only.md`, AGENTS.md 데이터 규칙

## 결정 (사용자)

- 벤치마크 지표는 둘이다: 외부 LLM judge 점수, 자동 검사(Grounding 포함) 통과율.
- 양자화 모델과 비교할 상한(`upper-bound-api`)으로 OpenAI `gpt-5.5`(스냅샷 `gpt-5.5-2026-04-23`)가
  `eval/eval_b/drafts/`의 합성 시나리오 100건에 코칭을 쓴다. 이 출력도 같은 judge와 자동 검사를 받는다.
- 입력은 온디바이스 모델과 같다: 각 시나리오 `llm_input.json`의 system(코칭 프롬프트)·user(분석 요약) 메시지 그대로.
  few-shot·JSON 강제·추가 지시는 넣지 않는다.
- 출력은 `tests/golden/coaching/<모델>/`에 `run_coaching.py`와 같은 기록 형식으로 둔다(파싱·Grounding 결과 포함).
  AGENTS.md의 `tests/golden/`은 기대 Analysis JSON 골든이므로, 코칭 출력은 `coaching/` 하위로 나눠 둔다.

## 외부 전송 범위

- 보내는 것: 합성 시나리오의 `llm_input.json` 메시지 두 개뿐이다. 분석 요약은 `build_coaching_context`가 줄인 것이라
  `food_log` 전체·`sdk_week`·`profile`은 없다.
- 보내지 않는 것: `data/raw/`·`data/interim/`의 실데이터와 그 산출물, 실사용자 run 출력, `analysis.json` 전체.
  스크립트는 `eval/eval_b/drafts/` 밖의 입력을 거부한다.
- 요청에 `store: false`를 둔다.

## 영향

- GPT-5.5는 reasoning 모델이라 temperature를 고정할 수 없다. 재현성은 출력 원문 저장으로 대신하고,
  reasoning effort·모델 스냅샷·프롬프트 sha를 manifest에 남긴다.
