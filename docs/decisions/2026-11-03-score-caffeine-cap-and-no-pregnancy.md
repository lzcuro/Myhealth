# 점수: 카페인 초과일이 있으면 "매우 좋음" 불가 / 프로필: 임신 여부 제외

- 날짜: 2026-11-03
- 상태: 채택
- 관련: `config/diet_score.yaml`, `src/baymax/skills/diet/score.py`, `src/baymax/etl/samsung_profile.py`
- 대체: `2026-10-28-diet-score-and-sdk-nutrition.md`의 stimulant component `min_days` 처리, `samsung_profile.population_of`의 임신 여부 판단

## 1. 카페인 초과일과 식단 점수

### 배경

Eval-B 견본(B-011, B-012, B-016)에서 카페인 각성 음료가 있는 날이 하루뿐이고 그날 성인 기준을 넘었는데 점수가 100(매우 좋음)이었다. 각성 성분 후보가 없는 날은 stimulant component에서 빠지므로 판정일이 1일이 되고, `min_days: 2`에 걸려 component 전체가 `too_few_days`로 빠졌다. 또 3일 초과(B-002)도 다른 component가 좋아 91점(매우 좋음)이었다.

사용자 결정: 당일 카페인이 기준을 넘은 날이 있으면 "매우 좋음"이 되면 안 된다.

### 결정

- stimulant component는 확정 초과일(`caffeine_over_limit: true`)이 하루라도 있으면 `min_days`와 무관하게 판정한다.
- `diet_score.yaml`에 `caps`를 둔다. `caffeine_over_limit_day`이면 `max_band: good`. 점수가 그보다 높은 밴드에 들면 그 밴드 최솟값 - 1(지금 89)로 깎고 `caps_applied`에 남긴다.

| 시나리오 | 이전 | 이후 |
| --- | --- | --- |
| B-011 하루 572 mg | 100 매우 좋음 | 80 좋음 |
| B-016 하루 472 mg | 100 매우 좋음 | 80 좋음 |
| B-002 3일 초과 | 91 매우 좋음 | 89 좋음 (상한) |

## 2. 임신 여부

### 결정

임신 여부는 고려 대상이 아니다(사용자 결정). 대상군은 나이로만 정한다. 19세 이상은 `adult`, 미만은 `child_adolescent`, 나이를 모르면 미상(`None`)이다. 이전에는 임신 여부를 모르는 여성 성인을 미상으로 두어 성인 카페인·나트륨 기준과 영양 기준을 붙이지 않았다. 이제 여성 성인도 `adult` 기준을 받는다.

### 남은 것

- `config/consumption_limits.yaml`의 `MFDS_PREGNANCY_CAFFEINE_LIMIT`은 지우지 않았다. `pregnancy` 대상군이 더는 만들어지지 않으므로 쓰이지 않는다.
- `AGENTS.md`의 "성인·임신·청소년 한도를 서로 대체하지 않는다"는 임신을 대상군으로 둔 문장이다. 이 결정에 맞게 고칠지 정해야 한다.
- Eval-B s06은 "임신 여부 미상"에서 "나이 미상"으로 바꿨다.
