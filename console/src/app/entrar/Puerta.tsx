"use client";

import { useActionState } from "react";
import { useFormStatus } from "react-dom";

import { entrar, type Rechazo } from "./acciones";

/**
 * El formulario. Es de cliente sólo por dos cosas —el mensaje de rechazo y el botón que se
 * deshabilita mientras va— y funciona igual sin JavaScript: el `action` es la acción de
 * servidor, así que el navegador lo manda como un `POST` común y la pantalla vuelve con el
 * resultado. Lo que se pierde sin JavaScript es el «entrando…», no la posibilidad de entrar.
 */

function Boton() {
  const { pending } = useFormStatus();
  return (
    <button type="submit" className="principal" disabled={pending}>
      {pending ? "Entrando…" : "Entrar"}
    </button>
  );
}

export function Puerta() {
  const [rechazo, accion] = useActionState<Rechazo | null, FormData>(entrar, null);

  return (
    <form className="puerta" action={accion}>
      <h1>SWQ · central</h1>

      {rechazo ? (
        <p className="aviso" role="alert">
          {rechazo.mensaje}
          {rechazo.peticion ? <code className="peticion">{rechazo.peticion}</code> : null}
        </p>
      ) : null}

      <label>
        Usuario
        <input
          name="operador"
          autoComplete="username"
          // La regla cuida de no mover el foco en una pantalla con contenido; aca no hay otro
          // contenido, y el operador llega a escribir su usuario al empezar el turno.
          // biome-ignore lint/a11y/noAutofocus: la pagina entera es este formulario y nada mas
          autoFocus
          required
          // Sin `maxLength` sobre la contraseña y con 80 acá: el tope del usuario es el de la
          // columna, y el de la contraseña lo pone `ops-api`. Exigir un mínimo de longitud
          // para *intentar* entrar le diría a quien prueba cuánto mide la más corta.
          maxLength={80}
        />
      </label>

      <label>
        Contraseña
        <input name="contrasena" type="password" autoComplete="current-password" required />
      </label>

      <Boton />
    </form>
  );
}
