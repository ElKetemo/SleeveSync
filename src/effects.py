"""Efectos, paletas, géneros y reparto por segmentos."""
import colorsys
import copy
import hashlib
import io
import json
import traceback
import unicodedata

import numpy as np

import variations

FPS = 44100 / 1024
SPEED = 1.0             # velocidad de los efectos (la cambia el deslizador)


def set_speed(value):
    global SPEED
    SPEED = float(min(2.0, max(0.25, value)))


def _copy_state(value):
    """Copia rápida de lo que un efecto guarda entre cuadros."""
    if isinstance(value, np.ndarray):
        return value.copy()
    if isinstance(value, list):
        return [_copy_state(v) for v in value]
    if isinstance(value, dict):
        return {k: _copy_state(v) for k, v in value.items()}
    return value


# ---------------------------------------------------------------- Colores
def seeded(key):
    digest = hashlib.sha256(key.encode()).digest()
    return np.random.default_rng(int.from_bytes(digest[:8], "big"))


def palette_from_seed(rng):
    base = rng.random()
    step = rng.choice([0.08, 0.17, 0.33, 0.5])
    return np.array([colorsys.hsv_to_rgb((base + i * step) % 1, 0.95, 1)
                     for i in range(4)])


def palette_from_cover(data):
    """4 colores vivos y distintos de la portada; None si es casi gris."""
    from PIL import Image
    img = Image.open(io.BytesIO(data)).convert("RGB").resize((64, 64))
    q = img.quantize(colors=12)
    pal = q.getpalette()
    scored = []
    for count, idx in q.getcolors():
        r, g, b = (c / 255 for c in pal[idx * 3:idx * 3 + 3])
        h, s, v = colorsys.rgb_to_hsv(r, g, b)
        if s > 0.25 and v > 0.2:
            scored.append((count * s * v, h, s))
    hues = []
    for _, h, s in sorted(scored, reverse=True):
        if all(min(abs(h - o), 1 - abs(h - o)) > 0.06 for o, _ in hues):
            hues.append((h, s))
    if not hues:
        return None
    base = hues[0][0]
    for extra in (0.08, -0.08, 0.5):
        if len(hues) >= 4:
            break
        hues.append(((base + extra) % 1, 0.9))
    return np.array([colorsys.hsv_to_rgb(h, max(s, 0.75), 1)
                     for h, s in hues[:4]])


COLOR_VARIANTS = 8


def palette_variant(palette, key, index):
    """Otras combinaciones para una canción. La 0 es la original."""
    index %= COLOR_VARIANTS
    if index == 0:
        return palette
    hues = [colorsys.rgb_to_hsv(*color)[0] for color in palette]

    def make(values):
        return np.array([colorsys.hsv_to_rgb(h % 1, 0.95, 1) for h in values])

    if index <= 3:          # tonos de uno solo de los colores de la portada
        base = hues[index - 1]
        return make([base, base + 0.06, base - 0.06, base + 0.11])
    if index == 4:          # los opuestos
        return make([h + 0.5 for h in hues])
    return palette_from_seed(seeded(f"{key}|color{index}"))


# ---------------------------------------------------------------- Géneros
# El orden importa: "latin urban" es urbano, "latin pop" es latino
GENRES = [
    ("metal", ["metal"]),
    ("reggaeton", ["reggaeton", "dembow", "perreo"]),
    ("urbano", ["urban", "hip-hop", "hip hop", "rap", "trap", "drill"]),
    ("electronica", ["electro", "dance", "house", "techno", "edm", "trance",
                     "dubstep", "drum and bass"]),
    ("cumbia", ["cumbia", "cuarteto"]),
    ("latino", ["latin", "salsa", "bachata", "tropical",
                "merengue", "regional", "tango", "folklor"]),
    ("rock", ["rock", "punk", "grunge", "alternative", "indie"]),
    ("soul", ["r&b", "soul", "funk", "reggae", "disco"]),
    ("jazz", ["jazz", "blues", "swing"]),
    ("clasica", ["classical", "opera", "orchestra"]),
    ("suave", ["ambient", "new age", "lo-fi",
               "soundtrack", "singer", "acoustic", "instrumental"]),
    ("pop", ["pop"]),
]

GENRE_POOLS = {
    "urbano": ["golpe", "pulso", "vumetro", "bloques", "latido", "relleno",
               "explosion", "choque", "alternado", "ecualizador",
        "barrido", "martillo", "sectores", "zigzag", "diana",
        "vumetro_centro", "picos"],
    "electronica": ["golpe", "persecucion", "scanner", "explosion", "chispas",
                    "arcoiris", "choque", "ecualizador", "alternado", "rio",
        "plasma", "turbina", "zigzag", "espectro", "meteoros",
        "diana", "orbitas", "helice", "martillo"],
    "latino": ["ping_pong", "arcoiris", "bloques", "persecucion", "rio",
               "latido", "relleno", "ondas", "choque",
        "confeti", "barrido", "rebote", "caleidoscopio", "carrera",
        "serpiente", "mosaico"],
    "rock": ["fuego", "vumetro", "explosion", "chispas", "cometas",
             "scanner", "ecualizador", "latido",
        "volcan", "martillo", "picos", "meteoros", "turbina",
        "vumetro_centro"],
    "soul": ["ondas", "rio", "cometas", "ping_pong", "respiracion",
             "pulso", "aurora", "lluvia",
        "marea", "helice", "nebulosa", "atardecer", "orbitas",
        "degradado"],
    "suave": ["ambiente", "aurora", "respiracion", "estrellas", "lluvia",
              "ondas",
        "atardecer", "luciernagas", "velas", "nebulosa", "luz_fija",
        "marea"],
    "pop": ["arcoiris", "relleno", "ping_pong", "cometas", "pulso",
            "bloques", "latido", "estrellas", "rio",
        "confeti", "caleidoscopio", "rebote", "serpiente", "mosaico",
        "degradado", "barrido", "carrera"],
}
GENRE_POOLS.update({
    "metal": ["fuego", "volcan", "martillo", "picos", "explosion", "meteoros",
              "turbina", "choque", "vumetro", "chispas", "zigzag"],
    "reggaeton": ["golpe", "latido", "pulso", "bloques", "relleno", "sectores",
                  "vumetro_centro", "diana", "rebote", "alternado", "choque"],
    "cumbia": ["ping_pong", "carrera", "serpiente", "confeti", "mosaico",
               "arcoiris", "barrido", "rebote", "caleidoscopio", "latido"],
    "jazz": ["ondas", "marea", "nebulosa", "atardecer", "luciernagas",
             "helice", "orbitas", "degradado", "rio", "cometas"],
    "clasica": ["aurora", "respiracion", "estrellas", "atardecer", "marea",
                "nebulosa", "degradado", "velas", "ambiente"],
})
# si ningún grupo tiene marcado el género nuevo, vale el que lo incluía antes
PARENT_GENRE = {"metal": "rock", "reggaeton": "urbano", "cumbia": "latino",
                "jazz": "suave", "clasica": "suave"}
