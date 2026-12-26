"""Interfaz gráfica para engine.py (WLED y OpenRGB sincronizados con audio)."""
import base64
import copy
import faulthandler
import importlib.util
import io
import json
import os
import queue
import shutil
import socket
import subprocess
import sys
import threading
import time
import tkinter as tk
import webbrowser
import traceback
from tkinter import colorchooser, filedialog, messagebox, simpledialog, ttk

import names as nombres
import animation
import switches
import taskbar
import popup
import volume
import player_bar
import timeline
import effects_window
import variations
import window_place
import updates
import paths as rutas

# Con pythonw no hay consola: evitamos errores al imprimir
for _name in ("stdout", "stderr"):
    if getattr(sys, _name) is None:
        setattr(sys, _name, open(os.devnull, "w"))

# Instancia única: si ya está abierta (p. ej. en la bandeja), se muestra esa
INSTANCE_PORT = 48765


def single_instance():
    """Devuelve el socket de escucha, o sale si el programa ya está abierto."""
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if sys.platform != "win32":
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        server.bind(("127.0.0.1", INSTANCE_PORT))
        server.listen()
        return server
    except OSError:
        server.close()
    try:
        with socket.create_connection(("127.0.0.1", INSTANCE_PORT), 1) as c:
            c.sendall(b"luces:mostrar")
            if c.recv(16) == b"luces:ok":
                raise SystemExit(0)
    except OSError:
        pass
    return None


INSTANCE = single_instance() if __name__ == "__main__" else None

# Registro de errores junto al programa
LOG = os.path.join(rutas.DATOS, "error.log")
try:
    _log = open(LOG, "w", encoding="utf-8")
except OSError:
    LOG = os.path.join(os.path.expanduser("~"), "luces_error.log")
    _log = open(LOG, "w", encoding="utf-8")
faulthandler.enable(_log)


def report(*exc):
    text = "".join(traceback.format_exception(*exc))
    _log.write(text)
    _log.flush()
    messagebox.showerror("Error", f"{text[-1500:]}\n\n{LOG}")


try:
    import shortcuts as acceso_directo
    import ambient as ambiente
    import hotkeys as atajos
    import help_texts as ayuda
    import media_controls as controles
    import effects as efectos
    import i18n as idiomas
    import engine as luces
    import backup as respaldo
    import openrgb_output as salida_openrgb
    import song_header as tarjeta
    from song_header import mix_color as song_header_mix
except Exception:
    tk.Tk().withdraw()
    report(*sys.exc_info())
    raise SystemExit(1)

CONFIG = os.path.join(os.path.expanduser("~"), ".luces_config.json")
FAVORITES = os.path.join(os.path.expanduser("~"), ".luces_favoritos.json")
COLORS = os.path.join(os.path.expanduser("~"), ".luces_colores.json")
GENRES_FILE = os.path.join(os.path.expanduser("~"), ".luces_generos.json")
W = 640                 # ancho del editor de segmentos
DEV_W = 365             # ancho del panel de modo desarrollador
VAR_LINE = {"oscuro": "#ffd54a", "claro": "#d9a400"}
VU = 0                  # el medidor está en la sección de intensidad
TINT = {"oscuro": 0.42, "claro": 0.28}     # fuerza del color de la canción
PALETTE_KEYS = ("auto", "calido", "cyberpunk", "hielo", "propia")

THEMES = {
    "oscuro": {
        "bg": "#14161b", "card": "#1e2129", "card2": "#252933",
        "fg": "#e9ecf2", "muted": "#98a0b0", "accent": "#7c5cff",
        "accent_hover": "#6b4be8", "empty": "#2c303b", "border": "#313644",
        "ok": "#2fa572", "warn": "#e69a2e", "err": "#e5484d",
    },
    "claro": {
        "bg": "#f3f4f7", "card": "#ffffff", "card2": "#eceef3",
        "fg": "#1b1d23", "muted": "#5d6472", "accent": "#5b3df5",
        "accent_hover": "#4c31d6", "empty": "#dce0e8", "border": "#cfd5e0",
        "ok": "#1e8758", "warn": "#c97a16", "err": "#cf3338",
    },
}

SOURCE_KEYS = ("todo", "bajos", "kicks", "caja", "voces", "agudos")
SOURCE_COLORS = {
    "todo": "#7c5cff", "bajos": "#e0529c", "kicks": "#e5484d",
    "caja": "#f08c2e", "voces": "#2fa572", "agudos": "#2b8fd9",
}
CLOSE_KEYS = ("preguntar", "cerrar", "bandeja")
OPENRGB_KEYS = ("repetir", "repartir")


def missing_libraries():
    """Librerías opcionales que no están en este Python."""
    if rutas.EMPAQUETADO:       # en el .exe ya van incluidas
        return []
    needed = {"pystray": "pystray", "openrgb": "openrgb-python"}
    if sys.platform == "win32":
        needed.update({"proctap": "proc-tap", "pycaw": "pycaw",
                       "psutil": "psutil"})
        needed.update({f"winrt.windows.{name.lower()}": f"winrt-Windows.{name}"
                       for name in ("Media.Control", "Foundation",
                                    "Foundation.Collections",
                                    "Storage.Streams")})
    elif sys.platform == "darwin":
        needed = {"openrgb": "openrgb-python"}
    missing = []
    for module, package in needed.items():
        try:
            found = importlib.util.find_spec(module)
        except ImportError:
            found = None
        if found is None:
            missing.append(package)
    return missing


def console_python():
    return sys.executable.replace("pythonw.exe", "python.exe")


def set_app_id():
    """Para que la barra de tareas de Windows use nuestro icono."""
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                "SleeveSync")
        except (OSError, AttributeError):
            pass


# ------------------------------------------------ lógica de segmentos
def segment(a, b, source="todo", effect="auto", reverse=False, name=""):
    d = {"a": a, "b": b, "source": source, "effect": effect,
         "reverse": reverse}
    if name:
        d["name"] = name
    return d


def split_even(n, count):
    count = max(1, min(count, n))
    cuts = [round(i * n / count) for i in range(count + 1)]
    return [segment(cuts[i] + 1, cuts[i + 1]) for i in range(count)]


def limits(segments, index, n):
    """Primer y último LED libre alrededor de un segmento."""
    s = segments[index]
    others = [o for i, o in enumerate(segments) if i != index]
    low = max([o["b"] for o in others if o["b"] < s["a"]], default=0) + 1
    high = min([o["a"] for o in others if o["a"] > s["b"]], default=n + 1) - 1
    return low, high


def set_range(segments, index, a, b, n):
    """Cambia el rango sin salir de la tira ni pisar a los vecinos."""
    low, high = limits(segments, index, n)
    a = max(low, min(a, high))
    segments[index]["a"], segments[index]["b"] = a, max(a, min(b, high))


def split_segment(segments, index):
    s = segments[index]
    if s["b"] <= s["a"]:
        return index
    middle = (s["a"] + s["b"]) // 2
    new = dict(s, a=middle + 1)
    new.pop("name", None)
    s["b"] = middle
    segments.insert(index + 1, new)
    return index + 1


def is_preset(segments, n):
    """True si no hay cambios manuales (ni nombres personalizados)."""
    if any(s.get("name") for s in segments):
        return False
    by_sound = split_even(n, 3)
    for s, source in zip(by_sound, ("bajos", "kicks", "agudos")):
        s["source"] = source
    return segments == by_sound or any(
        segments == split_even(n, count) for count in (1, 2, 3, 4, 6))


def rescale(segments, old, new):
    """Adapta los segmentos al cambiar la cantidad de LEDs."""
    result, end = [], 0
    for s in sorted(segments, key=lambda s: s["a"]):
        a = max(end + 1, round((s["a"] - 1) * new / old) + 1)
        b = min(new, max(a, round(s["b"] * new / old)))
        if a <= new:
            result.append(dict(s, a=a, b=b))
            end = b
    return result


def compute_ruler_step(n):
    """Intervalo legible para las marcas de la regla de LEDs."""
    for step in (1, 2, 5, 10, 15, 20, 25, 30, 50, 75, 100, 150, 200, 250, 500):
        if n / step <= 10:
            return step
    return 500


def parse_host_port(text, default_port=21324):
    raw = (text or "").strip()
    if not raw:
        return "", default_port
    if ":" in raw and raw.count(":") == 1:
        host, port_s = raw.split(":", 1)
        try:
            port = int(port_s)
            if 1 <= port <= 65535:
                return host.strip(), port
        except ValueError:
            pass
    return raw, default_port


def test_wled_http(host):
    """Consulta básica HTTP /json/info en un hilo secundario."""
    import urllib.request
    url = host if host.startswith(("http://", "https://")) else f"http://{host}"
    url = url.rstrip("/") + "/json/info"
    with urllib.request.urlopen(url, timeout=4) as resp:
        data = json.loads(resp.read().decode("utf-8", errors="replace"))
    name = data.get("name", "WLED")
    ver = data.get("ver", "?")
    leds = (data.get("leds") or {}).get("count", "?")
    return f"{name} v{ver} ({leds} LEDs)"


def _probe_wled_host(host, timeout=0.5):
    """Verifica si host responde como un controlador WLED (/json/info)."""
    import urllib.request
    url = f"http://{host}/json/info"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            if resp.status != 200:
                return None
            raw = resp.read(8192).decode("utf-8", errors="replace")
        data = json.loads(raw)
        if not isinstance(data, dict) or "ver" not in data or "leds" not in data:
            return None
        leds = int((data.get("leds") or {}).get("count") or 60)
        leds = max(1, min(2000, leds))
        return {
            "host": host,
            "name": str(data.get("name") or f"WLED {host}"),
            "ver": str(data.get("ver") or "?"),
            "leds": leds,
            "port": 21324,
        }
    except Exception:
        return None


def _local_ipv4_prefixes():
    """Prefijos /24 locales (ej. ['192.168.1.']) sin depender de librerías externas."""
    prefixes = set()
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 80))
            ip = s.getsockname()[0]
            if ip and not ip.startswith("127."):
                parts = ip.split(".")
                if len(parts) == 4:
                    prefixes.add(".".join(parts[:3]) + ".")
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if ip and not ip.startswith(("127.", "169.254.")):
                parts = ip.split(".")
                if len(parts) == 4:
                    prefixes.add(".".join(parts[:3]) + ".")
    except OSError:
        pass
    return sorted(prefixes)


def _mdns_probe_wled(timeout=1.2):
    """Consulta multicast mDNS rápida para _wled._tcp.local y devuelve IPs candidatas."""
    found = set()
    # Consulta DNS PTR para _wled._tcp.local
    qname = b"\x05_wled\x04_tcp\x05local\x00"
    query = b"\x00\x00\x00\x00\x00\x01\x00\x00\x00\x00\x00\x00" + qname + b"\x00\x0c\x00\x01"
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP) as s:
            s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
            s.settimeout(timeout)
            s.sendto(query, ("224.0.0.251", 5353))
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                try:
                    _, addr = s.recvfrom(4096)
                    if addr and addr[0] and not addr[0].startswith("127."):
                        found.add(addr[0])
                except socket.timeout:
                    break
    except OSError:
        pass
    return found


def discover_wled_devices():
    """Descubre controladores WLED en la red local (mDNS + wled.local + escaneo /24)."""
    from concurrent.futures import ThreadPoolExecutor, as_completed
    candidates = set(_mdns_probe_wled(timeout=1.0))
    candidates.add("wled.local")
    for prefix in _local_ipv4_prefixes()[:2]:
        for last in range(1, 255):
            candidates.add(f"{prefix}{last}")

    found_by_key = {}
    with ThreadPoolExecutor(max_workers=48) as pool:
        futures = [
            pool.submit(_probe_wled_host, host, 1.2 if host == "wled.local" else 0.45)
            for host in candidates
        ]
        for fut in as_completed(futures):
            info = fut.result()
            if not info:
                continue
            key = info["host"].lower()
            # Evitar duplicar wled.local si ya se encontró su IP con el mismo nombre y LEDs
            if key == "wled.local":
                if any(v["name"] == info["name"] and v["leds"] == info["leds"]
                       for v in found_by_key.values()):
                    continue
            found_by_key[key] = info
    return sorted(found_by_key.values(), key=lambda d: (d["name"].lower(), d["host"]))


HOTKEY_LABELS = {"encender": "hotkey_toggle", "efecto": "hotkey_effect",
                 "perfil": "hotkey_profile", "favorito": "hotkey_favorite"}


