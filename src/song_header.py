"""Encabezado de la canción: portada y texto sobre un degradado de su color.

Se dibuja en un solo lienzo. Solo trabaja cuando cambia el texto, el tamaño o
el color; el fundido dura menos de un segundo y se salta si no se ve.
"""
import tkinter as tk

COVER = 56              # lado de la portada
HEIGHT = 72
STRIPS = 64             # franjas del degradado
STEPS, STEP_MS = 15, 40     # fundido de 0,6 s


def mix_color(base, other, amount):
    """Mezcla dos colores '#rrggbb'; amount es cuánto del segundo."""
    a, b = int(base[1:], 16), int(other[1:], 16)
    return "#" + "".join(
        f"{round((a >> s & 255) * (1 - amount) + (b >> s & 255) * amount):02x}"
        for s in (16, 8, 0))


class SongHeader:
    def __init__(self, parent, colors, strength):
        """colors: tema actual. strength: intensidad del tinte, 0 a 1."""
        self.colors, self.strength = colors, strength
        self.color = colors["card"]     # el que se ve ahora
        self.target = self.color
        self.timer = None
        self.text = ("", "")
        self.image = None
        self.button = None
        cv = self.canvas = tk.Canvas(parent, width=1, height=HEIGHT,
                                     highlightthickness=0)
        self.strips = [cv.create_rectangle(0, 0, 0, 0, width=0)
                       for _ in range(STRIPS)]
        self.cover_box = cv.create_rectangle(10, 8, 10 + COVER, 8 + COVER,
                                             width=0)
        self.note = cv.create_text(10 + COVER // 2, 8 + COVER // 2, text="♪",
                                   font=("Segoe UI", 22))
        self.picture = cv.create_image(10 + COVER // 2, 8 + COVER // 2)
        self.title = cv.create_text(COVER + 20, 10, anchor="nw",
                                    font=("Segoe UI", 10, "bold"))
        self.meta = cv.create_text(COVER + 20, 30, anchor="nw",
                                   font=("Segoe UI", 8))
        self.button_item = None
        cv.bind("<Configure>", lambda _: self.layout())
        self.recolor()

    def add_button(self, button):
        """Botón hijo del lienzo, arriba a la derecha."""
        self.button = button
        self.button_item = self.canvas.create_window(0, 8, window=button,
                                                     anchor="ne")

    def size(self):
        try:
            width = int(self.canvas.winfo_width())
            button = int(self.button.winfo_reqwidth()) if self.button else 0
        except (TypeError, ValueError, tk.TclError):
            return 600, 140
        return (width if width > 1 else 600), button

    def layout(self):
        """Acomoda el degradado, el texto y el botón al ancho actual."""
        cv = self.canvas
        width, button = self.size()
        for i, strip in enumerate(self.strips):
            cv.coords(strip, i * width // STRIPS, 0,
                      (i + 1) * width // STRIPS, 200)
        if self.button_item:
            cv.coords(self.button_item, width - 10, 8)
        room = max(120, width - COVER - button - 44)
        cv.itemconfigure(self.title, width=room)
        cv.itemconfigure(self.meta, width=room)
        try:    # un título largo ocupa dos renglones: bajar lo de abajo
            bottom = int(cv.bbox(self.title)[3])
            cv.coords(self.meta, COVER + 20, bottom + 2)
            height = max(HEIGHT, int(cv.bbox(self.meta)[3]) + 8)
            if height != int(cv.cget("height")):
                cv.configure(height=height)
        except (TypeError, ValueError, IndexError, tk.TclError):
            pass

    def set_text(self, title, meta):
        if (title, meta) == self.text:
            return
        self.text = (title, meta)
        self.canvas.itemconfigure(self.title, text=title)
        self.canvas.itemconfigure(self.meta, text=meta)
        self.layout()

    def set_image(self, image):
        """Portada como PhotoImage, o None."""
        self.image = image
        self.canvas.itemconfigure(self.picture, image=image or "")
        self.canvas.itemconfigure(self.note,
                                  state="hidden" if image else "normal")

    def set_theme(self, colors, strength):
        self.colors, self.strength = colors, strength

    def tint(self, color=None, animate=True):
        """Pasa al color de la canción (None = el del tema)."""
        card = self.colors["card"]
        target = mix_color(card, color, self.strength) if color else card
        if animate and target == self.target:
            return
        self.target = target
        if self.timer:
            self.canvas.after_cancel(self.timer)
            self.timer = None
        if animate and self.visible() and target != self.color:
            self.fade(self.color, 1)
        else:
            self.color = target
            self.recolor()

    def visible(self):
        try:
            return bool(self.canvas.winfo_viewable())
        except tk.TclError:
            return False

    def fade(self, start, step):
        done = step >= STEPS or not self.visible()
        self.color = (self.target if done
                      else mix_color(start, self.target, step / STEPS))
        self.recolor()
        self.timer = (None if done else
                      self.canvas.after(STEP_MS, self.fade, start, step + 1))

    def recolor(self):
        """Color pleno detrás de la portada, difuminado hacia la derecha."""
        c, cv = self.colors, self.canvas
        card = c["card"]
        cv.configure(background=card)
        for i, strip in enumerate(self.strips):
            x = min(1.0, i / (STRIPS * 0.85))
            fall = x * x * (3 - 2 * x)          # sin bordes marcados
            cv.itemconfigure(strip, fill=mix_color(self.color, card, fall))
        cv.itemconfigure(self.cover_box, fill=c["empty"])
        cv.itemconfigure(self.note, fill=c["muted"])
        cv.itemconfigure(self.title, fill=c["fg"])
        cv.itemconfigure(self.meta, fill=c["muted"] if self.color == card
                         else mix_color(self.color, c["fg"], 0.75))
