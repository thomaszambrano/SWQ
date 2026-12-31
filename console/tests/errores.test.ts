import { describe, expect, it } from "vitest";

import { comoProblema, ErrorDeOps, enPantalla } from "../src/ops/errores";

describe("comoProblema", () => {
  it("corta el prefijo de la URN, que es lo que compara el resto de la consola", () => {
    const problema = comoProblema(
      409,
      JSON.stringify({
        type: "urn:swq:error:transicion-invalida",
        title: "Esa transición no se puede hacer desde este estado",
        status: 409,
        detail: "el caso está en `closed`",
        request_id: "req_abc123",
      }),
    );
    expect(problema.tipo).toBe("transicion-invalida");
    expect(problema.estado).toBe(409);
    expect(problema.detalle).toBe("el caso está en `closed`");
    expect(problema.peticion).toBe("req_abc123");
  });

  it("sobrevive a un cuerpo que no es JSON", () => {
    // Un 502 de un proxy entre la consola y la API devuelve HTML, y `response.json()`
    // reventaría con un error de sintaxis que no dice nada del problema real. El estado HTTP
    // sigue siendo información, así que se conserva.
    const problema = comoProblema(502, "<html><body>Bad Gateway</body></html>");
    expect(problema.tipo).toBe("respuesta-ilegible");
    expect(problema.estado).toBe(502);
  });

  it("sobrevive a un JSON que no tiene la forma esperada", () => {
    expect(comoProblema(500, "null").tipo).toBe("respuesta-ilegible");
    expect(comoProblema(500, '"texto"').tipo).toBe("respuesta-ilegible");
    expect(comoProblema(400, "{}").estado).toBe(400);
  });
});

describe("ErrorDeOps", () => {
  it("separa los errores de sesión de todos los demás", () => {
    // La consola los trata distinto: un 401 no es un mensaje de error, es una redirección a
    // la puerta. Mostrar «la sesión venció» con un botón de reintentar sería pedirle al
    // operador que reintente lo único que no va a funcionar.
    const vencida = new ErrorDeOps({ tipo: "sesion-vencida", titulo: "", estado: 401 });
    const revocado = new ErrorDeOps({ tipo: "operador-revocado", titulo: "", estado: 403 });
    const choque = new ErrorDeOps({ tipo: "transicion-invalida", titulo: "", estado: 409 });
    expect(vencida.esDeSesion).toBe(true);
    expect(revocado.esDeSesion).toBe(true);
    expect(choque.esDeSesion).toBe(false);
  });
});

describe("enPantalla", () => {
  it("traduce los tipos conocidos a lo que hay que hacer", () => {
    expect(enPantalla({ tipo: "caso-de-otro", titulo: "x", estado: 409 })).toContain(
      "otra persona",
    );
  });

  it("cae en lo que dijo la API cuando el tipo no lo conoce", () => {
    // Un tipo nuevo en `ops-api` no debería dejar la pantalla con un «algo salió mal»: el
    // título de la API está escrito para alguien y dice más que eso.
    expect(enPantalla({ tipo: "lo-que-venga", titulo: "El servicio dijo esto", estado: 400 })).toBe(
      "El servicio dijo esto",
    );
    expect(
      enPantalla({
        tipo: "lo-que-venga",
        titulo: "El servicio dijo esto",
        estado: 400,
        detalle: "y esto es más preciso",
      }),
    ).toBe("y esto es más preciso");
  });
});
