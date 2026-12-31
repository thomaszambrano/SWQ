/**
 * Cómo se escriben en pantalla las cosas que la cola repite en cada fila.
 *
 * Son funciones puras y están fuera de los componentes a propósito: lo que hay que probar de
 * una cola de despacho no es que el `<td>` exista, es que «vence en 4 min» diga cuatro cuando
 * faltan cuatro y «vencido hace 2 h» cuando se pasó. Eso se prueba sin navegador.
 */

import type { EstadoDeCaso, Severidad } from "./ops/tipos";

const MINUTO = 60;
const HORA = 60 * MINUTO;
const DIA = 24 * HORA;

/** Una duración en segundos, escrita corta. Corta porque va dentro de una celda de tabla que
 * se lee de reojo: «3 h 20» y no «3 horas y 20 minutos». */
export const duracion = (segundos: number): string => {
  const total = Math.max(0, Math.round(segundos));
  if (total < MINUTO) return `${total} s`;
  if (total < HORA) return `${Math.floor(total / MINUTO)} min`;
  if (total < DIA) {
    const horas = Math.floor(total / HORA);
    const minutos = Math.floor((total % HORA) / MINUTO);
    return minutos === 0 ? `${horas} h` : `${horas} h ${minutos}`;
  }
  const dias = Math.floor(total / DIA);
  const horas = Math.floor((total % DIA) / HORA);
  return horas === 0 ? `${dias} d` : `${dias} d ${horas} h`;
};

/** «hace 4 min», «en 2 h». El signo lo decide el instante, no quien llama: pasar el plazo de
 * un caso vencido y recibir «en 2 h» es exactamente el error que esta función evita. */
export const relativo = (instante: string, ahora: number = Date.now()): string => {
  const cuando = Date.parse(instante);
  if (Number.isNaN(cuando)) return "—";
  const diferencia = (cuando - ahora) / 1000;
  if (Math.abs(diferencia) < 45) return "ahora";
  return diferencia < 0 ? `hace ${duracion(-diferencia)}` : `en ${duracion(diferencia)}`;
};

/** Los segundos que lleva abierto un caso, para ordenar y para comparar. */
export const transcurrido = (desde: string, ahora: number = Date.now()): number =>
  Math.max(0, (ahora - Date.parse(desde)) / 1000);

/** La hora exacta, para el `title` del elemento y para la auditoría, donde «hace 3 h» no
 * sirve: una auditoría se lee para reconstruir qué pasó y a qué hora. */
export const reloj = (instante: string): string => {
  const cuando = new Date(instante);
  if (Number.isNaN(cuando.getTime())) return "—";
  return cuando.toLocaleString("es-CO", {
    day: "2-digit",
    month: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
  });
};

export const SEVERIDAD_EN_PANTALLA: Record<Severidad, string> = {
  critical: "Crítico",
  warning: "Atención",
  info: "Info",
};

export const ESTADO_EN_PANTALLA: Record<EstadoDeCaso, string> = {
  open: "Abierto",
  assigned: "Tomado",
  acknowledged: "Atendiendo",
  resolved: "Resuelto",
  closed: "Cerrado",
  auto_closed: "Cerrado solo",
};

/** Las acciones de la auditoría, en castellano y en pasado, porque se leen como una lista de
 * lo que ya pasó. Lo que no esté acá sale tal cual: un verbo nuevo en `ops-api` no debería
 * dejar la auditoría con un hueco. */
const ACCION_EN_PANTALLA: Record<string, string> = {
  opened: "abrió el caso",
  event_added: "sumó un evento",
  severity_changed: "subió la severidad",
  assigned: "lo tomó",
  released: "lo soltó",
  acknowledged: "acusó recibo",
  resolved: "lo resolvió",
  closed: "lo cerró",
  auto_closed: "lo cerró el reloj",
  note_added: "anotó",
};

export const accion = (clave: string): string => ACCION_EN_PANTALLA[clave] ?? clave;

export const CODIGO_EN_PANTALLA: Record<string, string> = {
  confirmed_true: "Confirmado",
  false_alarm: "Falsa alarma",
  driver_unreachable: "No contestó",
  device_fault: "Falla del equipo",
  duplicate: "Duplicado",
  expired: "Vencido",
};

/** Un número con decimales, o una raya cuando vale `null`.
 *
 * La raya es la regla del ADR 016 llevada a la pantalla: `per_1000km` vale `null` cuando no
 * hubo kilómetros monitoreados, y escribir «0,0» ahí diría que no pasó nada cuando lo que
 * pasa es que no se midió. Es el error más fácil de cometer en una tabla de indicadores y el
 * más difícil de notar después. */
export const cifra = (valor: number | null, decimales = 1): string =>
  valor === null
    ? "—"
    : valor.toLocaleString("es-CO", {
        minimumFractionDigits: decimales,
        maximumFractionDigits: decimales,
      });

/** Una proporción como porcentaje, con la misma regla de la raya. */
export const porcentaje = (valor: number | null): string =>
  valor === null ? "—" : `${(valor * 100).toLocaleString("es-CO", { maximumFractionDigits: 1 })}%`;
