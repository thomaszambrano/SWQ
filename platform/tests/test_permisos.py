"""Los permisos, probados conectándose como cada servicio.

Un grant que nadie ejercita es una suposición. Estas pruebas crean un usuario de login por
rol, se conectan con él y hacen lo que el servicio haría —y lo que no debería poder hacer—,
porque la única manera de saber si `grant update (ended_at) on shifts` dice lo que uno cree
es intentar el `update` de la otra columna.

La prueba larga es la de totalidad: recorre la política de `db/permisos.py` y la compara
contra `has_table_privilege` para cada combinación de rol, tabla y acción. Lo que verifica
no es que lo concedido esté concedido —eso sería circular— sino que **nada más** lo esté.
Un grant de sobra, agregado después sobre una tabla nueva o por un copiado y pegado, hace
fallar esta prueba sin que nadie tenga que acordarse de actualizarla.
"""

from collections.abc import Callable, Iterator
from typing import Any
from uuid import uuid4

import pytest
from alembic.script import ScriptDirectory
from sqlalchemy import Connection, Engine, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ProgrammingError

from swq_platform.db.dsn import para_sqlalchemy
from swq_platform.db.migrar import configuracion
from swq_platform.db.permisos import (
    COLUMNAS_ACTUALIZABLES,
    COLUMNAS_INSERTABLES,
    CONSOLA,
    FUNCIONES,
    INGESTA,
    PERMISOS,
    ROLES,
    SECUENCIAS,
    WORKER,
)

from . import filas

ACCIONES = ("select", "insert", "update", "delete")
CLAVE = "prueba"

Como = Callable[[str], Connection]


@pytest.fixture
def como(motor: Engine, dsn: str) -> Iterator[Como]:
    """Una fábrica de conexiones: `como(INGESTA)` devuelve una conexión con ese rol.

    Los usuarios de login se crean acá y no en la migración: una clave en una migración es
    una clave en el repositorio.
    """
    abiertos: list[Engine] = []
    with motor.begin() as administrador:
        for rol in ROLES:
            administrador.execute(
                text(f"create role u_{rol} login password '{CLAVE}' in role {rol}")
            )

    def conexion(rol: str) -> Connection:
        url = make_url(para_sqlalchemy(dsn)).set(username=f"u_{rol}", password=CLAVE)
        creado = create_engine(url, isolation_level="AUTOCOMMIT")
        abiertos.append(creado)
        return creado.connect()

    yield conexion

    for creado in abiertos:
        creado.dispose()
    with motor.begin() as administrador:
        for rol in ROLES:
            administrador.execute(text(f"drop role if exists u_{rol}"))


@pytest.fixture
def sembrada(motor: Engine) -> None:
    """Un equipo, un conductor, un turno, un caso, un evento y una operadora ya guardados."""
    with motor.begin() as conexion:
        filas.equipo(conexion)
        filas.operador(conexion)
        filas.conductor(conexion)
        filas.turno(conexion)
        filas.caso(conexion)
        filas.evento(conexion, seq=1)


def _niega(conexion: Connection, sql: str, **parametros: Any) -> None:
    with pytest.raises(ProgrammingError) as fallo:
        conexion.execute(text(sql), parametros or None)
    assert "permission denied" in str(fallo.value)


# -------------------------------------------------------------------- totalidad


def test_la_migracion_y_la_politica_dicen_lo_mismo() -> None:
    """Cada migración tiene su propia copia congelada de lo que concedió, a propósito. Esta
    prueba es el precio de congelarla: el día que cambie `db/permisos.py` sin que haya una
    migración nueva, falla acá y no en la base de un cliente.

    Se compara contra la **unión** de las copias y no contra una sola migración, porque una
    tabla nueva se concede en la migración que la crea: la que la creó no podía concederla
    —todavía no existía— y la vieja no se vuelve a tocar. Que la unión sea exactamente la
    política es lo mismo que exigía la versión anterior de esta prueba, y además permite
    que haya migraciones futuras sin reescribirla.

    Unión no es sólo suma: una migración también puede **quitar**, y desde el ADR 035 hay
    una que lo hace. Por eso las copias se aplican en orden de revisión y no en cualquiera,
    y por eso una migración que revoca declara su `REVOCACIONES` igual que la que concede
    declara su `PERMISOS`. Sin eso, la 0002 seguiría diciendo que la consola escribe casos.
    """
    congelado, actualizables, insertables, funciones = _politica_congelada()
    assert congelado == PERMISOS
    assert actualizables == COLUMNAS_ACTUALIZABLES
    assert insertables == COLUMNAS_INSERTABLES
    assert funciones == FUNCIONES


