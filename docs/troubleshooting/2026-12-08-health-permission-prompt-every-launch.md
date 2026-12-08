# 앱을 열 때마다 Samsung Health 권한 창이 뜸

날짜: 2026-12-08
상태: 해결 (S26에서 확인)

## 증상

- 이미 권한을 허용했는데도 사용자 앱을 열 때마다 Samsung Health 권한 창이 다시 뜬다.
- 로그를 보면 창이 한 번에 두 개 뜨기도 했다.

## 환경

- Galaxy S26 (SM-S942N), Samsung Health 7.1.4, Samsung Health Data SDK 1.1.0, 개발자 모드(파트너 승인 없음)

## 원인

1. **영영 허용되지 않는 권한을 계속 요청했다.** `HealthReader.readAll`은 원하는 권한(식단·프로필·활동·걸음·운동·수분·수분 목표 읽기 + 수분 쓰기)이 다 허용됐는지 보고, 아니면 요청했다. 수분 쓰기는 조회(`getGrantedPermissions`)는 되지만 요청(`requestPermissions`)이 SDK 정책 때문에 `2003: Permission is not allowed due to SDK policy`로 실패한다(개발자 모드에서는 수분 쓰기가 막혀 있다). 그래서 "다 허용됨"이 되는 날이 없었고, 열 때마다 요청 → 2003 → 수분 쓰기를 뺀 7개로 다시 요청 → 권한 창이 반복됐다.
2. **두 곳에서 동시에 요청했다.** 앱을 열면 오늘 화면(`TodayRepo.load`, 21일)과 식단 달력(`loadCalendar`, 70일)이 각각 `HealthReader`를 만들어 동시에 읽는다. 둘 다 위 과정을 거쳐 권한 창이 두 개 떴다.

로그 (13:21:39, 수정 전):

```
requestPermissions invoked   ×2 (동시)
requestPermissions error callback (2003)   ×2
W/HealthReader: 권한 요청 실패(8개): 2003 ...   ×2
W/HealthReader: 요청에서 뺀 권한: [water_write]   ×2  (13:21:43, 13:21:45)
```

## 해결 (`HealthReader.kt`)

- 권한 확인·요청을 `ensurePermissions()`로 분리하고, 프로세스 전체에서 공유하는 `Mutex`로 한 번에 하나만 실행한다. 뒤에 온 호출은 앞의 결과(이미 허용됨)를 보고 요청하지 않는다.
- `SharedPreferences health_permissions`에 두 가지를 기억한다.
  - `asked`: 한 번 물어본 권한. 거부됐더라도 다시 묻지 않는다.
  - `request_blocked`: 요청 단계에서 빠져야 요청이 성공한 권한(수분 쓰기). 다음부터 요청에 넣지 않는다.
- 권한 창은 **식단 읽기 권한이 없을 때**나 **아직 물어보지 않은 권한이 있을 때**만 띄운다. 식단 읽기는 앱의 핵심이라 거부되면 다시 묻는다.

## 확인 (S26)

- 업데이트 뒤 첫 실행에서 한 번 물어보고 `water_write`를 `request_blocked`로 기록했다.
- 다음 콜드 스타트 로그(13:43:32)에서는 `requestPermissions`가 없었고 `SDK 정책으로 막힌 권한: [water_write]`만 남았다. 권한 창이 뜨지 않았다.

## 남은 위험

- 선택 권한(프로필·운동 등)을 한 번 거부하면 앱이 다시 묻지 않는다. Samsung Health 앱의 권한 설정에서 직접 켜야 한다.
- 파트너 승인으로 수분 쓰기가 풀려도 `request_blocked`에 남아 있으면 요청하지 않는다. 앱 데이터를 지우거나 다시 설치하면 초기화된다.