custom_pools = {}       # {género: efectos elegidos por el usuario}
# ---------------------------------------------------------------- Grupos
NO_GENRE = "sin género"
GENRE_KEYS = [name for name, _ in GENRES] + [NO_GENRE]
# Grupos iniciales; en la interfaz se pueden editar y crear otros.
# "genres": géneros en los que "Automático" usa ese grupo.
# Efectos con destellos fuertes: nunca se eligen solos
FLASH_EFFECTS = ["estrobo", "estrobo_color", "relampago", "sirena", "camaras"]
DEFAULT_GROUPS = {
    "Suaves": ["ambiente", "respiracion", "aurora", "estrellas", "ondas",
               "lluvia", "atardecer", "luciernagas", "velas", "nebulosa",
               "luz_fija", "marea"],
    "Golpes": ["golpe", "latido", "pulso", "explosion", "relleno", "choque",
               "bloques", "barrido", "martillo", "sectores", "zigzag",
               "diana"],
    "Movimiento": ["cometas", "persecucion", "scanner", "ping_pong", "rio",
                   "lluvia", "serpiente", "meteoros", "rebote", "helice",
                   "orbitas", "carrera", "marea"],
    "Energía": ["chispas", "fuego", "explosion", "alternado", "vumetro",
                "ecualizador", "plasma", "volcan", "turbina", "espectro",
                "vumetro_centro", "picos"],
    "Color": ["arcoiris", "bloques", "relleno", "aurora", "ondas",
              "caleidoscopio", "confeti", "degradado", "mosaico"],
    "Destellos": FLASH_EFFECTS,
}
# Lo que ya traía la versión anterior (para sumar lo nuevo a grupos guardados)
OLD_EFFECTS = {
    "ambiente", "pulso", "chispas", "cometas", "vumetro", "respiracion",
    "persecucion", "arcoiris", "latido", "ping_pong", "lluvia", "fuego",
    "ecualizador", "ondas", "relleno", "bloques", "estrellas", "explosion",
    "scanner", "choque", "aurora", "rio", "alternado", "golpe"}


def upgrade_groups(groups):
    """Suma los efectos nuevos a los grupos de fábrica que sigan existiendo."""
    for name, effects in DEFAULT_GROUPS.items():
        if name in groups:
            groups[name]["effects"] += [
                e for e in effects
                if e not in OLD_EFFECTS and e not in groups[name]["effects"]]
        elif name == "Destellos":
            groups[name] = {"effects": list(effects), "genres": []}
    return groups


def default_groups():
    return {name: {"effects": list(effects), "genres": []}
            for name, effects in DEFAULT_GROUPS.items()}


def genre_category(name):
    text = unicodedata.normalize("NFKD", name or "").lower()
    # sin tildes: "Reggaetón" no debe leerse como "reggae"
    text = "".join(c for c in text if not unicodedata.combining(c))
    for category, words in GENRES:
        if any(w in text for w in words):
            return category
    return None


