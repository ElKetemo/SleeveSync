"""Textos de ayuda que aparecen al pasar el mouse."""
import tkinter as tk

import window_place
from tkinter import ttk

# clave: el texto de la etiqueta, casilla o botón
HELP = {
    "IP del WLED (vacío = solo vista)":
        "La dirección de tu ESP8266, por ejemplo 192.168.1.50. La ves en la "
        "app WLED o en la lista de equipos de tu router. Déjala vacía si solo "
        "usas OpenRGB o quieres ver la vista previa.",
    "Cantidad de LEDs":
        "Cuántos LEDs tiene tu tira. Debe coincidir con la cantidad puesta en "
        "WLED (Config > LED Preferences).",
    "Client ID de Spotify (opcional)":
        "Para los colores y el género de cada canción.\n"
        "1. Entra a developer.spotify.com/dashboard (cuenta Premium).\n"
        "2. Create app.\n"
        "3. En Redirect URIs pon http://127.0.0.1:8888/callback\n"
        "4. Marca Web API y guarda.\n"
        "5. Copia el Client ID y pégalo aquí.",
    "Retraso en ms (Bluetooth)":
        "Si las luces van adelantadas al sonido (parlantes o auriculares "
        "Bluetooth), prueba con 150 y ajusta de a 20. Con cable, déjalo en 0.",
    "Escuchar desde":
        "Automático escucha todo lo que suena en la PC. 'App: ...' escucha "
        "solo esa aplicación. Si no aparece, ábrela y toca Actualizar.",
    "Modo prueba (música simulada)":
        "Mueve las luces con una música inventada, para probar sin reproducir "
        "nada. Desmárcalo para usar tu música.",
    "Al cerrar la ventana":
        "Qué hace la X de la ventana. En la bandeja (junto al reloj, a veces "
        "dentro de la flecha ^) el programa sigue funcionando.",
    "Crear acceso directo en el escritorio":
        "Si mueves la carpeta del programa, créalo de nuevo.",
    "Duración del fundido":
        "Cuánto tarda en pasar de los colores de una canción a los de la "
        "siguiente. Entre 1 y 3 segundos suele verse bien. Todo a la izquierda "
        "lo desactiva.",
    "Abrir el programa al iniciar sesión":
        "Crea una tarea de Windows. Si mueves la carpeta, desmarca y vuelve a "
        "marcar.",
    "Encender las luces solo":
        "Al arrancar con la computadora, empieza sin tocar Iniciar.",
    "Enviar también a OpenRGB":
        "En OpenRGB abre la pestaña SDK Server y toca Start Server. Cierra "
        "iCUE, Aura u otros programas que manejen las luces.",
    "Servidor":
        "Déjalo en 127.0.0.1:6742 si OpenRGB está en esta misma PC. Para otra "
        "PC, pon su IP.",
    "Elegir dispositivos...":
        "Desmarca los que no quieras controlar. Requiere el SDK Server "
        "iniciado.",
    "Reparto":
        "Repetir: cada dispositivo muestra la tira entera. Repartir: la tira "
        "se divide entre todos. No afecta a los que tienen diseño propio.",
    "Perfil":
        "Guarda segmentos, grupos, brillo y ganancia para cambiar entre ellos. "
        "Los cambios no se guardan solos: toca Guardar.",
    "Editando":
        "La tira principal o un dispositivo de OpenRGB con sus propios "
        "efectos. Usa Buscar dispositivos para que aparezcan.",
    "Reacciona a":
        "A qué parte del sonido responde este segmento. Se separa por "
        "frecuencias, así que es aproximado.",
    "Efecto":
        "Automático cambia según la canción y su género. Un Grupo elige solo "
        "entre los efectos de ese grupo.",
    "Invertir": "El efecto se mueve en la dirección contraria.",
    "Brillo": "Intensidad de las luces. Más brillo consume más corriente.",
    "Ganancia":
        "Cuánto reaccionan al sonido. Súbela si casi no se mueven; bájala si "
        "destellan demasiado.",
    "Brillo según el volumen (la barra de brillo pasa a ser el máximo)":
        "Las luces se atenúan cuando la música suena bajo.",
    "Apagar por debajo de":
        "Con menos volumen que este, se apagan. Si no llegan a apagarse, "
        "muévelo hacia -18 dB.",
    "Brillo mínimo": "Lo que queda encendido con el volumen muy bajo.",
    "Detectar el cambio de canción desde Windows":
        "Windows avisa al instante qué suena (Spotify, YouTube, etc.). Con "
        "Spotify, los colores y el género siguen viniendo de Spotify.",
    "Apagar tras silencio (minutos)":
        "Sin sonido durante ese tiempo, las luces se apagan y vuelven solas. "
        "0 = nunca.",
    "Activar atajos globales":
        "Funcionan aunque estés en otro programa. Escribe combinaciones como "
        "Ctrl+Alt+F9 y toca Aplicar atajos.",
    "\u2605 Guardar favorito":
        "Los efectos que se ven ahora se repetirán cada vez que suene esta "
        "canción.",
    "Cambiar colores":
        "Prueba otra combinación para esta canción. Se recuerda; tras 8 toques "
        "vuelve a la original.",
    "Segmento encendido":
        "Desmárcalo para apagar este tramo sin borrarlo.",
    "Usar Spotify (colores y género de la canción)":
        "Opcional: la canción ya se detecta desde Windows. Actívalo si eso no funciona.",
}


