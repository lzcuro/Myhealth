# 앱에는 식단 코칭만 넣는다. 대화·도구 선택(Eval-A)과 러닝·수면 코칭은 보류한다

날짜: 2026-11-29

## 배경

- 제안서와 요구명세서(`요구명세서.md`)는 여러 Skill(수면·식단·수분·걸음·운동)을 소형 LLM이 고르고 종합하는 에이전트를 목표로 했다. 서비스·Skill 라우팅 정확도 90%(라우팅 평가셋 200문항), 러닝 코치, 대화 화면이 그 범위다.
- `2026-10-15-spec-over-proposal.md`는 식단 MVP의 주 지표를 Eval-A full-match(질문 → `weekly_diet_analysis` 호출과 인자)로 두었다. Eval-A 평가셋(`eval/eval_a/data/`)은 아직 비어 있다.
- 지금까지 실제로 만든 것과 잰 것은 식단 코칭 한 경로다. 엔진이 만든 Analysis JSON → 고정 프롬프트 `diet_coaching_v1` → Coaching Draft → Grounding. Eval-B 합성 시나리오 100건, judge, 양자화·Mobile 비교(e03~e05)가 모두 이 경로다.
- 남은 일정 안에 Eval-A 평가셋 구축, 대화 경로의 안전 규칙과 검사, 다른 Skill 구현을 함께 끝낼 수 없다.

## 결정

1. 앱에 넣는 LLM 기능은 식단 코칭 하나다. 사용자가 식단 코칭 버튼을 누르면 `weekly_diet_analysis`(rolling 7일 기본, 명세서 4.1)를 실행하고, 고정 프롬프트와 Analysis JSON을 LLM에 넣는다.
2. 자유 대화와 LLM의 도구 선택은 만들지 않는다. 따라서 Eval-A(full-match)는 보류한다. `eval/eval_a/`는 지우지 않고 비워 둔다.
3. 식단 MVP의 주 지표는 Eval-B로 바꾼다. 이 결정은 `2026-10-15-spec-over-proposal.md` 표의 "식단 MVP 지표" 행 중 Eval-A 부분을 대체한다. Eval-B 기준은 그 행에 적힌 그대로다.
   - 최종 응답의 근거 없는 수치 0건 (Grounding 점수, `2026-11-23-grounding-score.md`)
   - 핵심 인사이트 포함률 ≥ 85% (자동 검사)
   - judge 평균과 5점 이하 비율 (`judge_prompt_v2`). 비교 기준은 BF16과 GPT-5.5 상한이다.
4. 러닝 코칭과 수면 코칭은 보류한다. 제안서·요구명세서의 러닝 코치, 수면 Skill, 다수 Skill 라우팅 정확도 90%(200문항)는 이번 구현 범위가 아니다. 문서는 고치지 않고 이 결정으로 범위를 좁힌다.
5. 수면과 관련해 지금 지키는 금지 규칙은 그대로 둔다. `weekly_diet_analysis`에 반감기·취침 시 잔존량·수면 비교를 넣지 않고, 코칭 문장의 수면 연결은 `sleep_claim`으로 judge가 본다. 수면 Skill이 없으니 이 규칙이 오히려 더 중요하다.
6. 앱의 데이터 읽기는 식단(`DataTypes.NUTRITION`)만 쓴다. `HealthDiary` 시험 앱의 수면 읽기 코드는 남겨 두되 제품 앱으로 옮기지 않는다.

## 영향

- `eval/experiments/e01_baseline.yaml`, `e02_fewshot_ablation.yaml`의 평가셋에서 `eval_a`를 뺀다.
- `2026-11-29-on-device-app-architecture.md`(초안)는 버튼 입구만 남긴다.
- AGENTS.md의 주 지표 문장과 README의 Eval-A 안내를 이 결정에 맞춘다.

## 다시 열 때

- 대화 기능을 넣으려면 먼저 Eval-A 평가셋(도구 선택·인자, `no_tool`·`out_of_scope` 포함)과 자유 문장용 수치 검사가 있어야 한다. 그 전까지는 버튼 입구만 Eval-B로 검증된 경로다.
- 수면·러닝 Skill을 추가하면 Skill별 엔진, 골든 테스트, 시나리오 평가셋을 식단과 같은 방식으로 만들고, 여러 Skill의 라우팅 정확도는 그때 평가셋으로 다시 정의한다.
