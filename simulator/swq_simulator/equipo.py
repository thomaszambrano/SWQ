"""El equipo: el lazo que produce eventos, los acola y los entrega cuando hay red.

Reúne las tres piezas anteriores —reloj, outbox, transporte— en el orden en que ocurren en
la cabina, y agrega lo único que no es de ninguna de ellas: el estado del equipo. Qué turno
está abierto, qué viaje, en qué estado quedó el monitoreo, cuánto hay que esperar antes del
próximo intento de envío.

Tres cosas valen la pena antes de leer el código.

**La secuencia la lleva el equipo y nunca retrocede.** Un `seq` repetido o salteado por un
bug nuestro sería indistinguible, para el servidor, de un evento perdido. Por eso se asigna
en un solo lugar, `emitir`, y por eso todos los demás métodos pasan por ahí.

**El `device_fault` del descarte lo arma el equipo, no el outbox** (ADR 020). El outbox
devuelve lo que tiró; el equipo es el que tiene reloj y secuencia para convertir eso en un
evento. Se avisa una vez por episodio de llenado: repetirlo en cada descarte llenaría la cola
con avisos de que la cola está llena.

**El reintento es con espera creciente y el equipo la respeta.** Un equipo sin red que
reintenta cada segundo durante ocho horas gasta la batería que necesita para alertar. La
espera arranca en un segundo, se duplica y se topa en un minuto.
"""

from collections.abc import Iterable
from uuid import UUID

from swq_contracts import (
    DeviceFault,
    DeviceFaultReported,
    Event,
    EventPayload,
    Heartbeat,
    IdentificationMethod,
    MonitoringChangeReason,
    MonitoringState,
    MonitoringStateChanged,
    Severity,
    ShiftEnd,
    ShiftEndReason,
    ShiftStart,
    TripEnd,
    TripStart,
    new_event_id,
)

from .eventos import armar
from .outbox import Outbox
from .reloj import Reloj, reloj_de
from .transporte import EnvioFallido, EquipoRevocado, Transporte

EQUIPO = "dev_0123456789abcdef"
DETECTOR = "0.1.0"
UMBRALES = "0.1.0"

LOTE = 50
"""Cuántos eventos van por envío. Chico a propósito: un lote que falla se reintenta entero."""

ESPERA_BASE_MS = 1_000
ESPERA_MAXIMA_MS = 60_000

RAZON_POR_ESTADO: dict[MonitoringState, MonitoringChangeReason] = {
    MonitoringState.ACTIVE: MonitoringChangeReason.RECOVERED,
    MonitoringState.NO_FACE: MonitoringChangeReason.DRIVER_ABSENT,
    MonitoringState.FACE_PARTIAL: MonitoringChangeReason.HEAD_TURNED,
    MonitoringState.CAMERA_BLOCKED: MonitoringChangeReason.LENS_OCCLUDED,
    MonitoringState.LOW_LIGHT: MonitoringChangeReason.INSUFFICIENT_LIGHT,
    MonitoringState.LOW_CONFIDENCE: MonitoringChangeReason.MODEL_CONFIDENCE_LOW,
    MonitoringState.CAMERA_DISCONNECTED: MonitoringChangeReason.CAMERA_ERROR,
}
"""Una razón plausible por destino. El contrato ata `recovered` a `active`, así que la razón
no se puede elegir al azar; quien de verdad prueba la razón la pasa explícita."""


class EquipoInconsistente(Exception):
    """El equipo hizo algo que el equipo real no podría: abrir dos turnos, cerrar ninguno.

    Es distinto de un modo hostil. Lo hostil es que el reloj mienta o que la red se caiga;
    esto sería un bug del simulador, y si se deja pasar el simulador deja de probar nada.
    """


