"""Fundido suave entre canciones (y al tocar "Cambiar efecto")."""

FPS = 44100 / 1024


class Transition:
    """Mezcla lo que se veía con lo nuevo.

    Lo anterior sigue animándose durante el fundido, así no parece que las
    luces se congelan.
    """

    def __init__(self):
        self.last = {}          # último cuadro mostrado de cada destino
        self.old, self.frozen = {}, {}
        self.step_count = self.total = 0

    @property
    def active(self):
        return self.step_count < self.total

    def begin(self, directors, seconds):
        """Llamar ANTES de cambiar de canción. directors: {destino: Director}."""
        if seconds <= 0:
            self.total = 0
            return
        if self.active:     # otro cambio a mitad del fundido: partir de la mezcla
            self.old, self.frozen = {}, dict(self.last)
        else:
            # copia liviana: solo el estado que cambia al animar
            self.old = {name: d.clone() for name, d in directors.items()}
            self.frozen = {}
        self.step_count, self.total = 0, max(1, round(seconds * FPS))

    def mix(self, name, frame, features, bpm):
        if self.active:
            if name in self.old:
                source = self.old[name].render(features, bpm)
            else:
                source = self.frozen.get(name)
            if source is not None and source.shape == frame.shape:
                t = (self.step_count + 1) / self.total
                t = t * t * (3 - 2 * t)     # empieza y termina suave
                frame = source * (1 - t) + frame * t
        self.last[name] = frame
        return frame

    def advance(self):
        """Una vez por cuadro, después de mezclar todos los destinos."""
        if self.active:
            self.step_count += 1
            if not self.active:
                self.old, self.frozen = {}, {}
