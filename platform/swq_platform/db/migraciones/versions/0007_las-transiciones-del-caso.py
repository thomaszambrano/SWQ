"""Las transiciones del caso, como funciones, y la consola sin `update` sobre `cases`.

Revision ID: 0007
Revises: 0006

Es el ADR 035 vuelto esquema, y es la forma de la 0005 repetida seis veces: el privilegio
pegado a una operacion y no a una columna.

Hasta aqui la consola tenia `update` sobre nueve columnas de `cases` e `insert` sobre
`case_activities`. Con eso, una maquina de estados escrita en Python es una convencion:
cualquier `update cases set state = 'closed'` la salta, y nada obliga a que la fila de
auditoria se escriba. Esta migracion cambia el reparto: se crean seis funciones
`security definer` —una por transicion— y se le quita a la consola todo lo que no sea
`select` sobre `cases`, `case_events` y `case_activities`. A partir de aqui, lo unico que la
consola puede hacerle a un caso es moverlo por el grafo dejando su nombre en cada paso.

Las dos reglas del criterio de salida de la fase 3 quedan asi:

- **No se puede cerrar sin motivo.** No hay ninguna validacion que lo compruebe: `closed`
  solo se alcanza desde `resolved`, y a `resolved` no se llega sin `resolution_code`. Es el
  grafo, y por eso no hay donde olvidarlo.
- **Ni asignado a dos personas.** `swq_asignar_caso` recibe a quien estaba asignado segun la
  pantalla, bloquea la fila con `for update` y se niega si la base dice otra cosa. Dos clics
  simultaneos se serializan y el segundo recibe `otro-dueno`.

Tres detalles de forma:

- **Devuelven texto y no booleano.** La 0005 devolvia `true`/`false` porque habia una sola
  razon posible para el `false`. Aqui hay cinco, y la consola tiene que distinguir un 404 de
  un 409 de un 422.
- **El actor se verifica adentro.** La sesion ya lo garantiza, pero la funcion es el limite
  de confianza: si `ops-api` esta comprometido, lo unico que lo separa de escribir auditoria
  con el nombre de cualquiera es lo que la funcion compruebe.
- **`released` entra al vocabulario de la auditoria.** Devolver un caso a la cola es una
  accion distinta de las nueve que habia, y la restriccion de `case_activities.action` se
  ensancha para admitirla. Ninguna fila existente cambia.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CONSOLA = "swq_console"
INGESTA = "swq_ingest"

REVOCACIONES: dict[str, dict[str, tuple[str, ...]]] = {
    CONSOLA: {
        "cases": ("insert", "update"),
        "case_events": ("insert",),
        "case_activities": ("insert",),
    }
}
"""Lo que esta migracion **quita**, que es la otra mitad de lo que congela una migracion.

La prueba de totalidad arma la politica aplicando en orden lo que cada migracion concedio y
lo que cada migracion revoco; sin esta copia, la 0002 seguiria diciendo que la consola
escribe casos y `db/permisos.py` diria que no.

El `insert` sobre `cases` y sobre `case_events` nunca se uso: los casos los abre el worker y
la evidencia la engancha el worker. Se van con los otros dos porque un permiso que esta es
un permiso que algun dia se usa."""

COLUMNAS_RESTITUIDAS: dict[tuple[str, str, str], tuple[str, ...]] = {
    (CONSOLA, "cases", "update"): (
        "state",
        "severity",
        "assigned_to",
        "acknowledged_at",
        "resolved_at",
        "sla_due_at",
        "resolution_code",
        "cause",
        "notes",
    )
}
"""Las nueve columnas de `cases` que la consola podia escribir, y que ahora no escribe.

