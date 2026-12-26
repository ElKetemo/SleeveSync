"""Barra de reproducción y botones, dentro de la franja de la canción."""
import time
import tkinter as tk

import icons
import window_place
from song_header import COVER, mix_color

BUTTON_Y = 22
TICK_MS = 500
FRAME_MS = 35
STAR_YELLOW = "#ffd54a"
BOUNCE = (-5, -7, -3, 1, 2, 0)      # golpe y rebote hacia el lado del botón
POP = (0.75, 1.3, 1.4, 1.15, 0.95, 1.0)
# (botón, distancia al borde derecho, medio ancho): mismo espacio entre todos
BUTTONS = (("volume", 22, 10), ("star", 58, 10), ("next", 93, 9),
           ("play", 132, 14), ("prev", 171, 9), ("colors", 206, 10),
           ("effect", 242, 10))
SIZES = {"effect": 20, "colors": 19, "prev": 18, "play": 28, "next": 18,
         "star": 20, "volume": 20}
ACTIONS = {"prev": "anterior", "play": "pausa", "next": "siguiente",
           "effect": "effect", "colors": "colors", "star": "favorite",
           "volume": "volume"}


def clock(seconds):
    seconds = int(seconds)
    if seconds >= 3600:
        return f"{seconds // 3600}:{seconds // 60 % 60:02d}:{seconds % 60:02d}"
    return f"{seconds // 60}:{seconds % 60:02d}"


