# platform

**Qué vive aquí:** los servicios de servidor. `shared/` es el andamiaje común, `ingest_api/` recibe de los
equipos, `ops_api/` sirve a la consola, `worker/` agrupa eventos en casos y calcula agregados.

**Qué no:** lógica de detección. El servidor nunca decide si alguien está dormido: eso ya viene decidido.
