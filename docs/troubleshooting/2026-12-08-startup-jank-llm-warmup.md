# 앱을 열 때 렉: 시작하자마자 LLM을 GPU로 올림

날짜: 2026-12-08
상태: 첫 화면은 해결. 식단 탭에 들어갈 때 GPU 로드 중 끊김과 KV 5120의 CPU 폴백 문제가 남아 있다(아래 "남은 위험" 참고).

## 증상

- 사용자 앱을 열면 처음 몇 초에서 십여 초 동안 화면이 조금씩 끊긴다.
- 프런트 최적화 문제인지 데이터 읽기가 느린 건지 겉으로는 구분되지 않았다.

## 환경

- Galaxy S26 (SM-S942N, Exynos 2600), RAM 11.9GB (`MemTotal 11910612 kB`), 무선 adb
- user flavor, Gemma 4 E4B (`gemma-4-E4B-it.litertlm`), LiteRT-LM 0.20.0, 엔진 기본값 GPU + f32 + 추측 디코딩

## 원인

`MainActivity.onCreate`에서 `vm.warmUpDeviceModel()`이 앱을 열자마자 LLM을 GPU로 올렸다. 렉의 주원인은 이 작업이었다(Compose 화면 코드나 데이터 읽기가 아니었다).

1. `LlmEngine.load()`는 GPU KV 6000부터 올린다. S26에서는 약 10초 걸린 뒤 여유 RAM이 651MB로 기준 800MB에 못 미쳐 내리고, KV 5120을 다시 올렸다(8.0초). **열 때마다 두 번 올렸다.**
2. 그동안 앱 GPU 메모리(`GL mtrack`)가 **6.9GB**, 앱 PSS가 7.6GB까지 올랐고 기기 여유 RAM(`MemAvailable`)은 0.8GB로 떨어졌다.
3. lmkd가 메모리를 확보하려고 다른 앱 **20개 이상**을 종료했다. 그중에는 이 앱이 읽고 있던 Samsung Health(`com.sec.android.app.shealth`)도 있었다.
4. GPU가 모델 커널을 컴파일하는 동안 화면 렌더링도 밀렸다(99퍼센타일 프레임 121ms).
5. 같은 시간에 Samsung Health 권한 요청 두 건(→ [권한 창 반복](2026-12-08-health-permission-prompt-every-launch.md)), Samsung Health 읽기 두 건(달력 70일, 오늘 21일), Python 초기화(설정 파일을 지우고 다시 풀기)가 겹쳤다.

## 재현 (수정 전, 콜드 스타트)

```sh
adb shell am force-stop com.baymax.demo; adb logcat -c
adb shell dumpsys gfxinfo com.baymax.demo reset
adb shell am start -W -n com.baymax.demo/.MainActivity
# 약 20초 뒤
adb shell dumpsys gfxinfo com.baymax.demo          # 프레임
adb logcat -d | grep -E "LlmEngine|lmkd.*Reclaim"   # 로드 단계, 종료된 프로세스
adb shell dumpsys meminfo com.baymax.demo | grep -E "GL mtrack|TOTAL PSS"
```

| 시각 (13:21) | 사건 |
| --- | --- |
| 39.6 | 프로세스 시작 |
| 39.98 | `requestPermissions` 두 번 동시 호출, 둘 다 2003 실패 뒤 재시도 → 권한 창 두 개 |
| 40.17 | LiteRT GPU 환경 생성, KV 6000 로드 시작 |
| 43.4~48.9 | lmkd가 Samsung Health를 포함해 다른 앱을 연달아 종료 |
| 50.57 | `GPU kv6000 로드 뒤 여유 RAM 651MB < 800MB, 다음 단계로` |
| 58.54 | `모델 로드: GPU f32 spec-on kv5120, 8.0초, 여유 RAM 946MB` |

## 해결

| 파일 | 바꾼 것 |
| --- | --- |
| `MainActivity.kt` | 앱을 열 때 `warmUpDeviceModel()`을 부르지 않는다 |
| `UserApp.kt` | 식단·상담 화면에 들어가고 달력·오늘 읽기가 끝난 뒤에 모델을 올린다(코칭·상담에만 쓰므로) |
| `LlmEngine.kt` | 지난번에 GPU로 올라간 KV 크기(`SharedPreferences llm_engine/gpu_kv`)부터 시도한다. 실패할 6000을 매번 다시 올리지 않는다 |
| `LlmEngine.kt` | 로드 직후 여유 RAM이 기준보다 낮으면 최대 4초 동안 250ms 간격으로 다시 잰다(`RAM_SETTLE_MS`). 아래 "확인 2" 참고 |
| `PythonPipeline.kt` | `baymax_root`(설정·카탈로그)를 APK가 바뀌었을 때만 다시 푼다(`.apk_stamp` = `lastUpdateTime`). 전에는 열 때마다 지우고 다시 풀었다 |

## 확인 (S26, 같은 명령)

### 1. 첫 화면 (콜드 스타트)

| 항목 | 수정 전 | 수정 후 |
| --- | --- | --- |
| 시작 시간 (`am start -W` TotalTime) | 698ms | 403ms |
| 앱 PSS | 7.6GB | 0.17GB |
| `GL mtrack` | 6.9GB | 6MB |
| 시작 후 lmkd가 종료한 앱 | 20개 이상 | 0 |
| 권한 창 | 2개 | 0 |
| 프레임 | 555프레임 중 jank 21개 (3.8%) | 123프레임 중 jank 2개 (1.6%) |
| `baymax_root` 다시 풀기 | 매번 | 안 함 (디렉터리 시각 그대로) |

남은 jank 2개는 첫 프레임 구성 때 생긴다(99퍼센타일 113ms).

### 2. 식단 탭에 들어갈 때 (모델 로드)

KV 5120으로 바로 올렸지만 로드 직후 여유 RAM이 621MB로 기준(800MB)에 못 미쳐 **CPU로 떨어졌다**(`모델 로드: CPU f32 spec-on kv6000, 0.9초`). 수정 전에는 KV 6000 시도가 lmkd에게 다른 앱을 더 많이 정리하게 만든 덕분에 5120이 통과했던 것이다. 로드 중 프레임은 164프레임 중 jank 17개(10.4%), 99퍼센타일 200ms였다.

→ 로드 직후 여유 RAM을 몇 초 동안 다시 재는 코드를 넣었다(`RAM_SETTLE_MS`). **이 빌드는 아직 기기에서 확인하지 않았다.**

## 남은 위험·다음 할 일

- 식단 탭에 처음 들어가면 GPU 로드 동안(약 8초) 화면이 끊긴다. GPU 메모리 약 6GB를 잡는 동안 시스템이 다른 앱을 종료하는 것 자체가 원인이라 화면 코드로는 없앨 수 없다.
- 여유 RAM은 백그라운드 앱 상태에 따라 달라진다. 재확인을 기다려도 800MB에 못 미치면 CPU(느림)로 올라간다. 재확인 빌드로 GPU 유지율을 다시 잰다.
- 기억한 KV는 5120으로 굳는다. KV 6000은 다시 시도하지 않는다(S26에서는 원래도 매번 5120으로 끝났다).
