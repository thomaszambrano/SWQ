import "server-only";

import { cookies } from "next/headers";

import { ErrorDeOps } from "./errores";
import type { Sesion } from "./tipos";

/**
 * Dónde vive la sesión del operador mientras dura el turno.
 *
 * En una cookie `httpOnly`, y el token no aparece nunca en el HTML ni en el JavaScript de la
 * página (ADR 037). Lo que el navegador hace con esa cookie es mandarla de vuelta a **esta**
 * aplicación, no a `ops-api`: la consola es un servidor que le habla al otro servidor, y por
 * eso el token no necesita estar al alcance de ningún script.
 *
 * `localStorage` sería lo normal en una aplicación de una sola página y acá sería la decisión
 * equivocada por una razón concreta: el token del ADR 034 es opaco y vale doce horas contra
 * cualquier endpoint de `ops-api`, así que cualquier script que llegue a leerlo —una
 * dependencia comprometida, una extensión— se lleva la flota entera por el resto del turno.
 */

export const COOKIE = "swq_sesion";

/** El nombre y el identificador del operador: el saludo de la barra, y el `assigned_to`
 * contra el que se compara el dueño del caso. No es secreto, y aun así va `httpOnly` como el
 * token: la pantalla se arma en el servidor, así que ningún script necesita leerlo, y una
 * cookie que el navegador puede escribir es un nombre de operador que el navegador puede
 * cambiar. Quién hizo qué lo decide `ops-api` desde la sesión y nunca esta cookie (ADR 034),
 * pero mostrar un nombre ajeno en la barra ya sería mentir en pantalla. */
export const COOKIE_DE_QUIEN = "swq_quien";

export interface Quien {
  operator_id: string;
  name: string;
}

/** La cookie dura lo que dice `expires_at` y ni un segundo más: que el navegador la borre al
 * mismo tiempo que la base la invalida evita la pantalla peor de todas, la que se ve logueada
 * y contesta 401 a cada clic. */
const vidaEnSegundos = (expiraEn: string, ahora = Date.now()): number =>
  Math.max(0, Math.floor((Date.parse(expiraEn) - ahora) / 1000));

export const guardar = async (sesion: Sesion): Promise<void> => {
  const tarro = await cookies();
  const comun = {
    httpOnly: true,
    sameSite: "lax" as const,
    // `lax` y no `strict` porque con `strict` el operador que llega desde un enlace —el de un
    // aviso, el de un chat— aterriza deslogueado aunque tenga sesión, y vuelve a escribir la
    // contraseña sin necesidad. `lax` no manda la cookie en peticiones que escriben desde
    // otro sitio, que es de lo que había que protegerse.
    secure: process.env.NODE_ENV === "production",
    path: "/",
    maxAge: vidaEnSegundos(sesion.expires_at),
  };
  tarro.set(COOKIE, sesion.token, comun);
  tarro.set(
    COOKIE_DE_QUIEN,
    JSON.stringify({ operator_id: sesion.operator_id, name: sesion.name }),
    comun,
  );
};

export const olvidar = async (): Promise<void> => {
  const tarro = await cookies();
  tarro.delete(COOKIE);
  tarro.delete(COOKIE_DE_QUIEN);
};

export const token = async (): Promise<string | null> => {
  const tarro = await cookies();
  return tarro.get(COOKIE)?.value ?? null;
};

/** El token, o un 401 que la página de arriba traduce a una redirección a la puerta. Que no
 * haya cookie y que la cookie no sirva son el mismo caso para quien está mirando. */
export const exigirToken = async (): Promise<string> => {
  const guardado = await token();
  if (guardado === null) {
    throw new ErrorDeOps({ tipo: "sin-sesion", titulo: "Falta la sesión", estado: 401 });
  }
  return guardado;
};

export const quien = async (): Promise<Quien | null> => {
  const crudo = (await cookies()).get(COOKIE_DE_QUIEN)?.value;
  if (crudo === undefined) return null;
  try {
    const leido: unknown = JSON.parse(crudo);
    if (typeof leido !== "object" || leido === null) return null;
    const campos = leido as Record<string, unknown>;
    if (typeof campos.operator_id !== "string" || typeof campos.name !== "string") return null;
    return { operator_id: campos.operator_id, name: campos.name };
  } catch {
    // Una cookie que no parsea es una cookie de otra versión de la consola, o manipulada. No
    // es un error que mostrar: es no saber quién es, y de eso ya se encarga `exigirToken`.
    return null;
  }
};

export { vidaEnSegundos };
