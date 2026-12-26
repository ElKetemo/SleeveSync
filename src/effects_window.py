"""Ventana para elegir qué se superpone durante las variaciones."""
import tkinter as tk
from tkinter import ttk

import numpy as np

import effects
import names
import variations
import window_place
from song_header import mix_color

COLUMNS = 5
CELLS, CELL, TICK_MS, PREVIEW_S = 48, 12, 46, 5


class EffectsWindow:
    TITLE, HELP = "var_effects_title", "var_effects_help"

    def selected(self):
        return self.app.var_pool

    def store(self, keys):
        self.app.set_var_pool(keys)

    def sections(self):
        return (("var_layers", variations.KINDS),
                ("var_program_effects", self.all_effects()))

    def presets(self):
        return (("var_select_all", lambda: (*variations.KINDS,
                                            *effects.EFFECTS)),
                ("var_recommended", lambda: variations.KINDS))

    def header(self, frame, row):
        """Controles extra arriba; devuelve la fila siguiente."""
        return row

    def all_effects(self):
        return sorted(effects.EFFECTS,
                      key=lambda e: names.effect(self.app.lang, e).lower())

    def __init__(self, app, colors):
        self.app, self.c = app, colors
        self.chips, self.closing = {}, False
        win = self.win = tk.Toplevel(app.root)
        win.title(app.tr(self.TITLE))
        win.configure(background=colors["bg"])
        win.resizable(False, False)
        win.transient(app.root)
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.bind("<Escape>", lambda _: self.close())
        window_place.center(win, app.root)
        self.preview_timer = None

        frame = ttk.Frame(win, padding=14)
        frame.pack()
        ttk.Label(frame, text=app.tr(self.HELP)).grid(
            row=0, column=0, columnspan=COLUMNS, sticky="w")
        top = self.header(frame, 1)
        self.preview_name = ttk.Label(frame, text=app.tr("var_preview"))
        self.preview_name.grid(row=top, column=0, columnspan=COLUMNS,
                               sticky="w", pady=(8, 2))
        self.strip = tk.Canvas(frame, width=CELLS * CELL, height=22,
                               background="#000000", highlightthickness=0)
        self.strip.grid(row=top + 1, column=0, columnspan=COLUMNS)
        self.cells = [self.strip.create_rectangle(
            i * CELL, 0, (i + 1) * CELL - 2, 22, width=0, fill="#000000")
            for i in range(CELLS)]
        row = top + 2
        for title, keys in self.sections():
            ttk.Label(frame, text=app.tr(title),
                      font=("Segoe UI", 10, "bold")).grid(
                          row=row, column=0, columnspan=COLUMNS,
                          sticky="w", pady=(10, 4))
            for i, key in enumerate(keys):
                self.chip(frame, key).grid(
                    row=row + 1 + i // COLUMNS, column=i % COLUMNS,
                    sticky="ew", padx=2, pady=2)
            row += 2 + (len(keys) - 1) // COLUMNS

        buttons = ttk.Frame(frame)
        buttons.grid(row=row, column=0, columnspan=COLUMNS, sticky="ew",
                     pady=(12, 0))
        for text, keys in self.presets():
            ttk.Button(buttons, text=app.tr(text),
                       command=lambda k=keys: self.select(k())).pack(
                           side="left", padx=(0, 6))
        ttk.Button(buttons, text=app.tr("var_close"),
                   command=self.close).pack(side="right")

    def label(self, key):
        if key in variations.KINDS:
            return self.app.tr(f"var_kind_{key}")
        return names.effect(self.app.lang, key)

    def colors_for(self, on):
        c = self.c
        return (c["accent"], "#ffffff") if on else (c["empty"], c["fg"])

    def chip(self, parent, key):
        bg, fg = self.colors_for(key in self.selected())
        chip = tk.Label(parent, text=self.label(key), bg=bg, fg=fg,
                        padx=8, pady=4, width=16, cursor="hand2",
                        takefocus=True)
        for event in ("<Button-1>", "<space>", "<Return>"):
            chip.bind(event, lambda _, k=key: self.toggle(k))
        self.chips[key] = chip
        return chip

    def paint(self, key, was_on):
        """Fundido de color al marcar o desmarcar."""
        chip = self.chips[key]
        start = self.colors_for(was_on)
        end = self.colors_for(key in self.selected())

        def apply(t):
            chip.config(bg=mix_color(start[0], end[0], t),
                        fg=mix_color(start[1], end[1], t))

        self.app.animator.run(f"chip-{key}", apply)

    def toggle(self, key):
        self.preview(key)
        pool = set(self.selected())
        pool.symmetric_difference_update([key])
        if pool:                    # tiene que quedar al menos uno
            self.select(pool)

    def select(self, keys):
        before = set(self.selected())
        keys = set(keys)
        self.store([k for k in self.chips if k in keys])
        for key in before ^ keys:
            self.paint(key, key in before)

    # ------------------------------------------------------ vista previa
    def preview(self, key):
        """Muestra unos segundos cómo se ve, con música simulada."""
        self.stop_preview()
        self.preview_name.config(text=self.label(key))
        palette = effects.palette_from_seed(effects.seeded("preview"))
        self.kind, self.time = key, 0.0
        self.rng = np.random.default_rng(1)
        if key in variations.KINDS:
            self.renderer = variations.Overlay()
            self.renderer.kinds = [key]
            x = np.linspace(0, 1, CELLS)[:, None]
            colors = np.asarray(palette, dtype=float)
            self.base = 0.6 * (colors[0] * (1 - x) + colors[-1] * x)
        else:
            self.renderer = effects.Show(CELLS)
            self.renderer.new_song("preview", palette)
        self.palette = palette
        self.tick()

    def sound(self):
        """Un cuadro de música inventada: un golpe cada medio segundo."""
        before, self.time = self.time, self.time + 1 / effects.FPS
        since = self.time % 0.5
        level = float(np.exp(-since * 6))
        bands = np.clip(level * 0.6 + self.rng.random(32) * 0.4, 0, 1)
        return {"bass": level, "mid": 0.3 + 0.4 * level,
                "high": float(self.rng.random()), "bands": bands,
                "beat": int(self.time * 2) != int(before * 2),
                "silent": False, "sources": {}}

    def tick(self):
        self.preview_timer = None
        if self.closing or not self.win.winfo_viewable():
            return
        try:
            for _ in range(2):      # los efectos avanzan a 43 cuadros/s
                feats = self.sound()
                if self.kind in variations.KINDS:
                    frame = self.renderer.apply(
                        self.base, 1.0, 1, self.palette, feats["beat"],
                        120, 1 / effects.FPS)
                else:
                    frame = self.renderer.render(feats, self.kind, 120)
            pixels = (np.clip(frame, 0, 1) * 255).astype(int)
            for cell, (r, g, b) in zip(self.cells, pixels):
                self.strip.itemconfigure(cell, fill=f"#{r:02x}{g:02x}{b:02x}")
        except Exception as error:      # la vista previa nunca corta la app
            print(f"[vista previa] {error}")
            return
        if self.time < PREVIEW_S:
            self.preview_timer = self.win.after(TICK_MS, self.tick)

    def stop_preview(self):
        if self.preview_timer:
            self.win.after_cancel(self.preview_timer)
            self.preview_timer = None

    def close(self):
        if self.closing:
            return
        self.closing = True
        self.stop_preview()
        self.win.destroy()

    def alive(self):
        return not self.closing and self.win.winfo_exists()


