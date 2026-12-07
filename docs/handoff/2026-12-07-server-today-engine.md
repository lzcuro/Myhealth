# GPU 서버 세션 안내: 오늘 기능 엔진 (수분·에너지 수지, 이후 메뉴 추천)

작성: 2026-12-07, PC 세션
받는 쪽: GPU 서버 세션 (`src/baymax/`, `config/`, `app/src/main/python/baymax_bridge.py`, `tests/` 담당)

## 먼저 읽을 것

1. `AGENTS.md`
2. `docs/decisions/2026-12-07-scope-today-features-and-external-food-search.md`: 무엇을 왜 넣는지, 외부 검색 범위
3. `docs/decisions/2026-12-07-today-snapshot-format.md`: 앱이 넘기는 JSON(v2). 이 형식이 PC 세션과의 계약이다

## 바뀐 전제

- 기기 LLM은 지금 모델로 고정한다. 모델 비교, 에이전트 평가(Eval-A)는 하지 않는다.
- 새 기능은 평가셋 없이 엔진 단위 테스트로 검증한다. Eval-B 100건의 기존 결과는 바뀌지 않아야 한다(식단 코칭 경로는 건드리지 않는다).
- 1~3단계 기능은 LLM을 부르지 않는다. 엔진 값과 엔진이 만든 한국어 문장만 화면·알림에 나간다.

## 할 일 (순서대로)

### 1. ETL: v2 키 로더 (`src/baymax/etl/samsung_sdk.py`)

- 기존 `load_food_records`는 그대로 둔다.
- 새 로더: `profile`, `activity_daily`, `exercise`, `water`, `water_goal_ml`.
- `null`(권한 없음)과 빈 배열(기록 없음)을 구분해서 돌려준다. 0으로 채우지 않는다.
- 프로필은 `Profile`로 바꾼다(`source="samsung_health"`, 나이는 `samsung_profile.population_of`를 그대로 쓴다). `profile`이 `null`이면 지금의 `app_settings` 경로로 돌아간다.
- 테스트(`tests/unit/test_etl_samsung.py` 또는 새 파일): v1 파일(새 키 없음), v2 전체, v2 일부 `null`, 빈 배열.

### 2. config

새 파일 두 개를 만들고 `nutrition_reference.yaml`을 고친다. 숫자마다 출처와 버전을 적는다(AGENTS.md 작업 규칙 1·2, 비밀값 금지).

- `config/hydration.yaml`
  - 대상군·성별 참조 수분량(출처: 2020 한국인 영양소 섭취기준 등. 음료 기준인지 총수분인지 밝힌다)
  - 목표 우선순위: 삼성 헬스 목표 → 참조량
  - 시각별 진행률 점검표(예: 몇 시까지 목표의 몇 %)
  - 하루 최대 알림 수, 알림 금지 시간대
  - 운동한 날 보정 규칙
  - "기록 부족" 판정 기준(최근 N일 중 기록한 날 M일 미만)
- `config/energy.yaml`
  - 기초대사량 식과 출처(Mifflin-St Jeor 또는 KDRIs 식 중 하나를 고르고 이유를 적는다)
  - `TOTAL_CALORIES_BURNED`를 쓸지, 기초대사량 + 활동을 쓸지 고르는 규칙(열린 질문, 기본은 기기 값 우선)
  - 지방 환산 계수와 출처. 주간 표시에만 쓴다
  - 음식 환산 규칙(그날 기록한 음식 중 무엇과 비교하는지)
- `config/nutrition_reference.yaml`의 `energy_kcal`: 프로필과 활동이 있을 때만 판정하도록 바꾼다.

### 3. 엔진

디렉터리 이름은 AGENTS.md 관례를 따른다(`skills/<영역>/`).

- `src/baymax/skills/hydration/`: `hydration_status(water, goal_ml, profile, exercise, now)`
  - 반환: 오늘 합계, 목표와 그 출처, 지금 시각까지 기대량, `status`(`on_track` / `behind` / `no_records` / `record_sparse`), 알림 여부, 화면·알림 문장(한국어, 엔진이 완성)
  - `record_sparse`이면 문장은 "기록해 볼까요?" 계열이고, 섭취 부족을 말하지 않는다
- `src/baymax/skills/activity/energy.py`
  - `energy_today(...)`: 섭취 kcal(기록 합), 소모 kcal(그 출처), 수지, 활동 kcal의 음식 환산 문장
  - `energy_week(...)`: 7일 누적 수지, 지방 환산값과 "환산값" 표시 플래그, 체중 기록이 있으면 추세
  - 판정할 수 없으면(프로필 없음, 활동 기록 없음, 그날 식단 기록 없음) 이유와 함께 `not_assessable`. 기록 없는 날을 0kcal 섭취로 계산하지 않는다
- 금지
  - "지방 N g 연소" 같은 문장
  - 보상형 문구("더 먹어도 된다"), 감량 약속
  - Python에서 네트워크 호출

### 4. 브리지 (`baymax_bridge.py`)

- `today(root, sdk_json_path, now_iso) -> str(JSON)`: 프로필 출처, `energy` (today/week), `hydration`. 화면에 보일 문자열은 `_cards`처럼 엔진이 만든다. Kotlin은 그대로 보여 준다.
- `hydration_check(root, sdk_json_path, now_iso) -> str(JSON)`: 알림 작업자용 가벼운 함수. `notify`, 문장, 다음 점검 시각.
- `prepare()`: v2 파일에 `profile`이 있으면 그 값을 쓰고, 없으면 지금처럼 인자(앱 설정)를 쓴다. 식단 코칭 프롬프트는 바이트 단위로 같아야 하므로 프로필 값이 같으면 출력도 같아야 한다.
- 테스트: `tests/unit/test_bridge_today.py`. v1 파일이면 "데이터 없음"을 돌려준다.

