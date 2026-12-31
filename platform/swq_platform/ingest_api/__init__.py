"""`ingest-api`: lo único de todo el sistema que los equipos pueden tocar.

Es el servicio con el límite de confianza más tenso del proyecto: del otro lado hay
aparatos en cabinas ajenas, con firmware viejo, relojes desviados y red mala, y cualquiera
de ellos puede estar en manos de quien no debería. De ahí salen las reglas que lo separan
de `ops-api`:

- **Escribe, casi no lee.** Sus permisos en Postgres no incluyen `cases` ni para
  seleccionar (ADR 024): un equipo comprometido no puede enterarse de nada que no haya
  mandado él.
- **La identidad sale de la credencial, nunca del cuerpo.** El `device_id` del sobre viaja
  para poder auditar a un equipo que afirma ser otro, y se compara contra la credencial
  (ADR 005).
- **Un tipo desconocido se guarda crudo; un tipo conocido con datos inválidos se rechaza.**
  Es la regla de `swq_contracts.ingest`, y confundir las dos cosas es cómo «tolerante a
  versiones» se convierte en «no valida nada».

Para levantarlo:

    uvicorn --factory swq_platform.ingest_api:crear

Con `--factory`, porque la aplicación se arma llamando a una función y no existe al
importar el módulo: importar no puede exigir que `SWQ_DATABASE_URL` ya esté puesta.
"""

from .app import crear

__all__ = ["crear"]
