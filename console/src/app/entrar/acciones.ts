"use server";

import { redirect } from "next/navigation";

import { abrirSesion, cerrarSesion } from "@/ops/cliente";
import { ErrorDeOps, enPantalla } from "@/ops/errores";
import { guardar, olvidar, token } from "@/ops/sesion";

/**
 * La puerta, del lado del servidor.
 *
 * Es una acción de servidor y no una ruta de API porque así la contraseña viaja del navegador
 * a este proceso y de este proceso a `ops-api`, y nunca pasa por JavaScript del cliente: el
 * formulario funciona con el JavaScript apagado, que para una pantalla de turno de noche en
 * una máquina ajena no es una curiosidad.
 */

export interface Rechazo {
  mensaje: string;
  /** El `request_id` de `ops-api`. Es lo único que le sirve a quien tenga que buscar el error
   * en el registro, y por eso se muestra en vez de esconderse. */
  peticion?: string;
}

export const entrar = async (_previo: Rechazo | null, formulario: FormData): Promise<Rechazo> => {
  const operador = String(formulario.get("operador") ?? "").trim();
  const contrasena = String(formulario.get("contrasena") ?? "");
  if (!operador || !contrasena) {
    return { mensaje: "Falta el usuario o la contraseña." };
  }

  try {
    await guardar(await abrirSesion(operador, contrasena));
  } catch (causa) {
    if (causa instanceof ErrorDeOps) {
      const rechazo: Rechazo = { mensaje: enPantalla(causa.problema) };
      if (causa.problema.peticion) rechazo.peticion = causa.problema.peticion;
      return rechazo;
    }
    throw causa;
  }
  // Fuera del `try`: `redirect` funciona tirando una excepción, y atraparla acá convertiría
  // una entrada correcta en «no se entiende lo que contestó el servicio».
  redirect("/casos");
};

export const salir = async (): Promise<void> => {
  const guardado = await token();
  if (guardado !== null) {
    try {
      await cerrarSesion(guardado);
    } catch {
      // Si `ops-api` no contesta, la sesión igual se olvida de este lado. Dejar la cookie
      // puesta porque el servicio está caído es la peor de las dos opciones: el token sigue
      // valiendo doce horas en una máquina que alguien quiso dejar cerrada.
    }
  }
  await olvidar();
  redirect("/entrar");
};
