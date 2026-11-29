# Baymax

개인 생체데이터를 기기 안에서 모아 분석하는 온디바이스 헬스케어 AI다. 이 저장소 루트가 프로젝트 루트이며, Python 패키지 이름은 `baymax`다.

수치 기준과 스키마는 `config/`에 두고 Python과 Kotlin이 같이 읽는다. 모델이 말한 건강 수치는 `src/baymax/grounding`에서 도구 출력·DB 근거와 맞춘 뒤에만 사용자에게 나간다.

식단 구현의 기준 문서는 `docs/specs/diet_coaching_agent_spec_v1.0.docx`와 `docs/specs/diet_mvp_eval_set_spec.md`다. `docs/proposal/service_proposal.docx`는 이전 제안서이며, 식단 규칙이 겹치면 `docs/decisions/2026-10-15-spec-over-proposal.md`가 우선한다.

## 디렉토리

```
.
├── README.md
├── AGENTS.md                      # AI 작업 진입점
├── .gitignore
├── pyproject.toml
│
├── docs/
│   ├── proposal/                  # service_proposal.docx (이전 제안서, 보관)
│   ├── specs/                     # diet_coaching_agent_spec_v1.0.docx, diet_mvp_eval_set_spec.md
│   └── decisions/                 # 결정 기록 (파일 1개 = 결정 1개)
│
├── config/                        # 언어 중립 설정 (Python·Kotlin 공용)
│   ├── consumption_limits.yaml    # 카페인·나트륨 섭취 상한, 출처·버전 포함
│   ├── nutrition_reference.yaml   # 총열량 대비 비율·하루 섭취량 참조 기준
│   ├── diet_score.yaml            # 식단 점수(0~100) 가중치·구간
│   ├── insight_rules.yaml
│   ├── evidence_glossary.yaml     # LLM 컨텍스트의 ref·insight·상태값 정의 (LLM judge 입력용)
│   ├── schemas/                   # JSON Schema
│   │   ├── tool_args.schema.json
│   │   ├── analysis_v1.schema.json
│   │   └── coaching_draft.schema.json
│   └── models/                    # 모델 1개 = 파일 1개
│       ├── gemma4-e4b-q4.yaml
│       ├── gemma4-e2b-q4.yaml
│       ├── qwen3.5-4b-q4.yaml
│       ├── exaone4.0-1.2b-q4.yaml
│       └── upper-bound-api.yaml
│
├── data/                          # catalog/ 외에는 gitignore
│   ├── raw/samsung_health/        # 내보내기 원본 (수정 금지)
│   ├── interim/                   # 정규화 중간 산출물, 코칭 실행 결과(coaching_runs/)
│   ├── synthetic/diet/            # 합성 시나리오 (scripts/make_synthetic_diet.py가 생성)
│   ├── db/health.sqlite           # 3계층 Health DB (생성물)
│   └── catalog/
│       └── stimulant_products.json
│
├── models/                        # 가중치 (gitignore)
│
├── src/baymax/
│   ├── config.py                  # config/·catalog 로더
│   ├── etl/                       # samsung_sdk.py, samsung_profile.py
│   ├── db/                        # 스키마, repository (미구현)
│   ├── skills/
│   │   └── diet/                  # schema, period, normalize, stimulant, analysis, score, evidence, rules, executor
│   ├── agent/
│   │   ├── prompts/               # diet_coaching_v1.md (모델 무관)
│   │   ├── adapters/              # gemma.py, qwen.py, exaone.py (미구현)
│   │   ├── backends/              # base, llama_cpp, transformers_hf, litert_lm, api (미구현)
│   │   ├── coaching.py            # LLM 컨텍스트·메시지 구성
│   │   └── parse.py               # 출력 JSON 파싱
│   └── grounding/                 # validate_evidence.py
│
├── eval/
│   ├── eval_a/                    # data/dev.jsonl, data/test.jsonl, reference_labeler.py, score.py
│   ├── eval_b/                    # fixtures/, scenarios.jsonl, score.py
│   ├── experiments/               # e01_baseline.yaml, e02_fewshot_ablation.yaml
│   ├── runs/                      # 아래 이름 규칙. predictions.jsonl만 gitignore
│   └── reports/leaderboard.md
│
├── device/                        # S25 실측, 삼성 헬스 읽기 요구사항
│   ├── scripts/
│   ├── samsung-health-read-requirements.txt
│   └── results/                   # raw/ 는 gitignore
│
├── tests/
│   ├── conftest.py                # 합성 기록·카탈로그 픽스처
│   ├── unit/                      # TC-01~14
│   ├── golden/                    # 입력 → 기대 Analysis JSON, coaching/<모델>/ 골든 코칭 출력
│   └── gemma/, qwen/, exaone/, kanana/  # 비교 모델의 코칭 run과 judge_<모델 id>/
│
├── scripts/                       # run_diet_analysis.py 등 CLI
├── notebooks/
└── android/
    └── samsung-health-data-sdk-1.1.0/
        ├── 1.1.0/                 # Samsung Health Data SDK 1.1.0
        └── HealthDiary/          # 수면·식단을 JSON으로 저장하는 시험 앱
```

