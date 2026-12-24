"""Control de reproducción: la aplicación elegida o la que esté sonando.

En Windows usa los controles multimedia del sistema (los mismos del panel de
volumen), así que no hace falta Spotify Premium ni permisos extra.
"""
import asyncio
import subprocess
import sys

ACTIONS = ("anterior", "pausa", "siguiente")
# nombres con los que Windows puede identificar a cada aplicación
ALIASES = {"msedge": ["msedge", "microsoftedge"],
           "firefox": ["firefox", "308046b0af4a39cb"]}
KEYS = {"anterior": 0xB1, "pausa": 0xB3, "siguiente": 0xB0}


def matches(app, source_id):
    """¿La sesión multimedia 'source_id' es de 'app' (p. ej. chrome.exe)?"""
    stem = app.lower().removesuffix(".exe")
    return any(a in source_id.lower() for a in ALIASES.get(stem, [stem]))


async def _windows_session(action, app):
    from winrt.windows.media.control import (
        GlobalSystemMediaTransportControlsSessionManager as Manager)
    manager = await Manager.request_async()
    if app:
        session = next((s for s in manager.get_sessions()
                        if matches(app, s.source_app_user_model_id)), None)
    else:
        session = manager.get_current_session()
    if session is None:
        return (f"{app or 'Ninguna aplicación'} no ofrece controles ahora. "
                "Reproduce algo primero.")
    method = {"anterior": session.try_skip_previous_async,
              "pausa": session.try_toggle_play_pause_async,
              "siguiente": session.try_skip_next_async}[action]
    if not await method():
        return "La aplicación no permite esa acción ahora"
    return ""


def control(action, app=None):
    """Ejecuta la acción. Devuelve '' si salió bien o un aviso para mostrar."""
    if sys.platform == "win32":
        try:
            return asyncio.run(_windows_session(action, app))
        except ImportError:
            # sin la librería: teclas multimedia (las recibe la que decida
            # Windows, no necesariamente la elegida)
            import ctypes
            for flags in (0, 2):        # pulsar y soltar
                ctypes.windll.user32.keybd_event(KEYS[action], 0, flags, 0)
            return ""
        except OSError as e:
            return f"No se pudo controlar: {e}"
    command = {"anterior": "previous", "pausa": "play-pause",
               "siguiente": "next"}[action]
    try:
        r = subprocess.run(["playerctl", command], capture_output=True,
                           timeout=5)
    except (OSError, subprocess.SubprocessError):
        return "Para controlar la reproducción instala playerctl"
    return "" if r.returncode == 0 else "No hay ningún reproductor activo"
