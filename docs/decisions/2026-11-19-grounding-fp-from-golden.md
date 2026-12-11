# Grounding·자동 검사의 오탐을 GPT-5.5 골든 출력에 맞춰 고친다

- 날짜: 2026-11-19
- 상태: 채택
- 관련: `src/baymax/grounding/validate_evidence.py`, `src/baymax/eval/coaching_checks.py`,
  `tests/unit/test_grounding_golden_fp.py`, `2026-11-19-golden-coaching-gpt55-api.md`

## 배경

GPT-5.5 골든 100건 중 자동 검사 실패가 20건이었다. Grounding은 16건에서 19문장을 지웠는데, 지운 문장은 모두 입력 evidence와 맞았다.

## 결정 (사용자)

골든 출력의 맞는 문장은 Grounding과 검사기를 통과해야 한다. 고칠 때마다 진짜 위반이 계속 걸리는지 테스트로 함께 고정한다.

1. 카페인 "기준 초과 0일"을 허용한다. 컨텍스트가 `ev-caffeine-over-days-count`를 주므로 근거 있는 문장이다.
   `NEGATED_JUDGEMENT`("0일/0 days/하루도/관찰·확인·집계·판정되지 않/초과·넘은 … 없")가 있는 절은 판정으로 보지 않는다.
   Grounding의 `judgement_mismatch`와 검사기의 `caffeine_over_claim`에 같이 적용한다.
   `partially_assessable`일 때 "넘지 않았다"를 막는 규칙(프롬프트 규칙 5, `completeness_wording`, `below_limit_claim`)은 그대로다.
2. 기여 식품 앞의 끼니는 바로 앞 날짜와 짝지어 비교한다("10-22 점심과 10-26 저녁의 X").
3. "먹은 직후"처럼 동사 뒤의 시간어는 식품명으로 보지 않는다.
4. 프롬프트 규칙 4를 옮긴 문장("먹지 않은 날로 보지 않고")은 `skipped_meal_claim`이 아니다.
5. 수면 언급(`sleep_claim`)은 골든이어도 위반으로 둔다.

## 영향

- GPT-5.5: 다시 생성하지 않고 저장된 출력에 Grounding만 다시 적용했다(`--regrade`). 자동 검사 80 → 98/100.
  최종본이 바뀐 16건은 `judge/rejudge_20261119_*.md`로 다시 채점한다.
- gemma 100건(2026-11-13)은 원문 출력이 없어 다시 적용할 수 없다. 같은 기준으로 비교하려면 다시 생성한다.
- 이 수정은 제품 Grounding도 바꾼다. 맞는 문장을 덜 지운다.
- 남은 일: 시나리오 `judge_focus` 중 "카페인 판정이 없는 주에 카페인을 말하지 않는가"(R-041 등)는 결정 1과 어긋난다.
  고치면 judge 입력이 바뀌므로 별도로 정한다.
