import java.util.Properties

plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.android)
    alias(libs.plugins.kotlin.compose)
    alias(libs.plugins.kotlin.serialization)
    alias(libs.plugins.detekt)
}

// Release signing: `keystore.properties` (never in Git; see keystore.properties.example) makes `assemble*Release` produce a signed
// APK. Without it the release APK is built unsigned, and Android Studio's «Generate Signed Bundle / APK» still works.
val keystoreProperties = Properties().apply {
    rootProject.file("keystore.properties").takeIf { it.exists() }?.inputStream()?.use { load(it) }
}

android {
    // The code editor is the same file the web client uses.
    sourceSets.getByName("main").assets.srcDir("../server/loro_api/web/static/vendor/editor")
    sourceSets.getByName("main").assets.srcDir("../licenses")  // the texts of the fonts and icons travel with the app
    namespace = "dev.sergiomoral.loro"
    compileSdk = 35

    defaultConfig {
        applicationId = "dev.sergiomoral.loro"
        minSdk = 26
        targetSdk = 35
        versionCode = 6
        versionName = "0.9.0"
    }

    flavorDimensions += "distribution"
    productFlavors {
        create("foss") {
            dimension = "distribution"
            applicationIdSuffix = ".foss"
            versionNameSuffix = "-foss"
            resValue("string", "app_name", "Loro FOSS")
        }
        create("play") {
            dimension = "distribution"
            resValue("string", "app_name", "Loro")
        }
    }

    signingConfigs {
        val signingKeys = listOf("storeFile", "storePassword", "keyAlias", "keyPassword")
        val missingKeys = signingKeys.filter { keystoreProperties.getProperty(it).isNullOrBlank() }
        if (missingKeys.isNotEmpty() && missingKeys.size < signingKeys.size) {
            throw GradleException("keystore.properties is incomplete: ${missingKeys.joinToString()} missing or empty.")
        }
        if (signingKeys.all { !keystoreProperties.getProperty(it).isNullOrBlank() }) {
            create("release") {
                storeFile = rootProject.file(keystoreProperties.getProperty("storeFile"))
                storePassword = keystoreProperties.getProperty("storePassword")
                keyAlias = keystoreProperties.getProperty("keyAlias")
                keyPassword = keystoreProperties.getProperty("keyPassword")
            }
        }
    }

    buildTypes {
        release {
            signingConfigs.findByName("release")?.let { signingConfig = it }
            isMinifyEnabled = false
            proguardFiles(
                getDefaultProguardFile("proguard-android-optimize.txt"),
                "proguard-rules.pro"
            )
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions {
        jvmTarget = "17"
    }
    buildFeatures {
        compose = true
    }
}

dependencies {
    // An older Fragment (1.0.0) comes in through another library and fails the release lint check
    // (InvalidFragmentVersionForActivityResult); the app itself has no fragments.
    implementation("androidx.fragment:fragment:1.8.5")
    testImplementation("junit:junit:4.13.2")
    implementation(libs.androidx.core.ktx)
    implementation(libs.androidx.lifecycle.runtime.ktx)
    implementation(libs.androidx.lifecycle.runtime.compose)
    implementation(libs.androidx.lifecycle.viewmodel.compose)
    implementation(libs.androidx.activity.compose)
    implementation(libs.androidx.datastore.preferences)

    implementation(platform(libs.compose.bom))
    implementation(libs.compose.ui)
    implementation(libs.compose.ui.graphics)
    implementation(libs.compose.ui.tooling.preview)
    implementation(libs.compose.material3)
    implementation(libs.compose.material.icons.extended)

    implementation(libs.kotlinx.coroutines.android)
    implementation(libs.kotlinx.serialization.json)
    implementation(libs.okhttp)
    "playImplementation"(libs.play.services.code.scanner)
    "fossImplementation"(libs.androidx.camera.core)
    "fossImplementation"(libs.androidx.camera.camera2)
    "fossImplementation"(libs.androidx.camera.lifecycle)
    "fossImplementation"(libs.androidx.camera.view)
    "fossImplementation"(libs.zxing.core)
}

detekt {
    buildUponDefaultConfig = true
    allRules = false
    config.setFrom(files("$rootDir/detekt.yml"))
    baseline = file("$rootDir/detekt-baseline.xml")
    ignoreFailures = false
}

// Design-system guard: screens must use LoroSwitch / LoroSlider / LoroSegmented / LoroCheckbox
// (ui/components/LoroComponents.kt) instead of the stock Material controls, so the custom look
// can't silently regress. Fails the build and names the offending lines.
val checkVoxControls by tasks.registering {
    val sources = fileTree("src/main/java") { include("**/*.kt"); exclude("**/LoroComponents.kt") }
    inputs.files(sources)
    doLast {
        val forbidden = Regex("""(?<![\w.])(Switch|Slider|RangeSlider|FilterChip|Checkbox|RadioButton|SegmentedButton)\(""")
        val hits = sources.files.flatMap { file ->
            file.readLines().mapIndexedNotNull { index, line ->
                if (forbidden.containsMatchIn(line)) "${file.relativeTo(projectDir)}:${index + 1}: ${line.trim()}" else null
            }
        }
        if (hits.isNotEmpty()) {
            throw GradleException("Usa los controles Loro de LoroComponents.kt en lugar de los de Material:\n" + hits.joinToString("\n"))
        }
    }
}
tasks.named("preBuild") { dependsOn(checkVoxControls) }
