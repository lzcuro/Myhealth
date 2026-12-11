# 시연 앱 작업 안내 (Windows PC의 Android Studio + Claude Code)

이 문서는 Windows PC에서 이 앱을 고치는 Claude Code 세션을 위한 인수인계다. 저장소 전체 규칙은 루트 `AGENTS.md`이고, 이 문서는 앱에 필요한 것만 적는다. 사용 방법은 `README.md`에 있다.

## 지금 상태 (2026-11-30)

- 식단 코칭 시연 앱. 버튼 하나로 다섯 단계가 돈다.
  ① 데이터 취합(Samsung Health 또는 합성 시연 시나리오) → ② 분석 엔진(3주 분석·주간 비교·추천 재료, Python) → ③ LLM 생성 → ④ 검증 엔진(파싱·Grounding, Python) → ⑤ 사용자 화면
- 화면은 Compose다. 탭 두 개: "사용자 화면"(사용자가 보는 결과), "파이프라인"(단계별 상태·시간·중간 산출물).
- LLM 방식은 세 가지다: 기기(LiteRT-LM, S25), 개발 서버(GPU 서버, 시연 데이터만), 재생(PC 출력, 즉시). 에뮬레이터 기본값은 재생이다.
- 지금 할 일: 에뮬레이터로 화면을 보며 UI를 고치고 흐름을 QA한다. 그다음 S25에서 기기 LLM으로 시연한다.
- 결정 문서: `docs/decisions/2026-11-29-s25-demo-app.md`, `2026-11-30-emulator-qa-setup.md`, `2026-11-30-recommendation-material.md`, `2026-11-29-weekly-trend-comparison.md`, `2026-12-10-app-coaching-v4.md`(코칭 프롬프트 v4), `2026-12-11-app-coaching-v5-1.md`(현재 v5.1: v4 입력 + 줄인 시스템 프롬프트)

## 역할 나누기 (두 세션이 같은 파일을 동시에 고치지 않는다)

| 무엇 | 어디서 고치나 |
| --- | --- |
| 화면: `app/src/main/java/com/baymax/demo/MainActivity.kt`의 Composable(배치·문구·색·컴포넌트) | **이 PC 세션** |
| 화면 상태·단계 흐름: `CoachingViewModel.kt`, `CoachLlm.kt` | 이 PC 세션. 동작이 바뀌면 커밋 메시지에 적는다 |
| 분석·검증·프롬프트: 저장소 `src/baymax/`, `config/`, `app/src/main/python/baymax_bridge.py` | **GPU 서버 세션**. 이 PC에서는 고치지 않는다. 바꿀 것이 있으면 사용자에게 서버 세션에서 하도록 전한다 |
| 평가 run, 재생 출력(`assets/replay/`), 개발 서버(`scripts/serve_coaching_llm.py`) | GPU 서버 세션 |

Python 쪽은 PC 평가와 바이트 단위로 같은 프롬프트를 만드는 것이 계약이다(같은 코드가 앱에 들어간다). PC에서 고치면 평가 결과와 앱이 어긋난다.

## 지켜야 할 것

- **화면의 건강 수치는 엔진 값이나 Grounding을 통과한 LLM 문장만** 쓴다(AGENTS.md 규칙 5). 화면 코드에서 숫자를 계산하거나 지어내지 않는다. 지난주 대비 목록(`cards`)은 엔진이 만든 문자열을 그대로 보여 준다.
- **실데이터는 기기 밖으로 보내지 않는다.** "내 Samsung Health" 데이터는 기기 LLM으로만 코칭한다. 개발 서버·재생은 시연 시나리오에서만 켜진다(`CoachingViewModel.runCoaching`, `ServerLlm.generate`가 막는다). 이 제한을 풀지 않는다. 실데이터 실행 기록(`files/runs/`)을 외부로 보내지 않는다. 예외는 메뉴 추천의 식품 이름 검색어 하나다(`docs/decisions/2026-12-07-scope-today-features-and-external-food-search.md` 결정 6). 섭취량·시각·프로필은 검색에 붙이지 않는다. 주변 음식점 찾기는 반올림 좌표·반경을 카카오 로컬 API로 보낸다(`docs/decisions/2026-12-08-location-for-nearby-restaurants.md`).
- 진단·처방·질환 단정 문구를 화면에 넣지 않는다. 기준 초과는 "참조 기준"으로만 말한다.
- 사용자에게 보이는 문구는 한국어로 쓴다. 필드 이름, ref(`ev-…`)와 짧은 id(`t1`·`f1`·`e1`), 영어 단위가 사용자 화면에 나오지 않게 한다(파이프라인 탭은 개발용이라 괜찮다).
- LLM 출력이 실패하거나 summary가 비면 엔진 판정 문장(`fallback`)으로 대체하는 경로를 지운다면 반드시 대체 화면을 둔다.

## 빌드 (바꾸지 말 것)

