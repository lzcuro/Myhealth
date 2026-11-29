# Gemma 4 Mobile은 Text-only run만 남긴다

날짜: 2026-11-28

## 배경

`2026-11-28-gemma4-qat-mobile-eval.md`에서 E2B·E4B마다 Mobile(전체)과 Mobile (Text-only) run을 같이 돌렸다. 네 run은 모두 14:52~53에 함께 멈췄다(E2B 37/42건, E4B 16/28건).

두 run이 모두 끝낸 사례에서 출력 원문이 E2B 37/37, E4B 16/16 같았다. 결정 문서의 logit 일치 확인이 100건 생성에서도 그대로 나온 것이다.

## 결정

1. Mobile(전체) run 두 개(`tests/gemma_mobile/20261128_gemma4-{e2b,e4b}-mobile_transformers_hf_*`)와 그 로그를 지운다. 텍스트 출력에서는 Text-only와 같은 모델이므로 비교 대상은 Text-only run 하나로 둔다. 모델 카드 `gemma4-{e2b,e4b}-mobile`은 전체 모델을 읽는 경로를 기록하므로 남긴다.
2. Text-only run 두 개는 `scripts/run_coaching.py --resume`으로 같은 디렉터리에서 잇는다(CUDA 1). 이미 출력이 있는 사례는 건너뛰고, 재개 시각·백엔드는 manifest의 `resumed`에 남긴다.

## 알려진 한계

- transformers 백엔드는 호출 사이에 KV 캐시를 재사용하지 않으므로 중단 뒤 이어 돌려도 사례별 출력은 처음부터 돈 것과 같아야 한다. 이것은 따로 확인하지 않았다.
- 재개 run은 GPU가 다르고(처음 run과 다른 카드) 다른 run과 같이 돌아 지연은 비교에 쓰지 않는다.
