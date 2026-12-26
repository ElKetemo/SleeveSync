"""Atajos de teclado globales (solo Windows, sin librerías extra)."""
import sys
import threading

ACTIONS = {"encender": "Iniciar / Detener", "efecto": "Cambiar efecto",
           "perfil": "Perfil siguiente", "favorito": "Guardar favorito"}
# Con F9-F12 no se pisa AltGr (que en teclados en español es Ctrl+Alt)
DEFAULTS = {"encender": "Ctrl+Alt+F9", "efecto": "Ctrl+Alt+F10",
            "perfil": "Ctrl+Alt+F11", "favorito": "Ctrl+Alt+F12"}
MODIFIERS = {"alt": 1, "ctrl": 2, "control": 2, "shift": 4, "mayus": 4,
             "mayús": 4, "win": 8}
KEYS = {"espacio": 0x20, "izquierda": 0x25, "arriba": 0x26, "derecha": 0x27,
        "abajo": 0x28, "repag": 0x21, "avpag": 0x22, "inicio": 0x24,
        "fin": 0x23, "insert": 0x2D, "supr": 0x2E}
# se guardan en español; también se aceptan y se muestran en inglés
ENGLISH = {"espacio": "Space", "izquierda": "Left", "arriba": "Up",
           "derecha": "Right", "abajo": "Down", "repag": "PageUp",
           "avpag": "PageDown", "inicio": "Home", "fin": "End",
           "insert": "Insert", "supr": "Delete", "mayús": "Shift",
           "shift": "Shift"}
SPANISH = {"espacio": "Espacio", "izquierda": "Izquierda", "arriba": "Arriba",
           "derecha": "Derecha", "abajo": "Abajo", "repag": "RePág",
           "avpag": "AvPág", "inicio": "Inicio", "fin": "Fin",
           "insert": "Insert", "supr": "Supr", "mayús": "Mayús",
           "shift": "Mayús"}
ALIASES = {shown.lower(): key
           for names in (ENGLISH, SPANISH) for key, shown in names.items()}
# teclas modificadoras según el nombre que les da Tk
HELD = {"control_l": "Ctrl", "control_r": "Ctrl", "alt_l": "Alt",
        "alt_r": "Alt", "iso_level3_shift": "Alt", "shift_l": "Mayús",
        "shift_r": "Mayús", "win_l": "Win", "win_r": "Win",
        "super_l": "Win", "super_r": "Win"}
KEYSYMS = {"space": "espacio", "left": "izquierda", "up": "arriba",
           "right": "derecha", "down": "abajo", "prior": "repag",
           "next": "avpag", "home": "inicio", "end": "fin",
           "insert": "insert", "delete": "supr"}


def display(text, lang):
    """'Ctrl+Alt+espacio' -> como se muestra en cada idioma."""
    names = ENGLISH if lang == "en" else SPANISH
    parts = [p.strip() for p in text.split("+") if p.strip()]
    return "+".join(names.get(ALIASES.get(p.lower(), p.lower()), p)
                    for p in parts)


def token(keysym, keycode, windows):
    """Nombre de la tecla principal, o None si no sirve para un atajo."""
    if windows:             # en Windows keycode es el código de la tecla
        if 0x30 <= keycode <= 0x39 or 0x41 <= keycode <= 0x5A:
            return chr(keycode)
        if 0x70 <= keycode <= 0x87:
            return f"F{keycode - 0x6F}"
        return next((n for n, code in KEYS.items() if code == keycode), None)
    low = keysym.lower()
    if len(low) == 1 and low.isascii() and low.isalnum():
        return low.upper()
    if low[:1] == "f" and low[1:].isdigit():
        return low.upper()
    return KEYSYMS.get(low)


def combine(held, key):
    order = ("Ctrl", "Alt", "Mayús", "Win")
    return "+".join([m for m in order if m in held] + [key])
NO_REPEAT = 0x4000


def parse(text):
    """'Ctrl+Alt+F9' -> (modificadores, tecla) para Windows."""
    parts = [p.strip().lower() for p in text.split("+") if p.strip()]
    mods, key = 0, None
    for part in parts:
        part = ALIASES.get(part, part)
        if part in MODIFIERS:
            mods |= MODIFIERS[part]
            continue
        if key is not None:
            raise ValueError(f"'{text}': usa una sola tecla además de Ctrl/Alt")
        if len(part) == 1 and part.isascii() and part.isalnum():
            key = ord(part.upper())
        elif part[0] == "f" and part[1:].isdigit() and 1 <= int(part[1:]) <= 24:
            key = 0x6F + int(part[1:])
        elif part in KEYS:
            key = KEYS[part]
        else:
            raise ValueError(f"Tecla desconocida: {part}")
    if key is None or not mods & (1 | 2 | 8):
        raise ValueError(f"'{text}': combina Ctrl, Alt o Win con una tecla")
    return mods, key


class Hotkeys(threading.Thread):
    """Registra los atajos y llama a on_press(acción) desde su propio hilo."""

    def __init__(self, bindings, on_press, on_problem):
        """bindings: {acción: texto}. Los vacíos se ignoran."""
        super().__init__(daemon=True)
        self.bindings = {a: parse(t) for a, t in bindings.items() if t.strip()}
        if len(set(self.bindings.values())) != len(self.bindings):
            raise ValueError("Hay dos acciones con el mismo atajo")
        self.on_press, self.on_problem = on_press, on_problem
        self.ready = threading.Event()
        self.thread_id = None

    def run(self):
        if sys.platform != "win32":
            self.ready.set()
            return
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        msg = wintypes.MSG()
        user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)   # crea la cola
        self.thread_id = ctypes.windll.kernel32.GetCurrentThreadId()
        actions, failed = list(self.bindings), []
        for i, action in enumerate(actions, 1):
            mods, key = self.bindings[action]
            if not user32.RegisterHotKey(None, i, mods | NO_REPEAT, key):
                failed.append(action)
        self.ready.set()
        if failed:
            self.on_problem(failed)
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == 0x0312 and 1 <= msg.wParam <= len(actions):
                self.on_press(actions[msg.wParam - 1])
        for i in range(1, len(actions) + 1):
            user32.UnregisterHotKey(None, i)

    def close(self):
        self.ready.wait(1)
        if self.thread_id:
            import ctypes
            ctypes.windll.user32.PostThreadMessageW(self.thread_id, 0x12, 0, 0)
            self.join(timeout=1)