class Equipo:
    """Un equipo simulado. Produce el mismo contrato que producirá el equipo real."""

    def __init__(
        self,
        transporte: Transporte,
        *,
        device_id: str = EQUIPO,
        reloj: Reloj | None = None,
        outbox: Outbox | None = None,
        detector_version: str = DETECTOR,
        thresholds_version: str = UMBRALES,
        tamano_lote: int = LOTE,
        almacenamiento_mb: int = 512,
    ) -> None:
        self.transporte = transporte
        self.device_id = device_id
        self.reloj = reloj_de() if reloj is None else reloj
        # `outbox or Outbox()` sería un bug silencioso: un outbox vacío es falso, porque
        # `__len__` es lo pendiente, y el equipo se quedaría con uno recién hecho.
        self.outbox = Outbox() if outbox is None else outbox
        self.detector_version = detector_version
        self.thresholds_version = thresholds_version
        self.tamano_lote = tamano_lote
        self.almacenamiento_mb = almacenamiento_mb

        self.shift_id: UUID | None = None
        self.trip_id: UUID | None = None
        self.estado = MonitoringState.ACTIVE
        self.intentos_fallidos = 0
        self.espera_ms = 0
        self.revocado = False
        """El servidor dijo que este equipo ya no es de la flota. No se vuelve a `False`:
        volver a hablar es una decisión de quien lo vuelve a enrolar, no del equipo."""

        self._seq = 0
        self._estado_desde_ms = 0
        self._activo_ms = 0
        self._activo_al_arrancar_ms = 0
        self._turno_desde_ms = 0
        self._viaje_desde_ms = 0
        self._proximo_intento_ms = 0
        self._aviso_de_lleno = False

    # ------------------------------------------------------------------------ el tiempo

    def avanzar(self, ms: int) -> None:
        """Pasa el tiempo. Nada ocurre solo: el que simula decide cuándo."""
        self.reloj.avanzar(ms)

    @property
    def seq(self) -> int:
        """La próxima secuencia. Nunca retrocede, ni cuando un envío falla."""
        return self._seq

    # -------------------------------------------------------------------------- emitir

    def emitir(
        self,
        payload: EventPayload,
        *,
        severity: Severity | None = None,
        episode_id: UUID | None = None,
    ) -> Event:
        """Arma el evento, le pone la secuencia y lo encola. Devuelve el evento armado.

        Devolver el evento no promete que esté en la cola: si el outbox estaba lleno de cosas
        más irrenunciables, lo que se descartó fue justamente este (ADR 020). Lo que sí
        promete es que el evento era legal y que la secuencia avanzó, porque el hueco en
        `seq` es lo que hace visible la pérdida.
        """
        evento = armar(
            payload,
            device_id=self.device_id,
            seq=self._seq,
            uptime_ms=self.reloj.uptime_ms,
            occurred_at=self.reloj.ahora(),
            detector_version=self.detector_version,
            thresholds_version=self.thresholds_version,
            severity=severity,
            shift_id=self.shift_id,
            trip_id=self.trip_id,
            episode_id=episode_id,
        )
        self._seq += 1
        descartados = self.outbox.encolar(evento)
        if descartados and not self._aviso_de_lleno:
            self._aviso_de_lleno = True
            self.emitir(
                DeviceFaultReported(
                    fault=DeviceFault.STORAGE_FULL,
                    detail=self._detalle_del_descarte(),
                    recoverable=True,
                )
            )
        return evento

    def _detalle_del_descarte(self) -> str:
        cuenta = ", ".join(
            f"{kind}={total}" for kind, total in sorted(self.outbox.descartados.items())
        )
        return f"outbox lleno ({self.outbox.capacidad}); descartados: {cuenta}"[:200]

    # ------------------------------------------------------------------ turno y viaje

    def abrir_turno(
        self, driver_ref: str, method: IdentificationMethod = IdentificationMethod.PIN
    ) -> Event:
        """La única vez que se afirma una identidad (ADR 014), y el ancla de todo el turno."""
        if self.shift_id is not None:
            raise EquipoInconsistente(
                "ya hay un turno abierto: un conductor no releva a otro sin cerrarlo"
            )
        self.shift_id = new_event_id()
        self._turno_desde_ms = self.reloj.uptime_ms
        return self.emitir(ShiftStart(driver_ref=driver_ref, method=method))

    def cerrar_turno(self, reason: ShiftEndReason = ShiftEndReason.DRIVER_ACTION) -> Event:
        if self.shift_id is None:
            raise EquipoInconsistente("no hay turno que cerrar")
        if self.trip_id is not None:
            raise EquipoInconsistente("hay un viaje abierto: un viaje no sobrevive a su turno")
        duracion = (self.reloj.uptime_ms - self._turno_desde_ms) // 1_000
        evento = self.emitir(ShiftEnd(reason=reason, duration_s=duracion))
        self.shift_id = None
        return evento

    def arrancar_viaje(self, odometer_km: float | None = None) -> Event:
        if self.shift_id is None:
            raise EquipoInconsistente("un viaje no existe fuera de un turno")
        if self.trip_id is not None:
            raise EquipoInconsistente("ya hay un viaje abierto")
        self.trip_id = new_event_id()
        self._viaje_desde_ms = self.reloj.uptime_ms
        self._activo_al_arrancar_ms = self._monitoreado_ms()
        return self.emitir(TripStart(odometer_km=odometer_km))

    def terminar_viaje(
        self,
        distance_km: float,
        *,
        monitored_distance_km: float | None = None,
        odometer_km: float | None = None,
    ) -> Event:
        """Cierra el viaje. `monitored_distance_km` sale del tiempo monitoreado, no se inventa.

        Es el denominador de la métrica principal (ADR 016): se reparte la distancia según la
        fracción del viaje que el monitoreo estuvo `active`. Un viaje con la cámara tapada la
        mitad del tiempo reporta la mitad de los kilómetros monitoreados, que es exactamente
        lo que impide que tapar la cámara mejore el número.
        """
        if self.trip_id is None:
            raise EquipoInconsistente("no hay viaje que cerrar")
        duracion_ms = self.reloj.uptime_ms - self._viaje_desde_ms
        monitoreado_ms = self._monitoreado_ms() - self._activo_al_arrancar_ms
        if monitored_distance_km is None:
            fraccion = monitoreado_ms / duracion_ms if duracion_ms else 0.0
            monitored_distance_km = round(distance_km * fraccion, 3)
        evento = self.emitir(
            TripEnd(
                distance_km=distance_km,
                monitored_distance_km=monitored_distance_km,
                duration_s=duracion_ms // 1_000,
                odometer_km=odometer_km,
            )
        )
        self.trip_id = None
        return evento

    # --------------------------------------------------------------------- monitoreo

    def cambiar_monitoreo(
        self, a: MonitoringState, reason: MonitoringChangeReason | None = None
    ) -> Event:
        """Una transición de la máquina de monitoreo, con la duración del estado anterior."""
        duracion = self.reloj.uptime_ms - self._estado_desde_ms
        evento = self.emitir(
            MonitoringStateChanged(
                from_state=self.estado,
                to_state=a,
                reason=reason or RAZON_POR_ESTADO[a],
                previous_state_duration_ms=duracion,
            )
        )
        if self.estado is MonitoringState.ACTIVE:
            self._activo_ms += duracion
        self.estado = a
        self._estado_desde_ms = self.reloj.uptime_ms
        return evento

    def _monitoreado_ms(self) -> int:
        """Lo acumulado en `active`, incluido el tramo en curso si el estado es `active`."""
        en_curso = self.reloj.uptime_ms - self._estado_desde_ms
        return self._activo_ms + (en_curso if self.estado is MonitoringState.ACTIVE else 0)

    def latir(self) -> Event:
        """`pending_events` es lo que hay **antes** de este latido: el latido no se cuenta solo."""
        return self.emitir(
            Heartbeat(
                uptime_s=self.reloj.uptime_ms // 1_000,
                storage_free_mb=self._espacio_libre_mb(),
                pending_events=len(self.outbox),
                monitoring_state=self.estado,
            )
        )

    def _espacio_libre_mb(self) -> int:
        libre = 1 - len(self.outbox) / self.outbox.capacidad
        return max(0, round(self.almacenamiento_mb * libre))

    # ----------------------------------------------------------------------- entrega

    @property
    def puede_enviar(self) -> bool:
        """Falso mientras corre la espera del reintento, y para siempre si fue revocado.

        El equipo respeta la espera solo. Y la revocación no tiene vuelta atrás en esta
        instancia: un `403` significa dejar de hablar, no esperar más (ADR 027).
        """
        return not self.revocado and self.reloj.uptime_ms >= self._proximo_intento_ms

    def enviar(self) -> int:
        """Un intento de envío. Devuelve cuántos eventos confirmó el servidor.

        Tres finales, y el tercero es el que se olvida. Lo que el servidor confirma se borra;
        lo que **no menciona** vuelve a la cola, no se pierde y no se duplica en el equipo —el
        duplicado, si lo hay, es del lado del servidor y es por eso que deduplica—; y lo que
        rechaza de forma definitiva se borra contándolo como pérdida (ADR 028), porque
        reintentarlo da el mismo resultado para siempre y mientras lo reintente está ocupando
        el lugar de los eventos que sí van a entrar.
        """
        if not self.puede_enviar:
            return 0
        lote = self.outbox.lote(self.tamano_lote)
        if not lote:
            return 0
        try:
            recibo = self.transporte.enviar(lote)
        except EquipoRevocado:
            # No se reencola y no se reintenta: el lote se queda en vuelo y el equipo se
            # calla. Que la cola quede como estaba es deliberado — si el equipo vuelve a la
            # flota, lo que no alcanzó a entregar sigue ahí.
            self.revocado = True
            return 0
        except EnvioFallido:
            self.outbox.devolver(evento.event_id for evento in lote)
            self._fallo()
            return 0
        confirmados = self.outbox.confirmar(recibo.aceptados)
        self.outbox.rechazar(recibo.ids_rechazados)
        resueltos = frozenset(recibo.aceptados) | frozenset(recibo.ids_rechazados)
        pendientes = [evento.event_id for evento in lote if evento.event_id not in resueltos]
        self.outbox.devolver(pendientes)
        if pendientes:
            self._fallo()
        else:
            self._exito()
        return confirmados

    def drenar(self, intentos: int = 20) -> int:
        """Reintenta —esperando lo que haya que esperar— hasta vaciar la cola o gastar intentos.

        Es el lazo del equipo cuando vuelve la señal, comprimido: el que simula no tiene por
        qué escribir a mano la espera exponencial para probar otra cosa.
        """
        enviados = 0
        for _ in range(intentos):
            if len(self.outbox) == 0 or self.revocado:
                # Revocado se chequea aquí y no solo en `enviar`: si no, el lazo gastaría los
                # veinte intentos adelantando un reloj que ya no espera nada.
                return enviados
            if not self.puede_enviar:
                self.avanzar(self._proximo_intento_ms - self.reloj.uptime_ms)
            enviados += self.enviar()
        return enviados

    def _fallo(self) -> None:
        self.intentos_fallidos += 1
        self.espera_ms = min(ESPERA_BASE_MS * 2 ** (self.intentos_fallidos - 1), ESPERA_MAXIMA_MS)
        self._proximo_intento_ms = self.reloj.uptime_ms + self.espera_ms

    def _exito(self) -> None:
        self.intentos_fallidos = 0
        self.espera_ms = 0
        self._proximo_intento_ms = self.reloj.uptime_ms
        if len(self.outbox) == 0:
            # El episodio de llenado terminó: el próximo descarte vuelve a avisarse.
            self._aviso_de_lleno = False

    # ------------------------------------------------------------------------ guiones

    def correr(self, guion: Iterable[tuple[int, EventPayload]], *, enviar_cada_ms: int = 0) -> None:
        """Reproduce un guion de `(ms desde el anterior, payload)`, enviando cada tanto.

        Es la forma corta de escribir una corrida: el stream que el arnés va a medir sale de
        acá, y la procedencia con la que llega al reporte es `simulado` (ADR 012).
        """
        desde_el_ultimo_envio = 0
        for ms, payload in guion:
            self.avanzar(ms)
            self.emitir(payload)
            desde_el_ultimo_envio += ms
            if enviar_cada_ms and desde_el_ultimo_envio >= enviar_cada_ms:
                desde_el_ultimo_envio = 0
                self.enviar()
