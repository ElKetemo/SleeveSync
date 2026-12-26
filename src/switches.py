"""Interruptores deslizantes en lugar de las casillas con ✕.

Se siguen usando ttk.Checkbutton normales: aquí solo se les cambia el dibujo.
Las imágenes se crean una vez y la animación corre solo al cambiar de estado.
"""
import tkinter as tk
from tkinter import ttk

from PIL import Image, ImageDraw, ImageTk

from song_header import mix_color

WIDTH, HEIGHT, GAP = 26, 14, 5
STEPS = 6
FRAME_MS = 22
OFF = "#6b7280"


def draw(position, color, faded):
    """position: 0 apagado, 1 encendido."""
    k = 4
    image = Image.new("RGBA", ((WIDTH + GAP) * k, HEIGHT * k), (0, 0, 0, 0))
    pen = ImageDraw.Draw(image)
    pen.rounded_rectangle((0, 0, WIDTH * k - 1, HEIGHT * k - 1),
                          HEIGHT * k // 2,
                          fill=mix_color(OFF, color, position))
    margin = 2 * k
    side = HEIGHT * k - 2 * margin
    x = margin + (WIDTH - HEIGHT) * k * position
    pen.ellipse((x, margin, x + side, margin + side), fill="#ffffff")
    if faded:
        image.putalpha(image.getchannel("A").point(lambda a: a * 45 // 100))
    return ImageTk.PhotoImage(image.resize((WIDTH + GAP, HEIGHT),
                                           Image.LANCZOS))


class Switches:
    def __init__(self, root, accent, can_animate):
        """accent() da el color de encendido del tema actual."""
        self.root = root
        self.accent, self.can_animate = accent, can_animate
        self.cache = {}
        self.set_layout()
        root.bind_class("TCheckbutton", "<Map>", self.attach, add="+")

    def set_layout(self):
        """Sin el cuadrito de siempre: solo nuestra imagen y el texto.

        El dibujo pertenece a cada tema, así que va después de elegirlo.
        """
        ttk.Style(self.root).layout("TCheckbutton", [("Checkbutton.padding", {
            "sticky": "nswe",
            "children": [("Checkbutton.label", {"sticky": "nswe"})]})])

    def frames(self, faded):
        key = self.accent(), faded
        if key not in self.cache:
            self.cache[key] = [draw(i / STEPS, key[0], faded)
                               for i in range(STEPS + 1)]
        return self.cache[key]

    def attach(self, event):
        widget = event.widget
        if not isinstance(widget, ttk.Checkbutton):
            return
        if not hasattr(widget, "switch_position"):
            widget.switch_position = STEPS if self.checked(widget) else 0
            widget.switch_timer = None
            variable = str(widget.cget("variable"))
            command = widget.register(
                lambda *_, w=widget: w.after_idle(self.update, w))
            widget.tk.call("trace", "add", "variable", variable, "write",
                           command)
            widget.bind("<Destroy>", lambda _, w=widget: self.forget(
                w, variable, command), add="+")
            widget.configure(compound="left")
        widget.switch_position = STEPS if self.checked(widget) else 0
        self.paint(widget)

    def forget(self, widget, variable, command):
        try:
            widget.tk.call("trace", "remove", "variable", variable, "write",
                           command)
        except tk.TclError:
            pass

    @staticmethod
    def checked(widget):
        return widget.instate(["selected"])

    def paint(self, widget):
        faded = widget.instate(["disabled"])
        widget.configure(image=self.frames(faded)[widget.switch_position])

    def update(self, widget):
        """La variable cambió: llevar el círculo al otro lado."""
        try:
            if widget.switch_timer:
                return              # el paso en curso ya mira el destino
            target = STEPS if self.checked(widget) else 0
            if widget.switch_position == target:
                return
            if not (self.can_animate() and widget.winfo_viewable()):
                widget.switch_position = target
                self.paint(widget)
                return
            self.step(widget)
        except tk.TclError:
            pass

    def step(self, widget):
        try:
            widget.switch_timer = None
            target = STEPS if self.checked(widget) else 0
            if widget.switch_position != target:
                widget.switch_position += (
                    1 if target > widget.switch_position else -1)
                self.paint(widget)
                widget.switch_timer = widget.after(FRAME_MS, self.step, widget)
        except tk.TclError:
            pass                    # la ventana ya se cerró
