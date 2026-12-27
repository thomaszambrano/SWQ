"""`ops-api`: lo que ve y toca la gente que atiende, el reverso exacto de `ingest-api`.

Del otro lado de la ingesta hay aparatos en cabinas ajenas; de este lado hay operadores de
una central. Eso invierte casi todas las reglas del otro servicio, y las cuatro que importan
salen de la misma política de permisos (`db/permisos.py`) y de quién tiene la llave:

- **Lee casi todo y no puede escribir evidencia.** La consola no tiene `insert` sobre
  `events`: ni una fila. Un evento es lo que dijo un equipo, y si la consola pudiera
  escribirlo, una detección dejaría de ser prueba de que algo pasó y pasaría a ser prueba
  de que alguien con la consola abierta dijo que pasó (ADR 012, hecho permiso de
  Postgres en el ADR 024).
- **Escribe casos, que es trabajo de personas.** Abrir y escalar lo hace el worker; tomar,
  reconocer y cerrar con motivo lo hace alguien, y queda en una auditoría append-only.
- **No ve los secretos de la flota.** `device_credentials` no aparece en sus permisos ni
  con `select`, porque ninguna pantalla lo necesita.
- **Tiene puerta, y la puerta es una fila de la base.** Un operador entra con su contraseña
  y recibe una sesión de doce horas; la sesión es un token opaco que se verifica contra la
  base, igual que el token de un equipo (ADR 027), y de ella sale el actor de cada cosa que
  toque. Está en `identidad.py` y en el ADR 034. Entre el ADR 033 y el 034, esta aplicación
  se negaba a arrancar en producción.

Lo que **no** tiene es autorización: un operador autenticado ve y atiende todo lo que la
consola ve y atiende. Es correcto para una flota y deja de serlo para dos, y ese día es una
decisión con su propio ADR.

Para levantarlo:

    uvicorn --factory swq_platform.ops_api:crear

Con `--factory`, por la misma razón que en la ingesta: importar un módulo no puede exigir
que `SWQ_DATABASE_URL` ya esté puesta.
"""

from .app import crear
from .identidad import Autenticado, Operador, dar_de_alta

__all__ = ["Autenticado", "Operador", "crear", "dar_de_alta"]
