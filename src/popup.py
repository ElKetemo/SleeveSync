"""Paneles flotantes con los colores del tema (lista de géneros, volumen)."""
import tkinter as tk

import window_place


class Popup:
    current = None

    def __init__(self, parent, colors):
        if Popup.current:
            Popup.current.close()
        Popup.current = self
        self.c = colors
        win = self.win = tk.Toplevel(parent)
        win.withdraw()
        win.wm_overrideredirect(True)
        win.configure(background=colors["empty"])
        self.body = tk.Frame(win, background=colors["card"], padx=4, pady=4)
        self.body.pack(padx=1, pady=1)
        win.bind("<Escape>", lambda _: self.close())
        win.bind("<Button-1>", self.outside, add="+")
        win.bind("<FocusOut>", self.focus_lost)

    def show(self, x, y):
        """(x, y): esquina superior derecha, en la pantalla."""
        win = self.win
        win.update_idletasks()
        width = win.winfo_reqwidth()
        x, y = window_place.keep_inside(win.master, x - width, y, width,
                                        win.winfo_reqheight())
        win.wm_geometry(f"+{x}+{y}")
        win.deiconify()
        win.lift()
        win.focus_force()
        try:
            win.grab_set()      # un clic fuera llega aquí y la cierra
        except tk.TclError:
            pass

    def outside(self, event):
        win = self.win
        x, y = event.x_root - win.winfo_rootx(), event.y_root - win.winfo_rooty()
        if not (0 <= x < win.winfo_width() and 0 <= y < win.winfo_height()):
            self.close()

    def focus_lost(self, _):
        def check():
            try:
                focus = self.win.focus_displayof()
                if focus is None or focus.winfo_toplevel() is not self.win:
                    self.close()
            except (tk.TclError, KeyError, AttributeError):
                self.close()

        self.win.after(100, check)

    def close(self):
        if Popup.current is self:
            Popup.current = None
        try:
            self.win.grab_release()
            self.win.destroy()
        except tk.TclError:
            pass


def choice_list(parent, colors, options, selected, pick, x, y):
    """options: [(valor, texto)]. Llama pick(valor) al elegir."""
    popup = Popup(parent, colors)

    def choose(value):
        popup.close()
        pick(value)

    for value, text in options:
        row = tk.Label(popup.body, anchor="w", padx=10, pady=3, cursor="hand2",
                       text=("● " if value == selected else "    ") + text,
                       background=colors["card"], foreground=colors["fg"])
        row.pack(fill="x")
        row.bind("<Enter>", lambda _, r=row: r.config(
            background=colors["accent"], foreground="#ffffff"))
        row.bind("<Leave>", lambda _, r=row: r.config(
            background=colors["card"], foreground=colors["fg"]))
        row.bind("<Button-1>", lambda _, v=value: choose(v))
    popup.show(x, y)
    return popup


def volume_slider(parent, colors, value, change, x, y):
    """Deslizador horizontal de 0 a 100."""
    popup = Popup(parent, colors)
    width, left = 180, 10
    canvas = tk.Canvas(popup.body, width=width + 56, height=26, cursor="hand2",
                       background=colors["card"], highlightthickness=0)
    canvas.pack()
    canvas.create_line(left, 13, left + width, 13, width=4,
                       fill=colors["empty"], capstyle="round")
    done = canvas.create_line(left, 13, left, 13, width=4,
                              fill=colors["accent"], capstyle="round")
    knob = canvas.create_oval(0, 0, 0, 0, width=0, fill=colors["fg"])
    text = canvas.create_text(width + 52, 13, anchor="e", fill=colors["fg"])

    def draw(level):
        x_ = left + width * level / 100
        canvas.coords(done, left, 13, max(left + 0.1, x_), 13)
        canvas.coords(knob, x_ - 6, 7, x_ + 6, 19)
        canvas.itemconfigure(text, text=f"{level}%")

    def move(event):
        level = round(min(1.0, max(0.0, (event.x - left) / width)) * 100)
        draw(level)
        change(level)

    canvas.bind("<Button-1>", move)
    canvas.bind("<B1-Motion>", move)
    popup.win.bind("<MouseWheel>", lambda e: wheel(5 if e.delta > 0 else -5))

    def wheel(step):
        nonlocal value
        value = min(100, max(0, value + step))
        draw(value)
        change(value)

    canvas.bind("<ButtonRelease-1>", lambda e: remember(e), add="+")

    def remember(event):
        nonlocal value
        value = round(min(1.0, max(0.0, (event.x - left) / width)) * 100)

    draw(value)
    popup.show(x, y)
    return popup
