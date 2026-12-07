# 모델 이중 로드로 인한 메모리 부족 종료 (앱 종료 + 화면 깜빡임)

날짜: 2026-11-30
상태: 해결. 남은 위험은 아래 "남은 위험"을 본다.

## 증상

- 사용자 앱에서 "코칭 받기"(내장 AI 분석)를 누르면 앱이 강제 종료되고, 화면이 꺼졌다가 켜지며 홈 화면이 다시 뜬다.
- 늘 일어나지는 않는다. 앱을 열고 시간이 조금 지난 뒤 누르면 정상으로 끝난다.

## 환경

- Galaxy S25 (SM-S931N), RAM 11.4GB (`MemTotal 11379964 kB`)
- user flavor, Gemma 4 E4B (`gemma-4-E4B-it.litertlm`, 3.66GB), LiteRT-LM 0.20.0
- 엔진 기본값: GPU + FLOAT32 연산 + 추측 디코딩, `maxNumTokens = 7168` (`2026-11-30-device-inference-speed.md`)

## 원인

두 경로가 동시에 `LlmEngine.load()`를 불렀고, `load()`에는 동기화가 없었다.

1. 앱을 열면 `MainActivity.onCreate` → `CoachingViewModel.warmUpDeviceModel()`이 IO 스레드에서 `engine.load()`를 시작한다. GPU 로드는 약 17초 걸린다.
2. 그 사이 "코칭 받기"를 누르면 `DeviceLlm.ensureReady()`(`CoachLlm.kt`)가 `!engine.isLoaded`를 보고 `engine.load()`를 한 번 더 부른다. 첫 번째 로드가 아직 `engine` 필드를 채우기 전이라 isLoaded는 false다.
3. Engine이 두 개 만들어진다. 엔진 하나가 GPU 메모리를 약 5.9GB 쓰므로(`GL mtrack 5,904,604K`, 앱 전체 PSS 6.96GB) 두 개는 기기 RAM을 넘는다.
4. lmkd가 메모리를 확보하려고 백그라운드 앱부터 죽이다가 **런처(`com.sec.android.app.launcher`)와 포그라운드 앱까지** 죽인다. 런처가 다시 뜨는 과정이 "화면이 꺼졌다 켜지는" 것으로 보인다.

Java·네이티브 크래시가 아니라서 크래시 버퍼에는 아무것도 남지 않는다. `exit-info`의 `reason=3 (LOW_MEMORY)`에서 처음 확인했다.

## 재현 (2026-11-30, 무선 adb)

메모리 샘플러(2초 간격, `/proc/meminfo`의 MemAvailable, 앱·런처 PID)와 logcat을 켜고 두 조건을 비교했다.

| 조건 | 결과 |
| --- | --- |
| 앱을 열고 약 25초 뒤(미리 올리기 끝난 뒤) 코칭 | 정상 완료. 남은 메모리 약 1GB에서 안정 |
| 앱을 열고 3초 뒤(미리 올리기 중) 코칭 | 8초 만에 종료 |

두 번째 조건의 기록:

| 시각 | 사건 | MemAvailable |
| --- | --- | --- |
| 19:19:45 | 앱 실행, 미리 올리기 시작 | 4.97GB |
| 19:19:48 | 코칭 누름 → 두 번째 load() | 4.22GB |
| 19:19:52 | | 2.45GB |
| 19:19:55 | 런처 PID 사라짐 | 0.69GB |
| 19:19:56 | 앱 종료 `reason=3 (LOW_MEMORY)`, `importance=100`(포그라운드) | |
| 19:19:57 | 런처 새 PID로 재시작 | 7.27GB |

정상 로드 한 번은 남은 메모리를 약 2.5GB 줄이고 멈췄다. 이 경우에는 7초 동안 4.3GB가 줄었다. 엔진 두 개가 동시에 올라간 것과 맞는다.
같은 날 19:05~19:11에도 같은 `LOW_MEMORY` 종료가 여러 번 기록되어 있었다(종료 직전 앱 RSS 6.1~6.5GB).

## 해결

1. `LlmEngine.load()`, `close()`, `configure()`에 `@Synchronized`를 붙였다. 뒤에 부른 쪽은 앞의 로드가 끝날 때까지 기다리고, 이미 올라간 엔진을 그대로 쓴다.
2. 생성도 한 번에 하나만 한다. `LlmEngine.generate()`는 `ReentrantLock.tryLock()`으로 잠그고, 이미 생성 중이면 `LlmBusyException`으로 바로 거절한다. 코칭과 상담(`HealthChat`)이 같은 엔진을 쓰므로 KV 캐시가 두 벌 생기는 것을 막는다.
3. 화면에서도 막는다. `UiState.llmBusy`(코칭 중 또는 상담 답변 중)이면 코칭 버튼과 상담 입력창을 비활성화하고 이유를 보여 준다.

## 확인

- 수정 빌드에서 "앱 열고 3초 뒤 코칭"을 다시 했다. 앱 PID 유지, 런처 PID 유지(27762), MemAvailable 약 1GB에서 안정, 코칭 결과 정상 표시(근거 검사: 모든 수치가 앱 계산값과 맞음).
- `exit-info`에 새 종료 기록이 없었다.

## 남은 위험

- **모델 하나만으로도 여유가 적다.** 앱 PSS 약 7.0GB(기기 RAM의 61%), 코칭 중 MemAvailable 약 1GB. 무거운 앱이 많이 떠 있으면 이중 로드가 없어도 같은 종료가 날 수 있다. 시연 전에는 최근 앱을 정리한다.
- 메모리를 줄이는 방법 후보:
  - `maxNumTokens` 7168 → 입력 실측에 맞춰 줄이기 (KV 캐시 감소)
  - 연산 정밀도 FLOAT32 → 더 작은 형식. **LiteRT-LM 0.20.0 Android `ActivationDataType`에는 FLOAT32, FLOAT16, INT16, INT8만 있고 BF16은 없다**(라이브러리 클래스에서 확인). FLOAT16은 S25 GPU에서 토큰이 깨졌다(`2026-11-30-device-inference-speed.md`). BF16을 쓰려면 이를 지원하는 LiteRT-LM 버전이 나와야 한다. INT16·INT8은 2026-11-30에 한 번씩 재 보다가 중단했다(GPU + 추측 디코딩, trend_032, 관리자 앱 bench). INT16은 GPU 메모리(`GL mtrack`)가 약 497초 뒤에야 올라왔고(최대 약 4.0GB, FLOAT32는 약 5.9GB) 600초 안에 코칭이 끝나지 않았다. INT8은 약 6분 동안 GPU 메모리가 올라오지 않고 앱 CPU 사용률 0%에 머물러 진행되지 않았다(원인 미확인). FLOAT32(생성 전체 58초)보다 훨씬 느려 서비스 후보에서 뺀다.
- 메모리 부족 종료는 앱이 잡을 수 없다(프로세스가 바로 죽는다). 로드 전에 `ActivityManager.MemoryInfo.availMem`을 보고 부족하면 CPU로 올리거나 안내하는 방어는 아직 없다.
