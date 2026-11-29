# 양자화 비교 모델 5종과 재현 조건

- 날짜: 2026-11-23
- 상태: 채택
- 관련: `config/models/*.yaml`, `src/baymax/agent/adapters/`, `tests/unit/test_adapters.py`, `tests/<계열>/<run>/`,
  `2026-11-23-grounding-spaced-dates-and-nutrient-position.md`

## 결정 (사용자)

Gemma-4 E4B와 비교할 온디바이스 후보로 Gemma-4 E2B, Qwen3.5 4B, EXAONE 4.0 1.2B, Kanana 1.5 2.1B를 둔다.

HyperCLOVA X SEED 1.5B도 같은 조건으로 돌렸지만, 100건 모두 파싱에 실패해 **비교 대상에서 뺀다**(사용자 결정).
모델 카드는 `role: excluded`로 남기고, run은 `data/interim/coaching_runs/`에만 둔다(`tests/`에서는 지웠다).

## 가중치

| 모델 카드 | GGUF 출처 | 양자화 | 라이선스 |
| --- | --- | --- | --- |
| `gemma4-e2b-q4` | Google 공식 `gemma-4-E2B-it-qat-q4_0-gguf` | QAT Q4_0 | Apache 2.0 |
| `qwen3.5-4b-q4` | `unsloth/Qwen3.5-4B-GGUF` (Qwen 공식 GGUF 없음) | Q4_K_M | Apache 2.0 |
| `exaone4.0-1.2b-q4` | LG 공식 `EXAONE-4.0-1.2B-GGUF` | Q4_K_M | EXAONE 1.2 - NC (연구·교육용만) |
| `hyperclovax-seed-1.5b-q4` | `naver-ellm/HyperCLOVAX-SEED-Text-Instruct-1.5B-GGUF` | Q4_K_M | HyperCLOVA X SEED (상업 이용 가능, 조건 있음) |
| `kanana1.5-2.1b-q4` | Kakao 공식 safetensors를 직접 변환 (공식 GGUF 없음) | Q4_K_M (5.23 BPW) | Apache 2.0 |

- 모든 파일을 커밋 해시로 고정해 받고, Hugging Face가 공개한 sha256과 맞춰 봤다. 해시는 모델 카드에 있다.
- **양자화 방식은 모델마다 다르다.** Gemma만 공식 QAT Q4_0이고, 나머지는 배포된 Q4_K_M을 그대로 썼다(Kanana만 직접 양자화).
  같은 "4비트"라도 방식이 다르므로, 결과를 볼 때 이 차이를 함께 적는다.
- **EXAONE은 비상업 라이선스다.** 비교 평가에만 쓰고 제품에는 넣지 않는다.
- **HyperCLOVA X:** 원본 저장소는 로그인이 필요하다. 네이버의 llama.cpp 포크가 안내하는 naver-ellm GGUF를 썼다.
- **Kanana 변환:** llama.cpp `convert_hf_to_gguf.py`(커밋 44d50873)로 BF16 GGUF를 만든 뒤, llama-cpp-python 0.3.36의 `llama_model_quantize`로
  Q4_K_M을 만들었다. 변환 환경은 transformers 4.57.6과 torch 2.11 CPU다. transformers 5.x는 Kanana 설정을 거부했다
  (hidden 1792 / head 24, `head_dim` 128을 따로 지정한 설정).

## 실행 조건 (모든 모델 같음)

- 입력: `eval/eval_b/drafts/` 100건의 `llm_input.json`. GPT-5.5와 같은 프롬프트(`diet_coaching_v1`, sha `dbda8b87…`)다.
- 생성: llama-cpp-python 0.3.36 CUDA, temperature 0, max_tokens 1536, n_ctx 8192, 모든 층 GPU. JSON 문법 제약은 쓰지 않았다.
- 추론 모드가 있는 모델(Qwen3.5, EXAONE 4.0)은 비추론 모드로 생성했다(공식 템플릿의 빈 사고 블록).
- GPU: RTX PRO 6000 Blackwell(6·7번). 지연시간은 서버 GPU 값이라 스마트폰 지연으로 쓰지 않는다.

## 채팅 템플릿 검증

모델별 어댑터(`qwen.py`, `exaone.py`, `kanana.py`, `hyperclovax.py`)가 공식 템플릿(jinja2로 렌더링)과 같은 문자열을 내는 것을
실제 입력 100건 전부에서 확인했다. HyperCLOVA X는 GGUF 메타데이터의 템플릿이 기준인데, 원본 `tokenizer_config.json`의 템플릿과 같다.
BOS는 Gemma와 Kanana에만 붙고(llama.cpp가 붙인다), 턴 구분 토큰은 모두 토큰 하나로 잡힌다.

## 결과 (2026-11-23, Grounding 보완 후)

| 모델 | 파싱 | 수치로 걸러진 건 | 근거 없는 수치 / 검사한 수치 | 자동 검사 통과 | 지연 중앙값 | 평균 출력 토큰 |
| --- | --- | --- | --- | --- | --- | --- |
| GPT-5.5 (참고) | 100 | 0 | 0 / 621 | 100 | 20.5 s | 1772 |
| Gemma-4 E4B | 100 | 0 | 0 / 383 | 97 | 3.0 s | 595 |
| Gemma-4 E2B | 100 | 1 | 1 / 227 | 84 | 3.4 s | 798 |
| Qwen3.5 4B | 100 | 5 | 6 / 645 | 87 | 2.8 s | 635 |
| EXAONE 4.0 1.2B | 100 | 7 | 8 / 240 | 63 | 1.2 s | 497 |
| Kanana 1.5 2.1B | 80 | 2 | 8 / 331 | 62 | 2.0 s | 623 |
| HyperCLOVA X SEED 1.5B | 0 | — | — | 0 | 1.4 s | 751 |

- **Kanana 파싱 실패 20건:** 15건은 JSON 대신 마크다운 보고서를 썼고, 5건은 필수 키가 없었다.
- **HyperCLOVA X 파싱 실패 100건:** 유효한 JSON을 거의 쓰지 못했다(`}}`, `evidence_refs` → `evidenceia`, `chart_refs` → `chart`).
  우리 쪽 문제가 아닌지 확인했다. llama.cpp의 토큰 id가 원본 HF 토크나이저와 실제 입력 20건 모두 같고, 템플릿도 원본과 같다.
  같은 조건에서 나온 모델 자체의 결과다.
- **벤치마크 Grounding 점수**는 파싱 실패도 1점을 뺀다(`2026-11-23-grounding-score.md`). Kanana는 78점이다.
