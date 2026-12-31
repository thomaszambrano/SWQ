"""Filas mínimas y válidas, para que cada prueba escriba sólo lo que está probando.

Lo que estas funciones devuelven no es un ejemplo bonito: es el mínimo que el esquema
acepta. Si una prueba necesita más columnas para pasar, es porque el esquema las exige, y
eso es información y no una molestia.
"""

import json
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import Connection, text

from swq_platform.shared.secretos import huella

EQUIPO = "dev_0123456789abcdef"
OPERADORA = "despachadora"
TOKEN_DE_PRUEBA = "una-sesion-de-prueba"
AHORA = "2026-12-04T10:00:00+00:00"


def equipo(conexion: Connection, device_id: str = EQUIPO) -> str:
    conexion.execute(
        text("insert into devices (device_id, created_at) values (:d, now())"),
        {"d": device_id},
    )
    return device_id


def turno(conexion: Connection, device_id: str = EQUIPO, driver_id: UUID | None = None) -> UUID:
    identificador = uuid4()
    conexion.execute(
        text(
            "insert into shifts (id, device_id, driver_id, started_at, created_at) "
            "values (:i, :d, :c, :t, now())"
        ),
        {"i": identificador, "d": device_id, "c": driver_id, "t": AHORA},
    )
    return identificador


def viaje(
    conexion: Connection,
    shift_id: UUID,
    *,
    distance_km: float | None = 100.0,
    monitored_distance_km: float | None = 100.0,
    started_at: str | datetime = AHORA,
    ended_at: str | datetime | None = AHORA,
) -> UUID:
    """Un viaje cerrado, que es de donde sale el denominador de la métrica principal.

    `ended_at` nulo es un viaje en curso: la ingesta escribe las distancias con el `trip_end`
    (ADR 016), así que un viaje abierto todavía no tiene kilómetros que contar.
    """
    identificador = uuid4()
    conexion.execute(
        text(
            "insert into trips (id, shift_id, started_at, ended_at, distance_km, "
            "monitored_distance_km, created_at) values (:i, :s, :a, :b, :d, :m, now())"
        ),
        {
            "i": identificador,
            "s": shift_id,
            "a": started_at,
            "b": ended_at,
            "d": distance_km,
            "m": monitored_distance_km,
        },
    )
    return identificador


def operador(conexion: Connection, operator_id: str = OPERADORA, nombre: str | None = None) -> str:
    """Quien atiende. Existe desde el ADR 034, y existe porque `cases.assigned_to` es una
    llave foránea: un caso no se puede asignar a alguien que no está en la base."""
    conexion.execute(
        text(
            "insert into operators (operator_id, name, created_at) "
            "values (:o, :n, now()) on conflict (operator_id) do nothing"
        ),
        {"o": operator_id, "n": nombre if nombre is not None else operator_id},
    )
    return operator_id


def sesion(conexion: Connection, operator_id: str = OPERADORA, token: str = TOKEN_DE_PRUEBA) -> str:
    """Una sesión abierta para ese operador, y devuelve el token en claro.

    Escribe la fila directamente en vez de pasar por `abrir_sesion`, y es a propósito:
    verificar una contraseña cuesta scrypt —16 MiB y decenas de milisegundos—, que es
    exactamente lo que se quiere al entrar y lo último que se quiere en el fixture de
    treinta pruebas que lo único que necesitan es una petición autenticada. Lo que pasa al
    entrar se prueba en `test_operadores.py`, una vez.
    """
    operador(conexion, operator_id)
    conexion.execute(
        text(
            "insert into operator_sessions (token_hash, operator_id, expires_at) "
            "values (:h, :o, now() + interval '12 hours')"
        ),
        {"h": huella(token), "o": operator_id},
    )
    return token


def conductor(conexion: Connection, external_ref: str = "CC-1") -> UUID:
    identificador = uuid4()
    conexion.execute(
        text("insert into drivers (id, external_ref, created_at) values (:i, :r, now())"),
        {"i": identificador, "r": external_ref},
    )
    return identificador


def caso(conexion: Connection, estado: str = "open") -> UUID:
    identificador = uuid4()
    conexion.execute(
        text(
            "insert into cases (id, opened_at, state, severity, created_at) "
            "values (:i, :t, :e, 'critical', now())"
        ),
        {"i": identificador, "t": AHORA, "e": estado},
    )
    return identificador


def cierre_de_ojos(**cambios: Any) -> dict[str, Any]:
    """El payload de un `prolonged_eye_closure` que el contrato acepta."""
    return {
        "kind": "prolonged_eye_closure",
        "closure_ms": 1200,
        "eye": "both",
        "confidence": 0.91,
        "monitoring_quality": "good",
        "speed_kmh": 64.0,
        "odometer_km": 120_345.5,
    } | cambios


def evento(
    conexion: Connection,
    *,
    event_id: UUID | None = None,
    device_id: str = EQUIPO,
    seq: int = 1,
    kind: str = "prolonged_eye_closure",
    family: str = "drowsiness",
    severity: str = "critical",
    payload: dict[str, Any] | None = None,
    shift_id: UUID | None = None,
    occurred_at: str | datetime = AHORA,
) -> UUID:
    identificador = event_id or uuid4()
    conexion.execute(
        text(
            "insert into events (event_id, device_id, seq, schema_version, occurred_at, "
            "uptime_ms, detector_version, thresholds_version, kind, family, severity, "
            "shift_id, payload) "
            "values (:e, :d, :s, '1.0', :t, 60000, '0.1.0', '0.1.0', :k, :f, :v, :h, "
            "cast(:p as jsonb))"
        ),
        {
            "e": identificador,
            "d": device_id,
            "s": seq,
            "t": occurred_at,
            "k": kind,
            "f": family,
            "v": severity,
            "h": shift_id,
            "p": json.dumps(payload if payload is not None else cierre_de_ojos()),
        },
    )
    return identificador


def aviso(
    conexion: Connection,
    *,
    topic: str = "event_ingested",
    event_id: UUID | None = None,
    device_id: str | None = EQUIPO,
    payload: dict[str, Any] | None = None,
) -> int:
    """Una fila del outbox, como la que escribe la ingesta al aceptar un evento."""
    identificador = conexion.execute(
        text(
            "insert into outbox (topic, event_id, device_id, payload) "
            "values (:t, :e, :d, cast(:p as jsonb)) returning id"
        ),
        {
            "t": topic,
            "e": event_id,
            "d": device_id,
            "p": json.dumps(payload if payload is not None else {}),
        },
    ).scalar_one()
    return int(identificador)


def falla_de_almacenamiento(**cambios: Any) -> dict[str, Any]:
    """El payload de un `device_fault` de outbox lleno: lo que el equipo anuncia antes de
    descartar (ADR 020), y lo único que explica un hueco en `seq`."""
    return {
        "kind": "device_fault",
        "fault": "storage_full",
        "detail": "outbox lleno",
        "severity_hint": "warning",
    } | cambios


def telemetria(conexion: Connection, cuando: str, device_id: str = EQUIPO) -> None:
    conexion.execute(
        text(
            "insert into telemetry_samples (device_id, sampled_at, speed_kmh) values (:d, :t, 50.0)"
        ),
        {"d": device_id, "t": cuando},
    )
