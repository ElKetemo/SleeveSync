"""Lo que no depende de la canción: modo en pausa, paletas propias,
suavizado, medidor de nivel y parpadeo para identificar un equipo."""
import time

import numpy as np

import effects as efectos

PAUSE_MODES = ("apagar", "calido", "aurora")

# paletas fijas (4 colores, como las de las portadas)
PALETTES = {
    "calido": ("#ff3d00", "#ff7a00", "#ffb000", "#ff2d55"),
    "cyberpunk": ("#ff00c8", "#00e5ff", "#7a00ff", "#ff2a6d"),
    "hielo": ("#00b3ff", "#7fe9ff", "#e8fbff", "#2a5cff"),
}
CUSTOM_DEFAULT = ("#7c5cff", "#e0529c", "#2b8fd9", "#2fa572")


def parse_palette(text):
    """'#rrggbb,#rrggbb,...' -> matriz 4x3 de 0 a 1, o None."""
    colors = []
    for part in (text or "").split(","):
        part = part.strip().lstrip("#")
        if len(part) != 6:
            return None
        try:
            colors.append([int(part[i:i + 2], 16) / 255 for i in (0, 2, 4)])
        except ValueError:
            return None
    return np.array([colors[i % len(colors)] for i in range(4)])


def ambient_frame(mode, n, t):
    """Cuadro (n, 3) de 0 a 1 para cuando no suena nada."""
    if mode == "calido":
        return np.tile(np.array([0.55, 0.26, 0.06]), (n, 1))
    # aurora: ondas lentas de verde, turquesa y violeta
    x = np.linspace(0, 1, n, endpoint=False)
    mix = 0.5 + 0.5 * np.sin(2 * np.pi * (x * 1.3 + t * 0.04))
    violet = 0.5 + 0.5 * np.sin(2 * np.pi * (x * 0.7 - t * 0.027) + 2.0)
    level = 0.30 + 0.25 * np.sin(2 * np.pi * (x * 2.1 + t * 0.063))
    green, teal = np.array([0.05, 1.0, 0.45]), np.array([0.0, 0.55, 0.9])
    color = green * (1 - mix[:, None]) + teal * mix[:, None]
    color += (np.array([0.55, 0.15, 1.0]) - color) * (violet ** 3)[:, None]
    return color * level[:, None]


class IdleShow:
    """Un efecto cualquiera animado en las pausas, con un pulso suave inventado."""
    BEAT = 1.2              # segundos entre golpes
    BPM = 80

    def __init__(self, n, effect):
        self.n, self.effect = n, effect
        self.show = efectos.Show(n)
        self.show.new_song(f"pausa|{effect}", self.show.palette)
        self.last_beat = None

    def render(self, t, palette, bands=32):
        index = int(t / self.BEAT)
        beat, self.last_beat = index != self.last_beat, index
        decay = np.exp(-4 * (t / self.BEAT - index))
        x = np.linspace(0, 1, bands)
        self.show.palette = palette
        sound = {
            "silent": False, "beat": beat,
            "bass": float(0.25 + 0.4 * decay),
            "mid": float(0.4 + 0.15 * np.sin(t * 0.9)),
            "high": float(0.3 + 0.15 * np.sin(t * 1.7)),
            "bands": 0.2 + 0.45 * (0.5 + 0.5 * np.sin(t * 1.3 + x * 9)) ** 2,
        }
        try:
            return self.show.render(sound, self.effect, self.BPM)
        except Exception:       # un efecto que falla no debe apagar la pausa
            self.effect = "cometas"
            return self.show.render(sound, self.effect, self.BPM)


def pause_mode(text):
    """Valida el modo en pausa: fijo, o el nombre de un efecto."""
    return text if text in PAUSE_MODES or text in efectos.EFFECTS else "apagar"


class Ambient:
    """Cuánto del modo en pausa mezclar (0 = nada, 1 = todo)."""
    WAIT = 3.0              # segundos de silencio antes de entrar
    IN, OUT = 2.0, 0.4      # duración de la entrada y la salida

    def __init__(self, now=None):
        self.last_sound = self.last = time.monotonic() if now is None else now
        self.count, self.mix = 0, 0.0

    def level(self, silent, mode, now):
        step, self.last = max(0.0, now - self.last), now
        # un chasquido suelto no cuenta como música
        self.count = max(0, self.count - 1) if silent else min(20,
                                                               self.count + 1)
        if self.count >= 8:
            self.last_sound = now
        wanted = mode != "apagar" and now - self.last_sound > self.WAIT
        if wanted:
            self.mix = min(1.0, self.mix + step / self.IN)
        else:
            self.mix = max(0.0, self.mix - step / self.OUT)
        return self.mix


class Smoother:
    """Suaviza los cambios bruscos; sube más rápido de lo que baja."""

    def __init__(self):
        self.previous = {}

    def apply(self, name, frame, amount):
        old = self.previous.get(name)
        if amount > 0 and old is not None and old.shape == frame.shape:
            up, down = 1 - 0.7 * amount, 1 - 0.93 * amount
            frame = old + (frame - old) * np.where(frame > old, up, down)
        self.previous[name] = frame
        return frame


def meter(samples, gain):
    """Nivel de 0 a 1 (-50 dB a -6 dB) después de la ganancia."""
    rms = float(np.sqrt(np.mean(samples ** 2))) * gain
    return float(np.clip((20 * np.log10(rms + 1e-9) + 50) / 44, 0, 1))


def blink(n, elapsed):
    """Parpadeo blanco / verde para reconocer un equipo."""
    step = int(elapsed / 0.25)
    color = (255, 255, 255) if step % 2 == 0 else (0, 255, 60)
    return np.tile(np.array(color, np.uint8), (max(1, n), 1))