Estan aqui por el `downgrade`: revocar `update` sobre una tabla revoca tambien los permisos
por columna, y volverlos a conceder sobre la tabla entera seria devolver mas de lo que habia.
Un `downgrade` que amplia un permiso es peor que no tener `downgrade`."""

COLUMNAS_ACTUALIZABLES_REVOCADAS: tuple[tuple[str, str], ...] = tuple(
    (rol, tabla) for rol, tabla, accion in COLUMNAS_RESTITUIDAS if accion == "update"
)
"""Lo que la prueba de totalidad tiene que borrar de `COLUMNAS_ACTUALIZABLES`."""

SECUENCIAS_REVOCADAS: dict[str, tuple[str, ...]] = {
    CONSOLA: ("case_activities_id_seq", "outbox_id_seq", "unknown_events_id_seq"),
    INGESTA: ("case_activities_id_seq",),
}
"""La 0002 concedio las tres secuencias a los dos roles de entonces sin mirar cual insertaba
donde, y esto lo arregla.

La consola se queda sin ninguna: dejo de insertar en la auditoria con esta migracion, y en
`unknown_events` y en `outbox` nunca inserto —tiene `select` sobre las dos—. La ingesta
pierde la de la auditoria, que tampoco uso nunca: no tiene `insert` sobre `case_activities`
ni lo tuvo. Un `usage` sobrante sobre una secuencia no deja escribir nada, pero deja gastar
identificadores, y una declaracion que dice de mas deja de servir para leerla."""

FIRMAS = (
    "swq_asignar_caso(uuid, text, text, text, text)",
    "swq_soltar_caso(uuid, text, text)",
    "swq_acusar_caso(uuid, text, text)",
    "swq_resolver_caso(uuid, text, text, text, text)",
    "swq_cerrar_caso(uuid, text, text)",
    "swq_anotar_caso(uuid, text, text)",
)

FUNCIONES: dict[str, tuple[str, ...]] = {firma: (CONSOLA,) for firma in FIRMAS}
"""La copia congelada de lo que esta migracion concedio. Solo la consola: el worker mueve
casos por su cuenta y el suyo ya es el `swq_cerrar_caso_por_vencimiento` de la 0005."""

RESTRICCION = "ck_case_activities_accion_conocida"
ACCIONES_AHORA = (
    "acknowledged",
    "assigned",
    "auto_closed",
    "closed",
    "event_added",
    "note_added",
    "opened",
    "released",
    "resolved",
    "severity_changed",
)
ACCIONES_ANTES = tuple(accion for accion in ACCIONES_AHORA if accion != "released")

_ACTOR_ACTIVO = """
    if not exists (
        select 1 from operators where operator_id = p_actor and revoked_at is null
    ) then
        return 'operador-invalido';
    end if;
"""
"""El actor tiene que existir y no estar revocado. La llave foranea atrapa al que no existe
—pero con un error de restriccion, no con una respuesta— y al revocado no lo atrapa nadie."""

_AUDITORIA = """
    insert into case_activities (case_id, actor, action, from_state, to_state, note)
    values (p_caso, p_actor, '{accion}', v_estado, '{destino}', p_nota);
"""

ASIGNAR = f"""
create or replace function swq_asignar_caso(
    p_caso uuid, p_actor text, p_a text, p_desde text, p_nota text
) returns text
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
declare
    v_estado text;
    v_dueno  text;
begin
{_ACTOR_ACTIVO}
    if not exists (
        select 1 from operators where operator_id = p_a and revoked_at is null
    ) then
        return 'operador-invalido';
    end if;

    select state, assigned_to into v_estado, v_dueno
      from cases where id = p_caso for update;
    if not found then
        return 'no-existe';
    end if;
    if v_estado not in ('open', 'assigned') then
        return 'estado-invalido';
    end if;
    if v_dueno is distinct from p_desde then
        return 'otro-dueno';
    end if;

    update cases set state = 'assigned', assigned_to = p_a where id = p_caso;
{_AUDITORIA.format(accion="assigned", destino="assigned")}
    return 'ok';
end;
$$
"""
"""`p_desde` es a quien creia la pantalla que estaba asignado, y el `for update` es lo que lo
hace valer: dos clics simultaneos sobre el mismo caso se serializan, el segundo lee el valor
que escribio el primero, no coincide con lo que esperaba y se niega. Sin el bloqueo, los dos
leerian `null` y los dos asignarian."""

SOLTAR = f"""
create or replace function swq_soltar_caso(
    p_caso uuid, p_actor text, p_nota text
) returns text
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
declare
    v_estado text;
