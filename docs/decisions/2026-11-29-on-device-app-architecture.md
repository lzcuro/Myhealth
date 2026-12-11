# 온디바이스 앱 구조: 한 APK 안의 데이터·분석·LLM, 식단 코칭 버튼 하나

날짜: 2026-11-29
상태: 초안 (android/ 구현은 6주차부터. AGENTS.md 작업 규칙 10)

## 배경

- 온디바이스 주 후보는 Gemma 4 E4B QAT Mobile (Text-only)이다 (`2026-11-29-e4b-mobile-primary-candidate.md`). 기기 실행 엔진은 LiteRT-LM이다.
- 앱의 LLM 기능은 식단 코칭 하나이고, 대화·도구 선택과 러닝·수면 코칭은 보류했다 (`2026-11-29-scope-diet-coaching-only.md`).
- 지금까지의 평가(Eval-B 합성 시나리오 100건, judge)는 "고정 시스템 프롬프트 `diet_coaching_v1` + 엔진이 만든 Analysis JSON → Coaching Draft JSON → Grounding" 경로를 쟀다. 버튼 하나로 이 경로만 실행하면 평가 조건이 곧 사용 조건이 된다.

## 결정

### 1. 한 APK, 네 모듈

앱 하나에 아래 모듈을 둔다. 경계는 Python 저장소와 같다. 각 모듈의 Kotlin 이식은 Python 골든 출력과 같은지로 검증한다(AGENTS.md 작업 규칙 9).

| 모듈 | 하는 일 | Python 대응 | 검증 |
| --- | --- | --- | --- |
| health-data | Samsung Health Data SDK로 식단 원본 읽기 → 표준 식사 스키마 → 온디바이스 Health DB(원본·정규화·Skill 출력) | `etl/`, `db/` | 같은 원본으로 같은 `FoodRecord` |
| diet-engine | `weekly_diet_analysis` → Analysis JSON | `skills/diet/` | `tests/golden/`과 같은 Analysis JSON |
| llm | 모델 적재·생성. 공통 인터페이스 뒤에 LiteRT-LM 구현을 둔다 | `agent/backends/base.py`, `litert_lm` | 아래 3의 기기 평가 |
| grounding | 출력 파싱, 근거 없는 수치 제거, 표현 완화 | `grounding/`, `agent/parse.py` | 같은 초안으로 같은 통과본 |

- 엔진·Grounding이 숫자를 책임지고 LLM은 문장만 만든다는 원칙(README 처리 순서)을 기기에서도 그대로 지킨다. Grounding을 기기에서 빼지 않는다. PC 평가의 "수치 환각 0"은 Grounding을 거친 값이다.
- llm 모듈은 엔진 API를 다른 모듈에 드러내지 않는다(AGENTS.md 작업 규칙 4). 모델이나 엔진을 바꿔도 나머지 모듈은 그대로 둔다.

### 2. 흐름

```
[식단 코칭 버튼]
  → weekly_diet_analysis(rolling 7일) → Analysis JSON
  → 코칭 프롬프트(diet_coaching_v1) 조립 → LLM → 파싱 → Grounding
  → 화면 (summary, 관찰, 추천, chart_refs로 엔진 값 차트)
```

- 사용자가 입력하는 문장은 없다. LLM이 받는 것은 고정 프롬프트와 Analysis JSON뿐이다.
- 기간 선택(지난 rolling 7일 외)을 넣는다면 엔진 인자로만 넘기고 프롬프트는 바꾸지 않는다.

### 3. 기기에 올리기 전에 기기에서 같은 평가를 돈다

PC 평가는 transformers·float32·KV 캐시 float32였고, 기기는 LiteRT-LM·KV 캐시 int8이다. 기기 결과를 따로 재야 한다.

1. 앱의 디버그 진입점에서 합성 시나리오 Analysis JSON 100건(`eval/eval_b/drafts`)을 버튼과 같은 경로(프롬프트 조립 → LLM → 파싱 → Grounding)로 돌린다.
2. 출력은 `run_coaching.py`와 같은 기록 형식(JSON)으로 내보내 PC로 가져온다. 실데이터가 아니라 합성 시나리오만 내보낸다.
3. PC에서 `check_coaching.py`와 judge를 그대로 적용하고, PC Mobile run과 사례별로 비교한다.
4. 같은 run에서 지연(prefill·decode)과 피크 메모리를 잰다. 기준은 제안서의 S25 목표다.

이 평가 전에는 E4B Mobile을 주 후보로 확정하지 않는다.

### 4. 실행 방식

- **프롬프트 고정**: 앱에 `prompt_version`과 프롬프트 sha256을 넣고, 생성 결과마다 기록한다. 채팅 템플릿과 Analysis 요약 방식은 PC 평가 경로와 바이트 단위로 같아야 한다.
- **실패 대체 경로**: 파싱 실패, 생성 시간 초과, Grounding 뒤 summary가 빈 경우에는 LLM 없이 Analysis JSON의 insight와 엔진 제한 문장만으로 만든 기본 화면을 보여 준다.
- **기록이 적은 주**: 엔진이 분석 불가로 판정하면 LLM을 부르지 않고 제한 문장만 보여 준다.
- **미리 생성**: 주간 분석이 확정되면 충전 중에 코칭을 미리 만들어 Analysis JSON 해시를 키로 저장한다. 버튼은 저장본이 있으면 바로 보여 주고, 없을 때만 생성한다. 같은 Analysis JSON이면 다시 생성하지 않는다.
- **모델 적재**: 필요할 때 올리고 생성이 끝나면 내린다. 3 GB대 모델이 상주하면 시스템이 앱을 정리할 수 있다.
- **진행 표시**: 생성 중에는 진행 상태를 보여 준다. Coaching Draft는 JSON이 끝나야 Grounding할 수 있으므로 문장 단위 스트리밍은 하지 않는다.

### 5. 모델 파일과 개인정보

- 모델 가중치는 APK에 넣지 않는다. 처음 실행 때 앱 전용 저장소에 받거나(개인용은 adb로 넣는다), 모델 카드(`config/models/<id>.yaml`)의 sha256과 맞는지 확인한 뒤 쓴다.
- 식단 읽기·분석·코칭 경로는 네트워크를 쓰지 않는다. Samsung Health 원문, DB, 중간 산출물, 코칭 결과를 기기 밖으로 보내지 않는다(AGENTS.md 금지 항목). 모델을 받는 경로만 네트워크를 쓴다.

## 열린 질문

- LiteRT-LM의 문법 제약 디코딩 지원 여부. 지원하면 Coaching Draft 생성에 JSON 제약을 건다. PC에서 제약 없이도 파싱 100/100이었지만 기기 수치가 다르다.
- 미리 생성한 코칭의 보관 위치(Health DB의 Skill 출력 계층)와 보관 기간.
- Samsung Health Data SDK: 개인 기기 개발자 모드로는 읽을 수 있다. 다른 사용자에게 배포하려면 파트너 승인이 필요한지 확인한다.

## 알려진 한계

- 3의 기기 평가 전까지 기기의 품질·지연·메모리는 PC 결과로 추정한 값이다.
