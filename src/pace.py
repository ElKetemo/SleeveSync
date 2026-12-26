"""Cuán rápido va la música, para ajustar la velocidad de los efectos."""
from collections import deque


class Pace:
    """0 = lenta, 1 = rápida. Cambia de a poco para que no se note a saltos."""

    def __init__(self, fps):
        self.fps = fps
        self.beats = deque(maxlen=int(fps * 6))
        self.value = 0.5

    def process(self, bpm, beat, silent):
        if silent:
            return self.value
        self.beats.append(bool(beat))
        if len(self.beats) < self.fps * 2:
            return self.value
        # golpes por segundo de los últimos 6 s: de 0,8 (lento) a 3 (rápido)
        rate = sum(self.beats) * self.fps / len(self.beats)
        score = min(1.0, max(0.0, (rate - 0.8) / 2.2))
        if bpm:                     # y el tempo: de 80 a 160 BPM
            tempo = min(1.0, max(0.0, (bpm - 80) / 80))
            score = 0.5 * score + 0.5 * tempo
        self.value += (score - self.value) / (self.fps * 3)
        return self.value