def _politica_congelada() -> tuple[
    dict[str, dict[str, tuple[str, ...]]],
    dict[tuple[str, str], tuple[str, ...]],
    dict[tuple[str, str], tuple[str, ...]],
    dict[str, tuple[str, ...]],
]:
    """La política tal como quedó concedida, juntando lo que congeló cada migración.

    Si dos migraciones conceden sobre la misma tabla, esto falla en vez de fusionar: una
    tabla concedida dos veces significa que alguien amplió un permiso en una migración
    nueva sin que se vea en la política, que es justo lo que esta prueba busca.
    """
    permisos: dict[str, dict[str, tuple[str, ...]]] = {}
    actualizables: dict[tuple[str, str], tuple[str, ...]] = {}
    insertables: dict[tuple[str, str], tuple[str, ...]] = {}
    funciones: dict[str, tuple[str, ...]] = {}
    guion = ScriptDirectory.from_config(configuracion())
    for revision in sorted(guion.get_revisions("heads"), key=lambda r: r.revision):
        # De la base hacia la cabeza: lo que una migración revoca tiene que aplicarse
        # después de lo que la anterior concedió, que es el único orden en que la política
        # resultante significa algo.
        for version in reversed(list(guion.iterate_revisions(revision.revision, "base"))):
            modulo = version.module
            for rol, tablas in getattr(modulo, "PERMISOS", {}).items():
                destino = permisos.setdefault(rol, {})
                repetidas = set(destino) & set(tablas)
                assert not repetidas, (
                    f"la migración {version.revision} vuelve a conceder sobre "
                    f"{sorted(repetidas)} para {rol}"
                )
                destino.update(tablas)
            actualizables.update(getattr(modulo, "COLUMNAS_ACTUALIZABLES", {}))
            insertables.update(getattr(modulo, "COLUMNAS_INSERTABLES", {}))
            funciones.update(getattr(modulo, "FUNCIONES", {}))
            for rol, tablas in getattr(modulo, "REVOCACIONES", {}).items():
                for tabla, acciones in tablas.items():
                    quedan = tuple(
                        accion for accion in permisos[rol][tabla] if accion not in acciones
                    )
                    if quedan:
                        permisos[rol][tabla] = quedan
                    else:
                        del permisos[rol][tabla]
            for clave in getattr(modulo, "COLUMNAS_ACTUALIZABLES_REVOCADAS", ()):
                del actualizables[clave]
    return permisos, actualizables, insertables, funciones


def test_los_permisos_concedidos_son_exactamente_los_declarados(motor: Engine) -> None:
    """Para cada rol, tabla y acción: concedido si y sólo si la política lo dice."""
    sobrantes: list[str] = []
    faltantes: list[str] = []
    with motor.connect() as conexion:
        for rol in ROLES:
            declarado = PERMISOS[rol]
            for tabla in _tablas(conexion):
                for accion in ACCIONES:
                    espera = accion in declarado.get(tabla, ()) and not _por_columna(
                        rol, tabla, accion
                    )
                    tiene = bool(
                        conexion.execute(
                            text("select has_table_privilege(:r, :t, :a)"),
                            {"r": rol, "t": tabla, "a": accion},
                        ).scalar()
                    )
                    if tiene and not espera:
                        sobrantes.append(f"{rol} {accion} {tabla}")
                    if espera and not tiene:
                        faltantes.append(f"{rol} {accion} {tabla}")
    assert sobrantes == [], f"permisos de sobra: {sobrantes}"
    assert faltantes == [], f"permisos que faltan: {faltantes}"


