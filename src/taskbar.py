"""Punto verde sobre el botón de la barra de tareas (solo Windows).

El icono del botón puede quedar fijo por el acceso directo, así que se usa la
marca superpuesta que ofrece Windows (ITaskbarList3::SetOverlayIcon).
"""
import ctypes
import uuid
from ctypes import wintypes

_taskbar = None


def _guid(text):
    return (ctypes.c_ubyte * 16).from_buffer_copy(uuid.UUID(text).bytes_le)


def _method(obj, index, *types):
    table = ctypes.cast(obj, ctypes.POINTER(
        ctypes.POINTER(ctypes.c_void_p))).contents
    return ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p,
                              *types)(table[index])


def _get():
    global _taskbar
    if _taskbar is None:
        ole = ctypes.WinDLL("ole32")
        ole.CoInitialize(None)      # si ya estaba iniciado, no pasa nada
        obj = ctypes.c_void_p()
        if ole.CoCreateInstance(
                _guid("56fdf344-fd6d-11d0-958a-006097c9a090"), None, 1,
                _guid("ea1afb91-9e28-4b86-90e9-9e9f8a5eefaf"),
                ctypes.byref(obj)):
            raise OSError("No se pudo acceder a la barra de tareas")
        _method(obj, 3)(obj)        # HrInit
        _taskbar = obj
    return _taskbar


def set_overlay(window_id, icon_path, text=""):
    """icon_path: un .ico, o None para quitar la marca."""
    user32 = ctypes.WinDLL("user32")
    user32.GetParent.argtypes = [wintypes.HWND]
    user32.GetParent.restype = wintypes.HWND
    user32.LoadImageW.argtypes = [
        wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT, ctypes.c_int,
        ctypes.c_int, wintypes.UINT]
    user32.LoadImageW.restype = wintypes.HANDLE
    user32.DestroyIcon.argtypes = [wintypes.HANDLE]
    icon = (user32.LoadImageW(None, icon_path, 1, 16, 16, 0x10)
            if icon_path else None)
    obj = _get()
    _method(obj, 18, wintypes.HWND, wintypes.HANDLE, wintypes.LPCWSTR)(
        obj, user32.GetParent(window_id), icon, text)
    if icon:
        user32.DestroyIcon(icon)    # la barra guarda su copia
