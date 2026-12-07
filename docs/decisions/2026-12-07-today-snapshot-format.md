# 앱이 엔진에 넘기는 삼성 헬스 JSON을 v2로 늘린다 (프로필·활동·운동·수분)

날짜: 2026-12-07
상태: 채택 (초안 형식. 실기기에서 단위를 확인한 뒤 고칠 수 있다). 범위는 `2026-12-07-scope-today-features-and-external-food-search.md`.

## 배경

- 지금 `HealthReader.readNutrition()`이 쓰는 JSON은 `start`, `end`, `sleep`(빈 배열), `nutrition`이다. Python `baymax.etl.samsung_sdk.load_food_records`가 `nutrition`만 읽는다.
- 오늘 기능(수분 알림, 에너지 수지, 메뉴 추천)은 프로필·활동·운동·수분이 필요하다.
- PC 세션(Kotlin)과 GPU 서버 세션(Python)이 같은 파일을 동시에 고치지 않도록, 둘 사이의 계약을 먼저 정한다.

## 결정

### 1. 파일은 하나, 키를 더한다

기존 키는 그대로 두고 새 키를 더한다. `load_food_records`는 바뀌지 않는다. 새 키가 없는 v1 파일(시연 시나리오 `sdk_week.json` 등)도 계속 읽혀야 하고, 그때 오늘 기능은 "데이터 없음"을 돌려준다.

```json
{
  "schema": "sdk_export.v2",
  "read_at": "2026-12-07T14:05:00+09:00",
  "start": "2026-09-29T00:00",
  "end": "2026-12-07T14:05:00",
  "sleep": [],
  "nutrition": [ "...기존 형식 그대로..." ],

  "profile": {
    "height_cm": 175.0,
    "weight_kg": 68.2,
    "gender": "MALE",
    "date_of_birth": "2000-01-01"
  },
  "activity_daily": [
    {
      "date": "2026-12-07",
      "steps": 5210,
      "total_calories_burned_kcal": 1890.4,
      "active_calories_burned_kcal": 312.0,
      "active_time_min": 48.5,
      "distance_m": 3920.0
    }
  ],
  "exercise": [
    {
      "uid": "...",
      "startTime": "2026-12-07T07:10:00Z",
      "endTime": "2026-12-07T07:42:00Z",
      "zoneOffset": "+09:00",
      "exerciseType": "RUNNING",
      "customTitle": null,
      "duration_min": 32.0,
      "calories_kcal": 280.0
    }
  ],
  "water": [
    {"uid": "...", "startTime": "2026-12-07T10:20:00Z", "zoneOffset": "+09:00", "amount_ml": 250.0}
  ],
  "water_goal_ml": 2000.0
}
```

(위 숫자는 형식 예시이며 측정값이 아니다.)

### 2. 규칙

- 단위는 필드 이름에 붙인다(`_kcal`, `_min`, `_m`, `_ml`, `_cm`, `_kg`). SDK 값의 원래 단위(예: `Duration`, 거리 단위)는 Kotlin이 읽을 때 이 단위로 바꾼다. 화면 숫자 계산이 아니라 형식 변환이다.
- 기록이 없으면 `null`, 0이 아니다. 활동 기록이 하루도 없으면 그날 행을 넣지 않는다. 워치를 안 찬 날을 0보로 만들지 않는다.
- `activity_daily.date`는 기기 현지 날짜다. 하루 합계는 SDK 집계(일 단위 그룹)로 구하고, 오늘 행은 `read_at`까지의 값이다.
- `profile`의 한 항목이 없으면 그 항목만 `null`, 전부 없거나 권한이 없으면 `"profile": null`. 프로필이 없을 때는 지금의 앱 설정값(`app_settings`)으로 돌아간다.
- `water_goal_ml`은 가장 최근 목표(`LAST`), 없으면 `null`.
- 기간은 지금 식단과 같은 창을 쓴다(캘린더용 70일). 수분과 활동도 같은 `start`~`end`.
- 권한은 데이터별로 따로 요청하고, 거부된 데이터만 빠진다. 거부된 키는 생략하지 않고 `null`(배열이면 `null`)로 두어 "권한 없음"과 "기록 없음(빈 배열)"을 구분한다.

### 3. 누가 무엇을 고치나

| 쪽 | 할 일 |
| --- | --- |
| PC 세션 (Kotlin) | `HealthReader`: 권한 추가, 프로필·일 합계·운동·수분 읽기, 이 형식으로 쓰기 |
| GPU 서버 세션 (Python) | `baymax.etl.samsung_sdk`에 v2 키 로더 추가, v1·v2 예시 파일 fixture, 브리지의 새 함수 |

## 열린 질문

- `ActivitySummaryType`이 일 단위 집계만 주는지, 레코드도 주는지. 집계만 주면 위 형식 그대로 둔다.
- `TOTAL_CALORIES_BURNED`에 기초대사량이 들어 있는지(범위 결정 문서의 열린 질문과 같다).
- `GENDER` 값의 실제 열거 이름.
