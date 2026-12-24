"""Envía los colores a OpenRGB (pestaña "SDK Server", puerto 6742)."""
import sys
import threading
import time

import numpy as np

DEFAULT_ADDRESS = "127.0.0.1:6742"


def parse_address(text):
    host, _, port = (text or DEFAULT_ADDRESS).strip().partition(":")
    try:
        return host or "127.0.0.1", int(port or 6742)
    except ValueError:
        raise ValueError(f"Puerto de OpenRGB no válido: {port}") from None


def connect(address):
    from openrgb import OpenRGBClient
    host, port = parse_address(address)
    return OpenRGBClient(host, port, "SleeveSync")


def unique_names(names):
    """'RAM', 'RAM' -> 'RAM', 'RAM #2' (es común tener piezas iguales)."""
    seen, result = {}, []
    for name in names:
        seen[name] = seen.get(name, 0) + 1
        result.append(name if seen[name] == 1 else f"{name} #{seen[name]}")
    return result


def device_list(address):
    """[(cantidad de LEDs, nombre único)]"""
    client = connect(address)
    try:
        names = unique_names([d.name for d in client.devices])
        return [(len(d.leds), n) for d, n in zip(client.devices, names)]
    finally:
        client.disconnect()


_LAYOUT_CACHE = {}


def layout(rgb, counts, split):
    """Colores para cada dispositivo a partir de la tira.

    split=False: cada dispositivo muestra la tira entera (estirada o
    comprimida). split=True: la tira se reparte entre todos, uno tras otro.
    """
    n_rgb = len(rgb)
    key = (n_rgb, tuple(counts), bool(split))
    indices = _LAYOUT_CACHE.get(key)
    if indices is None:
        if len(_LAYOUT_CACHE) > 64:
            _LAYOUT_CACHE.clear()
        total, start, indices = max(sum(counts), 1), 0, []
        for count in counts:
            if split:
                where = (np.arange(count) + start) * n_rgb // total
            else:
                where = np.arange(count) * n_rgb // max(count, 1)
            indices.append(where)
            start += count
        _LAYOUT_CACHE[key] = indices
    return [rgb[where] for where in indices]


def identify(address, name, frames, seconds=2.0):
    """Hace parpadear un dispositivo y lo deja como estaba.

    frames(n, segundos) devuelve los colores de cada paso.
    """
    from openrgb.utils import RGBColor
    client = connect(address)
    try:
        names = unique_names([d.name for d in client.devices])
        dev = next((d for d, n in zip(client.devices, names) if n == name),
                   None)
        if dev is None:
            raise ValueError(name)
        mode, colors = dev.active_mode, list(dev.colors)
        try:
            dev.set_mode("direct")
        except ValueError:
            dev.set_custom_mode()
        start = time.monotonic()
        while (elapsed := time.monotonic() - start) < seconds:
            dev.set_colors([RGBColor(*c) for c in
                            frames(len(dev.leds), elapsed).tolist()], fast=True)
            time.sleep(0.1)
        dev.set_colors(colors, fast=True)
        dev.set_mode(mode)
    finally:
        client.disconnect()


class OpenRgb(threading.Thread):
    """Hilo aparte: un dispositivo lento no frena las luces WLED."""
    INTERVAL = 1 / 30
    REFRESH = 1.0       # reenviar un cuadro igual, por seguridad

    def __init__(self, address, split=False, excluded=()):
        super().__init__(daemon=True)
        from openrgb.utils import RGBColor  # importar en el hilo principal
        self.color = RGBColor
        parse_address(address)
        self.address, self.split = address, split
        self.excluded = set(excluded)
        self.frame, self.own = None, {}
        self.new = threading.Event()
        self.stop = threading.Event()
        self.status = "conectando..."
        self.device_count = 0
        self.packets = 0
        self.errors = 0
        self.last_error = ""
        self.last_send_ms = 0.0
        self.sent = {}          # {dispositivo: (colores, cuándo)}
        self.skipped = 0

    def stats(self):
        return {
            "status": self.status,
            "address": self.address,
            "mode": "repartir" if self.split else "repetir",
            "devices": self.device_count,
            "packets": self.packets,
            "errors": self.errors,
            "last_error": self.last_error,
            "last_ms": round(self.last_send_ms, 2),
        }

    def send(self, rgb, own=None):
        """own: {dispositivo: cuadro} para los que tienen diseño propio."""
        self.frame, self.own = rgb, own or {}
        self.new.set()

    def close(self, leds):
        """Apaga los dispositivos y desconecta."""
        self.frame = np.zeros((leds, 3), np.uint8)
        self.own = {name: self.frame for name in self.own}
        self.stop.set()
        self.new.set()
        self.join(timeout=2)

    def prepare(self):
        client = connect(self.address)
        devices = []
        names = unique_names([d.name for d in client.devices])
        for dev, name in zip(client.devices, names):
            if name in self.excluded or not dev.leds:
                continue
            try:
                try:
                    dev.set_mode("direct")
                except ValueError:      # no tiene "Direct"
                    dev.set_custom_mode()
                devices.append((name, dev))
            except Exception as e:
                self.errors += 1
                self.last_error = f"{dev.name}: {e}"
                print(f"[OpenRGB] {dev.name}: {e}", file=sys.stderr)
        self.device_count = len(devices)
        self.status = (f"{len(devices)} dispositivo(s)" if devices
                       else "conectado, sin dispositivos con LEDs")
        return client, devices

    def write(self, devices):
        t0 = time.perf_counter()
        frame, own = self.frame, self.own
        # el reparto de la tira solo cuenta a los que la copian
        copies = [(n, d) for n, d in devices if n not in own]
        frames = dict(zip(
            (n for n, _ in copies),
            layout(frame, [len(d.leds) for _, d in copies], self.split)))
        now, sent_any = time.monotonic(), False
        for name, dev in devices:
            colors = (frames[name] if name in frames
                      else layout(own[name], [len(dev.leds)], False)[0])
            data = colors.tobytes()
            old = self.sent.get(name)
            # en silencio o con luz fija no cambia: no convertir ni enviar
            if old and old[0] == data and now - old[1] < self.REFRESH:
                self.skipped += 1
                continue
            dev.set_colors([self.color(*c) for c in colors.tolist()],
                           fast=True)
            self.sent[name] = (data, now)
            sent_any = True
        if not sent_any:
            return
        self.packets += 1
        self.last_send_ms = (time.perf_counter() - t0) * 1000

    def run(self):
        client, devices = None, []
        while not self.stop.is_set():
            try:
                if client is None:
                    client, devices = self.prepare()
                    self.sent.clear()
                if self.new.wait(0.5):
                    self.new.clear()
                    self.write(devices)
                    self.stop.wait(self.INTERVAL)
            except Exception as e:      # OpenRGB cerrado o reiniciado
                self.status = "sin conexión (¿está activo el SDK Server?)"
                self.device_count = 0
                self.errors += 1
                self.last_error = str(e)[:120]
                print(f"[OpenRGB] {e}", file=sys.stderr)
                client, devices = None, []
                self.stop.wait(3)
        if client is not None:
            try:
                self.write(devices)     # el último cuadro es negro
                client.disconnect()
            except Exception as e:
                print(f"[OpenRGB] {e}", file=sys.stderr)
