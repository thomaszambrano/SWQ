"use server";

import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";

import { acusar, anotar, asignar, cerrar, resolver, soltar } from "@/ops/cliente";
import { ErrorDeOps, enPantalla } from "@/ops/errores";
import { exigirToken, quien } from "@/ops/sesion";
import { CODIGOS_DE_RESOLUCION, type CodigoDeResolucion } from "@/ops/tipos";

/**
 * Las seis acciones sobre un caso, del lado del servidor.
 *
 * Ninguna decide nada: cada una traduce un formulario a una llamada y devuelve lo que
 * contestó `ops-api`. Eso es deliberado y es la otra mitad del ADR 035 —la regla vive en una
 * función de la base, no en la pantalla ni en este archivo—, y se nota en lo que *no* hay
 * acá: no hay un `if` que compruebe si el caso se puede cerrar. Si se pudiera, habría dos
 * máquinas de estado y una de las dos estaría equivocada.
 */

export interface Resultado {
  /** `null` cuando salió bien. La pantalla no muestra «listo»: muestra el caso como quedó. */
  error: string | null;
  peticion?: string;
}

const BIEN: Resultado = { error: null };

const intentar = async (hacer: () => Promise<unknown>, caso: string): Promise<Resultado> => {
  try {
    await hacer();
  } catch (causa) {
    if (causa instanceof ErrorDeOps) {
      if (causa.esDeSesion) redirect("/entrar");
      const resultado: Resultado = { error: enPantalla(causa.problema) };
      if (causa.problema.peticion) resultado.peticion = causa.problema.peticion;
      return resultado;
    }
    throw causa;
  }
  // Se revalida la cola además del caso: tomar un caso lo saca de «sin dueño», y dejar la
  // lista con el dato viejo es lo que hace que dos personas tomen el mismo.
  revalidatePath(`/casos/${caso}`);
  revalidatePath("/casos");
  return BIEN;
};

const nota = (formulario: FormData): string | undefined => {
  const texto = String(formulario.get("note") ?? "").trim();
  return texto === "" ? undefined : texto;
};

/** El token, o la puerta. Sin esto, una sesión que venció a mitad del turno convierte el
 * próximo clic en una pantalla de error del servidor en vez de en un formulario de entrada. */
const tokenOLaPuerta = async (): Promise<string> => {
  try {
    return await exigirToken();
  } catch {
    redirect("/entrar");
  }
};

/**
 * Tomar el caso.
 *
 * `if_assigned_to` sale del campo oculto que puso la pantalla con el dueño que *vio*, no del
 * dueño que tiene el caso ahora: ahí está la carrera. Si entre que se pintó la pantalla y se
 * hizo clic otra persona lo tomó, `ops-api` contesta 409 y no un robo silencioso (ADR 035).
 */
export const tomar = async (
  _previo: Resultado | null,
  formulario: FormData,
): Promise<Resultado> => {
  const caso = String(formulario.get("caso") ?? "");
  const token = await tokenOLaPuerta();
  const yo = await quien();
  const paraQuien = String(formulario.get("assigned_to") ?? "").trim() || yo?.operator_id;
  const dueno = String(formulario.get("if_assigned_to") ?? "").trim();
  const texto = nota(formulario);
  return intentar(
    () =>
      asignar(token, caso, {
        ...(paraQuien ? { assigned_to: paraQuien } : {}),
        ...(dueno ? { if_assigned_to: dueno } : {}),
        ...(texto ? { note: texto } : {}),
      }),
    caso,
  );
};

export const devolver = async (
  _previo: Resultado | null,
  formulario: FormData,
): Promise<Resultado> => {
  const caso = String(formulario.get("caso") ?? "");
  const token = await tokenOLaPuerta();
  return intentar(() => soltar(token, caso, nota(formulario)), caso);
};

export const acusarRecibo = async (
  _previo: Resultado | null,
  formulario: FormData,
): Promise<Resultado> => {
  const caso = String(formulario.get("caso") ?? "");
  const token = await tokenOLaPuerta();
  return intentar(() => acusar(token, caso, nota(formulario)), caso);
};

export const resolverCaso = async (
  _previo: Resultado | null,
  formulario: FormData,
): Promise<Resultado> => {
  const caso = String(formulario.get("caso") ?? "");
  const codigo = String(formulario.get("resolution_code") ?? "");
  // Que el `select` ofrezca seis opciones no garantiza que lleguen seis: un formulario se
  // manda a mano. El codigo se compara contra el contrato antes de salir de aca, asi el 422
  // de `ops-api` queda como la red y no como el primer filtro.
  if (!(CODIGOS_DE_RESOLUCION as readonly string[]).includes(codigo)) {
    return { error: "Falta el motivo." };
  }
  const causa = String(formulario.get("cause") ?? "").trim();
  const token = await tokenOLaPuerta();
  const texto = nota(formulario);
  return intentar(
    () =>
      resolver(token, caso, {
        resolution_code: codigo as CodigoDeResolucion,
        ...(causa ? { cause: causa } : {}),
        ...(texto ? { note: texto } : {}),
      }),
    caso,
  );
};

export const cerrarCaso = async (
  _previo: Resultado | null,
  formulario: FormData,
): Promise<Resultado> => {
  const caso = String(formulario.get("caso") ?? "");
  const token = await tokenOLaPuerta();
  return intentar(() => cerrar(token, caso, nota(formulario)), caso);
};

export const anotarCaso = async (
  _previo: Resultado | null,
  formulario: FormData,
): Promise<Resultado> => {
  const caso = String(formulario.get("caso") ?? "");
  const texto = nota(formulario);
  if (texto === undefined) return { error: "La nota no puede ir vacía." };
  const token = await tokenOLaPuerta();
  return intentar(() => anotar(token, caso, texto), caso);
};
