// Baymax S25 시연 앱. docs/decisions/2026-11-29-s25-demo-app.md
plugins {
    id("com.android.application") version "8.13.2" apply false  // LiteRT-LM 0.20.0은 Java 25 클래스 파일이라 D8이 그걸 읽는 AGP가 필요
    id("org.jetbrains.kotlin.android") version "2.1.0" apply false
    id("org.jetbrains.kotlin.plugin.compose") version "2.1.0" apply false
    id("org.jetbrains.kotlin.plugin.parcelize") version "2.1.0" apply false
    id("com.chaquo.python") version "17.2.0" apply false
}
