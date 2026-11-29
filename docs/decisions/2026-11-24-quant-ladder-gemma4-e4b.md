# Gemma-4 E4B 양자화 단계 실험

날짜: 2026-11-24

## 결정

- 비교 모델 벤치마크(`eval/reports/benchmark.md`)에서 수치 환각과 judge 점수가 가장 좋았던 Gemma-4 E4B를 양자화 실험의 기준 모델로 삼는다.
- 공식 `google/gemma-4-E4B-it`(리비전 `4ecc2ba6…`)을 BF16 GGUF로 변환해 기준점으로 두고, 같은 파일에서 Q8_0, Q6_K, Q5_K_M, Q4_K_M, Q4_0, Q3_K_M을 직접 만든다. 공식 QAT Q4_0은 비교점으로 둔다.
- 임베딩(`token_embd`, `per_layer_token_embd`)은 모든 양자화 단계에서 Q6_K로 고정한다. E4B 파라미터의 약 절반이 층별 임베딩이라, 고정하지 않으면 본체 비트와 임베딩 비트 효과가 섞인다. 공식 QAT 파일도 임베딩이 Q6_K다.
- 바꾸는 것은 양자화 형식 하나뿐이다. 프롬프트 `diet_coaching_v1`, few-shot 0, 합성 시나리오 100건, temperature 0, seed 0, max_tokens 1536, n_ctx 8192, CUDA 6을 고정한다.
- BF16과 QAT는 한 번씩 더 돌려 같은 조건의 차이(잡음 바닥)를 잰다. 조건 간 차이가 이보다 작으면 양자화 효과로 보지 않는다.

## 지표

- 주 지표는 **수치 환각 건수**다. 파싱에 성공한 출력 중 analysis에 없는 수치 때문에 문장이 하나라도 걸러진 건 수다(`grounding_score.json`의 `numbers_removed`). 환각을 "analysis에서 관측하지 못한 수치를 지어내는 행위"로 정한 정의(`2026-11-23-grounding-numbers-only.md`)를 그대로 센다.
- Grounding 점수(100 - 수치 환각 건수 - 파싱 실패)를 함께 적는다. 파싱 실패는 환각이 아니라 형식 오류라 따로 보인다.
- 수치는 맞지만 잘못 붙인 해석 오류, BF16 대비 새로 생긴 오류, 출력 품질은 LLM judge(`judge_prompt_v2`)로 본다. judge는 BF16, Q8_0, Q4_K_M, Q3_K_M, QAT 다섯 조건만 채점한다.
- 토큰 단위 비율(근거 없는 수치 / 검사 수치)은 수치를 많이 쓰는 출력일수록 낮게 나오므로 참고 열로만 둔다.

## 미룬 것

- Q2_K와 imatrix(IQ 계열). 보정 문장은 평가 시나리오나 개인 건강 데이터가 아닌 일반 한국어 텍스트로 만든다.
- S25 실측. GGUF 형식은 llama.cpp 전용이므로, 이 실험은 "몇 비트까지 내려도 환각이 늘지 않는가"의 근거로 쓰고 기기 형식은 런타임에 맞춰 다시 고른다.

## 관련

- 실험 정의: `eval/experiments/e03_quant_ladder_gemma4_e4b.yaml`
- 스크립트: `scripts/quantize_ladder.py`, `scripts/compare_quant.py`
- run: `tests/gemma_quant/`
