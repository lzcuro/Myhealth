# Baymax 식단 코칭 시연 앱

버튼 하나로 **식단 데이터 → 분석 엔진(3주 분석·주간 비교·추천 재료) → LLM 코칭 → 검증 엔진(Grounding) → 사용자 화면**이 돈다.
결정: `docs/decisions/2026-11-29-s25-demo-app.md`, `2026-11-30-emulator-qa-setup.md`, `2026-11-30-recommendation-material.md`

| 부분 | 위치 |
| --- | --- |
| 화면 (Compose, 탭: 사용자 화면 / 파이프라인) | `MainActivity.kt` |
| 단계 실행·상태 | `CoachingViewModel.kt` |
| LLM: 기기 / 개발 서버 / 재생 | `CoachLlm.kt`, `LlmEngine.kt` |
| Samsung Health 식단 읽기 | `HealthReader.kt` |
| 분석·검증 (저장소 `src/baymax`를 Chaquopy로) | `PythonPipeline.kt`, `app/src/main/python/baymax_bridge.py` |
| 시연 시나리오 8개 / 재생 출력 | `app/src/main/assets/demo/`, `assets/replay/` |

## 설정 화면의 조합

| 데이터 | LLM | 언제 |
| --- | --- | --- |
| 시연 시나리오 | 재생 | 에뮬레이터 기본값. 화면 QA. LLM 단계가 즉시 끝나고 분석·검증은 실제로 돈다 |
| 시연 시나리오 | 개발 서버 | 프롬프트·엔진을 바꾼 뒤 실제 LLM 출력으로 흐름 확인 (한 번에 40~150초) |
| 시연 시나리오 / 내 Samsung Health | 기기 | S25 시연. 실데이터는 이 조합만 된다 (기기 밖으로 보내지 않음) |

## 1. Windows PC 준비 (한 번)

1. `git pull` (dev 브랜치). 저장소 전체가 있어야 한다(빌드가 `../../src`, `../../config`, `../../data/catalog`, Samsung SDK aar를 읽는다).
2. **Android Studio 최신판** (AGP 8.13을 지원하는 Narwhal 3 이상). SDK Manager에서 Android SDK Platform 35. Python 설치는 필요 없다.
3. Android Studio에서 `android/baymax-demo`를 연다(File → Open). 첫 Gradle 동기화는 Gradle 8.13, Chaquopy, Compose, LiteRT-LM을 받느라 몇 분 걸린다.

## 2. 에뮬레이터로 화면 QA

1. Device Manager → **Create Virtual Device** → Pixel 8 → 시스템 이미지 **API 34, Google APIs, x86_64** → Advanced에서 RAM 4 GB 이상.
   (가상화가 꺼져 있으면 Android Studio가 안내하는 대로 Windows Hypervisor Platform을 켠다.)
2. 에뮬레이터를 띄우고 Run ▶. 앱이 열리면 설정이 "시연 시나리오 · 재생 (PC 출력)"으로 되어 있다.
3. 시나리오를 고르고 **이번 주 식단 코칭 받기** → "사용자 화면" 탭과 "파이프라인" 탭을 오가며 본다. 파이프라인 카드를 누르면 단계별 중간 산출물이 펼쳐진다.
   - 검증 단계(문장 삭제)를 보려면 `trend_036`, 비교 없는 첫 주는 `trend_048`.
4. **실시간으로 화면 고치기**: `MainActivity.kt`의 Composable을 고치면
   - Live Edit(Settings → Editor → Live Edit → Automatically)가 켜져 있으면 에뮬레이터에 바로 반영된다.
   - 파일 오른쪽 Split/Design 보기에서 `PreviewUser`, `PreviewPipeline` 미리보기로도 본다(에뮬레이터 없이).
   - ViewModel·Python을 고친 경우는 Apply Changes(⚡) 또는 다시 Run.

## 3. 개발 서버 모드 (실제 LLM 출력으로 흐름 보기)

GPU 서버에서 (이미 떠 있으면 생략):
```
cd ~/youngbin/Baymax
CUDA_VISIBLE_DEVICES=6 .venv/bin/python scripts/serve_coaching_llm.py --port 8765
```
Windows PC에서 터널 (창을 열어 둔다):
```
ssh -N -L 8765:127.0.0.1:8765 <서버 계정>@<서버 주소>
```
앱 설정에서 LLM을 **개발 서버**로 바꾼다. 주소 기본값:
- 에뮬레이터: `http://10.0.2.2:8765` (에뮬레이터에서 PC의 localhost)
- USB로 연결한 S25: 먼저 `adb reverse tcp:8765 tcp:8765`, 주소 `http://127.0.0.1:8765`

개발 서버는 시연 시나리오에서만 켜진다. 실데이터(내 Samsung Health)는 기기 LLM으로만 코칭한다.

## 4. S25 시연 (기기 LLM)

