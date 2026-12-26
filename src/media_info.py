"""Canción actual según Windows (Spotify, YouTube y otros reproductores).

Windows solo avisa al instante qué suena. Con Spotify activado, los colores y
el género los sigue dando Spotify; lo de Windows queda para lo demás.
"""
import asyncio
import queue
import re
import sys
import threading
import time
import unicodedata

import media_controls as controles
from effects import palette_from_cover

PLAYING = 4                 # estado "reproduciendo" de Windows
SPOTIFY_WAIT = 4.0          # si Spotify no contesta, usar lo de Windows


def norm(text):
    text = unicodedata.normalize("NFKD", text or "").lower()
    return "".join(c for c in text if c.isalnum())


def song_key(artist, title):
    """Igual para la misma canción venga de Spotify o de Windows."""
    first = re.split(r"[,;]", artist or "")[0]
    return f"{norm(first)}|{norm(title)}"


def clean_video(artist, title):
    """'CanalVEVO', 'Artista - Tema (Official Video)' -> artista y tema."""
    artist = re.sub(r"\s*-\s*Topic$|VEVO$", "", artist or "").strip()
    title = re.sub(
        r"\s*[(\[][^)\]]*(official|oficial|video|audio|lyric|letra|visualizer"
        r"|\bhd\b|\b4k\b)[^)\]]*[)\]]", "", title or "", flags=re.I).strip()
    if " - " in title:
        artist, title = (part.strip() for part in title.split(" - ", 1))
    return artist, title


def bare_title(title):
    """Título sin "(Remastered)", "[Live]", "- Radio Edit", etc."""
    return norm(re.sub(r"\(.*?\)|\[.*?\]| - .*$", "", title or ""))


def itunes_genre(http, artist, track):
    """Género según la búsqueda pública de iTunes, o None."""
    try:
        r = http.get(
            "https://itunes.apple.com/search", timeout=5,
            params={"term": f"{artist} {track}", "media": "music",
                    "entity": "song", "limit": 15, "country": "US"})
        r.raise_for_status()
        wanted = norm(artist)
        same_artist = [f for f in r.json().get("results", [])
                       if wanted and wanted in norm(f.get("artistName"))]
        title = bare_title(track)
        for found in same_artist:
            if title and title == bare_title(found.get("trackName")):
                return found.get("primaryGenreName")
        if not same_artist:     # la búsqueda con título no trajo al artista
            r = http.get(
                "https://itunes.apple.com/search", timeout=5,
                params={"term": artist, "media": "music", "entity": "song",
                        "limit": 15, "country": "US"})
            r.raise_for_status()
            same_artist = [f for f in r.json().get("results", [])
                           if wanted and wanted in norm(f.get("artistName"))]
        # no está la canción: el género más común del artista
        genres = [f["primaryGenreName"] for f in same_artist
                  if f.get("primaryGenreName")]
        if genres:
            return max(genres, key=genres.count)
    except Exception as e:
        print(f"[género iTunes] {e}", file=sys.stderr)
    return None


