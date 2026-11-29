# Gemma 4 E2B·E4B QAT Mobile(전체, Text-only)을 transformers 백엔드로 평가한다

날짜: 2026-11-28

## 배경

Gemma 4 문서(https://gemma.ai/models/gemma-4/#parameter-sizes-and-quantization)의 로드 메모리 표에는 E2B·E4B마다 Mobile과 Mobile (Text-only) 열이 있다(E2B 1.1 / 0.84 GB, E4B 2.5 / 2.2 GB, LiteRT-LM 기준). 식단 코칭은 텍스트만 주고받으므로 이 두 형태가 실제 후보다.

공개된 체크포인트는 `google/gemma-4-{E2B,E4B}-it-qat-mobile-transformers`(safetensors, `quant_method: gemma`)다. GGUF가 없어 llama.cpp로 돌릴 수 없다. Text-only용 체크포인트는 따로 없다. 같은 파일에서 비전·오디오 타워를 빼고 언어 모델만 올리는 형태다. 비트 배치는 config.json `module_quant_configs`에 있다(본체 4비트, E2B는 15층 이후 MLP 2비트, token 임베딩·lm_head 2비트, PLE는 E2B 4비트·E4B 2비트, per_layer gate/projection 8비트, 8비트 활성값 SRQ).

## 결정

1. `src/baymax/agent/backends/transformers_hf.py`를 추가하고 모델 카드 4개(`gemma4-{e2b,e4b}-mobile`, `-mobile-text`)를 만든다. Text-only는 카드의 `load.text_only: true`로 `Gemma4ForCausalLM`에 언어 모델 가중치만 읽는다.
2. 합성 시나리오 100건(`eval/eval_b/drafts`), `diet_coaching_v1`, fs0, greedy로 돌린다. transformers 백엔드에는 아직 문법 제약이 없어 제약 없이 돌린다. 2026-11-28 e04 결정(JSON 제약만)과 조건이 다르므로, 파싱 실패는 형식 붕괴로 따로 보고 수치 환각·judge로 내용을 비교한다.
3. run은 `tests/gemma_mobile/<YYYYMMDD>_<모델>_transformers_hf_diet_coaching_v1_fs0_drafts100_gpu/`에 둔다.
4. e04(GGUF 임베딩 축소)는 이 평가 뒤로 미룬다. 11/28에 시작한 e04 QAT json run(`tests/gemma_quant/20261128_gemma4-e4b-q4_*_json_*`)은 중간에 멈춘 미완 run이다.

## 확인한 것

- transformers 5.24.1에서 per_layer 임베딩 scale이 층마다 하나씩([vocab, 층 수]) 저장돼 있어 그대로는 읽히지 않는다(QuantizedEmbedding이 [vocab, 1]로 만든다). `ignore_mismatched_sizes`는 scale을 새로 초기화하므로 쓰지 않고, 만들 때 체크포인트의 열 수로 만든다. dequant 코드는 블록별 scale을 이미 지원한다.
- Text-only를 그냥 읽으면 `text_config.dtype`(bfloat16)으로 돌아 전체 모델(float32)과 logit이 최대 5.8 달랐다. 같은 float32로 맞추면 전체 모델과 logit이 완전히 같다(최대 차이 0.0, E2B). 가중치 1371개와 모듈별 비트도 같다. 따라서 텍스트 출력에서 Mobile과 Mobile (Text-only)은 같은 모델이고, 차이는 메모리뿐이다.
- 매 forward마다 하던 가중치 dequant를 한 번만 하게 캐시해도 logit이 같다(최대 차이 0.0). PC 속도만 바꾼다.

## 알려진 한계

- PC transformers 실행이라 지연·메모리는 기기 값이 아니다. 캐시 때문에 GPU 메모리는 오히려 커진다(E2B 약 19 GB). 4개 run을 GPU 2개에 2개씩 동시에 돌려 지연은 조건 간 비교에도 쓰지 않는다.
- 문서의 메모리 수치와 "Mobile versions use LiteRT-LM"은 LiteRT-LM 번들 기준이다. `litert-community`의 `.litertlm` 번들이 이 safetensors와 같은 가중치인지는 확인하지 않았다.
- 문법 제약 없는 비교라 GGUF 계열의 JSON 제약 run과 파싱 수치를 바로 비교하지 않는다.
