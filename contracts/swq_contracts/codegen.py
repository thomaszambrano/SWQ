"""Generación de los tipos de TypeScript y Kotlin desde el JSON Schema.

Por qué un generador propio y no `json-schema-to-typescript` más algo para Kotlin: el
esquema es nuestro y es regular —definiciones planas, enumeraciones de cadenas, una unión
discriminada por `kind`— y lo que hace falta en Kotlin es una forma muy concreta, la
`sealed interface` con `@JsonClassDiscriminator`, que los generadores genéricos no producen
bien. Dos herramientas externas en dos cadenas de herramientas distintas, para lograr algo
peor, no se paga.

El riesgo de un generador propio es que emita algo mal. La defensa es la que el plan ya
exigía: lo generado tiene que **compilar** y las pruebas de conformidad de cada lenguaje
tienen que pasar leyendo el mismo corpus dorado. Un error del generador rompe una prueba.
"""

import json
import re
from pathlib import Path
from typing import Any

RAIZ = Path(__file__).resolve().parent.parent

RUTA_ESQUEMA = RAIZ / "schema" / "event.schema.json"
RUTA_TS = RAIZ / "ts" / "src" / "contrato.ts"
RUTA_KOTLIN = (
    RAIZ / "kotlin" / "src" / "main" / "kotlin" / "co" / "swq" / "contracts" / "Contrato.kt"
)

PAQUETE_KOTLIN = "co.swq.contracts"

_AVISO = "Generado por contracts/swq_contracts/codegen.py. No editar a mano."

_ENTERO_DE_32_BITS = 2_147_483_647


# -----------------------------------------------------------------------------
# Lectura del esquema
# -----------------------------------------------------------------------------


def _esquema() -> dict[str, Any]:
    datos: dict[str, Any] = json.loads(RUTA_ESQUEMA.read_text(encoding="utf-8"))
    return datos


def _es_enumeracion(definicion: dict[str, Any]) -> bool:
    return "enum" in definicion


def _nombre_referido(referencia: str) -> str:
    return referencia.rsplit("/", 1)[-1]


