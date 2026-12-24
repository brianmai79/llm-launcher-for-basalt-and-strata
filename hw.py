"""Scheda, watt, RAM e dischi di questo PC."""
import ctypes
import os
import shutil
import subprocess

GIB = 1024 ** 3
NO_WINDOW = 0x08000000  # CREATE_NO_WINDOW: nessuna finestra nera a ogni lettura


def parse_smi(text):
    out = {"gpu": None, "vram_gib": None, "vram_used_gib": None, "watt": None, "driver": None}
    parts = [p.strip() for p in (text.splitlines() or [""])[0].split(",")]
    try:
        total, used = float(parts[1]), float(parts[2])
    except (IndexError, ValueError):
        return out
    out["gpu"] = parts[0].replace("NVIDIA GeForce ", "").replace(" GPU", "")
    out["vram_gib"], out["vram_used_gib"] = round(total / 1024, 1), round(used / 1024, 1)
    try:
        out["watt"] = round(float(parts[3]))
    except (IndexError, ValueError):
        pass
    out["driver"] = parts[4] if len(parts) > 4 else None
    return out


def _smi():
    q = "--query-gpu=name,memory.total,memory.used,enforced.power.limit,driver_version"
    try:
        return subprocess.run(["nvidia-smi", q, "--format=csv,noheader,nounits"], capture_output=True, text=True,
                              timeout=10, creationflags=NO_WINDOW).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def under_load():
    """(quanto lavora la scheda in %, limite in watt) in questo istante; None se non si legge."""
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=utilization.gpu,enforced.power.limit", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=10, creationflags=NO_WINDOW).stdout
        busy, watt = out.splitlines()[0].split(",")
        return float(busy), float(watt)
    except (OSError, subprocess.TimeoutExpired, IndexError, ValueError):
        return None


class _Mem(ctypes.Structure):
    _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
        (n, ctypes.c_ulonglong) for n in ("total", "avail", "ptotal", "pavail", "vtotal", "vavail", "ext")]


def _ram():
    m = _Mem()
    m.length = ctypes.sizeof(m)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    return {"ram_gib": round(m.total / GIB, 1), "ram_used_gib": round((m.total - m.avail) / GIB, 1)}


def _disks():
    out, k = {}, ctypes.windll.kernel32
    k.SetThreadErrorMode(1, None)  # un lettore di schede vuoto non deve aprire una finestra di Windows
    for root in os.listdrives():
        kind, label = k.GetDriveTypeW(root), ctypes.create_unicode_buffer(261)
        if kind not in (2, 3):  # 2 = rimovibile, 3 = fisso
            continue
        try:
            u = shutil.disk_usage(root)
        except OSError:
            continue
        k.GetVolumeInformationW(root, label, 261, None, None, None, None, 0)
        out[root[:2]] = {"free_gib": round(u.free / GIB, 1), "total_gib": round(u.total / GIB, 1), "label": label.value, "removable": kind == 2}
    return out


def read():
    return {**parse_smi(_smi()), **_ram(), "disks": _disks()}
