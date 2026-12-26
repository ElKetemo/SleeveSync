"""Volumen principal de Windows.

Se usa el volumen general y no el de la aplicación, para no bajar la señal
que escucha el programa. Todo corre en un hilo propio, porque Windows no deja
mezclar en el mismo hilo esta librería con la detección de canciones.
"""
import sys
from concurrent.futures import ThreadPoolExecutor

_control = None


def _start():
    """Prepara el hilo para hablar con Windows."""
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.ole32.CoInitializeEx(None, 0)
        if not hasattr(sys, "coinit_flags"):
            sys.coinit_flags = 0        # que comtypes use el mismo modo


_worker = ThreadPoolExecutor(max_workers=1, initializer=_start)


def _endpoint():
    from pycaw.pycaw import AudioUtilities

    device = AudioUtilities.GetSpeakers()
    ready = getattr(device, "EndpointVolume", None)
    if ready is not None:       # versiones nuevas de pycaw
        return ready
    from ctypes import POINTER, cast

    from comtypes import CLSCTX_ALL
    from pycaw.pycaw import IAudioEndpointVolume

    raw = device.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
    return cast(raw, POINTER(IAudioEndpointVolume))


def _get():
    global _control
    _control = _endpoint()      # de nuevo: la salida pudo haber cambiado
    return round(_control.GetMasterVolumeLevelScalar() * 100)


def _put(level):
    try:
        _control.SetMasterVolumeLevelScalar(level / 100, None)
        _control.SetMute(0, None)
    except Exception as error:
        print(f"[volumen] {error}")


def get():
    """Volumen de 0 a 100, o None si no se puede."""
    try:
        return _worker.submit(_get).result(timeout=2)
    except Exception as error:
        print(f"[volumen] {error}")
        return None


def put(level):
    _worker.submit(_put, level)
