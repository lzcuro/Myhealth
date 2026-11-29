# 온디바이스 주 후보를 Gemma 4 E4B QAT Mobile (Text-only)로 둔다

날짜: 2026-11-29

## 배경

e05(`eval/experiments/e05_gemma4_qat_mobile.yaml`)에서 Google 공식 QAT Mobile 체크포인트를 언어 모델만 읽어 합성 시나리오 100건을 돌리고 judge_prompt_v2로 채점했다. 비교 대상은 같은 계열의 공식 QAT Q4_0 GGUF(제약 없는 run)다. 표는 `eval/reports/quant_gemma4_e4b.md`의 "QAT Mobile" 절에 있다.

| 조건 | 텍스트 가중치 | 수치 환각 | 파싱 | judge 평균 | ≤5 | ≥8 | 같은 계열 GGUF 대비 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| GPT-5.5 (참고) | API | 0 | 100 | 8.87 | 1% | 90% | |
| E4B BF16 | 15.05 GB | 0 | 100 | 7.28 | 10% | 51% | |
| E4B QAT GGUF | 5.15 GB | 0 | 100 | 6.67 | 16% | 26% | |
| **E4B Mobile** | **3.18 GB** | **0** | 100 | **7.04** | 17% | 46% | +0.37, 40/36/24, p=0.06 |
| E2B QAT GGUF | 3.35 GB | 1 | 100 | 5.99 | 36% | 10% | |
| E2B Mobile | 2.12 GB | 2 | 100 | 5.66 | 33% | 0% | −0.33, 25/29/46, p=0.017 |

양자화 방식(체크포인트 config와 텐서, transformers `gemma_quant.py`에서 확인):

- E4B Mobile: attention·MLP int4(대칭, 출력 채널당 scale), PLE·token 임베딩·lm_head int2(lm_head는 임베딩과 따로 둔다), per_layer gate/projection int8, 모든 선형층 입출력 활성값 int8 정적 scale(SRQ), KV 캐시 int8 scale.
- E2B Mobile은 여기에 15층 이후 MLP까지 int2이고 PLE는 int4다.
- QAT GGUF는 본체만 QAT Q4_0(32개 묶음 scale)이고 임베딩은 Q6_K 사후 양자화, 출력층은 token 임베딩과 공유한다. 크기 차이는 거의 PLE(2.31 GB → 0.75 GB)에서 나온다.
- 기술 보고서(arXiv 2607.02770 §2.5)는 "per-channel low bitwidth weight (mix of int2 and int4) and activation quantization (int8)", 출시 블로그는 2비트를 토큰 생성 쪽에 쓰고 활성값 설정을 "pre-calculate … during training"한다고만 적었다. QAT step 수, 데이터, 증류 여부, lm_head를 분리한 이유는 공개 자료에 없다.

## 결정

1. 온디바이스 주 후보를 `gemma4-e4b-mobile-text`로 둔다. 공식 QAT GGUF보다 텍스트 가중치가 40% 작고, 수치 환각·파싱 실패가 0으로 같으며, judge는 같거나 높다. "GGUF보다 품질이 높다"는 p=0.06이라 단정하지 않고 "QAT GGUF 이상, BF16에 근접"으로 적는다.
2. `gemma4-e2b-mobile-text`는 후보에서 뺀다. 같은 계열 GGUF보다 judge가 유의하게 낮고(p=0.017), 8점 이상이 한 건도 없으며, E2B Mobile에만 나온 오류가 있다(판정 방향을 뒤집음 R-010·R-090, 입력에 없는 식품 R-054, 없는 기록 부족 R-039, 식단 점수 "1점" 수치 환각 2건).
3. e04(GGUF 임베딩만 낮춰 3GB대로 만드는 경로)는 재개하지 않는다. 같은 목표를 학습된 2비트 임베딩으로 이미 달성한 체크포인트가 있다. 기기 백엔드가 LiteRT-LM이 아니라 llama.cpp로 바뀌면 다시 본다.

## 남은 확인 (주 후보를 확정하기 전에)

- LiteRT-LM 번들(`.litertlm`)이 이 safetensors와 같은 가중치이고 같은 출력을 내는지. PC 실행은 KV 캐시를 float32로 두었고 기기는 int8로 돌 것이다.
- 채점 세션 차이: 모델마다 다른 세션에서 채점했다. QAT GGUF와 Mobile 출력을 한 세션에서 섞어 다시 채점하면 1번의 "같거나 높다"를 확인할 수 있다.
- S25 지연·메모리 실측.

## 같이 드러난 문제 (모델과 무관)

- E4B Mobile의 5점 17건 중 8건은 두 유형이다. 식단 점수가 없는 주에 "점수는 앱 산식에 따라 산정되었으며"라고 쓴 것(5건, QAT GGUF도 5건), 카페인 음료 기록이 없어 판정하지 않은 주에 "기준을 넘지 않았다"고 쓴 것(3건). 둘 다 analysis JSON에 답(점수 null, 카페인 미판정)이 있어 프롬프트나 Grounding 규칙으로 막을 수 있다.
- Grounding이 summary의 유일한 문장을 지우면 빈 summary가 그대로 나간다(E2B Mobile R-097). 지운 뒤 summary가 비었을 때의 처리를 정해야 한다.
- 반대 방향 조언이 E4B Mobile에서 2건 나왔다(R-063 "염도가 높은 메뉴를 선택", R-064). 수치 검사로는 잡히지 않고 judge만 잡았다.
