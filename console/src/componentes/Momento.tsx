"use client";

import { useEffect, useState } from "react";

import { relativo, reloj } from "@/formato";

/**
 * Un instante escrito como «hace 4 min», que se actualiza solo.
 *
 * Es de cliente por una razón que no es estética: el servidor renderiza una vez y el texto
 * «hace 4 min» se congelaría ahí: a los veinte minutos la pantalla seguiría diciendo cuatro.
 * En una cola de despacho eso no es un detalle de presentación, es el dato con el que alguien
 * decide a quién llamar primero.
 *
 * Lo que viaja del servidor es el instante en ISO, no el texto, y el `title` lleva la hora
 * exacta: «hace 4 min» sirve para decidir y la hora exacta para reconstruir después.
 */
export function Momento({ cuando, cada = 15_000 }: { cuando: string; cada?: number }) {
  const [texto, setTexto] = useState(() => relativo(cuando));

  useEffect(() => {
    setTexto(relativo(cuando));
    const tictac = setInterval(() => setTexto(relativo(cuando)), cada);
    return () => clearInterval(tictac);
  }, [cuando, cada]);

  // `suppressHydrationWarning` porque el servidor y el navegador no tienen el mismo reloj ni
  // el mismo huso: el texto que se renderiza allá y el primero que se renderiza acá pueden
  // diferir en un minuto, y eso es correcto, no un error de hidratación. El `useEffect` de
  // arriba lo iguala apenas monta.
  return (
    <time dateTime={cuando} title={reloj(cuando)} suppressHydrationWarning>
      {texto}
    </time>
  );
}
