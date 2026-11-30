# Eval-B trend: 3주 합성 시나리오 50건 (주간 비교)

`docs/decisions/2026-11-29-weekly-trend-comparison.md`의 주간 비교를 평가한다. 기존 1주 시나리오 100건(`../drafts/`)과는 따로 둔다.

| 구분 | 기존 Eval-B | trend |
| --- | --- | --- |
| 위치 | `eval/eval_b/drafts/<이름>/` | `eval/eval_b/trend/scenarios/<id>/` |
| id | `R-001` ~ `R-100` | `trend_001` ~ `trend_050` |
| 기간 | 1주 (10/21~10/27) | 최대 3주 (W-2 10/07~, W-1 10/14~, W0 10/21~10/27) |
| run 이름 | `..._drafts100_...` | `..._trend50_...` |
| 프로필 | 시나리오마다 다름 | 모두 M·30세·70 kg |

## 만드는 법

```
python scripts/build_trend_scenarios.py
```

- `compositions.jsonl`에 주별 원본 시나리오 이름(오래된 주 → 이번 주)과 기대 판정을 사람이 적는다.
- 스크립트는 원본 `sdk_week.json`의 시각을 7일 단위로 옮겨 이어 붙이고(uid에 `-w-2` 같은 주 표시를 붙인다), 프로필 하나로 `weekly_diet_trend`를 돌린다. 원본은 읽기만 한다.
- 기대 판정과 엔진 판정을 `check.md`에 비교한다. 다르면 종료 코드 1. `tests/unit/test_trend_scenarios.py`도 같은 검사를 한다.
- 시나리오 파일은 손으로 고치지 않는다. `compositions.jsonl`을 고친 뒤 다시 만든다.
- GPT 골든 코칭은 만들지 않는다.

## 시나리오 파일

| 파일 | 내용 |
| --- | --- |
| `sdk_3weeks.json` | 이어 붙인 SDK 형식 기록 |
| `profile.json` | 공통 프로필 |
| `analysis_w-2.json`, `analysis_w-1.json`, `analysis_w0.json` | 주별 `weekly_diet_analysis`. 원본이 1~2주인 구성은 앞 주가 빈 기록이다(새 사용자) |
| `trend.json` | `build_weekly_trend` 출력 |
| `analysis.json` | W0 분석에 `trend`를 붙이고 `ev-trend-*` evidence를 합친 것. `run_coaching.py --prompt diet_coaching_v3_trend --inputs .../analysis.json`의 입력이자 Grounding 기준 |

## 구성 (50건)

| 묶음 | id | 보는 것 |
| --- | --- | --- |
| 나트륨 | 001–010 | 개선·악화, 2주 연속, 반등, 초과일 같고 평균만 변함, 일수 비율 비교 |
| 카페인 | 011–017 | 개선·악화·같음, 카페인 음료 기록 없는 주는 비교 안 함 |
| 영양소 기준 | 018–024 | 기준 안팎 이동, 둘 다 기준 미만에서 증가·정체, 유지 |
| 에너지 비율 | 025–031, 049–050 | 범위 안팎 이동, 반대쪽 범위 밖(still_out), 같은 쪽에서 감소, 경계값 |
| 여러 지표 | 032–037 | 점수 연속 추세, 좋아진 것과 나빠진 것이 섞인 주 (032는 결정 문서 예시) |
| 변화 없음 | 038–041 | 문제없는 주, 계속 높은 주 |
| 기록 부족·새 사용자 | 042–048 | 이번 주·지난주·지지난 주 기록 부족, 기록 회복, 첫 주 |

## judge

```
python scripts/make_trend_judge_cases.py <run_dir>     # judge_<모델 id>/preamble.md, batch_XX.md
# preamble.md를 웹 judge에 먼저 보내고 batch를 차례로 붙여 넣는다. 응답 배열을 이어 붙여 judge_<모델 id>/judge_<모델 id>.json에 저장
python scripts/score_trend_judge.py <run_dir>           # judge_scores.json, judge_scores.md
```

- 지침: `../judge/judge_prompt_v2.md` + `../judge/judge_prompt_v2_trend.md`(주간 비교 항목). 출력에 `trend_errors`(비교 해석 오류 인용)가 붙는다.
- `judge_focus`는 `trend.json`에서 만든 비교 항목과, 이번 주(W0) drafts 시나리오의 항목("이번 주 관찰:"을 붙임)이다. `must_include_insights`·`forbidden`도 W0 drafts 시나리오에서 가져온다.
- 단주 v2 judge 점수와 섞어 비교하지 않는다.
