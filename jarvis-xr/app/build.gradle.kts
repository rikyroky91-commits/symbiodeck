// Jarvis XR per Meta Quest: app nativa (Meta Spatial SDK). GPL-3.0 (contiene il motore di Moonlight).
plugins {
  id("com.android.application")
  id("org.jetbrains.kotlin.android")
  id("org.jetbrains.kotlin.plugin.compose")
}

val spatial = "0.15.0"

android {
  androidResources { noCompress += "tflite" }
  namespace = "it.rikyr.jarvisxr"
  compileSdk = 34

  defaultConfig {
    applicationId = "it.rikyr.jarvisxr.nativo"
    minSdk = 34
    targetSdk = 34 // Horizon OS è Android 14
    versionCode = 1
    versionName = "0.1.0"
  }

  packaging {
    resources.excludes += listOf("META-INF/LICENSE", "META-INF/LICENSE.md", "META-INF/NOTICE.md", "META-INF/versions/9/OSGI-INF/MANIFEST.MF")

  }
  lint {
    baseline = file("lint-baseline.xml")
    abortOnError = false
    checkReleaseBuilds = false
  }
  buildFeatures {
    compose = true
    buildConfig = true
  }
  compileOptions {
    sourceCompatibility = JavaVersion.VERSION_17
    targetCompatibility = JavaVersion.VERSION_17
  }
  kotlinOptions { jvmTarget = "17" }
}

dependencies {
  implementation("androidx.core:core-ktx:1.13.1")
  implementation("androidx.activity:activity-compose:1.9.2")
  implementation(platform("androidx.compose:compose-bom:2024.09.03"))
  implementation("androidx.compose.ui:ui")
  implementation("androidx.compose.ui:ui-graphics")
  implementation("androidx.compose.material3:material3")

  implementation(project(":moonlight"))
  implementation("com.squareup.okhttp3:okhttp:4.12.0")
  // la profondità per il 2D → 3D, come Moonlight XR (modello ZipDepth in assets)
  implementation("com.google.ai.edge.litert:litert:1.4.2")
  implementation("com.google.ai.edge.litert:litert-gpu:1.4.2")

  implementation("com.meta.spatial:meta-spatial-sdk:$spatial")
  implementation("com.meta.spatial:meta-spatial-sdk-toolkit:$spatial")
  implementation("com.meta.spatial:meta-spatial-sdk-vr:$spatial")
  implementation("com.meta.spatial:meta-spatial-sdk-compose:$spatial")
  implementation("com.meta.spatial:meta-spatial-sdk-isdk:$spatial")

  // prove della logica pura sul PC (./gradlew :app:testDebugUnitTest): PuntatoreMano, ...
  testImplementation("junit:junit:4.13.2")
}
