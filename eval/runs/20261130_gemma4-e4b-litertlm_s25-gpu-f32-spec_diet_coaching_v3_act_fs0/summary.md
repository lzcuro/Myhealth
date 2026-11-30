# S25 GPU + FLOAT32 + 추측 디코딩: 시연 시나리오 8건

관리자 앱 `--ez batch_demos true`로 연속 실행(18:06~18:26). 벤치마크 직후라 발열 제한(thermal status 2) 상태였을 수 있다. CPU 비교 기준은 `20261130_gemma4-e4b-litertlm_s25-cpu_diet_coaching_v3_act_fs0`.

- 기기: Galaxy S25 SM-S931N (SM8750, Android 17), 런타임: LiteRT-LM 0.20.0 Android
- 모델: `gemma-4-E4B-it.litertlm` (3,659,530,240 bytes)
- 프롬프트: `diet_coaching_v3_act`, greedy topK=1, max_output 1536, maxNumTokens 7168
- 코드: `bb2eab10b429`
- 원본 실행 기록: `device_runs/` (로컬, 커밋하지 않음)

| 실행 기록 | 시나리오 | 엔진 옵션 | 로드(초) | 첫 글자(초) | 생성(초) | 재생성 | 파싱 | Grounding (근거 없음/검사) | 첫 행과 같은 출력 |
|---|---|---|---|---|---|---|---|---|---|
| 20261130_181404.json | trend_032 | GPU f32 spec-on | 13.0 | 13.3 | 147.0 | - | True | passed (0/12) | True |
| 20261130_181434.json | trend_002 | GPU f32 spec-on | 13.0 | 15.3 | 29.61 | - | True | passed (0/5) | False |
| 20261130_181502.json | trend_009 | GPU f32 spec-on | 13.0 | 12.5 | 27.64 | - | True | passed (0/5) | False |
| 20261130_181653.json | trend_012 | GPU f32 spec-on | 13.0 | 16.1 | 52.5 + 57.82 | grounding_emptied | True | passed (0/1) | False |
| 20261130_181723.json | trend_029 | GPU f32 spec-on | 13.0 | 13.3 | 30.58 | - | True | passed (0/5) | False |
| 20261130_181818.json | trend_037 | GPU f32 spec-on | 13.0 | 19.4 | 54.47 | - | True | passed (0/9) | False |
| 20261130_182017.json | trend_036 | GPU f32 spec-on | 13.0 | 20.6 | 61.21 | - | True | passed (0/5) | False |
| 20261130_182546.json | trend_048 | GPU f32 spec-on | 13.0 | 76.8 | 96.31 | - | True | passed (0/6) | False |