def test_los_permisos_por_columna_son_exactamente_los_declarados(motor: Engine) -> None:
    """Y las demás columnas de esas tablas, no."""
    with motor.connect() as conexion:
        for (rol, tabla), columnas in COLUMNAS_ACTUALIZABLES.items():
            _comparar_columnas(conexion, rol, tabla, columnas, "update")
        for (rol, tabla), columnas in COLUMNAS_INSERTABLES.items():
            _comparar_columnas(conexion, rol, tabla, columnas, "insert")


def test_el_execute_de_las_funciones_es_exactamente_el_declarado(motor: Engine) -> None:
    """La otra forma del privilegio: no una columna sino una operación (ADR 031).

    `public` entra en la lista de roles a revisar porque una función nace ejecutable por
    `public`, y mientras eso no se revoque el `grant execute` al worker no restringe nada:
    todos los roles dirían que sí, y lo dirían heredando.
    """
    sobrantes: list[str] = []
    faltantes: list[str] = []
    with motor.connect() as conexion:
        for firma, autorizados in FUNCIONES.items():
            for rol in (*ROLES, "public"):
                tiene = bool(
                    conexion.execute(
                        text("select has_function_privilege(:r, :f, 'execute')"),
                        {"r": rol, "f": firma},
                    ).scalar()
                )
                if tiene and rol not in autorizados:
                    sobrantes.append(f"{rol} execute {firma}")
                if rol in autorizados and not tiene:
                    faltantes.append(f"{rol} execute {firma}")
    assert sobrantes == [], f"ejecución de sobra: {sobrantes}"
    assert faltantes == [], f"ejecución que falta: {faltantes}"


def test_las_secuencias_concedidas_son_exactamente_las_declaradas(motor: Engine) -> None:
    """La otra mitad de un `insert`: la tabla y su secuencia son dos permisos distintos.

    Hasta el ADR 035 esto no se comprobaba, y la declaración decía de más: las tres
    secuencias estaban concedidas a la ingesta y a la consola, que insertaban en dos de las
    tres entre las dos. Un `usage` sobrante no deja escribir nada, pero deja gastar
    identificadores, y una declaración que no se verifica deja de ser una declaración.
    """
    sobrantes: list[str] = []
    faltantes: list[str] = []
    with motor.connect() as conexion:
        secuencias = [
            fila[0]
            for fila in conexion.execute(
                text(
                    "select sequencename from pg_sequences where schemaname = 'public' "
                    "order by sequencename"
                )
            )
        ]
        assert secuencias, "no hay secuencias: la consulta no está mirando donde debe"
        for rol in ROLES:
            for secuencia in secuencias:
                for accion in ("usage", "select", "update"):
                    # `update` sobre una secuencia es `setval`: reescribir el contador. No
                    # está concedido a nadie y por eso se espera siempre falso.
                    espera = accion != "update" and secuencia in SECUENCIAS[rol]
                    tiene = bool(
                        conexion.execute(
                            text("select has_sequence_privilege(:r, :s, :a)"),
                            {"r": rol, "s": secuencia, "a": accion},
                        ).scalar()
                    )
                    if tiene and not espera:
                        sobrantes.append(f"{rol} {accion} {secuencia}")
                    if espera and not tiene:
                        faltantes.append(f"{rol} {accion} {secuencia}")
    assert sobrantes == [], f"secuencias de sobra: {sobrantes}"
    assert faltantes == [], f"secuencias que faltan: {faltantes}"


def test_nadie_mas_tiene_permisos_sobre_el_esquema(motor: Engine) -> None:
    """`public` podía crear objetos en el esquema `public`, y todo rol nuevo hereda lo que
    se le concedió a `public`. La migración lo revoca; esto lo verifica."""
    with motor.connect() as conexion:
        puede = conexion.execute(
            text("select has_schema_privilege('public', 'public', 'create')")
        ).scalar()
    assert puede is False


