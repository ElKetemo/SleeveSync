"""Nombres visibles de efectos, grupos y géneros.

Por dentro se guardan en español (así siguen sirviendo los perfiles y
favoritos); aquí solo se traduce lo que se muestra en pantalla.
"""
EFFECTS = {
    "alternado": "Alternate",
    "ambiente": "Ambient",
    "arcoiris": "Rainbow",
    "atardecer": "Sunset",
    "aurora": "Aurora",
    "barrido": "Sweep",
    "bloques": "Blocks",
    "caleidoscopio": "Kaleidoscope",
    "camaras": "Camera flashes",
    "carrera": "Race",
    "chispas": "Sparks",
    "choque": "Collision",
    "cometas": "Comets",
    "confeti": "Confetti",
    "degradado": "Gradient",
    "diana": "Bullseye",
    "ecualizador": "Equalizer",
    "espectro": "Spectrum",
    "estrellas": "Stars",
    "estrobo": "Strobe",
    "estrobo_color": "Color strobe",
    "explosion": "Explosion",
    "fuego": "Fire",
    "golpe": "Hit",
    "helice": "Helix",
    "latido": "Heartbeat",
    "lluvia": "Rain",
    "luciernagas": "Fireflies",
    "luz_fija": "Solid light",
    "marea": "Tide",
    "martillo": "Hammer",
    "meteoros": "Meteors",
    "mosaico": "Mosaic",
    "nebulosa": "Nebula",
    "ondas": "Waves",
    "orbitas": "Orbits",
    "persecucion": "Chase",
    "picos": "Peaks",
    "ping_pong": "Ping pong",
    "plasma": "Plasma",
    "pulso": "Pulse",
    "rebote": "Bounce",
    "relampago": "Lightning",
    "relleno": "Fill",
    "respiracion": "Breathing",
    "rio": "River",
    "scanner": "Scanner",
    "sectores": "Sectors",
    "serpiente": "Snake",
    "sirena": "Siren",
    "turbina": "Turbine",
    "velas": "Candles",
    "volcan": "Volcano",
    "vumetro": "VU meter",
    "vumetro_centro": "Center VU meter",
    "zigzag": "Zigzag",
    "apagado": "Off",
}
GROUPS = {"Suaves": "Calm", "Golpes": "Beats", "Movimiento": "Motion",
          "Energía": "Energy", "Color": "Color", "Destellos": "Flashes"}
GENRES = {"urbano": "Urban", "electronica": "Electronic", "latino": "Latin",
          "rock": "Rock", "soul": "Soul & funk", "suave": "Soft",
          "pop": "Pop", "sin género": "Unknown genre"}


def effect(lang, key):
    return EFFECTS.get(key, key) if lang == "en" else key


def effect_key(lang, label):
    if lang == "en":
        for key, name in EFFECTS.items():
            if name == label:
                return key
    return label


def genre(lang, key):
    return GENRES.get(key, key) if lang == "en" else key


def group(lang, key, existing):
    """Traduce solo los grupos de fábrica y si no chocan con uno propio."""
    name = GROUPS.get(key, key) if lang == "en" else key
    return key if name != key and name in existing else name


def group_key(lang, label, existing):
    for key in existing:
        if group(lang, key, existing) == label:
            return key
    return label