1. S25를 USB로 연결(개발자 옵션 → USB 디버깅)하고 Run ▶. 빌드는 두 가지다(`docs/decisions/2026-11-30-user-app-flavor.md`). applicationId가 같아 하나만 설치되고, 바꿔 설치해도 모델 파일은 남는다.
   - 사용자 앱(시연 영상): Build Variant `userDebug`, 또는 `gradlew.bat assembleUserDebug` 후 `adb install -r app\build\outputs\apk\user\debug\app-user-debug.apk`
   - 관리자 앱(설정·파이프라인·일괄 실행): `adminDebug`, `app\build\outputs\apk\admin\debug\app-admin-debug.apk`
2. 모델(3.66 GB, <https://huggingface.co/litert-community/gemma-4-E4B-it-litert-lm>의 `gemma-4-E4B-it.litertlm`)을 넣는다:
   ```
   adb shell mkdir -p /sdcard/Android/data/com.baymax.demo/files
   adb push gemma-4-E4B-it.litertlm /sdcard/Android/data/com.baymax.demo/files/
   ```
3. 설정에서 LLM **기기** → "기기 모델 미리 올리기 (CPU)"(약 5초). S25 GPU는 출력이 깨져(숫자·단어 겹침) "GPU로 올리기 (실험)"은 비교용이다. CPU 생성은 trend_032에서 약 112초다.
4. 데이터 **내 Samsung Health**(개발자 모드, 첫 실행 때 식단 읽기 동의) 또는 시연 시나리오 → 코칭.
5. 파싱에 실패하거나 Grounding으로 요약·관찰이 비면 실패 정보를 입력에 붙여 한 번 다시 생성한다. 그동안 사용자 화면에는 앱 판정이 먼저 나온다(`docs/decisions/2026-11-30-coaching-retry-with-feedback.md`).

무선 디버깅(USB 데이터 연결이 안 될 때): 개발자 옵션 → 무선 디버깅 → "페어링 코드로 기기 페어링"의 IP:포트와 코드로 `adb pair <IP:페어링 포트> <코드>`, 그다음 무선 디버깅 메인 화면의 IP:포트로 `adb connect <IP:포트>`. 무선 디버깅을 다시 켜면 연결 포트가 바뀐다. 학교·기관 Wi‑Fi는 mDNS를 막아 포트 자동 탐색이 안 된다. Git Bash에서 `MSYS_NO_PATHCONV=1`을 쓰면 `adb push`의 PC 쪽 경로는 Windows 경로(`C:\...`)로 적는다.

## 실행 기록 가져오기 (합성 시나리오만)

매 실행은 앱 내부 `files/runs/<시각>.json`에 남는다(프롬프트, 원문, Grounding, 지연, LLM 방식, 재생성했으면 `attempts`에 생성마다의 원문·검증·피드백).
```
adb exec-out run-as com.baymax.demo ls files/runs
adb exec-out run-as com.baymax.demo cat files/runs/<파일>.json > run.json
```
실데이터 기록은 기기 밖 외부 서비스로 보내지 않는다.

## 재생 출력 갱신 (서버)

프롬프트를 바꾸고 시연 시나리오를 다시 돌린 뒤:
```
.venv/bin/python scripts/run_coaching.py --model gemma4-e4b-mobile-text --prompt diet_coaching_v3_act \
  --inputs eval/eval_b/trend/scenarios/trend_0{32,02,09,12,29,37,36,48}/analysis_act.json --out tests/gemma_mobile/<run>
.venv/bin/python scripts/export_replay.py tests/gemma_mobile/<run>
```

## 막혔을 때

| 증상 | 확인할 것 |
| --- | --- |
| Gradle 동기화: AGP 버전 | Android Studio가 AGP 8.13을 지원하는지(최신판). 저장소는 AGP 8.13.2, Gradle 8.13, Kotlin 2.1.0 |
| D8 `Unsupported class file major version 69` | LiteRT-LM 0.20.0은 Java 25 클래스. AGP 8.13 이상이어야 한다 |
| 개발 서버 "응답 없음" / ConnectException | 서버가 떠 있는지(`curl 127.0.0.1:8765/health`), PC의 ssh 터널, 에뮬레이터 주소 10.0.2.2, 기기는 adb reverse |
| 상태줄 "모델 파일이 없습니다" | 기기 모드만 필요. 4-2의 adb push 경로와 파일 이름 |
| "식단 읽기 권한이 없습니다" | Samsung Health → 설정 → 데이터 권한, 개발자 모드 |
| Python 오류(`PyException`) | Logcat `python.stderr` 태그 |
| 실데이터 `NoClassDefFoundError: kotlinx/parcelize/Parceler` | Samsung Health SDK가 쓰는 parcelize 런타임. `app/build.gradle.kts`에 `org.jetbrains.kotlin.plugin.parcelize` 플러그인 |
| 기기 출력에 숫자·단어가 겹침("46.4.4%") | GPU 백엔드. "기기 모델 미리 올리기 (CPU)"로 다시 올린다 |
| 코칭을 누르면 앱이 꺼지고 화면이 깜빡이며 홈이 다시 뜸 | 메모리 부족 종료. `adb shell dumpsys activity exit-info com.baymax.demo`에서 `LOW_MEMORY` 확인. 자세한 원인·진단 명령은 `docs/troubleshooting/2026-11-30-llm-double-load-oom.md` |
