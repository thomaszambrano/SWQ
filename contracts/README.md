# contracts

**Qué vive aquí:** el contrato de eventos, fuente única de verdad. Modelos Pydantic, el JSON Schema que
exportan y los tipos de TypeScript y Kotlin generados desde él.

**Qué no:** lógica de negocio, acceso a base de datos, nada que dependa de un servicio. Este paquete lo
importan todos los demás, así que no puede importar a ninguno.

## El mapa

| Ruta | Qué es |
|---|---|
| `swq_contracts/` | La fuente: enumeraciones, los 17 payloads, el sobre, la ingesta y los generadores |
| `schema/event.schema.json` | Generado. El esquema publicado, que es lo que consume quien no es nosotros |
| `ts/` | Generado más pruebas. Paquete de pnpm con los tipos de la consola |
| `kotlin/` | Generado más pruebas. Módulo Gradle de JVM puro, sin SDK de Android |
| `golden/` | El corpus, escrito a mano. Lo leen las pruebas de los tres lenguajes |
| `tests/` | Conformidad en Python, y la guarda contra el desfase de lo generado |

## Regenerar

```bash
uv run python -m swq_contracts.schema    # el JSON Schema
uv run python -m swq_contracts.codegen   # los tipos de TypeScript y Kotlin
```

Nada de lo generado se edita a mano. Hay pruebas que comparan lo versionado contra lo que produce el
generador, y CI regenera y falla si el árbol cambia.

## Probar los tres lenguajes

```bash
uv run pytest contracts                           # Python
pnpm --filter @swq/contracts test                 # TypeScript
cd contracts/kotlin && ./gradlew test             # Kotlin
```

## El corpus

Tres carpetas, y las tres importan por una razón distinta:

- `validos/` — 20 eventos que cubren los 17 tipos. Una prueba falla si un tipo no tiene ejemplo, así que
  agregar un tipo al contrato obliga a escribir el ejemplo.
- `invalidos/` — 21 casos, cada uno con su `motivo` y su `capa`. `estructural` significa que el JSON
  Schema lo atrapa, y por lo tanto también la consola; `semantico` significa que sólo lo atrapa el
  servidor, porque la regla compara dos campos y eso no se puede escribir en JSON Schema. Una prueba
  verifica que la capa declarada sea cierta.
- `desconocidos/` — eventos de un firmware más nuevo que este contrato. Se conservan crudos e íntegros,
  nunca se descartan: la evidencia de un siniestro no se puede perder por una diferencia de versión.

Los archivos están escritos a mano a propósito. Si se generaran desde los modelos, sólo probarían el
generador.
