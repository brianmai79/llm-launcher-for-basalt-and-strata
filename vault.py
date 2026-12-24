"""Un segreto su disco, cifrato da Windows: lo rilegge solo questo utente su questo PC."""
import ctypes
from ctypes import wintypes
from pathlib import Path


class _Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.c_void_p)]


def _crypt(function, raw):
    buffer, out = ctypes.create_string_buffer(raw, len(raw)), _Blob()
    given = _Blob(len(raw), ctypes.addressof(buffer))
    if not getattr(ctypes.windll.crypt32, function)(ctypes.byref(given), None, None, None, None, 1, ctypes.byref(out)):  # 1 = nessuna finestra
        raise OSError("Windows non ha cifrato o decifrato la chiave")
    try:
        return ctypes.string_at(out.data, out.size)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(out.data))


def save(file, text):
    """Testo vuoto = togli il segreto."""
    if text:
        Path(file).write_bytes(_crypt("CryptProtectData", text.encode()))
    else:
        Path(file).unlink(missing_ok=True)


def load(file):
    """Vuoto se non c'e' o se viene da un altro PC."""
    try:
        return _crypt("CryptUnprotectData", Path(file).read_bytes()).decode()
    except (OSError, ValueError):
        return ""
