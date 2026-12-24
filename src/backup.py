"""Exportar e importar perfiles, favoritos y configuración de luces."""
import json

import ambient as ambiente
import effects as efectos

APP = "luces-wled"


def _require(ok, what):
    if not ok:
        raise ValueError(what)


def _segments(segments, leds):
    _require(isinstance(segments, list) and segments, "segments")
    _require(all(isinstance(s, dict) and isinstance(s.get("source"), str)
                 and isinstance(s.get("effect"), str)
                 and isinstance(s.get("reverse"), bool) for s in segments),
             "segments")
    efectos.parse_segments(json.dumps(segments), leds)


def _leds(value):
    _require(isinstance(value, int) and 1 <= value <= 2000, "leds")
    return value


def _words(value):
    return isinstance(value, list) and all(isinstance(v, str) for v in value)


def _groups(groups):
    _require(isinstance(groups, dict) and all(
        isinstance(g, dict) and _words(g.get("effects"))
        and _words(g.get("genres")) for g in groups.values()), "groups")


def _setup(data):
    """Un perfil (o la configuración actual)."""
    _require(isinstance(data, dict), "profile")
    _segments(data["segments"], _leds(data["leds"]))
    for key in ("brightness", "gain"):
        _require(isinstance(data[key], (int, float)), key)
    _groups(data.get("groups", {}))
    _require(isinstance(data.get("own", {}), dict), "own")


def check(data):
    """Revisa todo antes de tocar nada; lanza ValueError si algo está mal."""
    try:
        _require(isinstance(data, dict) and data.get("app") == APP, "app")
        profiles = data.get("profiles", {})
        _require(isinstance(profiles, dict), "profiles")
        for profile in profiles.values():
            _setup(profile)
        favorites = data.get("favorites", {})
        _require(isinstance(favorites, dict), "favorites")
        for fav in favorites.values():
            _require(isinstance(fav.get("title"), str)
                     and _words(fav.get("effects")) and fav["effects"]
                     and all(e in [*efectos.EFFECTS, efectos.OFF]
                             for e in fav["effects"])
                     and isinstance(fav.get("own", {}), dict)
                     and all(map(_words, fav.get("own", {}).values())),
                     "favorites")
        _groups(data.get("groups", {}))
        colors = data.get("colors", {})
        _require(isinstance(colors, dict) and all(
            isinstance(v, int) for v in colors.values()), "colors")
        if data.get("setup") is not None:
            _setup(data["setup"])
        devices = data.get("wled_devices", [])
        _require(isinstance(devices, list), "wled_devices")
        for d in devices:
            _require(isinstance(d.get("id"), str)
                     and isinstance(d.get("name"), str)
                     and isinstance(d.get("host"), str), "wled_devices")
            leds = _leds(d["leds"])
            int(d.get("port") or 21324)
            if d.get("segments"):
                _segments(d["segments"], leds)
        custom = data.get("custom_colors")
        _require(custom is None or (_words(custom) and len(custom) == 4
                 and ambiente.parse_palette(",".join(custom)) is not None),
                 "custom_colors")
    except (KeyError, TypeError, AttributeError) as e:
        raise ValueError(str(e)) from None
    return data


def write(path, **content):
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"app": APP, "version": 1, **content}, f,
                  ensure_ascii=False, indent=2)


def read(path):
    with open(path, encoding="utf-8-sig") as f:
        text = f.read(5_000_000)
    return check(json.loads(text))
