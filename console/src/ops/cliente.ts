import "server-only";

import { comoProblema, ErrorDeOps } from "./errores";
import type {
  Agrupacion,
  CodigoDeResolucion,
  DetalleDelCaso,
  EstadoDeCaso,
  Indicadores,
  Pagina,
  Sesion,
  Severidad,
} from "./tipos";

/**
 * El único lugar de la consola que le habla a `ops-api`.
 *
 * `import "server-only"` de la primera línea no es decoración: hace que el empaquetador
 * **falle** si alguien importa este módulo desde un componente de cliente. Sin eso, la regla
 * del ADR 037 —el token de sesión no sale del servidor— sería una costumbre que se rompe la
 * primera vez que alguien quiera refrescar la cola desde el navegador, y se rompería en
 * silencio: el token viajaría dentro del JavaScript de la página y seguiría funcionando.
 *
 * Las URL van en español porque son las de `ops-api`. Los campos del JSON van en inglés.
 */

export const DIRECCION_POR_OMISION = "http://127.0.0.1:8001";

/** De dónde cuelga `ops-api`. Se lee en cada llamada y no al importar el módulo: leerlo al
 * importar congela el valor en el momento del `build`, que es cuando menos se sabe. */
export const direccion = (): string =>
  (process.env.SWQ_OPS_API ?? DIRECCION_POR_OMISION).replace(/\/+$/, "");

/** Cuánto se espera a `ops-api` antes de rendirse. Doce segundos no es generosidad: la cola
 * se consulta con el operador mirando la pantalla, y una petición colgada es peor que un
 * error, porque no se puede reintentar algo que nunca terminó. */
export const ESPERA_MAXIMA_MS = 12_000;

interface Peticion {
  metodo?: "GET" | "POST" | "DELETE";
  cuerpo?: unknown;
  /** La sesión del operador. Ausente sólo en `POST /v1/sesion`, que es la puerta. */
  token?: string;
  /** Se pasa a `fetch` tal cual. Por omisión no se cachea nada: la cola de casos abiertos
   * servida desde una caché es una cola equivocada, y es el tipo de error que no se ve. */
  cache?: RequestCache;
}

export const pedir = async <T>(ruta: string, opciones: Peticion = {}): Promise<T> => {
  const cabeceras: Record<string, string> = { accept: "application/json" };
  if (opciones.token) cabeceras.authorization = `Bearer ${opciones.token}`;
  if (opciones.cuerpo !== undefined) cabeceras["content-type"] = "application/json";

  let respuesta: Response;
  try {
    respuesta = await fetch(`${direccion()}${ruta}`, {
      method: opciones.metodo ?? "GET",
      headers: cabeceras,
      body: opciones.cuerpo === undefined ? undefined : JSON.stringify(opciones.cuerpo),
      cache: opciones.cache ?? "no-store",
      signal: AbortSignal.timeout(ESPERA_MAXIMA_MS),
    });
  } catch (causa) {
    // `fetch` tira por red caída, DNS, TLS y por el `timeout` de arriba. Ninguno de esos
    // tiene cuerpo que leer, y los cuatro se ven igual desde la pantalla: no hay servicio.
    throw new ErrorDeOps({
      tipo: "ops-api-no-responde",
      titulo: "No hay conexión con ops-api",
      estado: 503,
      detalle: causa instanceof Error ? causa.message : undefined,
    });
  }

  if (!respuesta.ok) throw new ErrorDeOps(comoProblema(respuesta.status, await respuesta.text()));
  if (respuesta.status === 204) return undefined as T;
  return (await respuesta.json()) as T;
};

// ----------------------------------------------------------------------------- la puerta

export const abrirSesion = (operador: string, contrasena: string): Promise<Sesion> =>
  pedir<Sesion>("/v1/sesion", {
    metodo: "POST",
    cuerpo: { operator_id: operador, password: contrasena },
  });

export const cerrarSesion = (token: string): Promise<void> =>
  pedir<void>("/v1/sesion", { metodo: "DELETE", token });

// ------------------------------------------------------------------------------- la cola

