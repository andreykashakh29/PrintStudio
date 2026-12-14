plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "app.printstudio.mobile"
    compileSdk = 35

    defaultConfig {
        applicationId = "app.printstudio.mobile"
        minSdk = 26
        targetSdk = 34
        // номер сборки растёт сам с каждым запуском GitHub Actions — телефон ставит обновление поверх
        versionCode = (System.getenv("GITHUB_RUN_NUMBER") ?: "1").toInt()
        versionName = "1.0." + (System.getenv("GITHUB_RUN_NUMBER") ?: "0")
    }

    signingConfigs {
        create("release") {
            // один и тот же ключ для всех сборок, иначе Android не даст обновить приложение
            storeFile = file("printstudio.jks")
            storePassword = "printstudio"
            keyAlias = "printstudio"
            keyPassword = "printstudio"
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            signingConfig = signingConfigs.getByName("release")
        }
        debug {
            signingConfig = signingConfigs.getByName("release")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions {
        jvmTarget = "17"
    }
}
