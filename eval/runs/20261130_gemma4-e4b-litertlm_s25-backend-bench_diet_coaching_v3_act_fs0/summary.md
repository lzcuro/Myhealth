# S25 기기 추론 가속 실험 (trend_032, 백엔드·옵션 7조건)

조건마다 관리자 앱을 새로 띄워 `--ez bench true ...`로 1회 실행. GPU + FLOAT16(LiteRT-LM GPU 기본 정밀도) 조건은 12분 안에 끝나지 않아 기록이 없다. 같은 조건의 앞선 실행(같은 날 14:06, 15:01, 원본은 device_runs/gpu_f16_*.json)은 토큰이 깨져 파싱에 실패했다.

- 기기: Galaxy S25 SM-S931N (SM8750, Android 17), 런타임: LiteRT-LM 0.20.0 Android
- 모델: `gemma-4-E4B-it.litertlm` (3,659,530,240 bytes)
- 프롬프트: `diet_coaching_v3_act`, greedy topK=1, max_output 1536, maxNumTokens 7168
- 코드: `bb2eab10b429`
- 원본 실행 기록: `device_runs/` (로컬, 커밋하지 않음)

| 실행 기록 | 시나리오 | 엔진 옵션 | 로드(초) | 첫 글자(초) | 생성(초) | 재생성 | 파싱 | Grounding (근거 없음/검사) | 첫 행과 같은 출력 |
|---|---|---|---|---|---|---|---|---|---|
| 20261130_174129.json | trend_032 | CPU | 0.6 | 47.1 | 128.2 | - | True | modified (1/11) | True |
| 20261130_174359.json | trend_032 | CPU 4스레드 | 0.9 | 55.7 | 142.85 | - | True | modified (1/11) | True |
| 20261130_174757.json | trend_032 | CPU 8스레드 | 0.7 | 41.7 | 148.0 | - | True | modified (1/11) | True |
| 20261130_174929.json | trend_032 | CPU 8스레드 spec-on | 1.3 | 40.3 | 84.96 | - | True | modified (1/11) | True |
| 20261130_175150.json | trend_032 | GPU f32 | 18.4 | 23.6 | 114.62 | - | True | passed (0/9) | False |
| 20261130_175314.json | trend_032 | GPU f32 spec-on | 16.4 | 18.0 | 58.03 | - | True | passed (0/12) | False |
