// Compilación aparte, de JVM puro y sin nada de Android.
//
// El contrato lo tiene que poder compilar y probar cualquiera en segundos, sin el SDK de
// Android instalado. Cuando `device/` exista en la fase 5, lo incluye como dependencia.
rootProject.name = "swq-contracts"
