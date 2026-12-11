# 시연 앱 QA: 에뮬레이터에서 서비스 흐름 전체를 보고 화면을 고친다

날짜: 2026-11-30
상태: 채택 (시연 앱 범위. `2026-11-29-s25-demo-app.md`의 예외 안에서)

## 배경

- Samsung Health 식단 → 분석 엔진 → LLM → 검증 엔진 → 사용자 화면까지를 앱에서 직접 보며, Windows PC의 에뮬레이터로 화면을 실시간으로 고치고 QA한다.
- 에뮬레이터에는 Samsung Health가 없고, x86_64 에뮬레이터 CPU로 E4B(3.66 GB)를 돌리면 코칭 한 번에 몇 분 이상 걸린다. 화면 QA에 맞지 않는다.
- 커밋된 시연 앱은 빌드되지 않았다(서버에서 JDK 17 + Android SDK로 확인). LiteRT-LM 0.20.0 클래스 파일이 Java 25(major 69)라 AGP 8.7.3의 D8이 읽지 못했고, `Message.finishReason`이 0.20.0 API에 없었다.

## 결정

1. **LLM 단계를 세 방식 중에서 고른다** (`CoachLlm.kt`).
   - 기기: LiteRT-LM(지금까지와 같음). 시연·실데이터 경로.
   - 개발 서버: `scripts/serve_coaching_llm.py`가 GPU 서버에서 PC 평가와 같은 모델·어댑터·greedy로 생성해 원문만 돌려준다. 앱이 만든 프롬프트를 보내면 PC run과 바이트 단위로 같은 출력이 나온다(trend_048로 확인). 서버는 127.0.0.1에만 열고, 요청·응답을 디스크에 남기지 않는다.
   - 재생: PC run에서 저장한 출력(`assets/replay/<id>.json`, `scripts/export_replay.py`). 즉시 끝나며 분석·검증 단계는 실제로 돈다.
   - 분석 엔진·검증 엔진은 어느 방식이든 앱 안의 Python(Chaquopy)이 한다.
2. **실데이터는 기기 LLM으로만** 코칭한다. 개발 서버·재생은 시연(합성) 시나리오에서만 켠다(앱이 막는다). 외부 전송 범위는 `2026-11-10-llm-judge-web-gpt-synthetic-only.md`와 같은 합성 시나리오뿐이다.
3. **화면을 Compose로 바꾼다.** 탭 두 개:
   - 사용자 화면: 지난주 대비(엔진 값), 이번 주 코칭(summary·관찰), 이번 주에 해 볼 것(추천), 근거 검사 한 줄.
   - 파이프라인: ① 데이터 취합 ② 분석 엔진 ③ LLM 생성 ④ 검증 엔진 ⑤ 사용자 화면의 단계별 상태·시간·요약과 중간 산출물(insight, 주간 비교 highlight, 추천 재료, 지난주와 달라진 식품, 코칭 입력·시스템 프롬프트, 모델 원문, 삭제된 문장).
   - Compose Preview와 Live Edit로 에뮬레이터에서 화면을 바로 고친다.
4. **빌드**: AGP 8.13.2, Gradle 8.13, Kotlin 2.1.0 + Compose 컴파일러 플러그인, Compose BOM 2024.12.01. ABI는 arm64-v8a(S25)와 x86_64(에뮬레이터). 테마는 AppCompat 대신 플랫폼 Material NoActionBar.
5. 시연 시나리오는 8개(trend_032, 002, 009, 012, 029, 037, 036, 048)이고 재생 출력은 `diet_coaching_v3_act` run에서 가져왔다. trend_036은 Grounding이 문장 2개를 지우는 사례라 검증 단계 QA에 쓴다.
6. 서버(Linux)에 JDK 17과 Android SDK를 `~/tools`에 두고 `assembleDebug`로 컴파일을 먼저 확인한다. 서버에는 KVM 권한이 없어 에뮬레이터는 Windows PC에서만 돈다.

## 한계

- 개발 서버·재생의 출력은 PC 모델(transformers, float32)의 출력이다. 기기(.litertlm)와 같지 않다. 기기 품질·지연은 S25에서 기기 모드로 따로 본다.
- 재생 출력은 그 run의 프롬프트로 만든 것이다. 프롬프트를 바꾸면 재생 출력과 앱이 만든 프롬프트가 달라진다(재생 파일에 `prompt_sha256`을 남긴다). 프롬프트 변경을 볼 때는 개발 서버를 쓴다.
- 개발 서버 생성은 한 번에 약 40~150초(float32 transformers)다.
