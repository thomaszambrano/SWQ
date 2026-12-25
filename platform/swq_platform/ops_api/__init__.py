"""`ops-api`: lo que ve y toca la gente que atiende, el reverso exacto de `ingest-api`.

Del otro lado de la ingesta hay aparatos en cabinas ajenas; de este lado hay operadores de
una central. Eso invierte casi todas las reglas del otro servicio, y las tres que importan
salen de la misma política de permisos (`db/permisos.py`):

- **Lee casi todo y no puede escribir evidencia.** La consola no tiene `insert` sobre
  `events`: ni una fila. Un evento es lo que dijo un equipo, y si la consola pudiera
  escribirlo, una detección dejaría de ser prueba de que algo pasó y pasaría a ser prueba
  de que alguien con la consola abierta dijo que pasó (ADR 012, hecho permiso de
  Postgres en el ADR 024).
- **Escribe casos, que es trabajo de personas.** Abrir y escalar lo hace el worker; tomar,
  reconocer y cerrar con motivo lo hace alguien, y queda en una auditoría append-only.
- **No ve los secretos de la flota.** `device_credentials` no aparece en sus permisos ni
  con `select`, porque ninguna pantalla lo necesita.

**Y hoy no tiene autenticación.** Está en la fase 4 del plan, delegada al Postgres
administrado, y mientras no exista, `crear()` se niega a armar la aplicación en producción
—ver `app.py` y el ADR 033—. Una consola sin autenticación en producción es la flota
entera, con nombres de conductores y placas, para quien encuentre el puerto. Fuera de
producción es una herramienta de desarrollo y ahí la ausencia no cuesta nada.

Para levantarlo:

    uvicorn --factory swq_platform.ops_api:crear

Con `--factory`, por la misma razón que en la ingesta: importar un módulo no puede exigir
que `SWQ_DATABASE_URL` ya esté puesta.
"""

from .app import ConsolaSinAutenticacion, crear

__all__ = ["ConsolaSinAutenticacion", "crear"]