class Tooltip:
    DELAY = 350

    def __init__(self, widget, text, colors):
        """colors: función que devuelve el tema actual."""
        self.widget, self.text, self.colors = widget, text, colors
        self.window = self.timer = None
        widget.bind("<Enter>", self.schedule, add="+")
        widget.bind("<Leave>", self.hide, add="+")
        widget.bind("<ButtonPress>", self.hide, add="+")
        widget.bind("<Destroy>", self.hide, add="+")

    def schedule(self, _=None):
        self.hide()
        self.timer = self.widget.after(self.DELAY, self.show)

    def show(self):
        self.timer = None
        c = self.colors()
        self.window = win = tk.Toplevel(self.widget)
        win.wm_overrideredirect(True)
        tk.Label(win, text=self.text, justify="left", wraplength=340,
                 background=c["card"], foreground=c["fg"], padx=10, pady=7,
                 highlightthickness=1, highlightbackground=c["accent"],
                 font=("Segoe UI", 9)).pack()
        win.update_idletasks()
        x = self.widget.winfo_rootx()
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 4
        # que no se salga del monitor donde está el programa
        width, height = win.winfo_reqwidth(), win.winfo_reqheight()
        _, top, _, available = window_place.screen(self.widget)
        if y + height > top + available:
            y = self.widget.winfo_rooty() - height - 4
        x, y = window_place.keep_inside(self.widget, x, y, width, height)
        win.wm_geometry(f"+{x}+{y}")

    def hide(self, _=None):
        try:
            if self.timer:
                self.widget.after_cancel(self.timer)
            if self.window:
                self.window.destroy()
        except tk.TclError:
            pass
        self.timer = self.window = None


def attach_widget(widget, text, colors, add_icon=False):
    """Adjunta un tooltip explícito a un widget."""
    if not text:
        return None
    if add_icon and isinstance(widget, (ttk.Label, ttk.Checkbutton)):
        current = str(widget.cget("text"))
        if "\u24d8" not in current:
            widget.config(text=f"{current} \u24d8")
    return Tooltip(widget, text, colors)


def attach(root, colors, help_map=None):
    """Pone la ayuda en todo lo que tenga texto en help_map (o HELP)."""
    table = HELP if help_map is None else help_map
    tips = []
    for child in root.winfo_children():
        if isinstance(child, (ttk.Label, ttk.Checkbutton, ttk.Button)):
            text = str(child.cget("text"))
            if text in table:
                tips.append(Tooltip(child, table[text], colors))
                if not isinstance(child, ttk.Button):
                    child.config(text=f"{text} \u24d8")
        tips += attach(child, colors, table)
    return tips


_SCROLLABLES = []
_WHEEL_BOUND_ROOTS = set()


def _on_global_wheel(event):
    widget = event.widget
    # sobre una lista desplegada llega como texto; la lista se desplaza sola
    if not widget or isinstance(widget, str):
        return
    # Determine scroll direction/steps (Windows delta ±120, Linux Button-4/5)
    num = getattr(event, "num", None)
    delta = getattr(event, "delta", 0)
    if num == 4 or delta > 0:
        step = -3
    elif num == 5 or delta < 0:
        step = 3
    else:
        return
    px, py = event.x_root, event.y_root
    # Find the mapped scrollable canvas under the pointer (or containing widget)
    for entry in list(_SCROLLABLES):
        tab, canvas, inner = entry
        try:
            if not canvas.winfo_exists() or not tab.winfo_exists():
                _SCROLLABLES.remove(entry)
                continue
            if not canvas.winfo_ismapped():
                continue
            # Check if pointer is inside the tab's area (works over any child widget)
            tx = tab.winfo_rootx()
            ty = tab.winfo_rooty()
            tw = tab.winfo_width()
            th = tab.winfo_height()
            if not (tx <= px < tx + tw and ty <= py < ty + th):
                continue
            # Let Treeview / Text / Listbox keep their own scroll if they have overflow
            wcls = widget.winfo_class()
            if wcls in ("Treeview", "Text", "Listbox"):
                continue
            if inner.winfo_reqheight() > canvas.winfo_height():
                canvas.yview_scroll(step, "units")
                return "break"
        except tk.TclError:
            if entry in _SCROLLABLES:
                _SCROLLABLES.remove(entry)


def scrollable(tab):
    """Marco con barra de desplazamiento dentro de una pestaña."""
    canvas = tk.Canvas(tab, highlightthickness=0, borderwidth=0, width=1,
                       height=1, yscrollincrement=20)
    bar = ttk.Scrollbar(tab, orient="vertical", command=canvas.yview)
    canvas.configure(yscrollcommand=bar.set)
    canvas.pack(side="left", fill="both", expand=True)
    bar.pack(side="right", fill="y")
    inner = ttk.Frame(canvas, padding=(0, 0, 12, 0))
    win_id = canvas.create_window(0, 0, window=inner, anchor="nw")

    def resize(_=None):
        try:
            req_w = inner.winfo_reqwidth()
            req_h = inner.winfo_reqheight()
            canvas.configure(scrollregion=(0, 0, max(req_w, canvas.winfo_width()),
                                           req_h))
        except tk.TclError:
            pass

    def on_canvas_configure(event):
        if event.width > 1:
            canvas.itemconfigure(win_id, width=event.width)
        resize()

    inner.bind("<Configure>", resize)
    canvas.bind("<Configure>", on_canvas_configure)

    entry = (tab, canvas, inner)
    _SCROLLABLES.append(entry)
    root = tab.winfo_toplevel()
    root_id = str(root)
    if root_id not in _WHEEL_BOUND_ROOTS:
        _WHEEL_BOUND_ROOTS.add(root_id)
        for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            root.bind_all(sequence, _on_global_wheel, add="+")

    def cleanup(_=None):
        if entry in _SCROLLABLES:
            _SCROLLABLES.remove(entry)

    canvas.bind("<Destroy>", cleanup, add="+")
    # que la rueda no cambie el valor de las listas al desplazarse
    for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
        tab.unbind_class("TCombobox", sequence)
    return canvas, inner