class MediaWatcher(threading.Thread):
    """Mira los controles multimedia de Windows 4 veces por segundo.

    Deja en 'events' ("change", canción) apenas cambia y después
    ("details", canción) con la miniatura y el género.
    """

    def __init__(self, app=None):
        super().__init__(daemon=True)
        # importar en el hilo principal (ver serve_gui)
        from winrt.windows.media.control import (
            GlobalSystemMediaTransportControlsSessionManager)
        self.manager_class = GlobalSystemMediaTransportControlsSessionManager
        try:
            import requests
        except ImportError:
            requests = None
        self.http = requests
        self.app = app              # solo esta aplicación (p. ej. chrome.exe)
        self.genres = {}            # {canción: género ya consultado}
        self.tasks = set()
        self.events = queue.Queue()
        self.enabled = threading.Event()
        self.stop = threading.Event()
        self.again = threading.Event()
        self.status = ""
        self.active = None          # None, "spotify" u "otro": quién suena

    def refresh(self):
        """Volver a avisar la canción actual."""
        self.again.set()

    def run(self):
        try:
            asyncio.run(self.watch())
        except Exception as e:
            self.status = f"no disponible ({e})"
            self.active = None
            print(f"[Windows] {self.status}", file=sys.stderr)

    def choose(self, manager):
        sessions = list(manager.get_sessions())
        if self.app:
            sessions = [s for s in sessions if controles.matches(
                self.app, s.source_app_user_model_id)]
        playing = [s for s in sessions
                   if s.get_playback_info().playback_status == PLAYING]
        current = manager.get_current_session()
        if current is not None:
            for s in playing:
                if (s.source_app_user_model_id
                        == current.source_app_user_model_id):
                    return s
        return playing[0] if playing else None

    async def watch(self):
        manager = await self.manager_class.request_async()
        last = candidate = None
        while not self.stop.is_set():
            await asyncio.sleep(0.25)
            if self.again.is_set():
                self.again.clear()
                last = None
            if not self.enabled.is_set():
                last, self.active = None, None
                continue
            try:
                session = self.choose(manager)
                if session is None:
                    self.active = None
                    continue
                props = await session.try_get_media_properties_async()
                source = session.source_app_user_model_id
                spotify = "spotify" in source.lower()
                self.active = "spotify" if spotify else "otro"
                ident = (source, props.title, props.artist)
                if not props.title or ident == last:
                    continue
                # los navegadores a veces actualizan título y artista por partes
                if not spotify and ident != candidate:
                    candidate = ident
                    continue
                last = ident
                await self.announce(props, spotify, ident)
            except Exception as e:      # la app se cerró a mitad de la consulta
                print(f"[Windows] {e}", file=sys.stderr)
                await asyncio.sleep(1)

    async def announce(self, props, spotify, ident):
        artist, title = props.artist, props.title
        if not spotify:
            artist, title = clean_video(artist, title)
        song = {"ident": ident, "key": song_key(artist, title),
                "title": f"{artist} - {title}" if artist else title,
                "track": props.title, "spotify": spotify,
                "palette": None, "genre": None, "cover": None}
        self.events.put(("change", dict(song)))
        try:
            data = await self.thumbnail(props.thumbnail)
            if data:
                song["cover"] = data
                song["palette"] = palette_from_cover(data)
        except Exception as e:
            print(f"[miniatura] {e}", file=sys.stderr)
        song["genre"] = self.genres.get(song["key"])
        self.events.put(("details", song))
        # el género llega aparte, sin demorar la portada ni los colores
        if self.http and artist and not song["genre"]:
            task = asyncio.create_task(
                self.send_genre(song["key"], artist, title))
            self.tasks.add(task)
            task.add_done_callback(self.tasks.discard)

    async def send_genre(self, key, artist, title):
        found = await asyncio.to_thread(itunes_genre, self.http, artist, title)
        if found:
            self.genres[key] = found
            self.events.put(("genre", {"key": key, "genre": found,
                                       "genre_source": "itunes"}))

    async def thumbnail(self, reference):
        if reference is None:
            return None
        from winrt.windows.storage.streams import DataReader
        stream = await reference.open_read_async()
        size = stream.size
        if not 0 < size < 10_000_000:
            return None
        reader = DataReader(stream.get_input_stream_at(0))
        await reader.load_async(size)
        data = bytearray(size)
        reader.read_bytes(data)
        return bytes(data)


class SongTracker:
    """Junta los avisos de Windows y Spotify: un solo cambio por canción."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.key, self.from_spotify, self.waiting = None, False, None
        self.has_palette = False

    def apply(self, song, from_spotify):
        self.waiting = None
        update = song["key"] == self.key
        colored = song.get("palette") is not None
        # repetir solo si llegan los datos de Spotify o la portada que faltaba
        if update and (self.from_spotify or not (
                from_spotify or (colored and not self.has_palette))):
            return None
        self.key, self.from_spotify = song["key"], from_spotify
        self.has_palette = colored or (update and self.has_palette)
        return {**song, "update": update}

    def media(self, kind, song, watcher, now):
        """watcher: el de Spotify si está activado, o None."""
        if kind == "change":
            ask = bool(watcher) and song["spotify"]
            if ask:
                watcher.expect(song["track"])
            self.waiting = {"song": song, "spotify": ask,
                            "until": now + (SPOTIFY_WAIT if ask else 1.5)}
            return None
        waiting = self.waiting
        if waiting and waiting["song"]["ident"] == song["ident"]:
            waiting["song"] = song
            # con portada se aplica ya; Spotify corrige después si hace falta
            if (not waiting["spotify"] or song.get("palette") is not None
                    or now >= waiting["until"]):
                return self.apply(song, False)
        return None

    def spotify(self, song, active):
        if active == "otro":    # suena otra cosa: no pisar sus colores
            return None
        return self.apply(song, True)

    def tick(self, now):
        if self.waiting and now >= self.waiting["until"]:
            return self.apply(self.waiting["song"], False)
        return None


class Sleeper:
    """Apaga las luces tras unos minutos sin sonido y las despierta solas."""
    FADE = 3.0

    def __init__(self, now=None):
        self.last_sound = time.monotonic() if now is None else now
        self.count = 0
        self.asleep = False

    def level(self, silent, minutes, now=None):
        """Brillo (0 a 1) según cuánto hace que no suena nada."""
        now = time.monotonic() if now is None else now
        # pide un cuarto de segundo de sonido, no un chasquido suelto
        self.count = max(0, self.count - 1) if silent else min(20,
                                                               self.count + 1)
        if self.count >= 10:
            self.last_sound = now
        quiet = now - self.last_sound - minutes * 60
        self.asleep = minutes > 0 and quiet > 0
        return max(0.0, 1 - quiet / self.FADE) if self.asleep else 1.0