begin
{_ACTOR_ACTIVO}
    select state into v_estado from cases where id = p_caso for update;
    if not found then
        return 'no-existe';
    end if;
    if v_estado not in ('assigned', 'acknowledged') then
        return 'estado-invalido';
    end if;

    update cases set state = 'open', assigned_to = null where id = p_caso;
{_AUDITORIA.format(accion="released", destino="open")}
    return 'ok';
end;
$$
"""
"""No exige ser el dueno: sin roles no hay a quien pedirle permiso, y que solo el dueno pueda
soltar deja los casos de quien se fue a su casa atrapados hasta que los cierre el barrido. Lo
que se elige es que la operacion sea visible, y por eso la fila de auditoria.

`acknowledged_at` no se borra. Alguien llamo, y devolver el caso a la cola no deshace la
llamada. Tiene un efecto deliberado: el barrido de la 0005 solo cierra casos con
`acknowledged_at is null`, asi que un caso atendido y devuelto no se cierra solo como si nadie
lo hubiera mirado."""

ACUSAR = f"""
create or replace function swq_acusar_caso(
    p_caso uuid, p_actor text, p_nota text
) returns text
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
declare
    v_estado text;
    v_dueno  text;
begin
{_ACTOR_ACTIVO}
    select state, assigned_to into v_estado, v_dueno
      from cases where id = p_caso for update;
    if not found then
        return 'no-existe';
    end if;
    if v_estado <> 'assigned' then
        return 'estado-invalido';
    end if;
    if v_dueno is distinct from p_actor then
        return 'otro-dueno';
    end if;

    update cases set state = 'acknowledged', acknowledged_at = now() where id = p_caso;
{_AUDITORIA.format(accion="acknowledged", destino="acknowledged")}
    return 'ok';
end;
$$
"""
"""El acuse si exige ser el dueno: dice "lo estoy atendiendo yo", y eso no lo puede decir
alguien por otro."""

RESOLVER = f"""
create or replace function swq_resolver_caso(
    p_caso uuid, p_actor text, p_codigo text, p_causa text, p_nota text
) returns text
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
declare
    v_estado text;
    v_dueno  text;
begin
{_ACTOR_ACTIVO}
    if p_codigo is null or p_codigo = 'expired' then
        return 'codigo-invalido';
    end if;

    select state, assigned_to into v_estado, v_dueno
      from cases where id = p_caso for update;
    if not found then
        return 'no-existe';
    end if;
    if v_estado not in ('open', 'assigned', 'acknowledged') then
        return 'estado-invalido';
    end if;
    if v_dueno is not null and v_dueno <> p_actor then
        return 'otro-dueno';
    end if;

    update cases
       set state = 'resolved',
           resolved_at = now(),
           resolution_code = p_codigo,
           cause = p_causa,
           assigned_to = coalesce(assigned_to, p_actor)
     where id = p_caso;
{_AUDITORIA.format(accion="resolved", destino="resolved")}
    return 'ok';
end;
$$
"""
"""Dos cosas que no se ven:

`expired` se rechaza porque es el codigo que escribe el barrido (ADR 031): un cierre humano
que dijera "vencio" seria un cierre humano disfrazado de abandono. Los demas codigos no se
enumeran aqui —la restriccion de la tabla ya lo hace, y una segunda copia del vocabulario es
una copia que se desincroniza.

Y resolver un caso `open` lo asigna al que lo resolvio. Una falsa alarma evidente no merece
dos clics, y asi `assigned_to` termina siendo siempre quien lo resolvio, que es la pregunta
que alguien le va a hacer a la tabla."""

CERRAR = f"""
create or replace function swq_cerrar_caso(
    p_caso uuid, p_actor text, p_nota text
) returns text
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
declare
    v_estado text;
begin
{_ACTOR_ACTIVO}
    select state into v_estado from cases where id = p_caso for update;
    if not found then
        return 'no-existe';
    end if;
    if v_estado <> 'resolved' then
        return 'estado-invalido';
    end if;

    update cases set state = 'closed' where id = p_caso;
{_AUDITORIA.format(accion="closed", destino="closed")}
    return 'ok';
