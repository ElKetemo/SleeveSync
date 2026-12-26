"""Variaciones suaves que se superponen a los efectos cuando sube el ritmo."""
import colorsys
import math
import zlib
from collections import deque

import numpy as np

KINDS = ("wave", "sparks", "pulse", "mirror", "color")
pool = list(KINDS)     # lo que puede salir; se elige en la ventana
RARE = 0.08     # probabilidad de usar colores fuera de la paleta


def rare_colors(rng):
    """Casi siempre None; a veces tres colores vivos al azar."""
    if rng.random() >= RARE:
        return None
    hue = rng.random()
    return np.array([colorsys.hsv_to_rgb((hue + i / 3) % 1, 1, 1)
                     for i in range(3)])


class Intensity:
    """Compara los últimos 2 s con lo que viene sonando en la canción."""
    FADE_IN, FADE_OUT, COOLDOWN = 1.5, 2.5, 6.0

    def __init__(self, fps):
        self.fps = fps
        self.rng = np.random.default_rng()
        self.reset()

    def reset(self):
        self.recent = deque(maxlen=int(self.fps * 2))
        self.history = deque(maxlen=int(self.fps * 30))
        self.frame = self.high = self.low = self.start = self.ready = 0
        self.active, self.level, self.count = False, 0.0, 0
        self.accent = None

    def trigger(self):
        if not self.active:
            self.active, self.start, self.low = True, self.frame, 0
            self.count += 1
            self.accent = rare_colors(self.rng)

    def process(self, energy, onset, silent, sensitivity=0.5, max_time=15.0):
        """Un cuadro de audio. Devuelve la mezcla actual, de 0 a 1."""
        self.frame += 1
        fps, ratio = self.fps, 0.0
        if not silent:
            self.recent.append((energy, onset))
            self.history.append((energy, onset))
            if len(self.history) > fps * 8:      # primero conocer la canción
                now = np.mean(self.recent, axis=0)
                usual = np.mean(self.history, axis=0)
                # mitad volumen, mitad cantidad de golpes (ritmo)
                ratio = float(np.mean(now / np.maximum(usual, 1e-9)))
        enter = 1.30 - 0.22 * sensitivity
        if not self.active:
            self.high = self.high + 1 if ratio > enter else 0
            if self.high >= fps * 0.7 and self.frame >= self.ready:
                self.trigger()
        else:
            self.low = self.low + 1 if ratio < 1.02 else 0
            elapsed = (self.frame - self.start) / fps
            # volvió el ritmo normal, o se cumplió el tiempo máximo
            if silent or elapsed >= max_time or (elapsed >= 3
                                                 and self.low >= fps * 1.5):
                self.active, self.high = False, 0
                self.ready = self.frame + int(self.COOLDOWN * fps)
        step = 1 / (fps * (self.FADE_IN if self.active else self.FADE_OUT))
        self.level = min(1.0, max(0.0, self.level
                                  + (step if self.active else -step)))
        return self.level


class Overlay:
    """La variación de una salida. Cada canción tiene sus tipos y sentido."""

    def __init__(self):
        self.new_song("")

    def new_song(self, key):
        rng = np.random.default_rng(zlib.crc32(f"{key}|var".encode()))
        self.kinds = [str(k) for k in rng.permutation(pool or KINDS)[:3]]
        self.direction = int(rng.choice((-1, 1)))
        self.waves = float(rng.uniform(1.0, 3.0))
        self.rng = rng
        self.time = self.beat = 0.0
        self.beats = 0
        self.sparks = np.zeros(0)

    def kind(self, count):
        return self.kinds[(count - 1) % len(self.kinds)]

    def apply(self, frame, level, count, palette, beat, bpm, dt, accent=None):
        """Mezcla la variación número `count` sobre el cuadro (0 a 1)."""
        n = len(frame)
        self.time += dt * (bpm or 100) / 120
        self.beat *= math.exp(-dt * 6)
        if beat:
            self.beat, self.beats = 1.0, self.beats + 1
        if level <= 0 or n == 0:
            return frame
        kind = self.kind(count)
        colors = np.asarray(palette if accent is None else accent, dtype=float)
        x = np.arange(n) / n
        if kind == "wave":
            w = np.maximum(0, np.cos(2 * math.pi * self.waves * (
                x - self.direction * self.time * 0.6)))[:, None] ** 4
            out = frame * (1 - w) + colors[1 % len(colors)] * w
        elif kind == "sparks":
            if len(self.sparks) != n:
                self.sparks = np.zeros(n)
            self.sparks *= math.exp(-dt * 7)
            if beat:
                chosen = self.rng.choice(n, max(1, n // 8), replace=False)
                self.sparks[chosen] = 1.0
            s = self.sparks[:, None]
            out = frame * (1 - s) + s
        elif kind == "pulse":
            out = np.clip(frame * (0.55 + 0.9 * self.beat), 0, 1)
        elif kind == "mirror":
            shift = int(self.direction * self.time * n * 0.25)
            out = np.maximum(frame, np.roll(frame[::-1], shift, axis=0))
        else:       # color: tiñe según el golpe, sin cambiar el dibujo
            tint = colors[self.beats % len(colors)]
            out = frame.max(axis=1, keepdims=True) * tint
        if accent is not None and kind not in ("wave", "color"):
            out = out.max(axis=1, keepdims=True) * colors[0]
        mix = level * level * (3 - 2 * level)       # entrada y salida suaves
        return frame + (out - frame) * mix