export interface FiltrosDeLaCola {
  estado?: EstadoDeCaso[];
  severidad?: Severidad[];
  vencidos?: boolean;
  equipo?: string;
  /** El `next` de la página anterior. La cola se pagina por llave y no por desplazamiento
   * (ADR 032), así que acá no hay número de página que inventar. */
  desde?: string;
  limite?: number;
}

/** Arma la query de la cola. Está aparte del `fetch` porque es lo único de esto que se puede
 * probar sin red, y porque los parámetros repetidos —`estado` dos veces— son el detalle que
 * se rompe cuando alguien lo reescribe con un objeto plano. */
export const consultaDeLaCola = (filtros: FiltrosDeLaCola): string => {
  const partes = new URLSearchParams();
  for (const estado of filtros.estado ?? []) partes.append("estado", estado);
  for (const severidad of filtros.severidad ?? []) partes.append("severidad", severidad);
  if (filtros.vencidos !== undefined) partes.set("vencidos", String(filtros.vencidos));
  if (filtros.equipo) partes.set("equipo", filtros.equipo);
  if (filtros.desde) partes.set("desde", filtros.desde);
  if (filtros.limite !== undefined) partes.set("limite", String(filtros.limite));
  const consulta = partes.toString();
  return consulta ? `?${consulta}` : "";
};

export const cola = (token: string, filtros: FiltrosDeLaCola = {}): Promise<Pagina> =>
  pedir<Pagina>(`/v1/casos${consultaDeLaCola(filtros)}`, { token });

export const caso = (token: string, id: string): Promise<DetalleDelCaso> =>
  pedir<DetalleDelCaso>(`/v1/casos/${encodeURIComponent(id)}`, { token });

// ------------------------------------------------------------------- las seis transiciones

const sobreElCaso = (id: string, accion: string) => `/v1/casos/${encodeURIComponent(id)}/${accion}`;

export const asignar = (
  token: string,
  id: string,
  cuerpo: { assigned_to?: string; if_assigned_to?: string; note?: string },
): Promise<DetalleDelCaso> =>
  pedir<DetalleDelCaso>(sobreElCaso(id, "asignacion"), { metodo: "POST", cuerpo, token });

export const soltar = (token: string, id: string, note?: string): Promise<DetalleDelCaso> =>
  pedir<DetalleDelCaso>(sobreElCaso(id, "asignacion"), {
    metodo: "DELETE",
    cuerpo: { note },
    token,
  });

export const acusar = (token: string, id: string, note?: string): Promise<DetalleDelCaso> =>
  pedir<DetalleDelCaso>(sobreElCaso(id, "acuse"), { metodo: "POST", cuerpo: { note }, token });

export const resolver = (
  token: string,
  id: string,
  cuerpo: { resolution_code: CodigoDeResolucion; cause?: string; note?: string },
): Promise<DetalleDelCaso> =>
  pedir<DetalleDelCaso>(sobreElCaso(id, "resolucion"), { metodo: "POST", cuerpo, token });

export const cerrar = (token: string, id: string, note?: string): Promise<DetalleDelCaso> =>
  pedir<DetalleDelCaso>(sobreElCaso(id, "cierre"), { metodo: "POST", cuerpo: { note }, token });

export const anotar = (token: string, id: string, note: string): Promise<DetalleDelCaso> =>
  pedir<DetalleDelCaso>(sobreElCaso(id, "notas"), { metodo: "POST", cuerpo: { note }, token });

// ------------------------------------------------------------------------- los indicadores

export interface FiltrosDeIndicadores {
  desde?: string;
  hasta?: string;
  agrupar?: Agrupacion;
  equipo?: string;
  conductor?: string;
}

export const consultaDeIndicadores = (filtros: FiltrosDeIndicadores): string => {
  const partes = new URLSearchParams();
  for (const [clave, valor] of Object.entries(filtros)) {
    if (valor !== undefined && valor !== "") partes.set(clave, valor);
  }
  const consulta = partes.toString();
  return consulta ? `?${consulta}` : "";
};

export const indicadores = (
  token: string,
  filtros: FiltrosDeIndicadores = {},
): Promise<Indicadores> =>
  pedir<Indicadores>(`/v1/indicadores${consultaDeIndicadores(filtros)}`, { token });
