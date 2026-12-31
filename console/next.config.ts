import type { NextConfig } from "next";

/**
 * La consola no tiene nada que configurar todavía, y eso es deliberado: no hay reescrituras
 * ni proxy hacia `ops-api`. El navegador no le habla a la API —le habla a esta aplicación, y
 * ella le habla a la API desde el servidor con la sesión que el navegador nunca ve
 * (ADR 037)—, así que no hace falta exponer la API al origen del navegador.
 */
const configuracion: NextConfig = {
  reactStrictMode: true,
  poweredByHeader: false,
};

export default configuracion;
