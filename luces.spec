# Receta de PyInstaller: dos ejecutables que comparten las librerías
from PyInstaller.utils.hooks import collect_all

datas, binaries, hidden = [], [], ["luces"]
for package in ("winrt", "proctap", "pycaw", "comtypes", "pyaudiowpatch",
                "openrgb", "pystray", "spotipy"):
    d, b, h = collect_all(package)
    datas += d
    binaries += b
    hidden += h

ui = Analysis(["interfaz.pyw"], datas=datas, binaries=binaries,
              hiddenimports=hidden)
engine = Analysis(["motor.py"], datas=datas, binaries=binaries,
                  hiddenimports=hidden)

ui_exe = EXE(PYZ(ui.pure), ui.scripts, [], exclude_binaries=True,
             name="SleeveSync", console=False, icon="luces.ico")
# console=True para que funcionen las tuberías; la ventana se abre oculta
engine_exe = EXE(PYZ(engine.pure), engine.scripts, [], exclude_binaries=True,
                 name="motor", console=True, icon="luces.ico")

COLLECT(ui_exe, ui.binaries, ui.datas,
        engine_exe, engine.binaries, engine.datas, name="SleeveSync")
