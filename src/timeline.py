"""Posición de la canción según Windows, y saltar a otro punto.

Solo consulta (una vez por segundo) mientras `wanted` está activo, es decir,
con la ventana a la vista; si no, el hilo queda dormido.
"""
import asyncio
import datetime
import sys
import threading
import time

from media_controls import matches


class Timeline(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.wanted, self.poke = threading.Event(), threading.Event()
        self.app = None         # solo esta aplicación (p. ej. chrome.exe)
        self.state = None       # dict con position, duration, playing...
        self.seek_to = None
        self.manager_class = None
        if sys.platform == "win32":
            try:    # importar en el hilo principal
                from winrt.windows.media.control import (
                    GlobalSystemMediaTransportControlsSessionManager)
                self.manager_class = (
                    GlobalSystemMediaTransportControlsSessionManager)
                self.start()
            except Exception as error:
                print(f"[reproductor] {error}")

    def seek(self, seconds):
        self.seek_to = seconds
        self.poke.set()

    def run(self):
        asyncio.run(self.loop())

    async def loop(self):
        manager = None
        while True:
            self.wanted.wait()
            try:
                manager = manager or await self.manager_class.request_async()
                await self.read(manager)
            except Exception as error:
                print(f"[reproductor] {error}")
                self.state, manager = None, None
            self.poke.wait(1.0)
            self.poke.clear()

    async def read(self, manager):
        app = self.app
        session = (next((s for s in manager.get_sessions()
                         if matches(app, s.source_app_user_model_id)), None)
                   if app else manager.get_current_session())
        if session is None:
            self.state = None
            return
        if self.seek_to is not None:
            target, self.seek_to = self.seek_to, None
            start = session.get_timeline_properties().start_time
            ticks = int((start.total_seconds() + target) * 10_000_000)
            await session.try_change_playback_position_async(ticks)
            await asyncio.sleep(0.3)    # que la aplicación lo aplique
        line = session.get_timeline_properties()
        info = session.get_playback_info()
        playing = int(info.playback_status) == 4
        start = line.start_time.total_seconds()
        duration = line.end_time.total_seconds() - start
        position = line.position.total_seconds() - start
        if playing:     # Windows informa la posición de la última novedad
            age = (datetime.datetime.now(datetime.timezone.utc)
                   - line.last_updated_time).total_seconds()
            if 0 < age < duration:
                position += age
        self.state = {
            "duration": max(0.0, duration),
            "position": min(max(0.0, position), max(0.0, duration)),
            "playing": playing, "read": time.monotonic(),
            "can_seek": bool(info.controls.is_playback_position_enabled)}
