plugins {
    kotlin("jvm") version "2.5.0"
    kotlin("plugin.serialization") version "2.5.0"
}

repositories {
    mavenCentral()
}

dependencies {
    api("org.jetbrains.kotlinx:kotlinx-serialization-json:1.9.0")
    testImplementation(kotlin("test"))
}

kotlin {
    // 17 es el mínimo de las herramientas de Android actuales, y fijarlo acá hace que
    // compilar no dependa de qué JDK tenga puesto quien compila.
    jvmToolchain(17)
    compilerOptions {
        allWarningsAsErrors.set(true)
    }
}

tasks.test {
    useJUnitPlatform()
    testLogging {
        events("failed")
    }
}

// El corpus dorado vive fuera de este módulo porque lo comparten los tres lenguajes. La
// ruta se pasa por propiedad en vez de resolverla relativa al directorio de trabajo, que
// cambia según quién invoque las pruebas.
tasks.test {
    systemProperty("swq.golden", layout.projectDirectory.dir("../golden").asFile.absolutePath)
}
