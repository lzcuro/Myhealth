# 메뉴 추천 첫 단계가 11초 넘게 시작되지 않음: 위치 제공자마다 기다림

## 증상

메뉴 추천을 누르면 진행 화면이 뜨지만 ① "오늘 기록 살펴보기"가 11초 넘게 돌기만 했다. 위치 권한을 준 직후에 특히 길었다.

## 환경

에뮬레이터 Medium_Phone_API_36.0, 위치 권한 `ACCESS_COARSE_LOCATION` 허용, 마지막 위치 없음(`pm clear` 직후).

## 원인

1. `CoachingViewModel.runMenu`가 메뉴 흐름을 시작하기 **전에** `LocationProvider.current()`를 끝까지 기다렸다.
2. `current()`가 fused → network → gps 제공자마다 8초씩 `getCurrentLocation`을 기다렸다. 에뮬레이터는 network 제공자가 응답하지 않아 제한 시간까지 갔다.

## 해결

- 위치를 `async`로 시작하고 `Deferred<Coord?>`를 `MenuRunner`에 넘긴다. 기다리는 곳은 ⑤ "주변 음식점 찾기" 단계뿐이고, 그동안 화면에 "지금 위치를 확인하고 있어요"를 보인다.
- `current()`는 제공자별 제한 대신 전체 6초 제한(`timeoutMs`)을 쓴다.
- 최근 10분 안의 마지막 위치가 있으면 바로 쓰고, 끝까지 못 잡으면 최근 30분 안의 마지막 위치를 쓴다.

코드: `app/src/main/java/com/baymax/demo/Places.kt` `LocationProvider.current`, `Menu.kt` PLACES 단계, `CoachingViewModel.runMenu`.

## 확인

`emu geo fix 127.0768 37.6316` 후 같은 흐름: 전체 단계 2초, "주변 음식점 찾기 ✓ 0.5초"(스크린샷으로 확인).

## 남은 위험

- 실내·GPS 없는 실기기에서 6초 안에 못 잡으면 매장 칸은 "위치를 확인하지 못했어요"로 비고 음식 추천만 보인다. S26에서 아직 확인하지 않았다.