def _tablas(conexion: Connection) -> list[str]:
    return sorted(
        conexion.execute(
            text(
                "select table_name from information_schema.tables "
                "where table_schema = 'public' and table_type = 'BASE TABLE' "
                "and table_name <> 'alembic_version' "
                "and table_name not like 'telemetry\\_samples\\_%'"
            )
        ).scalars()
    )


def _por_columna(rol: str, tabla: str, accion: str) -> bool:
    if accion == "update":
        return (rol, tabla) in COLUMNAS_ACTUALIZABLES
    if accion == "insert":
        return (rol, tabla) in COLUMNAS_INSERTABLES
    return False


def _comparar_columnas(
    conexion: Connection, rol: str, tabla: str, columnas: tuple[str, ...], accion: str
) -> None:
    todas = conexion.execute(
        text(
            "select column_name from information_schema.columns "
            "where table_schema = 'public' and table_name = :t"
        ),
        {"t": tabla},
    ).scalars()
    for columna in todas:
        tiene = bool(
            conexion.execute(
                text("select has_column_privilege(:r, :t, :c, :a)"),
                {"r": rol, "t": tabla, "c": columna, "a": accion},
            ).scalar()
        )
        assert tiene == (columna in columnas), f"{rol} {accion} {tabla}.{columna}"


# ----------------------------------------------------------------- la ingesta


def test_la_ingesta_puede_guardar_un_evento(como: Como, sembrada: None) -> None:
    with como(INGESTA) as conexion:
        filas.evento(conexion, seq=2)
        assert conexion.execute(text("select count(*) from events")).scalar() == 2


def test_la_ingesta_puede_devolver_lo_que_acaba_de_guardar(como: Como, sembrada: None) -> None:
    """`insert ... returning` necesita `select` sobre las columnas devueltas. La ingesta
    tiene `select` en `events` por esto, y no porque lea eventos."""
    with como(INGESTA) as conexion:
        identificador = uuid4()
        filas.evento(conexion, event_id=identificador, seq=2)
        devuelto = conexion.execute(
            text("select event_id from events where event_id = :i"), {"i": identificador}
        ).scalar()
        assert devuelto == identificador


def test_la_ingesta_no_ve_los_casos(como: Como, sembrada: None) -> None:
    """Un caso es trabajo de personas. El puente entre un evento y un caso lo cruza el
    `outbox`, no un `insert` de la ingesta."""
    with como(INGESTA) as conexion:
        _niega(conexion, "select count(*) from cases")


def test_la_ingesta_puede_cerrar_un_turno(como: Como, sembrada: None) -> None:
    with como(INGESTA) as conexion:
        conexion.execute(text("update shifts set ended_at = now(), end_reason = 'manual'"))


def test_la_ingesta_no_puede_reasignar_un_turno(como: Como, sembrada: None) -> None:
    """El permiso por columna que justifica todo el mecanismo: un equipo mal configurado
    —o comprometido— no puede reescribir de quién es un turno ajeno."""
    with como(INGESTA) as conexion:
        _niega(conexion, "update shifts set driver_id = null")


def test_la_ingesta_no_puede_borrar_telemetria(como: Como, sembrada: None) -> None:
    """La retención la corre un trabajo aparte, soltando particiones enteras. Si la ingesta
    pudiera borrar filas, un bug de reintentos borraría el denominador de los kilómetros."""
    with como(INGESTA) as conexion:
        _niega(conexion, "delete from telemetry_samples")


def test_la_ingesta_guarda_telemetria_por_la_tabla_padre(como: Como, sembrada: None) -> None:
    with como(INGESTA) as conexion:
        filas.telemetria(conexion, "2027-01-10T00:00:00+00:00")


def test_la_ingesta_tampoco_lee_la_telemetria_que_escribe(como: Como, sembrada: None) -> None:
    """Es de un solo sentido a propósito: la ingesta escribe telemetría y la consola la
    lee. Una ingesta que pudiera leerla sería una ingesta desde la que se puede reconstruir
    el recorrido de un conductor."""
    with como(INGESTA) as conexion:
        _niega(conexion, "select count(*) from telemetry_samples")


