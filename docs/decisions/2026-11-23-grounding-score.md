# 벤치마크 Grounding 점수: 파싱 실패도 1점을 뺀다

- 날짜: 2026-11-23
- 상태: 채택
- 관련: `src/baymax/eval/coaching_checks.py`(`grounding_score`), `scripts/check_coaching.py`, `2026-11-23-grounding-numbers-only.md`,
  `2026-11-23-comparison-models.md`

## 결정 (사용자)

시나리오 100건을 100점으로 두고, 다음 건마다 1점씩 뺀다.

- 수치 때문에 Grounding이 문장을 하나라도 지운 건. 한 건에 지운 문장이 여럿이어도 1점이다.
- 파싱에 실패한 건. 모델이 생성은 마쳤지만, 출력이 Coaching Draft JSON(필수 키 다섯 개)으로 읽히지 않은 경우다.
  사용자에게 아무것도 나가지 않으므로 수치를 지어낸 건과 같이 센다.

수치 환각률(근거 없는 수치 / 검사한 수치, `number_stats`)과 파싱 성공률은 점수와 따로 보고한다.
"숫자를 지어냈는가"와 "형식을 지켰는가"를 표에서 구분할 수 있게 하려는 것이다.

## 적용

`check_coaching.py`가 run 디렉터리에 `grounding_score.json`을 쓰고, `checks.md` 맨 위에 점수를 적는다.

| 모델 | 점수 | 파싱 실패 | 수치로 걸러진 건 |
| --- | --- | --- | --- |
| GPT-5.5 (참고) | 100 | 0 | 0 |
| Gemma-4 E4B | 100 | 0 | 0 |
| Gemma-4 E2B | 99 | 0 | 1 |
| Qwen3.5 4B | 95 | 0 | 5 |
| EXAONE 4.0 1.2B | 93 | 0 | 7 |
| Kanana 1.5 2.1B | 78 | 20 | 2 |