### 5. (나중) 메뉴 추천: 지금은 하지 않는다

별도 결정 문서가 나온 뒤 시작한다. 미리 알아 둘 계약은 이것이다.

- HTTP 검색은 Kotlin이 한다. Python은 `rank_menus(remaining_budget, candidates, config)`처럼 받은 영양성분 목록에 점수만 매긴다.
- 검색어 규칙(부족·초과 영양소 → 검색어)은 `config/menu_search.yaml`에 둔다.
- 오늘 남은 영양 여유 계산은 3단계 `energy_today`와 `action_material.yaml`의 `reduce`/`add`를 재사용한다.

## 끝나면 PC 세션에 넘길 것

이 파일 아래 "완료 보고"에 적고 dev에 push한다.

- 브리지 새 함수의 반환 필드 목록과 예시 JSON 하나
- 화면에 그대로 보여 줄 문자열 필드가 어느 것인지
- 열린 질문에 대한 답(기초대사량 식, 기기 총소모량 사용 여부)

## 완료 보고

2026-12-07, **PC 세션이 엔진까지 구현했다**(사용자 결정: 서버 세션을 기다리지 않고 한 세션에서 한다). 서버 세션은 pull해서 이어 받는다.

### 만든 것

| 파일 | 내용 |
| --- | --- |
| `config/hydration.yaml` | 참조 수분량(2020 KDRIs 수분 충분섭취량 중 액체, `status: needs_check`), 운동 보정 250mL/30분(상한 750, 제품 규칙), 점검표 11·14·17·20시 = 25·45·65·85%, 하루 3회·21~08시 금지, 최근 7일 중 3일 미만 기록이면 sparse |
| `config/energy.yaml` | 기초대사량 Mifflin-St Jeor(1990), 소모량은 기기 총소모량 우선 → 기초대사량+활동, 지방 환산 7,700kcal/kg(Wishnofsky 1958, 주간만), 음식 환산은 그날 가장 열량 큰 항목(100kcal 이상) |
| `src/baymax/etl/samsung_sdk.py` | `load_export_v2`, `profile_from_v2`, `water_entries`, `exercise_entries`. null(권한 없음)과 빈 배열 구분 |
| `src/baymax/skills/hydration/status.py` | `hydration_status(...)` → `status`: `not_available`/`no_records`/`record_sparse`/`behind`/`on_track`/`done` |
| `src/baymax/skills/activity/energy.py` | `energy_today`, `energy_week`(오늘 제외 7일, 두 끼 이상 + 활동 있는 날만, 3일 미만이면 판정 안 함) |
| `baymax_bridge.py` | `today()`, `hydration_check()`, `add_water()`(예시 전용), `make_demo_today()`(에뮬레이터용 오늘 날짜 합성 기록), `prepare()`는 v2 프로필이 있으면 그 값(없으면 이전과 같음) |
| `tests/unit/test_bridge_today.py` | 16건. 전체 282 passed |

### 화면에 그대로 보여 주는 문자열

`hydration.title`, `message`, `goal_line`, `energy.today.balance_line`, `food_line`, `partial_note`, `reasons[]`, `activity[].label/value/unit`, `energy.week.summary_line`, `fat_line`, `fat_label`, `caveat`, `date_label`, `profile.source_label`.
숫자 필드(`total_ml`, `goal_ml`, `progress`, `intake_kcal`, `burned_kcal`, `days[]`)는 게이지·막대 길이와 큰 숫자 표시에만 쓴다.

### 열린 질문에 대한 답(임시)

- 기초대사량 식: Mifflin-St Jeor. 프로필 4항목만으로 계산되고 활동 계수를 사람이 고를 필요가 없다.
- 기기 총소모량: 기초대사량 포함으로 가정하고 그대로 쓴다(`device_total_includes_bmr: true`, needs_check). 실기기 값으로 확인할 것.
- `nutrition_reference.yaml`의 `energy_kcal`은 고치지 않았다. 그 문구가 식단 코칭 분석에 들어가 Eval-B 프롬프트가 바뀌기 때문이다. 에너지 판정은 `energy.yaml`과 오늘 화면에서만 한다.

### S26 실기기 확인 (2026-12-07 18:28)

- 프로필 4항목(`gender`=`GENDER_MALE`), 활동 일 집계 21일, 운동 45건, 수분 목표가 읽혔다. 수분 기록은 0건이라 `record_sparse` 문장이 나왔다.
- `TOTAL_CALORIES_BURNED`는 기초대사량을 포함한다: 18시 28분에 총소모 1,607kcal, 활동 소모 210kcal. `device_total_includes_bmr: true` 가정이 맞다.
- **수분 쓰기 권한(`WATER_INTAKE` WRITE)은 SDK 정책으로 막힌다**(`2003: Permission is not allowed due to SDK policy`, 개발자 모드). 이 권한이 묶음에 섞이면 식단 읽기까지 전체 요청이 실패해서, `HealthReader`가 막힌 권한을 빼고 다시 요청한다. 앱은 쓸 수 없을 때 "삼성 헬스에서 기록하기"로 삼성 헬스 앱을 연다(화면 버튼과 알림 버튼 둘 다).

### 확인 안 된 것

- Samsung Health 실기기 읽기(활동 집계 단위, `GENDER` 실제 값, 수분 쓰기 권한·`insertWater`). 에뮬레이터에는 삼성 헬스가 없어 예시 기록으로만 확인했다.
- `hydration.yaml` 참조량 표는 원문 대조가 필요하다(`needs_check`).
