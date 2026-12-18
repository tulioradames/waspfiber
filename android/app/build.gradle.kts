import java.util.Properties

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
}

// Assinatura do APK: lida de android/assinatura.properties (fora do git) ou das
// variaveis de ambiente do GitHub Actions. M1.6: sem nada disso o build de
// release FALHA (antes saia assinado com a chave de debug sem avisar - um APK
// assim nao atualiza o app instalado). O debug continua com a chave de debug.
val assinatura = Properties().apply {
    val arquivo = rootProject.file("assinatura.properties")
    if (arquivo.exists()) arquivo.inputStream().use { load(it) }
}
fun valorAssinatura(chave: String, ambiente: String): String? =
    assinatura.getProperty(chave) ?: System.getenv(ambiente)

// A chave Android faz parte do manifesto do APK. Restrinja-a no Cloud pelo
// pacote, SHA-1 e Maps SDK for Android. O debug nunca herda a chave de produção.
val mapas = Properties().apply {
    val arquivo = gradle.gradleUserHomeDir.resolve("waspfiber-maps.properties")
    if (arquivo.isFile) arquivo.inputStream().use { load(it) }
}
fun chaveMapa(nome: String): String =
    (System.getenv(nome) ?: mapas.getProperty(nome)).orEmpty().trim()

// Manifestos intermediários, relatórios de lint e o APK também contêm a chave.
// Só muda a pasta de saída em cópias de trabalho sincronizadas pelo OneDrive.
val checkoutSincronizado = generateSequence(rootDir.canonicalFile) { it.parentFile }
    .any { it.name == "OneDrive" || it.name.startsWith("OneDrive - ") }
if (checkoutSincronizado) {
    val id = rootDir.canonicalPath.hashCode().toUInt().toString(16)
    layout.buildDirectory.set(gradle.gradleUserHomeDir.resolve("waspfiber-builds/$id/app"))
}

android {
    namespace = "com.waspfiber.app"
    compileSdk = 35

    defaultConfig {
        applicationId = "com.waspfiber.app"
        minSdk = 24
        targetSdk = 35
        // -PcodigoTeste=N gera um APK "mais novo" so pra testar a atualizacao automatica
        versionCode = (project.findProperty("codigoTeste") as String?)?.toInt() ?: 49
        versionName = if (project.hasProperty("codigoTeste")) "M0.${project.property("codigoTeste")}" else "M1.7"
    }

    signingConfigs {
        val caminho = valorAssinatura("arquivo", "WASP_KEYSTORE")
        if (caminho != null && file(caminho).exists()) {
            create("release") {
                storeFile = file(caminho)
                storePassword = valorAssinatura("senha", "WASP_KEYSTORE_SENHA")
                keyAlias = valorAssinatura("alias", "WASP_KEY_ALIAS") ?: "waspfiber"
                keyPassword = valorAssinatura("senha", "WASP_KEYSTORE_SENHA")
                storeType = "pkcs12"
            }
        }
    }

    buildTypes {
        // o APK de release fala com o servidor de verdade; o de teste (debug), com um
        // servidor de teste no computador do desenvolvedor (10.0.2.2 = o PC, no emulador)
        debug {
            val chave = chaveMapa("WASPFIBER_MAPS_DEBUG_KEY")
            manifestPlaceholders["mapsKey"] = chave
            buildConfigField("boolean", "MAPS_CONFIGURADO", chave.isNotBlank().toString())
            applicationIdSuffix = ".teste"       // instala junto com o app de verdade
            buildConfigField("String", "SERVIDOR", "\"http://10.0.2.2:8799\"")
            manifestPlaceholders["textoAberto"] = "true"
        }
        release {
            val chave = chaveMapa("WASPFIBER_MAPS_KEY")
            manifestPlaceholders["mapsKey"] = chave
            buildConfigField("boolean", "MAPS_CONFIGURADO", chave.isNotBlank().toString())
            isMinifyEnabled = false
            // M1.6: nunca cai na chave de debug (ver a checagem no fim do arquivo)
            signingConfig = signingConfigs.findByName("release")
            // -PservidorTeste=http://10.0.2.2:PORTA: release falando com um servidor de teste
            val servidorTeste = project.findProperty("servidorTeste") as String?
            buildConfigField("String", "SERVIDOR", "\"${servidorTeste ?: "https://servidor.taild43fdd.ts.net"}\"")
            manifestPlaceholders["textoAberto"] = if (servidorTeste != null) "true" else "false"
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
        buildConfig = true
    }
    packaging {
        resources.excludes += "/META-INF/{AL2.0,LGPL2.1}"
    }
}

dependencies {
    val composeBom = platform("androidx.compose:compose-bom:2024.12.01")
    implementation(composeBom)
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.ui:ui-graphics")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.material:material-icons-extended")
    implementation("androidx.activity:activity-compose:1.9.3")
    implementation("androidx.lifecycle:lifecycle-viewmodel-compose:2.8.7")
    implementation("androidx.lifecycle:lifecycle-runtime-compose:2.8.7")
    implementation("androidx.core:core-ktx:1.15.0")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.9.0")
    // Mapa nativo padrão, sem Map ID. O mapa local continua independente.
    implementation("com.google.android.gms:play-services-maps:20.1.0")
    // OpenStreetMap / Esri em aparelhos sem o serviço
    implementation("org.osmdroid:osmdroid-android:6.1.20")
    // M0.9: mapa de ruas sem internet (arquivo Mapsforge baixado uma vez do servidor)
    implementation("org.osmdroid:osmdroid-mapsforge:6.1.20")

    testImplementation("junit:junit:4.13.2")
    testImplementation("org.json:json:20240303")
}

// M1.6: pediu um APK/AAB de release sem a chave de assinatura? para com uma mensagem clara
gradle.taskGraph.whenReady {
    val semChave = android.signingConfigs.findByName("release") == null
    val pediuRelease = allTasks.any { t ->
        t.project == project && t.name.contains("Release") &&
            (t.name.startsWith("assemble") || t.name.startsWith("bundle") || t.name.startsWith("package"))
    }
    if (semChave && pediuRelease) {
        throw GradleException(
            "Build de release sem a chave de assinatura: crie android/assinatura.properties " +
            "(arquivo, senha, alias) ou defina WASP_KEYSTORE / WASP_KEYSTORE_SENHA / WASP_KEY_ALIAS, " +
            "e confira se o arquivo da chave existe. O release nao e mais assinado com a chave de debug.")
    }
}
