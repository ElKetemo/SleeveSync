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
EFFECTS_ES = {
    "alternado": "Alternado",
    "ambiente": "Ambiente",
    "arcoiris": "Arcoíris",
    "atardecer": "Atardecer",
    "aurora": "Aurora",
    "barrido": "Barrido",
    "bloques": "Bloques",
    "caleidoscopio": "Caleidoscopio",
    "camaras": "Cámaras",
    "carrera": "Carrera",
    "chispas": "Chispas",
    "choque": "Choque",
    "cometas": "Cometas",
    "confeti": "Confeti",
    "degradado": "Degradado",
    "diana": "Diana",
    "ecualizador": "Ecualizador",
    "espectro": "Espectro",
    "estrellas": "Estrellas",
    "estrobo": "Estrobo",
    "estrobo_color": "Estrobo de color",
    "explosion": "Explosión",
    "fuego": "Fuego",
    "golpe": "Golpe",
    "helice": "Hélice",
    "latido": "Latido",
    "lluvia": "Lluvia",
    "luciernagas": "Luciérnagas",
    "luz_fija": "Luz fija",
    "marea": "Marea",
    "martillo": "Martillo",
    "meteoros": "Meteoros",
    "mosaico": "Mosaico",
    "nebulosa": "Nebulosa",
    "ondas": "Ondas",
    "orbitas": "Órbitas",
    "persecucion": "Persecución",
    "picos": "Picos",
    "ping_pong": "Ping pong",
    "plasma": "Plasma",
    "pulso": "Pulso",
    "rebote": "Rebote",
    "relampago": "Relámpago",
    "relleno": "Relleno",
    "respiracion": "Respiración",
    "rio": "Río",
    "scanner": "Escáner",
    "sectores": "Sectores",
    "serpiente": "Serpiente",
    "sirena": "Sirena",
    "turbina": "Turbina",
    "velas": "Velas",
    "volcan": "Volcán",
    "vumetro": "Vúmetro",
    "vumetro_centro": "Vúmetro central",
    "zigzag": "Zigzag",
    "apagado": "Apagado",
}
GROUPS = {"Suaves": "Calm", "Golpes": "Beats", "Movimiento": "Motion",
          "Energía": "Energy", "Color": "Color", "Destellos": "Flashes"}
GENRES = {"urbano": "Urban", "electronica": "Electronic", "latino": "Latin",
          "rock": "Rock", "soul": "Soul & funk", "suave": "Soft",
          "pop": "Pop", "sin género": "Unknown genre"}


def effect(lang, key):
    return (EFFECTS if lang == "en" else EFFECTS_ES).get(key, key)


def effect_key(lang, label):
    for key, name in (EFFECTS if lang == "en" else EFFECTS_ES).items():
        if name == label:
            return key
    return label


GENRES.update({"metal": "Metal", "reggaeton": "Reggaeton", "cumbia": "Cumbia",
               "jazz": "Jazz & blues", "clasica": "Classical",
               "urbano": "Rap / Trap"})
GENRES_ES = {"urbano": "rap / trap", "electronica": "electrónica",
             "reggaeton": "reggaetón", "clasica": "clásica",
             "jazz": "jazz y blues"}


def genre(lang, key):
    return (GENRES if lang == "en" else GENRES_ES).get(key, key)


def group(lang, key, existing):
    """Traduce solo los grupos de fábrica y si no chocan con uno propio."""
    name = GROUPS.get(key, key) if lang == "en" else key
    return key if name != key and name in existing else name


def group_key(lang, label, existing):
    for key in existing:
        if group(lang, key, existing) == label:
            return key
    return label