class GenreWindow(EffectsWindow):
    """Qué efectos usa "Automático" en cada género."""
    TITLE, HELP = "genre_fx_title", "genre_fx_help"
    genre = None

    def genres(self):
        return [g for g in effects.GENRE_KEYS if g != effects.NO_GENRE]

    def selected(self):
        return (self.app.genre_data["pools"].get(self.genre)
                or effects.GENRE_POOLS[self.genre])

    def store(self, keys):
        pools = self.app.genre_data["pools"]
        if set(keys) == set(effects.GENRE_POOLS[self.genre]):
            pools.pop(self.genre, None)     # igual que de fábrica
        else:
            pools[self.genre] = keys
        self.app.save_genres()

    def sections(self):
        return (("var_program_effects", self.all_effects()),)

    def presets(self):
        return (("var_select_all", lambda: effects.EFFECTS),
                ("var_recommended",
                 lambda: effects.GENRE_POOLS[self.genre]))

    def header(self, frame, row):
        self.genre = self.genre or self.genres()[0]
        labels = {names.genre(self.app.lang, g): g for g in self.genres()}
        chosen = tk.StringVar(
            value=names.genre(self.app.lang, self.genre))
        combo = ttk.Combobox(frame, textvariable=chosen, state="readonly",
                             values=list(labels), width=20)
        combo.grid(row=row, column=0, columnspan=2, sticky="w", pady=(8, 0))

        def choose(_):
            self.genre = labels[chosen.get()]
            for key, chip in self.chips.items():
                bg, fg = self.colors_for(key in self.selected())
                chip.config(bg=bg, fg=fg)

        combo.bind("<<ComboboxSelected>>", choose)
        return row + 1
