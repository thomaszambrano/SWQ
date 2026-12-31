import { afterEach, describe, expect, it, vi } from "vitest";

import {
  consultaDeIndicadores,
  consultaDeLaCola,
  direccion,
  ESPERA_MAXIMA_MS,
  pedir,
} from "../src/ops/cliente";
import { ErrorDeOps } from "../src/ops/errores";

/**
 * El cliente se prueba con `fetch` suplantado y no contra `ops-api`: lo que hay que comprobar
 * acá es la forma de la petición y la traducción del error, y eso no necesita una base de
 * datos. Que la API conteste lo que dice que contesta ya lo prueban las 25 pruebas de
 * `platform/tests/test_indicadores.py` y las 32 de las transiciones, contra Postgres de verdad.
 */

afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

const respuesta = (cuerpo: unknown, estado = 200): Response =>
  new Response(JSON.stringify(cuerpo), {
    status: estado,
    headers: { "content-type": "application/json" },
  });

describe("consultaDeLaCola", () => {
  it("repite el parámetro en vez de juntar los valores con comas", () => {
    // `ops-api` declara `estado` y `severidad` como listas, y `?severidad=critical,warning` le
    // llegaría como un solo valor que no es ninguna de las dos severidades. Es el detalle que
    // se rompe la primera vez que alguien reescribe esto con un objeto plano.
    expect(consultaDeLaCola({ severidad: ["critical", "warning"] })).toBe(
      "?severidad=critical&severidad=warning",
    );
  });

  it("no manda nada cuando no hay filtros", () => {
    expect(consultaDeLaCola({})).toBe("");
  });

  it("pasa la llave de la página siguiente tal cual", () => {
    // Es un cursor opaco del ADR 032. Tocarlo —recortarlo, volverlo a codificar— es la forma
    // de recibir un 422 de cursor inválido en la segunda página.
    const llave = "eyJyYW5rIjogMSwgInZlbmNlIjogIjIwMjYtMTItMjcifQ==";
    expect(consultaDeLaCola({ desde: llave })).toBe(`?desde=${encodeURIComponent(llave)}`);
  });

  it("manda `vencidos=false` cuando se pide explícitamente", () => {
    // `false` no es lo mismo que no filtrar: «sólo los que no están vencidos» es una pregunta.
    expect(consultaDeLaCola({ vencidos: false })).toBe("?vencidos=false");
    expect(consultaDeLaCola({ vencidos: true })).toBe("?vencidos=true");
  });
});

describe("consultaDeIndicadores", () => {
  it("deja afuera lo vacío, que es lo que manda un formulario sin llenar", () => {
    expect(consultaDeIndicadores({ agrupar: "conductor", equipo: "" })).toBe("?agrupar=conductor");
  });
});

describe("direccion", () => {
  it("le quita la barra final para no armar URLs con doble barra", () => {
    vi.stubEnv("SWQ_OPS_API", "http://ops.interno:8001/");
    expect(direccion()).toBe("http://ops.interno:8001");
  });
});

describe("pedir", () => {
  it("manda la sesión en Authorization y nunca en la URL", async () => {
    // En la URL quedaría escrito en los registros de cualquier proxy del camino, y un token
    // que vale doce horas contra toda la API no puede terminar en un archivo de acceso.
    const espia = vi.fn().mockResolvedValue(respuesta({ cases: [], next: null }));
    vi.stubGlobal("fetch", espia);

    await pedir("/v1/casos", { token: "tok_secreto" });

    const [url, opciones] = espia.mock.calls[0] as [string, RequestInit];
    expect(url).not.toContain("tok_secreto");
    expect((opciones.headers as Record<string, string>).authorization).toBe("Bearer tok_secreto");
  });

  it("no cachea nada por omisión", () => {
    const espia = vi.fn().mockResolvedValue(respuesta({}));
    vi.stubGlobal("fetch", espia);
    return pedir("/v1/casos", { token: "t" }).then(() => {
      const [, opciones] = espia.mock.calls[0] as [string, RequestInit];
      expect(opciones.cache).toBe("no-store");
    });
  });

  it("traduce un problem+json a un ErrorDeOps con su tipo", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        respuesta(
          {
            type: "urn:swq:error:caso-de-otro",
            title: "Ese caso lo tiene otra persona",
            status: 409,
            request_id: "req_1",
          },
          409,
        ),
      ),
    );

    await expect(pedir("/v1/casos/x/asignacion", { token: "t" })).rejects.toMatchObject({
      name: "ErrorDeOps",
      problema: { tipo: "caso-de-otro", estado: 409, peticion: "req_1" },
    });
  });

  it("convierte una red caída en un error con forma, no en una excepción suelta", async () => {
    // `fetch` tira por DNS, TLS, red caída y por el `timeout`, y ninguno de esos trae cuerpo
    // que leer. Desde la pantalla los cuatro son lo mismo: no hay servicio.
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("fetch failed")));

    const caida = await pedir("/v1/casos", { token: "t" }).catch((causa: unknown) => causa);
    expect(caida).toBeInstanceOf(ErrorDeOps);
    expect((caida as ErrorDeOps).tipo).toBe("ops-api-no-responde");
    expect((caida as ErrorDeOps).estado).toBe(503);
  });

  it("se rinde en vez de colgarse esperando", async () => {
    // Una petición colgada es peor que un error: no se puede reintentar algo que nunca
    // terminó, y el operador se queda mirando una pantalla que no dice nada.
    expect(ESPERA_MAXIMA_MS).toBeLessThanOrEqual(15_000);
    const espia = vi.fn().mockResolvedValue(respuesta({}));
    vi.stubGlobal("fetch", espia);
    await pedir("/v1/casos", { token: "t" });
    const [, opciones] = espia.mock.calls[0] as [string, RequestInit];
    expect(opciones.signal).toBeInstanceOf(AbortSignal);
  });
});
