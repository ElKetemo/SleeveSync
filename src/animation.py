"""Animaciones cortas: solo corren si están activadas y la ventana se ve."""
import tkinter as tk

STEP_MS = 40
STEPS = 9          # unos 0,36 s en total


class Animator:
    def __init__(self, root, allowed):
        self.root, self.allowed = root, allowed
        self.timers = {}

    def run(self, key, apply):
        """Llama apply(t) con t de 0 a 1; si no se puede animar, apply(1)."""
        timer = self.timers.pop(key, None)
        if timer:
            self.root.after_cancel(timer)
        self.tick(key, apply, 0)

    def tick(self, key, apply, step):
        done = step >= STEPS or not self.allowed()
        try:
            apply(1.0 if done else step / STEPS)
        except tk.TclError:
            done = True             # el elemento ya no existe
        if done:
            self.timers.pop(key, None)
        else:
            self.timers[key] = self.root.after(
                STEP_MS, self.tick, key, apply, step + 1)
