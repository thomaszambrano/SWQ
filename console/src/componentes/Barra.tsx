import Link from "next/link";

import { salir } from "@/app/entrar/acciones";

/** La barra de las pantallas con sesión. El nombre del operador va a la derecha porque es
 * dato de contexto y no de navegación, y está ahí por una razón práctica: en una central con
 * turnos que se solapan, saber con qué cuenta está abierta la pantalla es lo que evita tomar
 * un caso con el usuario del compañero. */
export function Barra({ nombre }: { nombre: string | null }) {
  return (
    <header className="barra">
      <h1>SWQ · CENTRAL</h1>
      <nav>
        <Link href="/casos">Cola</Link>
        <Link href="/indicadores">Indicadores</Link>
      </nav>
      {nombre ? <span className="quien">{nombre}</span> : null}
      <form action={salir}>
        <button type="submit">Salir</button>
      </form>
    </header>
  );
}
