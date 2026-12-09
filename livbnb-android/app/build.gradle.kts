plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

/** Réglage lu dans gradle.properties, -P… ou une variable d'environnement (GitHub Actions). */
fun setting(name: String): String? =
    (project.findProperty(name) as String?)?.takeIf { it.isNotBlank() } ?: System.getenv(name)?.takeIf { it.isNotBlank() }

// Clé de signature de la version finale : jamais dans le dépôt (voir README, « Signature »).
val keystorePath = setting("LIVBNB_KEYSTORE")
val signed = keystorePath != null && file(keystorePath).exists()

android {
    namespace = "cd.bisondeboutique.livbnb"
    compileSdk = 35

    defaultConfig {
        applicationId = "cd.bisondeboutique.livbnb"
        minSdk = 26          // Android 8.0 et plus récent
        targetSdk = 35
        versionCode = 5
        versionName = "3.1.0"
        // Adresse du serveur BNB intégrée à l'application (facultatif) : le livreur n'a rien à saisir au premier lancement.
        val server = (setting("LIVBNB_SERVER") ?: "").replace("\"", "")
        buildConfigField("String", "DEFAULT_SERVER", "\"$server\"")
        manifestPlaceholders["appLabel"] = "LivBNB"
        // Essai automatique sur émulateur seulement (workflow « LivBNB essai Android ») : jamais dans la version distribuée
        val webDebug = setting("LIVBNB_WEB_DEBUG") == "1"
        buildConfigField("boolean", "WEB_DEBUG", if (webDebug) "true" else "false")
        // Version finale : HTTPS seulement. HTTP simple (serveur de test sur le Wi-Fi) : version de test et essai sur émulateur.
        buildConfigField("boolean", "ALLOW_HTTP", if (webDebug) "true" else "false")
        manifestPlaceholders["netConfig"] = if (webDebug) "@xml/network_security_config_test" else "@xml/network_security_config"
    }

    // Deux distributions : « direct » (APK téléchargé depuis le serveur BNB, mise à jour par l'application)
    // et « play » (Google Play : fichier AAB, mises à jour par le Play Store, sans droit d'installer des applications).
    flavorDimensions += "store"
    productFlavors {
        create("direct") {
            dimension = "store"
            buildConfigField("boolean", "SELF_UPDATE", "true")
        }
        create("play") {
            dimension = "store"
            buildConfigField("boolean", "SELF_UPDATE", "false")
        }
    }

    signingConfigs {
        if (signed) {
            create("release") {
                storeFile = file(keystorePath!!)
                storePassword = setting("LIVBNB_KEYSTORE_PASSWORD")
                keyAlias = setting("LIVBNB_KEY_ALIAS") ?: "livbnb"
                keyPassword = setting("LIVBNB_KEY_PASSWORD") ?: setting("LIVBNB_KEYSTORE_PASSWORD")
                enableV1Signing = true
                enableV2Signing = true
                enableV3Signing = true
            }
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
            if (signed) signingConfig = signingConfigs.getByName("release")
        }
        debug {
            applicationIdSuffix = ".test"
            versionNameSuffix = "-test"
            manifestPlaceholders["appLabel"] = "LivBNB test"
            manifestPlaceholders["netConfig"] = "@xml/network_security_config_test"
            buildConfigField("boolean", "ALLOW_HTTP", "true")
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
        buildConfig = true
    }

    lint {
        abortOnError = true
        checkReleaseBuilds = true
        warningsAsErrors = false
    }
}
