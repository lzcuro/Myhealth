
# LLM judge: 웹 GPT 6.2로 합성 시나리오 출력만 채점한다

- 날짜: 2026-11-10
- 상태: 채택 (외부 전송 범위는 사용자 확인 필요)
- 관련: `eval/eval_b/judge/judge_prompt_v1.md`, `eval/eval_b/drafts/`, AGENTS.md 데이터 규칙
- 바꾸는 결정: `2026-11-03-grounding-vs-judge-scope.md`의 judge 범위 ("근거가 맞는지는 판정하지 않는다")를 넓힌다.
  값·ref 정확성은 여전히 judge가 보지 않는다. 다만 숫자 없는 문장의 판정 방향·지어낸 사실 같은 뜻의 오류는 judge가 본다.

## 결정

1. Judge 모델은 웹 GPT 6.2로 한다 (사용자). 양자화 모델 비교에 쓰는 품질 점수를 낸다.
2. Judge 프롬프트는 `eval/eval_b/judge/judge_prompt_v1.md`다. 체크리스트(I 해석, K 핵심 전달, P 우선순위, D 추천의 질, C 일관성,
   L 언어·어조, F 시나리오 judge_focus)를 항목마다 pass/fail/na로 판정한다. fail에는 출력 문장 인용과 major/minor를 붙인다.
   점수 집계는 스크립트가 한다. `overall`(1~5)은 사람 채점과 맞춰 보는 보조 지표다.
3. 규칙 검사가 맡는 필수 수치·ref·형식·금지어는 judge가 채점하지 않는다. 비필수로 정한 표현(공백 일수, 인과 표현, 용량, 추천 수치, 기록 권유)은 감점하지 않는다.
4. 채점 대상은 Grounding 뒤 최종본(`grounded_draft`)이다. 파싱에 실패한 출력은 judge에 보내지 않고 스크립트가 실패로 센다.

## 외부 전송 범위 (AGENTS.md: 외부 API 사용 전 범위·최소화를 남긴다)

- 보내는 것: `eval/eval_b/drafts/`의 합성 시나리오만. 시나리오 한 줄의 `id`, `intent`, `must_include_insights`, `judge_focus`,
  모델이 받은 `llm_input.json`의 분석 요약, 모델 출력의 `grounded_draft`, 코칭 시스템 프롬프트.
- 보내지 않는 것: `data/raw/`의 Samsung Health 내보내기와 그로부터 만든 산출물, `analysis.json` 전체(`food_log` 포함), `sdk_week.json`,
  `profile.json`, 생성 로그(`generation`, `output_text`), Grounding 리포트, 모델 이름·양자화 수준.
- 합성 시나리오는 스크립트(`scripts/realistic_scenarios*.py`)가 만든 가상 사용자다. 식품명은 FatSecret 등록명이며 개인 기록이 아니다.
- 실제 사용자 기록에서 나온 출력은 이 경로로 채점하지 않는다. 필요해지면 새 결정을 남긴다.

## 남은 일

- 사례를 붙여 넣을 묶음 파일을 만드는 스크립트, 판정 JSON을 집계하는 스크립트.
- Judge 검증: 통과한 출력에 오류(판정 뒤집기, 일반론 추천, 반복, 순서 바꿈)를 심어 잡는 비율, 사람 채점 약 30건과의 일치도,
  같은 사례를 다시 채점했을 때의 흔들림.
- 비교 기준 출력(원본 정밀도 또는 q8)과의 pairwise 프롬프트.
