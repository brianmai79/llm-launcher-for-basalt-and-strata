"""Processi dei motori: avvio con attesa, chi occupa una porta, arresto."""
import csv
import ctypes
import http.client
import json
import os
import re
import subprocess
import threading
import time
import winreg
from ctypes import wintypes

from hw import NO_WINDOW

SLOW_SECONDS = 180
# "tokens: 35" e' un conteggio, "token: abc" una chiave
SECRET = re.compile(r"""((?:api[-_ ]?key|secret|password|token(?!s))["']?\s*(?:[:=]\s*|\s)["']?|bearer\s+)([^\s"',}]+)""", re.I)
SECRET_BYTES = re.compile(SECRET.pattern.encode(), re.I)


def clean(line):
    return SECRET.sub(r"\1***", line)


def mask(log):
    """Copre le chiavi nel file del motore. Stessa lunghezza, stesso posto: il motore lo sta ancora scrivendo."""
    try:
        with open(log, "r+b") as f:
            for m in SECRET_BYTES.finditer(f.read()):
                f.seek(m.start(2))
                f.write(b"*" * len(m[2]))
    except FileNotFoundError:
        pass


def get(port, path, timeout=2, key=""):
    """La risposta JSON del motore; None se non risponde. Mentre carica Basalt risponde 503, ma con la percentuale."""
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        c.request("GET", path, headers={"Authorization": f"Bearer {key}"} if key else {})
        r = c.getresponse()
        got = json.loads(r.read())
        return got if isinstance(got, dict) else None
    except (OSError, ValueError, http.client.HTTPException):
        return None
    finally:
        c.close()


def live_model(port, key=""):
    """Il modello acceso, con le voci che servono a Codex. Basalt e Strata usano nomi diversi per le stesse cose."""
    data = (get(port, "/v1/models", key=key) or {}).get("data") or []
    m = data[0] if data and isinstance(data[0], dict) else None
    if not m or not m.get("id"):
        return None
    levels = (m.get("reasoning") or {}).get("supported_efforts") or [x.get("effort") for x in m.get("supported_reasoning_levels") or []]
    return {"slug": m["id"], "context": m.get("context_length") or (m.get("meta") or {}).get("n_ctx") or m.get("context_window") or 0,
            "modalities": (m.get("architecture") or {}).get("input_modalities") or m.get("input_modalities") or ["text"], "efforts": [x for x in levels if x]}


def _rate(x):
    return x if type(x) in (int, float) and x > 0 else None


def pace(port, key="", seen=None):
    """Token al secondo in lettura e in scrittura: della richiesta in corso o, a riposo, dell'ultima. None se il motore non lo dice."""
    got = get(port, "/metrics", key=key) or {}
    live, rows = got.get("live"), got.get("requests")
    if not isinstance(live, dict):
        return None
    state = {"reading": "read", "generating": "write"}.get(live.get("state"), "idle")
    rows = [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []
    if state != "idle":
        read, last, seen = _rate(live.get("prefill_tok_s_mean")), rows[:1], {} if seen is None else seen
        # Basalt con max-running oltre 1 lascia qui il numero della richiesta prima: finita quella, se ricompare identico non e' di questa.
        # shortcut: se nessuno guardava la pagina durante la richiesta prima non si riconosce; si toglie quando Basalt lo azzera
        if read and port in seen and seen[port][0] != last and seen[port][1] == read:
            read = None
        elif read:
            seen[port] = (last, read)
        return {"state": state, "read": read, "write": _rate(live.get("tok_s"))}
    last = next((r for r in rows if _rate(r.get("prompt_ms")) or _rate(r.get("decode_tok_s"))), {})  # una rifiutata non ha tempi
    ms, new = _rate(last.get("prompt_ms")), (_rate(last.get("prompt_tokens")) or 0) - (_rate(last.get("reused")) or 0)  # cio' che era gia' in memoria non e' stato letto
    return {"state": state, "read": round(new * 1000 / ms, 1) if ms and new > 0 else None, "write": _rate(last.get("decode_tok_s"))}


# ---------- processi ----------

def owner(port):
    """Il processo in ascolto sulla porta, o None."""
    out = subprocess.run(["netstat", "-ano", "-p", "tcp"], capture_output=True, text=True, errors="replace", creationflags=NO_WINDOW).stdout
    for line in out.splitlines():
        p = line.split()  # TCP  127.0.0.1:8080  0.0.0.0:0  LISTENING  1234
        if len(p) >= 5 and p[1].endswith(f":{port}") and p[2] == "0.0.0.0:0":
            return int(p[-1])
    return None


def name_of(pid):
    out = subprocess.run(["tasklist", "/FI", f"PID eq {int(pid)}", "/FO", "CSV", "/NH"], capture_output=True, text=True, errors="replace", creationflags=NO_WINDOW).stdout
    row = next(csv.reader(out.splitlines()), [])
    return row[0] if len(row) > 1 else "sconosciuto"


_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_k32.OpenProcess.restype = wintypes.HANDLE
_k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
_k32.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(ctypes.c_ulonglong)] * 4
_k32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
_k32.CloseHandle.argtypes = [wintypes.HANDLE]