class App:
    def __init__(self, root):
        self.root = root
        self.set_icon()
        root.resizable(True, True)
        root.minsize(680, 560)
        root.rowconfigure(0, weight=1)
        root.columnconfigure(0, weight=1)
        saved = self.load()
        self.saved_window_size = saved.get("window_size")
        self.canvas_w = W
        self._canvas_sig = None
        self._led_items = []
        self._led_colors_cache = []
        self._seg_fx_items = []
        self._seg_fx_cache = []
        self._var_lines = []
        self._spec_items = []
        self._spec_vals_cache = []
        self._beat_items = []
        self._beat_state_cache = None
        self._pal_items = []
        self._pal_cache = None
        self._dev_outputs_cache = None
        self._dev_has_data = False
        self._geom_applied = False

        # Idioma y tema
        self.lang = saved.get("lang", "en")
        if self.lang not in idiomas.LANGS:
            self.lang = "en"
        self.theme = saved.get("theme", "oscuro")
        if self.theme not in THEMES:
            self.theme = "oscuro"
        self.dev_mode = bool(saved.get("dev_mode", False))
        self.dev_var = tk.BooleanVar(value=self.dev_mode)
        self.lang_var = tk.StringVar(value=idiomas.LANGS[self.lang])
        self.theme_var = tk.StringVar()

        # Dispositivos WLED (migración automática desde formato anterior)
        self.wled_devices = self.restore_wled_devices(saved)
        # Segmentos del controlador principal se guardan en self.wled_devices[0]
        prim_n = self.wled_devices[0]["leds"]
        if not self.wled_devices[0].get("segments"):
            self.wled_devices[0]["segments"] = self.restore_segments(saved, prim_n)

        # Config general
        self.spotify = tk.StringVar(value=saved.get("spotify", ""))
        self.delay = tk.StringVar(value=str(saved.get("delay", "0")))
        self.auto_audio_label = self.tr("auto_audio")
        raw_dev = saved.get("device", "")
        if not raw_dev or raw_dev == "Automático (salida de la PC)":
            raw_dev = self.auto_audio_label
        self.device = tk.StringVar(value=raw_dev)
        self.audio_devices_list = [self.auto_audio_label]
        if raw_dev != self.auto_audio_label:
            self.audio_devices_list.append(raw_dev)

        self.demo = tk.BooleanVar(value=False)
        self.brightness = tk.DoubleVar(value=saved.get("brightness", 60))
        self.gain = tk.DoubleVar(value=saved.get("gain", 100))
        self.brightness_text = tk.StringVar()
        self.gain_text = tk.StringVar()
        self.volume_bright = tk.BooleanVar(
            value=saved.get("volume_brightness", False))
        self.use_spotify = tk.BooleanVar(value=saved.get("use_spotify", True))
        self.variations = tk.BooleanVar(value=saved.get("variations", False))
        self.var_sens = tk.IntVar(value=saved.get("variation_sensitivity", 50))
        self.var_max = tk.IntVar(value=saved.get("variation_max", 15))
        self.on_close_key = saved.get("on_close", "preguntar")
        if self.on_close_key not in CLOSE_KEYS:
            self.on_close_key = "preguntar"
        self.on_close = tk.StringVar()

        self.profiles = saved.get("profiles")
        if not isinstance(self.profiles, dict):
            self.profiles = {}
        self.profile = tk.StringVar(value=saved.get("profile", ""))
        if self.profile.get() not in self.profiles:
            self.profile.set("")
        self.active = self.profile.get()

        self.vol_off = tk.DoubleVar(value=saved.get("volume_off", -45))
        self.vol_min = tk.DoubleVar(value=saved.get("volume_min", 0))
        self.vol_off_text, self.vol_min_text = tk.StringVar(), tk.StringVar()
        self.speed_rhythm = tk.BooleanVar(
            value=saved.get("speed_rhythm", False))
        self.speed_slow = tk.DoubleVar(value=saved.get("speed_slow", 70))
        self.speed_fast = tk.DoubleVar(value=saved.get("speed_fast", 140))
        self.speed_slow_text = tk.StringVar()
        self.speed_fast_text = tk.StringVar()

        self.use_openrgb = tk.BooleanVar(value=saved.get("openrgb", False))
        self.openrgb_address = tk.StringVar(value=saved.get(
            "openrgb_address", salida_openrgb.DEFAULT_ADDRESS))
        self.openrgb_mode_key = saved.get("openrgb_mode", "repetir")
        if self.openrgb_mode_key not in OPENRGB_KEYS:
            self.openrgb_mode_key = "repetir"
        self.openrgb_mode = tk.StringVar()
        self.openrgb_excluded = list(saved.get("openrgb_excluded", []))

        self.fade = tk.DoubleVar(value=saved.get("fade", 2.0))
        self.fade_text = tk.StringVar()
        self.autostart = tk.BooleanVar(value=saved.get("autostart", False))
        self.boot_lights = tk.BooleanVar(value=saved.get("boot_lights", True))
        self.boot_tray = tk.BooleanVar(value=saved.get("boot_tray", True))
        self.media = tk.BooleanVar(value=saved.get("windows_media", True))
        self.sleep = tk.StringVar(value=str(saved.get("sleep_minutes", 5)))
        self.hotkeys_on = tk.BooleanVar(value=saved.get("hotkeys_on", True))
        keys = saved.get("hotkeys", {})
        self.hotkey_vars = {
            a: tk.StringVar(value=keys.get(a, default))
            for a, default in atajos.DEFAULTS.items()}
        self.hotkey_text = tk.StringVar()
        self.hotkeys = None

        pause = saved.get("pause_mode", "apagar")
        self.pause_key = ambiente.pause_mode(pause)
        palette = saved.get("palette", "auto")
        self.palette_key = palette if palette in PALETTE_KEYS else "auto"
        custom = saved.get("custom_colors")
        if (not isinstance(custom, list) or len(custom) != 4 or
                ambiente.parse_palette(",".join(map(str, custom))) is None):
            custom = list(ambiente.CUSTOM_DEFAULT)
        self.custom_colors = custom
        self.pause_var, self.palette_var = tk.StringVar(), tk.StringVar()
        self.speed = tk.DoubleVar(value=saved.get("speed", 100))
        self.smooth = tk.DoubleVar(value=saved.get("smoothing", 0))
        self.speed_text, self.smooth_text = tk.StringVar(), tk.StringVar()
        self.identify_openrgb_var = tk.StringVar()
        self.proc_openrgb = False       # ¿el proceso maneja OpenRGB?
        self.beats_seen, self.beat_until, self.level = 0, 0.0, 0.0
        self.meter_items = None

        self.favorites = luces.load_favorites(FAVORITES)
        self.fav_segment = tk.StringVar()
        self.fav_effect = tk.StringVar()

        # Estado en vivo
        self.current = None
        self.tray = None
        self.events = queue.Queue()
        self.sel_name = tk.StringVar()
        self.sel_source = tk.StringVar()
        self.sel_effect = tk.StringVar()
        self.sel_a = tk.StringVar()
        self.sel_b = tk.StringVar()
        self.sel_count_text = tk.StringVar()
        self.sel_reverse = tk.BooleanVar(value=False)
        self.sel_enabled = tk.BooleanVar(value=True)
        self.seg_summary_text = tk.StringVar()

        # Cabecera / Reproducción actual
        self.badge_text = tk.StringVar()
        self.conn_text = tk.StringVar()
        self.status_notice = tk.StringVar(value="")

        self.groups = self.restore_groups(saved)
        self.group = tk.StringVar(value=next(iter(self.groups), ""))
        self.group_label = tk.StringVar()
        self.var_segments = set()
        self.timeline = None
        self.segment_open = False
        self.folded = set(saved.get("folded", []))
        self.var_notice = ""
        self.animations = tk.BooleanVar(value=saved.get("animations", True))
        view = saved.get("led_view", "smooth")
        self.led_view = view if view in ("smooth", "eco", "off") else "smooth"
        self.last_draw = 0.0
        self.shown_running = False
        pool = saved.get("variation_effects") or variations.KINDS
        self.var_pool = [k for k in pool if k in variations.KINDS
                         or k in efectos.EFFECTS] or list(variations.KINDS)
        self.effects_window = None
        self.genre_window = None
        self.genre_data = self.load_genre_data()
        self.song_genre = tk.StringVar()
        self.new_version = self.shown_version = None
        self.header_song = None
        self.animator = animation.Animator(self.root, self.can_animate)
        self.switches = switches.Switches(
            self.root, lambda: THEMES[self.theme]["accent"], self.can_animate)
        self.engine_visible = None
        self.info_window = None
        self.new_name = tk.StringVar()
        self.effect_vars = {e: tk.BooleanVar(value=False)
                            for e in sorted(efectos.EFFECTS)}
        self.genre_vars = {g: tk.BooleanVar(value=False)
                           for g in efectos.GENRE_KEYS}

        # Qué se está editando: ("wled", id) o ("openrgb", name)
        self.target_kind = "wled"
        self.target_id = self.wled_devices[0]["id"]
        self.own = self.restore_own(saved.get("own"))
        self.devices_found = dict(saved.get("openrgb_devices", {}))
        self.editing = tk.StringVar()
        self.selected = 0
        self.drag = None
        self.asking = False
        self.colors = None
        self.effects = []
        self.proc = None
        self.latest = None
        self.stopping = False
        self.inputs = []
        self.notice = ("", 0)
        self.cover_data = None
        self.cover_last_b64 = ""
        self.cover_image = None
        self.missing_libs = None    # None = aún comprobando en segundo plano
        self.dev_log_lines = []
        self.dev_last = None
        self.dev_vars = {}
        self.dev_window = None
        self.active_tab_index = 0
        self.tooltips = []
        self.target_map = {}

        # Variables sincronizadas para controles de ajustes
        self.wled_test_msg = tk.StringVar(value="")

        self.build_all()
        self.start_hotkeys()
        root.protocol("WM_DELETE_WINDOW", self.on_window_close)
        if INSTANCE:
            threading.Thread(target=self.listen, daemon=True).start()

        # Tareas pesadas en segundo plano: la ventana abre al instante
        root.after(20, self.start_background_checks)
        root.after(900, self.ensure_tray)
        root.bind("<Map>", self.window_shown, add="+")
        root.after(1500, self.check_updates)
        self.refresh()

    # ---------------------------------------------------------- i18n helpers
    def tr(self, key, **kwargs):
        return idiomas.t(self.lang, key, **kwargs)

    def source_label(self, key):
        return self.tr(f"source_{key}")

    def source_key_from_label(self, label):
        for k in SOURCE_KEYS:
            if self.source_label(k) == label:
                return k
        return "todo"

    def close_label(self, key):
        return self.tr({"preguntar": "on_close_ask",
                        "cerrar": "on_close_exit",
                        "bandeja": "on_close_tray"}[key])

    def close_key_from_label(self, label):
        for k in CLOSE_KEYS:
            if self.close_label(k) == label:
                return k
        return "preguntar"

    def openrgb_mode_label(self, key):
        return self.tr("openrgb_mode_repeat" if key == "repetir"
                       else "openrgb_mode_split")

    def openrgb_key_from_label(self, label):
        return "repartir" if label == self.openrgb_mode_label("repartir") else "repetir"

    def wled_mode_label(self, key):
        return self.tr("wled_mode_mirror" if key == "mirror"
                       else "wled_mode_custom")

    def effect_label(self, value):
        if value == "auto":
            return self.tr("status_auto_label")
        if value.startswith("group:"):
            return self.tr("status_group_prefix") + self.group_text(value[6:])
        return nombres.effect(self.lang, value)

    def effect_value(self, label):
        auto_lbl = self.tr("status_auto_label")
        grp_pref = self.tr("status_group_prefix")
        if label == auto_lbl:
            return "auto"
        if label.startswith(grp_pref):
            return "group:" + nombres.group_key(
                self.lang, label[len(grp_pref):], self.groups)
        return nombres.effect_key(self.lang, label)

    def group_text(self, key):
        return nombres.group(self.lang, key, self.groups)

    def effect_names(self):
        """Efectos ordenados por el nombre que se muestra."""
        return sorted(efectos.EFFECTS,
                      key=lambda e: nombres.effect(self.lang, e).lower())

    def pause_options(self):
        return [*ambiente.PAUSE_MODES, *self.effect_names()]

    def pause_label(self, key):
        if key in ambiente.PAUSE_MODES:
            return self.tr(f"pause_{key}")
        return self.effect_label(key)

    def theme_label(self, key):
        return self.tr("theme_dark" if key == "oscuro" else "theme_light")

    # ---------------------------------------------------------- arranque rápido
    def start_background_checks(self):
        """Lista dispositivos de audio y librerías faltantes sin bloquear la UI."""
        def list_audio():
            found = self.query_audio_devices()
            self.events.put(("audio_devices", found))

        def check_libs():
            self.events.put(("missing_libs", missing_libraries()))

        threading.Thread(target=list_audio, daemon=True).start()
        threading.Thread(target=check_libs, daemon=True).start()

    def set_icon(self):
        try:
            from PIL import ImageTk
            imgs = acceso_directo.icon_images((256, 48, 32, 16))
            self.icons = [ImageTk.PhotoImage(im) for im in imgs]
            self.root.iconphoto(True, *self.icons)
            if sys.platform == "win32":
                self.root.after(250, self.set_taskbar_icon)
        except Exception as e:
            _log.write(f"Sin icono: {e}\n")

    def set_taskbar_icon(self):
        try:
            import ctypes
            import windows_icon as icono_windows
            icon = os.path.join(rutas.DATOS, "luces.ico")
            acceso_directo.save_ico(icon)
            self.root.iconbitmap(default=icon)
            self.root.iconphoto(True, *self.icons)
            get_parent = ctypes.windll.user32.GetParent
            get_parent.argtypes = [ctypes.c_void_p]
            get_parent.restype = ctypes.c_void_p
            pythonw = console_python().replace("python.exe", "pythonw.exe")
            relaunch = (f'"{sys.executable}"' if rutas.EMPAQUETADO
                        else f'"{pythonw}" "{os.path.abspath(__file__)}"')
            icono_windows.set_window(
                get_parent(self.root.winfo_id()), icon,
                relaunch)
        except Exception as e:
            _log.write(f"Icono barra de tareas: {e}\n")
            _log.flush()

    # ---------------------------------------------------------- WLED helpers
    def restore_wled_devices(self, saved):
        raw = saved.get("wled_devices")
        devices = []
        if isinstance(raw, list):
            for i, d in enumerate(raw):
                if not isinstance(d, dict):
                    continue
                host, port = parse_host_port(
                    d.get("host", ""), int(d.get("port") or 21324))
                try:
                    leds = max(1, min(2000, int(d.get("leds") or 60)))
                except (ValueError, TypeError):
                    leds = 60
                did = str(d.get("id") or f"wled_{i + 1}")
                name = str(d.get("name") or f"WLED {i + 1}")
                enabled = bool(d.get("enabled", True))
                mode = d.get("mode", "custom" if i == 0 else "mirror")
                if mode not in ("custom", "mirror"):
                    mode = "custom" if i == 0 else "mirror"
                segs = d.get("segments")
                valid_segs = None
                if isinstance(segs, list) and segs:
                    try:
                        luces.parse_segments(json.dumps(segs), leds)
                        valid_segs = segs
                    except (ValueError, KeyError, TypeError):
                        valid_segs = None
                if not valid_segs:
                    valid_segs = [segment(1, leds)]
                devices.append({
                    "id": did, "name": name, "host": host, "port": port,
                    "leds": leds, "enabled": enabled, "mode": mode,
                    "segments": valid_segs,
                })
        if not devices:
            try:
                leds = max(1, min(2000, int(saved.get("leds", "60") or 60)))
            except (ValueError, TypeError):
                leds = 60
            host, port = parse_host_port(saved.get("wled", ""))
            segs = self.restore_segments(saved, leds)
            devices.append({
                "id": "wled_1",
                "name": "WLED 1",
                "host": host,
                "port": port,
                "leds": leds,
                "enabled": True,
                "mode": "custom",
                "segments": segs,
            })
        devices[0]["mode"] = "custom"
        return devices

    def primary_wled(self):
        return self.wled_devices[0]

    def get_wled(self, did):
        return next((d for d in self.wled_devices if d["id"] == did), None)

    def next_wled_id(self):
        existing = {d["id"] for d in self.wled_devices}
        i = 1
        while f"wled_{i}" in existing:
            i += 1
        return f"wled_{i}"

    # ---------------------------------------------------------- qué se edita
    @property
    def n(self):
        if self.target_kind == "openrgb":
            return self.own[self.target_id]["n"]
        dev = self.get_wled(self.target_id) or self.primary_wled()
        return dev["leds"]

    @n.setter
    def n(self, value):
        if self.target_kind == "openrgb":
            self.own[self.target_id]["n"] = value
        else:
            dev = self.get_wled(self.target_id) or self.primary_wled()
            dev["leds"] = value

    @property
    def segments(self):
        if self.target_kind == "openrgb":
            return self.own[self.target_id]["segments"]
        dev = self.get_wled(self.target_id) or self.primary_wled()
        return dev["segments"]

    @segments.setter
    def segments(self, value):
        if self.target_kind == "openrgb":
            self.own[self.target_id]["segments"] = value
        else:
            dev = self.get_wled(self.target_id) or self.primary_wled()
            dev["segments"] = value

    def is_mirror_target(self):
        if self.target_kind == "wled":
            dev = self.get_wled(self.target_id)
            return bool(dev and dev["id"] != self.primary_wled()["id"]
                        and dev["mode"] == "mirror")
        return False

    def restore_own(self, data):
        result = {}
        for name, design in (data if isinstance(data, dict) else {}).items():
            try:
                n = int(design["n"])
                luces.parse_segments(json.dumps(design["segments"]), n)
                if design["segments"]:
                    result[name] = {"n": n, "segments": design["segments"]}
            except (KeyError, TypeError, ValueError):
                pass
        return result

    def target_choices(self):
        self.target_map = {}
        labels = []
        prim_id = self.primary_wled()["id"]
        for d in self.wled_devices:
            tag = self.tr("wled_primary_tag") if d["id"] == prim_id else ""
            lbl = f"{d['name']}{tag} — {d['leds']} LEDs"
            if lbl in self.target_map:
                lbl = f"{lbl} [{d['id']}]"
            self.target_map[lbl] = ("wled", d["id"])
            labels.append(lbl)
        for name in dict.fromkeys([*self.devices_found, *self.own]):
            cnt = self.devices_found.get(name) or (
                self.own[name]["n"] if name in self.own else None)
            lbl = f"OpenRGB: {name}" + (f" — {cnt} LEDs" if cnt else "")
            self.target_map[lbl] = ("openrgb", name)
            labels.append(lbl)
        return labels

    def label_for_target(self, kind, tid):
        for lbl, val in self.target_map.items():
            if val == (kind, tid):
                return lbl
        return next(iter(self.target_map), "")

    def switch_target(self, kind, tid):
        if kind == "wled" and not self.get_wled(tid):
            tid = self.primary_wled()["id"]
        self.target_kind, self.target_id = kind, tid
        self.target_combo.config(values=self.target_choices())
        self.editing.set(self.label_for_target(kind, tid))
        self.selected, self.drag = 0, None
        self.close_segment_box()
        self.colors, self.effects = None, []
        self.copy_button.config(
            state="normal" if kind == "openrgb" else "disabled")
        self.show_selected()
        self.draw()

    def choose_target(self, _=None):
        sel = self.target_map.get(self.editing.get())
        if not sel:
            return
        kind, tid = sel
        if kind == "openrgb" and tid not in self.own:
            if not self.confirm(self.tr("dlg_custom_device_confirm",
                                        name=tid)):
                self.editing.set(
                    self.label_for_target(self.target_kind, self.target_id))
                return
            n = max(1, self.devices_found.get(tid, 1))
            self.own[tid] = {"n": n, "segments": [segment(1, n)]}
            self.switch_target(kind, tid)
            self.changed()
        else:
            self.switch_target(kind, tid)

    def copy_strip(self):
        """El dispositivo OpenRGB vuelve a copiar la tira principal."""
        if self.target_kind != "openrgb":
            return
        name = self.target_id
        if not self.confirm(self.tr("dlg_copy_strip_confirm", name=name)):
            return
        self.switch_target("wled", self.primary_wled()["id"])
        self.own.pop(name, None)
        self.target_combo.config(values=self.target_choices())
        self.changed()

    def wled_secondary_layouts(self):
        prim_id = self.primary_wled()["id"]
        return {
            d["id"]: {"n": d["leds"], "segments": d["segments"]}
            for d in self.wled_devices
            if d["id"] != prim_id and d["mode"] == "custom"
        }

    # ---------------------------------------------------------- construcción UI
    def build_all(self):
        """Construye (o reconstruye al cambiar idioma) toda la interfaz."""
        if hasattr(self, "notebook"):
            try:
                self.active_tab_index = self.notebook.index(
                    self.notebook.select())
            except tk.TclError:
                pass
        for child in self.root.winfo_children():
            child.destroy()
        self.inputs = []
        self.tooltips = []
        self.dev_vars = {}
        self._canvas_sig = None
        self._led_items = []
        self._led_colors_cache = []
        self._seg_fx_items = []
        self._seg_fx_cache = []
        self._var_lines = []
        self._spec_items = []
        self._spec_vals_cache = []
        self._beat_items = []
        self._beat_state_cache = None
        self._pal_items = []
        self._pal_cache = None
        self._dev_outputs_cache = None
        self._dev_has_data = False
        self.root.title(self.tr("app_title"))

        # Actualizar variables de etiquetas traducibles
        self.theme_var.set(self.theme_label(self.theme))
        self.lang_var.set(idiomas.LANGS[self.lang])
        self.on_close.set(self.close_label(self.on_close_key))
        self.openrgb_mode.set(self.openrgb_mode_label(self.openrgb_mode_key))
        self.auto_audio_label = self.tr("auto_audio")
        if self.device.get() in ("Automático (salida de la PC)",
                                 "Automático (salida del sistema)",
                                 "Automatic (system output)", ""):
            self.device.set(self.auto_audio_label)
        if self.audio_devices_list:
            self.audio_devices_list[0] = self.auto_audio_label

        self.outer = ttk.Frame(self.root, padding=12)
        self.outer.grid(row=0, column=0, sticky="nsew")
        self.outer.rowconfigure(0, weight=1)
        self.outer.columnconfigure(0, weight=1)

        # Columna principal
        main = ttk.Frame(self.outer)
        main.grid(row=0, column=0, sticky="nsew")
        main.rowconfigure(3, weight=1)
        main.columnconfigure(0, weight=1)

        # Panel lateral de modo desarrollador (oculto si dev_mode=False)
        self.create_dev_window(hidden=True)
        if self.dev_mode:       # cuando la principal ya está en pantalla
            self.root.after(400, self.show_dev_window)

        # --- 1. Header superior
        header = ttk.Frame(main)
        header.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        header.columnconfigure(0, weight=1)
        title_box = ttk.Frame(header)
        title_box.grid(row=0, column=0, sticky="w")
        ttk.Label(title_box, text=self.tr("app_title"),
                  style="Title.TLabel").pack(side="left")
        # --- 2. Barra compacta de Perfil
        pbar = ttk.Frame(header)
        pbar.grid(row=0, column=1, sticky="e")
        lbl_prof = ttk.Label(pbar, text=self.tr("profile_label"))
        lbl_prof.pack(side="left")
        self.tip(lbl_prof, "help_profile", icon=True)
        self.profile_combo = ttk.Combobox(
            pbar, textvariable=self.profile, width=16, state="readonly",
            values=sorted(self.profiles))
        self.profile_combo.pack(side="left", padx=6)
        self.profile_combo.bind(
            "<<ComboboxSelected>>",
            lambda _: self.load_profile(self.profile.get()))
        for key, cmd in (("profile_save", self.save_profile),
                         ("profile_save_as", self.save_profile_as),
                         ("profile_delete", self.delete_profile)):
            ttk.Button(pbar, text=self.tr(key), command=cmd).pack(
                side="left", padx=(4, 0))

        # --- 3. Tarjeta de Reproducción Actual (Canción + Favorito + Controles)
        self.build_now_playing_card(main)

        # --- 4. Pestañas principales
        self.notebook = ttk.Notebook(main)
        self.notebook.grid(row=3, column=0, sticky="nsew", pady=(8, 0))

        lights_tab = ttk.Frame(self.notebook, padding=10)
        groups = ttk.Frame(self.notebook, padding=10)
        favorites = ttk.Frame(self.notebook, padding=10)
        devices_tab = ttk.Frame(self.notebook, padding=10)
        settings_tab = ttk.Frame(self.notebook, padding=10)

        self.notebook.add(lights_tab, text=self.tr("tab_lights"))
        self.notebook.add(groups, text=self.tr("tab_groups"))
        self.notebook.add(favorites, text=self.tr("tab_favorites"))
        self.notebook.add(devices_tab, text=self.tr("tab_devices"))
        self.notebook.add(settings_tab, text=self.tr("tab_settings"))

        # Info: a la derecha del todo, separado de las pestañas
        info = self.info_button = ttk.Button(
            main, text=self.info_label(), command=self.show_info,
                          style="Info.TButton")
        info.place(in_=self.notebook, relx=1.0, y=0, anchor="ne")
        info.lift()

        self.lights_scroll, lights_inner = ayuda.scrollable(lights_tab)
        self.build_lights(lights_inner)
        self.build_groups(groups)
        self.build_favorites(favorites)
        self.devices_scroll, devices_inner = ayuda.scrollable(devices_tab)
        self.build_devices(devices_inner)
        self.scroll_canvas, settings_inner = ayuda.scrollable(settings_tab)
        self.build_settings(settings_inner)

        try:
            self.notebook.select(min(self.active_tab_index, 4))
        except tk.TclError:
            pass

        # --- 5. Barra de acciones principales (Iniciar/Detener + Bandeja)
        foot = ttk.Frame(main)
        foot.grid(row=4, column=0, sticky="ew", pady=(10, 0))
        foot.columnconfigure(0, weight=1)
        self.button = ttk.Button(
            foot,
            text=self.tr("btn_stop" if self.proc else "btn_start"),
            command=self.toggle,
            style="Accent.TButton")
        self.button.grid(row=0, column=0, sticky="ew", padx=(0, 8))
        ttk.Button(foot, text=self.tr("btn_minimize_tray"),
                   command=self.minimize).grid(row=0, column=1, sticky="e")

        # Restaurar estado de widgets si hay un proceso activo
        if self.proc:
            for w in self.inputs:
                w.config(state="disabled")
            self.audio_combo.config(state="disabled")

        self.update_labels()
        self.apply_theme()
        self.show_selected()
        self.show_group()
        self.show_favorites()
        self.refresh_wled_table()
        self.update_header_summary()
        self.show_cover(self.cover_last_b64)
        self.update_running_badge()
        if not self._geom_applied and isinstance(self.saved_window_size, (list, tuple)) and len(self.saved_window_size) == 2:
            try:
                rw, rh = int(self.saved_window_size[0]), int(self.saved_window_size[1])
                if rw >= 680 and rh >= 560:
                    sw = self.root.winfo_screenwidth()
                    sh = self.root.winfo_screenheight()
                    rw = min(rw, max(680, sw - 40))
                    rh = min(rh, max(560, sh - 60))
                    self.root.geometry(f"{rw}x{rh}")
            except (ValueError, TypeError):
                pass
        self._geom_applied = True

    def tip(self, widget, key, icon=False):
        item = ayuda.attach_widget(
            widget, self.tr(key), lambda: THEMES[self.theme], add_icon=icon)
        if item:
            self.tooltips.append(item)

    def build_now_playing_card(self, parent):
        card = self.np_card = ttk.Frame(parent, style="Card.TFrame",
                                        padding=(0, 0, 0, 8))
        card.grid(row=2, column=0, sticky="ew", pady=(0, 2))
        card.columnconfigure(1, weight=1)

        # Portada, título y favorito sobre el color de la canción
        c = THEMES[self.theme]
        head = self.header = tarjeta.SongHeader(card, c, TINT[self.theme])
        head.canvas.grid(row=0, column=0, columnspan=2, sticky="ew")
        # Barra de reproducción y botones, sobre el color de la canción
        if self.timeline is None:
            self.timeline = timeline.Timeline()
        self.player = player_bar.PlayerBar(
            head, self.timeline, self.player_action, self.player_visible,
            self.is_favorite)
        self.player.tips = {
            "effect": self.tr("btn_change_effect"),
            "colors": self.tr("btn_change_colors"),}

        self.player.tips.update({
            key: self.tr(f"tip_{key}")
            for key in ("volume", "prev", "next", "play", "pause",
                        "star", "unstar")})
        # "Editar" junto al género abre la lista de géneros
        head.on_link = self.open_genre_list

        # Línea discreta de estado / conexiones
        self.conn_label = ttk.Label(card, textvariable=self.conn_text,
                                    style="CardMuted.TLabel", wraplength=W - 12)
        self.conn_label.grid(row=1, column=0, columnspan=2, sticky="w",
                             padx=10, pady=(6, 0))

    def card_colors(self):
        """Colores de la canción en marcha, o los elegidos a mano."""
        running = self.proc and self.current
        return tuple((self.current.get("palette") if running
                      else self.current_colors()) or ())

    def tint_card(self, animate=True):
        """El color principal en uso, detrás de la canción."""
        colors = self.card_colors()
        self.header.tint(colors[0] if colors else None, animate)

    def build_lights(self, lights):
        lights.columnconfigure(0, weight=1)
        # Selector de dispositivo (compacto y alineado al ancho W)
        which = ttk.Frame(lights)
        which.grid(row=0, column=0, sticky="ew", pady=(0, 5))
        lbl_dev = ttk.Label(which, text=self.tr("editing_label"))
        lbl_dev.pack(side="left")
        self.tip(lbl_dev, "help_editing", icon=True)
        choices = self.target_choices()
        self.target_combo = ttk.Combobox(
            which, textvariable=self.editing, width=26, state="readonly",
            values=choices)
        self.editing.set(
            self.label_for_target(self.target_kind, self.target_id))
        self.target_combo.pack(side="left", fill="x", expand=True, padx=6)
        self.target_combo.bind("<<ComboboxSelected>>", self.choose_target)
        ttk.Button(which, text="WLED...",
                   command=self.open_wled_settings).pack(side="left")
        ttk.Button(which, text="OpenRGB",
                   command=self.list_openrgb).pack(side="left", padx=(4, 0))
        self.copy_button = ttk.Button(
            which, text=self.tr("btn_copy_primary"),
            command=self.copy_strip,
            state="normal" if self.target_kind == "openrgb" else "disabled")
        self.copy_button.pack(side="left", padx=(4, 0))

        # Resumen exacto de LEDs
        ttk.Label(lights, textvariable=self.seg_summary_text,
                  style="Muted.TLabel").grid(row=1, column=0, sticky="w",
                                             pady=(0, 2))

        # División rápida: lista desplegable arriba a la derecha
        self.split_options = {str(c): c for c in (1, 2, 3, 4, 6)}
        self.split_options[self.tr("btn_by_bands")] = 0
        self.split_var = tk.StringVar(value=self.tr("divide_into"))
        split_combo = ttk.Combobox(
            lights, textvariable=self.split_var, width=16, state="readonly",
            values=list(self.split_options))
        split_combo.grid(row=1, column=0, sticky="e", pady=(0, 3))
        split_combo.bind("<<ComboboxSelected>>", self.choose_split)

        # Canvas con vista en vivo + regla de LEDs + bloques de segmentos
        self.canvas = tk.Canvas(lights, width=self.canvas_w, height=142,
                                highlightthickness=0)
        self.canvas.grid(row=2, column=0, sticky="ew")
        self.canvas.bind("<ButtonPress-1>", self.press)
        self.canvas.bind("<B1-Motion>", self.motion)
        self.canvas.bind("<ButtonRelease-1>", self.release)
        self.canvas.bind("<Motion>", self.hover)
        self.canvas.bind("<Double-Button-1>", self.double_click_segment)
        self.canvas.bind("<Configure>", self.on_canvas_resize)

        self.canvas_hint_lbl = ttk.Label(lights, style="Muted.TLabel",
                                         wraplength=self.canvas_w,
                                         text=self.tr("canvas_hint"))
        self.var_notice = ""       # etiqueta nueva
        self.canvas_hint_lbl.grid(row=3, column=0, sticky="ew", pady=(1, 4))

        # Editor del segmento seleccionado (con Nombre editable!)
        # solo se ve mientras hay un segmento elegido
        box = self.seg_box = ttk.LabelFrame(lights, padding=(10, 6))
        head = ttk.Frame(box)
        ttk.Label(head, text=self.tr("seg_frame_title")).pack(side="left")
        ttk.Button(head, text="✕", width=2, style="Fold.TButton",
                   command=self.close_segment_box).pack(side="left", padx=6)
        box["labelwidget"] = head
        box.grid(row=5, column=0, sticky="ew", pady=6)
        if not self.segment_open:
            box.grid_remove()
        box.columnconfigure(1, weight=1)
        box.columnconfigure(3, weight=1)

        ttk.Label(box, text=self.tr("seg_name")).grid(row=0, column=0,
                                                      sticky="w")
        name_row = ttk.Frame(box)
        name_row.grid(row=0, column=1, sticky="ew", padx=6, pady=2)
        self.name_entry = ttk.Entry(name_row, textvariable=self.sel_name,
                                    width=16)
        self.name_entry.pack(side="left", fill="x", expand=True)
        self.name_entry.bind("<Return>", self.edit_seg_name)
        self.name_entry.bind("<FocusOut>", self.edit_seg_name)

        range_box = ttk.Frame(box)
        range_box.grid(row=0, column=2, columnspan=3, sticky="w", padx=(6, 0))
        ttk.Label(range_box, text=self.tr("seg_from")).pack(side="left")
        for var in (self.sel_a, self.sel_b):
            if var is self.sel_b:
                ttk.Label(range_box, text=self.tr("seg_to")).pack(
                    side="left", padx=(8, 0))
            spin = ttk.Spinbox(range_box, textvariable=var, width=5,
                               from_=1, to=2000, command=self.edit_range)
            spin.pack(side="left", padx=4)
            spin.bind("<Return>", self.edit_range)
            spin.bind("<FocusOut>", self.edit_range)
        ttk.Label(range_box, textvariable=self.sel_count_text,
                  style="Muted.TLabel").pack(side="left", padx=(4, 0))

        lbl_src = ttk.Label(box, text=self.tr("seg_source"))
        lbl_src.grid(row=1, column=0, sticky="w")
        self.tip(lbl_src, "help_source", icon=True)
        self.source_combo = ttk.Combobox(
            box, textvariable=self.sel_source, width=16, state="readonly",
            values=[self.source_label(k) for k in SOURCE_KEYS])
        self.source_combo.grid(row=1, column=1, sticky="ew", padx=6, pady=2)
        self.source_combo.bind("<<ComboboxSelected>>", self.edit_selected)

        lbl_fx = ttk.Label(box, text=self.tr("seg_effect"))
        lbl_fx.grid(row=1, column=2, sticky="w", padx=(6, 0))
        self.tip(lbl_fx, "help_effect", icon=True)
        self.effect_combo = ttk.Combobox(
            box, textvariable=self.sel_effect, width=16, state="readonly",
            values=self.effect_choices())
        self.effect_combo.grid(row=1, column=3, sticky="ew", padx=6, pady=2)
        self.effect_combo.bind("<<ComboboxSelected>>", self.edit_selected)

        flags_row = ttk.Frame(box)
        flags_row.grid(row=2, column=0, columnspan=3, sticky="w", pady=(4, 0))
        chk_rev = ttk.Checkbutton(flags_row, text=self.tr("seg_reverse"),
                                  variable=self.sel_reverse,
                                  command=self.edit_selected)
        chk_rev.pack(side="left")
        self.tip(chk_rev, "help_reverse", icon=True)
        chk_en = ttk.Checkbutton(flags_row, text=self.tr("seg_enabled"),
                                 variable=self.sel_enabled,
                                 command=self.edit_selected)
        chk_en.pack(side="left", padx=(12, 0))
        self.tip(chk_en, "help_seg_enabled", icon=True)

        seg_btns = ttk.Frame(box)
        seg_btns.grid(row=2, column=3, columnspan=2, sticky="e", pady=(4, 0))
        ttk.Button(seg_btns, text=self.tr("btn_split"),
                   command=self.split).pack(side="left")
        ttk.Button(seg_btns, text=self.tr("btn_delete"),
                   command=self.delete).pack(side="left", padx=(5, 0))

        # Intensidad y respuesta de audio
        ibox = self.section(lights, "intensity_frame_title", "intensity",
                            row=6, sticky="ew")
        ibox.columnconfigure(1, weight=1)
        for i, (key, tip_key, var, low, high, command, shown) in enumerate([
                ("lbl_brightness", "help_brightness", self.brightness, 0, 100,
                 self.set_brightness, self.brightness_text),
                ("lbl_gain", "help_gain", self.gain, 25, 300,
                 self.set_gain, self.gain_text),
                ("lbl_speed", "help_speed", self.speed, 25, 200,
                 self.set_speed, self.speed_text),
                ("lbl_smooth", "help_smooth", self.smooth, 0, 100,
                 self.set_smooth, self.smooth_text)]):
            lbl = ttk.Label(ibox, text=self.tr(key))
            lbl.grid(row=i, column=0, sticky="w")
            self.tip(lbl, tip_key, icon=True)
            ttk.Scale(ibox, from_=low, to=high, variable=var,
                      command=command).grid(row=i, column=1, sticky="ew",
                                            padx=8, pady=1)
            ttk.Label(ibox, textvariable=shown, width=6,
                      anchor="e").grid(row=i, column=2)

        # Medidor de nivel y punto que marca cada golpe
        lbl = ttk.Label(ibox, text=self.tr("lbl_level"))
        lbl.grid(row=4, column=0, sticky="w")
        self.tip(lbl, "help_level", icon=True)
        self.meter = tk.Canvas(ibox, width=1, height=12, highlightthickness=0)
        self.meter.grid(row=4, column=1, columnspan=2, sticky="ew", padx=8,
                        pady=(4, 2))
        self.meter.bind("<Configure>", lambda _: self.draw_meter())

        chk_vb = ttk.Checkbutton(
            ibox, text=self.tr("chk_volume_bright"),
            variable=self.volume_bright, command=self.set_volume_bright)
        chk_vb.grid(row=5, column=0, columnspan=3, sticky="w", pady=(4, 0))
        self.tip(chk_vb, "help_volume_bright", icon=True)

        vbox = self.volume_box = ttk.Frame(ibox)
        vbox.grid(row=6, column=0, columnspan=3, sticky="ew")
        vbox.columnconfigure(1, weight=1)
        for i, (key, tip_key, var, low, high, shown) in enumerate([
                ("lbl_vol_off", "help_vol_off", self.vol_off, -60, -18,
                 self.vol_off_text),
                ("lbl_vol_min", "help_vol_min", self.vol_min, 0, 100,
                 self.vol_min_text)]):
            lbl = ttk.Label(vbox, text=self.tr(key))
            lbl.grid(row=i, column=0, sticky="w", padx=(20, 0))
            self.tip(lbl, tip_key, icon=True)
            ttk.Scale(vbox, from_=low, to=high, variable=var,
                      command=self.set_volume_range).grid(
                          row=i, column=1, sticky="ew", padx=8, pady=1)
            ttk.Label(vbox, textvariable=shown, width=7,
                      anchor="e").grid(row=i, column=2)
        self.show_volume_box()

        chk_sr = ttk.Checkbutton(
            ibox, text=self.tr("chk_speed_rhythm"),
            variable=self.speed_rhythm, command=self.set_speed_rhythm)
        chk_sr.grid(row=7, column=0, columnspan=3, sticky="w", pady=(4, 0))
        self.tip(chk_sr, "help_speed_rhythm", icon=True)

        sbox = self.rhythm_box = ttk.Frame(ibox)
        sbox.grid(row=8, column=0, columnspan=3, sticky="ew")
        sbox.columnconfigure(1, weight=1)
        for i, (key, var, low, high, shown) in enumerate([
                ("lbl_speed_slow", self.speed_slow, 25, 100,
                 self.speed_slow_text),
                ("lbl_speed_fast", self.speed_fast, 100, 200,
                 self.speed_fast_text)]):
            ttk.Label(sbox, text=self.tr(key)).grid(
                row=i, column=0, sticky="w", padx=(20, 0))
            ttk.Scale(sbox, from_=low, to=high, variable=var,
                      command=self.send_speed_rhythm).grid(
                          row=i, column=1, sticky="ew", padx=8, pady=1)
            ttk.Label(sbox, textvariable=shown, width=7,
                      anchor="e").grid(row=i, column=2)
        self.show_rhythm_box()

        chk_sp = ttk.Checkbutton(
            ibox, text=self.tr("chk_use_spotify"),
            variable=self.use_spotify, command=self.set_spotify)
        chk_sp.grid(row=9, column=0, columnspan=3, sticky="w", pady=(4, 0))
        self.tip(chk_sp, "help_use_spotify", icon=True)

        self.build_variations(lights)

    def section(self, parent, title, name, **grid):
        """Recuadro con una flechita para plegarlo; devuelve su interior."""
        box = ttk.LabelFrame(parent, padding=(10, 6))
        box.grid(column=0, **grid)
        box.columnconfigure(0, weight=1)
        inner = ttk.Frame(box)
        inner.grid(row=0, column=0, sticky="ew")
        # sin esta línea el recuadro no se achica al ocultar el interior
        ttk.Frame(box, height=1).grid(row=1, column=0)

        def show():
            folded = name in self.folded
            button.config(text=("▸ " if folded else "▾ ") + self.tr(title))
            if folded:
                inner.grid_remove()
                box.configure(style="Folded.TLabelframe", padding=0)
            else:
                inner.grid()
                box.configure(style="TLabelframe", padding=(10, 6))

        def toggle():
            self.folded.symmetric_difference_update([name])
            show()
            self.save()

        button = ttk.Button(box, style="Fold.TButton", command=toggle)
        box["labelwidget"] = button
        show()
        return inner

    def close_segment_box(self):
        self.segment_open = False
        self.seg_box.grid_remove()

    def open_segment_box(self):
        self.segment_open = True
        self.seg_box.grid()

    def build_variations(self, lights):
        box = self.section(lights, "var_title", "variations",
                           row=7, sticky="ew", pady=(6, 0))
        box.columnconfigure(1, weight=1)
        check = ttk.Checkbutton(box, text=self.tr("var_enable"),
                                variable=self.variations,
                                command=self.toggle_variations)
        check.grid(row=0, column=0, columnspan=2, sticky="w")
        self.tip(check, "help_variations", icon=True)
        buttons = ttk.Frame(box)
        buttons.grid(row=0, column=2, sticky="e")
        ttk.Button(buttons, text=self.tr("var_effects_button"),
                   command=self.open_effects_window).pack(side="left",
                                                          padx=(0, 6))
        ttk.Button(buttons, text=self.tr("var_test"),
                   command=self.test_variation).pack(side="left")
        self.var_max_text = tk.StringVar(value=f"{self.var_max.get()} s")
        for row, (key, var, low, high) in enumerate(
                [("var_sensitivity", self.var_sens, 0, 100),
                 ("var_duration", self.var_max, 5, 40)], 1):
            ttk.Label(box, text=self.tr(key)).grid(row=row, column=0,
                                                   sticky="w")
            ttk.Scale(box, from_=low, to=high, variable=var,
                      command=self.set_variations).grid(
                          row=row, column=1, sticky="ew", padx=8)
        ttk.Label(box, textvariable=self.var_max_text, width=6,
                  anchor="e").grid(row=2, column=2)

    def variation_values(self):
        sens = max(0, min(100, int(float(self.var_sens.get())))) / 100
        return sens, max(5, min(40, int(float(self.var_max.get()))))

    def show_variation(self, info):
        """Avisa bajo los segmentos cuál varía mientras dura."""
        segments, notice = set(), ""
        if info:
            name = ""
            if self.target_kind == "openrgb":
                name = self.target_id
            elif f"wled:{self.target_id}" in info["segments"]:
                name = f"wled:{self.target_id}"
            segments = set(info["segments"].get(name, []))
            if segments:
                notice = self.tr(
                    "var_active", kind=(
                        self.tr(f"var_kind_{info['kind']}")
                        if info["kind"] in variations.KINDS
                        else nombres.effect(self.lang, info["kind"])),
                    segments=", ".join(str(i + 1) for i in sorted(segments)))
                if info["rare"]:
                    notice += " · " + self.tr("var_rare")
        self.var_segments = segments
        label = getattr(self, "canvas_hint_lbl", None)
        if label and notice != self.var_notice:
            label.config(text=notice or self.tr("canvas_hint"),
                         style="Notice.TLabel" if notice else "Muted.TLabel")
        appeared = notice and notice != self.var_notice
        self.var_notice = notice
        if appeared:
            self.flash_notice()

    def can_animate(self):
        try:
            return (self.animations.get()
                    and self.root.state() not in ("withdrawn", "iconic"))
        except tk.TclError:
            return False

    def set_animations(self):
        self.header.animate = self.animations.get()
        self.save()

    def flash_notice(self):
        """El aviso y las líneas aparecen resaltados y se asientan."""
        c = THEMES[self.theme]

        def apply(t):
            ttk.Style().configure(
                "Notice.TLabel", background=c["bg"],
                foreground=song_header_mix(c["accent"], c["fg"], t))
            for line, i in self._var_lines:
                if i in self.var_segments:
                    self.canvas.itemconfigure(line, fill=song_header_mix(
                        c["fg"], VAR_LINE[self.theme], t))

        self.animator.run("notice", apply)

    def load_genre_data(self):
        try:
            with open(GENRES_FILE, encoding="utf-8") as f:
                data = json.load(f)
            return {"songs": dict(data.get("songs", {})),
                    "pools": dict(data.get("pools", {}))}
        except (OSError, ValueError, AttributeError, TypeError):
            return {"songs": {}, "pools": {}}

    def save_genres(self):
        try:
            with open(GENRES_FILE + ".tmp", "w", encoding="utf-8") as f:
                json.dump(self.genre_data, f, ensure_ascii=False)
            os.replace(GENRES_FILE + ".tmp", GENRES_FILE)
        except OSError as error:
            self.notify(str(error))
        self.send("genres")

    def set_song_genre(self):
        """Corrige el género de la canción que suena y lo recuerda."""
        if not self.header_song:
            self.song_genre.set("")
            self.notify(self.tr("genre_no_song"))
            return
        songs = self.genre_data["songs"]
        if self.song_genre.get():
            songs[self.header_song] = self.song_genre.get()
        else:
            songs.pop(self.header_song, None)
        self.save_genres()

    def open_genre_window(self):
        if self.genre_window and self.genre_window.alive():
            self.genre_window.win.lift()
            return
        self.genre_window = effects_window.GenreWindow(
            self, THEMES[self.theme])

    def open_effects_window(self):
        if self.effects_window and self.effects_window.alive():
            self.effects_window.win.lift()
            return
        self.effects_window = effects_window.EffectsWindow(
            self, THEMES[self.theme])

    def set_var_pool(self, keys):
        self.var_pool = list(keys)
        self.send("varpool " + ",".join(self.var_pool))
        self.save()

    def set_variations(self, _=None):
        sens, longest = self.variation_values()
        self.var_max_text.set(f"{longest} s")
        self.send(f"variations {int(self.variations.get())} {sens} {longest}")
        self.save()

    def confirm_flashes(self):
        return messagebox.askyesno(self.tr("var_title"),
                                   self.tr("var_warning"), icon="warning")

    def toggle_variations(self):
        if self.variations.get() and not self.confirm_flashes():
            self.variations.set(False)
        self.set_variations()

    def test_variation(self):
        if not self.proc:
            self.notify(self.tr("var_test_stopped"))
        elif self.variations.get() or self.confirm_flashes():
            self.send("vartest")

    def build_groups(self, tab):
        top = ttk.Frame(tab)
        top.grid(row=0, column=0, sticky="ew")
        ttk.Label(top, text=self.tr("group_label")).pack(side="left")
        self.group_combo = ttk.Combobox(
            top, textvariable=self.group_label, width=18, state="readonly",
            values=[self.group_text(g) for g in self.groups])
        self.group_label.set(self.group_text(self.group.get()))
        self.group_combo.pack(side="left", padx=8)
        self.group_combo.bind("<<ComboboxSelected>>",
                              self.choose_group)
        ttk.Button(top, text=self.tr("group_rename"),
                   command=self.rename_group).pack(side="left", padx=(0, 4))
        ttk.Button(top, text=self.tr("group_delete"),
                   command=self.delete_group).pack(side="left")
        ttk.Entry(top, textvariable=self.new_name, width=16).pack(
            side="left", padx=(18, 6))
        ttk.Button(top, text=self.tr("group_create"),
                   command=self.create_group).pack(side="left")
        for row, (key, variables) in enumerate(
                [("group_effects_title", self.effect_vars),
                 ("group_genres_title", self.genre_vars)], 1):
            box = ttk.LabelFrame(tab, text=self.tr(key), padding=8)
            box.grid(row=row, column=0, sticky="ew", pady=(10, 0))
            translate = (nombres.effect if variables is self.effect_vars
                         else nombres.genre)
            items = sorted(variables.items(),
                           key=lambda i: translate(self.lang, i[0]).lower()
                           ) if translate is nombres.effect else variables.items()
            for i, (name, var) in enumerate(items):
                ttk.Checkbutton(box, text=translate(self.lang, name),
                                variable=var,
                                command=self.edit_group).grid(
                    row=i // 6, column=i % 6, sticky="w", padx=4, pady=1)
        ttk.Button(tab, text=self.tr("genre_fx_button"),
                   command=self.open_genre_window).grid(
                       row=3, column=0, sticky="w", pady=(10, 0))

    def build_favorites(self, tab):
        tab.columnconfigure(0, weight=1)
        tab.rowconfigure(0, weight=1)
        tree = self.tree = ttk.Treeview(
            tab, columns=("song", "effects"), show="headings", height=11,
            selectmode="browse")
        tree.heading("song", text=self.tr("fav_col_song"))
        tree.heading("effects", text=self.tr("fav_col_effects"))
        tree.column("song", width=340)
        tree.column("effects", width=260)
        tree.grid(row=0, column=0, sticky="nsew")
        bar = ttk.Scrollbar(tab, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=bar.set)
        bar.grid(row=0, column=1, sticky="ns")
        tree.bind("<<TreeviewSelect>>", self.select_favorite)
        row = ttk.Frame(tab)
        row.grid(row=1, column=0, sticky="w", pady=(10, 0))
        ttk.Label(row, text=self.tr("fav_segment")).pack(side="left")
        self.fav_segment_combo = ttk.Combobox(
            row, textvariable=self.fav_segment, width=16, state="readonly")
        self.fav_segment_combo.pack(side="left", padx=(6, 14))
        self.fav_segment_combo.bind("<<ComboboxSelected>>",
                                    self.show_favorite_effect)
        ttk.Label(row, text=self.tr("fav_effect")).pack(side="left")
        combo = ttk.Combobox(row, textvariable=self.fav_effect, width=18,
                             state="readonly",
                             values=[self.effect_label(e)
                                     for e in self.effect_names()])
        combo.pack(side="left", padx=6)
        combo.bind("<<ComboboxSelected>>", self.edit_favorite)
        ttk.Button(row, text=self.tr("fav_delete"),
                   command=self.delete_favorite).pack(side="left", padx=(14, 0))
        ttk.Label(tab, style="Muted.TLabel", wraplength=W - 20,
                  text=self.tr("fav_hint")).grid(row=2, column=0, sticky="w",
                                                 pady=(8, 0))

    def build_devices(self, d):
        d.columnconfigure(0, weight=1)

        # 1. Dispositivos WLED (múltiples + descubrir automáticamente + renombrar + modo espejo/propio)
        wled_box = ttk.LabelFrame(d, text=self.tr("sec_wled"), padding=10)
        wled_box.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        wled_box.columnconfigure(0, weight=1)
        help_w = ttk.Label(wled_box, text=self.tr("help_wled_list"),
                           style="Muted.TLabel", wraplength=W - 70)
        help_w.grid(row=0, column=0, sticky="w", pady=(0, 6))

        wt = self.wled_tree = ttk.Treeview(
            wled_box, columns=("name", "host", "port", "leds", "mode", "state"),
            show="headings", height=5, selectmode="browse")
        for col, key, w in (("name", "wled_col_name", 130),
                            ("host", "wled_col_host", 130),
                            ("port", "wled_col_port", 55),
                            ("leds", "wled_col_leds", 52),
                            ("mode", "wled_col_mode", 125),
                            ("state", "wled_col_status", 80)):
            wt.heading(col, text=self.tr(key))
            wt.column(col, width=w,
                      anchor="w" if col in ("name", "host", "mode") else "center")
        wt.grid(row=1, column=0, sticky="ew")
        wt.bind("<Double-Button-1>", lambda _: self.edit_wled_dialog())

        wb = ttk.Frame(wled_box)
        wb.grid(row=2, column=0, sticky="ew", pady=(8, 0))
        for key, cmd in (("btn_wled_add", self.add_wled_dialog),
                         ("btn_wled_edit", self.edit_wled_dialog),
                         ("btn_wled_toggle", self.toggle_wled_enabled),
                         ("btn_wled_delete", self.delete_wled_device),
                         ("btn_wled_test", self.test_selected_wled)):
            btn = ttk.Button(wb, text=self.tr(key), command=cmd)
            btn.pack(side="left", padx=(0, 5))
            if key != "btn_wled_test":
                self.inputs.append(btn)
        btn = ttk.Button(wb, text=self.tr("btn_identify"),
                         command=self.identify_wled)
        btn.pack(side="left")
        self.tip(btn, "help_identify")

        wb2 = ttk.Frame(wled_box)
        wb2.grid(row=3, column=0, sticky="w", pady=(6, 0))
        self.wled_discover_btn = ttk.Button(
            wb2, text=self.tr("btn_wled_discover"),
            command=self.discover_wled, style="Accent.TButton")
        self.wled_discover_btn.pack(side="left")
        self.inputs.append(self.wled_discover_btn)

        ttk.Label(wled_box, textvariable=self.wled_test_msg,
                  style="Muted.TLabel", wraplength=W - 70).grid(
                      row=4, column=0, sticky="w", pady=(6, 0))

        # 2. OpenRGB
        orgb_box = ttk.LabelFrame(d, text=self.tr("sec_openrgb"), padding=10)
        orgb_box.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        orgb_box.columnconfigure(1, weight=1)
        chk_or = ttk.Checkbutton(orgb_box, text=self.tr("chk_openrgb"),
                                 variable=self.use_openrgb, command=self.save)
        chk_or.grid(row=0, column=0, columnspan=3, sticky="w")
        self.tip(chk_or, "help_openrgb", icon=True)
        lbl_srv = ttk.Label(orgb_box, text=self.tr("lbl_openrgb_server"))
        lbl_srv.grid(row=1, column=0, sticky="w")
        self.tip(lbl_srv, "help_openrgb_server", icon=True)
        e_srv = ttk.Entry(orgb_box, textvariable=self.openrgb_address, width=22)
        e_srv.grid(row=1, column=1, sticky="w", padx=10, pady=3)
        btn_dev = self.devices_button = ttk.Button(
            orgb_box, text=self.tr("btn_openrgb_devices"),
            command=self.list_openrgb)
        btn_dev.grid(row=1, column=2, sticky="e")
        self.tip(btn_dev, "help_openrgb_devices")
        lbl_md = ttk.Label(orgb_box, text=self.tr("lbl_openrgb_mode"))
        lbl_md.grid(row=2, column=0, sticky="w")
        self.tip(lbl_md, "help_openrgb_mode", icon=True)
        mode_cb = self.mode_combo = ttk.Combobox(
            orgb_box, textvariable=self.openrgb_mode, width=30,
            state="readonly",
            values=[self.openrgb_mode_label(k) for k in OPENRGB_KEYS])
        mode_cb.grid(row=2, column=1, columnspan=2, sticky="w", padx=10, pady=2)
        mode_cb.bind("<<ComboboxSelected>>", self.change_openrgb_mode)
        self.inputs += [chk_or, e_srv, btn_dev]

        row = ttk.Frame(orgb_box)
        row.grid(row=3, column=0, columnspan=3, sticky="w", pady=(8, 0))
        self.identify_combo = ttk.Combobox(
            row, textvariable=self.identify_openrgb_var, width=34,
            state="readonly", values=list(self.devices_found))
        self.identify_combo.pack(side="left", padx=(0, 6))
        btn = ttk.Button(row, text=self.tr("btn_identify"),
                         command=self.identify_openrgb)
        btn.pack(side="left")
        self.tip(btn, "help_identify")

    def build_settings(self, s):
        s.columnconfigure(0, weight=1)

        # 1. Apariencia e idioma (incluye Modo oscuro/claro + Idioma ES/EN + Modo desarrollador)
        app_box = ttk.LabelFrame(s, text=self.tr("sec_appearance"), padding=10)
        app_box.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        app_box.columnconfigure(1, weight=1)

        ttk.Label(app_box, text=self.tr("lbl_language")).grid(
            row=0, column=0, sticky="w", pady=2)
        lang_combo = ttk.Combobox(
            app_box, textvariable=self.lang_var, width=22, state="readonly",
            values=list(idiomas.LANGS.values()))
        lang_combo.grid(row=0, column=1, sticky="w", padx=10, pady=2)
        lang_combo.bind("<<ComboboxSelected>>", self.change_language)

        ttk.Label(app_box, text=self.tr("lbl_theme")).grid(
            row=1, column=0, sticky="w", pady=2)
        theme_combo = ttk.Combobox(
            app_box, textvariable=self.theme_var, width=22, state="readonly",
            values=[self.theme_label("oscuro"), self.theme_label("claro")])
        theme_combo.grid(row=1, column=1, sticky="w", padx=10, pady=2)
        theme_combo.bind("<<ComboboxSelected>>", self.change_theme)

        dev_chk = ttk.Checkbutton(
            app_box, text=self.tr("chk_dev_mode"), variable=self.dev_var,
            command=self.set_dev_from_check)
        dev_chk.grid(row=5, column=0, columnspan=2, sticky="w", pady=(4, 0))
        self.tip(dev_chk, "help_dev_mode", icon=True)

        lbl_view = ttk.Label(app_box, text=self.tr("lbl_led_view"))
        lbl_view.grid(row=3, column=0, sticky="w", pady=2)
        self.tip(lbl_view, "help_led_view", icon=True)
        views = {self.tr(f"view_{v}"): v for v in ("smooth", "eco", "off")}
        chosen = tk.StringVar(value=self.tr(f"view_{self.led_view}"))
        view_combo = ttk.Combobox(app_box, textvariable=chosen, width=22,
                                  state="readonly", values=list(views))
        view_combo.grid(row=3, column=1, sticky="w", padx=10, pady=2)

        def choose_view(_):
            self.led_view = views[chosen.get()]
            if self.led_view == "off":
                self.colors = None
            self.draw()
            self.save()

        view_combo.bind("<<ComboboxSelected>>", choose_view)
        anim_chk = ttk.Checkbutton(
            app_box, text=self.tr("chk_animations"), variable=self.animations,
            command=self.set_animations)
        anim_chk.grid(row=4, column=0, columnspan=2, sticky="w", pady=(4, 0))
        self.tip(anim_chk, "help_animations", icon=True)

        # 2. Audio y sincronización
        aud_box = ttk.LabelFrame(s, text=self.tr("sec_audio"), padding=10)
        aud_box.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        aud_box.columnconfigure(1, weight=1)

        lbl_as = ttk.Label(aud_box, text=self.tr("lbl_audio_source"))
        lbl_as.grid(row=0, column=0, sticky="w")
        self.tip(lbl_as, "help_audio_source", icon=True)
        src_row = ttk.Frame(aud_box)
        src_row.grid(row=0, column=1, sticky="ew", padx=(10, 0), pady=3)
        self.audio_combo = ttk.Combobox(
            src_row, textvariable=self.device, width=28,
            values=self.audio_devices_list, state="readonly")
        self.audio_combo.pack(side="left", fill="x", expand=True)
        btn_ref = ttk.Button(src_row, text=self.tr("btn_refresh"),
                             command=self.update_devices)
        btn_ref.pack(side="left", padx=(6, 0))
        self.inputs.append(btn_ref)

        lbl_dl = ttk.Label(aud_box, text=self.tr("lbl_delay"))
        lbl_dl.grid(row=1, column=0, sticky="w")
        self.tip(lbl_dl, "help_delay", icon=True)
        e_dl = ttk.Entry(aud_box, textvariable=self.delay, width=14)
        e_dl.grid(row=1, column=1, sticky="w", padx=(10, 0), pady=3)
        self.inputs.append(e_dl)

        chk_demo = ttk.Checkbutton(aud_box, text=self.tr("chk_demo"),
                                   variable=self.demo)
        chk_demo.grid(row=2, column=0, columnspan=2, sticky="w", pady=2)
        self.tip(chk_demo, "help_demo", icon=True)
        self.inputs.append(chk_demo)

        chk_wm = ttk.Checkbutton(aud_box, text=self.tr("chk_windows_media"),
                                 variable=self.media, command=self.set_media)
        chk_wm.grid(row=3, column=0, columnspan=2, sticky="w", pady=2)
        self.tip(chk_wm, "help_windows_media", icon=True)

        lbl_sl = ttk.Label(aud_box, text=self.tr("lbl_sleep"))
        lbl_sl.grid(row=4, column=0, sticky="w", pady=(4, 0))
        self.tip(lbl_sl, "help_sleep", icon=True)
        sp_sl = ttk.Spinbox(aud_box, textvariable=self.sleep, width=7,
                            from_=0, to=120, command=self.set_sleep)
        sp_sl.grid(row=4, column=1, sticky="w", padx=(10, 0), pady=(4, 0))
        sp_sl.bind("<Return>", self.set_sleep)
        sp_sl.bind("<FocusOut>", self.set_sleep)

        lbl = ttk.Label(aud_box, text=self.tr("lbl_palette"))
        lbl.grid(row=5, column=0, sticky="w", pady=(6, 0))
        self.tip(lbl, "help_palette", icon=True)
        row = ttk.Frame(aud_box)
        row.grid(row=5, column=1, sticky="w", padx=(10, 0), pady=(6, 0))
        self.palette_var.set(self.tr(f"palette_{self.palette_key}"))
        box = ttk.Combobox(
            row, textvariable=self.palette_var, width=19, state="readonly",
            values=[self.tr(f"palette_{k}") for k in PALETTE_KEYS])
        box.pack(side="left")
        box.bind("<<ComboboxSelected>>", self.change_palette)
        self.swatches = tk.Canvas(row, width=84, height=20,
                                  highlightthickness=0, cursor="hand2")
        self.swatches.pack(side="left", padx=(6, 0))
        self.swatches.bind("<Button-1>", self.pick_color)

        lbl = ttk.Label(aud_box, text=self.tr("lbl_pause"))
        lbl.grid(row=6, column=0, sticky="w", pady=(4, 0))
        self.tip(lbl, "help_pause", icon=True)
        self.pause_var.set(self.pause_label(self.pause_key))
        box = ttk.Combobox(
            aud_box, textvariable=self.pause_var, width=19, height=18,
            state="readonly",
            values=[self.pause_label(k) for k in self.pause_options()])
        box.grid(row=6, column=1, sticky="w", padx=(10, 0), pady=(4, 0))
        box.bind("<<ComboboxSelected>>", self.change_pause)

        lbl_fd = ttk.Label(aud_box, text=self.tr("lbl_fade"))
        lbl_fd.grid(row=7, column=0, sticky="w")
        self.tip(lbl_fd, "help_fade", icon=True)
        ttk.Scale(aud_box, from_=0, to=10, variable=self.fade,
                  command=self.set_fade).grid(row=7, column=1, sticky="ew",
                                              padx=10)
        ttk.Label(aud_box, textvariable=self.fade_text, width=12,
                  anchor="e").grid(row=7, column=2)

        # 3. Spotify Web API
        sp_box = ttk.LabelFrame(s, text=self.tr("sec_spotify"), padding=10)
        sp_box.grid(row=2, column=0, sticky="ew", pady=(0, 10))
        sp_box.columnconfigure(1, weight=1)
        lbl_sp = ttk.Label(sp_box, text=self.tr("lbl_spotify_id"))
        lbl_sp.grid(row=0, column=0, sticky="w")
        self.tip(lbl_sp, "help_spotify_id", icon=True)
        e_sp = ttk.Entry(sp_box, textvariable=self.spotify, width=38)
        e_sp.grid(row=0, column=1, sticky="ew", padx=(10, 0), pady=2)
        self.inputs.append(e_sp)
        ttk.Label(sp_box, text=self.tr("spotify_hint"),
                  style="Muted.TLabel").grid(row=1, column=0, columnspan=2,
                                             sticky="w", pady=(2, 0))
        chk_sp = ttk.Checkbutton(
            sp_box, text=self.tr("chk_use_spotify"),
            variable=self.use_spotify, command=self.set_spotify)
        chk_sp.grid(row=2, column=0, columnspan=2, sticky="w", pady=(6, 0))
        self.tip(chk_sp, "help_use_spotify", icon=True)

        # Copia de seguridad
        bk_box = ttk.LabelFrame(s, text=self.tr("sec_backup"), padding=10)
        bk_box.grid(row=3, column=0, sticky="ew", pady=(0, 10))
        ttk.Label(bk_box, text=self.tr("backup_hint"), style="Muted.TLabel",
                  wraplength=W - 80).grid(row=0, column=0, columnspan=2,
                                          sticky="w", pady=(0, 6))
        ttk.Button(bk_box, text=self.tr("btn_export"),
                   command=self.export_backup).grid(row=1, column=0,
                                                    sticky="w")
        btn = ttk.Button(bk_box, text=self.tr("btn_import"),
                         command=self.import_backup)
        btn.grid(row=1, column=1, sticky="w", padx=8)
        self.inputs.append(btn)

        # 4. Transiciones y sistema
        sys_box = ttk.LabelFrame(s, text=self.tr("sec_transitions"), padding=10)
        sys_box.grid(row=5, column=0, sticky="ew", pady=(0, 10))
        sys_box.columnconfigure(1, weight=1)

        lbl_cl = ttk.Label(sys_box, text=self.tr("lbl_on_close"))
        lbl_cl.grid(row=1, column=0, sticky="w", pady=(6, 2))
        self.tip(lbl_cl, "help_on_close", icon=True)
        cl_cb = ttk.Combobox(
            sys_box, textvariable=self.on_close, width=26, state="readonly",
            values=[self.close_label(k) for k in CLOSE_KEYS])
        cl_cb.grid(row=1, column=1, columnspan=2, sticky="w", padx=10,
                   pady=(6, 2))
        cl_cb.bind("<<ComboboxSelected>>", self.change_on_close)

        self.autostart_check = ttk.Checkbutton(
            sys_box, text=self.tr("chk_autostart"),
            variable=self.autostart, command=self.set_autostart)
        self.autostart_check.grid(row=2, column=0, columnspan=3, sticky="w",
                                  pady=(6, 0))
        self.tip(self.autostart_check, "help_autostart", icon=True)

        chk_bl = ttk.Checkbutton(sys_box, text=self.tr("chk_boot_lights"),
                                 variable=self.boot_lights, command=self.save)
        chk_bl.grid(row=3, column=0, columnspan=3, sticky="w", padx=(20, 0))
        self.tip(chk_bl, "help_boot_lights", icon=True)
        ttk.Checkbutton(sys_box, text=self.tr("chk_boot_tray"),
                        variable=self.boot_tray, command=self.save).grid(
                            row=4, column=0, columnspan=3, sticky="w",
                            padx=(20, 0))

        btn_sc = ttk.Button(sys_box, text=self.tr("btn_shortcut"),
                            command=self.create_shortcut)
        btn_sc.grid(row=5, column=0, columnspan=3, sticky="w", pady=(8, 0))
        self.tip(btn_sc, "help_shortcut")

        # Contenedor dinámico para librerías faltantes (se llena en 2do plano)
        self.missing_box = ttk.Frame(sys_box)
        self.missing_box.grid(row=6, column=0, columnspan=3, sticky="w",
                              pady=(8, 0))
        self.render_missing_libs()

        # 7. Atajos globales
        hk_box = ttk.LabelFrame(s, text=self.tr("sec_hotkeys"), padding=10)
        hk_box.grid(row=6, column=0, sticky="ew", pady=(0, 6))
        chk_hk = ttk.Checkbutton(hk_box, text=self.tr("chk_hotkeys"),
                                 variable=self.hotkeys_on,
                                 command=self.apply_hotkeys)
        chk_hk.grid(row=0, column=0, columnspan=2, sticky="w")
        self.tip(chk_hk, "help_hotkeys", icon=True)
        self.hotkey_buttons, self.capturing = {}, None
        for row, action in enumerate(atajos.DEFAULTS, 1):
            ttk.Label(hk_box, text=self.tr(HOTKEY_LABELS[action])).grid(
                row=row, column=0, sticky="w")
            button = ttk.Button(
                hk_box, width=24,
                text=atajos.display(self.hotkey_vars[action].get(), self.lang)
                or self.tr("hotkey_none"),
                command=lambda a=action: self.capture_hotkey(a))
            button.grid(row=row, column=1, sticky="w", padx=10, pady=2)
            self.hotkey_buttons[action] = button
            ttk.Button(hk_box, text=self.tr("btn_reset_hotkey"),
                       command=lambda a=action: self.set_hotkey(
                           a, atajos.DEFAULTS[a])).grid(
                               row=row, column=2, sticky="w", pady=2)
        ttk.Label(hk_box, textvariable=self.hotkey_text,
                  style="Muted.TLabel", wraplength=W - 80).grid(
                      row=6, column=0, columnspan=3, sticky="w", pady=(4, 0))

    def capture_hotkey(self, action):
        """El botón espera la combinación que se presione."""
        if self.capturing:
            self.end_capture()
        self.capturing, held = action, set()
        if self.hotkeys:        # para que el atajo actual no se dispare
            self.hotkeys.close()
            self.hotkeys = None
        button = self.hotkey_buttons[action]
        button.config(text=self.tr("hotkey_press"))
        button.focus_set()
        self.hotkey_text.set(self.tr("hotkey_capture_help"))

        def press(event):
            name = atajos.HELD.get(event.keysym.lower())
            if name:
                held.add(name)
                return "break"
            if event.keysym == "Escape":
                self.end_capture()
                return "break"
            key = atajos.token(event.keysym, event.keycode,
                               sys.platform == "win32")
            if key is None or not held & {"Ctrl", "Alt", "Win"}:
                self.hotkey_text.set(self.tr("hotkey_need_modifier"))
                return "break"
            self.set_hotkey(action, atajos.combine(held, key))
            return "break"

        button.bind("<KeyPress>", press)
        button.bind("<KeyRelease>", lambda e: held.discard(
            atajos.HELD.get(e.keysym.lower())))
        button.bind("<FocusOut>", lambda _: self.end_capture())

    def end_capture(self):
        action, self.capturing = self.capturing, None
        if not action:
            return
        button = self.hotkey_buttons[action]
        try:
            for event in ("<KeyPress>", "<KeyRelease>", "<FocusOut>"):
                button.unbind(event)
            button.config(text=atajos.display(
                self.hotkey_vars[action].get(), self.lang)
                or self.tr("hotkey_none"))
        except tk.TclError:
            return
        self.start_hotkeys()

    def set_hotkey(self, action, text):
        new = atajos.parse(text)
        for other, var in self.hotkey_vars.items():
            try:
                taken = other != action and atajos.parse(var.get()) == new
            except ValueError:
                continue
            if taken:
                self.hotkey_text.set(self.tr(
                    "hotkey_taken",
                    action=self.tr(HOTKEY_LABELS[other]).rstrip(":")))
                return
        self.hotkey_vars[action].set(text)
        if self.capturing:
            self.end_capture()
        self.hotkey_buttons[action].config(
            text=atajos.display(text, self.lang))
        self.apply_hotkeys()

    # ---------------------------------------------------------- Panel Desarrollador
    def build_dev_panel(self, parent):
        box = ttk.LabelFrame(parent, text=self.tr("dev_title"), padding=6)
        box.pack(fill="both", expand=True)

        acts = ttk.Frame(box)
        acts.pack(fill="x", pady=(0, 4))
        ttk.Button(acts, text=self.tr("dev_copy"),
                   command=self.copy_dev_report).pack(side="left", padx=(0, 4))
        ttk.Button(acts, text=self.tr("dev_open_log"),
                   command=self.open_error_log).pack(side="left", padx=(0, 4))
        ttk.Button(acts, text=self.tr("dev_clear_log"),
                   command=self.clear_dev_log).pack(side="right")

        # 1. Rendimiento y latencia (2 columnas compactas)
        perf = ttk.LabelFrame(box, text=self.tr("dev_sec_perf"), padding=5)
        perf.pack(fill="x", pady=(0, 4))
        self._dev_rows(perf, [
            ("fps", "dev_fps"), ("loop_ms", "dev_loop_ms"),
            ("analysis_ms", "dev_analysis_ms"), ("render_ms", "dev_render_ms"),
            ("send_ms", "dev_send_ms"), ("delay_cfg", "dev_delay_cfg"),
            ("delay_buf", "dev_delay_buf"), ("gui_age", "dev_gui_age"),
            ("pid", "dev_pid"), ("uptime", "dev_uptime"),
        ], cols=2)

        # 2. Análisis de audio + Espectro FFT 32 bandas
        aud = ttk.LabelFrame(box, text=self.tr("dev_sec_audio"), padding=5)
        aud.pack(fill="x", pady=(0, 4))
        self.spec_canvas = tk.Canvas(aud, width=DEV_W - 24, height=48,
                                     highlightthickness=0)
        self.spec_canvas.pack(fill="x", pady=(0, 2))
        self.beat_canvas = tk.Canvas(aud, width=DEV_W - 24, height=18,
                                     highlightthickness=0)
        self.beat_canvas.pack(fill="x", pady=(0, 4))
        aud_grid = ttk.Frame(aud)
        aud_grid.pack(fill="x")
        self._dev_rows(aud_grid, [
            ("rms_db", "dev_rms_db"), ("loudness", "dev_loudness"),
            ("peak", "dev_peak"), ("bpm", "dev_bpm"),
            ("density", "dev_density"), ("bass_bright", "dev_bass_bright"),
            ("style", "dev_style"), ("silence", "dev_silence"),
            ("fade", "dev_fade"),
        ], cols=2)

        # 3. Spotify y multimedia + Paleta activa
        sp = ttk.LabelFrame(box, text=self.tr("dev_sec_spotify"), padding=5)
        sp.pack(fill="x", pady=(0, 4))
        sp_grid = ttk.Frame(sp)
        sp_grid.pack(fill="x")
        self._dev_rows(sp_grid, [
            ("sp_state", "dev_spotify_state"),
            ("sp_polls", "dev_spotify_polls"),
            ("sp_rtt", "dev_spotify_rtt"),
            ("sp_track", "dev_spotify_track"),
            ("media_state", "dev_media_state"),
            ("genre_src", "dev_genre_src"),
        ], cols=1)
        pal_row = ttk.Frame(sp)
        pal_row.pack(fill="x", pady=(2, 0))
        ttk.Label(pal_row, text=self.tr("dev_palette"),
                  style="Muted.TLabel").pack(side="left")
        self.palette_canvas = tk.Canvas(pal_row, width=140, height=14,
                                        highlightthickness=0)
        self.palette_canvas.pack(side="right")

        # 4. Salidas (WLED / OpenRGB)
        out_f = ttk.LabelFrame(box, text=self.tr("dev_sec_outputs"), padding=5)
        out_f.pack(fill="x", pady=(0, 4))
        self.dev_outputs_text = tk.Text(
            out_f, height=3, width=44, wrap="none", state="disabled",
            font=("Consolas", 8) if sys.platform == "win32" else ("Monospace", 8),
            relief="flat", highlightthickness=1)
        self.dev_outputs_text.pack(fill="x")

        # 5. Registro de eventos
        log_f = ttk.LabelFrame(box, text=self.tr("dev_sec_log"), padding=5)
        log_f.pack(fill="both", expand=True)
        self.dev_log_text = tk.Text(
            log_f, height=5, width=44, wrap="word", state="disabled",
            font=("Consolas", 8) if sys.platform == "win32" else ("Monospace", 8),
            relief="flat", highlightthickness=1)
        self.dev_log_text.pack(fill="both", expand=True)

        self.render_dev_panel(self.dev_last)

    def _dev_rows(self, parent, items, cols=1):
        mono = ("Consolas", 8) if sys.platform == "win32" else ("Monospace", 8)
        for c_i in range(cols):
            parent.columnconfigure(c_i * 2 + 1, weight=1)
        for i, (key, label_key) in enumerate(items):
            row = i // cols
            col = (i % cols) * 2
            ttk.Label(parent, text=self.tr(label_key),
                      style="Muted.TLabel").grid(
                          row=row, column=col, sticky="w",
                          padx=(8 if col else 0, 4))
            var = tk.StringVar(value="—")
            self.dev_vars[key] = var
            ttk.Label(parent, textvariable=var, font=mono,
                      anchor="e").grid(row=row, column=col + 1, sticky="ew")

    def toggle_dev_mode(self):
        self.dev_mode = not self.dev_mode
        self.dev_var.set(self.dev_mode)
        self._apply_dev_visibility()
        self.send(f"dev {int(self.dev_mode)}")
        self.save()

    def set_dev_from_check(self):
        self.dev_mode = bool(self.dev_var.get())
        self._apply_dev_visibility()
        self.send(f"dev {int(self.dev_mode)}")
        self.save()

    def _apply_dev_visibility(self):
        if self.dev_mode:
            self.show_dev_window()
        else:
            self.dev_window.withdraw()

    def create_dev_window(self, hidden=False):
        """Ventana del modo desarrollador. Oculta solo guarda los controles
        (el resto de la app los usa); para mostrarla se crea una nueva."""
        if self.dev_window:
            self.dev_window.destroy()
        win = self.dev_window = tk.Toplevel(self.root)
        if hidden:
            win.withdraw()
        win.transient(self.root)    # sin entrada propia en la barra de tareas
        win.title(self.tr("dev_title"))
        win.configure(background=THEMES[self.theme]["bg"])
        win.protocol("WM_DELETE_WINDOW", self.close_dev_window)
        self.dev_panel = ttk.Frame(win, padding=10)
        self.dev_panel.pack(fill="both", expand=True)
        self.dev_vars = {}
        self._spec_items, self._spec_vals_cache = [], []
        self._beat_items, self._beat_state_cache = [], None
        self._pal_items, self._pal_cache = [], None
        self._dev_outputs_cache, self._dev_has_data = None, False
        self.build_dev_panel(self.dev_panel)

    def show_dev_window(self):
        if not self.dev_mode or self.dev_window.state() == "normal":
            return
        try:
            self.create_dev_window()
            window_place.center(self.dev_window, self.root)
            self.style_dev_widgets(THEMES[self.theme])
            self.append_dev_events([])      # el registro que ya había
            self.render_dev_panel(self.dev_last)
        except tk.TclError:
            with open(LOG, "a", encoding="utf-8") as f:
                traceback.print_exc(file=f)

    def close_dev_window(self):
        self.dev_var.set(False)
        self.set_dev_from_check()

    def render_dev_panel(self, dev):
        if not self.dev_mode or not hasattr(self, "dev_vars"):
            return
        c = THEMES[self.theme]
        if not dev:
            if not self._dev_has_data and self._dev_outputs_cache == self.tr("dev_waiting"):
                return
            self._dev_has_data = False
            self._spec_items = []
            self._spec_vals_cache = []
            self._beat_items = []
            self._beat_state_cache = None
            self._pal_items = []
            self._pal_cache = None
            for v in self.dev_vars.values():
                v.set("—")
            self.spec_canvas.delete("all")
            self.spec_canvas.create_text(
                (DEV_W - 44) // 2, 29, fill=c["muted"],
                font=("Segoe UI", 8), text=self.tr("dev_waiting"))
            self.beat_canvas.delete("all")
            self.palette_canvas.delete("all")
            waiting = self.tr("dev_waiting")
            self._dev_outputs_cache = waiting
            self._set_text(self.dev_outputs_text, waiting)
            return

        self._dev_has_data = True
        now_ms = int(time.time() * 1000)
        ui_age = max(0, now_ms - int(dev.get("emit_ts", now_ms)))
        self.dev_vars["fps"].set(f"{dev['fps']:.1f} / {dev['target_fps']:.1f}")
        self.dev_vars["loop_ms"].set(f"{dev['loop_ms']:.2f} ms")
        self.dev_vars["analysis_ms"].set(f"{dev['analysis_ms']:.2f} ms")
        self.dev_vars["render_ms"].set(f"{dev['render_ms']:.2f} ms")
        self.dev_vars["send_ms"].set(f"{dev['send_ms']:.2f} ms")
        self.dev_vars["delay_cfg"].set(f"{dev['delay_ms']} ms")
        self.dev_vars["delay_buf"].set(
            f"{dev['delay_frames']} f ({dev['actual_delay_ms']:.0f} ms)")
        self.dev_vars["gui_age"].set(f"{ui_age} ms")
        self.dev_vars["pid"].set(str(dev.get("pid", "—")))
        up = float(dev.get("uptime_s", 0))
        self.dev_vars["uptime"].set(f"{int(up // 60):02d}:{int(up % 60):02d}")

        self.dev_vars["rms_db"].set(f"{dev['rms_db']:.1f} dB")
        self.dev_vars["loudness"].set(
            f"×{dev['loudness']:.2f} ({dev['brightness_eff']:.2f})")
        self.dev_vars["peak"].set(f"{dev['peak']:.2f} / {dev['onset']:.2f}")
        self.dev_vars["bpm"].set(
            f"{dev['bpm']:.0f} ({int(dev['tempo_conf'] * 100)}%)")
        self.dev_vars["density"].set(f"{dev['density']:.2f} /s")
        self.dev_vars["bass_bright"].set(
            f"{dev['bass_ratio']:.2f} / {dev['centroid']:.2f}")
        self.dev_vars["style"].set(
            f"{dev['style']} ({dev['candidate_n']}/4)")
        self.dev_vars["silence"].set(
            f"{self.tr('dev_yes' if dev['silent'] else 'dev_no')} "
            f"({dev['silent_s']:.1f}s)")
        if dev.get("fade_active"):
            self.dev_vars["fade"].set(
                f"{self.tr('dev_active')} {dev['fade_step']}/{dev['fade_total']}")
        else:
            self.dev_vars["fade"].set(self.tr("dev_inactive"))

        sp = dev.get("spotify") or {}
        sp_st = idiomas.translate_backend_status(self.lang, sp.get("status", ""))
        self.dev_vars["sp_state"].set((sp_st or "—")[:28])
        age = sp.get("last_poll_age_s")
        age_s = f"{age:.1f}s" if age is not None else "—"
        self.dev_vars["sp_polls"].set(
            f"{sp.get('polls', 0)} / {sp.get('errors', 0)} ({age_s})")
        self.dev_vars["sp_rtt"].set(f"{sp.get('rtt_ms', 0):.0f} ms")
        self.dev_vars["sp_track"].set((sp.get("current") or "—")[:20])
        med = dev.get("media") or {}
        self.dev_vars["media_state"].set(
            f"{'ON' if med.get('enabled') else 'OFF'} / "
            f"{med.get('active') or '—'}")
        genre = (self.current or {}).get("genre") or "—"
        self.dev_vars["genre_src"].set(
            f"{genre} ({dev.get('genre_source', 'none')})")

        # Espectro FFT 32 bandas (reutilizando rectángulos)
        sc = self.spec_canvas
        bands = dev.get("bands") or []
        cw = max(int(sc.winfo_width()), DEV_W - 24)
        ch = 48
        if bands:
            if len(self._spec_items) != len(bands):
                sc.delete("all")
                self._spec_items = []
                self._spec_vals_cache = []
                bw = cw / len(bands)
                for i in range(len(bands)):
                    color = (SOURCE_COLORS["bajos"] if i < 9 else
                             SOURCE_COLORS["voces"] if i < 21 else
                             SOURCE_COLORS["agudos"])
                    x0, x1 = i * bw + 1, (i + 1) * bw - 1
                    rid = sc.create_rectangle(x0, ch - 1, x1, ch,
                                              fill=color, width=0)
                    self._spec_items.append((rid, x0, x1))
                    self._spec_vals_cache.append(-1)
            for i, val in enumerate(bands):
                h = max(1, int(val / 100 * (ch - 3)))
                if h != self._spec_vals_cache[i]:
                    self._spec_vals_cache[i] = h
                    rid, x0, x1 = self._spec_items[i]
                    sc.coords(rid, x0, ch - h, x1, ch)

        # Indicadores de golpe (beat) por banda (reutilizando items)
        bc = self.beat_canvas
        sb = dev.get("src_beats") or {}
        indicators = (
            ("BEAT", bool(dev.get("beat")), c["accent"]),
            ("B", bool(sb.get("bajos")), SOURCE_COLORS["bajos"]),
            ("K", bool(sb.get("kicks")), SOURCE_COLORS["kicks"]),
            ("C", bool(sb.get("caja")), SOURCE_COLORS["caja"]),
            ("V", bool(sb.get("voces")), SOURCE_COLORS["voces"]),
            ("A", bool(sb.get("agudos")), SOURCE_COLORS["agudos"]),
        )
        if len(self._beat_items) != len(indicators):
            bc.delete("all")
            self._beat_items = []
            self._beat_state_cache = [None] * len(indicators)
            iw = cw / len(indicators)
            for i, (lbl, hit, col) in enumerate(indicators):
                x0, x1 = i * iw + 1, (i + 1) * iw - 1
                rid = bc.create_rectangle(x0, 1, x1, 17,
                                          fill=col if hit else c["empty"], width=0)
                tid = bc.create_text((x0 + x1) / 2, 9, text=lbl,
                                     fill="#ffffff" if hit else c["muted"],
                                     font=("Segoe UI", 7, "bold"))
                self._beat_items.append((rid, tid))
                self._beat_state_cache[i] = (hit, self.theme)
        else:
            for i, (_, hit, col) in enumerate(indicators):
                state = (hit, self.theme)
                if state != self._beat_state_cache[i]:
                    self._beat_state_cache[i] = state
                    rid, tid = self._beat_items[i]
                    bc.itemconfigure(rid, fill=col if hit else c["empty"])
                    bc.itemconfigure(tid, fill="#ffffff" if hit else c["muted"])

        # Paleta activa (solo se redibuja si cambia)
        pc = self.palette_canvas
        pal = tuple(dev.get("palette") or ())
        if pal != self._pal_cache:
            self._pal_cache = pal
            pc.delete("all")
            self._pal_items = []
            if pal:
                pw = 140 / len(pal)
                for i, hx in enumerate(pal):
                    rid = pc.create_rectangle(i * pw, 0, (i + 1) * pw - 2, 14,
                                              fill=hx, width=0)
                    self._pal_items.append(rid)

        # Salidas WLED + OpenRGB (solo se actualiza si cambia el texto)
        lines = []
        pk_lbl = self.tr("dev_packets")
        err_lbl = self.tr("dev_errors")
        for w in dev.get("wleds") or []:
            ep = f"{w['host']}:{w['port']}" if w.get("host") else "preview"
            lines.append(
                f"WLED {w['name']} [{w['leds']}] {ep} "
                f"{pk_lbl}={w['packets']} {err_lbl}={w['errors']} "
                f"{w['last_ms']:.2f}ms")
            if w.get("last_error"):
                lines.append(f"  ! {w['last_error']}")
        og = dev.get("openrgb") or {}
        og_st = idiomas.translate_backend_status(self.lang, og.get("status", ""))
        lines.append(
            f"OpenRGB {og.get('address') or '—'} ({og_st}) "
            f"{pk_lbl}={og.get('packets', 0)} {err_lbl}={og.get('errors', 0)} "
            f"{og.get('last_ms', 0):.2f}ms")
        if og.get("last_error"):
            lines.append(f"  ! {og['last_error']}")
        out_text = "\n".join(lines)
        if out_text != self._dev_outputs_cache:
            self._dev_outputs_cache = out_text
            self._set_text(self.dev_outputs_text, out_text)

    def _set_text(self, widget, content):
        widget.config(state="normal")
        widget.delete("1.0", "end")
        widget.insert("1.0", content)
        widget.config(state="disabled")

    def append_dev_events(self, events):
        if not events:
            return
        self.dev_log_lines.extend(events)
        self.dev_log_lines = self.dev_log_lines[-120:]
        if hasattr(self, "dev_log_text"):
            self.dev_log_text.config(state="normal")
            self.dev_log_text.delete("1.0", "end")
            self.dev_log_text.insert("1.0", "\n".join(self.dev_log_lines))
            self.dev_log_text.see("end")
            self.dev_log_text.config(state="disabled")

    def clear_dev_log(self):
        self.dev_log_lines = []
        if hasattr(self, "dev_log_text"):
            self._set_text(self.dev_log_text, "")

    def open_error_log(self):
        try:
            if sys.platform == "win32":
                os.startfile(LOG)
            elif sys.platform == "darwin":
                subprocess.Popen(["open", LOG])
            else:
                subprocess.Popen(["xdg-open", LOG])
        except OSError as e:
            messagebox.showerror(self.tr("dlg_error"), str(e))

    def copy_dev_report(self):
        report_data = {
            "platform": sys.platform,
            "python": sys.version.split()[0],
            "wled_devices": [
                {k: v for k, v in d.items() if k != "segments"}
                for d in self.wled_devices
            ],
            "openrgb_enabled": self.use_openrgb.get(),
            "openrgb_address": self.openrgb_address.get(),
            "audio_device": self.device.get(),
            "dev": self.dev_last,
            "recent_events": self.dev_log_lines[-30:],
        }
        text = json.dumps(report_data, indent=2, ensure_ascii=False)
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.notify(self.tr("dev_copied"))

    # ---------------------------------------------------------- librerías faltantes
    def render_missing_libs(self):
        if not hasattr(self, "missing_box"):
            return
        for child in self.missing_box.winfo_children():
            child.destroy()
        if not self.missing_libs:
            return
        ttk.Label(
            self.missing_box,
            text=self.tr("lbl_missing", libs=", ".join(self.missing_libs)),
            style="Muted.TLabel", wraplength=W - 80).pack(anchor="w")
        self.install_button = ttk.Button(
            self.missing_box, text=self.tr("btn_install_missing"),
            command=self.install)
        self.install_button.pack(anchor="w", pady=(4, 0))

    # ---------------------------------------------------------- tema e idioma
    def change_language(self, _=None):
        selected = self.lang_var.get()
        new_lang = next((k for k, v in idiomas.LANGS.items() if v == selected),
                        "es")
        if new_lang == self.lang:
            return
        self.lang = new_lang
        self.save()
        self.build_all()
        self.start_hotkeys()
        self.update_tray()

    def change_theme(self, _=None):
        new_theme = ("claro" if self.theme_var.get() == self.theme_label("claro")
                     else "oscuro")
        if new_theme == self.theme:
            return
        self.theme = new_theme
        self.apply_theme()
        self.save()

    def change_on_close(self, _=None):
        self.on_close_key = self.close_key_from_label(self.on_close.get())
        self.save()

    def change_openrgb_mode(self, _=None):
        self.openrgb_mode_key = self.openrgb_key_from_label(
            self.openrgb_mode.get())
        self.save()

    def style_dev_widgets(self, c):
        self.spec_canvas.configure(background=c["card"])
        self.beat_canvas.configure(background=c["card"])
        self.palette_canvas.configure(background=c["card"])
        for tw in (self.dev_outputs_text, self.dev_log_text):
            tw.configure(background=c["card"], foreground=c["fg"],
                         highlightbackground=c["border"],
                         highlightcolor=c["accent"])

    def apply_theme(self):
        c = THEMES[self.theme]
        style = ttk.Style(self.root)
        style.theme_use("clam")
        self.switches.set_layout()
        font_main = ("Segoe UI", 9)
        style.configure(".", background=c["bg"], foreground=c["fg"],
                        fieldbackground=c["card"], bordercolor=c["border"],
                        lightcolor=c["bg"], darkcolor=c["bg"],
                        troughcolor=c["empty"], insertcolor=c["fg"],
                        arrowcolor=c["fg"], font=font_main)
        style.configure("Title.TLabel", font=("Segoe UI", 15, "bold"))
        style.configure("Muted.TLabel", foreground=c["muted"],
                        font=("Segoe UI", 8))
        style.configure("Card.TFrame", background=c["card"])
        style.configure("Card.TLabel", background=c["card"],
                        foreground=c["fg"])
        style.configure("CardTitle.TLabel", background=c["card"],
                        foreground=c["fg"], font=("Segoe UI", 10, "bold"))
        style.configure("CardMuted.TLabel", background=c["card"],
                        foreground=c["muted"], font=("Segoe UI", 8))
        style.configure("BadgeOff.TLabel", background=c["empty"],
                        foreground=c["muted"], font=("Segoe UI", 8, "bold"))
        style.configure("BadgeOn.TLabel", background=c["ok"],
                        foreground="#ffffff", font=("Segoe UI", 8, "bold"))
        style.configure("TButton", background=c["card2"], padding=(9, 4))
        style.map("TButton", background=[("active", c["empty"])])
        style.configure("Accent.TButton", background=c["accent"],
                        foreground="#ffffff", font=("Segoe UI", 9, "bold"))
        style.map("Accent.TButton",
                  background=[("active", c["accent_hover"])])
        style.configure("Treeview", background=c["card"],
                        fieldbackground=c["card"], foreground=c["fg"],
                        rowheight=22)
        style.configure("Treeview.Heading", background=c["empty"],
                        foreground=c["fg"])
        style.map("Treeview", background=[("selected", c["accent"])],
                  foreground=[("selected", "#ffffff")])
        style.configure("Info.TButton", padding=(10, 2))
        style.configure("Fold.TButton", padding=(6, 0))
        style.configure("Folded.TLabelframe", borderwidth=0, relief="flat",
                        bordercolor=c["bg"], lightcolor=c["bg"],
                        darkcolor=c["bg"])
        style.configure("TNotebook.Tab", background=c["empty"], padding=(16, 5))
        style.map("TNotebook.Tab", background=[("selected", c["bg"])])
        style.configure("TScale", background=c["accent"])
        style.configure("Vertical.TScrollbar", background=c["accent"],
                        troughcolor=c["card"], arrowcolor=c["fg"],
                        gripcount=0)
        style.map("Vertical.TScrollbar", background=[("active", c["accent"])])
        for name in ("TCombobox", "TCheckbutton"):
            style.map(name, fieldbackground=[("readonly", c["card"])],
                      foreground=[("disabled", c["muted"])],
                      background=[("active", c["bg"])])
        style.configure("TCheckbutton", indicatorbackground=c["card"],
                        indicatorforeground=c["fg"])
        for key, value in (("background", c["card"]), ("foreground", c["fg"]),
                           ("selectBackground", c["accent"])):
            self.root.option_add(f"*TCombobox*Listbox.{key}", value)
            for combo in self.comboboxes(self.root):
                try:
                    popdown = self.root.tk.call(
                        "ttk::combobox::PopdownWindow", combo)
                    self.root.tk.call(f"{popdown}.f.l", "configure",
                                      f"-{key.lower()}", value)
                except tk.TclError:
                    pass
        self.root.configure(background=c["bg"])
        self.canvas.configure(background=c["bg"])
        self.lights_scroll.configure(background=c["bg"])
        self.devices_scroll.configure(background=c["bg"])
        self.scroll_canvas.configure(background=c["bg"])
        self.style_dev_widgets(c)
        self.header.set_theme(c, TINT[self.theme])
        self.header.animate = self.animations.get()
        self.draw_swatches()
        self.tint_card(animate=False)
        self.title_bar(self.theme == "oscuro")
        self.draw_meter()
        self.update_running_badge()
        self.draw()
        self.render_dev_panel(self.dev_last)

    def update_running_badge(self):
        """El estado va en el nombre de la ventana y en el icono."""
        running = bool(self.proc)
        state = self.tr("status_running" if running else "status_stopped")
        self.root.title(f"{self.tr('app_title')} — {state}")
        changed, self.shown_running = running != self.shown_running, running
        if changed:
            self.show_state_icon(running)
            self.animate_state(running)

    def show_state_icon(self, running):
        """Punto verde en la esquina mientras las luces están activas."""
        try:
            from PIL import ImageTk
            self.icons = [ImageTk.PhotoImage(im) for im in
                          acceso_directo.icon_images((256, 48, 32, 16),
                                                     running)]
            self.root.iconphoto(False, *self.icons)
            self.set_taskbar_mark()
            if sys.platform == "win32":
                name = "luces-activo.ico" if running else "luces.ico"
                icon = os.path.join(rutas.DATOS, name)
                acceso_directo.save_ico(icon, running)
                self.root.iconbitmap(icon)
            if self.tray:
                self.tray.icon = acceso_directo.icon_image(64, running)
        except Exception as e:
            _log.write(f"Icono de estado: {e}\n")

    def set_taskbar_mark(self, *_):
        """Punto verde en la barra de tareas (solo Windows)."""
        if sys.platform != "win32":
            return
        try:
            mark = None
            if self.proc:
                mark = os.path.join(rutas.DATOS, "luces-marca.ico")
                acceso_directo.save_mark(mark)
            taskbar.set_overlay(
                self.root.winfo_id(), mark,
                self.tr("status_running") if mark else "")
        except Exception as e:
            _log.write(f"Marca en la barra de tareas: {e}\n")

    def window_shown(self, event):
        # al volver de la bandeja el botón es nuevo y pierde la marca
        if event.widget is self.root and self.proc:
            self.root.after(600, self.set_taskbar_mark)

    def animate_state(self, running):
        c = THEMES[self.theme]
        style = ttk.Style()

        def apply(t):
            style.configure("Accent.TButton", background=song_header_mix(
                c["ok"] if running else c["muted"], c["accent"], t))

        self.animator.run("state", apply)

    def open_genre_list(self, _=None):
        cv = self.header.canvas
        options = [(key, nombres.genre(self.lang, key) if key
                    else self.tr("genre_automatic"))
                   for key in ["", *efectos.GENRE_KEYS]
                   if key != efectos.NO_GENRE]

        def pick(value):
            self.song_genre.set(value)
            self.set_song_genre()

        box = cv.bbox(self.header.link)
        popup.choice_list(
            cv, THEMES[self.theme], options, self.song_genre.get(), pick,
            cv.winfo_rootx() + box[2] + 60, cv.winfo_rooty() + box[3] + 4)

    def open_volume(self):
        level = volume.get()
        if level is None:
            self.notify(self.tr("volume_unavailable"))
            return
        cv = self.header.canvas
        popup.volume_slider(
            cv, THEMES[self.theme], level,
            volume.put,
            cv.winfo_rootx() + cv.winfo_width() - 6, cv.winfo_rooty() + 42)

    def player_action(self, name):
        if name == "volume":
            self.open_volume()
            return
        if name == "effect":
            self.send("next")
        elif name == "colors":
            self.send("colors")
        elif name == "favorite":
            self.toggle_favorite()
        else:
            self.playback(name)

    def is_favorite(self):
        now = self.current
        return bool(self.proc and now and now.get("song") in self.favorites)

    def toggle_favorite(self):
        """Estrella: guarda, o quita sin cambiar los efectos que se ven."""
        if not self.is_favorite():
            self.add_favorite()
            return
        key = self.current["song"]
        title = self.favorites.pop(key)["title"]
        self.favorites_changed()
        self.notify(self.tr("status_fav_removed", title=title))

    def comboboxes(self, widget):
        for child in widget.winfo_children():
            if isinstance(child, ttk.Combobox):
                yield child
            yield from self.comboboxes(child)

    def title_bar(self, dark):
        if sys.platform != "win32":
            return
        try:
            import ctypes
            self.root.update_idletasks()
            handle = ctypes.windll.user32.GetParent(self.root.winfo_id())
            value = ctypes.c_int(dark)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                handle, 20, ctypes.byref(value), ctypes.sizeof(value))
        except (OSError, AttributeError):
            pass

    # ---------------------------------------------------------- información
    def info_label(self):
        return "ⓘ Info ●" if self.new_version else "ⓘ Info"

    def check_updates(self):
        """Una sola consulta al abrir, sin frenar la ventana."""
        def work():
            self.new_version = updates.newer_version(rutas.VERSION)

        threading.Thread(target=work, daemon=True).start()

    def show_info(self):
        if self.info_window and self.info_window.winfo_exists():
            self.info_window.lift()
            return
        win = self.info_window = tk.Toplevel(self.root)
        window_place.center(win, self.root)
        win.title("Info")
        win.configure(background=THEMES[self.theme]["bg"])
        win.resizable(False, False)
        win.transient(self.root)
        frame = ttk.Frame(win, padding=18)
        frame.pack()
        ttk.Label(frame, text="SleeveSync",
                  font=("Segoe UI", 16, "bold")).pack(anchor="w")
        if self.new_version:
            ttk.Label(frame, text=self.tr("info_new_version",
                                          version=self.new_version),
                      font=("Segoe UI", 10, "bold"),
                      wraplength=340).pack(anchor="w", pady=(6, 0))
        for text in (self.tr("info_version", version=rutas.VERSION),
                     self.tr("info_about"),
                     self.tr("info_author"),
                     self.tr("info_license"),
                     self.tr("info_update")):
            ttk.Label(frame, text=text, wraplength=340,
                      justify="left").pack(anchor="w", pady=(6, 0))
        for key, path in (("info_releases", "/releases/latest"),
                          ("info_github", ""),
                          ("info_wiki", "/wiki"),
                          ("info_issues", "/issues")):
            ttk.Button(frame, text=self.tr(key),
                       command=lambda p=path: webbrowser.open(rutas.REPO + p)
                       ).pack(fill="x", pady=(8, 0))

    # ---------------------------------------------------------- gestión WLED
    def open_wled_settings(self):
        self.notebook.select(3)
        self.root.after(50, lambda: self.devices_scroll.yview_moveto(0.0))

    def refresh_wled_table(self):
        if not hasattr(self, "wled_tree"):
            return
        sel = self.wled_tree.selection()
        self.wled_tree.delete(*self.wled_tree.get_children())
        prim_id = self.primary_wled()["id"]
        for d in self.wled_devices:
            name = d["name"] + (self.tr("wled_primary_tag")
                                if d["id"] == prim_id else "")
            host = d["host"] or "—"
            mode = self.wled_mode_label(d["mode"])
            if not d["enabled"]:
                state = self.tr("wled_state_off")
            elif not d["host"]:
                state = self.tr("wled_state_preview")
            else:
                state = self.tr("wled_state_on")
            self.wled_tree.insert(
                "", "end", iid=d["id"],
                values=(name, host, d["port"], d["leds"], mode, state))
        if sel and sel[0] in [d["id"] for d in self.wled_devices]:
            self.wled_tree.selection_set(sel[0])
        elif self.wled_devices:
            self.wled_tree.selection_set(self.wled_devices[0]["id"])

    def selected_wled_id(self):
        sel = self.wled_tree.selection()
        return sel[0] if sel else None

    def add_wled_dialog(self):
        self._wled_modal(None)

    def edit_wled_dialog(self):
        did = self.selected_wled_id()
        if did:
            self._wled_modal(did)

    def _wled_modal(self, did):
        if self.proc:
            return
        existing = self.get_wled(did) if did else None
        is_primary = bool(existing and existing["id"] == self.primary_wled()["id"])
        c = THEMES[self.theme]

        win = tk.Toplevel(self.root)
        window_place.center(win, self.root)
        win.title(self.tr("wled_dialog_edit" if existing else "wled_dialog_add"))
        win.configure(background=c["bg"])
        win.resizable(False, False)
        win.transient(self.root)
        frame = ttk.Frame(win, padding=16)
        frame.pack()

        name_v = tk.StringVar(
            value=existing["name"] if existing else f"WLED {len(self.wled_devices) + 1}")
        host_v = tk.StringVar(value=existing["host"] if existing else "")
        port_v = tk.StringVar(value=str(existing["port"] if existing else 21324))
        leds_v = tk.StringVar(value=str(existing["leds"] if existing else 60))
        en_v = tk.BooleanVar(value=existing["enabled"] if existing else True)
        mode_k = existing["mode"] if existing else "custom"
        mode_v = tk.StringVar(value=self.wled_mode_label(mode_k))

        rows = [
            ("wled_field_name", name_v),
            ("wled_field_host", host_v),
            ("wled_field_port", port_v),
            ("wled_field_leds", leds_v),
        ]
        for i, (lbl_key, var) in enumerate(rows):
            ttk.Label(frame, text=self.tr(lbl_key)).grid(
                row=i, column=0, sticky="w", pady=3)
            e = ttk.Entry(frame, textvariable=var, width=28)
            e.grid(row=i, column=1, sticky="ew", padx=(10, 0), pady=3)
            if i == 0:
                e.focus_set()

        r = len(rows)
        if not is_primary:
            ttk.Label(frame, text=self.tr("wled_field_mode")).grid(
                row=r, column=0, sticky="w", pady=3)
            mc = ttk.Combobox(
                frame, textvariable=mode_v, width=25, state="readonly",
                values=[self.wled_mode_label("custom"),
                        self.wled_mode_label("mirror")])
            mc.grid(row=r, column=1, sticky="w", padx=(10, 0), pady=3)
            r += 1

        ttk.Checkbutton(frame, text=self.tr("wled_field_enabled"),
                        variable=en_v).grid(row=r, column=0, columnspan=2,
                                            sticky="w", pady=(6, 0))
        r += 1

        def save_dev():
            name = name_v.get().strip()
            if not name:
                messagebox.showerror(self.tr("dlg_error"),
                                     self.tr("wled_err_name"), parent=win)
                return
            try:
                port = int(port_v.get().strip() or 21324)
                if not 1 <= port <= 65535:
                    raise ValueError()
            except ValueError:
                messagebox.showerror(self.tr("dlg_error"),
                                     self.tr("wled_err_port"), parent=win)
                return
            try:
                leds = int(leds_v.get().strip())
                if not 1 <= leds <= 2000:
                    raise ValueError()
            except ValueError:
                messagebox.showerror(self.tr("dlg_error"),
                                     self.tr("wled_err_leds"), parent=win)
                return
            host, parsed_port = parse_host_port(host_v.get(), port)
            chosen_mode = ("custom" if is_primary else
                           ("mirror" if mode_v.get() == self.wled_mode_label("mirror")
                            else "custom"))
            if existing:
                old_leds = existing["leds"]
                existing["name"] = name
                existing["host"] = host
                existing["port"] = parsed_port
                existing["enabled"] = bool(en_v.get())
                existing["mode"] = chosen_mode
                if leds != old_leds:
                    new_segs = (rescale(existing["segments"], old_leds, leds)
                                or [segment(1, leds)])
                    existing["leds"] = leds
                    existing["segments"] = new_segs
            else:
                new_dev = {
                    "id": self.next_wled_id(),
                    "name": name,
                    "host": host,
                    "port": parsed_port,
                    "leds": leds,
                    "enabled": bool(en_v.get()),
                    "mode": chosen_mode,
                    "segments": [segment(1, leds)],
                }
                self.wled_devices.append(new_dev)
                did_sel = new_dev["id"]
                self.refresh_wled_table()
                self.wled_tree.selection_set(did_sel)
                self.switch_target("wled", did_sel)
                self.changed()
                win.destroy()
                return
            self.refresh_wled_table()
            self.switch_target(self.target_kind, self.target_id)
            self.changed()
            win.destroy()

        btns = ttk.Frame(frame)
        btns.grid(row=r, column=0, columnspan=2, sticky="e", pady=(12, 0))
        ttk.Button(btns, text=self.tr("dlg_cancel"),
                   command=win.destroy).pack(side="left", padx=(0, 6))
        ttk.Button(btns, text=self.tr("dlg_save"), command=save_dev,
                   style="Accent.TButton").pack(side="left")
        win.bind("<Return>", lambda _: save_dev())
        win.bind("<Escape>", lambda _: win.destroy())
        win.grab_set()
        self.root.wait_window(win)

    def toggle_wled_enabled(self):
        if self.proc:
            return
        did = self.selected_wled_id()
        dev = self.get_wled(did) if did else None
        if not dev:
            return
        dev["enabled"] = not dev["enabled"]
        self.refresh_wled_table()
        self.save()
        self.update_header_summary()

    def delete_wled_device(self):
        if self.proc:
            return
        did = self.selected_wled_id()
        dev = self.get_wled(did) if did else None
        if not dev:
            return
        if len(self.wled_devices) <= 1:
            messagebox.showinfo(self.tr("dlg_info"),
                                self.tr("wled_last_warning"))
            return
        if not self.confirm(self.tr("wled_confirm_delete", name=dev["name"])):
            return
        self.wled_devices = [d for d in self.wled_devices if d["id"] != did]
        self.wled_devices[0]["mode"] = "custom"
        if self.target_kind == "wled" and self.target_id == did:
            self.target_id = self.primary_wled()["id"]
        self.refresh_wled_table()
        self.switch_target(self.target_kind, self.target_id)
        self.changed()

    def test_selected_wled(self):
        did = self.selected_wled_id()
        dev = self.get_wled(did) if did else None
        if not dev:
            return
        if not dev["host"]:
            self.wled_test_msg.set(self.tr("wled_test_empty"))
            return
        self.wled_test_msg.set(self.tr("wled_test_running", name=dev["name"]))

        def work():
            try:
                info = test_wled_http(dev["host"])
                msg = self.tr("wled_test_ok", name=dev["name"],
                              host=dev["host"], info=info)
            except Exception as e:
                msg = self.tr("wled_test_fail", name=dev["name"],
                              host=dev["host"], err=str(e)[:120])
            self.events.put(("wled_test", msg))
        threading.Thread(target=work, daemon=True).start()

    def discover_wled(self):
        if self.proc:
            return
        if hasattr(self, "wled_discover_btn"):
            self.wled_discover_btn.config(state="disabled")
        self.wled_test_msg.set(self.tr("wled_discover_running"))

        def work():
            try:
                found = discover_wled_devices()
            except Exception as e:
                _log.write(f"WLED discover error: {e}\n")
                _log.flush()
                found = []
            self.events.put(("wled_discovered", found))
        threading.Thread(target=work, daemon=True).start()

    def show_discovered_wled(self, found):
        if not self.proc and hasattr(self, "wled_discover_btn"):
            self.wled_discover_btn.config(state="normal")
        if not found:
            msg = self.tr("wled_discover_none")
            self.wled_test_msg.set(msg)
            messagebox.showinfo(self.tr("wled_discover_title"), msg,
                                parent=self.root)
            return

        existing_hosts = {d["host"].strip().lower() for d in self.wled_devices if d["host"]}
        c = THEMES[self.theme]
        win = tk.Toplevel(self.root)
        window_place.center(win, self.root)
        win.title(self.tr("wled_discover_title"))
        win.configure(background=c["bg"])
        win.transient(self.root)
        frame = ttk.Frame(win, padding=16)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text=self.tr("wled_discover_found", count=len(found))).pack(
            anchor="w", pady=(0, 8))

        choices = []
        for dev in found:
            already = dev["host"].strip().lower() in existing_hosts
            var = tk.BooleanVar(value=not already)
            label = f"{dev['name']} — {dev['host']} ({dev['leds']} LEDs, v{dev['ver']})"
            if already:
                label += f" {self.tr('wled_discover_already')}"
            chk = ttk.Checkbutton(frame, text=label, variable=var,
                                  state="disabled" if already else "normal")
            chk.pack(anchor="w", pady=2)
            choices.append((var, dev, already))

        def add_selected():
            added = 0
            last_id = None
            # Si el único dispositivo actual está vacío (solo vista previa), lo rellenamos primero
            replace_first = (len(self.wled_devices) == 1
                             and not self.wled_devices[0]["host"])
            for var, dev, already in choices:
                if already or not var.get():
                    continue
                if replace_first:
                    prim = self.wled_devices[0]
                    old_leds = prim["leds"]
                    prim["name"] = dev["name"]
                    prim["host"] = dev["host"]
                    prim["port"] = dev["port"]
                    prim["enabled"] = True
                    if dev["leds"] != old_leds:
                        prim["leds"] = dev["leds"]
                        prim["segments"] = [segment(1, dev["leds"])]
                    last_id = prim["id"]
                    replace_first = False
                else:
                    new_dev = {
                        "id": self.next_wled_id(),
                        "name": dev["name"],
                        "host": dev["host"],
                        "port": dev["port"],
                        "leds": dev["leds"],
                        "enabled": True,
                        "mode": "custom",
                        "segments": [segment(1, dev["leds"])],
                    }
                    self.wled_devices.append(new_dev)
                    last_id = new_dev["id"]
                added += 1
            if added:
                self.refresh_wled_table()
                if last_id:
                    self.wled_tree.selection_set(last_id)
                    self.switch_target("wled", last_id)
                self.changed()
                self.wled_test_msg.set(self.tr("wled_discover_added", count=added))
            win.destroy()

        btns = ttk.Frame(frame)
        btns.pack(fill="x", pady=(12, 0))
        ttk.Button(btns, text=self.tr("dlg_cancel"),
                   command=win.destroy).pack(side="right")
        ttk.Button(btns, text=self.tr("btn_wled_add_selected"),
                   command=add_selected, style="Accent.TButton").pack(
                       side="right", padx=(0, 6))
        self.wled_test_msg.set("")
        win.bind("<Escape>", lambda _: win.destroy())
        win.grab_set()
        self.root.wait_window(win)

    # ---------------------------------------------------------- configuración
    def load(self):
        try:
            with open(CONFIG, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}

    def restore_segments(self, saved, n):
        data = saved.get("segments")
        try:
            if isinstance(data, list) and data:
                luces.parse_segments(json.dumps(data), n)
                return data
            if isinstance(data, str):
                result = []
                for idx, _, _ in luces.parse_segments(data, n):
                    result.append(segment(int(idx.min()) + 1, int(idx.max()) + 1,
                                          reverse=bool(idx[0] > idx[-1])))
                return result
        except (ValueError, KeyError, TypeError):
            pass
        return [segment(1, n)]

    def save(self):
        prim = self.primary_wled()
        data = {
            "lang": self.lang,
            "theme": self.theme,
            "dev_mode": self.dev_mode,
            "wled_devices": self.wled_devices,
            # Compatibilidad hacia atrás
            "wled": prim["host"],
            "leds": str(prim["leds"]),
            "segments": prim["segments"],
            "spotify": self.spotify.get(),
            "delay": self.delay.get(),
            "device": ("" if self.device.get() == self.auto_audio_label
                       else self.device.get()),
            "own": self.own,
            "openrgb_devices": self.devices_found,
            "groups": self.groups,
            "brightness": self.brightness.get(),
            "gain": self.gain.get(),
            "fade": self.fade_value(),
            "autostart": self.autostart.get(),
            "boot_lights": self.boot_lights.get(),
            "boot_tray": self.boot_tray.get(),
            "volume_brightness": self.volume_bright.get(),
            "volume_off": self.vol_off.get(),
            "volume_min": self.vol_min.get(),
            "openrgb": self.use_openrgb.get(),
            "openrgb_address": self.openrgb_address.get(),
            "openrgb_mode": self.openrgb_mode_key,
            "openrgb_excluded": self.openrgb_excluded,
            "effects_version": 2,
            "pause_mode": self.pause_key,
            "palette": self.palette_key,
            "custom_colors": self.custom_colors,
            "speed": self.speed.get(),
            "speed_rhythm": self.speed_rhythm.get(),
            "speed_slow": self.speed_slow.get(),
            "speed_fast": self.speed_fast.get(),
            "smoothing": self.smooth.get(),
            "use_spotify": self.use_spotify.get(),
            "animations": self.animations.get(),
            "folded": sorted(self.folded),
            "led_view": self.led_view,
            "variations": self.variations.get(),
            "variation_effects": self.var_pool,
            "variation_sensitivity": int(float(self.var_sens.get())),
            "variation_max": self.variation_values()[1],
            "windows_media": self.media.get(),
            "sleep_minutes": self.sleep_minutes(),
            "hotkeys_on": self.hotkeys_on.get(),
            "hotkeys": {a: v.get() for a, v in self.hotkey_vars.items()},
            "on_close": self.on_close_key,
            "profiles": self.profiles,
            "profile": self.profile.get(),
        }
        try:
            if self.root.state() == "normal":
                rw, rh = self.root.winfo_width(), self.root.winfo_height()
                if rw >= 680 and rh >= 560:
                    data["window_size"] = [rw, rh]
                    self.saved_window_size = [rw, rh]
        except tk.TclError:
            pass
        try:
            with open(CONFIG, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        except OSError:
            pass

    def query_audio_devices(self):
        try:
            r = subprocess.run(
                rutas.motor(sys.executable, "--listar"), capture_output=True,
                encoding="utf-8", errors="replace", timeout=10,
                env={**os.environ, "PYTHONIOENCODING": "utf-8"},
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.SubprocessError) as e:
            _log.write(f"No se pudieron listar dispositivos: {e}\n")
            return [self.auto_audio_label]
        if r.returncode:
            _log.write(f"Fallo al listar ({r.returncode}):\n{r.stderr}\n")
            _log.flush()
            return [self.auto_audio_label]
        return [self.auto_audio_label] + r.stdout.splitlines()

    def update_devices(self):
        def work():
            self.events.put(("audio_devices", self.query_audio_devices()))
        threading.Thread(target=work, daemon=True).start()

    def list_openrgb(self):
        command = rutas.motor(
            console_python(), "--listar-openrgb",
            f"--openrgb={self.openrgb_address.get().strip()}")
        self.devices_button.config(state="disabled")

        def work():
            try:
                r = subprocess.run(
                    command, capture_output=True, encoding="utf-8",
                    errors="replace", timeout=25,
                    env={**os.environ, "PYTHONIOENCODING": "utf-8"},
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                result = (r.returncode, r.stdout.splitlines(), r.stderr)
            except (OSError, subprocess.SubprocessError) as e:
                result = (1, [], str(e))
            self.events.put(("openrgb", result))
        threading.Thread(target=work, daemon=True).start()

    def choose_openrgb(self, code, lines, error):
        found = {}
        for line in lines:
            count, _, device = line.partition("\t")
            if count.isdigit() and device:
                found[device] = int(count)
        names = list(found)
        if not code and names:
            self.devices_found = found
            self.target_combo.config(values=self.target_choices())
            self.identify_combo.config(values=names)
            self.save()
        if not self.proc:
            self.devices_button.config(state="normal")
        if code or not names:
            _log.write(error)
            _log.flush()
            if "No module named 'openrgb'" in error:
                if hasattr(self, "install_button") and messagebox.askyesno(
                        "OpenRGB", self.tr("openrgb_missing_ask")):
                    self.install()
                return
            messagebox.showerror(
                "OpenRGB", self.tr("openrgb_not_found", log=LOG))
            return
        win = tk.Toplevel(self.root)
        window_place.center(win, self.root)
        win.title(self.tr("openrgb_dialog_title"))
        win.configure(background=THEMES[self.theme]["bg"])
        win.transient(self.root)
        frame = ttk.Frame(win, padding=16)
        frame.pack()
        chosen = {}
        for name in dict.fromkeys(names):
            chosen[name] = tk.BooleanVar(value=name not in self.openrgb_excluded)
            ttk.Checkbutton(frame, text=name, variable=chosen[name]).pack(
                anchor="w")

        def accept():
            self.openrgb_excluded = [n for n, v in chosen.items() if not v.get()]
            self.save()
            win.destroy()
        ttk.Button(frame, text=self.tr("dlg_accept"), command=accept,
                   style="Accent.TButton").pack(pady=(10, 0))

    def update_labels(self):
        self.brightness_text.set(f"{self.brightness.get():.0f}%")
        self.gain_text.set(f"{self.gain.get():.0f}%")
        self.speed_text.set(f"{self.speed.get():.0f}%")
        self.smooth_text.set(f"{self.smooth.get():.0f}%")
        self.vol_off_text.set(f"{self.vol_off.get():.0f} dB")
        self.vol_min_text.set(f"{self.vol_min.get():.0f}%")
        value = self.fade_value()
        self.fade_text.set(f"{value:.1f} s" if value else self.tr("fade_disabled"))

    def set_brightness(self, _=None):
        self.update_labels()
        self.send(f"brillo {self.brightness.get() / 100:.2f}")

    def set_gain(self, _=None):
        self.update_labels()
        self.send(f"gain {self.gain.get() / 100:.2f}")

    def show_volume_box(self):
        if self.volume_bright.get():
            self.volume_box.grid()
        else:
            self.volume_box.grid_remove()

    def set_volume_range(self, _=None):
        self.update_labels()
        self.send(f"volrange {self.vol_off.get():.1f} "
                  f"{self.vol_min.get() / 100:.2f}")

    def show_rhythm_box(self):
        self.speed_slow_text.set(f"{self.speed_slow.get():.0f}%")
        self.speed_fast_text.set(f"{self.speed_fast.get():.0f}%")
        if self.speed_rhythm.get():
            self.rhythm_box.grid()
        else:
            self.rhythm_box.grid_remove()

    def send_speed_rhythm(self, _=None):
        self.show_rhythm_box()
        self.send(f"speedrhythm {int(self.speed_rhythm.get())} "
                  f"{self.speed_slow.get() / 100:.2f} "
                  f"{self.speed_fast.get() / 100:.2f}")

    def set_speed_rhythm(self):
        self.send_speed_rhythm()
        self.save()

    def set_volume_bright(self):
        self.show_volume_box()
        self.send(f"volbright {int(self.volume_bright.get())}")
        self.save()

    def media_app(self):
        """La aplicación elegida como fuente de audio, o None."""
        device = self.device.get()
        return (device[len(luces.APP_PREFIX):]
                if device.startswith(luces.APP_PREFIX) else None)

    def player_visible(self):
        self.timeline.app = self.media_app()
        return self.root.state() not in ("withdrawn", "iconic")

    def playback(self, action):
        app = self.media_app()
        threading.Thread(
            target=lambda: self.events.put(
                ("notice", controles.control(action, app))),
            daemon=True).start()

    def install(self):
        requirements = os.path.join(rutas.RAIZ, "requirements.txt")
        self.install_button.config(state="disabled")
        self.notify(self.tr("status_installing"))

        def work():
            try:
                r = subprocess.run(
                    [console_python(), "-m", "pip", "install", "-r",
                     requirements], capture_output=True, encoding="utf-8",
                    errors="replace",
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                result = (r.returncode, r.stdout + r.stderr)
            except OSError as e:
                result = (1, str(e))
            self.events.put(("installed", result))
        threading.Thread(target=work, daemon=True).start()

    def installed(self, code, output):
        _log.write(output)
        _log.flush()
        if code:
            if hasattr(self, "install_button"):
                self.install_button.config(state="normal")
            self.notify(self.tr("status_install_failed", log=LOG))
            messagebox.showerror(self.tr("dlg_install_title"),
                                 f"{output[-1200:]}\n\n{LOG}")
            return
        self.missing_libs = []
        self.render_missing_libs()
        self.notify(self.tr("status_installed"))
        messagebox.showinfo(self.tr("dlg_install_title"),
                            self.tr("dlg_install_ok"))

    def set_spotify(self):
        self.send(f"spotify {int(self.use_spotify.get())}")
        self.save()
        self.update_tray()

    # ---------------------------------------------------------- perfiles
    def snapshot(self):
        prim = self.primary_wled()
        return copy.deepcopy({
            "leds": prim["leds"],
            "segments": prim["segments"],
            "wled_layouts": {
                d["id"]: {"n": d["leds"], "segments": d["segments"],
                          "mode": d["mode"]}
                for d in self.wled_devices[1:]
            },
            "own": self.own,
            "groups": self.groups,
            "brightness": self.brightness.get(),
            "gain": self.gain.get(),
            "volume_brightness": self.volume_bright.get(),
            "volume_off": self.vol_off.get(),
            "volume_min": self.vol_min.get(),
            "speed": self.speed.get(),
            "speed_rhythm": self.speed_rhythm.get(),
            "speed_slow": self.speed_slow.get(),
            "speed_fast": self.speed_fast.get(),
            "smoothing": self.smooth.get(),
            "palette": self.palette_key,
            "custom_colors": self.custom_colors,
            "effects_version": 2,
        })

    def save_profile(self):
        name = self.profile.get()
        if not name:
            self.save_profile_as()
            return
        if name in self.profiles and self.unsaved(name) and not self.confirm(
                self.tr("profile_confirm_overwrite", name=name)):
            return
        self.store_profile()

    def store_profile(self):
        self.active = self.profile.get()
        self.profiles[self.profile.get()] = self.snapshot()
        self.profiles_changed()
        self.notify(self.tr("status_profile_saved", name=self.profile.get()))

    def save_profile_as(self):
        name = simpledialog.askstring(
            self.tr("profile_dialog_title"),
            self.tr("profile_dialog_prompt"), parent=self.root)
        name = (name or "").strip()
        if not name or (name in self.profiles and not messagebox.askyesno(
                self.tr("profile_dialog_title"),
                self.tr("profile_confirm_replace", name=name))):
            return
        self.profile.set(name)
        self.store_profile()

    def delete_profile(self):
        name = self.profile.get()
        if name not in self.profiles or not messagebox.askyesno(
                self.tr("profile_delete"),
                self.tr("profile_confirm_delete", name=name)):
            return
        del self.profiles[name]
        self.active = ""
        self.profile.set("")
        self.profiles_changed()

    def profiles_changed(self):
        self.profile_combo.config(values=sorted(self.profiles))
        self.save()
        self.update_tray()

    def unsaved(self, name):
        saved = copy.deepcopy(self.profiles.get(name))
        prim_n = self.primary_wled()["leds"]
        try:
            if saved["leds"] != prim_n:
                saved["segments"] = rescale(saved["segments"], saved["leds"],
                                            prim_n)
            saved["groups"] = self.restore_groups(saved)
            now = self.snapshot()
            return any(saved[key] != now[key] for key in saved
                       if key not in ("leds", "effects_version",
                                      "wled_layouts"))
        except (KeyError, TypeError, ZeroDivisionError):
            return True

    def may_discard(self):
        prim = self.primary_wled()
        if self.active in self.profiles:
            lost = self.unsaved(self.active)
        else:
            lost = (bool(self.own)
                    or not is_preset(prim["segments"], prim["leds"])
                    or self.groups != efectos.default_groups())
        if not lost:
            return True
        self.show_window()
        return self.confirm(self.tr("profile_confirm_discard"))

    def load_profile(self, name):
        if not self.may_discard():
            self.profile.set(self.active)
            return
        prim = self.primary_wled()
        try:
            data = copy.deepcopy(self.profiles[name])
            old = int(data["leds"])
            segments = data["segments"]
            if old != prim["leds"]:
                segments = rescale(segments, old, prim["leds"])
            luces.parse_segments(json.dumps(segments), prim["leds"])
            groups = self.restore_groups(data)
            brightness, gain = float(data["brightness"]), float(data["gain"])
        except (KeyError, TypeError, ValueError, ZeroDivisionError):
            self.profile.set(self.active)
            messagebox.showerror(
                self.tr("profile_error_title"),
                self.tr("profile_load_error", name=name))
            return
        self.profile.set(name)
        self.active = name
        prim["segments"] = segments or [segment(1, prim["leds"])]
        if "wled_layouts" in data and isinstance(data["wled_layouts"], dict):
            for d in self.wled_devices[1:]:
                layout = data["wled_layouts"].get(d["id"])
                if not layout:
                    continue
                try:
                    segs = layout["segments"]
                    old_n = int(layout["n"])
                    if old_n != d["leds"]:
                        segs = rescale(segs, old_n, d["leds"])
                    luces.parse_segments(json.dumps(segs), d["leds"])
                    d["segments"] = segs or [segment(1, d["leds"])]
                    if layout.get("mode") in ("custom", "mirror"):
                        d["mode"] = layout["mode"]
                except (KeyError, TypeError, ValueError, ZeroDivisionError):
                    pass
        if "own" in data:
            self.own = self.restore_own(data["own"])
        self.switch_target("wled", prim["id"])
        self.groups, self.selected = groups, 0
        self.brightness.set(brightness)
        self.gain.set(gain)
        self.volume_bright.set(bool(data.get("volume_brightness", False)))
        self.vol_off.set(data.get("volume_off", -45))
        self.vol_min.set(data.get("volume_min", 0))
        self.set_volume_range()
        self.set_volume_bright()
        self.set_brightness()
        self.set_gain()
        # los perfiles anteriores no tienen estos ajustes
        self.speed.set(data.get("speed", 100))
        self.smooth.set(data.get("smoothing", 0))
        self.set_speed()
        self.set_smooth()
        self.speed_rhythm.set(bool(data.get("speed_rhythm", False)))
        self.speed_slow.set(data.get("speed_slow", 70))
        self.speed_fast.set(data.get("speed_fast", 140))
        self.set_speed_rhythm()
        if data.get("palette") in PALETTE_KEYS:
            colors = data.get("custom_colors")
            if colors and ambiente.parse_palette(",".join(colors)) is not None:
                self.custom_colors = list(colors)
            self.palette_key = data["palette"]
            self.apply_palette()
        if self.group.get() not in groups:
            self.group.set(next(iter(groups), ""))
        self.show_group()
        self.groups_changed()
        self.refresh_wled_table()
        self.changed()
        self.update_tray()

    # ---------------------------------------------------------- acceso directo
    def create_shortcut(self):
        try:
            path = acceso_directo.create()
        except Exception as e:
            messagebox.showerror(
                self.tr("dlg_shortcut_title"),
                self.tr("dlg_shortcut_err", err=e))
            return
        messagebox.showinfo(
            self.tr("dlg_shortcut_title"),
            self.tr("dlg_shortcut_ok", path=path))

    # ---------------------------------------------------------- bandeja
    def on_window_close(self):
        mode = self.on_close_key
        if mode == "preguntar":
            mode = self.ask_close()
        if mode == "cerrar":
            self.close()
        elif mode == "bandeja":
            self.minimize()

    def ask_close(self):
        c = THEMES[self.theme]
        win = tk.Toplevel(self.root)
        window_place.center(win, self.root)
        win.title(self.tr("dlg_close"))
        win.configure(background=c["bg"])
        win.resizable(False, False)
        win.transient(self.root)
        choice, remember = tk.StringVar(), tk.BooleanVar(value=False)
        frame = ttk.Frame(win, padding=16)
        frame.pack()
        ttk.Label(frame, text=self.tr("dlg_close_prompt")).pack(anchor="w")
        buttons = ttk.Frame(frame)
        buttons.pack(pady=10)
        for lbl_key, value in (("on_close_tray", "bandeja"),
                               ("on_close_exit", "cerrar")):
            ttk.Button(buttons, text=self.tr(lbl_key),
                       command=lambda v=value: (choice.set(v),
                                                win.destroy())).pack(
                           side="left", padx=4)
        ttk.Checkbutton(frame, text=self.tr("dlg_close_remember"),
                        variable=remember).pack(anchor="w")
        win.bind("<Escape>", lambda _: win.destroy())
        win.wait_visibility()
        win.grab_set()
        self.root.wait_window(win)
        if choice.get() and remember.get():
            self.on_close_key = choice.get()
            self.on_close.set(self.close_label(self.on_close_key))
            self.save()
        return choice.get() or None

    def ensure_tray(self):
        """El icono de la bandeja está desde que se abre el programa."""
        if not self.tray:
            self.start_tray()

    def minimize(self):
        self.save()
        if not self.tray and not self.start_tray():
            self.root.iconify()
            self.notify(self.tr("status_tray_unavailable", log=LOG))
            return
        self.root.withdraw()

    def start_tray(self):
        if sys.platform == "darwin":
            return False
        try:
            import pystray
            ask = self.events.put
            item = pystray.MenuItem

            def profile_item(name):
                label = (name.replace("&", "&&")
                         if sys.platform == "win32" else name)
                return item(label, lambda: ask(("profile", name)), radio=True,
                            checked=lambda _: self.tray_state[1] == name)

            menu = pystray.Menu(
                item(lambda _: self.tray_labels["show"],
                     lambda: ask(("show", None)), default=True),
                item(lambda _: (self.tray_labels["stop"]
                                if self.tray_state[0]
                                else self.tray_labels["start"]),
                     lambda: ask(("toggle", None))),
                item(lambda _: self.tray_labels["spotify"],
                     lambda: ask(("spotify", None)),
                     checked=lambda _: self.tray_state[2]),
                item(lambda _: self.tray_labels["prev"],
                     lambda: ask(("playback", "anterior"))),
                item(lambda _: self.tray_labels["play"],
                     lambda: ask(("playback", "pausa"))),
                item(lambda _: self.tray_labels["next"],
                     lambda: ask(("playback", "siguiente"))),
                item(lambda _: self.tray_labels["profiles"], pystray.Menu(
                    lambda: [profile_item(n) for n in self.tray_state[3]])),
                item(lambda _: self.tray_labels["quit"],
                     lambda: ask(("quit", None))))
            self.update_tray()
            self.tray = pystray.Icon("luces", acceso_directo.icon_image(64, bool(self.proc)),
                                     self.tr("app_title"), menu)
            self.tray.run_detached()
        except Exception as e:
            _log.write(f"Sin bandeja: {e}\n")
            _log.flush()
            self.tray = None
            return False
        return True

    def update_tray(self):
        self.tray_labels = {
            "show": self.tr("tray_show"),
            "start": self.tr("btn_start"),
            "stop": self.tr("btn_stop"),
            "spotify": self.tr("tray_spotify"),
            "prev": self.tr("media_prev").replace("⏮ ", ""),
            "play": self.tr("media_play_pause").replace("⏯ ", ""),
            "next": self.tr("media_next").replace(" ⏭", ""),
            "profiles": self.tr("tray_profiles"),
            "quit": self.tr("tray_quit"),
        }
        self.tray_state = (bool(self.proc), self.profile.get(),
                           self.use_spotify.get(), sorted(self.profiles))
        if self.tray:
            try:
                self.tray.update_menu()
            except Exception:
                _log.write(traceback.format_exc())
                _log.flush()

    def show_window(self):
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    def listen(self):
        while True:
            try:
                conn, _ = INSTANCE.accept()
                with conn:
                    conn.settimeout(1)
                    if conn.recv(32) == b"luces:mostrar":
                        conn.sendall(b"luces:ok")
                        self.events.put(("show", None))
            except OSError:
                pass

    def handle_events(self):
        while not self.events.empty():
            action, value = self.events.get()
            if action == "show":
                self.show_window()
            elif action == "toggle":
                self.toggle()
            elif action == "spotify":
                self.use_spotify.set(not self.use_spotify.get())
                self.set_spotify()
            elif action == "audio_devices":
                self.audio_devices_list = value
                if hasattr(self, "audio_combo"):
                    if self.device.get() not in value:
                        self.audio_devices_list.append(self.device.get())
                    self.audio_combo.config(values=self.audio_devices_list)
            elif action == "missing_libs":
                self.missing_libs = value
                self.render_missing_libs()
                if value and not self.proc:
                    self.notify(self.tr("status_missing_libs"))
            elif action == "identify_failed":
                self.notify(self.tr("identify_failed", err=value))
            elif action == "wled_test":
                self.wled_test_msg.set(value)
            elif action == "wled_discovered":
                self.show_discovered_wled(value)
            elif action == "openrgb":
                self.choose_openrgb(*value)
            elif action == "autostart":
                self.autostart_done(*value)
            elif action == "playback":
                self.playback(value)
            elif action == "hotkey":
                self.hotkey(value)
            elif action == "hotkey_problem":
                self.hotkey_text.set(self.tr(
                    "hotkey_conflict", names=", ".join(
                        self.tr(HOTKEY_LABELS[a]).rstrip(":")
                        for a in value)))
            elif action == "installed":
                self.installed(*value)
            elif action == "notice":
                self.send("poll")
                if value:
                    if self.proc:
                        messagebox.showinfo(self.tr("media_title"), value)
                    else:
                        self.notify(value)
            elif action == "profile":
                self.load_profile(value)
            elif action == "quit":
                self.close()
                return False
        return True

    # ---------------------------------------------------------- grupos
    def restore_groups(self, saved):
        data = saved.get("groups")
        try:
            if isinstance(data, dict):
                groups = {str(name): {"effects": list(g["effects"]),
                                      "genres": list(g["genres"])}
                          for name, g in data.items()}
                if saved.get("effects_version", 1) < 2:
                    groups = efectos.upgrade_groups(groups)
                old = ["estrobo_color", "relampago", "explosion", "estrobo",
                       "camaras", "choque", "martillo"]
                if sorted(groups.get("Drops", {}).get("effects", [])) == sorted(old):
                    del groups["Drops"]
                return groups
        except (KeyError, TypeError):
            pass
        return efectos.default_groups()

    def effect_choices(self):
        return [self.tr("status_auto_label"),
                *(self.effect_label(f"group:{name}") for name in self.groups),
                *(self.effect_label(e) for e in self.effect_names())]

    def choose_group(self, _=None):
        self.group.set(nombres.group_key(
            self.lang, self.group_label.get(), self.groups))
        self.show_group()

    def show_group(self):
        self.group_label.set(self.group_text(self.group.get()))
        group = self.groups.get(self.group.get(),
                                {"effects": [], "genres": []})
        for name, var in self.effect_vars.items():
            var.set(name in group["effects"])
        for name, var in self.genre_vars.items():
            var.set(name in group["genres"])

    def edit_group(self):
        if self.group.get() not in self.groups:
            return
        self.groups[self.group.get()] = {
            "effects": [n for n, v in self.effect_vars.items() if v.get()],
            "genres": [n for n, v in self.genre_vars.items() if v.get()]}
        self.groups_changed()

    def create_group(self):
        name = self.new_name.get().strip()
        if not name or name in self.groups:
            messagebox.showerror(self.tr("group_invalid_title"),
                                 self.tr("group_invalid_msg"))
            return
        self.groups[name] = {"effects": [], "genres": []}
        self.group.set(name)
        self.new_name.set("")
        self.show_group()
        self.groups_changed()

    def rename_group(self):
        old = self.group.get()
        if old not in self.groups:
            return
        new = simpledialog.askstring(
            self.tr("group_rename"), self.tr("group_rename_prompt"),
            initialvalue=old, parent=self.root)
        new = (new or "").strip()
        if not new or new == old:
            return
        if new in self.groups:
            messagebox.showerror(self.tr("group_invalid_title"),
                                 self.tr("group_invalid_msg"))
            return
        self.groups[new] = self.groups.pop(old)
        all_segs = [
            *(s for d in self.wled_devices for s in d["segments"]),
            *(s for o in self.own.values() for s in o["segments"]),
        ]
        for s in all_segs:
            if s["effect"] == f"group:{old}":
                s["effect"] = f"group:{new}"
        self.group.set(new)
        self.groups_changed()
        self.changed()

    def delete_group(self):
        name = self.group.get()
        if name not in self.groups or not messagebox.askyesno(
                self.tr("group_delete"),
                self.tr("group_confirm_delete",
                        name=self.group_text(name))):
            return
        del self.groups[name]
        all_segs = [
            *(s for d in self.wled_devices for s in d["segments"]),
            *(s for o in self.own.values() for s in o["segments"]),
        ]
        for s in all_segs:
            if s["effect"] == f"group:{name}":
                s["effect"] = "auto"
        self.group.set(next(iter(self.groups), ""))
        self.show_group()
        self.groups_changed()
        self.changed()

    def groups_changed(self):
        self.group_combo.config(
            values=[self.group_text(g) for g in self.groups])
        self.group_label.set(self.group_text(self.group.get()))
        self.effect_combo.config(values=self.effect_choices())
        self.save()
        self.send("groups " + json.dumps(self.groups))

    # ---------------------------------------------------------- colores y pausa
    def current_colors(self):
        if self.palette_key == "propia":
            return self.custom_colors
        return ambiente.PALETTES.get(self.palette_key)

    def palette_text(self):
        return ",".join(self.current_colors() or ())

    def draw_swatches(self):
        canvas = self.swatches
        canvas.delete("all")
        canvas.configure(background=THEMES[self.theme]["card"])
        for i, color in enumerate(self.current_colors() or ()):
            canvas.create_rectangle(i * 21 + 1, 1, i * 21 + 19, 19,
                                    fill=color, width=0)

    def apply_palette(self):
        self.palette_var.set(self.tr(f"palette_{self.palette_key}"))
        self.draw_swatches()
        self.tint_card()
        self.send(f"palette {self.palette_text() or '-'}")
        self.save()

    def change_palette(self, _=None):
        self.palette_key = next(
            k for k in PALETTE_KEYS
            if self.tr(f"palette_{k}") == self.palette_var.get())
        self.apply_palette()

    def pick_color(self, event):
        """Tocar un cuadrito lo cambia y pasa a la paleta personalizada."""
        colors = self.current_colors()
        if not colors:
            return
        index = max(0, min(3, int(event.x // 21)))
        chosen = colorchooser.askcolor(
            color=colors[index], parent=self.root,
            title=self.tr("dlg_pick_color"))[1]
        if chosen:
            self.custom_colors = list(colors)
            self.custom_colors[index] = chosen
            self.palette_key = "propia"
            self.apply_palette()

    def change_pause(self, _=None):
        self.pause_key = next(
            k for k in self.pause_options()
            if self.pause_label(k) == self.pause_var.get())
        self.send(f"pause {self.pause_key}")
        self.save()

    def set_speed(self, _=None):
        self.update_labels()
        self.send(f"speed {self.speed.get() / 100:.2f}")

    def set_smooth(self, _=None):
        self.update_labels()
        self.send(f"smooth {self.smooth.get() / 100:.2f}")

    def draw_meter(self):
        c, canvas = THEMES[self.theme], self.meter
        canvas.delete("all")
        canvas.configure(background=c["bg"])
        try:
            width = max(40, int(canvas.winfo_width())) - 16
        except (TypeError, ValueError, tk.TclError):
            width = 300
        canvas.create_rectangle(0, 3, width, 9, fill=c["empty"], width=0)
        bar = canvas.create_rectangle(0, 3, 0, 9, fill=c["accent"], width=0)
        dot = canvas.create_oval(width + 5, 1, width + 15, 11,
                                 fill=c["empty"], width=0)
        self.meter_items = (bar, dot, width)

    def update_meter(self, f):
        """Barra de nivel y punto de golpe."""
        if not self.meter_items:
            return
        bar, dot, width = self.meter_items
        c = THEMES[self.theme]
        now = time.monotonic()
        level = (f or {}).get("level", 0.0)
        beats = (f or {}).get("beats", 0)
        if f and beats != self.beats_seen:
            self.beat_until = now + 0.12
        self.beats_seen = beats
        color = ("#e5484d" if level > 0.92 else
                 "#f0b429" if level > 0.75 else "#2fa572")
        self.meter.coords(bar, 0, 3, width * level, 9)
        self.meter.itemconfigure(bar, fill=color)
        self.meter.itemconfigure(
            dot, fill=c["accent"] if f and now < self.beat_until
            else c["empty"])

    # ---------------------------------------------------------- identificar
    def identify_wled(self):
        did = self.selected_wled_id()
        device = self.get_wled(did) if did else None
        if not device:
            self.notify_devices(self.tr("identify_select"))
            return
        if not device["host"]:
            self.notify_devices(self.tr("wled_test_empty"))
            return
        self.notify_devices(self.tr("identify_running",
                                    name=device["name"]))
        if self.proc and device["enabled"]:     # las luces ya le están enviando
            self.send(f"identify wled {did}")
            return
        host, port, leds = device["host"], device["port"], device["leds"]

        def work():
            client = luces.Wled(host, port)
            start = time.monotonic()
            while (elapsed := time.monotonic() - start) < 2.0:
                client.send(ambiente.blink(leds, elapsed))
                time.sleep(0.1)
            client.send(ambiente.blink(leds, 0) * 0)
            if client.errors:
                self.events.put(("identify_failed", client.last_error))
            client.close()
        threading.Thread(target=work, daemon=True).start()

    def identify_openrgb(self):
        name = self.identify_openrgb_var.get()
        if not name:
            self.notify_devices(self.tr("identify_openrgb_none"))
            return
        self.notify_devices(self.tr("identify_running", name=name))
        if (self.proc and self.proc_openrgb
                and name not in self.openrgb_excluded):
            self.send(f"identify openrgb {name}")
            return
        address = self.openrgb_address.get().strip()

        def work():
            try:
                salida_openrgb.identify(address, name, ambiente.blink)
            except Exception as e:
                self.events.put(("identify_failed", str(e)[:150]))
        threading.Thread(target=work, daemon=True).start()

    def notify_devices(self, text):
        """Aviso en la pestaña Dispositivos y en la tarjeta de arriba."""
        self.wled_test_msg.set(text)
        self.notify(text)

    # ---------------------------------------------------------- respaldo
    def export_backup(self):
        path = filedialog.asksaveasfilename(
            parent=self.root, defaultextension=".json",
            initialfile="luces-respaldo.json", filetypes=[("JSON", "*.json")])
        if not path:
            return
        colors = luces.load_favorites(COLORS)
        try:
            respaldo.write(
                path, profiles=self.profiles, favorites=self.favorites,
                groups=self.groups, colors=colors, setup=self.snapshot(),
                wled_devices=self.wled_devices,
                custom_colors=self.custom_colors)
        except OSError as e:
            messagebox.showerror(self.tr("sec_backup"), str(e))
            return
        self.notify(self.tr("backup_saved", path=path))
        messagebox.showinfo(self.tr("sec_backup"),
                            self.tr("backup_saved", path=path))

    def import_backup(self):
        if self.proc:
            return
        path = filedialog.askopenfilename(
            parent=self.root, filetypes=[("JSON", "*.json")])
        if not path:
            return
        try:
            data = respaldo.read(path)
        except (OSError, ValueError) as e:
            messagebox.showerror(self.tr("sec_backup"),
                                 self.tr("backup_bad", err=str(e)[:200]))
            return
        profiles = data.get("profiles", {})
        favorites = data.get("favorites", {})
        if not self.confirm(self.tr("backup_confirm", profiles=len(profiles),
                                    favorites=len(favorites))):
            return
        apply = bool(data.get("setup")) and self.confirm(
            self.tr("backup_confirm_setup"))
        # copia de lo anterior, por si hay que volver atrás
        self.save()
        for original in (CONFIG, FAVORITES):
            try:
                shutil.copy2(original, original + ".antes-de-importar")
            except OSError:
                pass
        self.profiles.update(profiles)
        self.groups.update(data.get("groups", {}))
        self.favorites.update(favorites)
        colors = luces.load_favorites(COLORS)
        colors.update(data.get("colors", {}))
        luces.save_json(COLORS, colors)
        if data.get("custom_colors"):
            self.custom_colors = list(data["custom_colors"])
        if apply:
            self.apply_backup_setup(data)
        self.group.set(next(iter(self.groups), ""))
        self.favorites_changed()
        self.save()
        self.build_all()
        self.update_tray()
        messagebox.showinfo(self.tr("sec_backup"), self.tr("backup_loaded"))

    def apply_backup_setup(self, data):
        """Dispositivos, segmentos y ajustes del archivo."""
        setup = data["setup"]
        if data.get("wled_devices"):
            self.wled_devices = self.restore_wled_devices(
                {"wled_devices": data["wled_devices"]})
        primary = self.primary_wled()
        segments = setup["segments"]
        if not data.get("wled_devices"):
            segments = rescale(segments, setup["leds"], primary["leds"])
        primary["segments"] = segments or [segment(1, primary["leds"])]
        for device in self.wled_devices[1:]:
            if not device.get("segments"):
                device["segments"] = [segment(1, device["leds"])]
        self.own = self.restore_own(setup.get("own"))
        for var, key in ((self.brightness, "brightness"), (self.gain, "gain"),
                         (self.vol_off, "volume_off"),
                         (self.vol_min, "volume_min"), (self.speed, "speed"),
                         (self.speed_slow, "speed_slow"),
                         (self.speed_fast, "speed_fast"),
                         (self.smooth, "smoothing")):
            if isinstance(setup.get(key), (int, float)):
                var.set(setup[key])
        self.volume_bright.set(bool(setup.get("volume_brightness", False)))
        self.speed_rhythm.set(bool(setup.get("speed_rhythm", False)))
        if setup.get("palette") in PALETTE_KEYS:
            self.palette_key = setup["palette"]
        self.profile.set("")
        self.active = ""
        self.target_kind, self.target_id = "wled", primary["id"]
        self.selected = 0

    # ---------------------------------------------------------- favoritos
    def selected_favorite(self):
        chosen = self.tree.selection()
        return chosen[0] if chosen and chosen[0] in self.favorites else None

    def show_favorites(self, select=None):
        select = select or self.selected_favorite()
        self.tree.delete(*self.tree.get_children())
        for key, fav in sorted(self.favorites.items(),
                               key=lambda item: item[1]["title"].lower()):
            self.tree.insert("", "end", iid=key, values=(
                fav["title"], ", ".join(
                    nombres.effect(self.lang, e) for e in fav["effects"])))
        if select in self.favorites:
            self.tree.selection_set(select)
            self.tree.see(select)
        self.select_favorite()

    def _fav_seg_labels(self, count):
        prim_segs = self.primary_wled()["segments"]
        labels = []
        for i in range(count):
            name = (prim_segs[i].get("name", "") if i < len(prim_segs) else "")
            labels.append(f"{i + 1} - {name}" if name else str(i + 1))
        return labels

    def _fav_seg_index(self):
        raw = self.fav_segment.get().split(" - ", 1)[0].strip()
        try:
            return max(0, int(raw) - 1)
        except ValueError:
            return 0

    def select_favorite(self, _=None):
        key = self.selected_favorite()
        count = len(self.favorites[key]["effects"]) if key else 0
        labels = self._fav_seg_labels(count)
        self.fav_segment_combo.config(values=labels)
        if not key:
            self.fav_segment.set("")
            self.fav_effect.set("")
            return
        if self.fav_segment.get() not in labels:
            self.fav_segment.set(labels[0])
        self.show_favorite_effect()

    def show_favorite_effect(self, _=None):
        key = self.selected_favorite()
        if key:
            index = self._fav_seg_index()
            effs = self.favorites[key]["effects"]
            if index < len(effs):
                self.fav_effect.set(self.effect_label(effs[index]))

    def edit_favorite(self, _=None):
        key = self.selected_favorite()
        if key:
            index = self._fav_seg_index()
            self.favorites[key]["effects"][index] = self.effect_value(
                self.fav_effect.get())
            self.favorites_changed(key)

    def add_favorite(self):
        now = self.current
        if not (self.proc and now and now.get("song") and now["effects"]):
            self.notify(self.tr("status_fav_no_song"))
            return
        key = now["song"]
        old = self.favorites.get(key, {})
        own = {**old.get("own", {}),
               **{name: data["effects"]
                  for name, data in now.get("own", {}).items()}}
        prim_id = self.primary_wled()["id"]
        for wid, wdata in (now.get("wleds") or {}).items():
            if wid != prim_id and wdata.get("mode") == "custom":
                own[f"wled:{wid}"] = list(wdata.get("effects") or [])
        self.favorites[key] = {"title": now["title"],
                               "effects": list(now["effects"]), "own": own}
        self.favorites_changed(key)
        self.notify(self.tr("status_fav_saved", title=now["title"]))

    def delete_favorite(self):
        key = self.selected_favorite()
        if not key or not self.confirm(
                self.tr("fav_confirm_delete",
                        title=self.favorites[key]["title"])):
            return
        del self.favorites[key]
        self.favorites_changed()

    def favorites_changed(self, select=None):
        try:
            with open(FAVORITES + ".tmp", "w", encoding="utf-8") as f:
                json.dump(self.favorites, f, ensure_ascii=False)
            os.replace(FAVORITES + ".tmp", FAVORITES)
        except OSError as e:
            messagebox.showerror(self.tr("tab_favorites"),
                                 self.tr("fav_save_error", err=e))
        self.show_favorites(select)
        self.send("favorites")

    # ---------------------------------------------------------- varios
    def notify(self, text):
        self.notice = (text, time.monotonic() + 4.5)
        self.status_notice.set(text)
        self.update_header_summary()

    def set_media(self):
        self.send(f"media {int(self.media.get())}")
        self.save()

    def sleep_minutes(self):
        try:
            return max(0.0, min(120.0,
                                float(self.sleep.get().replace(",", "."))))
        except ValueError:
            return 5.0

    def set_sleep(self, _=None):
        self.send(f"sleep {self.sleep_minutes()}")
        self.save()

    def set_fade(self, _=None):
        self.update_labels()
        self.send(f"fade {self.fade_value()}")

    def fade_value(self):
        return round(self.fade.get(), 1)

    def set_autostart(self):
        on = self.autostart.get()
        self.autostart_check.config(state="disabled")

        def work():
            try:
                acceso_directo.set_autostart(on)
                error = ""
            except Exception as e:
                error = str(e) or type(e).__name__
            self.events.put(("autostart", (on, error)))
        threading.Thread(target=work, daemon=True).start()

    def autostart_done(self, on, error):
        self.autostart_check.config(state="normal")
        if error:
            self.autostart.set(not on)
            _log.write(f"Inicio automático: {error}\n")
            _log.flush()
            messagebox.showerror(
                self.tr("chk_autostart"),
                self.tr("dlg_autostart_err", err=error[-500:], log=LOG))
        self.save()

    def boot(self):
        if self.boot_tray.get():
            self.minimize()
        if self.boot_lights.get() and not self.proc:
            self.toggle()

    # ---------------------------------------------------------- atajos
    def start_hotkeys(self):
        if self.hotkeys:
            self.hotkeys.close()
            self.hotkeys = None
        self.hotkey_text.set("")
        if not self.hotkeys_on.get():
            return
        if sys.platform != "win32":
            self.hotkey_text.set(self.tr("hotkey_win_only"))
            return
        try:
            self.hotkeys = atajos.Hotkeys(
                {a: v.get() for a, v in self.hotkey_vars.items()},
                lambda action: self.events.put(("hotkey", action)),
                lambda failed: self.events.put(("hotkey_problem", failed)))
        except ValueError as e:
            self.hotkey_text.set(str(e))
            return
        self.hotkeys.start()
        self.hotkey_text.set(self.tr("hotkey_active"))

    def apply_hotkeys(self, _=None):
        self.start_hotkeys()
        self.save()

    def hotkey(self, action):
        if action == "encender":
            self.toggle()
        elif action == "efecto":
            self.send("next")
        elif action == "favorito":
            self.add_favorite()
        elif action == "perfil" and self.profiles:
            names = sorted(self.profiles)
            current = (names.index(self.active) if self.active in names
                       else -1)
            self.load_profile(names[(current + 1) % len(names)])

    # ---------------------------------------------------------- segmentos
    def seg_display_name(self, s, index):
        custom = (s.get("name") or "").strip()
        return custom if custom else self.tr("seg_name_placeholder", i=index + 1)

    def on_canvas_resize(self, event):
        new_w = max(240, int(event.width))
        if abs(new_w - self.canvas_w) >= 2:
            self.canvas_w = new_w
            if hasattr(self, "canvas_hint_lbl"):
                self.canvas_hint_lbl.configure(wraplength=new_w)
            self._canvas_sig = None
            self.draw()

    def x(self, led):
        return led * self.canvas_w / max(self.n, 1)

    def led_at(self, x):
        return max(1, min(self.n, int(x * self.n / max(self.canvas_w, 1)) + 1))

    def hit(self, event):
        if self.is_mirror_target():
            return None
        if not 58 + VU <= event.y <= 134 + VU:
            return None
        edges = []
        for i, s in enumerate(self.segments):
            for side, pos in (("a", self.x(s["a"] - 1)), ("b", self.x(s["b"]))):
                if abs(event.x - pos) <= 7:
                    wrong = (event.x < pos) if side == "a" else (event.x > pos)
                    edges.append((wrong, abs(event.x - pos), i, side))
        if edges:
            _, _, i, side = min(edges)
            return i, side
        for i, s in enumerate(self.segments):
            if self.x(s["a"] - 1) <= event.x < self.x(s["b"]):
                return i, "move"
        return None

    def hover(self, event):
        found = self.hit(event)
        cursor = "" if not found else (
            "fleur" if found[1] == "move" else "sb_h_double_arrow")
        self.canvas.config(cursor=cursor)

    def press(self, event):
        if self.is_mirror_target():
            return
        self.canvas.focus_set()
        found = self.hit(event)
        led = self.led_at(event.x)
        if found:
            self.selected, mode = found
        elif 58 + VU <= event.y <= 134 + VU:
            self.segments.append(segment(led, led))
            self.selected, mode = len(self.segments) - 1, "new"
        else:                   # clic fuera de los segmentos: cerrar
            self.close_segment_box()
            return
        self.open_segment_box()
        s = self.segments[self.selected]
        self.drag = (mode, led, s["a"], s["b"])
        self.show_selected()
        self.draw()

    def double_click_segment(self, event):
        if self.is_mirror_target():
            return
        found = self.hit(event)
        if not found:
            return
        idx = found[0]
        self.selected = idx
        self.prompt_rename_segment(idx)

    def prompt_rename_segment(self, idx):
        s = self.segments[idx]
        current = s.get("name", "")
        new = simpledialog.askstring(
            self.tr("dlg_rename_segment"),
            self.tr("dlg_rename_segment_prompt"),
            initialvalue=current, parent=self.root)
        if new is None:
            return
        new = new.strip()
        if new:
            s["name"] = new
        else:
            s.pop("name", None)
        self.changed()

    def motion(self, event):
        if not self.drag:
            return
        mode, start, a, b = self.drag
        s = self.segments[self.selected]
        led = self.led_at(event.x)
        low, high = limits(self.segments, self.selected, self.n)
        if mode == "a":
            s["a"] = max(low, min(led, s["b"]))
        elif mode == "b":
            s["b"] = min(high, max(led, s["a"]))
        elif mode == "new":
            s["a"] = max(low, min(led, start))
            s["b"] = min(high, max(led, start))
        else:
            shift = max(low - s["a"], min(a + led - start - s["a"],
                                          high - s["b"]))
            s["a"] += shift
            s["b"] += shift
        self.show_selected()
        self.draw()

    def release(self, _):
        if self.drag:
            self.drag = None
            self.changed()

    def changed(self):
        self.selected = max(0, min(self.selected, len(self.segments) - 1))
        self.effects = []
        self.show_selected()
        self.draw()
        self.save()
        prim = self.primary_wled()
        self.send("segments " + json.dumps(prim["segments"]))
        self.send("wled_layouts " + json.dumps(self.wled_secondary_layouts()))
        self.send("layouts " + json.dumps(self.own))
        self.show_favorites()

    def show_selected(self):
        mirror = self.is_mirror_target()
        self.selected = max(0, min(self.selected, len(self.segments) - 1))
        s = self.segments[self.selected]
        self.sel_name.set(s.get("name", ""))
        self.sel_source.set(self.source_label(s["source"]))
        self.sel_effect.set(self.effect_label(s["effect"]))
        self.sel_a.set(str(s["a"]))
        self.sel_b.set(str(s["b"]))
        self.sel_count_text.set(
            self.tr("seg_count", count=s["b"] - s["a"] + 1))
        self.sel_reverse.set(s["reverse"])
        self.sel_enabled.set(s.get("enabled", True))
        if hasattr(self, "name_entry"):
            state = "disabled" if mirror else "normal"
            self.name_entry.config(state=state)
        self.update_seg_summary()

    def update_seg_summary(self):
        if self.drag:
            s = self.segments[self.selected]
            self.seg_summary_text.set(self.tr(
                "canvas_drag_info",
                name=self.seg_display_name(s, self.selected),
                a=s["a"], b=s["b"], count=s["b"] - s["a"] + 1))
            return
        assigned = sum(s["b"] - s["a"] + 1 for s in self.segments)
        unassigned = max(0, self.n - assigned)
        self.seg_summary_text.set(self.tr(
            "canvas_summary", total=self.n, assigned=assigned,
            unassigned=unassigned, count=len(self.segments)))

    def edit_seg_name(self, _=None):
        if self.is_mirror_target():
            return
        s = self.segments[self.selected]
        new = self.sel_name.get().strip()
        old = s.get("name", "")
        if new == old:
            return
        if new:
            s["name"] = new
        else:
            s.pop("name", None)
        self.changed()

    def edit_selected(self, _=None):
        if self.is_mirror_target():
            return
        s = self.segments[self.selected]
        s["source"] = self.source_key_from_label(self.sel_source.get())
        s["effect"] = self.effect_value(self.sel_effect.get())
        s["reverse"] = bool(self.sel_reverse.get())
        if self.sel_enabled.get():
            s.pop("enabled", None)
        else:
            s["enabled"] = False
        self.changed()

    def edit_range(self, _=None):
        if self.is_mirror_target():
            return
        s = self.segments[self.selected]
        try:
            a, b = int(self.sel_a.get()), int(self.sel_b.get())
        except ValueError:
            self.show_selected()
            return
        if (a, b) != (s["a"], s["b"]):
            set_range(self.segments, self.selected, a, b, self.n)
            self.changed()

    def confirm(self, text):
        return messagebox.askyesno(self.tr("dlg_confirm"), text, default="no",
                                   icon="warning", parent=self.root)

    def replace_segments(self, new):
        if self.is_mirror_target():
            return
        if new == self.segments or (
                not is_preset(self.segments, self.n) and not self.confirm(
                    self.tr("dlg_replace_segments"))):
            return
        self.segments, self.selected = new, 0
        self.changed()

    def choose_split(self, event):
        count = self.split_options[self.split_var.get()]
        self.split_var.set(self.tr("divide_into"))
        event.widget.selection_clear()
        if count:
            self.divide(count)
        else:
            self.by_sound()

    def divide(self, count):
        self.replace_segments(split_even(self.n, count))

    def by_sound(self):
        sounds = ["bajos", "kicks", "agudos"]
        segments = split_even(self.n, len(sounds))
        for s, source in zip(segments, sounds):
            s["source"] = source
        self.replace_segments(segments)

    def split(self):
        if self.is_mirror_target():
            return
        self.selected = split_segment(self.segments, self.selected)
        self.changed()

    def delete(self):
        if self.is_mirror_target():
            return
        s = self.segments[self.selected]
        if self.segments == [segment(1, self.n)] or not self.confirm(
                self.tr("dlg_delete_segment",
                        name=self.seg_display_name(s, self.selected))):
            return
        if len(self.segments) > 1:
            del self.segments[self.selected]
        else:
            self.segments = [segment(1, self.n)]
        self.selected = 0
        self.changed()

    def _segment_text(self, i, s, room):
        arrow = "\u2190" if s["reverse"] else "\u2192"
        enabled = s.get("enabled", True)
        if not enabled:
            effect = self.tr("canvas_off")
        elif i < len(self.effects):
            effect = nombres.effect(self.lang, self.effects[i])
        elif s["effect"].startswith("group:"):
            effect = self.group_text(s["effect"][6:])
        else:
            effect = ("auto" if s["effect"] == "auto"
                      else nombres.effect(self.lang, s["effect"]))
        custom = (s.get("name") or "").strip()
        title_line = f"{custom} {arrow}" if custom else f"{i + 1} {arrow}"
        src_short = self.source_label(s["source"]).split()[0]
        range_line = f"{s['a']}–{s['b']} ({s['b'] - s['a'] + 1})"
        lines = [title_line, src_short, effect, range_line]
        return "\n".join(t[:room] for t in lines)

    def draw(self):
        c, canvas = THEMES[self.theme], self.canvas
        n = max(1, self.n)
        cw = max(240, self.canvas_w)
        mirror = self.is_mirror_target()
        segs_sig = tuple(
            (s["a"], s["b"], s["source"], s["effect"], bool(s["reverse"]),
             bool(s.get("enabled", True)), s.get("name", ""))
            for s in self.segments
        )
        sig = (n, cw, self.theme, self.lang, mirror, self.selected, segs_sig)

        if sig != self._canvas_sig:
            self._canvas_sig = sig
            canvas.delete("all")
            self._led_items = []
            self._led_colors_cache = []
            self._seg_fx_items = []
            self._seg_fx_cache = []
            self._var_lines = []
            empty_col = c["empty"]

            # 1. Vista en vivo de TODOS los LEDs (creados una sola vez por layout)
            if n <= cw // 2:
                cell_w = cw / n
                gap = 1 if cell_w >= 4 else 0
                for i in range(n):
                    x0 = i * cell_w
                    x1 = max(x0 + 1, (i + 1) * cell_w - gap)
                    rid = canvas.create_rectangle(
                        x0, 6, x1, 34, fill=empty_col, width=0)
                    self._led_items.append((rid, i))
                    self._led_colors_cache.append(empty_col)
            else:
                cols = cw
                for px in range(cols):
                    idx = px * n // cols
                    rid = canvas.create_rectangle(
                        px, 6, px + 1, 34, fill=empty_col, width=0)
                    self._led_items.append((rid, idx))
                    self._led_colors_cache.append(empty_col)

            # 2. Regla numérica exacta (siempre marca 1 .. ticks .. N)
            ruler = 39 + VU
            canvas.create_line(0, ruler, cw, ruler, fill=c["border"])
            step = compute_ruler_step(n)
            ticks = [1]
            k = step
            while k < n:
                if k > 1:
                    ticks.append(k)
                k += step
            if n > 1:
                ticks.append(n)
            last_tx = -40
            for led in ticks:
                tx = (led - 0.5) * cw / n
                tx_clamped = max(10, min(cw - 14, tx))
                canvas.create_line(tx, ruler - 3, tx, ruler + 3,
                                   fill=c["muted"])
                if tx_clamped - last_tx >= 28 or led == n:
                    canvas.create_text(tx_clamped, ruler + 10, text=str(led),
                                       fill=c["muted"], font=("Segoe UI", 7))
                    last_tx = tx_clamped

            # 3. Pista de segmentos
            top, bottom = 58 + VU, 134 + VU
            canvas.create_rectangle(0, top, cw, bottom, fill=c["empty"],
                                    width=0)
            if mirror:
                canvas.create_rectangle(1, top, cw - 1, bottom, fill=c["card2"],
                                        outline=c["accent"], width=1)
                canvas.create_text(
                    cw / 2, 96 + VU, fill=c["fg"], width=cw - 40, justify="center",
                    font=("Segoe UI", 9),
                    text=self.tr("canvas_mirror_banner", count=n))
            else:
                for i, s in enumerate(self.segments):
                    x1, x2 = self.x(s["a"] - 1) + 1, self.x(s["b"]) - 1
                    x2 = max(x2, x1 + 2)
                    chosen = i == self.selected
                    enabled = s.get("enabled", True)
                    canvas.create_rectangle(
                        x1, top, x2, bottom,
                        fill=SOURCE_COLORS[s["source"]] if enabled else "#666b75",
                        outline=c["fg"], width=3 if chosen else 0)
                    # línea amarilla: este segmento tiene una variación
                    line = canvas.create_line(
                        x1, bottom + 5, x2, bottom + 5, width=2,
                        fill=VAR_LINE[self.theme], state="hidden")
                    self._var_lines.append((line, i))
                    room = int((x2 - x1) / 6.5)
                    if room >= 4:
                        txt = self._segment_text(i, s, room)
                        tid = canvas.create_text(
                            (x1 + x2) / 2, 96 + VU, fill="#ffffff", justify="center",
                            font=("Segoe UI", 8, "bold"), text=txt)
                        self._seg_fx_items.append((tid, i, s, room))
                        self._seg_fx_cache.append(txt)

        # Actualización incremental de colores de LEDs (sin recrear objetos)
        colors = self.colors
        has_colors = bool(colors) and len(colors) == n * 3
        empty_col = c["empty"]
        itemconfig = canvas.itemconfigure
        led_cache = self._led_colors_cache
        for pos_i, (rid, led_idx) in enumerate(self._led_items):
            if has_colors:
                off = led_idx * 3
                new_col = f"#{colors[off]:02x}{colors[off + 1]:02x}{colors[off + 2]:02x}"
            else:
                new_col = empty_col
            if new_col != led_cache[pos_i]:
                led_cache[pos_i] = new_col
                itemconfig(rid, fill=new_col)

        # Actualizar texto de segmentos solo si cambió el efecto activo
        if not mirror:
            for line, i in self._var_lines:
                canvas.itemconfigure(
                    line, state="normal" if i in self.var_segments
                    else "hidden")
            fx_cache = self._seg_fx_cache
            for pos_i, (tid, i, s, room) in enumerate(self._seg_fx_items):
                txt = self._segment_text(i, s, room)
                if txt != fx_cache[pos_i]:
                    fx_cache[pos_i] = txt
                    itemconfig(tid, text=txt)

        if not has_colors or self.drag or not self._seg_fx_items:
            self.update_seg_summary()

    # ---------------------------------------------------------- control proceso
    def set_engine_visible(self, visible):
        """Con la ventana escondida el motor avisa mucho menos seguido."""
        running = self.proc is not None and self.proc.poll() is None
        state = (self.proc.pid if running else None, visible)
        if running and state != self.engine_visible:
            self.send(f"visible {int(visible)}")
        self.engine_visible = state

    def send(self, command):
        if self.proc and self.proc.poll() is None:
            try:
                self.proc.stdin.write(command + "\n")
                self.proc.stdin.flush()
            except OSError:
                pass

    def toggle(self):
        if self.proc:
            self.stopping = True
            self.send("stop")
            self.button.config(text=self.tr("status_stopping"),
                               state="disabled")
            self.root.after(1500, self.kill, self.proc)
            return
        try:
            delay = int(self.delay.get() or 0)
            if not 0 <= delay <= 2000:
                raise ValueError(self.tr("dlg_invalid_leds_delay"))
            for d in self.wled_devices:
                if not 1 <= d["leds"] <= 2000:
                    raise ValueError(self.tr("dlg_invalid_leds_delay"))
                luces.parse_segments(json.dumps(d["segments"]), d["leds"])
        except ValueError as e:
            messagebox.showerror(self.tr("dlg_check_data"), str(e))
            return
        self.save()

        prim = self.primary_wled()
        cmd = rutas.motor(
            console_python(), "--gui",
            f"--leds={prim['leds']}",
            f"--delay-ms={delay}",
            f"--brillo={self.brightness.get() / 100}",
            f"--wled-devices={json.dumps(self.wled_devices)}",
            f"--segmentos={json.dumps(prim['segments'])}",
            f"--grupos={json.dumps(self.groups)}",
            f"--openrgb-propios={json.dumps(self.own)}",
            f"--spotify-id={self.spotify.get().strip()}",
            f"--ganancia={self.gain.get() / 100}",
            f"--fundido={self.fade_value()}",
            f"--apagar-tras={self.sleep_minutes()}",
            f"--favoritos={FAVORITES}",
            f"--en-pausa={self.pause_key}",
            f"--paleta={self.palette_text()}",
            f"--velocidad={self.speed.get() / 100}",
            f"--suavizado={self.smooth.get() / 100}",
            f"--vol-apagado={self.vol_off.get()}",
            f"--vol-minimo={self.vol_min.get() / 100}",
            f"--vel-lenta={self.speed_slow.get() / 100}",
            f"--vel-rapida={self.speed_fast.get() / 100}",
            f"--var-sens={self.variation_values()[0]}",
            f"--var-max={self.variation_values()[1]}",
            "--var-efectos=" + ",".join(self.var_pool),
        )
        if self.variations.get():
            cmd.append("--variaciones")
        if self.dev_mode:
            cmd.append("--dev")
        if not self.media.get():
            cmd.append("--sin-windows")
        if self.use_openrgb.get():
            address = (self.openrgb_address.get().strip()
                       or salida_openrgb.DEFAULT_ADDRESS)
            cmd += [f"--openrgb={address}",
                    f"--openrgb-modo={self.openrgb_mode_key}",
                    f"--openrgb-excluir={json.dumps(self.openrgb_excluded)}"]
        if self.speed_rhythm.get():
            cmd.append("--vel-ritmo")
        if self.volume_bright.get():
            cmd.append("--brillo-por-volumen")
        if not self.use_spotify.get():
            cmd.append("--sin-spotify")
        if self.device.get() and self.device.get() != self.auto_audio_label:
            cmd.append(f"--dispositivo={self.device.get()}")
        if self.demo.get():
            cmd.append("--demo")

        self.proc_openrgb = bool(self.use_openrgb.get())
        self.beats_seen = 0
        _log.write("\n--- Start ---\n")
        _log.flush()
        self.log_start = _log.tell()
        self.latest = None
        self.stopping = False
        try:
            self.proc = subprocess.Popen(
                cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=_log, encoding="utf-8", errors="replace",
                env={**os.environ, "PYTHONIOENCODING": "utf-8"},
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError as e:
            messagebox.showerror(self.tr("dlg_error"), str(e))
            return
        threading.Thread(target=self.read, args=(self.proc,),
                         daemon=True).start()
        self.button.config(text=self.tr("btn_stop"))
        self.update_running_badge()
        self.update_tray()
        self.notify(self.tr("status_starting"))
        for w in self.inputs + [self.audio_combo]:
            w.config(state="disabled")

    def read(self, proc):
        for line in proc.stdout:
            try:
                data = json.loads(line)
                if "cover" in data:
                    self.cover_data = data["cover"]
                self.latest = data
            except ValueError:
                pass

    def show_cover(self, text):
        self.cover_image = picture = None
        self.cover_last_b64 = text or ""
        if text:
            try:
                from PIL import Image, ImageTk
                image = Image.open(io.BytesIO(base64.b64decode(text)))
                image.thumbnail((56, 56))
                self.cover_image = ImageTk.PhotoImage(image)
                picture = image.convert("RGB")
            except Exception as e:
                _log.write(f"Portada: {e}\n")
        self.header.set_image(self.cover_image, picture)

    def kill(self, proc):
        if proc.poll() is None:
            proc.kill()

    def update_header_summary(self, f=None):
        """Actualiza la tarjeta de Reproducción Actual con info limpia."""
        f = f if f is not None else self.current
        self.tint_card()
        self.header.set_link(self.tr("genre_edit")
                             if self.proc and f and f.get("song") else "")
        if not self.proc or not f:
            self.header.set_text(
                self.tr("status_no_song_playing"),
                self.notice[0] if time.monotonic() < self.notice[1]
                else self.tr("status_idle_hint"))
            active_w = sum(1 for d in self.wled_devices
                           if d["enabled"] and d["host"])
            if active_w:
                w_txt = self.tr("status_conn_wled", count=active_w)
            else:
                w_txt = self.tr("status_conn_wled_preview")
            self.conn_text.set(w_txt)
            return

        title = f.get("title") or self.tr("status_no_song_playing")
        meta = []
        if f.get("title"):
            # llega como "Artista - Canción"
            artist, found, track = title.partition(" - ")
            if found:
                title = track
                meta.append(artist if len(artist) <= 40
                            else artist[:39].rstrip(" ,") + "…")
            meta.append(f.get("genre") or self.tr("status_no_genre"))
        self.header.set_text(title, "  ·  ".join(meta))

        conns = []
        active_w = sum(1 for d in self.wled_devices
                       if d["enabled"] and d["host"])
        conns.append(self.tr("status_conn_wled", count=active_w)
                     if active_w else self.tr("status_conn_wled_preview"))
        conns.append(f"{f['bpm']:.0f} BPM")
        if f.get("spotify"):
            sp = idiomas.translate_backend_status(self.lang, f["spotify"])
            conns.append(f"Spotify: {sp}")
        if f.get("openrgb"):
            og = idiomas.translate_backend_status(self.lang, f["openrgb"])
            conns.append(f"OpenRGB: {og}")
        if f.get("colors"):
            conns.append(self.tr("status_palette", current=f["colors"] + 1,
                                 total=efectos.COLOR_VARIANTS))
        if f.get("resting"):
            conns.append(self.tr("status_resting"))
        elif f.get("asleep"):
            conns.append(self.tr("status_asleep"))
        if time.monotonic() < self.notice[1]:
            conns.insert(0, self.notice[0])
        self.conn_text.set("  |  ".join(conns))

    def lights_tab_open(self):
        try:
            return self.notebook.index("current") not in (1, 2, 3, 4)
        except tk.TclError:
            return True

    def refresh(self):
        if not self.handle_events():
            return
        if self.new_version != self.shown_version:
            self.shown_version = self.new_version
            self.info_button.config(text=self.info_label())
        try:
            visible = self.root.state() not in ("withdrawn", "iconic")
        except tk.TclError:
            visible = True
        self.set_engine_visible(visible)
        if self.proc and self.proc.poll() is None:
            f, self.latest = self.latest, None
            if f and f.get("song") != self.header_song:
                # antes de poner la portada, para que la anterior salga primero
                if visible and self.header_song is not None:
                    self.header.slide()
                self.header_song = f.get("song")
                self.song_genre.set(
                    self.genre_data["songs"].get(self.header_song, ""))
            if self.cover_data is not None:
                text, self.cover_data = self.cover_data, None
                self.show_cover(text)
            if f:
                self.current = f
                if self.target_kind == "openrgb":
                    shown = (f.get("own") or {}).get(self.target_id)
                else:
                    shown = (f.get("wleds") or {}).get(self.target_id) or f
                self.colors = (bytes.fromhex(shown["rgb"])
                               if shown and "rgb" in shown else None)
                self.effects = shown.get("effects", []) if shown else []
                self.show_variation(f.get("variation"))
                if self.led_view == "off":
                    self.colors = None
                if visible:
                    now = time.monotonic()
                    wait = {"smooth": 0.0, "eco": 0.12, "off": 0.25}
                    if (self.lights_tab_open()
                            and now - self.last_draw >= wait[self.led_view]):
                        self.last_draw = now
                        self.draw()
                        self.update_meter(f)
                    self.update_header_summary(f)
                if "dev" in f:
                    self.dev_last = f["dev"]
                    self.append_dev_events(f["dev"].get("events"))
                    if visible and self.dev_mode:
                        self.render_dev_panel(self.dev_last)
        elif self.proc:
            self.finished()
        elif time.monotonic() >= self.notice[1] and self.status_notice.get():
            self.status_notice.set("")
            if visible:
                self.update_header_summary(None)
        delay = 33 if (self.proc and visible) else 150
        self.root.after(delay, self.refresh)

    def finished(self):
        code, self.proc = self.proc.returncode, None
        self.current = None
        self.header_song = None
        self.dev_last = None
        self.cover_data = None
        self.show_cover("")
        self.button.config(text=self.tr("btn_start"), state="normal")
        self.update_running_badge()
        for w in self.inputs:
            w.config(state="normal")
        self.audio_combo.config(state="readonly")
        self.devices_button.config(state="normal")
        self.colors, self.effects = None, []
        self.show_variation(None)
        self.draw()
        self.update_meter(None)
        self.render_dev_panel(None)
        self.update_header_summary(None)
        self.update_tray()
        if code == 0 or self.stopping:
            return
        with open(LOG, encoding="utf-8", errors="replace") as f:
            f.seek(self.log_start)
            detail = f.read()[-1200:]
        self.notify(self.tr("status_error_code", code=code, log=LOG))
        self.show_window()
        messagebox.showerror(
            self.tr("dlg_audio_failed"),
            self.tr("dlg_audio_failed_msg", code=code, detail=detail, log=LOG))

    def close(self):
        self.save()
        if self.proc:
            self.send("stop")
            try:
                self.proc.wait(timeout=1.5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        if self.hotkeys:
            self.hotkeys.close()
        if self.tray:
            self.tray.stop()
        self.root.destroy()


if __name__ == "__main__":
    try:
        set_app_id()
        root = tk.Tk()
        root.report_callback_exception = report
        app = App(root)
        if "--inicio" in sys.argv:
            root.after(500, app.boot)
        root.mainloop()
    except Exception:
        report(*sys.exc_info())
    else:
        _log.flush()
        os._exit(0)
