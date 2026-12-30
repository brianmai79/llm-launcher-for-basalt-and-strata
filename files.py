"""Scarica i file dei modelli: riprende da dove era rimasto, controlla lo SHA-256, lascia spazio sul disco.
Il file prende il suo nome solo quando e' intero e integro: prima ha un nome che nessun motore carica."""
import hashlib
import http.client
import os
import re
import shutil
import time
import urllib.error
import urllib.request
from pathlib import Path, PurePosixPath
from urllib.parse import quote

HOST = "https://huggingface.co"
GIB = 1024 ** 3
KEEP_FREE = 5 * GIB
CHUNK = 1024 * 1024
TRIES, PAUSE = 5, 3


def num(b):
    return f"{b / GIB:.1f}".replace(".", ",")


def plain(name):
    return bool(re.fullmatch(r"[\w-][\w.-]*", name)) and len(name) <= 200


def name_of(file):
    """Il nome arriva da Internet: solo caratteri che non possono uscire dalla cartella."""
    name = PurePosixPath(file["path"]).name
    if not plain(name):
        raise ValueError(f"nome di file non accettato: {file['path']}")
    if not re.fullmatch(r"[0-9a-f]{64}", str(file.get("sha256") or "")):
        raise ValueError(f"{name}: l'autore non pubblica lo SHA-256, non posso verificarlo")
    return name


def part_of(folder, file):
    return Path(folder) / f"{name_of(file)}.{file['sha256'][:8]}.part"


def folder(text, disks):
    """La cartella scelta nella pagina, se e' su un disco di questo PC."""
    text = text.strip().strip('"').replace("/", "\\") if isinstance(text, str) else ""
    drive, rest = text[:2].upper(), text[2:]
    if not re.fullmatch(r"[A-Z]:", drive) or not rest.startswith("\\"):
        raise ValueError("scrivi il percorso completo, per esempio D:\\Modelli")
    if drive not in disks:
        raise ValueError(f"il disco {drive} non c'è")
    parts = [p for p in rest.split("\\") if p]
    if any(p in (".", "..") or os.path.isreserved(p) for p in parts):  # comprende i caratteri che Windows non accetta
        raise ValueError("nel percorso c'è un nome che Windows non accetta")
    if len(text) > 150:  # il resto, fino a 260, serve ai nomi dei modelli
        raise ValueError("il percorso è troppo lungo")
    return Path(drive + "\\", *parts)


def check_path(key, kind, value, ext, fresh=False):
    """Un percorso scritto a mano: kind file e dir ci sono gia', new lo scrive il motore."""
    p = Path(value)
    if kind == "file" and not (p.is_absolute() and p.is_file()):
        raise ValueError(f"{key} vuole il percorso intero di un file che c'è")
    if kind == "dir" and not (p.is_absolute() and p.is_dir()):
        raise ValueError(f"{key} vuole il percorso intero di una cartella che c'è")
    if kind == "new" and not (p.is_absolute() and p.parent.is_dir() and p.suffix == ext):
        raise ValueError(f"{key} vuole il percorso intero di un file {ext}, in una cartella che c'è")
    if kind == "new" and fresh and p.exists():
        raise ValueError(f"{p.name} c'è già: per {key} scrivi un nome nuovo")


def room(needs, free=None):
    """needs = [(cartella, byte)]: ogni disco deve restare con almeno KEEP_FREE liberi."""
    by = {}
    for where, size in needs:
        drive = Path(where).drive.upper()
        by[drive] = by.get(drive, 0) + size
    for drive, need in by.items():
        have = (free or (lambda p: shutil.disk_usage(p).free))(Path(drive + "\\"))
        if need and have - need < KEEP_FREE:
            raise ValueError(f"su {drive} non c'è posto: servono {num(need)} GiB più {num(KEEP_FREE)} GiB da lasciare liberi, ma ne ha {num(have)}")


def head(repo, path):
    """Una funzione che legge i primi n byte di un file pubblicato."""
    def read(n):
        req = urllib.request.Request(f"{HOST}/{_repo(repo)}/resolve/main/{quote(path)}", headers={"User-Agent": "engine-launcher", "Range": f"bytes=0-{n - 1}"})
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.read(n)
    return read


def _repo(name):
    if not re.fullmatch(r"\w[\w.-]*/\w[\w.-]*", name or ""):
        raise ValueError("repository non valido")
    return name


def _size(path):
    return path.stat().st_size if path.is_file() else 0


def small(repo, file, folder):
    """Un file piccolo che la pagina firma con l'impronta di Git invece che con lo SHA-256."""
    name = PurePosixPath(file["path"]).name
    if not plain(name):
        raise ValueError(f"nome di file non accettato: {file['path']}")
    right = lambda b: len(b) == file["bytes"] and hashlib.sha1(b"blob %d\0" % len(b) + b).hexdigest() == file["blob"]
    to = Path(folder) / name
    if to.is_file() and to.stat().st_size == file["bytes"] and right(to.read_bytes()):
        return to
    try:
        body = head(repo, file["path"])(file["bytes"] + 1)
    except OSError as e:
        raise ValueError(f"{name}: non si scarica ({e}). Quello già scaricato resta: riprova") from None
    if not right(body):
        raise ValueError(f"{name}: l'impronta non corrisponde a quella dichiarata. File scartato: non era integro")
    to.parent.mkdir(parents=True, exist_ok=True)
    to.with_name(name + ".part").write_bytes(body)
    to.with_name(name + ".part").replace(to)
    return to


