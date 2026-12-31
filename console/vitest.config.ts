import { fileURLToPath } from "node:url";
import { defineConfig } from "vitest/config";

/**
 * `react-server` en las condiciones de resolución no es un detalle de configuración: es lo que
 * permite probar el cliente de `ops-api` sin levantar Next.
 *
 * `cliente.ts` empieza con `import "server-only"`, y ese paquete está hecho para **reventar**
 * cuando lo resuelve algo que no es el servidor: es la guarda que hace que el token de sesión
 * no se pueda filtrar al navegador por un import distraído (ADR 037). Un corredor de pruebas
 * en Node parece un navegador desde ahí, así que o se le dice que es el servidor, o la guarda
 * impide probar justo el módulo que más vale la pena probar.
 */
export default defineConfig({
  resolve: {
    conditions: ["react-server"],
    alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) },
  },
  ssr: {
    // Vitest carga las dependencias de `node_modules` por fuera de Vite, y ahi manda esta lista
    // y no la de arriba: sin ella `server-only` se resuelve por `default` y revienta.
    resolve: { conditions: ["react-server"], externalConditions: ["react-server"] },
  },
  test: {
    environment: "node",
    include: ["tests/**/*.test.ts"],
  },
});
