# contracts

**Qué vive aquí:** el contrato de eventos, fuente única de verdad. Modelos Pydantic, el JSON Schema que
exportan y los generadores de tipos para TypeScript y Kotlin.

**Qué no:** lógica de negocio, acceso a base de datos, nada que dependa de un servicio. Este paquete lo
importan todos los demás, así que no puede importar a ninguno.