# ----------------------------------------------------------------- la consola


def test_la_consola_no_puede_inventar_un_evento(como: Como, sembrada: None) -> None:
    """El ADR 012 convertido en permiso de Postgres.

    Si la consola pudiera insertar en `events`, una detección dejaría de ser evidencia de
    algo que pasó y pasaría a ser evidencia de que alguien con la consola abierta dijo que
    pasó. La procedencia no se sostiene con una columna si cualquiera puede llenarla.
    """
    with como(CONSOLA) as conexion:
        _niega(
            conexion,
            "insert into events (event_id, device_id, seq, schema_version, occurred_at, "
            "uptime_ms, detector_version, thresholds_version, kind, family, severity, "
            "payload) values (:e, :d, 9, '1.0', :t, 1, '0.1.0', '0.1.0', 'heartbeat', "
            "'health', 'info', '{\"kind\": \"heartbeat\"}'::jsonb)",
            e=uuid4(),
            d=filas.EQUIPO,
            t=filas.AHORA,
        )


def test_la_consola_lee_los_eventos(como: Como, sembrada: None) -> None:
    with como(CONSOLA) as conexion:
        assert conexion.execute(text("select count(*) from events")).scalar() == 1


def test_la_consola_lee_una_particion_por_su_nombre(como: Como, sembrada: None) -> None:
    """Postgres verifica el permiso sobre la tabla que nombra la consulta, así que leer un
    mes por su partición necesita el grant sobre esa partición y no sólo sobre la padre.
    Por eso la migración recorre el catálogo."""
    with como(CONSOLA) as conexion:
        assert (
            conexion.execute(text("select count(*) from telemetry_samples_2027m01")).scalar() == 0
        )


def test_la_consola_atiende_un_caso_por_la_funcion(como: Como, sembrada: None) -> None:
    """La única manera que le queda de mover un caso, desde el ADR 035.

    Lo que esta prueba ejercita y no se ve en la política: la función corre con los
    privilegios de quien la creó, así que escribe `cases` y `case_activities` **aunque** el
    rol que la llama no tenga ninguno de los dos permisos. Sin el `security definer`, el
    `grant execute` no alcanzaría para nada.
    """
    with como(CONSOLA) as conexion:
        caso = conexion.execute(text("select id from cases limit 1")).scalar_one()
        resultado = conexion.execute(
            text("select swq_asignar_caso(:c, :a, :a, null, null)"),
            {"c": caso, "a": filas.OPERADORA},
        ).scalar_one()
    assert resultado == "ok"


def test_la_consola_ya_no_puede_mover_un_caso_a_mano(como: Como, sembrada: None) -> None:
    """El permiso que el ADR 035 revoca, y la razón de todo lo demás: con este `update`
    disponible, las seis funciones son una convención que cualquiera puede saltarse."""
    with como(CONSOLA) as conexion:
        _niega(conexion, "update cases set state = 'closed'")


def test_la_consola_no_puede_escribir_auditoria_a_mano(como: Como, sembrada: None) -> None:
    """La otra mitad: una auditoría que la consola puede escribir es una auditoría que puede
    decir que alguien hizo algo que no hizo."""
    with como(CONSOLA) as conexion:
        _niega(
            conexion,
            "insert into case_activities (case_id, action) select id, 'closed' from cases",
        )


def test_la_consola_no_puede_abrir_un_caso(como: Como, sembrada: None) -> None:
    """Abrir casos es del worker: un caso nace de evidencia, no de alguien que lo escribe."""
    with como(CONSOLA) as conexion:
        _niega(
            conexion,
            "insert into cases (id, opened_at, state, severity) values (:i, now(), 'open', 'info')",
            i=uuid4(),
        )


