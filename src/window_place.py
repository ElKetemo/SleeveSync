"""Abre las ventanas en el centro del monitor donde está la principal."""
import sys
import tkinter as tk


def work_area(parent):
    """(x, y, ancho, alto) del monitor de `parent`; solo en Windows."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class Info(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD), ("monitor", wintypes.RECT),
                        ("work", wintypes.RECT), ("flags", wintypes.DWORD)]

        user32 = ctypes.WinDLL("user32")        # copia propia de la librería
        user32.MonitorFromWindow.restype = wintypes.HANDLE
        user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
        user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE,
                                           ctypes.POINTER(Info)]
        monitor = user32.MonitorFromWindow(int(parent.wm_frame(), 16), 2)
        info = Info(cbSize=ctypes.sizeof(Info))
        if not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
            return None
        r = info.work
        return r.left, r.top, r.right - r.left, r.bottom - r.top
    except Exception:
        return None


def screen(widget):
    """(x, y, ancho, alto) del monitor donde está el programa."""
    top = widget.winfo_toplevel()
    # una ayuda o panel flotante: mirar la ventana de la que cuelga
    while top.wm_overrideredirect() and top.master is not None:
        top = top.master.winfo_toplevel()
    return work_area(top) or (0, 0, widget.winfo_screenwidth(),
                              widget.winfo_screenheight() - 40)


def keep_inside(widget, x, y, width, height):
    """Corrige la posición para que no se salga de ese monitor."""
    left, top, w, h = screen(widget)
    return (max(left, min(x, left + w - width - 4)),
            max(top, min(y, top + h - height)))


def center(win, parent):
    """Ubica `win` cuando ya tiene su tamaño."""
    def place():
        try:
            win.update_idletasks()
            w, h = win.winfo_reqwidth(), win.winfo_reqheight()
            x, y, aw, ah = work_area(parent) or (
                parent.winfo_rootx(), parent.winfo_rooty(),
                parent.winfo_width(), parent.winfo_height())
            # el margen deja lugar para la barra de título
            win.geometry(f"+{x + max(0, (aw - w) // 2)}"
                         f"+{y + max(0, (ah - h - 30) // 2)}")
        except tk.TclError:
            pass                # la ventana ya se cerró

    win.after_idle(place)