빈 디렉터리는 `.gitkeep`으로 자리를 잡아 두었다. `data/db/health.sqlite`, `data/interim/`의 분석 결과, `eval/runs/<...>/`는 실행 결과로 생긴다.

## 영역별 역할

### 문서 — `docs/`

- `proposal/service_proposal.docx`는 이전 제안서다. 식단 명세와 겹치는 문장은 결정 기록이 대체한다. 기기 경로와 S25 성능 목표는 이 파일에 남아 있다. 러닝 코치와 다수 Skill 라우팅은 보류했다(`docs/decisions/2026-11-29-scope-diet-coaching-only.md`).
- `specs/diet_coaching_agent_spec_v1.0.docx`는 식단 코칭 개발자 명세서 v1.0이다. 예전 파일명은 `diet_mvp_eval_set_spec.docx`였고, 본문에 맞게 바꿨다.
- `specs/diet_mvp_eval_set_spec.md`는 Eval-A·Eval-B의 라벨·채점 기준이다. 앱 범위를 식단 코칭 버튼 하나로 줄여 Eval-A는 보류했다(`docs/decisions/2026-11-29-scope-diet-coaching-only.md`).
- `decisions/`는 결정 하나당 파일 하나다. 파일명은 `YYYY-MM-DD-짧은-제목.md`로 한다.

### 설정 — `config/`

언어 중립이다. Python과 Kotlin이 같은 YAML·JSON을 읽으므로 이 디렉터리에 코드나 언어별 타입을 넣지 않는다.

- `consumption_limits.yaml`은 명세서 8.2의 식약처 카페인 한도(성인 400 mg/일, 임산부 300 mg/일, 어린이·청소년 2.5 mg/kg/일)와 나트륨 참조 기준(성인 2,300 mg/일)이다. 대상군이 확인될 때만 해당 id를 연결한다.
- `nutrition_reference.yaml`은 20~30대 참조 기준이다. 탄수화물·지방·포화지방·당류는 총열량 대비 %, 단백질·식이섬유·칼륨은 하루 섭취량이다. 대상군·성별·나이가 모두 맞을 때만 연결한다. 비타민 A·C, 칼슘, 철분은 SDK 단위를 확인하기 전까지 `active: false`다.
- `diet_score.yaml`은 식단 점수 산식이다. 프로젝트가 정한 산식이며 의학적 평가가 아니다.
- `insight_rules.yaml`은 명세서 8의 규칙 id와 2026-10-28에 추가한 규칙이다. 한도 숫자는 limits 파일의 id로 참조한다. 끼니 분포 규칙의 수치 조건은 명세서에 없어 비어 있다.
- `schemas/`는 도구 인자(`tool_args`), 식단 분석(`analysis_v1`), 코칭 초안(`coaching_draft`)의 JSON Schema다. 필드 계약은 명세서 4.3, 7.2, 9.3이고, 스키마 파일은 그 절을 옮기기 전까지 검증 게이트로 쓰지 않는다.
- `models/`는 모델 카드다. 가중치 경로는 `models/`(저장소 루트)에 있고, 카드에는 id, 계열, 양자화, 백엔드만 적는다.

### 데이터 — `data/`

| 경로 | 내용 | git |
| --- | --- | --- |
| `raw/samsung_health/` | Samsung Health 내보내기 원본 | 무시 |
| `interim/` | 정규화 중간 산출물, `coaching_runs/` 코칭 출력 | 무시 |
| `synthetic/diet/` | 합성 SDK 입력·Analysis JSON·LLM 입력 (생성물) | 무시 |
| `db/health.sqlite` | 3계층 Health DB | 무시 |
| `catalog/stimulant_products.json` | 각성 성분 카탈로그 | 커밋 |

