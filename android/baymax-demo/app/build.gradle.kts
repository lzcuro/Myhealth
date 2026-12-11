// docs/decisions/2026-11-29-s25-demo-app.md
// - Python 파이프라인(저장소의 src/baymax)을 Chaquopy로 그대로 넣는다. 설정(config/, data/catalog/)은 assets로 넣는다.
// - LLM은 LiteRT-LM(.litertlm). 모델 파일은 APK에 넣지 않고 adb push로 앱 저장소에 둔다.
plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
    // Samsung Health Data SDK(로컬 AAR이라 의존성이 따라오지 않는다)가 kotlinx.parcelize.Parceler를 쓴다. 없으면 실데이터 읽기에서 NoClassDefFoundError
    id("org.jetbrains.kotlin.plugin.parcelize")
    id("com.chaquo.python")
}

val repoRoot: File = rootProject.projectDir.resolve("../..").canonicalFile

// 식약처 식품안전나라 Open API 인증키(메뉴 추천 검색). local.properties의 foodsafety.apiKey에만 둔다(커밋하지 않음).
// 없으면 공개 시험 키 "sample"(요청당 최대 5~20건)로 동작한다. docs/decisions/2026-12-08-menu-recommendation-search.md
fun localProp(name: String): String? = rootProject.file("local.properties").takeIf { it.isFile }
    ?.readLines()?.firstOrNull { it.startsWith("$name=") }?.substringAfter("=")?.trim()?.takeIf { it.isNotEmpty() }
val foodApiKey: String = localProp("foodsafety.apiKey") ?: "sample"
// 카카오 로컬 API REST 키(주변 음식점 검색). local.properties의 kakao.restApiKey에만 둔다. 없으면 빈 값 → 매장 검색을 건너뛴다.
// APK 안에 들어가므로 배포 전에는 카카오 앱 설정의 플랫폼 제한이나 서버 프록시로 옮긴다.
val kakaoRestKey: String = localProp("kakao.restApiKey") ?: ""

android {
    namespace = "com.baymax.demo"
    compileSdk = 35

    defaultConfig {
        applicationId = "com.baymax.demo"
        minSdk = 29
        targetSdk = 34
        versionCode = 1
        versionName = "0.1.0-demo"
        buildConfigField("String", "FOOD_API_KEY", "\"$foodApiKey\"")
        buildConfigField("String", "KAKAO_REST_KEY", "\"$kakaoRestKey\"")
        ndk {
            // S25(arm64) + Windows PC 에뮬레이터(x86_64). LiteRT-LM·Chaquopy 모두 두 ABI를 낸다
            abiFilters += listOf("arm64-v8a", "x86_64")
        }
    }

    buildTypes {
        debug { isDebuggable = true }
        release {
            isMinifyEnabled = false
            signingConfig = signingConfigs.getByName("debug")  // 시연용. 배포 서명이 아니다
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions {
        jvmTarget = "17"
        // LiteRT-LM AAR이 더 새 Kotlin으로 빌드됐을 때 메타데이터 버전 오류를 피한다
        freeCompilerArgs += listOf("-Xskip-metadata-version-check")
    }

    buildFeatures {
        compose = true
        buildConfig = true
    }

    // 같은 코드에서 두 앱을 낸다 (docs/decisions/2026-11-30-user-app-flavor.md).
    //  - user: 사용자 화면만. Samsung Health 기록 달력 → 주 고르기 → 코칭. 기기 LLM(CPU)만 쓴다.
    //  - admin: 지금까지의 시연·QA 앱(설정, LLM 방식, 파이프라인 탭, 일괄 실행).
    // applicationId가 같아 둘 중 하나만 설치된다. 그래서 adb로 넣은 모델 파일(앱 외부 저장소)을 그대로 쓴다.
    flavorDimensions += "mode"
    productFlavors {
        create("user") {
            dimension = "mode"
            buildConfigField("boolean", "ADMIN", "false")
            manifestPlaceholders["appLabel"] = "Baymax 식단 코칭"
        }
        create("admin") {
            dimension = "mode"
            buildConfigField("boolean", "ADMIN", "true")
            manifestPlaceholders["appLabel"] = "Baymax 관리자"
        }
    }

    sourceSets {
        getByName("main") {
            assets.srcDir(layout.buildDirectory.dir("generated/baymaxAssets"))
        }
    }

    packaging {
        jniLibs { useLegacyPackaging = true }
    }
}

chaquopy {
    defaultConfig {
        version = "3.12"
        // 저장소 src/baymax의 prompts/*.md, *.yaml을 파일로 읽으므로 풀어 둔다
        extractPackages("baymax")
        // pip을 쓰지 않고(PyYAML은 순수 Python 소스를 app/src/main/python/yaml에 넣었다) .pyc도 만들지 않아
        // 빌드 PC에 Python이 없어도 된다
        pyc {
            src = false
        }
    }
    sourceSets {
        getByName("main") {
            srcDir(repoRoot.resolve("src"))
        }
    }
}

// config/, data/catalog/를 assets로 복사한다. 원본은 읽기만 한다.
// 시연용 3주 합성 시나리오 5개는 app/src/main/assets/demo/에 들어 있다
// (eval/eval_b/trend/scenarios/<id>/sdk_3weeks.json 사본. 그 디렉터리는 생성물이라 git에 올리지 않는다).
val copyBaymaxAssets by tasks.registering(Sync::class) {
    into(layout.buildDirectory.dir("generated/baymaxAssets"))
    from(repoRoot.resolve("config")) {
        into("baymax_root/config")
        exclude("models/**")
    }
    from(repoRoot.resolve("data/catalog")) {
        into("baymax_root/data/catalog")
    }
}
tasks.named("preBuild") { dependsOn(copyBaymaxAssets) }

dependencies {
    implementation(files(repoRoot.resolve("android/samsung-health-data-sdk-1.1.0/HealthDiary/app/libs/samsung-health-data-1.1.0.aar")))
    implementation("com.google.ai.edge.litertlm:litertlm-android:0.20.0")
    implementation(platform("androidx.compose:compose-bom:2024.12.01"))
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.ui:ui-tooling-preview")
    debugImplementation("androidx.compose.ui:ui-tooling")
    implementation("androidx.activity:activity-compose:1.9.3")
    implementation("androidx.lifecycle:lifecycle-viewmodel-ktx:2.8.7")
    implementation("androidx.core:core-ktx:1.13.1")
    implementation("androidx.activity:activity-ktx:1.9.3")
    implementation("androidx.lifecycle:lifecycle-runtime-ktx:2.8.7")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.9.0")
    implementation("com.google.code.gson:gson:2.11.0")
    // 수분 알림 점검(30분 주기). 2.10은 compileSdk 35 이상을 요구해 2.9.1에 둔다
    implementation("androidx.work:work-runtime-ktx:2.9.1")
}