_k32.CreateFileW.restype = wintypes.HANDLE
_k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]


def in_use(path):
    """Un altro programma tiene aperto questo file? Windows lo apre senza condivisione solo se non lo usa nessuno."""
    h = _k32.CreateFileW(str(path), 0x80000000, 0, None, 3, 0, None)  # GENERIC_READ, OPEN_EXISTING
    if h == wintypes.HANDLE(-1).value:
        return ctypes.get_last_error() == 32  # ERROR_SHARING_VIOLATION
    _k32.CloseHandle(h)
    return False


def registry_path():
    """Le cartelle del PATH scritte in Windows adesso: chi installa un programma aggiorna quelle, non il launcher gia' aperto."""
    out = []
    for root, key in ((winreg.HKEY_CURRENT_USER, "Environment"), (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment")):
        try:
            with winreg.OpenKey(root, key) as k:
                out += os.path.expandvars(winreg.QueryValueEx(k, "Path")[0]).split(os.pathsep)
        except OSError:
            continue
    return out


def path_now():
    """Il PATH del launcher piu' cio' che Windows ci ha aggiunto dopo."""
    return os.pathsep.join(dict.fromkeys(f for f in [*os.environ.get("PATH", "").split(os.pathsep), *registry_path()] if f))


def which(name):
    """Il percorso di un comando, o None. Non guarda la cartella corrente e i file .py: qui codex.py non e' Codex."""
    for folder in (f.strip('"') for f in path_now().split(os.pathsep)):
        if not os.path.isabs(folder):
            continue
        for ext in (".exe", ".cmd", ".bat"):
            if os.path.isfile(p := os.path.join(folder, name + ext)):
                return p
    return None


def born(pid):
    """Istante di nascita del processo: Windows riusa i numeri, l'istante no. None se non e' piu' in vita."""
    h = _k32.OpenProcess(0x1000, False, int(pid))
    if not h:
        return None
    try:
        t, code = [ctypes.c_ulonglong() for _ in range(4)], wintypes.DWORD()
        alive = _k32.GetExitCodeProcess(h, ctypes.byref(code)) and code.value == 259
        return t[0].value if alive and _k32.GetProcessTimes(h, *map(ctypes.byref, t)) else None
    finally:
        _k32.CloseHandle(h)


class _Entry(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("usage", wintypes.DWORD), ("pid", wintypes.DWORD), ("heap", ctypes.c_size_t), ("module", wintypes.DWORD),
                ("threads", wintypes.DWORD), ("parent", wintypes.DWORD), ("priority", wintypes.LONG), ("flags", wintypes.DWORD), ("exe", wintypes.WCHAR * 260)]


_k32.CreateToolhelp32Snapshot.restype = _k32.CreateJobObjectW.restype = wintypes.HANDLE
_k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
_k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
_k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
_k32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
_k32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
_k32.Process32FirstW.argtypes = _k32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_Entry)]


def _processes():
    """(numero, padre, nome del programma) di ogni processo acceso."""
    out, e, h = [], _Entry(size=ctypes.sizeof(_Entry)), _k32.CreateToolhelp32Snapshot(2, 0)
    try:
        more = _k32.Process32FirstW(h, ctypes.byref(e))
        while more:
            out.append((e.pid, e.parent, e.exe))
            more = _k32.Process32NextW(h, ctypes.byref(e))
    finally:
        _k32.CloseHandle(h)
    return out


def opened(name, parent):
    """Da quando (secondi, come time.time) e' aperto il piu' vecchio programma con questo nome: (acceso da parent, acceso da altri), None se e' chiuso."""
    rows, times = {pid: (up, exe.lower()) for pid, up, exe in _processes()}, ([], [])
    for pid, (up, exe) in rows.items():
        if exe == name.lower() and (t := born(pid)):
            seen = {pid}
            while up in rows and up not in seen and rows[up][1] != parent.lower():  # Windows riusa i numeri: la catena puo' chiudersi ad anello
                seen.add(up)
                up = rows[up][0]
            times[up not in rows or up in seen].append(t)
    return tuple(min(ts) / 1e7 - 11644473600 if ts else None for ts in times)  # Windows conta i decimi di microsecondo dal 1601