원본 내보내기는 수정하지 않는다. 고칠 값이 있으면 `interim/`이나 DB로 옮긴 뒤 고친다.

SDK로 읽은 7일 파일은 `samsung-health-week.json`이다. `data/raw/` 아래 어디에 두어도 되고(예: `data/raw/<내보내기>/json/20261021_1027/`), 분석 스크립트가 `data/raw/` 아래의 `samsung-health-week*.json`을 모두 읽어 uid로 중복을 없앤다. 역시 Git에는 올리지 않는다.

각성 성분 카탈로그는 제품 정보와 식품명 연결을 나눠 둔다.

- 제품: 브랜드·제품명·용량·카페인 mg·출처. `verification.status`가 `verified`인 제품만 함량을 쓴다. 출처 확인이 남은 제품은 `needs_check`다.
- `match_titles`: 사용자가 확인한 삼성 헬스 식품명. 항목 하나는 "이 식품명 기록 1건 = 이 제품 n회 제공량"이다. 여기에 없는 각성 성분 후보는 `unknown`이고, 브랜드가 같은 제품은 `suggested_catalog_ids`로 제안만 한다.
- 새 음료를 마셨다면 제품을 추가하거나, 기존 제품의 `match_titles`에 식품명을 등록한다.

### 가중치 — `models/`

GGUF 등 가중치 파일 전용이다. 커밋하지 않는다. 어떤 파일인지, 해시는 무엇인지는 `config/models/*.yaml`과 평가 run의 `manifest.json`에 적는다.

### 소스 — `src/baymax/`

식단 코칭의 처리 순서는 원본 JSON → Data adapter(`etl/`) → 표준 식사 스키마(`FoodRecord`) → Nutrition Engine(`skills/diet/`) → LLM 코칭(`agent/`) → Grounding(`grounding/`) → 사용자다. 숫자는 모두 엔진이 계산하고, LLM은 엔진이 낸 Analysis JSON만 받는다. 엔진의 세부 규칙은 `docs/decisions/2026-10-28-diet-score-and-sdk-nutrition.md`에 있다.

- `etl/samsung_sdk.py`: SDK JSON → `FoodRecord`. 필드 이름과 단위를 맞추고, 키가 없으면 `None`, 열량이 있는데 탄·단·지가 모두 0이면 미입력으로 본다. `startTime + zoneOffset`으로 현지 날짜를 정하고 uid로 중복을 없앤다 (TC-14).
- `etl/samsung_profile.py`: 내보내기 `user_profile` CSV → `Profile`. 생년월일로 대상군(성인·청소년)을 정한다. 임신 여부는 고려하지 않는다.
- `skills/diet/schema.py`: 표준 식사 스키마 `FoodRecord`, `Profile`, 영양소 목록, kcal/g 상수.
- `skills/diet/period.py`: 분석 기간 (양끝 포함, rolling 7일 기본).
- `skills/diet/stimulant.py`: `extract_stimulant_content`. 카탈로그 정확 일치만 mg를 낸다.
- `skills/diet/analysis.py`: `build_nutrition_analysis`. 일별·끼니별·기간 합계, 총열량 대비 비율, 참조 기준 비교, 카페인 일별 판정 (명세서 11.1 단조성 규칙 + `no_stimulant_items`).
- `skills/diet/score.py`: 식단 점수 0~100. 판정할 수 없는 항목은 0점이 아니라 빼고 다시 나눈다.
- `skills/diet/evidence.py`: LLM이 인용할 수 있는 값 목록. 각 항목의 `path`는 Analysis JSON의 실제 위치다.
- `skills/diet/rules.py`: `evaluate_insight_rules`. Analysis JSON을 읽어 `insights`·`alerts`를 만든다.
- `skills/diet/executor.py`: `weekly_diet_analysis`. tool arguments를 검증하고 위 모듈을 순서대로 실행한다. Agent에 노출되는 Skill은 이것 하나다.
- `db/`: SQLite 스키마와 repository. 아직 없다. 지금은 엔진이 JSON을 직접 읽는다.
- `agent/prompts/`: 모델과 무관한 규칙 요약과 few-shot. 버전마다 파일을 나눈다.
- `agent/coaching.py`: Analysis JSON에서 LLM 컨텍스트(명세서 9.1)와 role/content 메시지를 만든다. 원시 식품 기록은 넣지 않는다.
- `agent/adapters/`: Gemma, Qwen, EXAONE의 템플릿과 출력 형식 차이만 둔다.
- `agent/backends/`: 공통 인터페이스와 실행 엔진. PC 양자화는 `llama_cpp`, PC 비양자화는 `transformers_hf`, S25는 `litert_lm`, 품질 상한은 `api`.
- `agent/parse.py`: 모델 출력에서 JSON 객체를 꺼내 Coaching Draft 키를 확인한다.
- `grounding/validate_evidence.py`: Coaching Draft에서 숫자와 단위(mg·g·kcal·%·점, 영양소의 일수)를 뽑아 같은 영양소·단위의 evidence 값과 비교하고, 일치하는 값이 없는 문장을 지운다. 이것만 한다. 판정 방향·식품과 날짜·끼니의 짝·의료 표현 같은 문장의 뜻은 LLM judge가 본다. 근거 없는 수치 수 / 검사한 수치 수(`number_stats`)가 환각 지표다(`docs/decisions/2026-11-23-grounding-numbers-only.md`).