end;
$$
"""
"""Aqui esta "no se puede cerrar sin motivo", y no esta escrito en ningun lado: el unico
estado desde el que se llega a `closed` es `resolved`, y a `resolved` no se llega sin codigo.
`resolved_at` no se toca —el caso se resolvio cuando se resolvio— y la columna sigue
cumpliendo la restriccion `un_caso_cerrado_tiene_cuando`."""

ANOTAR = """
create or replace function swq_anotar_caso(
    p_caso uuid, p_actor text, p_nota text
) returns text
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
declare
    v_estado text;
begin
    if not exists (
        select 1 from operators where operator_id = p_actor and revoked_at is null
    ) then
        return 'operador-invalido';
    end if;
    if p_nota is null or btrim(p_nota) = '' then
        return 'nota-vacia';
    end if;

    select state into v_estado from cases where id = p_caso;
    if not found then
        return 'no-existe';
    end if;

    insert into case_activities (case_id, actor, action, from_state, to_state, note)
    values (p_caso, p_actor, 'note_added', v_estado, v_estado, p_nota);
    return 'ok';
end;
$$
"""
"""La unica que no cambia el estado y la unica sin `for update`: no hay nada que proteger de
una escritura concurrente, y bloquear la fila del caso para escribir una nota serializaria a
dos personas que no se estorban. Se puede anotar un caso cerrado a proposito: la auditoria es
append-only y una nota tardia es informacion, no una correccion."""

CUERPOS = (ASIGNAR, SOLTAR, ACUSAR, RESOLVER, CERRAR, ANOTAR)


def _restringir(valores: tuple[str, ...]) -> None:
    lista = ", ".join(f"'{valor}'" for valor in sorted(valores))
    op.execute(f"alter table case_activities drop constraint {RESTRICCION}")
    op.execute(
        f"alter table case_activities add constraint {RESTRICCION} check (action in ({lista}))"
    )


def upgrade() -> None:
    _restringir(ACCIONES_AHORA)

    for cuerpo in CUERPOS:
        op.execute(cuerpo)
    for firma, roles in FUNCIONES.items():
        op.execute(f"revoke all on function {firma} from public")
        for rol in roles:
            op.execute(f"grant execute on function {firma} to {rol}")

    for rol, tablas in REVOCACIONES.items():
        for tabla, acciones in tablas.items():
            op.execute(f"revoke {', '.join(acciones)} on {tabla} from {rol}")
    for rol, secuencias in SECUENCIAS_REVOCADAS.items():
        for secuencia in secuencias:
            op.execute(f"revoke all on sequence {secuencia} from {rol}")


def downgrade() -> None:
    for rol, secuencias in SECUENCIAS_REVOCADAS.items():
        for secuencia in secuencias:
            op.execute(f"grant usage, select on sequence {secuencia} to {rol}")
    for rol, tablas in REVOCACIONES.items():
        for tabla, acciones in tablas.items():
            for accion in acciones:
                columnas = COLUMNAS_RESTITUIDAS.get((rol, tabla, accion))
                alcance = f" ({', '.join(columnas)})" if columnas else ""
                op.execute(f"grant {accion}{alcance} on {tabla} to {rol}")

    for firma in FUNCIONES:
        op.execute(f"drop function if exists {firma}")

    # La auditoria es append-only por trigger, asi que las filas `released` no se pueden
    # borrar con el trigger puesto; y con el trigger puesto tampoco se puede estrechar la
    # restriccion, porque esas filas la violarian. Volver atras cuesta esas filas: es el
    # unico lugar de este repositorio donde se borra auditoria, y esta escrito aqui para que
    # quien corra el `downgrade` sepa que lo esta haciendo.
    op.execute("alter table case_activities disable trigger case_activities_append_only")
    op.execute("delete from case_activities where action = 'released'")
    op.execute("alter table case_activities enable trigger case_activities_append_only")
    _restringir(ACCIONES_ANTES)