def tops(name, parent):
    """I programmi parent piu' esterni che hanno acceso name: chiudere quelli chiude tutta l'app."""
    rows, out = {pid: (up, exe.lower()) for pid, up, exe in _processes()}, set()
    for up, exe in list(rows.values()):
        top, seen = None, set()
        while exe == name.lower() and up in rows and up not in seen:
            seen.add(up)
            top = up if rows[up][1] == parent.lower() else top
            up = rows[up][0]
        out |= {top} - {None}
    return out


def descends(pid, root):
    """Vero se pid e' root o un suo discendente: Basalt e Strata aprono la porta da un processo figlio."""
    parents = {p: parent for p, parent, _ in _processes()}
    while pid and pid != root:
        pid = parents.pop(pid, None)
    return pid == root


def kill(pid):
    subprocess.run(["taskkill", "/T", "/F", "/PID", str(int(pid))], capture_output=True, creationflags=NO_WINDOW)


def free(port, seconds=10):
    end = time.monotonic() + seconds
    while owner(port):
        if time.monotonic() > end:
            raise RuntimeError(f"La porta {port} è ancora occupata: il motore non si è spento.")
        time.sleep(0.3)


def _box():
    """Un Job di Windows: alla chiusura si spegne tutto quello che ci e' nato dentro, anche se il padre e' gia' morto."""
    h, limits = _k32.CreateJobObjectW(None, None), ctypes.create_string_buffer(144)  # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
    ctypes.c_uint32.from_buffer(limits, 16).value = 0x2000  # KILL_ON_JOB_CLOSE
    _k32.SetInformationJobObject(h, 9, limits, 144)
    return h


def run(job, argv, env=None, seconds=7200, line=None):
    """Un comando fino in fondo: (codice, uscita, errori). Se si annulla, o dopo `seconds`, si ferma con tutto cio' che ha acceso. `line` riceve ogni riga appena esce."""
    box = _box()
    p, end = subprocess.Popen(argv, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", creationflags=NO_WINDOW), time.monotonic() + seconds
    _k32.AssignProcessToJobObject(box, int(p._handle))
    texts = [[], []]

    def drain(pipe, kept):
        for x in pipe:
            kept.append(x)
            if line:
                line(x.rstrip("\n"))
    readers = [threading.Thread(target=drain, args=x, daemon=True) for x in zip((p.stdout, p.stderr), texts)]
    try:
        with p:
            for t in readers:
                t.start()
            for t in readers:
                while t.join(0.5) or t.is_alive():
                    if job.cancelled or time.monotonic() > end:
                        kill(p.pid)
                    if p.poll() is not None:  # finito, ma un figlio tiene aperti i tubi
                        _k32.TerminateJobObject(box, 1)
            return p.wait(), *("".join(x) for x in texts)
    finally:
        _k32.CloseHandle(box)


_started = []  # tenere il processo aperto impedisce a Windows di dare il suo numero a un altro


def launch(plan, log):
    """Il motore resta acceso anche se il launcher si chiude: la sua uscita va su file, non in un tubo."""
    with open(log, "wb") as out:
        _started.append(subprocess.Popen(plan["argv"], env=plan["env"], stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, creationflags=NO_WINDOW))
    return _started[-1]


def wait(proc, port, log, job, name):
    """Aspetta che /health dica caricato. True se pronto, False se annullato; se il motore si chiude, errore con le sue ultime righe."""
    begin, pos, last = time.monotonic(), 0, []

    def follow():
        nonlocal pos, last
        with open(log, "rb") as f:
            f.seek(pos)
            text = f.read()
        text = text[:text.rfind(b"\n") + 1]  # l'ultima riga puo' essere a meta'
        pos += len(text)
        for line in filter(None, (clean(x.strip()) for x in text.decode("utf-8", "replace").splitlines())):
            job.log(line)
            last = (last + [line])[-3:]
    while True:
        ended = proc.poll()
        follow()
        if job.cancelled:
            kill(proc.pid)
            free(port)
            return False
        if ended is not None:
            raise RuntimeError(f"Il motore si è chiuso durante il caricamento (codice {ended}). " + " / ".join(last))
        h = get(port, "/health") or {}
        if h.get("loaded") is True and descends(owner(port), proc.pid):  # sulla porta potrebbe rispondere un altro
            follow()
            return True
        load, took = h.get("load") or {}, time.monotonic() - begin
        pct = load.get("percent")
        text = f"Carico {name}" + (f": {round(pct)}%" if isinstance(pct, (int, float)) else f", {round(took)} secondi")
        if took > SLOW_SECONDS:
            text += f". Ci sta mettendo più di {round(SLOW_SECONDS / 60)} minuti: puoi aspettare o fermarlo"
        job.update(pct if isinstance(pct, (int, float)) else None, text)
        job.phase("Carica il modello", f"{round(pct)}%" if isinstance(pct, (int, float)) else f"{round(took)} secondi")
        time.sleep(0.5)
