"""Las pruebas de la plataforma son un paquete, y las del detector no.

El motivo es prosaico y vale escribirlo para que nadie lo "limpie": mypy nombra cada
módulo por su ruta, y dos `conftest.py` sin paquete alrededor son dos módulos llamados
`conftest`, lo cual es un error y detiene la verificación de tipos de todo el repositorio.
Con este archivo, éste se llama `tests.conftest` y el del detector sigue siendo `conftest`.
"""
