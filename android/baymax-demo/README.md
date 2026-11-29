# Baymax S25 시연 앱

식단 코칭 버튼 하나로 **최근 3주 분석 → 주간 비교 → 온디바이스 LLM 코칭 → 근거 검사**까지 S25 안에서 돈다. 결정: `docs/decisions/2026-11-29-s25-demo-app.md`

| 부분 | 무엇이 하나 | 위치 |
| --- | --- | --- |
| 식단 읽기 | Samsung Health Data SDK, 최근 21일 | `HealthReader.kt` |
| 분석·주간 비교·프롬프트·파싱·Grounding | 저장소의 Python(`src/baymax`)을 Chaquopy로 그대로 | `PythonPipeline.kt`, `app/src/main/python/baymax_bridge.py` |
| LLM | LiteRT-LM, `gemma-4-E4B-it.litertlm` | `LlmEngine.kt` |
| 화면 | 버튼, 지난주 대비 목록, 코칭 결과 | `MainActivity.kt` |

## 준비 (Windows PC, 한 번만)

1. **저장소 받기**: 이 저장소 전체가 PC에 있어야 한다. 빌드가 `../../src`, `../../config`, `../../data/catalog`, `../samsung-health-data-sdk-1.1.0/HealthDiary/app/libs/*.aar`를 읽는다. 시연 시나리오 5개는 `app/src/main/assets/demo/`에 있다.
2. **Android Studio**: 최근 버전(AGP 8.7 이상 지원)이면 된다. Android SDK Platform 35를 SDK Manager에서 설치한다. JDK는 Android Studio에 들어 있는 것(17 이상)을 쓴다. Python은 설치하지 않아도 된다.
3. **모델 받기** (3.66 GB): <https://huggingface.co/litert-community/gemma-4-E4B-it-litert-lm>의 `gemma-4-E4B-it.litertlm`. 로그인 없이 받을 수 있다.

## 빌드와 설치

1. Android Studio에서 `android/baymax-demo` 폴더를 연다(File → Open). Gradle 동기화가 끝날 때까지 기다린다(처음엔 Gradle 8.11.1, Chaquopy, LiteRT-LM을 내려받아 몇 분 걸린다).
2. S25를 USB로 연결하고(개발자 옵션 → USB 디버깅) Run ▶ 을 누른다. 또는 터미널에서:
   ```
   gradlew.bat assembleDebug
   adb install -r app\build\outputs\apk\debug\app-debug.apk
   ```
3. 모델을 기기에 넣는다(앱을 한 번 설치한 뒤에 폴더가 생긴다. 없으면 앱을 한 번 실행한다):
   ```
   adb shell mkdir -p /sdcard/Android/data/com.baymax.demo/files
   adb push gemma-4-E4B-it.litertlm /sdcard/Android/data/com.baymax.demo/files/
   ```
4. Samsung Health 개발자 모드가 켜져 있어야 한다(`HealthDiary` 때 켠 상태면 그대로). 앱에서 처음 "내 삼성 헬스 기록으로 코칭"을 누르면 식단 읽기 동의 창이 뜬다.

## 시연 순서

1. 앱 실행 → 상단에 "모델 파일 확인"이 보이면 준비 끝.
2. **모델 불러오기** (10~30초, GPU 실패 시 CPU로 자동 전환).
3. **시연 데이터로 코칭**: 드롭다운에서 시나리오를 고른다. 엔진의 "지난주 대비" 목록이 바로 나오고, 코칭 문장은 수십 초 뒤에 나온다.
4. **내 삼성 헬스 기록으로 코칭**: 최근 21일 식단. 3주치가 없으면 "비교할 지난주 기록이 부족해 이번 주만 코칭합니다"로 1주 코칭이 나온다.
5. 결과 아래 **모델 원문 보기**로 LLM 원문 JSON을 볼 수 있다.

## 실행 기록 가져오기 (합성 시나리오만)

매 실행은 앱 내부 `files/runs/<시각>.json`에 남는다(프롬프트, 원문, Grounding, 지연, 백엔드).
```
adb exec-out run-as com.baymax.demo ls files/runs
adb exec-out run-as com.baymax.demo cat files/runs/<파일>.json > run.json
```
실데이터 기록은 기기 밖 외부 서비스로 보내지 않는다.

## 막혔을 때

| 증상 | 확인할 것 |
| --- | --- |
| Gradle 동기화 실패: Chaquopy/AGP 버전 | `build.gradle.kts`의 AGP `8.7.3`, Kotlin `2.1.0`, Chaquopy `17.2.0`. Android Studio가 더 새 AGP를 권하면 올려도 된다(Chaquopy 17.2는 AGP 7.3~9.5) |
| `incompatible version of Kotlin` | `-Xskip-metadata-version-check`가 이미 들어 있다. 그래도 나면 Kotlin 버전을 올린다 |
| 상태줄 "오류: … 모델 파일이 없습니다" | 위 3번 adb push 경로와 파일 이름 `gemma-4-E4B-it.litertlm` |
| GPU 초기화 실패 | 자동으로 CPU로 바뀐다(상태줄에 CPU 표시). CPU는 생성이 2~3배 느리다 |
| "식단 읽기 권한이 없습니다" | Samsung Health → 설정 → 데이터 권한에서 Baymax 식단 읽기 허용, 개발자 모드 확인 |
| Python 오류(상태줄에 `PyException`) | Logcat에서 `python.stderr` 태그 확인 |