def test_la_consola_no_puede_mover_la_apertura_de_un_caso(como: Como, sembrada: None) -> None:
    """`opened_at` es cuándo ocurrió el hecho, no cuándo alguien lo miró. Si se pudiera
    editar, el tiempo de respuesta sería un número que la consola elige.

    Desde el ADR 035 esto es redundante —no tiene `update` sobre ninguna columna de `cases`—
    y se queda igual: el día que algo le devuelva la escritura, esta prueba es la que dice
    que `opened_at` no entra en el trato.
    """
    with como(CONSOLA) as conexion:
        _niega(conexion, "update cases set opened_at = now()")


def test_la_consola_asigna_el_conductor_de_un_turno(como: Como, sembrada: None) -> None:
    """La contracara del permiso de la ingesta: la asignación es trabajo de la consola."""
    with como(CONSOLA) as conexion:
        conexion.execute(text("update shifts set driver_ref = 'CC-9'"))


def test_la_consola_no_puede_cerrar_un_turno(como: Como, sembrada: None) -> None:
    with como(CONSOLA) as conexion:
        _niega(conexion, "update shifts set ended_at = now()")


# ------------------------------------------------------------------- el worker


def test_el_worker_abre_un_caso(como: Como, sembrada: None) -> None:
    """Las tres escrituras de una apertura, en la misma transacción que el worker usa: el
    caso, el evento que lo abrió y la anotación de auditoría.

    La anotación es la que ejercita el `grant usage on sequence`: `case_activities.id` es
    un `bigserial`, y sin permiso sobre su secuencia el `insert` falla aunque la tabla esté
    concedida. Es la clase de detalle que no se ve leyendo la política.
    """
    with como(WORKER) as conexion:
        turno = conexion.execute(text("select id from shifts limit 1")).scalar_one()
        evento = conexion.execute(text("select event_id from events limit 1")).scalar_one()
        identificador = uuid4()
        conexion.execute(
            text(
                "insert into cases (id, opened_at, state, severity, shift_id, sla_due_at) "
                "values (:i, :t, 'open', 'critical', :s, :t)"
            ),
            {"i": identificador, "t": filas.AHORA, "s": turno},
        )
        conexion.execute(
            text("insert into case_events (case_id, event_id) values (:c, :e)"),
            {"c": identificador, "e": evento},
        )
        conexion.execute(
            text("insert into case_activities (case_id, action) values (:c, 'opened')"),
            {"c": identificador},
        )


def test_el_worker_escala_un_caso(como: Como, sembrada: None) -> None:
    """Agravar la severidad y apretar el plazo es automático —sale de contar eventos— y por
    eso el worker puede hacerlo sin que nadie lo apruebe."""
    with como(WORKER) as conexion:
        conexion.execute(text("update cases set severity = 'critical', sla_due_at = now()"))


def test_el_worker_no_puede_resolver_un_caso(como: Como, sembrada: None) -> None:
    """La frontera del ADR 030: el worker abre y agrava, las personas cierran. Un caso que
    se cierra solo es un caso que nadie atendió."""
    with como(WORKER) as conexion:
        _niega(conexion, "update cases set resolved_at = now()")


def test_el_worker_cierra_por_vencimiento_lo_que_no_puede_resolver(
    motor: Engine, como: Como, sembrada: None
) -> None:
    """La prueba de arriba y ésta son la misma decisión vista por los dos lados.

    `update cases set resolved_at` se niega, y la misma escritura pasa cuando va por una
    función que sólo la hace sobre un caso que nadie tocó en doce horas (ADR 031). El
    privilegio está sobre la operación y no sobre la columna, que es la única forma que
    tiene Postgres de restringir **valores**: con los tres grants, el worker podría resolver
    cualquier caso con cualquier código.
    """
    with motor.begin() as administrador:
        administrador.execute(text("update cases set sla_due_at = now() - interval '2 days'"))
        caso = administrador.execute(text("select id from cases")).scalar_one()

    with como(WORKER) as conexion:
        cerrado = conexion.execute(
            text("select swq_cerrar_caso_por_vencimiento(:c, now() - interval '1 day')"),
            {"c": caso},
        ).scalar_one()

    assert cerrado is True
    with motor.connect() as administrador:
        estado = administrador.execute(text("select state, resolution_code from cases")).one()
    assert estado.state == "auto_closed"
    assert estado.resolution_code == "expired"


