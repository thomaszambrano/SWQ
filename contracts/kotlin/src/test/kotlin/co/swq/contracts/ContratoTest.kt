package co.swq.contracts

import java.io.File
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertTrue
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive

/**
 * Conformidad de Kotlin contra el mismo corpus dorado que leen Python y TypeScript.
 *
 * Acá el papel es el del equipo, que **produce** eventos. Lo que importa entonces no es
 * rechazar basura —eso le toca al servidor— sino que lo que serialice sea exactamente lo
 * que el servidor espera, campo por campo y sin perder nada. Era justo acá donde el
 * sistema anterior fallaba: un cast silencioso hacía desaparecer los eventos de fatiga.
 */
class ContratoTest {
    private val golden = File(requireNotNull(System.getProperty("swq.golden")))

    /** Estricto a propósito: una clave que el contrato no declara tiene que doler. */
    private val json = Json { encodeDefaults = true }

    private fun archivos(carpeta: String): List<File> {
        val rutas = golden.resolve(carpeta).listFiles { f: File -> f.name.endsWith(".json") }
            ?.sortedBy { it.name }
            .orEmpty()
        // Una carpeta vacía dejaría pasar todas las pruebas sin ejecutar ninguna.
        assertTrue(rutas.isNotEmpty(), "golden/$carpeta está vacía")
        return rutas
    }

    private fun objeto(archivo: File): JsonObject =
        json.parseToJsonElement(archivo.readText()).jsonObject

    /**
     * Quita las claves en `null` para poder comparar dos JSON que dicen lo mismo.
     *
     * `encodeDefaults = true` escribe los opcionales como `null`; el corpus, escrito a
     * mano, simplemente los omite. Las dos formas significan lo mismo, así que se compara
     * después de normalizarlas. Lo que la prueba vigila es que no se pierda ni se renombre
     * un campo que **sí** tiene valor.
     */
    private fun normalizar(elemento: JsonElement): JsonElement = when (elemento) {
        is JsonObject -> JsonObject(
            elemento.filterValues { it != JsonNull }.mapValues { normalizar(it.value) },
        )
        else -> elemento
    }

    // -------------------------------------------------------------------------
    // Válidos
    // -------------------------------------------------------------------------

    @Test
    fun `todo evento valido se decodifica`() {
        for (archivo in archivos("validos")) {
            val evento = json.decodeFromString<SwqEvent>(archivo.readText())
            assertEquals("1.0", evento.schemaVersion, archivo.name)
        }
    }

    @Test
    fun `la vuelta completa no pierde ni renombra ningun campo`() {
        for (archivo in archivos("validos")) {
            val original = objeto(archivo)
            val evento = json.decodeFromString<SwqEvent>(archivo.readText())
            val reescrito = json.parseToJsonElement(json.encodeToString(evento))
            assertEquals(normalizar(original), normalizar(reescrito), archivo.name)
        }
    }

    @Test
    fun `el corpus cubre los diecisiete tipos`() {
        val cubiertos = archivos("validos")
            .map { objeto(it)["payload"]!!.jsonObject["kind"]!!.jsonPrimitive.content }
            .toSet()
        assertEquals(TIPOS_DE_EVENTO.toSet(), cubiertos)
        assertEquals(17, TIPOS_DE_EVENTO.size)
    }

    // -------------------------------------------------------------------------
    // Lo que sí y lo que no le toca a este lenguaje
    // -------------------------------------------------------------------------