class PlayerBar:
    WIDTH = 256     # lugar que ocupan los botones junto al título

    def __init__(self, header, timeline, action, can_show, favorite):
        """action(nombre) controla la reproducción, el efecto y los colores;
        can_show() indica si la ventana está a la vista; favorite() dice si
        la canción actual es favorita."""
        self.header, self.timeline = header, timeline
        self.favorite, self.starred = favorite, False
        self.clicked_star = False
        self.moving, self.tip_window, self.tip_timer = {}, None, None
        self.hover = None
        self.centers = {}
        self.action, self.can_show = action, can_show
        self.drag = None            # posición que se está arrastrando
        self.playing = False
        self.hold_until = 0.0       # no pisar lo que se acaba de tocar
        self.icons, self.icon_theme = {}, None
        cv = self.canvas = header.canvas
        self.bar_y, self.right = 61, 600
        font = ("Segoe UI", 8)
        self.elapsed = cv.create_text(COVER + 20, 61, anchor="w", font=font)
        self.total = cv.create_text(0, 61, anchor="e", font=font)
        self.track = cv.create_line(0, 0, 0, 0, width=3, capstyle="round")
        self.done = cv.create_line(0, 0, 0, 0, width=3, capstyle="round")
        self.knob = cv.create_oval(0, 0, 0, 0, width=0, state="hidden")
        self.items = {name: cv.create_image(0, BUTTON_Y)
                      for name, _, _ in BUTTONS}
        self.middle = cv.create_image(0, BUTTON_Y)      # play / pausa
        self.tips = {}
        # el botón bajo el puntero se calcula aquí, por posición
        cv.bind("<Motion>", self.pointer)
        cv.bind("<Leave>", lambda _: self.set_hover(None))
        cv.bind("<Destroy>", lambda _: self.hide_tip(), add="+")
        cv.bind("<Button-1>", self.click)
        cv.bind("<B1-Motion>", self.move)
        cv.bind("<ButtonRelease-1>", self.release)
        header.player, header.on_color = self, self.recolor
        self.recolor()
        header.layout()
        self.tick()

    # ------------------------------------------------------------- dibujo
    def bar_ends(self):
        return COVER + 58, self.right - 46

    def place(self, width, favorite, bar_y):
        """Lo llama el encabezado: botones junto a favorito, barra abajo."""
        cv = self.canvas
        self.right, self.bar_y = width, bar_y
        # todo pegado a la derecha
        for name, back, _ in BUTTONS:
            self.centers[name] = width - back
            cv.coords(self.items[name], width - back, BUTTON_Y)
        cv.coords(self.middle, width - self.centers_back("play"), BUTTON_Y)
        cv.coords(self.elapsed, COVER + 20, bar_y)
        cv.coords(self.total, width - 10, bar_y)
        cv.coords(self.track, self.bar_ends()[0], bar_y,
                  self.bar_ends()[1], bar_y)
        self.draw()

    def recolor(self):
        """Colores según el tema y la canción."""
        c, cv = self.header.colors, self.canvas
        card = c["card"]
        under = mix_color(self.header.color, card, 0.5)    # tono detrás
        fg = c["fg"]
        for item in (self.elapsed, self.total):
            cv.itemconfigure(item, fill=fg)
        cv.itemconfigure(self.track, fill=mix_color(under, fg, 0.3))
        cv.itemconfigure(self.done, fill=fg)
        cv.itemconfigure(self.knob, fill=fg)
        if self.icon_theme != (fg, card):       # solo al cambiar de tema
            self.icon_theme = (fg, card)
            self.build_icons(fg, card)
        self.draw()

    def build_icons(self, fg, card):
        dim = mix_color(fg, card, 0.35)     # con el puntero encima
        dark = sum(bytes.fromhex(card[1:])) < 384
        yellow = STAR_YELLOW if dark else "#d9a400"
        icons_ = {}
        for hover, color in (("", fg), ("_hover", dim)):
            for name in ("effect", "colors", "prev", "next", "volume"):
                icons_[name + hover] = icons.icon(name, color, SIZES[name])
            icons_["star" + hover] = icons.icon("star", color, SIZES["star"])
            icons_["play" + hover] = icons.icon("circle", color, SIZES["play"])
        icons_["glyph_play"] = icons.icon("play", card, SIZES["play"])
        icons_["glyph_pause"] = icons.icon("pause", card, SIZES["play"])
        icons_["star_on"] = icons.icon("star", yellow, SIZES["star"])
        icons_["star_on_hover"] = icons.icon(
            "star", mix_color(yellow, card, 0.25), SIZES["star"])
        self.icons = icons_
        # cuadros de cada animación, ya listos para cuando se toquen
        self.frames = {
            "star": [icons.icon("star", yellow, max(8, round(20 * k)))
                     for k in POP],
            "effect": icons.sink(fg, SIZES["effect"]),
            "unstar": icons.wobble(fg, SIZES["star"]),
            "colors": icons.rainbow(fg, SIZES["colors"])}
        for name in self.items:
            self.paint(name)

    def centers_back(self, name):
        return next(back for n, back, _ in BUTTONS if n == name)

    def paint(self, name):
        """Imagen en reposo (o señalada) de un botón."""
        if name in self.moving or not self.icons:
            return
        key = "star_on" if name == "star" and self.starred else name
        if self.hover == name:
            key += "_hover"
        self.canvas.itemconfigure(self.items[name], image=self.icons[key])

    def current(self):
        """(posición, duración) ahora, o None si no hay datos."""
        state = self.timeline.state
        if not state or state["duration"] <= 0:
            return None
        position = state["position"]
        if state["playing"]:
            position += time.monotonic() - state["read"]
        return min(position, state["duration"]), state["duration"]

    def draw(self):
        cv = self.canvas
        state, now = self.timeline.state, self.current()
        starred = bool(self.favorite())
        appeared = starred and not self.starred
        # solo si la quitó de la misma canción, no al pasar a otra
        removed = self.starred and not starred and self.clicked_star
        self.starred, self.clicked_star = starred, False
        if appeared and self.can_animate():
            self.animate("star", 0)
        elif removed and self.can_animate():
            self.wobble_star(0)
        else:
            self.paint("star")
        if state and time.monotonic() >= self.hold_until:
            self.playing = state["playing"]
        cv.itemconfigure(self.middle, image=self.icons.get(
            "glyph_pause" if self.playing else "glyph_play", ""))
        left, right = self.bar_ends()
        if now is None:
            cv.itemconfigure(self.elapsed, text="–:––")
            cv.itemconfigure(self.total, text="–:––")
            cv.itemconfigure(self.done, state="hidden")
            cv.itemconfigure(self.knob, state="hidden")
            return
        position, duration = now
        if self.drag is not None:
            position = self.drag
        x = left + (right - left) * position / duration
        cv.itemconfigure(self.elapsed, text=clock(position))
        cv.itemconfigure(self.total, text=clock(duration))
        cv.coords(self.done, left, self.bar_y, max(left + 0.1, x), self.bar_y)
        cv.itemconfigure(self.done, state="normal")
        cv.coords(self.knob, x - 5, self.bar_y - 5, x + 5,
                  self.bar_y + 5)
        cv.itemconfigure(self.knob, state="normal" if state["can_seek"]
                         else "hidden")

    # ------------------------------------------------------------- uso
    def button_at(self, x, y):
        if abs(y - BUTTON_Y) > 16:
            return None
        for name, _, half in BUTTONS:
            if name in self.centers and abs(x - self.centers[name]) <= half + 7:
                return name
        return None

    def pointer(self, event):
        if event.y <= 40:       # más abajo están la barra y el enlace
            self.set_hover(self.button_at(event.x, event.y))
        elif self.hover:
            self.set_hover(None)

    def set_hover(self, name):
        if name == self.hover:
            return
        previous, self.hover = self.hover, name
        self.hide_tip()
        if previous:
            self.paint(previous)
            self.canvas.config(cursor="")
        if name:
            self.paint(name)
            self.canvas.config(cursor="hand2")
            if self.tip_text(name):
                self.tip_timer = self.canvas.after(450, self.show_tip, name)

    def tip_text(self, name):
        """Lo que hará el botón según cómo esté ahora."""
        if name == "play":
            name = "pause" if self.playing else "play"
        elif name == "star" and self.starred:
            name = "unstar"
        return self.tips.get(name)

    def click(self, event):
        name = self.button_at(event.x, event.y)
        if not name:
            self.grab(event)
            return
        self.hide_tip()
        if name == "play":
            self.playing = not self.playing
            self.hold_until = time.monotonic() + 1.5
            self.draw()
        if self.can_animate():
            if name in ("prev", "next"):
                self.bounce(name, 1 if name == "prev" else -1, 0)
            elif name in ("effect", "colors"):
                self.animate(name, 0)
        if name == "star":
            self.clicked_star = True
        self.action(ACTIONS[name])
        if name == "star":
            self.clicked_star = True
            self.draw()
        elif name in ("prev", "play", "next"):
            self.canvas.after(300, self.timeline.poke.set)

    # ------------------------------------------------------------- animación
    def can_animate(self):
        return self.header.animate and self.header.visible()

    def bounce(self, name, sign, step):
        if step == 0 and name in self.moving:
            return                  # ya se está moviendo
        self.moving[name] = True
        self.canvas.coords(self.items[name],
                           self.centers[name] + sign * BOUNCE[step], BUTTON_Y)
        if step + 1 < len(BOUNCE):
            self.canvas.after(FRAME_MS, self.bounce, name, sign, step + 1)
        else:
            del self.moving[name]

    def animate(self, name, step):
        if step == 0 and name in self.moving:
            return
        frames = self.frames[name]
        stop = name == "star" and not self.starred
        if step < len(frames) and not stop and self.header.visible():
            self.moving[name] = True
            self.canvas.itemconfigure(self.items[name], image=frames[step])
            self.canvas.after(FRAME_MS + 5, self.animate, name, step + 1)
            return
        self.moving.pop(name, None)
        self.paint(name)

    def wobble_star(self, step):
        if step == 0:
            if "star" in self.moving:
                self.moving.pop("star")
        frames = self.frames["unstar"]
        if step < len(frames) and not self.starred and self.header.visible():
            self.moving["star"] = True
            self.canvas.itemconfigure(self.items["star"], image=frames[step])
            self.canvas.after(FRAME_MS + 5, self.wobble_star, step + 1)
            return
        self.moving.pop("star", None)
        self.paint("star")

    # ------------------------------------------------------------- ayuda
    def hide_tip(self):
        try:
            if self.tip_timer:
                self.canvas.after_cancel(self.tip_timer)
            if self.tip_window:
                self.tip_window.destroy()
        except tk.TclError:
            pass
        self.tip_timer = self.tip_window = None

    def show_tip(self, name):
        self.tip_timer = None
        cv, c = self.canvas, self.header.colors
        win = self.tip_window = tk.Toplevel(cv)
        win.wm_overrideredirect(True)
        tk.Label(win, text=self.tip_text(name), background=c["card"],
                 foreground=c["fg"], relief="solid", borderwidth=1,
                 padx=6, pady=3).pack()
        win.update_idletasks()
        x = cv.winfo_rootx() + self.centers[name] - win.winfo_reqwidth() // 2
        x, y = window_place.keep_inside(
            cv, x, cv.winfo_rooty() + BUTTON_Y + 20,
            win.winfo_reqwidth(), win.winfo_reqheight())
        win.wm_geometry(f"+{x}+{y}")

    def position_at(self, x):
        left, right = self.bar_ends()
        now = self.current()
        return now[1] * min(1.0, max(0.0, (x - left) / max(1, right - left)))

    def grab(self, event):
        left, right = self.bar_ends()
        if (self.current() and self.timeline.state["can_seek"]
                and abs(event.y - self.bar_y) <= 8
                and left - 8 <= event.x <= right + 8):
            self.drag = self.position_at(event.x)
            self.draw()

    def move(self, event):
        if self.drag is not None and self.current():
            self.drag = self.position_at(event.x)
            self.draw()

    def release(self, _):
        if self.drag is None:
            return
        target, self.drag = self.drag, None
        if self.timeline.state:     # mostrarlo ya, sin esperar a Windows
            self.timeline.state = dict(self.timeline.state, position=target,
                                       read=time.monotonic())
            self.timeline.seek(target)
        self.draw()

    def tick(self):
        """Dos veces por segundo, y solo mientras se ve."""
        if self.can_show():
            self.timeline.wanted.set()
            self.draw()
        else:
            self.timeline.wanted.clear()
        self.canvas.after(TICK_MS, self.tick)
