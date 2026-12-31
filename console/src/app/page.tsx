import { redirect } from "next/navigation";

/**
 * La raíz no es una pantalla: es un desvío a la cola.
 *
 * Y el desvío es a la cola y no a un tablero, que es la decisión del ADR 001 y la línea del
 * README de este paquete: «el mapa como pantalla de inicio, jamás». Lo primero que ve alguien
 * que abre la consola es lo que hay que atender ahora.
 */
export default function Raiz() {
  redirect("/casos");
}
