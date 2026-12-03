/**
 * Conformidad de TypeScript contra el mismo corpus dorado que lee Python.
 *
 * Son los mismos archivos a propósito. Si cada lenguaje tuviera sus propios ejemplos,
 * «los tres hablan del mismo contrato» sería una intención; leyendo los mismos, es una
 * afirmación que se puede romper.
 *
 * Lo que se prueba acá es lo que le toca a la consola, que **consume** eventos ya
 * validados por el servidor: que los tipos compilen contra eventos reales y que el
 * esquema publicado acepte todo lo válido. Las reglas que cruzan campos no son su
 * trabajo, y los archivos dicen cuáles son.
 */

import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import Ajv2020, { type ValidateFunction } from "ajv/dist/2020.js";
import addFormats from "ajv-formats";
import { describe, expect, it } from "vitest";
import type { EventPayload, SwqEvent } from "../src/contrato.js";
import { esTipoConocido, TIPOS_DE_EVENTO } from "../src/index.js";

const RAIZ = join(fileURLToPath(new URL(".", import.meta.url)), "..", "..");
const GOLDEN = join(RAIZ, "golden");

const leer = <T>(ruta: string): T => JSON.parse(readFileSync(ruta, "utf-8")) as T;

const archivos = (carpeta: string): string[] => {
  const rutas = readdirSync(join(GOLDEN, carpeta))
    .filter((nombre) => nombre.endsWith(".json"))
    .sort()
    .map((nombre) => join(GOLDEN, carpeta, nombre));
  // Una carpeta vacía pasaría todas las pruebas de abajo sin ejecutar ninguna.
  expect(rutas.length).toBeGreaterThan(0);
  return rutas;
};

const nombre = (ruta: string): string => ruta.split("/").slice(-1)[0] ?? ruta;

type CasoInvalido = { motivo: string; capa: "estructural" | "semantico"; evento: unknown };

const VALIDOS = archivos("validos");
const INVALIDOS = archivos("invalidos");
const DESCONOCIDOS = archivos("desconocidos");

/**
 * `strict: false` porque Pydantic emite la palabra clave `discriminator`, que ajv no
 * implementa con `mapping`. Sin el discriminador ajv prueba las 17 ramas del `oneOf`, que
 * es más lento y da peores mensajes, pero acepta y rechaza exactamente lo mismo: cada rama
 * fija su `kind` con `const`, así que nunca puede coincidir más de una.
 */
const validar: ValidateFunction = (() => {
  const esquema = leer<object>(join(RAIZ, "schema", "event.schema.json"));
  const ajv = new Ajv2020({ strict: false, allErrors: true });
  addFormats(ajv);
  return ajv.compile(esquema);
})();

const acepta = (evento: unknown): boolean => validar(evento) === true;

describe("eventos válidos", () => {
  for (const ruta of VALIDOS) {
    it(`${nombre(ruta)} lo acepta el esquema publicado`, () => {
      const evento = leer<unknown>(ruta);
      if (!acepta(evento)) throw new Error(JSON.stringify(validar.errors, null, 2));
    });
  }

  it("el corpus cubre los 17 tipos que declara el contrato", () => {
    const cubiertos = new Set(VALIDOS.map((ruta) => leer<SwqEvent>(ruta).payload.kind));
    expect([...cubiertos].sort()).toEqual([...TIPOS_DE_EVENTO].sort());
  });

  it("la vuelta por JSON no cambia nada", () => {
    for (const ruta of VALIDOS) {
      const evento = leer<SwqEvent>(ruta);
      expect(JSON.parse(JSON.stringify(evento))).toEqual(evento);
    }
  });
});

describe("eventos inválidos", () => {
  for (const ruta of INVALIDOS) {
    const caso = leer<CasoInvalido>(ruta);

    it(`${nombre(ruta)} (${caso.capa})`, () => {
      // Esta es la prueba que mantiene honesta la frontera entre capas. Un `estructural`
      // que el esquema deje pasar es una grieta real. Un `semantico` que el esquema
      // rechace significa que la regla sí era expresable y está de más en el código.
      expect(acepta(caso.evento)).toBe(caso.capa === "semantico");
    });
  }
});

describe("tipos desconocidos", () => {
  for (const ruta of DESCONOCIDOS) {
    const caso = leer<{ motivo: string; evento: { payload: { kind: string } } }>(ruta);

    it(`${nombre(ruta)} se reconoce como desconocido sin romper nada`, () => {
      expect(acepta(caso.evento)).toBe(false);
      expect(esTipoConocido(caso.evento.payload.kind)).toBe(false);
    });
  }
});

/**
 * La prueba de que TypeScript compila *contra* el contrato y no sólo al lado de él.
 *
 * El `switch` es exhaustivo: la rama `default` asigna a `never`, así que agregar un tipo
 * al contrato y regenerar los tipos rompe la compilación acá hasta que alguien decida qué
 * hace la consola con el tipo nuevo. Es el equivalente en TypeScript de obligar a escribir
 * el ejemplo de oro: un tipo que nadie decidió cómo mostrar no entra gratis.
 */
const etiquetar = (payload: EventPayload): string => {
  switch (payload.kind) {
    case "prolonged_eye_closure":
      return `ojo cerrado ${payload.closure_ms} ms`;
    case "perclos_high":
      return `PERCLOS ${payload.perclos} sobre ${payload.threshold}`;
    case "drowsiness_detected":
      return `somnolencia ${payload.level}`;
    case "gaze_off_road":
      return `mirada ${payload.direction}`;
    case "monitoring_state_changed":
      return `monitoreo ${payload.from_state} → ${payload.to_state}`;
    case "alert_raised":
      return `alerta ${payload.level}`;
    case "alert_escalated":
      return `alerta escalada a ${payload.to_level}`;
    case "alert_acknowledged":
      return `alerta reconocida por ${payload.method}`;
    case "alert_timeout":
      return "alerta sin respuesta";
    case "alert_delivery_failed":
      return `alerta no entregada: ${payload.reason}`;
    case "shift_start":
      return `turno inicia (${payload.method})`;
    case "shift_end":
      return `turno termina (${payload.reason})`;
    case "trip_start":
      return "viaje inicia";
    case "trip_end":
      return `viaje de ${payload.distance_km} km, ${payload.monitored_distance_km} monitoreados`;
    case "odometer_sample":
      return `odómetro ${payload.odometer_km} km`;
    case "heartbeat":
      return `latido, ${payload.pending_events} pendientes`;
    case "device_fault":
      return `falla ${payload.fault}`;
    default: {
      const noDeberiaExistir: never = payload;
      throw new Error(`tipo sin manejar: ${JSON.stringify(noDeberiaExistir)}`);
    }
  }
};

describe("el compilador obliga a cubrir los 17 tipos", () => {
  it("cada evento válido se puede etiquetar", () => {
    for (const ruta of VALIDOS) {
      expect(etiquetar(leer<SwqEvent>(ruta).payload)).toBeTruthy();
    }
  });
});