### 평가 — `eval/`

- `eval_a/`: 도구 선택 평가(질문 → `weekly_diet_analysis` 호출·인자). 앱에 대화 기능을 넣지 않기로 해 보류했고 비어 있다(`docs/decisions/2026-11-29-scope-diet-coaching-only.md`).
- `eval_b/`: 합성 Analysis JSON(`fixtures/`)과 `scenarios.jsonl`로 코칭을 점수화한다.
- `experiments/`: 모델 × 조건 조합. `e01_baseline.yaml`은 few-shot 0인 기준선, `e02_fewshot_ablation.yaml`은 예시 개수만 바꾼다.
- `runs/`: 실험 결과. 디렉터리 이름은 `<YYYYMMDD>_<모델>_<백엔드>_<프롬프트>_<fs수>/` 이다.
  - `manifest.json`: 모델 해시, 설정, git commit
  - `predictions.jsonl`: 원문 출력, 파싱 결과, 지연시간 (gitignore)
  - `scores.json`: 집계 점수 (커밋 가능)
- `reports/leaderboard.md`: `runs/`의 `scores.json`으로 다시 만든다. 순위를 손으로 고치지 않는다.

### 기기 — `device/`

Galaxy S25에서 지연시간, 피크 메모리, 배터리를 재는 스크립트와 결과다. `results/raw/`는 커밋하지 않는다. 노트북에서 삼성 헬스 읽기를 다시 맞출 때 필요한 PC·휴대폰 조건은 `samsung-health-read-requirements.txt`에 있다.

### 테스트 — `tests/`

- `unit/`: 명세서 TC-01~11, 13, 14와 어댑터·카탈로그·점수·Grounding 테스트. 개인 기록 없이 합성 기록만 쓴다. TC-12(FatSecret 장애)는 FatSecret을 쓰지 않아 해당 없다.
- `golden/`: 같은 입력에 대해 기대하는 Analysis JSON. Kotlin으로 옮길 때 이 골든과 출력이 같아야 한다. 아직 비어 있다.
- `golden/coaching/<모델>/`: 상한 모델(GPT-5.5)이 합성 시나리오 100건에 쓴 코칭 출력, Grounding·자동 검사 결과, `judge/` 채점 입출력 (`docs/decisions/2026-11-19-golden-coaching-gpt55-api.md`).
- `<계열>/<run>/` (`gemma/`, `qwen/`, `exaone/`, `kanana/`): 비교 모델의 같은 100건 run(`run_coaching.py` 기록 형식)과 judge 입출력 `judge_<모델 id>/`(예: `judge_gemma4-e4b-q4/`). judge에 들어가는 생성물은 합성 시나리오만이라 `tests/`에 둔다. 실데이터 run은 `data/interim/`에만 둔다. `gemma/judge/`는 원문 출력이 남지 않은 2026-11-13 run의 v1 채점 기록이다.

### 나머지

