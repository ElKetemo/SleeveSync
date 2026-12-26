"""Encabezado de la canción: portada y texto sobre un degradado de su color.

Se dibuja en un solo lienzo. Solo trabaja cuando cambia el texto, el tamaño o
el color; el fundido dura menos de un segundo y se salta si no se ve.
"""
import tkinter as tk

COVER = 56              # lado de la portada
HEIGHT = 72
STRIPS = 64             # franjas del degradado
STEPS, STEP_MS = 15, 40     # fundido de 0,6 s
SLIDE_OUT, SLIDE_IN, SLIDE_MS = 7, 8, 28    # texto y portada: unos 0,4 s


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
        # enlace "Editar" junto al género
        self.link = cv.create_text(COVER + 20, 30, anchor="nw", tags="link",
                                   font=("Segoe UI", 8, "underline"))
        self.on_link = None
        cv.tag_bind("link", "<Button-1>",
                    lambda e: self.on_link and self.on_link(e))
        cv.tag_bind("link", "<Enter>", lambda _: cv.config(cursor="hand2"))
        cv.tag_bind("link", "<Leave>", lambda _: cv.config(cursor=""))
        # tapa a la izquierda: el texto se esconde detrás de la portada
        self.mask = cv.create_rectangle(0, 0, COVER + 18, 200, width=0)
        for item in (self.mask, self.cover_box, self.note, self.picture):
            cv.tag_raise(item)
        self.pil, self.frame_image = None, None
        self.cover_timer = None
        self.distance = 0
        self.offset = 0             # corrimiento durante el deslizamiento
        self.slide_timer = None
        self.pending = None         # contenido que entra después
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
        controls = self.player.WIDTH if self.player else 0
        room = max(120, width - COVER - button - controls - 34)
        cv.itemconfigure(self.title, width=room)
        cv.itemconfigure(self.meta, width=room - 44)
        try:    # un título largo ocupa dos renglones: bajar lo de abajo
            bottom = int(cv.bbox(self.title)[3])
            cv.coords(self.meta, COVER + 20 + self.offset, bottom + 2)
            height = max(HEIGHT, int(cv.bbox(self.meta)[3]) + 8)
            box = cv.bbox(self.meta)
            cv.coords(self.link, (int(box[2]) if self.text[1]
                                  else COVER + 20 + self.offset) + 7,
                      bottom + 2)
            if self.player:     # la barra va debajo del título y el género
                bar_y = max(HEIGHT - 11, int(cv.bbox(self.meta)[3]) + 9)
                height = bar_y + 11
                self.player.place(width, button, bar_y)
            if height != int(cv.cget("height")):
                cv.configure(height=height)
        except (TypeError, ValueError, IndexError, tk.TclError):
            pass

    def slide(self):
        """Cambio de canción: el texto se esconde detrás de la portada y
        sale el nuevo. Lo que se ponga mientras tanto queda guardado."""
        if self.slide_timer or not (self.animate and self.visible()):
            return
        self.pending = {}
        self.distance = self.text_width()
        self.slide_step(0)

    def text_width(self):
        try:
            right = max(int(self.canvas.bbox(item)[2])
                        for item in (self.title, self.meta, self.link)
                        if self.canvas.bbox(item))
        except (TypeError, ValueError, tk.TclError):
            return 300
        return max(0, right - self.offset - COVER - 14)

    def slide_step(self, step):
        if step >= SLIDE_OUT and self.pending is not None:
            self.swap()
            self.distance = self.text_width()
        if step >= SLIDE_OUT + SLIDE_IN or not self.visible():
            if self.pending is not None:
                self.swap()
            self.move(0)
            self.slide_timer = None
            return
        if step < SLIDE_OUT:        # se esconde acelerando
            self.move(-int(self.distance * (step / SLIDE_OUT) ** 2))
        else:                       # sale frenando
            left = 1 - (step - SLIDE_OUT) / SLIDE_IN
            self.move(-int(self.distance * left ** 3))
        self.slide_timer = self.canvas.after(SLIDE_MS, self.slide_step,
                                             step + 1)

    def swap(self):
        pending, self.pending = self.pending, None
        if "text" in pending:
            self.set_text(*pending["text"])
        if "link" in pending:
            self.set_link(pending["link"])

    def move(self, offset):
        delta, self.offset = offset - self.offset, offset
        for item in (self.title, self.meta, self.link):
            self.canvas.move(item, delta, 0)

    def set_link(self, text):
        if self.pending is not None:
            self.pending["link"] = text
            return
        self.canvas.itemconfigure(self.link, text=text)

    def set_text(self, title, meta):
        if self.pending is not None:
            self.pending["text"] = (title, meta)
            return
        if (title, meta) == self.text:
            return
        self.text = (title, meta)
        self.canvas.itemconfigure(self.title, text=title)
        self.canvas.itemconfigure(self.meta, text=meta)
        self.layout()

    def set_image(self, image, pil=None):
        """Portada como PhotoImage (o None), con fundido desde la anterior."""
        old, self.pil, self.image = self.pil, pil, image
        if self.cover_timer:
            self.canvas.after_cancel(self.cover_timer)
            self.cover_timer = None
        fade = (self.animate and self.visible() and (old or pil)
                and (old is None or pil is None
                     or old.tobytes() != pil.tobytes()))
        if fade:
            self.cover_step(self.square(old), self.square(pil), 1)
        else:
            self.show_image()

    def square(self, pil):
        """La portada (o el hueco vacío) sobre un cuadrado del mismo tamaño."""
        from PIL import Image
        base = Image.new("RGB", (COVER, COVER), self.colors["empty"])
        if pil is not None:
            base.paste(pil.convert("RGB"), ((COVER - pil.width) // 2,
                                            (COVER - pil.height) // 2))
        return base

    def cover_step(self, old, new, step):
        steps = SLIDE_OUT + SLIDE_IN
        if step >= steps or not self.visible():
            self.cover_timer = None
            self.show_image()
            return
        from PIL import Image, ImageTk
        self.frame_image = ImageTk.PhotoImage(
            Image.blend(old, new, step / steps))
        self.canvas.itemconfigure(self.picture, image=self.frame_image)
        self.canvas.itemconfigure(self.note, state="hidden")
        self.cover_timer = self.canvas.after(SLIDE_MS, self.cover_step,
                                             old, new, step + 1)

    def show_image(self):
        self.canvas.itemconfigure(self.picture, image=self.image or "")
        self.canvas.itemconfigure(self.note,
                                  state="hidden" if self.image else "normal")

    animate = True      # casilla "Animaciones"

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
        if animate and self.animate and self.visible() and target != self.color:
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

    player = None       # controles y barra, dibujados en este mismo lienzo
    on_color = None     # la barra de reproducción sigue el mismo color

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
        cv.itemconfigure(self.mask, fill=self.color)
        cv.itemconfigure(self.link, fill=c["fg"])
        cv.itemconfigure(self.note, fill=c["muted"])
        cv.itemconfigure(self.title, fill=c["fg"])
        cv.itemconfigure(self.meta, fill=c["muted"] if self.color == card
                         else mix_color(self.color, c["fg"], 0.75))
        if self.on_color:
            self.on_color()

