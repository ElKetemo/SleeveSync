# Receta de PyInstaller: dos ejecutables que comparten las librerías
from PyInstaller.utils.hooks import collect_all

datas, binaries, hidden = [], [], ["engine"]
for package in ("winrt", "proctap", "pycaw", "comtypes", "pyaudiowpatch",
                "openrgb", "pystray", "spotipy"):
    d, b, h = collect_all(package)
    datas += d
    binaries += b
    hidden += h

SRC = "../src"
ui = Analysis([SRC + "/app.pyw"], pathex=[SRC], datas=datas, binaries=binaries,
              hiddenimports=hidden)
engine = Analysis([SRC + "/engine_main.py"], pathex=[SRC], datas=datas,
                  binaries=binaries,
                  hiddenimports=hidden)

ui_exe = EXE(PYZ(ui.pure), ui.scripts, [], exclude_binaries=True,
             name="SleeveSync", console=False, icon="sleevesync.ico")
# console=True para que funcionen las tuberías; la ventana se abre oculta
engine_exe = EXE(PYZ(engine.pure), engine.scripts, [], exclude_binaries=True,
                 name="engine", console=True, icon="sleevesync.ico")

COLLECT(ui_exe, ui.binaries, ui.datas,
        engine_exe, engine.binaries, engine.datas, name="SleeveSync")
