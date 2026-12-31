import { describe, expect, it } from "vitest";

import { cifra, duracion, porcentaje, relativo, transcurrido } from "../src/formato";

/**
 * Lo que se prueba acá no es que la celda exista: es que el número que dice sea el que es.
 * En una cola de despacho, «vence en 4 min» cuando faltan cuarenta no es un error de formato,
 * es una llamada que no se hizo.
 */

const AHORA = Date.parse("2026-12-27T10:00:00Z");

describe("duracion", () => {
  it("escribe segundos, minutos, horas y días", () => {
    expect(duracion(0)).toBe("0 s");
    expect(duracion(44)).toBe("44 s");
    expect(duracion(60)).toBe("1 min");
    expect(duracion(59 * 60 + 59)).toBe("59 min");
    expect(duracion(3 * 3600)).toBe("3 h");
    expect(duracion(3 * 3600 + 20 * 60)).toBe("3 h 20");
    expect(duracion(26 * 3600)).toBe("1 d 2 h");
    expect(duracion(48 * 3600)).toBe("2 d");
  });

  it("no inventa duraciones negativas", () => {
    // Un plazo que ya pasó llega acá como un número negativo si quien llama se equivoca de
    // signo. «-4 min» en una pantalla no significa nada; cero sí.
    expect(duracion(-90)).toBe("0 s");
  });
});

describe("relativo", () => {
  it("dice el pasado en pasado y el futuro en futuro", () => {
    expect(relativo("2026-12-27T09:40:00Z", AHORA)).toBe("hace 20 min");
    expect(relativo("2026-12-27T10:20:00Z", AHORA)).toBe("en 20 min");
  });

  it("no distingue los últimos cuarenta y cinco segundos", () => {
    // «hace 12 s» y «en 8 s» son el mismo instante para quien está mirando, y un texto que
    // cambia de signo cada parpadeo se lee peor que uno que dice «ahora».
    expect(relativo("2026-12-27T09:59:48Z", AHORA)).toBe("ahora");
    expect(relativo("2026-12-27T10:00:08Z", AHORA)).toBe("ahora");
  });

  it("devuelve una raya ante una fecha que no se entiende", () => {
    expect(relativo("mañana", AHORA)).toBe("—");
  });
});

describe("transcurrido", () => {
  it("cuenta los segundos desde que se abrió el caso", () => {
    expect(transcurrido("2026-12-27T09:30:00Z", AHORA)).toBe(1800);
  });

  it("no devuelve negativos cuando el reloj del equipo va adelantado", () => {
    expect(transcurrido("2026-12-27T10:05:00Z", AHORA)).toBe(0);
  });
});

describe("cifra y porcentaje", () => {
  it("escriben una raya cuando el valor es null, y nunca un cero", () => {
    // Es la regla del ADR 016 en la pantalla: `per_1000km` vale `null` cuando no hubo
    // kilómetros monitoreados, y un «0,0» ahí diría que no pasó nada cuando lo que pasa es
    // que no se midió. Es el error más difícil de notar de toda la tabla.
    expect(cifra(null)).toBe("—");
    expect(porcentaje(null)).toBe("—");
    expect(cifra(0)).not.toBe("—");
    expect(porcentaje(0)).not.toBe("—");
  });

  it("respetan los decimales que se piden", () => {
    expect(cifra(12.345, 2)).toBe("12,35");
    expect(cifra(12.345, 0)).toBe("12");
    expect(porcentaje(0.8742)).toBe("87,4%");
  });
});