# ---------------------------------------------------------------- Efectos
class Show:
    """Un tramo de LEDs. Cada canción le da dirección, velocidad y simetría."""

    def __init__(self, n):
        self.n = n
        self.pos = np.linspace(0, 1, n, endpoint=False)
        self.pos_mirror = np.abs(self.pos - 0.5) * 2
        self._band_x_cache = {}
        self.new_song("inicio", palette_from_seed(seeded("inicio")))

    def _band_x(self, length):
        x = self._band_x_cache.get(length)
        if x is None:
            x = np.linspace(0, 1, length)
            self._band_x_cache[length] = x
        return x

    step = 1.0          # cuánto avanza un contador por cuadro

    def clone(self):
        """Copia liviana para seguir animando lo anterior en un fundido."""
        other = copy.copy(self)     # posiciones y cachés se comparten
        other.canvas = self.canvas.copy()
        other.mem = _copy_state(self.mem)
        bits = type(self.rng.bit_generator)()
        bits.state = self.rng.bit_generator.state
        other.rng = np.random.Generator(bits)
        return other

    def new_song(self, key, palette):
        rng = self.rng = seeded(key)
        self.palette = palette
        self.direction = int(rng.choice([-1, 1]))
        self.speed = rng.uniform(0.7, 1.4)
        self.mirror = bool(rng.integers(2))
        self.waves = int(rng.integers(1, 4))
        self.phase = 0.0
        self.beat_count = 0
        self.canvas = np.zeros((self.n, 3))
        self.effect = None
        self.mem = {}

    def color(self, x):
        """Degradado circular por la paleta; x puede ser escalar o vector."""
        pal = self.palette
        n_pal = len(pal)
        x = np.asarray(x) % 1.0 * n_pal
        i = x.astype(int) % n_pal
        f = (x - np.floor(x))[..., None]
        j = (i + 1) % n_pal
        return pal[i] * (1 - f) + pal[j] * f

    def fade(self, factor):
        # más rápido = estelas más cortas; más lento = más largas
        self.canvas *= factor ** self.step

    def add(self, level, colors):
        """Pinta donde supere lo que ya hay. level: vector de 0 a 1."""
        self.canvas = np.maximum(self.canvas,
                                 np.asarray(level)[..., None] * colors)

    def dot(self, center, width):
        return np.exp(-((self.pos - center) / max(width, 0.7 / self.n)) ** 2)

    def render(self, a, effect, bpm):
        if effect != self.effect:
            self.effect, self.mem = effect, {}
        self.tempo = (bpm or 110) / 120
        self.step = SPEED
        self.dt = SPEED / FPS
        self.phase += self.dt * self.speed * self.direction * self.tempo * 0.15
        self.p = self.pos_mirror if self.mirror else self.pos
        if a["silent"]:
            glow = 0.06 + 0.04 * np.sin(self.phase * 8)
            self.canvas = self.color(self.p + self.phase) * glow
            return self.canvas
        if a["beat"]:
            self.beat_count += 1
        EFFECTS[effect](self, a)
        return np.clip(self.canvas, 0, 1)

    # ------------------------------------------------------------ catálogo
    def fx_golpe(self, a):
        """Todo el tramo se enciende con cada golpe y se apaga suave."""
        if a["beat"]:
            self.canvas[:] = self.color(self.beat_count / 8 + self.pos * 0.2)
        else:
            self.fade(0.82)

    def fx_ambiente(self, a):
        wave = 0.5 + 0.5 * np.sin(
            2 * np.pi * (self.p * self.waves - self.phase * 3))
        level = (0.15 + 0.85 * a["mid"]) * (0.3 + 0.7 * wave)
        target = self.color(self.p * 0.5 + self.phase) * level[:, None]
        self.canvas += 0.12 * (target - self.canvas)

    def fx_pulso(self, a):
        self.fade(0.80)
        pulses = self.mem.setdefault("pulses", [])
        if a["beat"]:
            pulses.append([0.0, self.beat_count / 4])
        center = np.abs(self.pos - 0.5) * 2
        for p in pulses:
            p[0] += self.dt * 2.2 * self.tempo * self.speed
            self.add(np.exp(-((center - p[0]) / 0.09) ** 2), self.color(p[1]))
        pulses[:] = [p for p in pulses if p[0] < 1.3]
        self.add((center < a["bass"] * 0.45) * 0.7, self.color(self.phase))

    def fx_chispas(self, a):
        self.fade(0.72)
        count = int(self.n * (0.01 + 0.06 * a["high"]))
        if a["beat"]:
            count += self.n // 8
        idx = self.rng.integers(0, self.n, count)
        self.canvas[idx] = self.color(self.rng.random(count))
        self.add(np.full(self.n, a["bass"] * 0.35),
                 self.color(self.p + self.phase))

    def fx_cometas(self, a):
        self.fade(0.78)
        b = a["bands"]
        level = np.interp(self.p, np.linspace(0, 1, len(b)), b) ** 2
        self.add(level, self.color(self.p + self.phase))
        for k in range(self.waves + 1):
            head = (self.phase * 4 + k / (self.waves + 1)) % 1
            self.canvas[int(head * self.n)] = self.color(
                k / 4 + self.beat_count / 8)

    def fx_vumetro(self, a):
        self.fade(0.70)
        self.add(self.p < min(1.0, a["bass"] * 1.1),
                 self.color(self.p * 0.7 + self.phase))

    def fx_respiracion(self, a):
        glow = 1.0 if a["beat"] else self.mem.get("glow", 0.0) * 0.93 ** self.step
        self.mem["glow"] = glow
        level = 0.12 + 0.45 * a["mid"] + 0.4 * glow
        target = self.color(self.phase + self.pos * 0.15) * level
        self.canvas += 0.2 * (target - self.canvas)

    def fx_persecucion(self, a):
        if a["beat"]:
            self.mem["shift"] = self.mem.get("shift", 0) + self.direction
        block = max(1, self.n // 12)
        step = (np.arange(self.n) // block + self.mem.get("shift", 0)) % 3
        self.fade(0.6)
        self.add((step == 0) * (0.35 + 0.65 * a["mid"]),
                 self.color(self.p + self.phase))

    def fx_arcoiris(self, a):
        level = 0.3 + 0.7 * a["bass"]
        self.canvas = self.color(self.p * self.waves + self.phase * 5) * level

    def fx_latido(self, a):
        t = 0.0 if a["beat"] else self.mem.get("t", 9.0) + self.dt
        self.mem["t"] = t
        level = np.exp(-t * 14) + 0.7 * np.exp(-((t - 0.18) / 0.05) ** 2)
        shape = 1 - 0.6 * np.abs(self.pos - 0.5) * 2
        target = self.color(self.beat_count / 4 + self.pos * 0.2)
        self.canvas = target * np.clip(0.08 + level * shape, 0, 1)[:, None]

    def fx_ping_pong(self, a):
        self.fade(0.75)
        self.mem["t"] = self.mem.get("t", 0.0) + self.dt * self.tempo * 2
        x = 1 - abs(self.mem["t"] % 2 - 1)
        for k, center in enumerate([x] + ([1 - x] if self.mirror else [])):
            self.add(self.dot(center, 0.02 + 0.08 * a["bass"]),
                     self.color(self.beat_count / 8 + k / 2))

    def fx_lluvia(self, a):
        drops = self.mem.setdefault("drops", [])
        if self.rng.random() < 0.08 + 0.3 * a["high"] or a["beat"]:
            drops.append([0.0, self.rng.uniform(0.4, 1.1), self.rng.random()])
        self.fade(0.82)
        for d in drops:
            d[0] += self.dt * d[1] * self.speed
            x = d[0] if self.direction > 0 else 1 - d[0]
            self.add(self.dot(x, 0.015), self.color(d[2]))
        drops[:] = [d for d in drops if d[0] < 1]

    def fx_fuego(self, a):
        heat = self.mem.setdefault("heat", np.zeros(self.n))
        heat *= self.rng.uniform(0.86, 0.98, self.n) ** self.step
        heat[1:] = 0.55 * heat[1:] + 0.45 * heat[:-1]
        base = max(1, self.n // 10)
        heat[:base] += self.rng.random(base) * (0.15 + 0.7 * a["bass"])
        if a["beat"]:
            heat[:base * 2] += 0.5
        np.clip(heat, 0, 1.2, out=heat)
        h = heat[::self.direction]
        colors = self.color(0.02 + h * 0.3 + self.phase)
        self.canvas = colors * np.clip(h * 1.4, 0, 1)[:, None]

    def fx_ecualizador(self, a):
        blocks = min(8, self.n, len(a["bands"]))
        which = (self.p * blocks).astype(int).clip(0, blocks - 1)
        levels = np.array([x.max() for x in np.array_split(a["bands"], blocks)])
        self.fade(0.75)
        self.add(levels[which] ** 2, self.color(which / blocks + self.phase))

    def fx_ondas(self, a):
        x = 2 * np.pi * self.p
        wave = (np.sin(x * (self.waves + 1) - self.phase * 25)
                + np.sin(x * (self.waves + 2.5) + self.phase * 18)) / 4 + 0.5
        level = wave ** 2 * (0.3 + 0.7 * a["mid"])
        self.canvas = self.color(wave * 0.6 + self.phase) * level[:, None]

    def fx_relleno(self, a):
        if a["beat"] and self.mem.get("x", 1.0) >= 1.0:
            self.mem.update(x=0.0, hue=self.beat_count / 4)
        x = self.mem.get("x", 1.0)
        if x < 1.0:
            x += self.dt * 3 * self.tempo
            self.mem["x"] = x
            pos = self.pos if self.direction > 0 else 1 - self.pos
            self.canvas[pos <= x] = self.color(self.mem["hue"]) * 0.9
        else:
            self.fade(0.985)

    def fx_bloques(self, a):
        count = max(1, min(self.n, 3 + self.waves * 2))
        if a["beat"] or "hues" not in self.mem:
            self.mem["hues"] = self.rng.random(count)
            self.mem["glow"] = 1.0
        self.mem["glow"] *= 0.92 ** self.step
        which = (self.pos * count).astype(int)
        self.canvas = self.color(self.mem["hues"][which]) * (
            0.25 + 0.75 * self.mem["glow"])

    def fx_estrellas(self, a):
        self.fade(0.94)
        if self.rng.random() < 0.25 + a["high"] or a["beat"]:
            i = self.rng.integers(0, self.n, max(1, self.n // 40))
            self.canvas[i] = self.color(self.rng.random(len(i)))
        self.add(np.full(self.n, 0.06 + 0.1 * a["mid"]),
                 self.color(self.p * 0.3 + self.phase))

    def fx_explosion(self, a):
        booms = self.mem.setdefault("booms", [])
        if a["beat"]:
            booms.append([self.rng.random(), 0.0, self.rng.random()])
        self.fade(0.80)
        for b in booms:
            b[1] += self.dt * 0.9 * self.speed
            ring = np.exp(-((np.abs(self.pos - b[0]) - b[1]) / 0.035) ** 2)
            self.add(ring * max(0, 1 - b[1] * 2), self.color(b[2]))
        booms[:] = [b for b in booms if b[1] < 0.5]

    def fx_scanner(self, a):
        self.fade(0.82)
        x = 0.5 + 0.5 * np.sin(self.phase * 30)
        self.add(self.dot(x, 0.04 + 0.06 * a["bass"]),
                 self.color(self.beat_count / 8))

    def fx_choque(self, a):
        x = self.mem.get("x", 1.0)
        if a["beat"] and x >= 0.5:
            x = 0.0
            self.mem["hue"] = self.beat_count / 4
        x += self.dt * 1.4 * self.tempo
        self.mem["x"] = x
        self.fade(0.78)
        hue = self.mem.get("hue", 0.0)
        if x < 0.5:
            self.add(self.dot(x, 0.03), self.color(hue))
            self.add(self.dot(1 - x, 0.03), self.color(hue + 0.25))
        elif x < 0.65:
            self.add(self.dot(0.5, 0.15) * (0.65 - x) / 0.15,
                     self.color(hue + 0.5))

    def fx_aurora(self, a):
        x = 2 * np.pi * self.pos
        n1 = np.sin(x * 1.3 + self.phase * 9) * np.sin(x * 2.1 - self.phase * 5)
        n2 = np.sin(x * 0.7 - self.phase * 4)
        level = (0.55 + 0.45 * n1) * (0.35 + 0.65 * a["mid"])
        target = self.color(self.pos * 0.4 + n2 * 0.25) * level[:, None]
        self.canvas += 0.08 * (target - self.canvas)

    def fx_rio(self, a):
        """El sonido nace en un extremo (o el centro) y fluye."""
        half = (self.n + 1) // 2 if self.mirror else self.n
        flow = self.mem.setdefault("flow", np.zeros((half, 3)))
        flow[1:] = flow[:-1].copy()
        level = 1.0 if a["beat"] else a["bass"] ** 2
        flow[0] = self.color(self.phase * 3 + a["high"] * 0.5) * level
        if self.mirror:
            full = np.concatenate([flow[::-1], flow])
            start = (len(full) - self.n) // 2
            self.canvas = full[start:start + self.n].copy()
        else:
            self.canvas = flow[::self.direction].copy()

    def fx_alternado(self, a):
        block = max(1, self.n // 16)
        group = (np.arange(self.n) // block + self.beat_count) % 2
        level = np.where(group == 0, 0.35 + 0.65 * a["bass"], 0.12)
        target = self.color(group * 0.5 + self.phase) * level[:, None]
        self.canvas += 0.5 * (target - self.canvas)

    # ---------------------------------------------------- destellos
    def strobe(self, a, period, colors, length=0.3):
        """Ráfaga de destellos tras cada golpe."""
        t = 0 if a["beat"] else self.mem.get("t", 999) + self.step
        self.mem["t"] = t
        self.canvas = np.zeros((self.n, 3))
        if t < FPS * length and t % period < period // 2:
            self.canvas[:] = colors

    def fx_estrobo(self, a):
        self.strobe(a, 4, np.ones(3))

    def fx_estrobo_color(self, a):
        self.strobe(a, 4, self.color(self.beat_count / 4))

    def fx_relampago(self, a):
        self.fade(0.65)
        if a["beat"]:
            self.mem["left"] = 8
            self.mem["zone"] = (self.rng.random(), self.rng.uniform(0.15, 0.45))
        if self.mem.get("left", 0) > 0:
            self.mem["left"] -= self.step
            if self.rng.random() < 0.55:
                center, width = self.mem["zone"]
                white = 0.4 * self.color(self.phase) + 0.6
                self.add(self.dot(center, width), white)

    def fx_sirena(self, a):
        """Las dos mitades se turnan con doble destello."""
        if a["beat"]:
            self.mem["t"] = 0
        t = self.mem.get("t", 0)
        self.mem["t"] = t + self.step
        side = (t // 12) % 2
        on = t % 6 < 3
        half = (self.pos >= 0.5) == bool(side)
        self.canvas = (half * on)[:, None] * self.color(side / 2)

    def fx_camaras(self, a):
        self.fade(0.6)
        count = max(1, self.n // 25) * (3 if a["beat"] else 1)
        if a["beat"] or self.rng.random() < 0.3 * a["high"]:
            self.canvas[self.rng.integers(0, self.n, count)] = 1.0
        self.add(np.full(self.n, 0.05 + 0.15 * a["mid"]),
                 self.color(self.p * 0.3 + self.phase))

    # ---------------------------------------------------- golpes
    def fx_barrido(self, a):
        """Cada golpe pinta la tira de un color nuevo, alternando el lado."""
        if a["beat"]:
            self.mem.update(x=0.0, k=self.beat_count)
        x = self.mem.get("x", 1.0) + self.dt * 5 * self.tempo
        self.mem["x"] = x
        k = self.mem.get("k", 0)
        pos = self.pos if k % 2 else 1 - self.pos
        if x < 1.2:
            self.canvas[pos <= x] = self.color(k / 5)
        else:
            self.fade(0.97)

    def fx_martillo(self, a):
        """Dos bloques caen desde las puntas y chocan en el centro."""
        t = 0.0 if a["beat"] else self.mem.get("t", 9.0) + self.dt * self.tempo
        self.mem["t"] = t
        edge = np.minimum(self.pos, 1 - self.pos) * 2
        self.fade(0.75)
        hue = self.color(self.beat_count / 6)
        if t < 0.15:
            self.add(edge <= (t / 0.15) ** 2, hue)
        elif t < 0.22:
            self.canvas[:] = hue * 0.4 + 0.6

    def fx_sectores(self, a):
        count = max(1, min(self.n, 6))
        which = (self.pos * count).astype(int)
        self.fade(0.86)
        if a["beat"]:
            step = int(self.rng.integers(1, max(2, count)))
            self.mem["on"] = (self.mem.get("on", 0) + step) % count
            self.add(which == self.mem["on"], self.color(self.beat_count / 5))
        self.add((which == self.mem.get("on", 0)) * a["bass"] * 0.7,
                 self.color(self.beat_count / 5))

    def fx_zigzag(self, a):
        if a["beat"]:
            self.mem["flip"] = not self.mem.get("flip", False)
        size = max(1, self.n // 10)
        odd = (np.arange(self.n) // size) % 2 == int(self.mem.get("flip", 0))
        level = np.where(odd, 0.25 + 0.75 * a["bass"], 0.0)
        self.fade(0.65)
        self.add(level, self.color(self.p + self.phase * 2))

    def fx_diana(self, a):
        """Anillos concéntricos que avanzan un paso con cada golpe."""
        if a["beat"]:
            self.mem["k"] = self.mem.get("k", 0) + 1
        k = self.mem.get("k", 0)
        ring = (np.abs(self.pos - 0.5) * 10).astype(int)
        level = np.where((ring - k) % 2 == 0, 1.0, 0.12)
        self.canvas = self.color((ring - k) / 6) * (
            level * (0.35 + 0.65 * a["bass"]))[:, None]

    # ---------------------------------------------------- movimiento
    def fx_serpiente(self, a):
        head = self.mem.get("x", 0.0)
        head += self.dt * (0.25 + 0.6 * a["bass"]) * self.tempo
        self.mem["x"] = head
        behind = ((head - self.pos) * self.direction
                  if self.direction > 0 else (self.pos - (1 - head))) % 1
        level = np.clip(1 - behind / 0.35, 0, 1)
        self.canvas = self.color(behind + self.phase) * level[:, None]
        food = self.mem.get("food", 0.5)
        if a["beat"] and self.beat_count % 4 == 0:
            food = self.mem["food"] = self.rng.random()
        self.add(self.dot(food, 0.01), np.ones(3))

    def fx_meteoros(self, a):
        items = self.mem.setdefault("items", [])
        if a["beat"] and len(items) < 8:
            items.append([0.0, self.rng.uniform(0.7, 1.4), self.rng.random()])
        self.canvas *= self.rng.uniform(0.65, 0.95, (self.n, 1))
        for m in items:
            m[0] += self.dt * m[1] * self.tempo
            x = m[0] if self.direction > 0 else 1 - m[0]
            self.add(self.dot(x, 0.02), self.color(m[2]))
        items[:] = [m for m in items if m[0] < 1.1]

    def fx_rebote(self, a):
        """Pelotas con gravedad; cada golpe las vuelve a lanzar."""
        balls = self.mem.setdefault("balls", [[0.0, 0.0] for _ in range(3)])
        self.fade(0.6)
        if a["beat"]:
            ball = balls[self.beat_count % len(balls)]
            ball[1] = 1.0 + 0.9 * a["bass"]
        for k, ball in enumerate(balls):
            ball[1] -= self.dt * 2.6
            ball[0] += ball[1] * self.dt
            if ball[0] < 0:
                ball[0], ball[1] = 0.0, -ball[1] * 0.75
            ball[0] = min(ball[0], 1.0)
            x = ball[0] if self.direction > 0 else 1 - ball[0]
            self.add(self.dot(x, 0.018), self.color(k / 3 + self.phase))

    def fx_helice(self, a):
        x = 2 * np.pi * self.pos * (self.waves + 1) - self.phase * 30
        self.fade(0.5)
        for k in range(2):
            strand = np.clip(np.sin(x + k * np.pi), 0, 1) ** 3
            self.add(strand * (0.35 + 0.65 * a["mid"]),
                     self.color(k / 2 + self.phase))

    def fx_orbitas(self, a):
        self.fade(0.82)
        if a["beat"]:
            self.mem["kick"] = 1.0
        kick = self.mem["kick"] = self.mem.get("kick", 0.0) * 0.9
        t = self.mem["t"] = self.mem.get("t", 0.0) + self.dt * (1 + 3 * kick)
        for k in range(4):
            x = (self.direction * t * (0.12 + 0.09 * k) + k / 4) % 1
            self.add(self.dot(x, 0.012 + 0.008 * k), self.color(k / 4))

    def fx_carrera(self, a):
        cars = self.mem.setdefault("cars", [0.0, 0.5])
        self.fade(0.8)
        for k, level in enumerate((a["bass"], a["high"])):
            cars[k] = (cars[k] + self.dt * (0.1 + 0.9 * level)) % 1
            x = cars[k] if self.direction > 0 else 1 - cars[k]
            self.add(self.dot(x, 0.02), self.color(k / 2 + self.beat_count / 16))

    def fx_marea(self, a):
        """El nivel sube y baja como el agua, con espuma en la orilla."""
        level = self.mem.get("level", 0.0)
        level += 0.12 * (a["bass"] - level)
        self.mem["level"] = level
        shore = level * 0.9 + 0.05 * np.sin(self.phase * 25)
        pos = self.p if self.direction > 0 else 1 - self.p
        water = (pos <= shore) * (0.4 + 0.25 * np.sin(pos * 18 - self.phase * 40))
        self.canvas = self.color(pos * 0.3 + self.phase) * water[:, None]
        self.add(np.exp(-((pos - shore) / 0.025) ** 2), np.ones(3))

    # ---------------------------------------------------- energía
    def fx_plasma(self, a):
        x = 2 * np.pi * self.p
        t = self.mem["t"] = (self.mem.get("t", 0.0)
                             + self.dt * (1 + 5 * a["bass"]))
        v = (np.sin(x * 2 + t) + np.sin(x * 3.7 - t * 1.3)
             + np.sin(x * 5.1 + t * 0.7)) / 3
        level = 0.25 + 0.75 * np.abs(v)
        self.canvas = self.color(v + self.phase) * level[:, None]

    def fx_volcan(self, a):
        sparks = self.mem.setdefault("sparks", [])
        if a["beat"]:
            sparks.extend([0.0, self.rng.uniform(0.5, 1.6), self.rng.random()]
                          for _ in range(6))
        del sparks[:-30]
        self.fade(0.7)
        for s in sparks:
            s[1] -= self.dt * 1.8
            s[0] += s[1] * self.dt
            x = s[0] if self.direction > 0 else 1 - s[0]
            self.add(self.dot(x, 0.01), self.color(s[2] * 0.3))
        sparks[:] = [s for s in sparks if s[0] >= 0]
        base = self.pos if self.direction > 0 else 1 - self.pos
        self.add(np.clip(1 - base / 0.15, 0, 1) * a["bass"],
                 self.color(self.phase))

    def fx_turbina(self, a):
        speed = self.mem.get("speed", 0.2)
        speed += 0.05 * (0.2 + 2.5 * a["bass"] - speed)
        t = self.mem["t"] = self.mem.get("t", 0.0) + self.dt * speed
        self.mem["speed"] = speed
        blade = (self.pos * (self.waves + 2) - t * self.direction * 2) % 1
        self.canvas = self.color(self.pos * 0.3 + self.phase) * (
            blade ** 3)[:, None]

    def fx_espectro(self, a):
        """Graves a un lado y agudos al otro, con un color por frecuencia."""
        b = a["bands"]
        level = np.interp(self.p, self._band_x(len(b)), b) ** 1.5
        self.fade(0.7)
        self.add(level, self.color(self.p * 0.75 + self.phase * 0.3))

    def fx_vumetro_centro(self, a):
        """Crece desde el centro y deja marcado el pico."""
        center = np.abs(self.pos - 0.5) * 2
        level = min(1.0, a["bass"])
        peak = max(level, self.mem.get("peak", 0.0) - self.dt * 0.5)
        self.mem["peak"] = peak
        self.fade(0.65)
        self.add(center < level, self.color(center * 0.4 + self.phase))
        self.add(np.exp(-((center - peak) / 0.03) ** 2) * (peak > 0.05),
                 np.ones(3))

    def fx_picos(self, a):
        count = max(1, min(8, self.n // 6, len(a["bands"])))
        levels = np.array([x.max() for x in np.array_split(a["bands"], count)])
        peaks = self.mem.get("peaks", np.zeros(count))
        if len(peaks) != count:
            peaks = np.zeros(count)
        self.mem["peaks"] = peaks = np.maximum(levels, peaks - self.dt * 0.8)
        scaled = self.pos * count
        which = scaled.astype(int).clip(0, count - 1)
        inside = scaled - which
        self.fade(0.6)
        self.add((inside < levels[which]) * 0.6, self.color(which / count))
        self.add(np.abs(inside - peaks[which] * 0.95) < count / (2 * self.n),
                 np.ones(3))

    # ---------------------------------------------------- suaves
    def fx_atardecer(self, a):
        sun = 0.5 + 0.35 * np.sin(self.phase * 3)
        level = 0.2 + 0.25 * a["mid"] + 0.55 * self.dot(sun, 0.22)
        target = self.color(self.pos * 0.45 + self.phase * 0.2) * level[:, None]
        self.canvas += 0.08 * (target - self.canvas)

    def fx_luciernagas(self, a):
        bugs = self.mem.setdefault("bugs", [])
        wanted = max(2, self.n // 12)
        if len(bugs) < wanted and (self.rng.random() < 0.12 or a["beat"]):
            bugs.append([self.rng.random(), 0.0, self.rng.uniform(-.04, .04),
                         self.rng.random()])
        self.fade(0.85)
        for b in bugs:
            b[1] += self.dt * 0.5
            b[0] = (b[0] + b[2] * self.dt) % 1
            self.add(self.dot(b[0], 0.01) * np.sin(np.pi * min(b[1], 1)),
                     self.color(b[3]))
        bugs[:] = [b for b in bugs if b[1] < 1]

    def fx_velas(self, a):
        flame = self.mem.get("flame")
        if flame is None:
            flame = np.full(self.n, 0.5)
        flame += 0.15 * (self.rng.uniform(0.2, 0.8, self.n) - flame)
        self.mem["flame"] = flame
        level = np.clip(flame + 0.2 * a["mid"], 0, 1)
        self.canvas = self.color(self.phase * 0.2 + flame * 0.15) * level[:, None]

    def fx_nebulosa(self, a):
        x = 2 * np.pi * self.pos
        cloud = (np.sin(x + self.phase * 4) + np.sin(x * 2.3 - self.phase * 7)) / 2
        level = 0.1 + 0.5 * np.clip(cloud, 0, 1) + 0.2 * a["mid"]
        target = self.color(cloud * 0.35 + self.phase * 0.5) * level[:, None]
        self.canvas += 0.05 * (target - self.canvas)

    def fx_luz_fija(self, a):
        """Color quieto que cambia muy despacio; no sigue los golpes."""
        self.canvas = np.tile(self.color(self.phase * 0.3) * 0.8, (self.n, 1))

    # ---------------------------------------------------- color
    def fx_caleidoscopio(self, a):
        if a["beat"]:
            self.mem["k"] = self.mem.get("k", 0) + 1
        fold = np.abs((self.pos * 4) % 2 - 1)
        self.canvas = self.color(
            fold + self.phase * 4 + self.mem.get("k", 0) / 8) * (
                0.3 + 0.7 * a["mid"])

    def fx_confeti(self, a):
        self.fade(0.93)
        count = max(1, self.n // 30)
        if a["beat"]:
            count *= 6
        elif self.rng.random() > 0.2 + a["high"]:
            count = 0
        idx = self.rng.integers(0, self.n, count)
        self.canvas[idx] = self.color(self.rng.random(count))

    def fx_degradado(self, a):
        level = 0.45 + 0.55 * a["bass"]
        self.canvas = self.color(self.p * 0.6 + self.phase * 2) * level

    def fx_mosaico(self, a):
        count = max(1, self.n // 5)
        hues = self.mem.get("hues")
        if hues is None:
            hues = self.mem["hues"] = self.rng.random(count)
        if a["beat"]:
            picked = self.rng.integers(0, count, max(1, count // 3))
            hues[picked] = self.rng.random(len(picked))
        which = (self.pos * count).astype(int)
        target = self.color(hues[which]) * (0.4 + 0.6 * a["mid"])
        self.canvas += 0.25 * (target - self.canvas)


EFFECTS = {name[3:]: fn for name, fn in vars(Show).items()
           if name.startswith("fx_")}


# ---------------------------------------------------------------- Segmentos
OFF = "apagado"             # segmento desactivado
SOURCES = ["todo", "bajos", "kicks", "caja", "voces", "agudos"]
# Efectos que mejor muestran cada sonido (para "automático")
SOURCE_POOLS = {
    "bajos": ["vumetro", "respiracion", "rio", "ondas", "pulso"],
    "kicks": ["golpe", "latido", "pulso", "explosion", "relleno"],
    "caja": ["golpe", "explosion", "bloques", "choque", "alternado"],
    "voces": ["rio", "vumetro", "ondas", "aurora", "respiracion"],
    "agudos": ["chispas", "estrellas", "lluvia", "golpe"],
}


def parse_segments(text, n):
    """Devuelve [(índices, sonido, efecto)].

    Acepta '' (toda la tira), '3' (partes iguales), '1-20,40-21' (rangos) o el
    JSON de la interfaz. Un rango al revés invierte la dirección.
    """
    text = (text or "").strip()
    if not text:
        return [(np.arange(n), "todo", "auto")]
    if text.isdigit():
        count = int(text)
        if not 1 <= count <= n:
            raise ValueError(f"La cantidad de segmentos va de 1 a {n}")
        return [(idx, "todo", "auto")
                for idx in np.array_split(np.arange(n), count)]
    if text.startswith("["):
        parts = [(int(d["a"]), int(d["b"]), d.get("source", "todo"),
                  d.get("effect", "auto") if d.get("enabled", True) else OFF,
                  bool(d.get("reverse")))
                 for d in json.loads(text)]
    else:
        parts = []
        for part in text.split(","):
            try:
                a, b = (int(x) for x in part.split("-"))
            except ValueError:
                raise ValueError(
                    f"Segmento mal escrito: '{part.strip()}'") from None
            parts.append((a, b, "todo", "auto", False))
    segments, used = [], set()
    for a, b, source, effect, reverse in parts:
        if not (1 <= a <= n and 1 <= b <= n):
            raise ValueError(f"Los LEDs van de 1 a {n}")
        if source not in SOURCES or not (effect in ["auto", OFF, *EFFECTS]
                                         or effect.startswith("group:")):
            raise ValueError("Sonido o efecto desconocido")
        step = 1 if b >= a else -1
        idx = np.arange(a - 1, b - 1 + step, step)
        if reverse:
            idx = idx[::-1]
        if used & set(idx.tolist()):
            raise ValueError("Hay segmentos superpuestos")
        used |= set(idx.tolist())
        segments.append((idx, source, effect))
    return segments or [(np.arange(n), "todo", "auto")]


class Director:
    """Elige los efectos al empezar cada canción y los mantiene hasta la otra."""

    def __init__(self, n, segments, groups=None):
        self.n = n
        self.groups = default_groups() if groups is None else groups
        self.key, self.genre, self.palette = "inicio", None, None
        self.effects, self.auto, self.order = [], [], []
        self.section = 0
        self.favorite = None
        # mezcla, número de variación y colores especiales
        self.variation = (0.0, 0, None)
        self.var_count, self.var_segments = 0, []
        self.set_segments(segments)
        self.new_song("inicio")

    def set_segments(self, segments):
        """Se puede llamar mientras corre (edición en vivo)."""
        self.segments = segments
        self.shows = [Show(len(idx)) for idx, _, _ in segments]
        self.var_count, self.var_segments = 0, []
        self.overlays = [variations.Overlay() for _ in segments]
        self.var_shows = {}     # {segmento: (activación, efecto superpuesto)}
        for i, overlay in enumerate(self.overlays):
            overlay.new_song(self.key)
        if self.order:
            self.apply()

    def set_groups(self, groups):
        self.groups = groups
        self.apply()

    def group_effects(self, name):
        group = self.groups.get(name) or {}
        return [e for e in group.get("effects", []) if e in EFFECTS]

    def mapped(self):
        """Efectos de los grupos marcados para el género actual."""
        genre = self.genre or NO_GENRE
        if genre in custom_pools:       # lo elegido a mano manda
            return list(custom_pools[genre])
        for name_ in (genre, PARENT_GENRE.get(genre)):
            found = [e for group_name, group in self.groups.items()
                     if name_ in group.get("genres", [])
                     for e in self.group_effects(group_name)]
            if found:
                return list(dict.fromkeys(found))
        return []

    def from_pool(self, pool, label, i):
        order = [str(e) for e in
                 seeded(f"{self.key}|{label}").permutation(pool)]
        return order[(i + self.section) % len(order)]

    def clone(self):
        other = copy.copy(self)
        other.shows = [show.clone() for show in self.shows]
        other.effects = list(self.effects)
        return other

    def set_palette(self, palette):
        """Cambia los colores sin reiniciar los efectos."""
        self.palette = palette
        for i, show in enumerate(self.shows):
            show.palette = np.roll(palette, -i, axis=0)

    def set_favorite(self, effects):
        """Fija (o quita, con None) los efectos de la canción actual."""
        self.favorite = list(effects) if effects else None
        self.section = 0
        if not self.favorite:       # quitado: se queda lo que se ve
            return
        # si ya se está mostrando eso, no reiniciar la animación
        if self.favorite and self.effects == [
                OFF if part[2] == OFF
                else self.favorite[i % len(self.favorite)]
                for i, part in enumerate(self.segments)]:
            return
        self.apply()

    @property
    def showing_favorite(self):
        return bool(self.favorite) and self.section == 0

    waiting = False     # colores nuevos puestos, falta saber el género

    def new_song(self, key, palette=None, genre=None, favorite=None,
                 wait=False):
        """Con wait=True cambian ya los colores y los efectos esperan a
        choose(). Un favorito guardado no necesita esperar."""
        self.key, self.genre = key, genre
        self.favorite = list(favorite) if favorite else None
        self.palette = (palette if palette is not None
                        else palette_from_seed(seeded(key)))
        self.section = 0
        for overlay in self.overlays:
            overlay.new_song(key)
        self.var_count, self.var_segments = 0, []
        self.waiting = bool(wait and not favorite and self.effects)
        if self.waiting:
            self.set_palette(self.palette)
        else:
            self.pick()

    def choose(self, genre):
        """Ya se sabe el género (o se acabó la espera: None)."""
        if self.waiting:
            self.waiting, self.genre = False, genre
            self.pick()

    def set_genre(self, genre):
        """El género llegó después: elegir de nuevo (el favorito se respeta)."""
        self.genre, self.waiting = genre, False
        if not self.showing_favorite:
            self.auto = []
            self.pick()

    def next(self):
        """Cambio manual (botón)."""
        self.waiting = False
        self.section += 1
        self.pick()

    def pick(self):
        # Sin género conocido se elige entre todos los efectos
        pool = custom_pools.get(self.genre) or GENRE_POOLS.get(self.genre) or [
            e for e in EFFECTS if e not in FLASH_EFFECTS]
        order = [str(e) for e in seeded(self.key).permutation(pool)]
        # no repetir lo que se estaba mostrando
        self.order = ([e for e in order if e not in self.auto]
                      + [e for e in order if e in self.auto])
        if self.section:
            k = self.section % len(self.order)
            self.order = self.order[k:] + self.order[:k]
        self.apply()

    def apply(self):
        self.effects, self.auto = [], []
        for i, (show, (_, source, effect)) in enumerate(
                zip(self.shows, self.segments)):
            show.new_song(f"{self.key}|{i}",
                          np.roll(self.palette, -i, axis=0))
            if effect == OFF:
                self.effects.append(OFF)
                continue
            group = (self.group_effects(effect[6:])
                     if effect.startswith("group:") else [])
            if group:
                effect = self.from_pool(group, effect, i)
            elif effect == "auto" or effect.startswith("group:"):
                # grupo borrado o vacío: se comporta como automático
                mapped = self.mapped()
                if mapped:
                    effect = self.from_pool(mapped, "genero", i)
                elif source == "todo":
                    effect = self.order[i % len(self.order)]
                else:
                    pool = SOURCE_POOLS[source]
                    start = seeded(f"{self.key}|{source}").integers(len(pool))
                    effect = pool[(start + i + self.section) % len(pool)]
                self.auto.append(effect)
            # el favorito manda hasta que se toque "Cambiar efecto"
            if self.showing_favorite:
                saved = self.favorite[i % len(self.favorite)]
                if saved in EFFECTS:
                    effect = saved
            self.effects.append(effect)

    def reload_variations(self):
        """Cambió la lista de efectos elegidos."""
        for overlay in self.overlays:
            overlay.new_song(self.key)

    def layer_effect(self, i, frame, show, kind, feats, bpm, level, count,
                     accent):
        """Superpone un efecto del programa sobre lo que ya se ve."""
        saved = self.var_shows.get(i)
        if not saved or saved[0] != (count, kind):
            layer = Show(show.n)
            layer.new_song(f"{self.key}|var{count}|{i}", show.palette)
            saved = self.var_shows[i] = ((count, kind), layer)
        layer = saved[1]
        layer.palette = show.palette if accent is None else accent
        top = layer.render(feats, kind, bpm)
        mix = level * level * (3 - 2 * level)
        both = 1 - (1 - frame) * (1 - 0.85 * top)
        return frame + (both - frame) * mix

    def set_variation(self, level, count, accent=None):
        """Al empezar cada variación elige al azar uno o varios segmentos."""
        self.variation = (level, count, accent)
        if level > 0 and count != self.var_count:
            on = [i for i, (_, _, e) in enumerate(self.segments) if e != OFF]
            self.var_count, self.var_segments = count, []
            if on:
                amount = np.random.randint(1, len(on) + 1)
                self.var_segments = sorted(
                    int(i) for i in np.random.choice(on, amount, replace=False))

    def render(self, a, bpm):
        frame = np.zeros((self.n, 3))
        for i, ((idx, source, _), show, effect, overlay) in enumerate(zip(
                self.segments, self.shows, self.effects, self.overlays)):
            if effect == OFF:
                continue
            feats = a if source == "todo" else {
                **a["sources"][source], "silent": a["silent"]}
            try:
                level, count, accent = self.variation
                if i not in self.var_segments:
                    level = 0.0
                base = show.render(feats, effect, bpm)
                kind = overlay.kind(count) if level > 0 else None
                if kind in EFFECTS:
                    base = self.layer_effect(i, base, show, kind, feats,
                                             bpm, level, count, accent)
                    level = 0.0
                frame[idx] = overlay.apply(
                    base, level, count, show.palette, feats["beat"], bpm,
                    1 / FPS, accent)
            except Exception:
                # un efecto que falla no debe apagar todo el show
                if effect == "cometas":
                    raise
                traceback.print_exc()
                self.effects = [("cometas" if e == effect else e)
                                for e in self.effects]
        return frame