def test_el_worker_no_puede_asignar_un_caso(como: Como, sembrada: None) -> None:
    with como(WORKER) as conexion:
        _niega(conexion, "update cases set assigned_to = 'ana'")


def test_el_worker_no_puede_inventar_un_evento(como: Como, sembrada: None) -> None:
    """El worker lee evidencia y escribe conclusiones. Si pudiera escribir evidencia, la
    conclusión podría fabricar su propia causa."""
    with como(WORKER) as conexion:
        _niega(
            conexion,
            "insert into events (event_id, device_id, seq, schema_version, occurred_at, "
            "uptime_ms, detector_version, thresholds_version, kind, family, severity, "
            "payload) values (:e, :d, 9, '1.0', :t, 1, '0.1.0', '0.1.0', 'heartbeat', "
            "'health', 'info', '{\"kind\": \"heartbeat\"}'::jsonb)",
            e=uuid4(),
            d=filas.EQUIPO,
            t=filas.AHORA,
        )


def test_el_worker_resuelve_la_referencia_del_conductor(como: Como, sembrada: None) -> None:
    """El único rol con `update (driver_id) on shifts`: pasar de `driver_ref` a la llave es
    mecánico, y el ADR 029 explica por qué eso no contradice el reparto del ADR 024."""
    with como(WORKER) as conexion:
        conductor = conexion.execute(text("select id from drivers limit 1")).scalar_one()
        conexion.execute(text("update shifts set driver_id = :c"), {"c": conductor})


def test_el_worker_no_puede_cerrar_un_turno(como: Como, sembrada: None) -> None:
    """Cerrar un turno es un hecho del equipo, y lo reporta la ingesta."""
    with como(WORKER) as conexion:
        _niega(conexion, "update shifts set ended_at = now()")


def test_el_worker_no_puede_cambiar_la_referencia_del_conductor(como: Como, sembrada: None) -> None:
    """Resolver una referencia no es elegirla: quién maneja lo dice la consola."""
    with como(WORKER) as conexion:
        _niega(conexion, "update shifts set driver_ref = 'CC-9'")


def test_el_worker_marca_una_fila_del_outbox_como_publicada(
    como: Como, motor: Engine, sembrada: None
) -> None:
    with motor.begin() as administrador:
        filas.aviso(administrador)
    with como(WORKER) as conexion:
        conexion.execute(text("update outbox set published_at = now(), attempts = 1"))


def test_el_worker_no_puede_poner_cosas_en_el_outbox(como: Como, sembrada: None) -> None:
    """Quien lee la cola no la llena. El worker que pudiera encolar podría darse trabajo a
    sí mismo, y un bug de reintentos dejaría de ser un bug para volverse un bucle."""
    with como(WORKER) as conexion:
        _niega(conexion, "insert into outbox (topic) values ('event_ingested')")


def test_el_worker_no_puede_borrar_una_fila_del_outbox(
    como: Como, motor: Engine, sembrada: None
) -> None:
    """La fila publicada se queda: es el registro de qué se procesó y cuándo. La limpieza
    la hace la retención, no el lazo."""
    with motor.begin() as administrador:
        filas.aviso(administrador)
    with como(WORKER) as conexion:
        _niega(conexion, "delete from outbox")


def test_el_worker_no_lee_la_telemetria(como: Como, sembrada: None) -> None:
    """Agrupar detecciones en casos no necesita saber por dónde pasó el camión."""
    with como(WORKER) as conexion:
        _niega(conexion, "select count(*) from telemetry_samples")


def test_ningun_servicio_puede_borrar_un_evento(como: Como, sembrada: None) -> None:
    for rol in ROLES:
        with como(rol) as conexion:
            _niega(conexion, "delete from events")