- `scripts/run_diet_analysis.py`: SDK JSON으로 `weekly_diet_analysis`를 실행하고 결과를 `data/interim/`에 쓴다.
- `scripts/make_synthetic_diet.py`: Eval-B 합성 시나리오를 SDK JSON 형식으로 만들고 같은 엔진으로 Analysis JSON까지 `eval/eval_b/fixtures/`에 쓴다. 기대값은 `eval/eval_b/scenarios.jsonl`, 스키마는 `eval/eval_b/README.md`에 있다.
- `scripts/check_coaching.py`: 코칭 실행 결과에 Eval-B 자동 검사를 적용하고, Grounding 점수(`grounding_score.json`)를 쓴다. 합성 시나리오 100건(`eval/eval_b/drafts`) run에는 `--scenarios eval/eval_b/drafts/scenarios.jsonl`을 준다.
- `scripts/make_judge_cases.py`: run 출력을 LLM judge 입력(`judge_<모델 id>/preamble.md`, `batch_*.md`)으로 묶는다.
- `scripts/make_benchmark.py`: `tests/<계열>/<run>/`의 기록·Grounding 점수·judge 결과(`judge_<모델 id>/judge_<모델 id>.json`)로 `eval/reports/benchmark.md`를 만든다. `tests/gemma_quant/`는 제외한다.
- `scripts/quantize_ladder.py`: BF16 GGUF에서 Q8_0~Q3_K_M 양자화 단계를 만들고(임베딩은 Q6_K 고정) 텐서 형식·평균 비트를 담은 모델 카드를 쓴다.
- `scripts/requant_qat_embeddings.py`: 공식 QAT Q4_0 GGUF에서 임베딩(PLE, token_embd)만 다시 양자화하고, 본체 텐서가 공식 파일과 같은지 확인한 뒤 모델 카드를 쓴다. 별도로 빌드한 `llama-quantize`가 필요하다.
- `scripts/run_coaching.py --constrain json`: JSON 문법 제약 생성. temperature 0에서는 1순위 토큰만 먼저 문법에 대 보는 방식이라 제약 없는 생성과 속도가 비슷하다.
- `scripts/compare_quant.py`: `tests/gemma_quant/`의 양자화 run(e03 양자화 단계, e04 QAT 임베딩 축소)과 `tests/gemma_mobile/`의 QAT Mobile run(e05)으로 `eval/reports/quant_gemma4_e4b.md`를 만든다(수치 환각 건수, Grounding 점수, judge, BF16과 같은 출력, 반복 run 잡음 바닥).
- `scripts/run_coaching.py`: Analysis JSON → 어댑터 → 백엔드 → 파싱 → Grounding을 실행해 `data/interim/coaching_runs/`에 쓴다. 채점은 하지 않는다. `--regrade <run 디렉터리>`는 모델을 다시 돌리지 않고 저장된 출력에 현재 Grounding만 다시 적용한다. `--out <run 디렉터리> --resume`은 중단된 run을 manifest의 입력·설정 그대로 잇고, 출력이 있는 입력은 건너뛴다(재개 기록은 manifest의 `resumed`). `--prompt diet_coaching_v3`는 엔진 판정을 해석 문장으로 넘기는 입력 v3를 쓴다(`docs/decisions/2026-11-29-coaching-input-v3.md`). 기본은 v1이다.
- `notebooks/`: 탐색용. 여기 있는 계산을 제품 경로의 기준으로 쓰지 않고, 확정되면 `src/`와 `config/`로 옮긴다.
- `android/`: 온디바이스 제품 앱은 6주차부터 구현한다. 그 전에 들어 있는 `HealthDiary`는 삼성 샘플을 고친 읽기 시험용이다.

## 식단 분석 실행

Python 3.11 이상이 필요하다.

```bash
python3 -m venv .venv
.venv/bin/pip install pytest pyyaml
.venv/bin/python -m pytest -q
```

SDK JSON을 `data/raw/` 아래에 둔 뒤 기간을 정해 실행한다. `--today`는 미래 기간을 막는 기준일이다.

```bash
.venv/bin/python scripts/run_diet_analysis.py --start 2026-10-21 --end 2026-10-27 --today 2026-10-28
```

결과는 `data/interim/diet_analysis_<시작>_<끝>.json`이다. `--start`를 빼면 `--end`(또는 오늘)로 끝나는 최근 `--days`일(기본 7)을 쓴다. 주요 섹션은 다음과 같다.

