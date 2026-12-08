# 트러블슈팅 기록

실제로 겪은 장애를 원인·재현·해결까지 남긴다. 결정 기록(`docs/decisions/`)이 "무엇을 하기로 했나"라면, 여기는 "무엇이 왜 고장 났고 어떻게 확인했나"다.

## 쓰는 법

- 파일 이름: `YYYY-MM-DD-짧은-제목.md`
- 순서: 증상 → 환경 → 원인 → 재현(로그·수치) → 해결 → 확인 → 남은 위험·다음 할 일
- 숫자는 실제로 잰 값만 적고, 어디서 읽었는지(명령, 로그 태그) 함께 적는다.
- 개인 건강 원문, 실데이터 실행 기록, 연락처 같은 기기 화면의 개인 정보는 옮겨 적지 않는다.
- 해결이 결정(기본값 변경 등)을 바꾸면 `docs/decisions/`에도 파일을 추가한다.

## 목록

| 날짜 | 제목 | 증상 | 상태 |
| --- | --- | --- | --- |
| 2026-11-30 | [모델 이중 로드로 인한 메모리 부족 종료](2026-11-30-llm-double-load-oom.md) | 코칭을 누르면 앱이 꺼지고 화면이 깜빡이며 홈 화면이 다시 뜸 | 해결 (이중 로드·동시 생성 차단). 메모리 여유 부족은 남음 |
| 2026-12-08 | [앱을 열 때 렉: 시작하자마자 LLM을 GPU로 올림](2026-12-08-startup-jank-llm-warmup.md) | 앱을 열면 처음 몇 초간 화면이 끊김 | 첫 화면 해결. 식단 탭의 GPU 로드 끊김·CPU 폴백은 남음 |
| 2026-12-08 | [앱을 열 때마다 Samsung Health 권한 창이 뜸](2026-12-08-health-permission-prompt-every-launch.md) | 허용했는데도 매번(때로 두 번) 권한 창이 뜸 | 해결 |
| 2026-12-08 | [메뉴 추천 1위가 영양소와 열량이 맞지 않는 레시피였음](2026-12-08-recipe-db-energy-mismatch.md) | 669kcal인데 영양소 환산 149kcal인 레시피가 1위 | 해결 (엔진에서 거름) |

## 기기 진단 명령 모음 (S25, 무선 adb)

```sh
adb shell dumpsys activity exit-info com.baymax.demo | head -40   # 앱이 왜 죽었나 (LOW_MEMORY, CRASH 등)
adb logcat -d -b crash                                              # Java·네이티브 크래시
adb logcat -d | grep -E "lowmemorykiller|am_kill|has died"           # 메모리 부족으로 죽은 프로세스
adb shell dumpsys meminfo com.baymax.demo | grep -E "GL mtrack|TOTAL"  # GPU 메모리(GL mtrack)와 전체 PSS
adb shell grep MemAvailable /proc/meminfo                           # 기기 전체 남은 메모리
adb shell pidof com.sec.android.app.launcher                         # 런처 PID가 바뀌면 런처가 재시작된 것
```

앱 프로세스의 RSS에는 GPU 메모리가 잡히지 않는다. GPU로 모델을 올렸을 때는 `dumpsys meminfo`의 `GL mtrack`을 본다.
| 2026-12-08 | [메뉴 추천 첫 단계가 위치를 기다리느라 늦게 시작됨](2026-12-08-location-wait-blocked-menu-start.md) | 메뉴 추천 첫 단계가 11초 넘게 돌기만 함 | 해결 (위치 비동기·전체 6초 제한) |
| 2026-12-08 | [주변 음식점에 관련 없는 매장이 섞임](2026-12-08-kakao-places-unrelated-results.md) | '죽' 음식점에 뷔페·칼국수집이 나옴 | 해결 (이름·분류 일치 우선 정렬). 이름에 없는 가게는 뒤로 밀림 |
