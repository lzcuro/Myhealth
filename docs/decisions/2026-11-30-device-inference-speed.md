# 기기 추론 기본값을 GPU + FLOAT32 연산 + 추측 디코딩으로 바꾼다

날짜: 2026-11-30
상태: 채택. `2026-11-30-coaching-retry-with-feedback.md` 결정 6("기기 백엔드 기본값을 CPU로")을 바꾼다.

## 배경

- CPU 코칭이 약 2분 걸려 서비스로 쓰기에 느리다. 그 가운데 절반 가까이가 입력(약 4,500토큰) 처리다.
- S25 GPU는 LiteRT-LM 기본 설정에서 토큰이 겹치거나 빠진 출력을 냈다(89.6g → "8.6g", "46.4.4%").
- LiteRT-LM 0.20.0(최신)의 `EngineConfig`에는 연산 정밀도(`activationDataType`), 추측 디코딩(`speculativeDecodingConfig`), CPU 스레드 수(`Backend.CPU(threadCount)`)가 있다.
- 모델 저장소의 `gemma-4-E4B-it-gpu.litertlm`은 웹(WebGPU)용이다. 안드로이드 GPU는 지금 파일(`gemma-4-E4B-it.litertlm`)을 쓴다. S25 칩(SM8750)용 E4B NPU 파일은 공개되지 않았다.

## 측정 (S25 SM-S931N, trend_032, 관리자 앱 `--ez bench true`, 조건마다 앱을 새로 띄움)

| 조건 | 로드(초) | 첫 글자(초) | 생성 전체(초) | 파싱 | Grounding | CPU 기본과 같은 출력 |
|---|---|---|---|---|---|---|
| CPU 기본 | 0.6 | 47.1 | 128.2 | 통과 | modified (1) | 기준 |
| CPU 4스레드 | 0.9 | 55.7 | 142.8 | 통과 | modified (1) | 같음 |
| CPU 8스레드 | 0.7 | 41.7 | 148.0 | 통과 | modified (1) | 같음 |
| CPU 8스레드 + 추측 디코딩 | 1.3 | 40.3 | 85.0 | 통과 | modified (1) | 같음 |
| GPU + FLOAT32 | 18.4 | 23.6 | 114.6 | 통과 | passed (0) | 다름 |
| **GPU + FLOAT32 + 추측 디코딩** | 16.4 | **18.0** | **58.0** | 통과 | passed (0) | 다름 |
| GPU + FLOAT16 | - | - | - | 12분 안에 끝나지 않음 | | |

- 로드는 앱 시작 때 미리 하므로 사용자가 기다리는 시간은 "생성 전체"다. CPU 로드가 짧은 것은 이전 실행이 남긴 캐시 때문이다.
- GPU 깨짐은 기본 연산 정밀도(FLOAT16) 문제였다. FLOAT32로 두면 출력이 정상이다(수치·문장 확인).
- 추측 디코딩은 CPU·GPU 모두 출력 속도를 약 2배로 올렸다. CPU에서는 greedy 출력이 그대로였다.
- 스레드 수만 바꾸는 것은 효과가 없거나 오히려 느렸다.

## 결정

1. 기기 기본값을 **GPU + FLOAT32 연산 + 추측 디코딩**으로 한다(`LlmEngine.DEFAULT`). GPU를 올리지 못하면 같은 옵션의 CPU(추측 디코딩 포함)로 올린다.
2. 사용자 앱은 시작할 때 모델을 미리 올린다(GPU 약 17초).
3. 관리자 앱의 `--ez bench true --ez gpu .. --ei threads .. --es act .. --es spec ..`로 조건을 바꿔 다시 잴 수 있다. 실행 기록에 `engine_options`, `first_token_s`가 남는다.

## 한계

- GPU 출력은 CPU(평가에 가까운 경로)와 글자 단위로 다르다. 기기 결과 judge(`eval/runs/20261130_gemma4-e4b-litertlm_s25-cpu_...`)는 CPU 출력이다. GPU 기본값으로 시연 8건을 다시 돌려 확인한다(아래).
- 한 시나리오 측정이다. 출력 길이에 따라 시간이 달라진다.

## 확인: 시연 8건을 새 기본값으로 (관리자 앱 일괄 실행, 연속 실행)

| 시나리오 | GPU 생성(초) | CPU 생성(초, 앞선 run) | 파싱 | Grounding |
|---|---|---|---|---|
| trend_032 | 147.0 | 121.7 | 통과 | passed |
| trend_002 | 29.6 | 74.5 | 통과 | passed |
| trend_009 | 27.6 | 91.4 | 통과 | passed |
| trend_012 | 52.5 + 재생성 57.8 | 181.3 | 통과 | 1차 grounding_emptied → 재생성 passed |
| trend_029 | 30.6 | 95.7 | 통과 | passed |
| trend_037 | 54.5 | 151.9 | 통과 | passed |
| trend_036 | 61.2 | 164.2 | 통과 | passed |
| trend_048 | 96.3 (첫 글자 76.8) | 101.2 | 통과 | passed |

- 8건 모두 파싱 통과, 근거 없는 수치 0. 합계 557초(CPU 982초).
- trend_032·048이 느린 것은 30분 넘게 연속 실행한 뒤 발열 제한(thermal status 2)으로 본다. trend_032 단독 측정은 58초였다. 식힌 뒤 다시 재야 확정한다.

## 실험 기록

- 백엔드·옵션 7조건: `eval/runs/20261130_gemma4-e4b-litertlm_s25-backend-bench_diet_coaching_v3_act_fs0/` (`summary.md`, `manifest.json`)
- GPU 기본값 시연 8건: `eval/runs/20261130_gemma4-e4b-litertlm_s25-gpu-f32-spec_diet_coaching_v3_act_fs0/`
- CPU 시연 8건(비교 기준·judge 묶음): `eval/runs/20261130_gemma4-e4b-litertlm_s25-cpu_diet_coaching_v3_act_fs0/`
- 앱 실행 기록 원본(프롬프트·원문 포함)은 각 폴더 `device_runs/`에 로컬로만 둔다(.gitignore). GPU FLOAT16 깨짐 원본도 벤치 폴더에 있다.
