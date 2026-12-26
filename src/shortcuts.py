"""Icono y acceso directo de escritorio para SleeveSync."""
import os
import subprocess
import sys

import paths as rutas

FOLDER = rutas.CARPETA
NAME = "SleeveSync"


def icon_image(size=64, running=False):
    """Icono dibujado: tres barras de ecualizador."""
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle((0, 0, 255, 255), 56, fill="#16181d")
    for x, top, color in ((48, 112, "#e0529c"), (104, 48, "#7c5cff"),
                          (160, 84, "#2b8fd9")):
        draw.rounded_rectangle((x, top, x + 48, 208), 20, fill=color)
    if running:     # punto verde arriba a la derecha, como la marca de Windows
        draw.ellipse((148, 0, 255, 107), fill="#16181d")
        draw.ellipse((162, 3, 252, 93), fill="#35d07f")
    return img if size == 256 else img.resize((size, size), Image.LANCZOS)


def icon_images(sizes=(256, 48, 32, 16), running=False):
    """Genera varios tamaños desde una sola imagen base (arranque más rápido)."""
    from PIL import Image
    base = icon_image(256, running)
    return [base if s == 256 else base.resize((s, s), Image.LANCZOS)
            for s in sizes]


def save_mark(path):
    """Punto verde solo, para superponer en la barra de tareas."""
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    ImageDraw.Draw(img).ellipse((6, 6, 58, 58), fill="#35d07f",
                                outline="#0d3b25", width=4)
    img.save(path, bitmap_format="bmp", sizes=[(16, 16), (32, 32)])


def save_ico(path, running=False):
    """En formato BMP: la ventana de Windows no siempre lee iconos PNG."""
    icon_image(256, running).save(
        path, bitmap_format="bmp",
        sizes=[(s, s) for s in (16, 24, 32, 48, 64, 256)])


def windows_python():
    """pythonw.exe (sin consola) con una ruta que sobreviva actualizaciones."""
    folder = os.path.dirname(sys.executable)
    parts = folder.split("\\")
    if "WindowsApps" in parts[:-1]:
        # Python de la Store: su carpeta cambia de nombre en cada versión,
        # pero el alias del usuario no
        package = parts[parts.index("WindowsApps") + 1]
        family = package.split("_")[0] + "_" + package.split("__")[-1]
        alias = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft",
                             "WindowsApps", family, "pythonw.exe")
        if os.path.exists(alias):
            return alias
    python = os.path.join(folder, "pythonw.exe")
    return python if os.path.exists(python) else sys.executable


def launch():
    """(programa, argumentos) para abrir la ventana en Windows."""
    if rutas.EMPAQUETADO:
        return sys.executable, ""
    return windows_python(), '"' + os.path.join(FOLDER, "app.pyw") + '"'


def powershell(code, **variables):
    result = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command",
         "$ErrorActionPreference = 'Stop';"
         "[Console]::OutputEncoding = [Text.Encoding]::UTF8;" + code],
        capture_output=True, encoding="utf-8", errors="replace", timeout=40,
        env={**os.environ, **variables},
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if result.returncode:
        raise RuntimeError(result.stderr.strip()[-600:])
    return result.stdout.strip()


# Tarea programada y no la carpeta Inicio: con el Python de la Store, lo que
# se escribe en AppData puede quedar desviado donde Windows no lo ve
REGISTER = (
    "$user = [Security.Principal.WindowsIdentity]::GetCurrent().Name;"
    "$action = New-ScheduledTaskAction -Execute $env:LUCES_PYTHON "
    "-Argument (($env:LUCES_ARGS + ' --inicio').Trim()) "
    "-WorkingDirectory $env:LUCES_FOLDER;"
    "$trigger = New-ScheduledTaskTrigger -AtLogOn -User $user;"
    "$who = New-ScheduledTaskPrincipal -UserId $user "
    "-LogonType Interactive -RunLevel Limited;"
    # sin estas opciones Windows la corta a los 3 días o no la abre con batería
    "$set = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries "
    "-DontStopIfGoingOnBatteries -ExecutionTimeLimit 0 -Priority 4;"
    "Register-ScheduledTask -TaskName $env:LUCES_NAME -Action $action "
    "-Trigger $trigger -Principal $who -Settings $set -Force | Out-Null")


def set_autostart(on):
    """Abrir (o no) el programa al iniciar sesión."""
    script = os.path.join(FOLDER, "app.pyw")
    if sys.platform == "win32":
        if on:
            program, args = launch()
            powershell(REGISTER, LUCES_NAME=NAME, LUCES_FOLDER=FOLDER,
                       LUCES_PYTHON=program, LUCES_ARGS=args)
        else:
            powershell(
                "if (Get-ScheduledTask -TaskName $env:LUCES_NAME "
                "-ErrorAction SilentlyContinue) { Unregister-ScheduledTask "
                "-TaskName $env:LUCES_NAME -Confirm:$false }",
                LUCES_NAME=NAME)
        return
    if sys.platform == "darwin":
        raise RuntimeError("En macOS el inicio automático no está disponible")
    folder = os.path.join(os.path.expanduser("~"), ".config", "autostart")
    path = os.path.join(folder, "luces-al-ritmo.desktop")
    if on:
        os.makedirs(folder, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(f"[Desktop Entry]\nType=Application\nName={NAME}\n"
                    f'Exec="{sys.executable}" "{script}" --inicio\n'
                    f"Path={FOLDER}\nTerminal=false\n")
    elif os.path.exists(path):
        os.remove(path)


def create():
    """Crea el acceso directo y devuelve su ruta."""
    script = os.path.join(FOLDER, "app.pyw")
    if sys.platform == "win32":
        icon = os.path.join(rutas.DATOS, "luces.ico")
        save_ico(icon)
        program, args = launch()
        # Las rutas van por variables de entorno para no pelear con comillas.
        # GetFolderPath encuentra el escritorio aunque esté en OneDrive.
        code = (
            "$p = Join-Path ([Environment]::GetFolderPath('Desktop')) "
            "($env:LUCES_NAME + '.lnk');"
            "$s = (New-Object -ComObject WScript.Shell).CreateShortcut($p);"
            "$s.TargetPath = $env:LUCES_PYTHON;"
            "if ($env:LUCES_ARGS) { $s.Arguments = $env:LUCES_ARGS };"
            "$s.WorkingDirectory = $env:LUCES_FOLDER;"
            "$s.IconLocation = $env:LUCES_ICON + ',0';"
            "$s.Save(); Write-Output $p")
        return powershell(code, LUCES_NAME=NAME, LUCES_PYTHON=program,
                          LUCES_ARGS=args, LUCES_FOLDER=FOLDER,
                          LUCES_ICON=icon)
    if sys.platform == "darwin":
        raise RuntimeError("En macOS el acceso directo no está disponible")
    icon = os.path.join(FOLDER, "luces.png")
    icon_image(256).save(icon)
    try:
        desktop = subprocess.run(
            ["xdg-user-dir", "DESKTOP"], capture_output=True, text=True,
            timeout=5).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        desktop = ""
    desktop = desktop or os.path.join(os.path.expanduser("~"), "Desktop")
    os.makedirs(desktop, exist_ok=True)
    path = os.path.join(desktop, "luces-al-ritmo.desktop")
    with open(path, "w", encoding="utf-8") as f:
        f.write(f"[Desktop Entry]\nType=Application\nName={NAME}\n"
                f'Exec="{sys.executable}" "{script}"\n'
                f"Path={FOLDER}\nIcon={icon}\nTerminal=false\n")
    os.chmod(path, 0o755)
    return path


if __name__ == "__main__":
    print(create())
