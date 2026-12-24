"""Rutas y comandos que cambian entre el código fuente y la versión .exe."""
import os
import sys

VERSION = "1.1.0"
REPO = "https://github.com/ElKetemo/SleeveSync"

EMPAQUETADO = getattr(sys, "frozen", False)     # True dentro del .exe
CARPETA = os.path.dirname(os.path.abspath(sys.executable if EMPAQUETADO
                                          else __file__))
# Carpeta del proyecto cuando se ejecuta desde el código
RAIZ = os.path.dirname(CARPETA)
# Archivos que genera el programa (registro e icono)
DATOS = CARPETA
if EMPAQUETADO:
    DATOS = os.path.join(os.environ.get("LOCALAPPDATA")
                         or os.path.expanduser("~"), "SleeveSync")
    os.makedirs(DATOS, exist_ok=True)


def motor(python, *args):
    """Comando para abrir el motor de luces (engine.py o engine.exe)."""
    if EMPAQUETADO:
        return [os.path.join(CARPETA, "engine.exe"), *args]
    return [python, os.path.join(CARPETA, "engine.py"), *args]
