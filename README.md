# SWQ — Seguridad vial para flotas

Software de seguridad vial para flotas de transporte. Un equipo Android fijo en cabina, con cámara
infrarroja, detecta fatiga y distracción sin subir video; los eventos se agrupan en **casos** que una
persona atiende, cierra y cuyo tiempo de respuesta se mide.

No es una pantalla con alertas. Es un sistema de casos alimentado por un detector medible.

## Documentos

| Documento | Qué responde |
|---|---|
| [docs/CONTEXTO.md](docs/CONTEXTO.md) | De dónde venimos: el proyecto anterior, qué falló y qué se rescata |
| [docs/ARQUITECTURA.md](docs/ARQUITECTURA.md) | Qué se construye y por qué, capa por capa, con las alternativas descartadas |
| [docs/PLAN.md](docs/PLAN.md) | En qué orden, por fases, hasta el MVP |
| [docs/PLAN_ML_DETECCION.md](docs/PLAN_ML_DETECCION.md) | Cómo se construye y se mide la parte de ML del detector |
| [docs/DATASETS.md](docs/DATASETS.md) | Qué dataset es cada uno, qué permite su licencia y el estado de cada solicitud |
| [docs/ESTADO.md](docs/ESTADO.md) | Dónde vamos hoy y cuál es la siguiente tarea |

Quien llegue nuevo (persona o sesión de Claude Code) debería leer `ESTADO.md` primero y de ahí saltar
a lo que necesite.

## Estado

Fase 0 del plan: cimientos. Todavía no hay código de producto.

## Principios que mandan sobre las decisiones técnicas

1. El evento es un hecho inmutable con dueño, no un estado de pantalla.
2. Nada se pierde: el equipo guarda hasta que el servidor confirma, y el servidor es idempotente.
3. Toda detección es medible: cada evento viaja con la versión del detector y de los umbrales.
4. La identidad es del equipo, no de la persona.
5. El video no sale del equipo. Sale la métrica.

## Nota sobre secretos

Nunca entran al repositorio: ni `.env`, ni llaves `.pem`, ni credenciales de ningún tipo.
El `.gitignore` los excluye y CI corre un escáner que falla el build si alguno se cuela.