def _sin_nulo(definicion: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    """Desarma el `anyOf: [T, null]` con el que Pydantic representa lo opcional."""
    opciones = definicion.get("anyOf")
    if not opciones:
        return definicion, False
    sin_nulo = [opcion for opcion in opciones if opcion.get("type") != "null"]
    if len(sin_nulo) != 1 or len(sin_nulo) == len(opciones):
        raise ValueError(f"anyOf que este generador no entiende: {definicion}")
    return sin_nulo[0], True


def _campos(definicion: dict[str, Any]) -> list[tuple[str, dict[str, Any], bool]]:
    """Los campos de un objeto, con su obligatoriedad ya resuelta.

    Una propiedad con `const` es el discriminante, y siempre es obligatoria aunque el
    esquema la deje fuera de `required` por tener valor por defecto.
    """
    obligatorios = set(definicion.get("required", ()))
    salida = []
    for nombre, propiedad in definicion["properties"].items():
        obligatorio = nombre in obligatorios or "const" in propiedad
        salida.append((nombre, propiedad, obligatorio))
    return salida


def _mapa_de_tipos(esquema: dict[str, Any]) -> dict[str, str]:
    """`kind` → nombre de la definición, desde el discriminador del sobre."""
    mapeo: dict[str, str] = esquema["properties"]["payload"]["discriminator"]["mapping"]
    return {tag: _nombre_referido(ref) for tag, ref in mapeo.items()}


# -----------------------------------------------------------------------------
# Comentarios
# -----------------------------------------------------------------------------


def _bloque_de_comentario(texto: str | None, sangria: str = "") -> list[str]:
    if not texto:
        return []
    lineas = [f"{sangria}/**"]
    for linea in texto.splitlines():
        lineas.append(f"{sangria} * {linea}".rstrip())
    lineas.append(f"{sangria} */")
    return lineas


# -----------------------------------------------------------------------------
# TypeScript
# -----------------------------------------------------------------------------

_TIPOS_TS = {"string": "string", "integer": "number", "number": "number", "boolean": "boolean"}


def _tipo_ts(propiedad: dict[str, Any]) -> str:
    propiedad, nulable = _sin_nulo(propiedad)
    if "discriminator" in propiedad:
        base = "EventPayload"
    elif "const" in propiedad:
        base = json.dumps(propiedad["const"])
    elif "$ref" in propiedad:
        base = _nombre_referido(propiedad["$ref"])
    elif propiedad.get("type") == "array":
        base = f"{_tipo_ts(propiedad['items'])}[]"
    elif propiedad.get("type") in _TIPOS_TS:
        base = _TIPOS_TS[propiedad["type"]]
    else:
        raise ValueError(f"propiedad que este generador no entiende: {propiedad}")
    return f"{base} | null" if nulable else base


def _enumeracion_ts(nombre: str, definicion: dict[str, Any]) -> list[str]:
    valores = " | ".join(json.dumps(valor) for valor in definicion["enum"])
    return [
        *_bloque_de_comentario(definicion.get("description")),
        f"export type {nombre} = {valores};",
        "",
    ]


def _interfaz_ts(nombre: str, definicion: dict[str, Any]) -> list[str]:
    lineas = [
        *_bloque_de_comentario(definicion.get("description")),
        f"export interface {nombre} {{",
    ]
    for campo, propiedad, obligatorio in _campos(definicion):
        lineas += _bloque_de_comentario(propiedad.get("description"), "  ")
        interrogacion = "" if obligatorio else "?"
        lineas.append(f"  {campo}{interrogacion}: {_tipo_ts(propiedad)};")
    lineas += ["}", ""]
    return lineas


def generar_ts() -> str:
    esquema = _esquema()
    definiciones: dict[str, Any] = esquema["$defs"]
    tipos = _mapa_de_tipos(esquema)

    lineas = [
        "// " + _AVISO,
        "//",
        "// La consola consume eventos que el servidor ya validó, así que acá los tipos son",
        "// para que el compilador impida leer un campo que no existe. La validación en sí",
        "// vive en las pruebas, contra el esquema publicado.",
        "",
    ]

    for nombre in sorted(definiciones):
        if _es_enumeracion(definiciones[nombre]):
            lineas += _enumeracion_ts(nombre, definiciones[nombre])

    for nombre in sorted(definiciones):
        if not _es_enumeracion(definiciones[nombre]):
            lineas += _interfaz_ts(nombre, definiciones[nombre])

    union = "\n  | ".join(tipos[tag] for tag in sorted(tipos))
    lineas += [
        "/** Unión discriminada por `kind`. */",
        f"export type EventPayload =\n  | {union};",
        "",
        "/** Los `kind` que este contrato conoce, para el reparto en la consola. */",
        "export const TIPOS_DE_EVENTO = [",
        *(f"  {json.dumps(tag)}," for tag in sorted(tipos)),
        "] as const;",
        "",
        "export type TipoDeEvento = (typeof TIPOS_DE_EVENTO)[number];",
        "",
        *_interfaz_ts("SwqEvent", esquema),
    ]
    return "\n".join(lineas).rstrip() + "\n"


# -----------------------------------------------------------------------------
# Kotlin
# -----------------------------------------------------------------------------

_TIPOS_KOTLIN = {"string": "String", "number": "Double", "boolean": "Boolean"}


def _nombre_kotlin(campo: str) -> str:
    cabeza, *resto = campo.split("_")
    return cabeza + "".join(parte.capitalize() for parte in resto)


def _constante_kotlin(valor: str) -> str:
    return re.sub(r"[^A-Z0-9]+", "_", valor.upper())


def _tipo_kotlin(propiedad: dict[str, Any]) -> str:
    propiedad, nulable = _sin_nulo(propiedad)
    if "discriminator" in propiedad:
        base = "Payload"
    elif "$ref" in propiedad:
        base = _nombre_referido(propiedad["$ref"])
    elif propiedad.get("type") == "array":
        base = f"List<{_tipo_kotlin(propiedad['items'])}>"
    elif propiedad.get("type") == "integer":
        # Sin un máximo declarado, o con uno que no cabe en 32 bits, va Long. `uptime_ms`
        # en Int se desborda a los 24,8 días de encendido, y un equipo en una cabina no se
        # apaga por meses: sería un desbordamiento silencioso en el campo que reconstruye
        # el orden de los eventos.
        maximo = propiedad.get("maximum")
        base = "Int" if isinstance(maximo, int) and maximo <= _ENTERO_DE_32_BITS else "Long"
    elif propiedad.get("type") in _TIPOS_KOTLIN:
        base = _TIPOS_KOTLIN[propiedad["type"]]
    else:
        raise ValueError(f"propiedad que este generador no entiende: {propiedad}")
    return f"{base}?" if nulable else base


def _enumeracion_kotlin(nombre: str, definicion: dict[str, Any]) -> list[str]:
    lineas = [
        *_bloque_de_comentario(definicion.get("description")),
        "@Serializable",
        f"enum class {nombre} {{",
    ]
    for valor in definicion["enum"]:
        lineas.append(f'    @SerialName("{valor}") {_constante_kotlin(valor)},')
    lineas += ["}", ""]
    return lineas


def _clase_kotlin(
    nombre: str, definicion: dict[str, Any], tag: str | None, discriminante: str
) -> list[str]:
    lineas = [*_bloque_de_comentario(definicion.get("description")), "@Serializable"]
    if tag is not None:
        # kotlinx escribe y lee el discriminante por su cuenta: declarar `kind` como
        # propiedad además choca con él.
        lineas.append(f'@SerialName("{tag}")')
    lineas.append(f"data class {nombre}(")

    for campo, propiedad, obligatorio in _campos(definicion):
        if campo == discriminante and tag is not None:
            continue
        lineas += _bloque_de_comentario(propiedad.get("description"), "    ")
        lineas.append(f'    @SerialName("{campo}")')
        if "const" in propiedad:
            # Una constante que no es el discriminante —`schema_version`— sí viaja, y con
            # su valor por defecto: así construir un evento no obliga a repetirla.
            tipo, defecto = _TIPOS_KOTLIN[propiedad["type"]], f" = {json.dumps(propiedad['const'])}"
        else:
            tipo = _tipo_kotlin(propiedad)
            defecto = "" if obligatorio else " = null"
            if not obligatorio and not tipo.endswith("?"):
                tipo += "?"
        lineas.append(f"    val {_nombre_kotlin(campo)}: {tipo}{defecto},")

    lineas.append(") : Payload" if tag is not None else ")")
    lineas.append("")
    return lineas


def generar_kotlin() -> str:
    esquema = _esquema()
    definiciones: dict[str, Any] = esquema["$defs"]
    tipos = _mapa_de_tipos(esquema)
    tag_de = {definicion: tag for tag, definicion in tipos.items()}
    discriminante: str = esquema["properties"]["payload"]["discriminator"]["propertyName"]

    lineas = [
        "// " + _AVISO,
        "//",
        "// El equipo produce eventos, así que acá lo que importa es que lo que serialice sea",
        "// exactamente lo que el servidor espera. Las reglas que cruzan campos no están: las",
        "// garantiza el detector al construir el evento, y el servidor al recibirlo.",
        "",
        f"package {PAQUETE_KOTLIN}",
        "",
        "import kotlinx.serialization.ExperimentalSerializationApi",
        "import kotlinx.serialization.SerialName",
        "import kotlinx.serialization.Serializable",
        "import kotlinx.serialization.json.JsonClassDiscriminator",
        "",
    ]

    for nombre in sorted(definiciones):
        if _es_enumeracion(definiciones[nombre]):
            lineas += _enumeracion_kotlin(nombre, definiciones[nombre])

    lineas += [
        "/** Unión discriminada por `kind`, que es el campo que kotlinx escribe y lee solo. */",
        "@OptIn(ExperimentalSerializationApi::class)",
        "@Serializable",
        '@JsonClassDiscriminator("kind")',
        "sealed interface Payload",
        "",
    ]

    for nombre in sorted(definiciones):
        if not _es_enumeracion(definiciones[nombre]):
            lineas += _clase_kotlin(nombre, definiciones[nombre], tag_de[nombre], discriminante)

    lineas += [
        "/** Los `kind` que este contrato conoce. */",
        "val TIPOS_DE_EVENTO: List<String> = listOf(",
        *(f'    "{tag}",' for tag in sorted(tipos)),
        ")",
        "",
        *_clase_kotlin("SwqEvent", esquema, None, discriminante),
    ]
    return "\n".join(lineas).rstrip() + "\n"


# -----------------------------------------------------------------------------
# Escritura
# -----------------------------------------------------------------------------


def escribir() -> list[Path]:
    escritos = []
    for ruta, contenido in ((RUTA_TS, generar_ts()), (RUTA_KOTLIN, generar_kotlin())):
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_text(contenido, encoding="utf-8")
        escritos.append(ruta)
    return escritos


def main() -> int:
    for ruta in escribir():
        print(ruta)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
