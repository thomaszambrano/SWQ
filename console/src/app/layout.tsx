import type { Metadata } from "next";
import type { ReactNode } from "react";

import "./globals.css";

export const metadata: Metadata = {
  title: "SWQ · central",
  description: "La cola de casos abiertos",
  robots: { index: false, follow: false },
};

/**
 * El casco de todas las pantallas. La barra no va acá sino en el layout de las pantallas con
 * sesión: la puerta no tiene barra, porque una barra que dice «entrar» al lado de un
 * formulario que dice «entrar» es ruido, y porque todavía no hay nombre que poner en ella.
 */
export default function Casco({ children }: { children: ReactNode }) {
  return (
    <html lang="es-CO">
      <body>{children}</body>
    </html>
  );
}
