# Evidence 용어집 (LLM judge 입력용)

- 날짜: 2026-11-03
- 상태: 채택
- 관련: `config/evidence_glossary.yaml`, `src/baymax/agent/glossary.py`

## 배경

LLM judge가 코칭 문장의 뜻이 맞는지 판단하려면 각 evidence ref의 정의가 필요하다. 예를 들어 평균이 어느 날들의 평균인지, 비율이 기간 비율인지 끼니 비율인지를 알아야 한다. judge에게 analysis.json 전체를 주지는 않는다. 모델이 보지 못한 정보로 채점하게 되기 때문이다.

## 결정

- ref 패턴, insight rule_id, 상태값(카페인 판정, 점수 상태, 미판정 이유)의 정의를 `config/evidence_glossary.yaml` 한 곳에 둔다. 자주 틀리게 읽는 뜻은 `not`에 적는다. 계산의 기준은 `skills/diet/evidence.py`와 `analysis.py`다.
- judge 입력에는 컨텍스트에 실제로 나온 항목의 정의만 골라 붙인다 (`glossary.render_glossary`, 800~3,200자). 미확인 카페인 제품 설명(`when_unknown`)은 그런 제품이 있는 입력에만 붙인다.
- 코칭 모델 입력에는 넣지 않는다. 프롬프트는 `diet_coaching_v1` 그대로다 (사용자 결정).
  - 모델 입력에 붙이는 v2를 시험해 보았다. 미확인 제품 설명이 늘 붙던 첫 시험에서는 모델이 그 문장을 한계로 옮겨, 없는 미확인 제품 언급이 27건 중 3건에서 11건으로 늘었다. v2는 지웠다.
- 엔진이 만드는 모든 ref에 정의가 있는지 테스트로 확인한다 (`tests/unit/test_glossary.py`). 새 ref를 만들면 용어집도 고쳐야 테스트가 통과한다.

## 남은 점

judge는 모델이 받지 못한 정의로 채점한다. 그래서 의미 오류가 모델의 해석 실수인지, 입력 설명이 모자란 탓인지 구분되지 않는다. judge 결과를 볼 때 이 점을 감안한다.
