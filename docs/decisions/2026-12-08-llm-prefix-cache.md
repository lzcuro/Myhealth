# 기기 LLM: 시스템 프롬프트를 미리 처리해 두고 복제해 쓴다 (접두 캐시), 생성마다 토큰 수·속도를 남긴다

날짜: 2026-12-08
상태: 구현(user·admin 빌드 확인). 기기 측정 전. `2026-11-30-device-inference-speed.md`의 엔진 옵션(GPU + FLOAT32 + 추측 디코딩)과 `2026-12-01-gpu-kv-ladder.md`의 KV 단계는 그대로다.

## 배경

- S25 GPU 기본값에서 코칭 한 번(trend_032)은 생성 전체 58초, 그중 첫 글자까지(입력 처리) 18초다. CPU는 첫 글자까지 40~47초다.
- 입력 약 4,500토큰 가운데 코칭 시스템 프롬프트(`diet_coaching_v3_act.md`)가 1,873토큰이다(Gemma 4 토크나이저). 이 부분은 사용자·주와 관계없이 늘 같다.
- 지금은 생성마다 새 대화를 만들어(`LlmEngine.generateLocked` → `createConversation`) 시스템 프롬프트부터 다시 처리한다. 재생성(`2026-11-30-coaching-retry-with-feedback.md`)도 원래 입력 전체를 다시 처리한다(trend_012: 52.5초 + 57.8초).
- LiteRT-LM 0.20.0에 있는 것(소스 `v0.20.0` 태그에서 확인):
  - `ConversationConfig.prefillPrefaceOnInit`: 대화를 만들 때 시스템 프롬프트(preface)를 바로 처리한다.
  - `Conversation.clone()`: 기록·KV 상태를 공유하는 새 대화. advanced 엔진(`EngineFactory::CreateDefault`)에서 복제본은 같은 processed context를 공유하고 KV를 복사하지 않는다(`runtime/framework/resource_management/resource_manager.cc` `CloneContextHandler`).
  - 복제본이 새 입력을 처리할 때 이전에 처리한 토큰과 앞부분이 같으면 그만큼 건너뛴다(`RemoveMatchingTokens`).
  - `ExperimentalFlags.enableBenchmark` + `Conversation.getBenchmarkInfo()`: 마지막 입력·출력 토큰 수와 tok/s, 첫 토큰 시간.
  - KV 캐시 정밀도 옵션은 없다(서버 쪽 KV 압축 사례는 적용할 수 없다).

## 결정

1. **접두 캐시(`LlmEngine.Options.prefix`, 기본 켬)**
   - 시스템 프롬프트만 처리한 대화(base)를 하나 둔다. 생성은 `base.clone()`으로 하고 끝나면 복제본만 닫는다.
   - base는 (시스템 프롬프트, 출력 한도) 하나에 하나만 둔다. 다른 시스템 프롬프트(상담, 메뉴)가 오면 이전 base를 닫고 새로 만든다. 여러 base를 동시에 두면 전환 때마다 엔진이 문맥을 따로 저장해 메모리를 더 쓰기 때문이다.
   - 복제가 실패하면 base를 닫고 이전 방식(새 대화)으로 생성한다. 실행 기록에 `prefix_cache_error`가 남는다.
