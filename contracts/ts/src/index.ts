/**
 * La puerta pública del paquete. Los tipos salen de `contrato.ts`, que es generado.
 *
 * Acá sólo va lo que la consola necesita y no se puede generar: el predicado que
 * distingue un evento de un tipo conocido de uno que llegó de un equipo más nuevo. Esa
 * distinción es de la consola, no del contrato, porque el contrato por definición no
 * conoce lo que todavía no existe.
 */

export type * from "./contrato.js";

import { TIPOS_DE_EVENTO, type TipoDeEvento } from "./contrato.js";

export type { TipoDeEvento };
export { TIPOS_DE_EVENTO };

/** Cierto si este contrato conoce el tipo. Falso no es un error: es un equipo del futuro. */
export const esTipoConocido = (kind: string): kind is TipoDeEvento =>
  (TIPOS_DE_EVENTO as readonly string[]).includes(kind);