def partial(folder, files):
    """Percentuale gia' sul PC."""
    try:
        have = sum(f["bytes"] if _size(Path(folder) / name_of(f)) == f["bytes"] else min(_size(part_of(folder, f)), f["bytes"]) for f in files)
        return int(100 * have / sum(f["bytes"] for f in files))
    except (ValueError, ZeroDivisionError):
        return 0


def leftovers(folder, files):
    """Cio' che un download ha lasciato nella cartella: file gia' interi e parti, anche di una versione poi sostituita."""
    out = []
    for f in files or []:
        try:
            whole = Path(folder) / name_of(f)
        except ValueError:
            continue
        out += [*([whole] if _size(whole) == f["bytes"] else []), *sorted(whole.parent.glob(whole.name + ".*.part"))]
    return out


def started(bases, sub, files):
    """Tra le cartelle conosciute quella dove un download e' gia' cominciato, altrimenti la prima."""
    return next((b for b in bases if leftovers(Path(b) / sub, files)), bases[0])


def _hash(job, path, digest, text):
    size, done = path.stat().st_size, 0
    with open(path, "rb") as f:
        while (b := f.read(8 * CHUNK)) and not job.cancelled:
            digest.update(b)
            done += len(b)
            job.update(100 * done / size, text)
    return done


def fetch(job, url, size, sha256, part, name, before=0, total=None):
    """Un file fino a `part`, ripreso da dove era. False se annullato; ValueError se il contenuto non e' quello dichiarato."""
    total = total or size
    show, unit = (num, "GiB") if total >= 1 << 30 else (lambda b: f"{b / 1e6:.1f}".replace(".", ","), "MB")
    digest, tries = hashlib.sha256(), 0
    if _size(part) > size:
        part.unlink()
    have = _hash(job, part, digest, f"Ricontrollo la parte di {name} già scaricata") if _size(part) else 0
    while have < size and not job.cancelled:
        start, clock, shown = have, time.monotonic(), 0
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "engine-launcher", **({"Range": f"bytes={have}-"} if have else {})})
            with urllib.request.urlopen(req, timeout=60) as r, open(part, "ab") as out:
                if have and r.status != 206:  # il server non riprende: da capo
                    out.truncate(0)
                    digest, have, start = hashlib.sha256(), 0, 0
                while have < size and not job.cancelled and (b := r.read(min(CHUNK, size - have))):
                    out.write(b)
                    digest.update(b)
                    have += len(b)
                    if (now := time.monotonic()) - shown > 0.3:
                        shown = now
                        speed = (have - start) / max(now - clock, 0.1) / 1e6
                        job.update(100 * (before + have) / total, f"Scarico {name}: {show(before + have)} di {show(total)} {unit}, {speed:.0f} MB/s")
        except urllib.error.HTTPError as e:
            e.close()
            if e.code in (401, 403):
                raise ValueError(f"{name}: per scaricarlo bisogna accettare le condizioni dell'autore sulla sua pagina") from None
            if e.code < 500 and e.code != 429:
                raise ValueError(f"{name}: il file non è più disponibile (errore {e.code})") from None
        except (OSError, http.client.HTTPException) as e:
            if getattr(e, "errno", None) == 28:
                raise ValueError("il disco è pieno") from None
        tries = 0 if have > start else tries + 1
        if have < size and not job.cancelled:
            if tries >= TRIES:
                raise ValueError(f"{name}: la connessione cade di continuo. Quello già scaricato resta: riprova e riparte da lì")
            job.update(100 * (before + have) / total, f"Connessione interrotta: riprendo {name} da {num(have)} GiB")
            time.sleep(PAUSE)
    if job.cancelled:
        return False
    if digest.hexdigest() != sha256:
        part.unlink()
        raise ValueError(f"{name}: lo SHA-256 non corrisponde a quello dichiarato. File scartato: non era integro")
    return True


def get(job, repo, files, folder, copies=(), free=None):
    """Porta i file del repository nella cartella e restituisce i percorsi; None se annullato. copies = [(byte, cartella)] che serviranno dopo."""
    _repo(repo)
    folder = Path(folder)
    names = [name_of(f) for f in files]
    folder.mkdir(parents=True, exist_ok=True)
    todo = []
    for f, name in zip(files, names):
        digest = hashlib.sha256()
        if _size(folder / name) == f["bytes"]:
            _hash(job, folder / name, digest, f"Controllo {name}, già sul PC")
        if digest.hexdigest() != f["sha256"]:
            todo.append((f, name))
    if job.cancelled:
        return None
    for f, name in todo:  # l'autore ha sostituito il file: quella parte non serve piu'
        for old in folder.glob(name + ".*.part"):
            if old != part_of(folder, f):
                old.unlink()
    need = sum(f["bytes"] - min(_size(part_of(folder, f)), f["bytes"]) for f, _ in todo)
    room([(folder, need), *((where, size) for size, where in copies)], free)
    total, done = sum(f["bytes"] for f, _ in todo), 0
    for f, name in todo:
        part = part_of(folder, f)
        if not fetch(job, f"{HOST}/{repo}/resolve/main/{quote(f['path'])}", f["bytes"], f["sha256"], part, name, done, total):
            return None
        try:
            part.replace(folder / name)
        except PermissionError:
            raise ValueError(f"{name} è in uso: spegni il motore e riprova, il download non si ripete") from None
        done += f["bytes"]
    return [folder / n for n in names]