| 섹션 | 내용 |
| --- | --- |
| `data_quality` | 기록 있는 날, 기록 없는 날, eligible day(주요 끼니 2개 이상), 미확인 각성 성분 수 |
| `daily_series` | 날짜별 영양소 합계(결측이 있으면 `null`), 총열량 대비 비율, 카페인 판정 |
| `weekly_summary` | eligible day 평균, 참조 기준 비교, 총열량 대비 비율, 나트륨 |
| `meal_distribution` | 끼니별 열량·영양소 합계와 비중 |
| `stimulants` | 카페인 일별 값·판정, 타우린 섭취량, 각성 성분 후보 식품 |
| `diet_score` | 0~100 점수, 항목별 점수, 판정하지 못한 항목과 이유 |
| `evidence`, `insights`, `alerts`, `charts` | LLM 인용 근거, 규칙 결과, UI 차트 데이터 |

## 진행 상황 (2026-10-28)

| 단계 | 상태 |
| --- | --- |
| SDK JSON 어댑터, 표준 식사 스키마(Python) | 완료 |
| Nutrition Engine, 식단 점수, Insight Rules, evidence | 완료. 실데이터 7일로 확인 |
| 각성 성분 카탈로그 | 정리 자료의 제품 등록, 사용자 확인 식품명 3건 |
| LLM 단계 | 프롬프트·컨텍스트·파싱만. 백엔드·어댑터 없음 |
| Grounding | 지어낸 수치만 검사 (2026-11-23). 문장의 뜻은 LLM judge |
| 단위 테스트 | 55개 통과 |

다음 작업:

1. DB 확정: 3계층 Health DB(원본·정규화·Skill 출력) 스키마와 repository.
2. JSON Schema 계약: `config/schemas/`의 `tool_args`, `analysis_v1`, `coaching_draft`를 지금 출력에 맞춰 채운다. 분석 JSON의 `schema_version` 값(`"1.0"`)과 스키마의 `const`(`"analysis_v1"`)도 맞춘다.
3. 골든 테스트: `tests/golden/`에 합성 입력과 기대 Analysis JSON. LLM 튜닝과 Kotlin 이식의 기준이 된다.
4. 평가 시나리오: Eval-B 픽스처와 시나리오 40개. (Eval-A는 2026-11-29에 보류했다.)

열린 항목은 결정 기록의 "열린 항목"에 있다. 단백질·탄수화물 기준의 원문 대조, SDK 미량영양소 단위, 식품 영양값 수동 지정 방식, CSV 내보내기 어댑터가 남아 있다.

## 코칭 초안 생성 (LLM)

```bash
.venv/bin/pip install -e ".[llm]"          # llama-cpp-python. 이 명령만으로는 CPU 빌드
.venv/bin/python scripts/make_synthetic_diet.py
.venv/bin/python scripts/run_coaching.py --model gemma4-e4b-q4            # 합성 시나리오 전부
.venv/bin/python scripts/run_coaching.py --inputs data/interim/diet_analysis_<시작>_<끝>.json
```

GPU로 돌리려면 CUDA 컴파일러가 있는 상태에서 llama-cpp-python을 다시 빌드한다. 시스템 툴킷이 없으면 conda로 사용자 영역에 설치한다. RTX PRO 6000(Blackwell, sm_120)은 CUDA 12.8 이상이 필요하다.

```bash
conda create -y -n baymax-cuda -c nvidia/label/cuda-12.8.1 cuda-nvcc cuda-cudart-dev libcublas-dev cuda-version=12.8
E=$HOME/miniconda3/envs/baymax-cuda
PATH=$E/bin:$PATH CUDACXX=$E/bin/nvcc CUDAToolkit_ROOT=$E \
CMAKE_ARGS="-DGGML_CUDA=on -DCMAKE_CUDA_ARCHITECTURES=120 -DCMAKE_BUILD_RPATH=$E/lib -DCMAKE_INSTALL_RPATH=$E/lib" \
  .venv/bin/pip install --no-deps --force-reinstall --no-cache-dir "llama-cpp-python==0.3.36"
CUDA_VISIBLE_DEVICES=6 .venv/bin/python scripts/run_coaching.py --n-gpu-layers -1
```

rpath를 conda 환경의 `lib/`로 잡으므로 실행할 때 `LD_LIBRARY_PATH`는 필요 없다. 같은 temperature 0이라도 CPU와 GPU 출력은 토큰 단위로 다를 수 있다.

