/**
 * La forma de lo que contesta `ops-api`, escrita a mano y en inglés.
 *
 * A mano porque generar un cliente desde el OpenAPI de `ops-api` mete un paso de generación
 * en el camino de cada cambio, y lo que hay que sincronizar son veinte nombres de campo. Lo
 * que no es a mano es la comprobación: `platform/tests/test_tipos_de_la_consola.py` lee este
 * archivo y lo compara campo por campo contra los modelos de `ops-api`, así que la copia no
 * se puede desincronizar en silencio —una columna nueva en la respuesta rompe una prueba de
 * Python, que es donde se va a notar—.
 *
 * En inglés porque los nombres son los de las columnas: **la URL va en español y el JSON en
 * inglés**, y la frontera entre los dos idiomas está acá, en este archivo.
 */

/** Las tres severidades del contrato, en el orden en que la cola las pone. */
export const SEVERIDADES = ["critical", "warning", "info"] as const;
export type Severidad = (typeof SEVERIDADES)[number];

/** Los seis estados del caso. `auto_closed` lo pone el barrido, nunca una persona. */
export const ESTADOS = [
  "open",
  "assigned",
  "acknowledged",
  "resolved",
  "closed",
  "auto_closed",
] as const;
export type EstadoDeCaso = (typeof ESTADOS)[number];

/** Los seis códigos con los que se resuelve un caso. Sólo los dos primeros son veredictos. */
export const CODIGOS_DE_RESOLUCION = [
  "confirmed_true",
  "false_alarm",
  "driver_unreachable",
  "device_fault",
  "duplicate",
  "expired",
] as const;
export type CodigoDeResolucion = (typeof CODIGOS_DE_RESOLUCION)[number];

export interface CasoEnLaCola {
  id: string;
  opened_at: string;
  state: EstadoDeCaso;
  severity: Severidad;
  shift_id: string | null;
  trip_id: string | null;
  assigned_to: string | null;
  acknowledged_at: string | null;
  sla_due_at: string | null;
  overdue: boolean;
  device_id: string | null;
  plate: string | null;
  driver_name: string | null;
  driver_ref: string | null;
  event_count: number;
}

export interface Pagina {
  cases: CasoEnLaCola[];
  /** La llave de la página siguiente. `null` es el final, y no «todavía no cargó». */
  next: string | null;
}

export interface EventoDelCaso {
  event_id: string;
  seq: number;
  occurred_at: string;
  kind: string;
  family: string;
  severity: Severidad;
  payload: Record<string, unknown>;
  added_at: string;
}

export interface ActividadDelCaso {
  at: string;
  actor: string | null;
  action: string;
  from_state: EstadoDeCaso | null;
  to_state: EstadoDeCaso | null;
  note: string | null;
}

export interface DetalleDelCaso extends CasoEnLaCola {
  resolved_at: string | null;
  resolution_code: CodigoDeResolucion | null;
  cause: string | null;
  notes: string | null;
  events: EventoDelCaso[];
  activity: ActividadDelCaso[];
}

export interface Sesion {
  token: string;
  expires_at: string;
  operator_id: string;
  name: string;
  token_type: "Bearer";
}

export type Agrupacion = "flota" | "conductor" | "equipo";

export interface Indicador {
  key: string;
  label: string | null;
  monitoring: {
    shifts: number;
    distance_km: number;
    monitored_km: number;
    /** `null` cuando no hubo viajes cerrados. No es cero: es «todavía no» (ADR 016). */
    coverage: number | null;
  };
  detection: {
    incidents: number;
    drowsiness: number;
    distraction: number;
    per_1000km: number | null;
  };
  attention: {
    cases: number;
    acknowledged: number;
    unattended: number;
    p50_s: number | null;
    p90_s: number | null;
  };
  confirmation: {
    confirmed_true: number;
    false_alarm: number;
    rate: number | null;
    driver_unreachable: number;
    device_fault: number;
    duplicate: number;
    expired: number;
    pending: number;
  };
}

export interface Indicadores {
  group_by: Agrupacion;
  window: { start: string; end: string };
  rows: Indicador[];
}