2. **미리 처리 시점**: 사용자 앱이 모델을 미리 올린 직후(`warmUpDeviceModel`), 관리자 앱의 "기기 모델 올리기", bench 실행 전. 시스템 프롬프트는 Python이 준다(`baymax_bridge.coaching_system()`, `prepare()`의 `system`과 같은 문자열. `tests/unit/test_bridge_prefix_cache.py`). 미리 처리 중에 코칭을 누르면 기다렸다가(최대 60초) 이어서 생성한다.
3. **재생성**: 재생성 입력은 원래 입력으로 시작하므로(`retry_user`), 복제본이 원래 입력 부분을 다시 처리하지 않고 피드백만 처리한다. 코드 변경 없이 1의 결과로 따라온다.
4. **기록**: 실행 기록(`files/runs/*.json`)의 `llm_stats`와 `attempts[].llm_stats`에 `prefill_tokens`, `prefill_tps`, `decode_tokens`, `decode_tps`, `ttft_s`, `kv_tokens`, `cached_prefix_tokens`, `base_prefilled_now`를 남긴다. 접두 캐시가 먹으면 `prefill_tokens`가 user 부분(약 2,600)만큼으로 줄어야 한다. 최상위 `warm_prefill_s`는 마지막 미리 처리 시간이다.
5. **비교 측정**: 관리자 앱 bench에 `--ez prefix false`(이전 방식)와 `--ei repeat N`(같은 시나리오를 연달아. 두 번째부터는 입력 전체가 앞과 같아 재생성의 최대 이득을 본다)을 더했다. 추측 디코딩 `ADAPTIVE`는 기존 `--es spec adaptive`로 잰다.

## 측정 방법 (기기, 관리자 앱)

```sh
A=com.baymax.demo/.MainActivity
# 1) 이전 방식
adb shell am start -S -n $A --ez bench true --ez gpu true --es act f32 --es spec on --ez prefix false
# 2) 접두 캐시 (연달아 2번: 2번째가 재생성 상황)
adb shell am start -S -n $A --ez bench true --ez gpu true --es act f32 --es spec on --ei repeat 2
# 3) 추측 디코딩 adaptive
adb shell am start -S -n $A --ez bench true --ez gpu true --es act f32 --es spec adaptive
```

볼 것: `llm_stats.prefill_tokens`, `ttft_s`, `generate_s`, 출력이 1)과 같은지, 파싱·Grounding, Logcat `LlmEngine`의 여유 RAM.

## PC 확인 (2026-12-08, transformers FP32 텍스트 전용, Gemma 4 E4B 원본, GPU 0, greedy, 최대 1,536토큰)

시스템 턴만 렌더링한 토큰이 전체 입력 토큰의 앞부분과 같은지, 시스템 KV를 먼저 만들고 이어 생성해도 출력이 같은지 봤다. 입력은 앱과 같은 `baymax_bridge.prepare()`(시연 시나리오, 기준일 2026-10-27, M/30/70kg)다.

| 시나리오 | 입력 토큰 | 시스템 토큰 | 시스템이 입력의 토큰 접두인가 | 출력 토큰 (전체 / 접두 캐시) | 출력 같음 | 파싱·Grounding |
| --- | --- | --- | --- | --- | --- | --- |
| trend_032 | 3,687 | 1,878 | 예 | 765 / 765 | 글자 단위로 같음 | 둘 다 통과, passed |
| trend_036 | 4,393 | 1,878 | 예 | 916 / 916 | 같음 | 둘 다 통과, passed |
| trend_012 | 3,939 | 1,878 | 예 | 817 / 817 | 같음 | 둘 다 통과, passed |

- 시스템 프롬프트가 입력의 43~51%다. 이 부분은 기기에서 코칭할 때마다 다시 처리할 필요가 없다.
- PC 시간은 서버 GPU라 기기 이득을 나타내지 않는다. 기기 시간은 위 측정 방법으로 잰다.
- 스크립트는 남기지 않았다(일회 확인). 같은 확인을 하려면 `prepare()` 출력으로 시스템 턴 KV를 만든 뒤 `generate(past_key_values=...)`와 전체 생성을 비교한다.

## 위험

- 복제·접두 일치는 엔진 내부 동작이다. 기기 GPU 백엔드에서 복제가 실제로 KV를 공유하는지는 측정 전이다. 여유 RAM이 줄면 `MIN_AVAIL_AFTER_LOAD_MB` 판단과 함께 다시 본다.
- 입력을 나눠 처리하면 GPU 부동소수 연산 순서가 달라 출력이 글자 단위로 달라질 수 있다(greedy라도). 품질 판단은 파싱·Grounding과 기존 시연 8건 비교로 한다.
- base가 하나라 상담·메뉴를 쓰고 돌아오면 코칭 시스템 프롬프트를 다시 처리한다(이전과 같은 시간).
