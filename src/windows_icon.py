"""Pone nuestro icono en la barra de tareas de Windows.

Con el Python de la Microsoft Store no alcanza con identificar el proceso:
hay que ponerle la identidad y el icono directamente a la ventana.
"""
import ctypes
import uuid
from ctypes import wintypes

APP_ID = "SleeveSync"


class GUID(ctypes.Structure):
    _fields_ = [("data", ctypes.c_ubyte * 16)]

    def __init__(self, text):
        super().__init__()
        self.data[:] = uuid.UUID(text).bytes_le


class PROPERTYKEY(ctypes.Structure):
    _fields_ = [("fmtid", GUID), ("pid", wintypes.DWORD)]


class PROPVARIANT(ctypes.Structure):
    _fields_ = [("vt", ctypes.c_ushort), ("r1", ctypes.c_ushort),
                ("r2", ctypes.c_ushort), ("r3", ctypes.c_ushort),
                ("text", ctypes.c_wchar_p), ("padding", ctypes.c_void_p)]


def set_window(hwnd, icon_path, command):
    """Identidad, icono y comando de la ventana (para poder anclarla)."""
    shell = ctypes.windll.shell32
    shell.SHGetPropertyStoreForWindow.argtypes = [
        wintypes.HWND, ctypes.POINTER(GUID),
        ctypes.POINTER(ctypes.c_void_p)]
    shell.SHGetPropertyStoreForWindow.restype = ctypes.c_long
    store = ctypes.c_void_p()
    iid = GUID("886d8eeb-8cf2-4446-8d02-cdba1dbdcf99")     # IPropertyStore
    if shell.SHGetPropertyStoreForWindow(hwnd, ctypes.byref(iid),
                                         ctypes.byref(store)):
        raise OSError("No se pudo leer la ventana")
    table = ctypes.cast(store, ctypes.POINTER(
        ctypes.POINTER(ctypes.c_void_p))).contents
    set_value = ctypes.WINFUNCTYPE(
        ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(PROPERTYKEY),
        ctypes.POINTER(PROPVARIANT))(table[6])
    release = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(table[2])
    fmtid = "9f4c2855-9f79-4b39-a8d0-e1d42de1d5f3"
    try:
        # el ID (5) va al final: Windows lee los demás en ese momento
        for pid, text in ((2, command), (4, "SleeveSync"),
                          (3, f"{icon_path},0"), (5, APP_ID)):
            key = PROPERTYKEY(GUID(fmtid), pid)
            value = PROPVARIANT(31, 0, 0, 0, text, None)    # VT_LPWSTR
            if set_value(store, ctypes.byref(key), ctypes.byref(value)):
                raise OSError(f"No se pudo fijar la propiedad {pid}")
    finally:
        release(store)