    /**
     * Cuánto del contrato ve kotlinx.serialization, medido y no supuesto: 3 de 21.
     *
     * Comprueba **forma** —una clave que el contrato no declara, un campo obligatorio que
     * falta, un `kind` que no existe— y nada más. No ve ninguna restricción: `confidence`
     * en 1,4 es un Double perfectamente válido, `seq` en -1 es un Long, `detector_version`
     * en "latest" es un String, y una lista de canales vacía es una lista.
     *
     * Eso no es una falla de la biblioteca, pero tiene una consecuencia que hay que
     * decidir en la fase 5: **el equipo no puede detectar que armó un evento inválido.** Lo
     * va a encolar y lo va a mandar, y el rechazo va a llegar del servidor cuando el hecho
     * ya pasó. Así que un 422 no puede contar como entregado: si la cola borra el evento al
     * recibir un 4xx, la evidencia se pierde en el único lugar donde todavía existía.
     *
     * El número está fijo para que moverlo sea una decisión y no un descuido.
     */
    @Test
    fun `kotlinx rechaza los tres invalidos que son errores de forma`() {
        val rechazados = archivos("invalidos").filter { archivo ->
            val evento = objeto(archivo)["evento"]!!
            runCatching { json.decodeFromString<SwqEvent>(evento.toString()) }.isFailure
        }
        assertEquals(
            3,
            rechazados.size,
            "rechazados: ${rechazados.map { it.name }}",
        )
    }

    @Test
    fun `un tipo desconocido no se decodifica pero se puede conservar`() {
        for (archivo in archivos("desconocidos")) {
            val evento = objeto(archivo)["evento"]!!.jsonObject
            val kind = evento["payload"]!!.jsonObject["kind"]!!.jsonPrimitive.content

            assertFalse(kind in TIPOS_DE_EVENTO, archivo.name)
            // Lo importante para el equipo y para el servidor: el texto sigue siendo JSON
            // válido y se puede encolar y reenviar sin entenderlo.
            assertTrue(runCatching { json.decodeFromString<SwqEvent>(evento.toString()) }.isFailure)
            assertEquals(JsonPrimitive(kind), evento["payload"]!!.jsonObject["kind"])
        }
    }

    // -------------------------------------------------------------------------
    // La prueba que la hace el compilador
    // -------------------------------------------------------------------------

    /**
     * `when` exhaustivo sobre la `sealed interface`: sin rama `else`.
     *
     * Agregar un tipo al contrato y regenerar los tipos rompe la compilación acá hasta que
     * alguien decida qué hace el equipo con el tipo nuevo. Es el equivalente de obligar a
     * escribir el ejemplo de oro: un tipo que nadie decidió cómo tratar no entra gratis.
     */
    private fun etiquetar(payload: Payload): String = when (payload) {
        is ProlongedEyeClosure -> "ojo cerrado ${payload.closureMs} ms"
        is PerclosHigh -> "PERCLOS ${payload.perclos} sobre ${payload.threshold}"
        is DrowsinessDetected -> "somnolencia ${payload.level}"
        is GazeOffRoad -> "mirada ${payload.direction}"
        is MonitoringStateChanged -> "monitoreo ${payload.fromState} a ${payload.toState}"
        is AlertRaised -> "alerta ${payload.level}"
        is AlertEscalated -> "alerta escalada a ${payload.toLevel}"
        is AlertAcknowledged -> "alerta reconocida por ${payload.method}"
        is AlertTimeout -> "alerta sin respuesta"
        is AlertDeliveryFailed -> "alerta no entregada: ${payload.reason}"
        is ShiftStart -> "turno inicia (${payload.method})"
        is ShiftEnd -> "turno termina (${payload.reason})"
        is TripStart -> "viaje inicia"
        is TripEnd -> "viaje de ${payload.distanceKm} km, ${payload.monitoredDistanceKm} monitoreados"
        is OdometerSample -> "odometro ${payload.odometerKm} km"
        is Heartbeat -> "latido, ${payload.pendingEvents} pendientes"
        is DeviceFaultReported -> "falla ${payload.fault}"
    }

    @Test
    fun `cada evento valido se puede etiquetar`() {
        for (archivo in archivos("validos")) {
            val evento = json.decodeFromString<SwqEvent>(archivo.readText())
            assertTrue(etiquetar(evento.payload).isNotEmpty(), archivo.name)
        }
    }
}