가중치는 모델 카드(`config/models/gemma4-e4b-q4.yaml`)의 `weights.source`에서 받아 `weights.path`에 두고, `sha256`이 같은지 확인한다. `--constrain json`은 llama.cpp 문법으로 JSON만 생성하게 한다. 결과 디렉터리의 `summary.md`에 시나리오별 최종본, 근거 없는 수치 / 검사한 수치, Grounding이 지운 문장이 정리된다.

## 삼성 헬스에서 최근 7일 수면·식단 읽기

삼성 헬스 데이터 SDK는 휴대폰 안의 앱이 삼성 헬스 저장소를 읽는 라이브러리다. PC에 USB로 연결되었다고 해서 PC가 헬스 DB를 직접 조회하지는 못한다. DataViewer(`1.1.0/tool/DataViewer_1.1.0.apk`)와 Health Diary의 원래 화면은 기록을 휴대폰에 보여 주기만 한다. PC 파일로 남기는 경로는 `HealthDiary`에 추가한 `ExportWeekActivity`다.

노트북에서 같은 순서를 밟을 때의 설치 목록과 명령은 `device/samsung-health-read-requirements.txt`에 모아 두었다. 아래는 그 절차가 하는 일이다.

1. 휴대폰에서 USB 디버깅을 켜고, PC의 RSA 키를 허용한다. `adb devices`에 일련번호와 `device`가 보여야 한다. `unauthorized`이면 아직 허용 전이다.
2. 삼성 헬스 6.30.2 이상에서 개발자 모드를 연다. 설정 > 삼성 헬스 정보에서 버전 줄을 10번 이상 누르면 Developer mode (Samsung Health Data SDK)가 생긴다. 읽기 시험에는 Developer mode for Data Read를 켠다.
3. PC에는 JDK 17, Android SDK 34(platform `android-34`, build-tools `34.0.0`), platform-tools의 `adb`가 필요하다. `JAVA_HOME`은 JDK 17을 가리켜야 한다. SDK 경로는 `HealthDiary/local.properties`의 `sdk.dir`에만 적고 커밋하지 않는다. Windows용 `adb`를 받아 둔 `device/platform-tools/`도 커밋하지 않는다.
4. `android/samsung-health-data-sdk-1.1.0/HealthDiary`에서 `gradlew.bat assembleDebug`로 디버그 APK를 만든다. 결과 파일 이름은 `Health Diary-Debug1.1.0.apk`다.
5. `adb install -r`로 설치하고 `ExportWeekActivity`를 실행한다. 패키지 이름은 `com.samsung.android.health.sdk.sample.healthdiary`다. 수면과 식단 읽기 동의는 이 패키지에 대해 따로 받는다. DataViewer에서 이미 허용했어도 이 앱에는 다시 뜰 수 있다.
6. 액티비티는 실행 시각 기준 최근 7일(`now.minusDays(7)`부터 `now`까지)을 읽는다. 수면은 `DataTypes.SLEEP`, 식단은 `DataTypes.NUTRITION`이다. 수면 기록에는 세션과 수면 단계를 포함하고, 식단 기록에는 끼니, 음식명, 칼로리, 영양소, 출처 앱·기기를 포함한다.
7. 앱은 결과를 자신의 내부 저장소 `files/samsung-health-week.json`에 쓴다. 디버그 빌드라 `adb exec-out run-as <패키지> cat files/samsung-health-week.json`으로 PC의 `data/raw/samsung-health-week.json`에 저장한다. `files/status.txt`가 `OK sleep=<건수> nutrition=<건수>`이면 읽기가 끝난 것이다. `NO_PERMISSION`이면 휴대폰에서 동의가 끝나지 않은 것이다.

이 PC에서 한 시험 읽기의 구간은 2026-10-19 13:29부터 2026-10-26 13:29까지였고, 수면 7건, 식단 37건이었다. 그 JSON은 `data/raw/`에만 둔다.

## 로컬에서 무시되는 것

`.gitignore`는 `data/*`를 무시하고 `data/catalog/`만 다시 포함한다. 루트의 `/models/`(`config/models/`는 커밋한다), `.venv/`, `eval/runs/*/predictions.jsonl`, `device/results/raw/`, `device/platform-tools/`도 무시한다. `*.sqlite`, `*.gguf`는 경로가 바뀌어도 커밋되지 않는다. Android의 `.gradle/`과 `local.properties`도 커밋하지 않는다.
