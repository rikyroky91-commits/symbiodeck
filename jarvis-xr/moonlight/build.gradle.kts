// Motore di streaming di Moonlight (moonlight-android, GPL-3.0): connessione ad Apollo/Sunshine, abbinamento,
// decodifica video MediaCodec e audio. Nomi dei package originali (com.limelight): il ponte JNI li usa.
plugins { id("com.android.library") }

android {
  namespace = "com.limelight"
  compileSdk = 34
  ndkVersion = "28.2.13676358"

  defaultConfig {
    minSdk = 34
    ndk { abiFilters += "arm64-v8a" } // Quest 3
    externalNativeBuild { ndkBuild { arguments += listOf("APP_PLATFORM=android-34") } }
  }
  externalNativeBuild { ndkBuild { path = file("src/main/jni/Android.mk") } }
  buildFeatures { buildConfig = true }
  compileOptions {
    sourceCompatibility = JavaVersion.VERSION_17
    targetCompatibility = JavaVersion.VERSION_17
  }
  lint { abortOnError = false }
}

dependencies {
  implementation("org.jmdns:jmdns:3.6.3")
  implementation("org.jcodec:jcodec:0.2.5")
  implementation("com.squareup.okhttp3:okhttp:4.12.0")
  implementation("org.bouncycastle:bcprov-jdk18on:1.85.2")
  implementation("org.bouncycastle:bcpkix-jdk18on:1.85")
}