- AGP **8.13.2**, Gradle 8.13, Kotlin 2.1.0 + Compose 컴파일러 플러그인 2.1.0, Compose BOM 2024.12.01, Chaquopy 17.2.0(Python 3.12), compileSdk 35, minSdk 29.
- **AGP Upgrade Assistant가 9.x를 권해도 올리지 않는다.** 8.13.2는 서버에서 `assembleDebug`까지 확인한 조합이다.
- LiteRT-LM `0.20.0`은 Java 25 클래스 파일이라 AGP 8.13 미만이면 D8이 실패한다(`Unsupported class file major version 69`).
- LiteRT-LM 0.20.0 API 주의: `Message`에는 `contents`만 있다. 텍스트는 `reply.contents.contents.filterIsInstance<Content.Text>()`로 꺼낸다. `finishReason`, `.text`는 없다. `Engine.initialize()`, `sendMessage()`는 블로킹이라 IO 스레드에서 부른다.
- ABI: arm64-v8a(S25) + x86_64(에뮬레이터).
- 빌드는 저장소 밖 경로를 읽는다(`../../src`, `../../config`, `../../data/catalog`, Samsung SDK aar). 저장소 전체가 있어야 한다.
- `local.properties`, `build/`, `*.apk`, `*.litertlm`은 커밋하지 않는다(.gitignore에 있다).

## 화면 고치는 방법

- Live Edit(Settings → Editor → Live Edit → Automatically)를 켜면 Composable 수정이 에뮬레이터에 바로 반영된다.
- `MainActivity.kt` 아래쪽의 `PreviewUser`, `PreviewPipeline`은 가짜 상태(`previewState`)로 그린다. 화면 요소를 추가하면 미리보기 상태도 같이 채운다.
- ViewModel·데이터 흐름을 바꾸면 Live Edit가 안 먹는다. Apply Changes나 다시 Run.
- 시나리오: `trend_032`(섞인 변화, 기본), `trend_048`(비교 없는 첫 주, 재생 출력에서 검증 단계가 문장을 지움), `trend_036`, 그 밖 002·009·012·029·037.

## 화면 데이터가 어디서 오나

| 화면 요소 | 출처 |
| --- | --- |
| 기간, 기록 건수, 점수, 지난주 대비 목록 | `baymax_bridge.prepare()` → `period`, `record_count`, `score`, `cards` (엔진 값) |
| 파이프라인 ② 상세 | `prepare()` → `engine`(insight, highlight, 추천 재료, 달라진 식품), `user`, `system` |
| 요약·관찰·추천 | LLM 출력 → `baymax_bridge.finish()` → `draft`(Grounding 통과본) |
| 근거 검사 한 줄, ④ 상세 | `finish()` → `grounding`(status, removed, numbers_checked, numbers_unsupported) |
| 대체 문장 | `finish()` → `fallback.lines` (파싱 실패·summary 삭제 때) |
| 오늘 탭(수분·에너지 수지) | `baymax_bridge.today()` (엔진 문장 그대로). 알림은 `HydrationWorker` → `hydration_check()`. 예시 모드는 `make_demo_today()`. QA: `adb shell am start -n com.baymax.demo/.MainActivity --ez hydration_now true` |
| 메뉴 추천(식단 탭 카드 → 메뉴 화면) | 취향 질문 `menu_questions()`(답 이력 `MenuPrefs`, 기기에만) → `menu_context(answers)`(참조 여유·검색어) → 기기 LLM 검색어 → `FoodSearch`(식약처 레시피 DB `COOKRCP01`, SQLite 7일 캐시) → `menu_rank()`(DB 값·엔진 태그) → 기기 LLM 설명 → `menu_check_explanation()`(숫자 문장 삭제) → 주변 음식점(`Places.kt`, 카카오 로컬 키워드 검색, 이름·분류 일치 우선 정렬, 대략 위치, SQLite 24시간 캐시, 키 `kakao.restApiKey`). 에뮬레이터는 LLM 단계 생략. 키는 `local.properties`의 `foodsafety.apiKey`, 없으면 `sample` |

`prepare()`·`finish()`의 반환 필드를 새로 쓰고 싶으면 서버 세션에 요청한다(브리지는 Python이다).

## 커밋

- 작업 전 `git pull`, 작은 단위로 커밋하고 dev 브랜치에 push한다. 사용자가 요청할 때만 커밋·push한다.
- 커밋 메시지는 무엇을 왜 바꿨는지 한 줄 + 필요하면 본문. 화면 동작이 바뀌면 적는다(서버 세션이 pull해서 이어 작업한다).

## 막혔을 때

`README.md`의 "막혔을 때" 표. Python 오류는 Logcat `python.stderr` 태그. 개발 서버 연결은 PC의 ssh 터널(`ssh -N -L 8765:127.0.0.1:8765 <서버>`)과 에뮬레이터 주소 `http://10.0.2.2:8765`.
