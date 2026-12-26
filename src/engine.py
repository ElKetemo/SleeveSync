#!/usr/bin/env python3
"""Luces WLED sincronizadas en tiempo real con la música que suena en la PC.

El audio se captura de la salida del sistema (lo que oyes) o, en Windows,
de una sola aplicación (--dispositivo "App: chrome.exe"). Spotify solo se
usa, de forma opcional, para saber qué canción suena y tomar los colores de
su portada.

Ejemplos:
  python engine.py --demo --preview                  # probar sin nada conectado
  python engine.py --wled 192.168.1.50 --leds 60     # sin Spotify
  python engine.py --wled 192.168.1.50 --leds 60 --spotify-id TU_CLIENT_ID
"""
import argparse
import base64
import csv
import faulthandler
import io
import json
import os
import queue
import socket
import subprocess
import sys
import threading
import time
from collections import deque


def _fast_list_devices():
    """Lista entradas de audio sin importar numpy, efectos ni Pillow."""
    if sys.platform == "win32":
        known = ("chrome.exe", "msedge.exe", "firefox.exe", "brave.exe",
                 "opera.exe", "vivaldi.exe", "spotify.exe", "vlc.exe",
                 "aimp.exe", "foobar2000.exe", "discord.exe")
        found = {}
        try:
            from pycaw.pycaw import AudioUtilities
            for session in AudioUtilities.GetAllSessions():
                try:
                    if session.Process:
                        n = session.Process.name()
                        found.setdefault(n.lower(), n)
                except Exception:
                    pass
        except Exception as e:
            print(f"[aplicaciones] {e}", file=sys.stderr)
        try:
            r = subprocess.run(
                ["tasklist", "/fo", "csv", "/nh"], capture_output=True, timeout=8,
                encoding="oem", errors="replace",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            for row in csv.reader(r.stdout.splitlines()):
                if row and row[0].lower() in known:
                    found.setdefault(row[0].lower(), row[0])
        except Exception as e:
            print(f"[aplicaciones] {e}", file=sys.stderr)
        for name in sorted(found.values(), key=str.lower):
            print("App: " + name)
        try:
            import pyaudiowpatch
        except ImportError:
            raise SystemExit("Falta PyAudioWPatch. Instálalo con:\n"
                             "py -m pip install PyAudioWPatch")
        with pyaudiowpatch.PyAudio() as p:
            api = p.get_host_api_info_by_type(pyaudiowpatch.paWASAPI)
            for i in range(p.get_device_count()):
                d = p.get_device_info_by_index(i)
                if d["hostApi"] == api["index"] and d["maxInputChannels"] > 0:
                    print(d["name"])
    else:
        import soundcard as sc
        for m in sc.all_microphones(include_loopback=True):
            print(m.name)


if __name__ == "__main__" and sys.argv[1:] == ["--listar"]:
    _fast_list_devices()
    raise SystemExit(0)

import numpy as np

import ambient as ambiente
import variations
import pace
import effects as efectos
import media_info as medios
import openrgb_output as salida_openrgb
from media_info import norm
from transition import Transition
from effects import (COLOR_VARIANTS, Director, genre_category,
                     palette_from_cover, palette_variant, parse_segments)

RATE = 44100
HOP = 1024              # ~23 ms -> ~43 cuadros por segundo
WINDOW = 2048
FPS = RATE / HOP
APP_PREFIX = "App: "    # fuente = una aplicación concreta (solo Windows)


# ---------------------------------------------------------------- WLED
def parse_wled_endpoint(text, default_port=21324):
    """'192.168.1.50' o 'wled.local:21324' -> (host, port)."""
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


def normalize_wled_devices(cfg):
    """Construye una lista uniforme de dispositivos WLED desde la config/CLI."""
    devices = []
    raw_json = getattr(cfg, "wled_devices", "") or ""
    if raw_json:
        try:
            parsed = json.loads(raw_json)
            if isinstance(parsed, list):
                for i, d in enumerate(parsed):
                    if not isinstance(d, dict):
                        continue
                    host, port = parse_wled_endpoint(
                        d.get("host", ""), int(d.get("port") or 21324))
                    leds = max(1, min(2000, int(d.get("leds") or cfg.leds or 60)))
                    did = str(d.get("id") or f"wled_{i + 1}")
                    name = str(d.get("name") or f"WLED {i + 1}")
                    enabled = bool(d.get("enabled", True))
                    mode = d.get("mode", "custom" if i == 0 else "mirror")
                    if mode not in ("custom", "mirror"):
                        mode = "custom" if i == 0 else "mirror"
                    segs = d.get("segments")
                    devices.append({
                        "id": did, "name": name, "host": host, "port": port,
                        "leds": leds, "enabled": enabled, "mode": mode,
                        "segments": segs if isinstance(segs, list) else None,
                    })
        except (ValueError, TypeError) as e:
            print(f"[WLED] configuración no válida: {e}", file=sys.stderr)
    if not devices and cfg.wled:
        parts = [p.strip() for p in str(cfg.wled).split(",") if p.strip()]
        for i, part in enumerate(parts):
            host, port = parse_wled_endpoint(part)
            devices.append({
                "id": f"wled_{i + 1}",
                "name": f"WLED {i + 1}",
                "host": host,
                "port": port,
                "leds": max(1, min(2000, int(cfg.leds or 60))),
                "enabled": True,
                "mode": "custom" if i == 0 else "mirror",
                "segments": None,
            })
    if not devices:
        devices.append({
            "id": "wled_1",
            "name": "WLED 1",
            "host": "",
            "port": 21324,
            "leds": max(1, min(2000, int(cfg.leds or 60))),
            "enabled": True,
            "mode": "custom",
            "segments": None,
        })
    # El primer dispositivo siempre actúa como controlador principal
    devices[0]["mode"] = "custom"
    return devices


def scale_rgb(rgb, target_len):
    """Redimensiona un cuadro RGB (N, 3) a target_len LEDs."""
    if len(rgb) == target_len:
        return rgb
    where = np.arange(target_len) * len(rgb) // max(target_len, 1)
    return rgb[where]


class Wled:
    """Protocolo UDP realtime DNRGB (puerto por defecto 21324)."""
    MAX_PER_PACKET = 489

    def __init__(self, host, port=21324, name="", device_id=""):
        host, parsed_port = parse_wled_endpoint(host, int(port or 21324))
        self.host = host
        self.port = parsed_port
        self.name = name or host
        self.device_id = device_id
        self.addr = (self.host, self.port)
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.packets = 0
        self.bytes_sent = 0
        self.errors = 0
        self.last_error = ""
        self.last_send_ms = 0.0
        self._last_log = 0.0
        self._pkt_buf = bytearray(4 + self.MAX_PER_PACKET * 3)
        self._pkt_buf[0] = 4   # DNRGB
        self._pkt_buf[1] = 2   # segundos sin datos antes de volver a WLED normal

    def send(self, rgb):
        if not self.host:
            return
        t0 = time.perf_counter()
        sent_ok = True
        buf = self._pkt_buf
        total = len(rgb)
        for start in range(0, total, self.MAX_PER_PACKET):
            chunk = rgb[start:start + self.MAX_PER_PACKET]
            raw = chunk.tobytes()
            n_bytes = len(raw)
            buf[2] = start >> 8
            buf[3] = start & 0xFF
            pkt_len = 4 + n_bytes
            buf[4:pkt_len] = raw
            try:
                self.sock.sendto(memoryview(buf)[:pkt_len], self.addr)
                self.packets += 1
                self.bytes_sent += pkt_len
            except OSError as e:
                sent_ok = False
                self.errors += 1
                self.last_error = str(e)[:120]
                now = time.monotonic()
                if now - self._last_log > 5.0:
                    self._last_log = now
                    print(f"\n[WLED {self.name}] no se pudo enviar a "
                          f"{self.host}:{self.port}: {e}", file=sys.stderr)
                break
        if sent_ok:
            self.last_send_ms = (time.perf_counter() - t0) * 1000

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass

    def stats(self):
        return {
            "id": self.device_id,
            "name": self.name,
            "host": self.host,
            "port": self.port,
            "packets": self.packets,
            "bytes": self.bytes_sent,
            "errors": self.errors,
            "last_error": self.last_error,
            "last_ms": round(self.last_send_ms, 2),
        }


# ---------------------------------------------------------------- Análisis
# sonido: (Hz desde, Hz hasta, sensibilidad, segundos mínimos entre golpes)
SOURCE_RANGES = {
    "bajos": (40, 250, 1.5, 0.20),
    "kicks": (40, 120, 2.0, 0.25),
    "caja": (1200, 4500, 2.0, 0.22),
    "voces": (300, 3000, 1.5, 0.20),
    "agudos": (6000, 16000, 1.5, 0.12),
}
# volumen mínimo frente a la mezcla: evita que otro sonido se "cuele"
FLOOR = {"bajos": 0.6, "kicks": 0.6, "caja": 0.02, "voces": 0.02,
         "agudos": 0.02}

class _FluxRing:
    """Buffer circular numpy de tamaño fijo para evitar np.array(deque)."""
    __slots__ = ("buf", "maxlen", "pos", "count")

    def __init__(self, maxlen):
        self.maxlen = max(1, int(maxlen))
        self.buf = np.zeros(self.maxlen, dtype=np.float64)
        self.pos = 0
        self.count = 0

    def __len__(self):
        return self.count

    def append(self, value):
        self.buf[self.pos] = value
        self.pos = (self.pos + 1) % self.maxlen
        if self.count < self.maxlen:
            self.count += 1

    def values(self):
        if self.count < self.maxlen:
            return self.buf[:self.count]
        return self.buf

    def ordered(self):
        if self.count < self.maxlen:
            return self.buf[:self.count].copy()
        if self.pos == 0:
            return self.buf.copy()
        return np.concatenate((self.buf[self.pos:], self.buf[:self.pos]))

    def tail_stats(self, n):
        """Media y desviación estándar de los últimos n elementos."""
        if self.count < self.maxlen:
            arr = self.buf[max(0, self.count - n):self.count]
            return float(arr.mean()), float(arr.std())
        if n >= self.maxlen:
            return float(self.buf.mean()), float(self.buf.std())
        start = (self.pos - n) % self.maxlen
        if start < self.pos:
            arr = self.buf[start:self.pos]
            return float(arr.mean()), float(arr.std())
        # El tramo cruza el final del buffer: media/std exactas sin concatenar
        a = self.buf[start:]
        b = self.buf[:self.pos]
        na, nb = len(a), len(b)
        tot = na + nb
        s1 = float(a.sum() + b.sum())
        mean = s1 / tot
        var = float(((a - mean) ** 2).sum() + ((b - mean) ** 2).sum()) / tot
        return mean, var ** 0.5


class Analyzer:
    N_BANDS = 32

    def __init__(self):
        freqs = np.fft.rfftfreq(WINDOW, 1 / RATE)
        edges = np.geomspace(40, 16000, self.N_BANDS + 1)
        self.masks = []
        self._mask_matrix = np.zeros((self.N_BANDS, len(freqs)), dtype=np.float64)
        for bi, (lo, hi) in enumerate(zip(edges[:-1], edges[1:])):
            m = (freqs >= lo) & (freqs < hi)
            if not m.any():     # las bandas graves son más estrechas que un bin
                m[np.argmin(np.abs(freqs - np.sqrt(lo * hi)))] = True
            self.masks.append(m)
            self._mask_matrix[bi, m] = 1.0 / m.sum()
        self.low = edges[1:] <= 200
        self._band_idx = np.arange(self.N_BANDS, dtype=np.float64)
        centers = np.sqrt(edges[:-1] * edges[1:])
        self.source_masks = {
            name: (centers >= lo) & (centers < hi)
            for name, (lo, hi, _, _) in SOURCE_RANGES.items()}
        self._source_sizes = {
            name: int(mask.sum()) for name, mask in self.source_masks.items()}
        self.window = np.hanning(WINDOW)
        self._windowed = np.zeros(WINDOW, dtype=np.float64)
        self._flux_recent_n = int(FPS * 1.5)
        self._tempo_lags = np.arange(int(FPS * 60 / 180), int(FPS * 60 / 70) + 2)
        self.gain = 1.0         # sensibilidad; no se borra al cambiar de canción
        self.reset()

    def reset(self):
        """Se llama al cambiar de canción."""
        self.buf = np.zeros(WINDOW)
        self.prev = np.zeros(self.N_BANDS)
        self.peak = 1e-3
        self.flux = _FluxRing(int(FPS * 8))
        self.beats = deque(maxlen=64)
        self.frame = 0
        self.last_beat = -100
        self.bpm = 0.0
        self.tempo_conf = 0.0
        self.sources = {name: {"peak": 1e-3, "flux": _FluxRing(int(FPS * 1.5)),
                               "last": -100} for name in SOURCE_RANGES}
        self.bass_ratio = 0.3
        self.brightness = 0.5
        self.style = "cometas"
        self._candidate = (self.style, 0)
        self.rms_db = -90.0
        self.last_onset = 0.0
        self.last_density = 0.0
        self.last_bands = np.zeros(self.N_BANDS)
        self.last_beat = -100

    def process(self, samples):
        self.frame += 1
        ns = len(samples)
        if ns >= WINDOW:
            self.buf[:] = samples[-WINDOW:]
        else:
            self.buf[:-ns] = self.buf[ns:]
            self.buf[-ns:] = samples
        rms = float(np.sqrt(np.mean(samples ** 2)))
        gain = self.gain
        gain_eff = max(1.0, gain)
        self.rms_db = float(20 * np.log10(max(rms * gain_eff, 1e-9)))
        np.multiply(self.buf, self.window, out=self._windowed)
        mag = np.abs(np.fft.rfft(self._windowed))
        raw = self._mask_matrix @ mag
        # con más ganancia también se escuchan fuentes muy bajas
        silent = rms * gain_eff < 1e-3

        # Ganancia automática: se adapta al volumen de cada canción
        self.peak = max(float(raw.max()), self.peak * 0.998, 1e-3)
        bands = np.zeros_like(raw) if silent else np.sqrt(raw / self.peak)

        # Flujo espectral: cuánta energía nueva apareció (golpes)
        logm = np.log1p(20 * raw / self.peak)
        diff = np.maximum(logm - self.prev, 0)
        self.prev = logm
        onset = 0.0 if silent else float(diff.mean() + diff[self.low].mean())
        self.last_onset = onset

        beat = False
        if len(self.flux) > FPS / 2:
            r_mean, r_std = self.flux.tail_stats(self._flux_recent_n)
            threshold = r_mean + (1.5 * r_std + 0.05) / gain ** 0.5
            if onset > threshold and self.frame - self.last_beat > FPS * 0.25:
                beat = True
                self.last_beat = self.frame
                self.beats.append(self.frame)
        self.flux.append(onset)

        if not silent:
            a = 0.01
            total = float(raw.sum()) + 1e-9
            self.bass_ratio += a * (float(raw[self.low].sum()) / total - self.bass_ratio)
            centroid = float(np.dot(raw, self._band_idx)) / total
            self.brightness += a * (centroid / (self.N_BANDS - 1) - self.brightness)
        if self.frame % int(FPS) == 0:
            self._tempo()
            self._classify()

        third = self.N_BANDS // 3
        # La ganancia se aplica después del ajuste automático: si se aplicara
        # al audio, el propio ajuste la anularía
        bands = np.clip(bands * gain, 0, 1)
        self.last_bands = bands
        return {
            "sources": {name: self._source(name, raw, silent)
                        for name in SOURCE_RANGES},
            "bands": bands, "beat": beat, "silent": silent,
            "energy": float(raw.sum()), "onset": onset,
            "bass": float(bands[self.low].mean()),
            "mid": float(bands[third:2 * third].mean()),
            "high": float(bands[2 * third:].mean()),
        }

    def _source(self, name, raw, silent):
        """Nivel y golpes de una zona de frecuencias (aproxima un sonido)."""
        state, mask = self.sources[name], self.source_masks[name]
        _, _, sensitivity, gap = SOURCE_RANGES[name]
        raw_m = raw[mask]
        energy = float(raw_m.max())
        # el piso relativo evita amplificar ruido cuando ese sonido no está
        peak = max(energy, state["peak"] * 0.998, self.peak * FLOOR[name])
        state["peak"] = peak
        bands = (np.zeros(self._source_sizes[name]) if silent
                 else np.sqrt(raw_m / peak))
        bands = np.clip(bands * self.gain, 0, 1)
        level = float(bands.max())
        # golpes medidos contra su propio volumen, no contra toda la mezcla
        logm = np.log1p(20 * raw_m / peak)
        rise = np.maximum(logm - state.get("prev", 0), 0)
        state["prev"] = logm
        onset = 0.0 if silent else float(rise.mean())
        beat = False
        flux = state["flux"]
        if len(flux) > FPS / 2:
            vals = flux.values()
            beat = (onset > float(vals.mean())
                    + (sensitivity * float(vals.std()) + 0.08) / self.gain ** 0.5
                    and level > 0.3
                    and self.frame - state["last"] > FPS * gap)
            if beat:
                state["last"] = self.frame
        flux.append(onset)
        return {"beat": bool(beat), "bass": level, "mid": level,
                "high": level, "bands": bands}

    def _tempo(self):
        """BPM por autocorrelación del flujo (rango 70-180)."""
        if len(self.flux) < FPS * 4:
            return
        x = self.flux.ordered()
        x -= x.mean()
        energy = float(np.dot(x, x))
        if energy < 1e-6:
            self.tempo_conf = 0.0
            return
        lags = self._tempo_lags
        nx = len(x)
        ac = np.array([np.dot(x[:-l], x[l:]) * nx / (nx - l)
                       for l in lags]) / energy
        i = int(np.argmax(ac))
        lag = float(lags[i])
        if 0 < i < len(ac) - 1:     # interpolación parabólica
            a, b, c = ac[i - 1:i + 2]
            if a - 2 * b + c < 0:
                lag += 0.5 * (a - c) / (a - 2 * b + c)
        self.bpm = 60 * FPS / lag
        self.tempo_conf = float(np.clip(ac[i], 0, 1))

    def _classify(self):
        span = min(self.frame, FPS * 8) / FPS
        density = sum(1 for b in self.beats if self.frame - b < FPS * 8) / span
        self.last_density = float(density)
        if density < 0.8:
            new = "ambiente"
        elif self.bass_ratio > 0.35 and self.tempo_conf > 0.3:
            new = "pulso"
        elif self.brightness > 0.55 and density > 2.0:
            new = "chispas"
        else:
            new = "cometas"
        # Histéresis: solo cambia si se sostiene 4 segundos
        name, count = self._candidate
        count = count + 1 if new == name else 1
        self._candidate = (new, count)
        if count >= 4:
            self.style = new


def volume_level(samples, gain, previous, off_db=-45.0, minimum=0.0):
    """Fracción de brillo según lo fuerte que suena.

    En off_db o menos queda en el mínimo; en -12 dB o más, al máximo. Sube
    rápido y baja más despacio para que no parpadee.
    """
    rms = float(np.sqrt(np.mean(samples ** 2))) * gain
    db = 20 * np.log10(rms + 1e-9)
    level = float(np.clip((db - off_db) / max(-12 - off_db, 6), 0, 1))
    target = minimum + (1 - minimum) * level
    speed = 0.3 if target > previous else 0.07
    return previous + speed * (target - previous)


# ---------------------------------------------------------------- Spotify
class SpotifyWatcher(threading.Thread):
    """Consulta la canción actual cada 3 s sin frenar las luces."""

    def __init__(self, client_id):
        super().__init__(daemon=True)
        # Se importa todo aquí, en el hilo principal
        import requests
        import spotipy
        from PIL import Image  # noqa: F401
        from spotipy.oauth2 import SpotifyPKCE
        cache = os.path.join(os.path.expanduser("~"), ".luces_spotify_token")
        auth = SpotifyPKCE(
            client_id=client_id,
            redirect_uri="http://127.0.0.1:8888/callback",
            scope="user-read-currently-playing",
            cache_handler=spotipy.CacheFileHandler(cache_path=cache))
        self.sp = spotipy.Spotify(auth_manager=auth, requests_timeout=5)
        self.http = requests.Session()
        self.lock = threading.Lock()
        self.pending = None
        self.found_genre = None
        self.current = None
        self.status = "esperando autorización en el navegador..."
        self.stop = threading.Event()
        self.enabled = threading.Event()
        self.wake = threading.Event()
        self.burst = 0
        self.expected = None    # (título que anunció Windows, hasta cuándo)
        self.poll_count = 0
        self.error_count = 0
        self.last_rtt_ms = 0.0
        self.last_poll_ts = 0.0
        self.last_error = ""
        self.genre_source = "none"

    def stats(self):
        return {
            "status": self.status,
            "enabled": self.enabled.is_set(),
            "polls": self.poll_count,
            "errors": self.error_count,
            "rtt_ms": round(self.last_rtt_ms, 1),
            "last_poll_age_s": (round(time.monotonic() - self.last_poll_ts, 1)
                                if self.last_poll_ts else None),
            "last_error": self.last_error,
            "current": self.current or "",
            "burst": self.burst,
            "expected": self.expected[0] if self.expected else "",
            "genre_source": self.genre_source,
        }

    def run(self):
        while not self.stop.is_set():
            if not self.enabled.is_set():       # en pausa: no consulta nada
                self.enabled.wait(0.5)
                continue
            delay = 3.0
            try:
                t0 = time.perf_counter()
                data = self.sp.current_user_playing_track()
                self.last_rtt_ms = (time.perf_counter() - t0) * 1000
                self.poll_count += 1
                self.last_poll_ts = time.monotonic()
                self.last_error = ""
                item = data and data.get("item")
                self.status = "conectado" if item else \
                    "conectado, pero no hay ninguna canción sonando"
                if item and (item.get("id") or item["name"]) != self.current:
                    # justo tras el cambio, Spotify puede contestar la anterior
                    old = (self.expected and time.monotonic() < self.expected[1]
                           and norm(item["name"]) != self.expected[0])
                    if not old:
                        self.expected = None
                        self.load(item)
                if item and data.get("is_playing"):
                    # preguntar justo cuando termina la canción
                    left = (item.get("duration_ms", 0)
                            - (data.get("progress_ms") or 0)) / 1000
                    delay = min(3.0, max(0.5, left + 0.3))
            except Exception as e:      # sin red, permisos, límite, etc.
                self.error_count += 1
                self.last_error = str(e)[:150]
                self.status = f"error: {self.last_error}"
                print(f"[Spotify] {e}", file=sys.stderr)
                self.stop.wait(10)
            if self.burst:
                self.burst -= 1
                delay = min(delay, 0.7)
            self.wake.wait(delay)
            self.wake.clear()

    def poke(self):
        """Se tocó anterior/siguiente: consultar ya, varias veces seguidas."""
        self.burst = 4
        self.wake.set()

    def expect(self, title):
        """Windows avisó un cambio: pedir ya los datos de esa canción."""
        self.current = None
        self.expected = (norm(title), time.monotonic() + 4)
        self.burst = 6
        self.wake.set()

    def load(self, item):
        key = item.get("id") or item["name"]
        artists = item.get("artists") or []
        palette, cover = None, None
        images = (item.get("album") or {}).get("images") or []
        if images:
            try:
                # la mediana (300 px) sirve para los colores y para mostrarla
                image = images[min(1, len(images) - 1)]
                r = self.http.get(image["url"], timeout=5)
                r.raise_for_status()
                cover = r.content
                palette = palette_from_cover(cover)
            except Exception as e:
                print(f"[portada] {e}", file=sys.stderr)
        title = f"{', '.join(a['name'] for a in artists)} - {item['name']}"
        with self.lock:
            self.pending = {
                "key": medios.song_key(
                    artists[0]["name"] if artists else "", item["name"]),
                "title": title, "palette": palette, "genre": None,
                "cover": cover}
        song_id = self.pending["key"]
        self.current = key
        genre = self.genre(artists[0], item["name"]) if artists else None
        if genre:
            with self.lock:
                self.found_genre = {"key": song_id, "genre": genre,
                                    "genre_source": self.genre_source}

    def take_genre(self):
        with self.lock:
            found, self.found_genre = self.found_genre, None
        return found

    def genre(self, artist, track):
        """Nombre del género: primero Spotify, si no viene, iTunes."""
        try:
            for name in self.sp.artist(artist["id"]).get("genres") or []:
                if genre_category(name):
                    self.genre_source = "spotify"
                    return name
        except Exception as e:
            print(f"[género Spotify] {e}", file=sys.stderr)
        found = medios.itunes_genre(self.http, artist["name"], track)
        self.genre_source = "itunes" if found else "none"
        return found

    def set_enabled(self, on):
        if on:
            # olvidar la canción para volver a cargar sus colores
            self.current = None
            self.enabled.set()
        else:
            self.enabled.clear()
            self.take()

    def take(self):
        with self.lock:
            song, self.pending = self.pending, None
        return song


# ---------------------------------------------------------------- Audio
def import_wasapi():
    try:
        import pyaudiowpatch
    except ImportError:
        raise SystemExit("Falta PyAudioWPatch. Instálalo con:\n"
                         "py -m pip install PyAudioWPatch")
    return pyaudiowpatch


def wasapi_devices(p, pyaudio):
    """Entradas WASAPI: micrófonos y capturas de salida ([Loopback])."""
    api = p.get_host_api_info_by_type(pyaudio.paWASAPI)
    devices = [p.get_device_info_by_index(i)
               for i in range(p.get_device_count())]
    return api, [d for d in devices
                 if d["hostApi"] == api["index"] and d["maxInputChannels"] > 0]


def resample_blocks(chunks, size, channels):
    """Convierte trozos float32 de cualquier tamaño en bloques mono de HOP."""
    pending = np.zeros(0, np.float32)
    x_out = np.linspace(0, 1, HOP, endpoint=False)
    x_in = np.linspace(0, 1, size, endpoint=False)
    silence_count = int(0.1 * FPS)
    silence_block = np.zeros(HOP)
    while True:
        try:
            data = chunks.get(timeout=0.1)
        except queue.Empty:
            # Windows no entrega datos cuando no suena nada
            for _ in range(silence_count):
                yield silence_block
            continue
        mono = np.frombuffer(data, np.float32)
        mono = mono.reshape(-1, channels).mean(axis=1)
        pending = np.concatenate([pending, mono])
        while len(pending) >= size:
            block, pending = pending[:size], pending[size:]
            yield np.interp(x_out, x_in, block)


def put_latest(chunks, data):
    """Encola sin bloquear; si nos atrasamos, descarta lo más viejo."""
    if chunks.full():
        try:
            chunks.get_nowait()
        except queue.Empty:
            pass
    try:
        chunks.put_nowait(data)
    except queue.Full:
        pass


def audio_apps():
    """{nombre.exe: [pid]} de las aplicaciones que abrieron audio (Windows)."""
    from pycaw.pycaw import AudioUtilities
    apps = {}
    for session in AudioUtilities.GetAllSessions():
        try:
            if session.Process:
                apps.setdefault(session.Process.name(), []).append(
                    session.Process.pid)
        except Exception:       # el proceso se cerró mientras se listaba
            pass
    return apps


# se muestran si están abiertas, aunque Windows no informe su sesión de audio
KNOWN_APPS = ("chrome.exe", "msedge.exe", "firefox.exe", "brave.exe",
              "opera.exe", "vivaldi.exe", "spotify.exe", "vlc.exe",
              "aimp.exe", "foobar2000.exe", "discord.exe")


def running_apps():
    """Reproductores y navegadores abiertos (tasklist viene con Windows)."""
    r = subprocess.run(
        ["tasklist", "/fo", "csv", "/nh"], capture_output=True, timeout=8,
        encoding="oem", errors="replace",
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    names = {row[0] for row in csv.reader(r.stdout.splitlines()) if row}
    return {n for n in names if n.lower() in KNOWN_APPS}


def app_names():
    """Aplicaciones que se pueden elegir como fuente."""
    names = {}
    for source in (audio_apps, running_apps):
        try:
            for n in source():
                names.setdefault(n.lower(), n)
        except Exception as e:
            print(f"[aplicaciones] {e}", file=sys.stderr)
    return sorted(names.values(), key=str.lower)


def find_app_pid(name):
    """PID del proceso principal de la aplicación, o None si está cerrada.

    Los navegadores usan muchos procesos; capturando el principal se incluyen
    todos sus hijos, que es donde suele salir el sonido.
    """
    import psutil
    wanted = name.lower()

    def same(proc):
        try:
            return proc is not None and proc.name().lower() == wanted
        except psutil.Error:
            return False

    roots = {}
    for proc in psutil.process_iter():
        try:
            if same(proc) and not same(proc.parent()):
                roots[proc.pid] = proc.create_time()
        except psutil.Error:
            pass
    if not roots:
        return None
    # si hay varias instancias, preferir la que está usando el audio
    try:
        for pid in audio_apps().get(name, []):
            proc = psutil.Process(pid)
            while proc is not None:
                if proc.pid in roots:
                    return proc.pid
                proc = proc.parent()
    except Exception as e:
        print(f"[audio] {e}", file=sys.stderr)
    return min(roots, key=roots.get)


def app_audio(name):
    """Captura solo lo que suena en una aplicación (WASAPI process loopback)."""
    if sys.platform != "win32":
        raise SystemExit("Capturar una sola aplicación solo funciona en Windows")
    if sys.getwindowsversion().build < 19041:
        raise SystemExit("Capturar una aplicación requiere Windows 10 "
                         "versión 2004 o superior")
    try:
        # todo se importa antes del primer cuadro (ver serve_gui)
        import psutil
        import pycaw.pycaw  # noqa: F401
        import proctap.backends.windows  # noqa: F401
        from proctap import ProcessAudioCapture
    except ImportError as e:
        raise SystemExit(f"Falta una librería ({e}). Instálalas con:\n"
                         "py -m pip install -r requirements.txt")
    size = round(HOP * 48000 / RATE)    # proctap siempre entrega 48 kHz estéreo
    chunks = queue.Queue(maxsize=50)

    while True:
        pid = find_app_pid(name)
        if pid is None:
            print(f"Esperando a que se abra {name}...")
            while pid is None:
                until = time.monotonic() + 1
                while time.monotonic() < until:
                    yield np.zeros(HOP)
                    time.sleep(1 / FPS)
                pid = find_app_pid(name)

        print(f"Capturando de: {name} (PID {pid})")
        capture = ProcessAudioCapture(
            pid, on_data=lambda data, frames: put_latest(chunks, data))
        capture.start()
        try:
            checked = time.monotonic()
            for block in resample_blocks(chunks, size, 2):
                yield block
                if time.monotonic() - checked > 2:
                    checked = time.monotonic()
                    if not psutil.pid_exists(pid):  # la cerraron: esperar
                        break
        finally:
            capture.close()


def windows_audio(use_mic, device):
    pyaudio = import_wasapi()
    with pyaudio.PyAudio() as p:
        api, devices = wasapi_devices(p, pyaudio)
        if device:
            info = next((d for d in devices if d["name"] == device), None)
            if info is None:
                raise SystemExit(f"No encuentro el dispositivo: {device}")
        elif use_mic:
            info = p.get_device_info_by_index(api["defaultInputDevice"])
        else:
            info = p.get_default_wasapi_loopback()
        rate = int(info["defaultSampleRate"])
        channels = int(info["maxInputChannels"])
        size = round(HOP * rate / RATE)     # ~23 ms a la frecuencia del equipo
        chunks = queue.Queue(maxsize=8)

        def callback(data, frames, timing, status):
            put_latest(chunks, data)
            return None, pyaudio.paContinue

        print(f"Capturando de: {info['name']} ({rate} Hz)")
        with p.open(format=pyaudio.paFloat32, channels=channels, rate=rate,
                    input=True, input_device_index=info["index"],
                    frames_per_buffer=size, stream_callback=callback):
            yield from resample_blocks(chunks, size, channels)


def soundcard_audio(use_mic, device):
    """Linux y macOS."""
    import soundcard as sc
    if device:
        mic = sc.get_microphone(device, include_loopback=True)
    elif use_mic:
        mic = sc.default_microphone()
    else:
        mic = sc.get_microphone(str(sc.default_speaker().name),
                                include_loopback=True)
    print(f"Capturando de: {mic.name}")
    with mic.recorder(samplerate=RATE, blocksize=HOP) as rec:
        while True:
            yield rec.record(numframes=HOP).mean(axis=1)


def live_audio(use_mic, device):
    if device and device.startswith(APP_PREFIX):
        return app_audio(device[len(APP_PREFIX):])
    source = windows_audio if sys.platform == "win32" else soundcard_audio
    return source(use_mic, device)


def list_devices():
    if sys.platform == "win32":
        for name in app_names():
            print(APP_PREFIX + name)
        pyaudio = import_wasapi()
        with pyaudio.PyAudio() as p:
            for d in wasapi_devices(p, pyaudio)[1]:
                print(d["name"])
    else:
        import soundcard as sc
        for m in sc.all_microphones(include_loopback=True):
            print(m.name)


def demo_audio():
    """Música sintética a 120 BPM (bombo + hi-hat + acorde)."""
    rng = np.random.default_rng(1)
    n, start = 0, time.perf_counter()
    while True:
        t = (n + np.arange(HOP)) / RATE
        beat = t % 0.5
        kick = 0.8 * np.sin(2 * np.pi * 60 * beat) * np.exp(-beat * 18)
        hat = 0.15 * rng.standard_normal(HOP) * np.exp(-((t + 0.25) % 0.5) * 50)
        pad = 0.05 * (np.sin(2 * np.pi * 330 * t) + np.sin(2 * np.pi * 415 * t))
        clap = (t + 0.5) % 1.0
        snare = 0.25 * rng.standard_normal(HOP) * np.exp(-clap * 25)
        yield kick + hat + pad + snare
        n += HOP
        time.sleep(max(0, start + n / RATE - time.perf_counter()))


def preview(rgb, label):
    cols = min(len(rgb), 60)
    idx = np.linspace(0, len(rgb) - 1, cols).astype(int)
    bar = "".join(f"\x1b[48;2;{r};{g};{b}m " for r, g, b in rgb[idx])
    print(f"\r{bar}\x1b[0m {label}\x1b[K", end="", flush=True)


def var_pool(text):
    """'wave,estrobo' -> lista válida; vacía o mal escrita, la de siempre."""
    names = [n for n in (text or "").split(",")
             if n in variations.KINDS or n in efectos.EFFECTS]
    return names or list(variations.KINDS)


def cover_text(data, size=80):
    """La portada achicada, como texto para mandarla a la ventana."""
    if not data:
        return ""
    try:
        from PIL import Image
        image = Image.open(io.BytesIO(data)).convert("RGB")
        image.thumbnail((size, size))
        out = io.BytesIO()
        image.save(out, "PNG")
        return base64.b64encode(out.getvalue()).decode("ascii")
    except Exception as e:
        print(f"[portada] {e}", file=sys.stderr)
        return ""


def save_json(path, data):
    try:
        with open(path + ".tmp", "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.replace(path + ".tmp", path)
    except OSError as e:
        print(f"[colores] {e}", file=sys.stderr)


GENRE_WAIT = 4.0    # segundos antes de dar la canción por "sin género"


def load_genres(path):
    """({canción: género}, {género: efectos}) elegidos en la ventana."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        songs = {k: v for k, v in data.get("songs", {}).items()
                 if v in efectos.GENRE_KEYS}
        pools = {k: [e for e in v if e in efectos.EFFECTS]
                 for k, v in data.get("pools", {}).items()}
        return songs, {k: v for k, v in pools.items() if v}
    except (OSError, ValueError, AttributeError, TypeError):
        return {}, {}


def load_favorites(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def favorite_for(favorites, key, device=""):
    saved = favorites.get(key) or {}
    return saved.get("own", {}).get(device) or saved.get("effects")


def device_shows(text, groups, main, previous, favorites):
    """Un Director por cada dispositivo de OpenRGB con diseño propio."""
    shows = {}
    for name, design in json.loads(text or "{}").items():
        try:
            n = int(design["n"])
            segments = parse_segments(json.dumps(design["segments"]), n)
        except (KeyError, TypeError, ValueError) as e:
            print(f"[OpenRGB] diseño de {name}: {e}", file=sys.stderr)
            continue
        old = previous.get(name)
        if old and old.n == n:
            old.set_segments(segments)
            shows[name] = old
        else:
            shows[name] = Director(n, segments, groups)
            shows[name].new_song(main.key, main.palette, main.genre,
                                 favorite_for(favorites, main.key, name))
    return shows


# ---------------------------------------------------------------- Principal
def run(cfg, on_frame, stop, should_emit=None):
    """Bucle principal.

    cfg.brillo, cfg.ganancia, cfg.usar_spotify y cfg.dev se pueden cambiar en marcha.
    """
    start_ts = time.monotonic()
    wled_specs = normalize_wled_devices(cfg)
    primary = wled_specs[0]
    primary_leds = primary["leds"]
    cfg.leds = primary_leds

    wled_clients = {}
    for spec in wled_specs:
        if spec["enabled"] and spec["host"]:
            wled_clients[spec["id"]] = Wled(
                spec["host"], spec["port"],
                name=spec["name"], device_id=spec["id"])

    openrgb, openrgb_error = None, ""
    if cfg.openrgb:
        try:
            openrgb = salida_openrgb.OpenRgb(
                cfg.openrgb, cfg.openrgb_modo == "repartir",
                json.loads(cfg.openrgb_excluir or "[]"))
            openrgb.start()
        except Exception as e:
            openrgb_error = f"no disponible ({e})"
            print(f"[OpenRGB] {openrgb_error}", file=sys.stderr)
    watcher = None
    spotify_error = ""
    if cfg.spotify_id and not cfg.demo:
        try:
            watcher = SpotifyWatcher(cfg.spotify_id)
            watcher.start()     # queda en pausa hasta que se active
        except Exception as e:
            spotify_error = f"no disponible ({e})"
            print(f"[Spotify] {spotify_error}", file=sys.stderr)

    analyzer = Analyzer()
    groups = json.loads(cfg.grupos) if cfg.grupos else None
    primary_segs_text = (json.dumps(primary["segments"])
                         if primary.get("segments") else cfg.segmentos)
    show = Director(primary_leds,
                    parse_segments(primary_segs_text, primary_leds), groups)
    song_genres, pools = load_genres(cfg.generos)
    efectos.custom_pools.clear()
    efectos.custom_pools.update(pools)
    favorites = load_favorites(cfg.favoritos)
    own = device_shows(cfg.openrgb_propios, groups, show, {}, favorites)

    # Dispositivos WLED secundarios con segmentos propios
    wled_own_cfg = {}
    for spec in wled_specs[1:]:
        if spec["mode"] == "custom" and spec.get("segments"):
            wled_own_cfg[f"wled:{spec['id']}"] = {
                "n": spec["leds"], "segments": spec["segments"]}
        elif spec["mode"] == "custom":
            wled_own_cfg[f"wled:{spec['id']}"] = {
                "n": spec["leds"],
                "segments": [{"a": 1, "b": spec["leds"], "source": "todo",
                              "effect": "auto", "reverse": False}]}
    wled_shows = device_shows(json.dumps(wled_own_cfg), groups, show, {},
                              favorites)

    media, media_error = None, ""
    if sys.platform == "win32" and not cfg.demo:
        try:
            device = cfg.dispositivo or ""
            media = medios.MediaWatcher(
                device[len(APP_PREFIX):]
                if device.startswith(APP_PREFIX) else None)
            media.start()       # queda quieto hasta que se active
        except Exception as e:
            media_error = f"no disponible ({e})"
            print(f"[Windows] {media_error}", file=sys.stderr)
    tracker, sleeper = medios.SongTracker(), medios.Sleeper()
    song_key = ""           # canción identificada (para favoritos)
    colors = load_favorites(cfg.colores)    # {canción: combinación elegida}
    color_index, base_palette, cover = 0, show.palette, ""
    ambient, smoother = ambiente.Ambient(), ambiente.Smoother()
    manual = ambiente.parse_palette(cfg.paleta)     # None = la de la canción
    manual_shift, beats = 0, 0
    identify = {}           # {(tipo, id): cuándo empezó}
    delay = deque([(np.zeros((primary_leds, 3), np.uint8), {}, {})
                   for _ in range(int(cfg.delay_ms / 1000 * FPS))])
    title, genre, genre_source, silent_frames, songs = "", "", "none", 0, 0
    spotify_on = None
    recheck = 0.0           # cuándo confirmar que de verdad es otra canción
    idle_shows = {}         # efecto elegido para las pausas, por salida
    last_pause_mode = "calido"
    loudness = 1.0
    fader = Transition()
    tempo = pace.Pace(FPS)
    genres, song_start = {}, 0.0      # géneros que llegan aparte
    intensity = variations.Intensity(FPS)
    variations.pool = var_pool(cfg.var_efectos)
    varying = False
    dev_events = deque(maxlen=40)
    pending_events = []
    frame_times = deque(maxlen=40)
    last_openrgb_status = ""
    last_spotify_status = ""
    analysis_ms = render_ms = send_ms = loop_ms = 0.0

    def log_event(category, message):
        entry = f"[{time.strftime('%H:%M:%S')}] [{category}] {message}"
        dev_events.append(entry)
        pending_events.append(entry)

    log_event("SYS", f"PID {os.getpid()} | WLED: {len(wled_specs)} "
                     f"({len(wled_clients)} activos) | leds={primary_leds} "
                     f"| delay={cfg.delay_ms}ms")

    def all_directors():
        return [("", show), *own.items(), *wled_shows.items()]

    def begin_fade():
        fader.begin({"": show, **own, **wled_shows},
                    float(np.clip(cfg.fundido, 0, 10)))

    def recolor(key):
        if manual is not None:      # paleta elegida a mano: manda sobre todo
            palette = np.roll(manual, manual_shift, axis=0)
        else:
            palette = palette_variant(base_palette, key, color_index)
        for _, d in all_directors():
            d.set_palette(palette)

    def change_song(key, palette=None, genre_cat=None, image=None,
                    wait=False):
        nonlocal base_palette, color_index, cover
        cover = cover_text(image)
        analyzer.reset()
        intensity.reset()
        begin_fade()
        for name, d in all_directors():
            d.new_song(key, palette, genre_cat,
                       favorite_for(favorites, key, name), wait)
        base_palette = show.palette
        color_index = int(colors.get(key, 0))
        if color_index or manual is not None:
            recolor(key)

    if manual is not None:
        recolor(show.key)
    audio = demo_audio() if cfg.demo else live_audio(cfg.mic, cfg.dispositivo)
    try:
        for samples in audio:
            t_loop = time.perf_counter()
            if stop.is_set():
                break
            analyzer.gain = float(np.clip(cfg.ganancia, 0.25, 3.0))
            now = time.monotonic()
            media_on = bool(media) and cfg.medios_windows
            if media:
                if media_on:
                    media.enabled.set()
                else:
                    media.enabled.clear()
            wanted = bool(watcher) and cfg.usar_spotify
            if wanted != spotify_on:
                if watcher:
                    watcher.set_enabled(wanted)
                tracker.reset()
                if media_on:
                    media.refresh()
                if spotify_on:      # se apagó: quitar los colores de la portada
                    title, genre, genre_source, song_key = "", "", "none", ""
                    change_song(f"sin-spotify-{time.time()}")
                    log_event("SPOTIFY", "desactivado")
                elif wanted:
                    log_event("SPOTIFY", "activado")
                spotify_on = wanted

            ready = []
            active = media.active if media_on else None
            while media and not media.events.empty():
                kind, found = media.events.get()
                if kind == "genre":
                    genres.setdefault(found["key"], found)
                elif media_on:
                    ready.append(tracker.media(
                        kind, found, watcher if spotify_on else None, now))
            song = watcher.take() if spotify_on else None
            if song:
                ready.append(tracker.spotify(song, active))
            ready.append(tracker.tick(now))
            for song in filter(None, ready):
                song_key, title = song["key"], song["title"]
                if song.get("update"):      # misma canción, mejores datos
                    if song["palette"] is not None:
                        begin_fade()
                        base_palette = song["palette"]
                        recolor(song_key)
                    if song.get("cover"):
                        cover = cover_text(song["cover"])
                    log_event("TRACK", f"actualizada: {title}")
                    continue
                song_start = now
                known = genres.get(song_key, {})
                genre = song["genre"] or known.get("genre") or ""
                genre_source = song.get("genre_source") or known.get(
                    "genre_source") or ("itunes" if genre else "none")
                change_song(song_key, song["palette"],
                            song_genres.get(song_key) or genre_category(genre),
                            song.get("cover"),
                            wait=not genre and song_key not in song_genres)
                log_event("TRACK", f"{title} [{genre or 'sin género'} / "
                                   f"{genre_source}]")
                print(f"\n♪ {title} [{genre or 'sin género'}]")
            found = watcher.take_genre() if spotify_on else None
            if found:               # el de Spotify tiene prioridad
                genres[found["key"]] = found
            found = genres.get(song_key)
            if found and found["genre"] != genre and (
                    not genre or found["genre_source"] == "spotify"):
                genre, genre_source = found["genre"], found["genre_source"]
                log_event("TRACK", f"género: {genre} ({genre_source})")
            # los efectos cambian una sola vez: con el género o sin él
            if any(d.waiting for _, d in all_directors()) and (
                    genre or now - song_start >= GENRE_WAIT):
                begin_fade()
                for _, d in all_directors():
                    d.choose(genre_category(genre))
            if getattr(cfg, "consultar", False):
                cfg.consultar = False
                if watcher:
                    watcher.poke()
                    log_event("CMD", "spotify poll")
            if getattr(cfg, "siguiente", False):
                cfg.siguiente = False
                begin_fade()
                for _, d in all_directors():
                    d.next()
                log_event("CMD", f"siguiente efecto -> {show.effects}")
            new_groups = getattr(cfg, "nuevos_grupos", None)
            if new_groups:
                cfg.nuevos_grupos = None
                groups = json.loads(new_groups)
                for _, d in all_directors():
                    d.set_groups(groups)
                log_event("CMD", "grupos actualizados")
            new_own = getattr(cfg, "nuevos_propios", None)
            if new_own:
                cfg.nuevos_propios = None
                own = device_shows(new_own, groups, show, own, favorites)
                if manual is not None:
                    recolor(show.key)
                log_event("CMD", f"openrgb propios ({len(own)})")
            new_wled_layouts = getattr(cfg, "nuevos_wled_propios", None)
            if new_wled_layouts:
                cfg.nuevos_wled_propios = None
                try:
                    raw = json.loads(new_wled_layouts)
                    prefixed = {f"wled:{k}": v for k, v in raw.items()}
                    wled_shows = device_shows(
                        json.dumps(prefixed), groups, show, wled_shows,
                        favorites)
                    if manual is not None:
                        recolor(show.key)
                    log_event("CMD", f"wled segmentos actualizados "
                                     f"({len(wled_shows)})")
                except (ValueError, TypeError) as e:
                    print(f"[WLED layouts] {e}", file=sys.stderr)
            new_palette = getattr(cfg, "nueva_paleta", None)
            if new_palette is not None:
                cfg.nueva_paleta = None
                manual = ambiente.parse_palette(new_palette)
                manual_shift = 0
                begin_fade()
                recolor(show.key)
                log_event("CMD", "paleta propia" if manual is not None
                          else "paleta de la canción")
            requested = getattr(cfg, "identificar", None)
            if requested:
                cfg.identificar = None
                identify[requested] = now
            if getattr(cfg, "otros_colores", False) and manual is not None:
                cfg.otros_colores = False
                manual_shift = (manual_shift + 1) % 4
                begin_fade()
                recolor(show.key)
            if getattr(cfg, "otros_colores", False):
                cfg.otros_colores = False
                color_index = (color_index + 1) % COLOR_VARIANTS
                begin_fade()
                recolor(show.key)
                if song_key:        # recordar la elección para esta canción
                    if color_index:
                        colors[song_key] = color_index
                    else:
                        colors.pop(song_key, None)
                    save_json(cfg.colores, colors)
                log_event("CMD", f"paleta {color_index + 1}/{COLOR_VARIANTS}")
            if getattr(cfg, "releer_generos", False):
                cfg.releer_generos = False
                before = song_genres.get(song_key), dict(efectos.custom_pools)
                song_genres, pools = load_genres(cfg.generos)
                efectos.custom_pools.clear()
                efectos.custom_pools.update(pools)
                if before != (song_genres.get(song_key), pools):
                    begin_fade()
                    for _, d in all_directors():
                        d.set_genre(song_genres.get(song_key)
                                    or genre_category(genre))
            if getattr(cfg, "releer_favoritos", False):
                cfg.releer_favoritos = False
                favorites = load_favorites(cfg.favoritos)
                for name, d in all_directors():
                    wanted_effects = favorite_for(favorites, d.key, name)
                    if wanted_effects != d.favorite:
                        d.set_favorite(wanted_effects)
                log_event("CMD", "favoritos recargados")
            new_segments = getattr(cfg, "nuevos_segmentos", None)
            if new_segments:
                cfg.nuevos_segmentos = None
                try:
                    show.set_segments(
                        parse_segments(new_segments, primary_leds))
                    log_event("CMD", f"segmentos principal ({len(show.segments)})")
                except ValueError as e:
                    print(f"[segmentos] {e}", file=sys.stderr)

            t_ana = time.perf_counter()
            a = analyzer.process(samples)
            analysis_ms = (time.perf_counter() - t_ana) * 1000

            # Sin Spotify: un silencio de 1,5 s se toma como cambio de canción
            new_by_silence = False
            if a["silent"]:
                silent_frames += 1
            else:
                if (not spotify_on and not (media_on and media.active)
                        and silent_frames > FPS * 1.5):
                    if media_on and song_key:
                        # Windows ya la había identificado y tarda un poco en
                        # avisar que volvió: esperar antes de darla por perdida
                        recheck = now + 3.0
                    else:
                        new_by_silence = True
                silent_frames = 0
            # un aviso del sistema u otro sonido corto no es música nueva
            if recheck and (spotify_on or not media_on or media.active
                            or silent_frames > FPS):
                recheck = 0.0
            elif recheck and now >= recheck and not a["silent"]:
                recheck, new_by_silence = 0.0, True
                media.refresh()     # si reaparece, que la vuelva a anunciar
            if new_by_silence:
                songs += 1
                title, genre, genre_source, song_key = "", "", "none", ""
                tracker.reset()
                change_song(f"cancion-{songs}-{time.time()}")
                log_event("TRACK", f"cambio por silencio (#{songs})")

            wanted = getattr(cfg, "var_nuevos", None)
            if wanted is not None:
                cfg.var_nuevos = None
                variations.pool = var_pool(wanted)
                for _, d in all_directors():
                    d.reload_variations()
            if getattr(cfg, "probar_variacion", False):
                cfg.probar_variacion = False
                intensity.trigger()
                cfg.prueba_hasta = now + 12
            level = intensity.process(a["energy"], a["onset"], a["silent"],
                                      cfg.var_sens, cfg.var_max)
            # la prueba funciona aunque la opción esté apagada
            if not (cfg.variaciones or now < getattr(cfg, "prueba_hasta", 0)):
                level = 0.0
            if (level > 0) != varying:
                varying = level > 0
                log_event("VAR", "inicio" if varying else "fin")
            for _, d in all_directors():
                d.set_variation(level, intensity.count, intensity.accent)

            t_ren = time.perf_counter()
            speed = cfg.velocidad
            quick = tempo.process(analyzer.bpm, a["beat"], a["silent"])
            if cfg.vel_ritmo:       # la barra de velocidad es la base
                speed *= cfg.vel_lenta + (cfg.vel_rapida - cfg.vel_lenta) * quick
            efectos.set_speed(speed)
            smooth = float(np.clip(cfg.suavizado, 0, 1))
            beats += bool(a["beat"])
            frame = fader.mix("", show.render(a, analyzer.bpm), a,
                              analyzer.bpm)
            brightness = float(np.clip(cfg.brillo, 0, 1))
            loudness = volume_level(
                samples, analyzer.gain, loudness,
                float(np.clip(cfg.vol_apagado, -60, -18)),
                float(np.clip(cfg.vol_minimo, 0, 1)))
            if cfg.brillo_volumen:      # la barra de brillo pasa a ser el tope
                brightness *= loudness
            sleeping = sleeper.level(a["silent"], cfg.apagar_tras, now)
            brightness *= sleeping
            resting = ambient.level(a["silent"], cfg.en_pausa, now)
            idle_bright = float(np.clip(cfg.brillo, 0, 1))

            def output(name, f):
                f = smoother.apply(name, f, smooth) * brightness
                if resting > 0:     # el modo en pausa no se apaga con el tiempo
                    mode = (cfg.en_pausa if cfg.en_pausa != "apagar"
                            else last_pause_mode)
                    if mode in ambiente.PAUSE_MODES:
                        idle = ambiente.ambient_frame(mode, len(f), now)
                    else:
                        idle_show = idle_shows.get(name)
                        if (idle_show is None or idle_show.n != len(f)
                                or idle_show.effect != mode):
                            idle_show = idle_shows[name] = ambiente.IdleShow(
                                len(f), mode)
                        idle = idle_show.render(now, show.palette,
                                                len(a["bands"]))
                    f = f * (1 - resting) + idle * idle_bright * resting
                return (f * 255).astype(np.uint8)

            if cfg.en_pausa != "apagar":
                last_pause_mode = cfg.en_pausa
            openrgb_frames = {
                name: output(name, fader.mix(
                    name, d.render(a, analyzer.bpm), a, analyzer.bpm))
                for name, d in own.items()}
            wled_frames = {}
            primary_u8 = output("", frame)
            for spec in wled_specs:
                did = spec["id"]
                if did == primary["id"]:
                    wled_frames[did] = primary_u8
                elif f"wled:{did}" in wled_shows:
                    d = wled_shows[f"wled:{did}"]
                    wled_frames[did] = output(f"wled:{did}", fader.mix(
                        f"wled:{did}", d.render(a, analyzer.bpm), a,
                        analyzer.bpm))
                else:
                    wled_frames[did] = scale_rgb(primary_u8, spec["leds"])
            render_ms = (time.perf_counter() - t_ren) * 1000

            delay.append((primary_u8, openrgb_frames, wled_frames))
            fader.advance()
            rgb, own_rgb, wled_rgb = delay.popleft()

            t_snd = time.perf_counter()
            for target, started in list(identify.items()):
                if now - started > 2.0:
                    del identify[target]
                    continue
                kind, did = target
                if kind == "wled" and did in wled_rgb:
                    wled_rgb[did] = ambiente.blink(len(wled_rgb[did]),
                                                   now - started)
                elif kind == "openrgb":
                    own_rgb = {**own_rgb,
                               did: ambiente.blink(16, now - started)}
            for did, client in wled_clients.items():
                if did in wled_rgb:
                    client.send(wled_rgb[did])
            if openrgb:
                openrgb.send(rgb, own_rgb)
            send_ms = (time.perf_counter() - t_snd) * 1000

            t_end = time.perf_counter()
            loop_ms = (t_end - t_loop) * 1000
            frame_times.append(t_end)

            # Detectar cambios de estado para el registro de eventos
            orgb_status = openrgb.status if openrgb else openrgb_error
            if orgb_status and orgb_status != last_openrgb_status:
                last_openrgb_status = orgb_status
                log_event("OPENRGB", orgb_status)
            sp_status = ((watcher.status if spotify_on else "desactivado")
                         if watcher else spotify_error)
            if sp_status and sp_status != last_spotify_status:
                last_spotify_status = sp_status
                log_event("SPOTIFY", sp_status)

            if should_emit is not None and not should_emit():
                continue

            wleds_payload = {}
            for spec in wled_specs:
                did = spec["id"]
                effects = (show.effects if did == primary["id"]
                           else (wled_shows[f"wled:{did}"].effects
                                 if f"wled:{did}" in wled_shows
                                 else show.effects))
                wleds_payload[did] = {
                    "rgb": wled_rgb[did].tobytes().hex(),
                    "effects": effects,
                    "leds": spec["leds"],
                    "mode": spec["mode"],
                    "enabled": spec["enabled"],
                }

            variation = None
            if varying and show.overlays:
                variation = {
                    "kind": show.overlays[0].kind(intensity.count),
                    "rare": intensity.accent is not None,
                    "segments": {name: d.var_segments
                                 for name, d in all_directors()}}

            payload = {
                "variation": variation,
                "own": {name: {"rgb": col.tobytes().hex(),
                               "effects": own[name].effects}
                        for name, col in own_rgb.items() if name in own},
                "wleds": wleds_payload,
                "openrgb": orgb_status,
                "style": analyzer.style, "bpm": analyzer.bpm, "title": title,
                "genre": genre or "", "effects": show.effects,
                "song": song_key, "favorite": show.showing_favorite,
                "cover": cover, "colors": color_index,
                "palette": ["#{:02x}{:02x}{:02x}".format(
                    *(np.clip(c, 0, 1) * 255).astype(int))
                    for c in show.palette],
                "asleep": sleeper.asleep and resting == 0,
                "resting": resting > 0.5,
                "level": ambiente.meter(samples, analyzer.gain),
                "beats": beats,
                "windows": media.status if media else media_error,
                "spotify": sp_status,
            }

            if getattr(cfg, "dev", False):
                fps_actual = 0.0
                if len(frame_times) >= 2:
                    span = frame_times[-1] - frame_times[0]
                    if span > 0:
                        fps_actual = (len(frame_times) - 1) / span
                palette_hex = [
                    "#{:02x}{:02x}{:02x}".format(
                        int(np.clip(c[0] * 255, 0, 255)),
                        int(np.clip(c[1] * 255, 0, 255)),
                        int(np.clip(c[2] * 255, 0, 255)))
                    for c in (show.palette if show.palette is not None else [])
                ]
                evs = list(pending_events)
                pending_events.clear()
                payload["dev"] = {
                    "pid": os.getpid(),
                    "uptime_s": round(now - start_ts, 1),
                    "emit_ts": int(time.time() * 1000),
                    "fps": round(fps_actual, 1),
                    "target_fps": round(FPS, 1),
                    "rate": RATE,
                    "hop": HOP,
                    "window": WINDOW,
                    "analysis_ms": round(analysis_ms, 2),
                    "render_ms": round(render_ms, 2),
                    "send_ms": round(send_ms, 2),
                    "loop_ms": round(loop_ms, 2),
                    "delay_ms": int(cfg.delay_ms),
                    "delay_frames": len(delay),
                    "actual_delay_ms": round(len(delay) / FPS * 1000, 1),
                    "rms_db": round(analyzer.rms_db, 1),
                    "loudness": round(loudness, 3),
                    "brightness_eff": round(brightness, 3),
                    "gain": round(analyzer.gain, 2),
                    "peak": round(float(analyzer.peak), 3),
                    "onset": round(float(analyzer.last_onset), 3),
                    "bpm": round(float(analyzer.bpm), 1),
                    "tempo_conf": round(float(analyzer.tempo_conf), 2),
                    "density": round(float(analyzer.last_density), 2),
                    "bass_ratio": round(float(analyzer.bass_ratio), 2),
                    "centroid": round(float(analyzer.brightness), 2),
                    "style": analyzer.style,
                    "candidate": analyzer._candidate[0],
                    "candidate_n": analyzer._candidate[1],
                    "silent": bool(a["silent"]),
                    "silent_s": round(silent_frames / FPS, 1),
                    "beat": bool(a["beat"]),
                    "bands": [int(np.clip(v * 100, 0, 100))
                              for v in analyzer.last_bands],
                    "src_beats": {k: bool(v["beat"])
                                  for k, v in a["sources"].items()},
                    "src_levels": {k: round(float(v["bass"]), 2)
                                   for k, v in a["sources"].items()},
                    "fade_active": bool(fader.active),
                    "fade_step": fader.step_count,
                    "fade_total": fader.total,
                    "palette": palette_hex,
                    "genre_source": genre_source,
                    "spotify": watcher.stats() if watcher else {
                        "status": spotify_error or "no configurado",
                        "enabled": False, "polls": 0, "errors": 0,
                        "rtt_ms": 0.0, "last_poll_age_s": None,
                        "last_error": "", "current": "", "burst": 0,
                        "expected": "", "genre_source": genre_source,
                    },
                    "media": {
                        "enabled": bool(media_on),
                        "status": media.status if media else media_error,
                        "active": media.active if media else None,
                    },
                    "wleds": [
                        {
                            "id": spec["id"],
                            "name": spec["name"],
                            "host": spec["host"],
                            "port": spec["port"],
                            "leds": spec["leds"],
                            "enabled": spec["enabled"],
                            "mode": spec["mode"],
                            **(wled_clients[spec["id"]].stats()
                               if spec["id"] in wled_clients else {
                                   "packets": 0, "bytes": 0, "errors": 0,
                                   "last_error": "", "last_ms": 0.0}),
                        }
                        for spec in wled_specs
                    ],
                    "openrgb": openrgb.stats() if openrgb else {
                        "status": openrgb_error or "desactivado",
                        "address": cfg.openrgb, "mode": cfg.openrgb_modo,
                        "devices": 0, "packets": 0, "errors": 0,
                        "last_error": "", "last_ms": 0.0,
                    },
                    "events": evs,
                }

            on_frame(rgb, payload)
    finally:
        if openrgb:
            openrgb.close(primary_leds)
        if watcher:
            watcher.stop.set()
        if media:
            media.stop.set()
        for spec in wled_specs:
            client = wled_clients.get(spec["id"])
            if client:
                client.send(np.zeros((spec["leds"], 3), np.uint8))
                client.close()


def serve_gui(args):
    """Modo usado por app.pyw: un cuadro JSON por línea en stdout."""
    faulthandler.enable()
    out, sys.stdout = sys.stdout, sys.stderr    # los mensajes van al registro
    stop = threading.Event()
    state = {"reader": False, "sent": 0.0, "cover": ""}

    def read_commands():
        for line in sys.stdin:
            if line.startswith("brillo "):
                args.brillo = float(line.split()[1])
            elif line.startswith("volbright "):
                args.brillo_volumen = line.split()[1] == "1"
            elif line.startswith("volrange "):
                args.vol_apagado, args.vol_minimo = map(float, line.split()[1:])
            elif line.startswith("gain "):
                args.ganancia = float(line.split()[1])
            elif line.startswith("spotify "):
                args.usar_spotify = line.split()[1] == "1"
            elif line.startswith("dev "):
                args.dev = line.split()[1] == "1"
            elif line.startswith("layouts "):
                args.nuevos_propios = line[8:].strip()
            elif line.startswith("wled_layouts "):
                args.nuevos_wled_propios = line[13:].strip()
            elif line.startswith("groups "):
                args.nuevos_grupos = line[7:].strip()
            elif line.startswith("segments "):
                args.nuevos_segmentos = line[9:].strip()
            elif line.startswith("fade "):
                args.fundido = float(line.split()[1])
            elif line.startswith("media "):
                args.medios_windows = line.split()[1] == "1"
            elif line.startswith("sleep "):
                args.apagar_tras = float(line.split()[1])
            elif line.startswith("palette "):
                args.nueva_paleta = line.split()[1]
            elif line.startswith("pause "):
                args.en_pausa = ambiente.pause_mode(line.split()[1])
            elif line.startswith("speed "):
                args.velocidad = float(line.split()[1])
            elif line.startswith("smooth "):
                args.suavizado = float(line.split()[1])
            elif line.startswith("identify "):
                _, kind, target = line.rstrip("\n").split(" ", 2)
                args.identificar = (kind, target)
            elif line.startswith("colors"):
                args.otros_colores = True
            elif line.startswith("genres"):
                args.releer_generos = True
            elif line.startswith("favorites"):
                args.releer_favoritos = True
            elif line.startswith("poll"):
                args.consultar = True
            elif line.startswith("variations "):
                _, on, sens, longest = line.split()
                args.variaciones = on == "1"
                args.var_sens, args.var_max = float(sens), float(longest)
            elif line.startswith("varpool "):
                args.var_nuevos = line.split(None, 1)[1]
            elif line.startswith("speedrhythm "):
                _, on, slow, fast = line.split()
                args.vel_ritmo = on == "1"
                args.vel_lenta, args.vel_rapida = float(slow), float(fast)
            elif line.startswith("vartest"):
                args.probar_variacion = True
            elif line.startswith("visible "):
                state["interval"] = 0.045 if line.split()[1] == "1" else 0.5
            elif line.startswith("next"):
                args.siguiente = True
            elif line.startswith("stop"):
                break
        stop.set()

    def should_emit():
        # Se lee stdin recién ahora: en Windows, hacerlo antes de cargar las
        # librerías puede colgar el proceso
        if not state["reader"]:
            state["reader"] = True
            threading.Thread(target=read_commands, daemon=True).start()
        now_t = time.monotonic()
        if now_t - state["sent"] > state.get("interval", 0.045):
            state["sent"] = now_t
            return True
        return False

    def on_frame(rgb, info):
        data = {"rgb": rgb.tobytes().hex(), **info}
        # la portada se manda solo cuando cambia
        if data.get("cover") == state["cover"]:
            del data["cover"]
        else:
            state["cover"] = data["cover"]
        out.write(json.dumps(data) + "\n")
        out.flush()

    run(args, on_frame, stop, should_emit=should_emit)


def main():
    p = argparse.ArgumentParser(
        description="SleeveSync: sincroniza luces WLED y OpenRGB con audio")
    p.add_argument("--wled", help="IP/hostname del controlador WLED (varios separados por coma)")
    p.add_argument("--wled-devices", dest="wled_devices", default="",
                   help=argparse.SUPPRESS)
    p.add_argument("--leds", type=int, default=60, help="cantidad de LEDs")
    p.add_argument("--brillo", type=float, default=0.6, help="0.0 a 1.0")
    p.add_argument("--spotify-id", default=os.getenv("SPOTIFY_CLIENT_ID"))
    p.add_argument("--brillo-por-volumen", dest="brillo_volumen",
                   action="store_true", help="atenuar cuando suena bajo")
    p.add_argument("--openrgb", default="",
                   help="servidor OpenRGB, ej. 127.0.0.1:6742")
    p.add_argument("--openrgb-modo", choices=["repetir", "repartir"],
                   default="repetir")
    p.add_argument("--openrgb-excluir", default="", help=argparse.SUPPRESS)
    p.add_argument("--openrgb-propios", default="", help=argparse.SUPPRESS)
    p.add_argument("--listar-openrgb", action="store_true",
                   help="listar dispositivos de OpenRGB")
    p.add_argument("--vol-apagado", type=float, default=-45,
                   help="dB por debajo de los cuales se aplica el brillo mínimo")
    p.add_argument("--vol-minimo", type=float, default=0.0,
                   help="brillo mínimo por volumen, 0.0 a 1.0")
    p.add_argument("--fundido", type=float, default=2.0,
                   help="segundos de transición entre canciones, 0 = desactivada")
    p.add_argument("--ganancia", type=float, default=1.0,
                   help="sensibilidad al sonido, 0.25 a 3.0")
    p.add_argument("--sin-spotify", dest="usar_spotify", action="store_false",
                   help="desactivar consultas a Spotify")
    p.add_argument("--sin-windows", dest="medios_windows",
                   action="store_false",
                   help="desactivar detección multimedia del sistema")
    p.add_argument("--apagar-tras", type=float, default=5,
                   help="minutos de silencio para apagar, 0 = nunca")
    p.add_argument("--generos", default=os.path.join(
        os.path.expanduser("~"), ".luces_generos.json"),
        help="géneros corregidos y efectos por género")
    p.add_argument("--favoritos", default=os.path.join(
        os.path.expanduser("~"), ".luces_favoritos.json"),
        help=argparse.SUPPRESS)
    p.add_argument("--colores", default=os.path.join(
        os.path.expanduser("~"), ".luces_colores.json"), help=argparse.SUPPRESS)
    p.add_argument("--en-pausa", default="apagar", type=ambiente.pause_mode,
                   help="apagar, calido, aurora o el nombre de un efecto")
    p.add_argument("--paleta", default="",
                   help="colores fijos, ej. #ff0000,#00ff00,#0000ff")
    p.add_argument("--velocidad", type=float, default=1.0,
                   help="velocidad de los efectos, 0.25 a 2.0")
    p.add_argument("--suavizado", type=float, default=0.0,
                   help="suavizar cambios bruscos, 0.0 a 1.0")
    p.add_argument("--delay-ms", type=int, default=0,
                   help="retraso de sincronización en ms (ej. Bluetooth)")
    p.add_argument("--variaciones", action="store_true",
                   help="variar los efectos cuando sube el ritmo")
    p.add_argument("--var-sens", type=float, default=0.5,
                   help="sensibilidad de las variaciones, 0.0 a 1.0")
    p.add_argument("--var-max", type=float, default=15,
                   help="duración máxima de una variación, en segundos")
    p.add_argument("--var-efectos", default="",
                   help="qué puede salir en las variaciones, con comas")
    p.add_argument("--vel-ritmo", action="store_true",
                   help="ajustar la velocidad según el ritmo")
    p.add_argument("--vel-lenta", type=float, default=0.7)
    p.add_argument("--vel-rapida", type=float, default=1.4)
    p.add_argument("--mic", action="store_true", help="usar el micrófono")
    p.add_argument("--dispositivo", help='dispositivo de captura, o "App: chrome.exe"')
    p.add_argument("--listar", action="store_true", help="listar dispositivos")
    p.add_argument("--demo", action="store_true", help="audio de prueba")
    p.add_argument("--segmentos", default="",
                   help="ej: 3 o 1-20,21-40,60-41")
    p.add_argument("--grupos", default="", help=argparse.SUPPRESS)
    p.add_argument("--dev", action="store_true", help=argparse.SUPPRESS)
    p.add_argument("--gui", action="store_true", help=argparse.SUPPRESS)
    p.add_argument("--preview", action="store_true", help="vista previa en consola")
    args = p.parse_args()

    if args.listar:
        list_devices()
        return
    if args.listar_openrgb:
        for count, device in salida_openrgb.device_list(args.openrgb):
            print(f"{count}\t{device}")
        return
    if args.gui:
        serve_gui(args)
        return
    if not args.wled and not args.wled_devices and not args.openrgb and not args.preview:
        p.error("indique --wled IP o --openrgb (o use --preview)")
    if args.leds < 1:
        p.error("--leds debe ser 1 o mayor")
    try:
        parse_segments(args.segmentos, args.leds)
    except ValueError as e:
        p.error(str(e))
    if args.preview and os.name == "nt":
        os.system("")       # activa colores ANSI en Windows

    last_style = None

    def on_frame(rgb, info):
        nonlocal last_style
        style = info["style"]
        label = f"{', '.join(info['effects'])} {info['bpm']:.0f} BPM"
        if args.preview:
            preview(rgb, label)
        elif style != last_style:
            print(f"Estilo: {label}")
        last_style = style

    print("Presione Ctrl+C para salir")
    try:
        run(args, on_frame, threading.Event())
    except KeyboardInterrupt:
        print("\nFinalizado.")


if __name__ == "__main__":
    main()
