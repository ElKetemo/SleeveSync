"""Consulta en GitHub si hay una versión publicada más nueva."""
import json
import re
import urllib.request

API = "https://api.github.com/repos/ElKetemo/SleeveSync/releases/latest"


def numbers(version):
    """'v1.2.0' -> (1, 2, 0)."""
    parts = [int(n) for n in re.findall(r"\d+", version or "")[:3]]
    return tuple(parts + [0] * (3 - len(parts)))


def newer_version(current):
    """La etiqueta de la versión nueva, o None (también si no hay internet)."""
    try:
        request = urllib.request.Request(
            API, headers={"User-Agent": "SleeveSync"})
        with urllib.request.urlopen(request, timeout=5) as response:
            tag = json.load(response)["tag_name"]
    except Exception:
        return None
    return tag if numbers(tag) > numbers(current) else None
