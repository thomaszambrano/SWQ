/**
 * Lo que `ops-api` contesta cuando dice que no, traducido a algo que una pantalla puede usar.
 *
 * El cuerpo es `application/problem+json` (RFC 9457) y el campo que importa es `type`, que
 * viene como `urn:swq:error:transicion-invalida`. Ese prefijo es ruido para la pantalla y
 * ruido para el `switch`, así que se corta acá y una sola vez: el resto de la consola compara
 * contra `"transicion-invalida"` y no contra la URN entera.
 *
 * Este módulo no sabe de React ni de Next y por eso se puede probar sin levantar nada.
 */

export const PREFIJO_DE_TIPO = "urn:swq:error:";

/** Lo que trae un `problem+json` de este sistema. Todo opcional menos el estado: un error de
 * red o un 502 de un proxy no trae ninguno de estos campos, y la consola igual tiene que
 * decir algo. */
export interface Problema {
  tipo: string;
  titulo: string;
  estado: number;
  detalle?: string;
  /** El identificador de la petición. Es lo único que sirve para encontrar el error completo
   * en el registro del servidor, así que se muestra al operador: «dile esto a soporte». */
  peticion?: string;
}

export class ErrorDeOps extends Error {
  readonly problema: Problema;

  constructor(problema: Problema) {
    super(problema.detalle ?? problema.titulo);
    this.name = "ErrorDeOps";
    this.problema = problema;
  }

  get tipo(): string {
    return this.problema.tipo;
  }

  get estado(): number {
    return this.problema.estado;
  }

  /** Cierto si lo que falta es entrar de nuevo. La consola lo trata distinto de todo lo
   * demás: no es un mensaje de error, es una redirección a la puerta. */
  get esDeSesion(): boolean {
    return this.estado === 401 || this.estado === 403;
  }
}

/** Interpreta el cuerpo de una respuesta fallida sin confiar en que tenga la forma esperada.
 *
 * Un 502 de un proxy entre la consola y la API devuelve HTML, y `response.json()` revienta
 * con un error de sintaxis que no dice nada del problema real. Por eso el cuerpo se lee como
 * texto y se intenta parsear, y lo que no se pudo leer queda como un problema genérico con el
 * estado HTTP, que sigue siendo información. */
export const comoProblema = (estado: number, cuerpo: string): Problema => {
  let crudo: unknown;
  try {
    crudo = JSON.parse(cuerpo);
  } catch {
    return { tipo: "respuesta-ilegible", titulo: `El servicio contestó ${estado}`, estado };
  }
  if (typeof crudo !== "object" || crudo === null) {
    return { tipo: "respuesta-ilegible", titulo: `El servicio contestó ${estado}`, estado };
  }
  const campos = crudo as Record<string, unknown>;
  const tipo = typeof campos.type === "string" ? campos.type : "";
  const titulo = typeof campos.title === "string" ? campos.title : `El servicio contestó ${estado}`;
  const problema: Problema = {
    tipo: tipo.startsWith(PREFIJO_DE_TIPO) ? tipo.slice(PREFIJO_DE_TIPO.length) : tipo,
    titulo,
    estado: typeof campos.status === "number" ? campos.status : estado,
  };
  if (typeof campos.detail === "string") problema.detalle = campos.detail;
  if (typeof campos.request_id === "string") problema.peticion = campos.request_id;
  return problema;
};

/**
 * El texto que ve el operador, por tipo de error.
 *
 * Existe porque los títulos que manda la API están escritos para quien integra —«Esa
 * transición no se puede hacer desde este estado»— y en una pantalla de despacho hay que
 * decir qué hacer, no qué pasó. Lo que no está acá cae en el título de la API, que es mejor
 * que un «algo salió mal»: un tipo que esta consola no conoce igual trae su explicación.
 */
const DICHO: Record<string, string> = {
  "transicion-invalida": "Alguien ya movió este caso. Recargá para ver cómo quedó.",
  "caso-de-otro": "Este caso ya lo tomó otra persona.",
  "caso-no-existe": "Ese caso no existe.",
  "cursor-invalido": "Esa página ya no sirve. Volvé al principio de la cola.",
  "ventana-invalida": "Esas fechas no se pueden calcular.",
  "codigo-de-resolucion-invalido": "Ese motivo de resolución no existe.",
  "operador-invalido": "Esa persona no está en la lista de operadores.",
  "nota-vacia": "La nota no puede ir vacía.",
  "credencial-invalida": "El usuario o la contraseña no coinciden.",
  "operador-revocado": "Esta cuenta está dada de baja.",
  "operador-bloqueado": "Demasiados intentos. La cuenta queda bloqueada quince minutos.",
  "sin-sesion": "Hay que entrar de nuevo.",
  "sesion-vencida": "Se venció la sesión. Entrá de nuevo.",
  "respuesta-ilegible": "No se entiende lo que contestó el servicio.",
  "ops-api-no-responde": "No hay conexión con el servicio. Reintentá en un momento.",
};

export const enPantalla = (problema: Problema): string =>
  DICHO[problema.tipo] ?? problema.detalle ?? problema.titulo;
