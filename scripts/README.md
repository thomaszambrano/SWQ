# scripts

## Qué vive aquí

Utilidades del repositorio que se ejecutan solas, sin el entorno del workspace. Sólo biblioteca
estándar de Python, porque algunas corren en CI antes de que exista un entorno con dependencias.

| Script | Para qué |
|---|---|
| `hacer_pdf.py` | Convierte un documento de `docs/` en PDF imprimible, con pandoc y Chrome headless. Para los documentos que se usan lejos del computador, como la hoja de campo de la grabación. El PDF es derivado y está en `.gitignore`; la fuente es el `.md`. |
| `verificar_gitleaks.py` | Prueba controlada de la guarda de secretos: demuestra que un PAT de GitHub sintético es rechazado, que se rechaza por la regla correcta, y que un archivo inocuo no se marca. Corre en CI y desde `tests/test_guardas_secretos.py`. |

## Qué no

- Código de producto. Eso vive en `contracts/`, `detector/`, `platform/`, `simulator/`, `console/` o `device/`.
- Scripts con dependencias de terceros. Si uno las necesita, se convierte en un comando de un
  paquete del workspace.
- Secretos ni credenciales de ejemplo con forma válida. El token de prueba de
  `verificar_gitleaks.py` se arma en tiempo de ejecución justamente para que no exista como
  literal en el repositorio.
