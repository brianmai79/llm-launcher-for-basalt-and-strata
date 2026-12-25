"""Strata: modelli installati e scaricabili, memoria calcolata dalle sue funzioni, parametri del profilo. I profili si leggono soltanto."""
import functools
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import winreg
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import bench
import files as hub
import history
import runner
import support
from hw import GIB, NO_WINDOW

HERE = Path(__file__).resolve().parent
LOCAL = Path(os.environ["LOCALAPPDATA"])
HOME = USUAL = LOCAL / "Programs/Strata"  # il suo installer lascia scegliere: search e move
CONTROL = HOME / "control"
PYTHON = CONTROL / "python/python.exe"
CMD = CONTROL / "bin/strata.cmd"
INSTALL_DIR = LOCAL / "Strata/install"
MODELS_DIR = Path.home() / "Documents/Strata/Models"
FOLDERS = []  # scelte nella pagina: la prima e' per i prossimi download
OFFICIAL, REPO = "strata-engine", "niko1221/strata"
PORT = 47831
BY_STRATA = "deciso da Strata"
SECRET = re.compile(r"api-?key|secret|password|token(?!s)", re.I)
FAMILY = (("nemochonk", "nemochonk"), ("inkling2mini", "inkling"), ("hy4flash", "hy4"), ("qwen38flashnext", "flashnext"), ("qwen435ba3b", "qwen4"))
FAMILIES = {"nemochonk": "nemochonk", "inkling": "inkling-2-mini", "hy4": "hy4-flash", "flashnext": "qwen", "qwen4": "qwen4-35b-a3b"}  # come le chiama il catalogo
ARCHS = {"ling32": "ling", "muse-glimmer": "glimmer", "deepseek41": "deepseek", "qwen35moe": "qwen36", "hy4-flash": "hy4gguf"}  # le famiglie che si riconoscono da "arch" nel profilo
ONE_DRAFTER = {"nemochonk": "DMTP 5", "ling": "MTP", "glimmer": "DFlash 2", "deepseek": "DSpark 3", "inkling": "DFlash 2", "hy4": "DFly 2", "hy4gguf": "MTP", "qwen36": "MTP"}
HELP = {
    "max-context": "Contesto massimo in token.",
    "ctx": "Contesto massimo in token.",
    "kv": "Formato della cache del contesto. int8 e q4_0 usano meno memoria di fp16.",
    "spec": "Token proposti in anticipo a ogni passo e poi verificati: l'output non cambia.",
    "expert-cache": "Quanti esperti restano sulla scheda. auto = quanti ne entrano.",
    "prefill": "Token del prompt letti per volta.",
    "kv-resident": "Token di contesto tenuti sulla scheda; il resto va in RAM.",
    "vram-reserve-mib": "Memoria della scheda lasciata libera, in MiB.",
    "vision": "Immagini in ingresso.",
    "vision-mode": "Dove gira il lettore di immagini.",
    "effort": "Quanto ragiona il modello.",
    "drafting": "Chi propone i token in anticipo.",
    "loop-passes": "Passaggi del modulo Loop di Qwen4.",
    "loop-coda": "Quale parte finale usa il modulo Loop.",
}
OPTIONS = {"vision": ["off", "on"], "effort": ["off", "low", "high", "xhigh"], "drafting": ["auto", "mtp", "dflash2", "off"]}


def norm(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def move(folder):
    """Da adesso il programma Strata sta qui. Componenti, profili e modelli restano dove li mette lui."""
    global HOME, CONTROL, PYTHON, CMD
    HOME = Path(folder)
    CONTROL = HOME / "control"
    PYTHON, CMD = CONTROL / "python/python.exe", CONTROL / "bin/strata.cmd"


def lacks(folder):
    """Perche' questa cartella non e' quella di Strata, None se lo e'."""
    missing = next((f for f in ("control\\bin\\strata.cmd", "control\\python\\python.exe") if not (Path(folder) / f).is_file()), None)
    return missing and f"in {folder} non c'è Strata: manca {missing}"


def settle(folder):
    """Chi sceglie control, bin o il programma intende la cartella che li contiene."""
    folder = Path(folder)
    return next((p for p in folder.parents if not lacks(p) and folder.relative_to(p).as_posix() in ("strata-desktop.exe", "control", "control/bin", "control/bin/strata.cmd")), folder)


def _registered():
    """Le cartelle che l'installer di Strata ha scritto in Windows."""
    out = []
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(hive, r"Software\Microsoft\Windows\CurrentVersion\Uninstall\Strata") as key:
                out.append(Path(winreg.QueryValueEx(key, "InstallLocation")[0].strip('"')))
        except OSError:
            pass
    return out


def search(_disks):
    """Dove e' installata Strata, None se non si trova."""
    return next((f for f in (USUAL, *_registered()) if not lacks(f)), None)


def home():
    return {"path": str(HOME), "problem": lacks(HOME)}


def version():
    try:
        out = subprocess.run([str(CMD), "--version"], capture_output=True, text=True, timeout=30, creationflags=NO_WINDOW).stdout
        return re.search(r"strata (\S+)", out).group(1)
    except (OSError, subprocess.TimeoutExpired, AttributeError):
        return None


def _run(*args, timeout=60):
    return subprocess.run([str(CMD), *args], capture_output=True, text=True, encoding="utf-8", timeout=timeout, creationflags=NO_WINDOW).stdout


def check_update(run=_run):
    """Chiede a Strata stessa: solo lettura, non scarica i componenti."""
    r = json.loads(run("update", "--check", "--json"))
    if not r.get("ok", True):
        raise ValueError("Strata non ha letto i suoi aggiornamenti")
    out = []
    for title, c in (("motore", r.get("engine")), *((f"motore {c.get('title')}", c) for c in r.get("shape_engines") or []), ("Strata Control", r.get("control"))):
        if c and c.get("status") == "available":
            was, new = (v.get("version") if isinstance(v, dict) else v for v in (c.get("installed"), c.get("offered")))
            out.append(f"{title} {was} → {new}")
    return {"parts": out}


# ---------- cio' che puo' cambiare ----------

def _engine_dirs():
    return [LOCAL / "Strata/components/engine", *sorted((LOCAL / "Strata/components/shapes").glob("*/engine"))]


def watched():
    found = list(_profiles(INSTALL_DIR))
    return [CONTROL / "VERSION", LOCAL / "Strata/components/control/active.json", FEED, *_engine_dirs(), *(p for p, _ in found), *(w for _, j in found for w in _weights(_flags(j["args"])))]


def _numbers(v):
    return [int(x) for x in re.findall(r"\d+", v.split("-")[0])]


def _newest(d):
    return max([x.name for x in d.iterdir() if x.is_dir()] if d.is_dir() else [], key=_numbers, default="").split("-")[0] or None


def engine_versions():
    return sorted(filter(None, map(_newest, _engine_dirs())), key=_numbers)


def snapshot(models, folder):
    return {"": {"versione": version(), **{"motore" if d.parent.name == "components" else f"motore {d.parent.name}": _newest(d) for d in _engine_dirs()}},
            ", profili": {j["model_name"]: hashlib.sha256(json.dumps(j["args"]).encode()).hexdigest() for _, j in _profiles(INSTALL_DIR)},
            ", sul PC": {m["version"]: m["local_bytes"] for m in models if m["path"]},
            ", catalogo": {f"{m['title']} {m['pick']['model']}": "c'è" for m in models if m.get("pick")}}


def family_of(name):
    n = norm(name)
    return next((f for key, f in FAMILY if key in n), None)


def fits(hw, items, python=None):
    """{id: Fit} per tutti i modelli con una sola chiamata al Python di Strata."""
    def unknown(why):
        return {i["id"]: {"v": "?", "vram": None, "ram": None, "ssd": None, "table": None, "missing": None, "why": why, "source": "stima"} for i in items}
    if not items:
        return {}
    if not hw.get("vram_gib") or not hw.get("ram_gib"):
        return unknown("Scheda NVIDIA o RAM non rilevate: memoria non stimabile.")
    ask = json.dumps({"vram": hw["vram_gib"], "ram": hw["ram_gib"], "items": items}).encode()
    try:
        r = subprocess.run([str(python or PYTHON), "-B", "-X", "utf8", str(HERE / "strata_fit.py"), str(CONTROL)], input=ask,
                           capture_output=True, timeout=60, creationflags=NO_WINDOW)
        return json.loads(r.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return unknown("Il calcolo di Strata non ha risposto: Strata è installata?")


# ---------- catalogo ----------

LIST, PART = "strata-catalogo.json", "strata-control"  # tra i dati del launcher: l'ultimo elenco letto e, senza Strata, il suo componente
FEED = LOCAL / "Strata/components/.updates/feed-models.json"  # i modelli che Strata aggiunge senza una versione nuova
_probe = {"key": None, "running": False, "error": None}


def _reader(folder):
    """Il Control che sa l'elenco: quello di Strata o, se manca, quello scaricato dal launcher."""
    return CONTROL if not lacks(HOME) else next((p for p in [Path(folder) / PART] if (p / "python/python.exe").is_file()), None)


def _ask_catalog(control, hw, file, key, timeout=180):
    with tempfile.TemporaryDirectory() as root:  # la cartella di Strata non si tocca: ne riceve una vuota
        r = subprocess.run([str(control / "python/python.exe"), "-B", "-X", "utf8", str(HERE / "strata_catalog.py"), str(control), root], env=env(), capture_output=True, timeout=timeout, creationflags=NO_WINDOW,
                           input=json.dumps({"vram": hw.get("vram_gib"), "ram": hw.get("ram_gib"), "gpu": hw.get("gpu")}).encode())
    if r.returncode:
        raise ValueError((r.stderr.decode("utf-8", "replace").strip().splitlines() or [f"codice {r.returncode}"])[-1][:300])
    got = json.loads(r.stdout)
    if not got["models"]:
        raise ValueError("l'elenco è vuoto")
    got = {"key": key, "at": datetime.now(timezone.utc).isoformat(), "version": got["version"], "models": got["models"]}
    tmp = file.with_suffix(".tmp")
    tmp.write_text(json.dumps(got), encoding="utf-8")
    tmp.replace(file)
    return got


def ask_again():
    """Una lettura fallita si ripete solo se lo chiede qualcuno, o se cambia un pezzo."""
    if not _probe["running"]:
        _probe["key"] = None


def read_catalog(hw, folder, later):
    """I modelli che Strata offre su questo PC, chiesti alla sua stessa funzione. Se la lettura e' lunga va avanti da sola e alla fine chiama `later`."""
    file, control, installed = Path(folder) / LIST, _reader(folder), not lacks(HOME)
    try:
        old = json.loads(file.read_text(encoding="utf-8"))
        old = {k: old[k] for k in ("key", "at", "version", "models")}
    except (OSError, ValueError, KeyError, TypeError):
        old = {"key": None, "at": None, "version": None, "models": []}

    def stamp(p):
        try:
            return hashlib.sha256(p.read_bytes()).hexdigest()
        except OSError:
            return None
    key = [str(control), _control(), hw.get("vram_gib"), hw.get("ram_gib"), hw.get("gpu"), *map(stamp, (Path(control or folder) / "VERSION", FEED, HERE / "strata_catalog.py", HERE / "strata_fit.py"))]

    def result(got, error=None, waiting=False):
        return {**{k: got[k] for k in ("at", "version", "models")}, "installed": installed, "error": error, "waiting": waiting}
    if not control or key == old["key"]:
        return result(old)
    if _probe["key"] == key and not _probe["running"]:  # gia' provato con gli stessi pezzi
        return result(old, _probe["error"])
    if hw.get("vram_gib") and hw.get("ram_gib"):
        try:
            return result(_ask_catalog(control, hw, file, key, 45))  # la pagina aspetta: all'avvio al massimo un minuto
        except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired) as e:
            if not _probe["running"]:
                _probe.update(key=key, error=str(e) or type(e).__name__)
            return result(old, str(e) or type(e).__name__)

    def work():  # senza una scheda NVIDIA la cerca Strata, e ci mette mezzo minuto
        try:
            _ask_catalog(control, hw, file, key)
        except Exception as e:
            _probe["error"] = str(e) or type(e).__name__
        _probe["running"] = False
        later()
    if not _probe["running"]:
        _probe.update(key=key, running=True, error=None)
        threading.Thread(target=work, daemon=True).start()
    return result(old, waiting=True)


def fetch_catalog_part(job, folder, fetch=None):
    """Il componente ufficiale di Strata che sa l'elenco dei modelli, per i PC dove Strata non c'e'. Si usa solo se ha l'impronta dichiarata."""
    rel = json.loads((fetch or support._get)(f"https://api.github.com/repos/{support.REPO}/releases/latest"))
    asset = next((a for a in rel["assets"] if re.fullmatch(r"strata-control-[\d.]+-windows-x86_64\.zip", a["name"])), None)
    if not asset:
        raise ValueError(f"la versione {rel['tag_name']} di Strata non ha il componente per Windows")
    sha = re.fullmatch(r"sha256:([0-9a-f]{64})", asset.get("digest") or "")
    if not sha:
        raise ValueError("GitHub non pubblica lo SHA-256 del componente: non lo scarico")
    if not asset["browser_download_url"].lower().startswith(f"https://github.com/{support.REPO}/releases/download/".lower()):
        raise ValueError("il componente non sta nel repository di Strata: non lo scarico")
    target, tmp, old = Path(folder) / PART, Path(folder) / f"{PART}-nuovo", Path(folder) / f"{PART}-vecchio"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    try:
        hub.room([(tmp, 5 * asset["size"])])
        if not hub.fetch(job, asset["browser_download_url"], asset["size"], sha.group(1), tmp / "componente.part", f"il catalogo di Strata {rel['tag_name'].removeprefix('v')}"):
            return
        job.update(None, "Apro il componente di Strata")
        with zipfile.ZipFile(tmp / "componente.part") as z:
            z.extractall(tmp / "x")
        if missing := next((f for f in ("python/python.exe", "tools/strata_mcp.py") if not (tmp / "x" / f).is_file()), None):
            raise ValueError(f"nel componente di Strata manca {missing}")
        shutil.rmtree(old, ignore_errors=True)
        try:
            if target.exists():
                target.rename(old)  # tutta insieme o niente: se un file e' aperto resta quella di prima
            (tmp / "x").rename(target)
        except OSError:
            if old.exists() and not target.exists():
                old.rename(target)
            raise ValueError("il componente di Strata è in uso da un altro programma: riprova tra poco") from None
        shutil.rmtree(old, ignore_errors=True)
        ask_again()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ---------- profili ----------

def _flags(args):
    """[--a, 1, --b] -> {a: "1", b: True}"""
    out, key = {}, None
    for a in map(str, args or []):
        if a.startswith("--"):
            key = a[2:]
            out[key] = True
        elif key:
            out[key], key = a, None
    return out


def _is_path(v):
    return isinstance(v, str) and ("\\" in v or "/" in v)


def _pretty(name):
    """qwen4-35b-a3b-ukisai-gsq-rco-iq3_s -> Qwen4-35B-A3B UkisAI GSQ-RCO-IQ3_S"""
    for raw, shown in (("qwen4-35b-a3b", "Qwen4-35B-A3B"), ("nemochonk", "NemoChonk Nano 95B")):
        if name.startswith(raw + "-"):
            rest = name[len(raw) + 1:]
            if rest.startswith("ukisai-"):
                return f"{shown} UkisAI {rest[7:].upper()}"
            return f"{shown} {rest.upper() if '-' in rest or '_' in rest else rest.capitalize()}"
    return name


def _profiles(folder):
    for p in sorted(Path(folder).glob("strata-*.json")):
        try:
            j = json.loads(p.read_text(encoding="utf-8-sig"))
            if isinstance(j, dict) and j.get("model_name") and isinstance(j["model_name"], str) and isinstance(j.get("args"), list):
                yield p, j
        except (OSError, ValueError):
            continue


def _weights(flags):
    return [Path(flags[k]) for k in ("model", "native", "ple-gguf") if _is_path(flags.get(k))]


def _saved_plan(profile):
    try:
        p = {k: round(profile["nemochonk_plan"][k], 1) for k in ("vram_use_gib", "ram_use_gib", "ssd_gib")}
    except (KeyError, TypeError):  # piano assente o di un'altra versione: si ricalcola
        return None
    ssd = p["ssd_gib"]
    why = f"{ssd} GiB di esperti letti dall'SSD, il resto tra scheda e RAM.".replace(".", ",", 1) if ssd else "Niente letto dall'SSD."
    return {"v": "lento" if ssd else "ok", "vram": p["vram_use_gib"], "ram": p["ram_use_gib"], "ssd": ssd, "table": 0, "missing": None,
            "why": why, "source": "motore"}


def _titled(repo):
    return re.sub(r"(-Preview)?-(Strata|GGUF)$", "", repo.split("/")[-1])


def _row(c, published):
    """Una riga del catalogo di Strata; date e impronte vengono da Hugging Face, se il suo autore si legge."""
    first = c["files"][0] if c["files"] else {"repo": None, "path": ""}
    repo = first["repo"]
    r = published.get((repo, first["path"])) or {}
    return {"id": f"{repo or c['family']}/{c['model']}", "engine": "strata", "group": repo or c["family"], "name": _titled(repo or c["title"]), "version": c["model"], "author": repo.split("/")[0] if repo else "strata",
            "repo": repo, "gib": round(c["download"] / GIB, 1), "path": None, "note": "", "is_new": bool(r.get("is_new")), "updated": r.get("updated"), "needs_update": False, "fit": dict(c["fit"]), "profile": None,
            "files": [{**f, "sha256": s.get("sha256")} for f, s in zip(c["files"], [*r.get("files", []), *[{}] * len(c["files"])])], "pick": {"family": c["family"], "model": c["model"]}, "tag": c["tag"],
            "family": c["family"], "title": c["title"], "download": c["download"], "was": r and f"{r['repo']}/{r['version']}"}


def list_models(hw, remote, install_dir=None, fits=None, catalogue=()):
    """I profili installati e tutto il catalogo di Strata. remote = cio' che si e' letto su Hugging Face: serve per date, link e download rimasti a meta'."""
    calc = fits or globals()["fits"]
    remote = [r for r in remote if r["engine"] == "strata"]
    published = {(r["repo"], r["files"][0]["path"]): r for r in remote if r["files"]}
    offered = {c["tag"].lower(): _row(c, published) for c in catalogue}
    out, ask = [], []
    for path, j in _profiles(install_dir or INSTALL_DIR):
        f = _flags(j["args"])
        files = _weights(f)
        gone = [p.name for p in files if not p.is_file()]
        size = sum(p.stat().st_size for p in files if p.is_file())
        gib = None if gone else round(size / GIB, 1) or None
        # il profilo di un modello del catalogo si chiama come lui; quello di un file tuo si riconosce dal file
        c = offered.pop(path.stem.removeprefix("strata-").lower(), None)
        source = Path(str(j.get("custom_source") or "")).name
        r = c or next((r for (_, p), r in published.items() if source and Path(p).name == source), None)
        name = j["model_name"]
        shown = j.get("display_name") or _pretty(name)
        m = {"id": f"installato/{name}", "engine": "strata", "group": r["repo"] if r else f"installato/{name}", "name": f"{c['title']} {c['version']}" if c and shown == name else shown,
             "version": name, "author": r["author"] if r else "installato", "repo": r["repo"] if r else None, "gib": gib or (r and r["gib"]),
             "path": None if gone else str(path), "note": f"Strata ha il profilo, ma sul disco non c'è più {', '.join(gone)}." if gone else "",
             "is_new": False, "updated": r and r["updated"], "needs_update": False, "fit": _saved_plan(j), "files": r["files"] if r else [], "local_bytes": size,
             "family": c["family"] if c else j.get("base_family") or j.get("family") or FAMILIES.get(family_of(name)), **({k: c[k] for k in ("pick", "title", "download", "was")} if c else {}),
             "profile": {k: j.get(k) for k in ("args", "user_args", "effort", "drafting", "mtp", "qwen4_mtp_mode", "model_name", "ui_context_chosen", "sampling", "custom_source",
                                                     "arch", "nemochonk_dmtp5", "ling32_mtp", "ling32_mtp_mode", "glimmer_draft", "dsv41_dspark", "drafting_probe")} | {"vision": bool(j.get("vision"))}}
        out.append(m)
        if not m["fit"]:
            ctx = f.get("max-context") or f.get("ctx")
            size = next((p.stat().st_size for p in files[:1] if p.is_file()), (r["files"][0]["bytes"] if r and r["files"] else 0))
            ask.append({"id": m["id"], "name": name, "family": family_of(name) or family_of(j.get("base_family")), "bytes": size, "strata": bool(files) and files[0].suffix == ".strata",
                        "ctx": int(ctx) if str(ctx).isdigit() else None, "kv": f.get("kv") if isinstance(f.get("kv"), str) else None,
                        "args": j["args"], "mtp": j.get("qwen4_mtp"), "catalog": m["family"]})
            m["theirs"] = c and c["fit"]
    answers = calc(hw, ask)
    for m in out:
        theirs, got = m.pop("theirs", None), m["fit"] or answers[m["id"]]
        m["fit"] = theirs if theirs and got["v"] == "?" else got  # delle famiglie nuove il conto lo fa il catalogo
        m["kv_options"], repo = m["fit"].pop("kv_options", []), m["fit"].pop("repo", None)
        m["auto_drafter"], m["contexts"], m["ready"] = m["fit"].pop("auto_drafter", None), m["fit"].pop("contexts", {}), m["fit"].pop("ready", None)
        if repo and not m["repo"]:  # installato da Strata: lei sa da dove l'ha preso
            m["repo"], m["author"] = repo, repo.split("/")[0]
    taken = {(m["repo"], *(f["path"] for f in m["files"][:1])) for m in [*out, *offered.values()]}
    for key, r in published.items():  # di un file che Strata non offre resta solo il modo di togliere un download a meta'
        m = {"id": f"{r['repo']}/{r['version']}", "engine": "strata", "group": r["repo"], "name": _titled(r["repo"]), "version": r["version"], "author": r["author"], "repo": r["repo"], "gib": r["gib"], "path": None, "note": "",
             "is_new": False, "updated": r["updated"], "needs_update": False, "unofficial": True, "profile": None, "files": r["files"],
             "fit": {"v": "?", "vram": None, "ram": None, "ssd": None, "table": None, "missing": None, "why": "Strata non ha questo modello nel suo catalogo.", "source": "stima"}}
        if key not in taken and leftover(m, install_dir):
            out.append(m)
    return [*out, *offered.values()]


# ---------- parametri ----------

def _kind(j):
    return ARCHS.get(j.get("arch")) or family_of(j.get("model_name"))


def _has_drafter(j):
    """Il drafter di questo profilo e' sul disco?"""
    flags = _flags(j["args"])
    if _kind(j) == "hy4" or _kind(j) in ("qwen36", "hy4gguf") and "mtp" in flags:  # dentro il modello
        return True
    named = [v for k, v in [*j.items(), *flags.items()] if re.search("mtp|dflash|dspark|draft", k) and _is_path(v)]
    return any(Path(p).exists() for p in named) or any(w.with_name("dflash2.safetensors").exists() or any(w.parent.glob("dspark*.gguf")) for w in _weights(flags))


def _drafting(j):
    """Il drafter con cui parte questo profilo. Quasi tutti hanno drafting=off, anche accesi: ogni famiglia ha le sue voci (le *MtpChoice nell'app di Strata)."""
    said, kind, flags = j.get("drafting"), _kind(j), _flags(j["args"])
    if kind == "flashnext":  # senza la voce vale auto, e un drafter scelto per nome vince su mtp=false
        said = said or "auto"
        return "off" if said == "auto" and j.get("mtp") is False else said
    if kind == "qwen4" and j.get("mtp") is False:
        return "off"
    if kind == "qwen4":
        return said if said in ("dflash2", "mtp") else "mtp" if j.get("mtp") or j.get("qwen4_mtp_mode") == "on" else "auto"
    if kind not in ONE_DRAFTER:
        return said
    if not _has_drafter(j) or "off" in (flags.get("draft"), flags.get("dspark")) or said == "off" and kind in ("inkling", "hy4", "deepseek", "qwen36") or j.get("mtp") is False and kind not in ("inkling", "hy4", "hy4gguf"):
        return "off"
    if kind == "ling":
        return "on" if j.get("mtp") or j.get("ling32_mtp_mode") == "on" else "auto"
    return "auto" if kind == "inkling" and said in (None, "", "auto") else "on"


def _unmeasured(j):
    """Inkling in automatico accende il drafter solo dopo una misura di Strata, che con serve non parte."""
    return _kind(j) == "inkling" and _drafting(j) == "auto" and not j.get("drafting_probe")


def _set_drafting(j, value):
    """Scrive la scelta con le voci che usa l'app di Strata per quella famiglia (le sue *MtpPatch)."""
    kind, put = _kind(j), {"mtp": {"off": False, "mtp": True, "on": True}.get(value)}
    if value != "off":  # lo lascia chi ha installato il modello senza drafter
        for flag, key in (("--draft", "draft"), ("--dspark", "dspark")):
            if _flags(j["args"]).get(key) == "off":
                j["args"] = _set(j["args"], flag, None)
    if value == "off":  # con serve il motore accende il drafter se il profilo ne nomina il file, anche con mtp=false
        put |= {k: None for k in ("nemochonk_dmtp5", "ling32_mtp", "glimmer_draft", "dsv41_dspark")}
    if kind == "qwen4":
        put |= {"drafting": value, "qwen4_mtp_mode": "on" if value == "mtp" else None}
    elif kind == "ling":
        put["ling32_mtp_mode"] = "on" if value == "on" else None
    elif kind == "qwen36":
        put = {"mtp": False} if value == "off" else {"mtp": None, "drafting": None}
    elif kind == "hy4gguf":  # qui il motore guarda solo gli argomenti (withoutHy4GgufDrafting nell'app)
        put = {}
        if value == "off":
            j["args"] = [a for a in j["args"] if a != "--mtp"]
            for flag in ("--draft-tokens", "--draft", "--draft-model", "--draft-max"):
                j["args"] = _set(j["args"], flag, None)
    elif kind == "deepseek":
        put["drafting"] = "off" if value == "off" else "auto"
    elif kind == "glimmer" and value == "off":
        j["args"] = _set(j["args"], "--draft", None)
    elif kind in ("inkling", "hy4"):
        put = {"drafting": {"on": "dflash2" if kind == "inkling" else "auto"}.get(value, value)}
    elif kind not in ("nemochonk", "glimmer"):
        put = {"drafting": value, **({"mtp": None} if j.get("mtp") is False else {})}
    for k, v in put.items():
        j.pop(k, None) if v is None else j.update({k: v})


def _drafters(model):
    """Le scelte che con questo profilo Strata puo' davvero avviare; None se la famiglia non si conosce."""
    p, ready = model.get("profile") or {}, model.get("ready")
    kind = _kind(p) or family_of(model["version"])
    if kind in ONE_DRAFTER:
        return [*(["auto"] if kind in ("ling", "inkling") else []), "on", "off"] if _has_drafter(p) else ["off"]
    if kind not in ("qwen4", "flashnext"):
        return None
    if ready is None and Path(model.get("path") or "").is_file() and not drafted(model):
        return ["off"]
    return ["auto", *(d for d in ("mtp", "dflash2") if ready is None or ready[d]), "off"]


def params(model, saved):
    """Le voci del profilo, percorsi e chiavi segrete esclusi. Quelle in user_args (o il contesto scelto nell'app) sono modifiche tue: il default lo decide Strata."""
    p = model.get("profile")
    if not p:
        return []
    flags, mine = _flags(p["args"]), _flags(p.get("user_args"))
    vision = "on" if flags.pop("vision", None) else "off"
    rows = {k: v for k, v in flags.items() if isinstance(v, str) and not _is_path(v) and not SECRET.search(k)}
    rows = {**rows, "vision": vision, **{k: v for k, v in (("effort", p.get("effort")), ("drafting", _drafting(p))) if v}}
    out, offered = [], _drafters(model)
    if offered and saved.get("drafting") not in offered:  # salvata prima, o il file non c'e' piu'
        saved = {k: v for k, v in saved.items() if k != "drafting" or v == "default"}
    absent = f"Il profilo non ha il suo drafter ({ONE_DRAFTER.get(_kind(p), 'DFlash 2')}). Accendilo nell'app di Strata, che lo scarica se manca." if offered and not {"on", "mtp", "dflash2"} & set(offered) else ""
    if _unmeasured(p) and "on" in (offered or []):
        absent = "Con «auto» parte senza drafter finché Strata non ha misurato se conviene, e lo fa solo con «strata launch». Per averlo scegli «on»."
    for key, value in rows.items():
        changed = key in mine or (key in ("max-context", "ctx") and p.get("ui_context_chosen"))
        default = BY_STRATA if changed else value
        out.append({"key": key, "type": "list" if key in OPTIONS or key == "kv" else "num",
                    "options": model.get("kv_options") or [] if key == "kv" else offered if key == "drafting" and offered else OPTIONS.get(key, []),
                    "default": default, "default_source": "profilo Strata", "recommended": value if changed else None,
                    "why": "Scelto da te in Strata." if changed else absent if key == "drafting" else "", "value": default if saved.get(key) == "default" else saved.get(key) or value, "help": HELP.get(key, "Voce del profilo Strata.")})
    return out


# ---------- avvio ----------

def _set(args, flag, value):
    """Cambia, aggiunge o toglie (value None) una coppia --voce valore."""
    args = list(args)
    i = args.index(flag) if flag in args else -1
    if value is None:
        return args[:i] + args[i + 2:] if i >= 0 else args
    if i >= 0:
        args[i + 1] = value
        return args
    return [*args, flag, value]


def env():
    """Le stesse variabili di strata.cmd: il suo Python non deve vedere pacchetti di altri."""
    return {**{k: v for k, v in os.environ.items() if k.upper() not in ("PYTHONHOME", "PYTHONPATH")}, "PYTHONUTF8": "1", "PYTHONNOUSERSITE": "1"}


def _file_key(model):
    """La chiave scritta nel profilo. Si legge dal file quando serve: list_models non la porta in giro."""
    try:
        return json.loads(Path(model["path"]).read_text(encoding="utf-8-sig")).get("api_key") if model.get("path") else None
    except (OSError, ValueError):
        return None


def api_key(model, own=""):
    """La chiave che il server chiedera' e da dove viene. Come Strata: la variabile di Windows, poi il profilo; prima di tutte quella scritta nel launcher."""
    for where, v in (("launcher", own), ("windows", os.environ.get("STRATA_API_KEY")), ("profilo", _file_key(model))):
        v = str((v[0] if v else "") if isinstance(v, list) else v or "").split(",")[0].strip()
        if v:
            return ("", None) if v.lower() == "none" else (v, where)  # none = scelta di non averne
    return "", None


def command(model, rows, folder, own_key=""):
    """Avvia una copia del profilo con i valori scelti: quello di Strata resta com'e'. own_key sostituisce la chiave del profilo e non finisce su disco."""
    j = json.loads(Path(model["path"]).read_text(encoding="utf-8-sig"))
    flags = _flags(j["args"])
    for r in rows:
        key, value = r["key"], r["value"]
        if key in ("effort", "drafting"):
            if value == (_drafting(j) if key == "drafting" else j.get(key)) and not (key == "drafting" and value == "off" and _kind(j) in ONE_DRAFTER):  # spento nell'app: va scritto lo stesso, vedi _set_drafting
                continue
            _set_drafting(j, value) if key == "drafting" else j.update({key: value})
        elif key == "vision":
            if value == "off":
                j["args"] = [a for a in j["args"] if a != "--vision"]
                j.pop("vision", None)  # con la sezione presente Strata rimette --vision da sola
            elif "vision" not in flags:
                j["args"] = [*j["args"], "--vision"]
        elif value != flags.get(key):
            value = None if value == BY_STRATA else value
            j["args"] = _set(j["args"], f"--{key}", value)
            if f"--{key}" in (j.get("user_args") or []):
                j["user_args"] = _set(j["user_args"], f"--{key}", value)
            if key in ("max-context", "ctx") and "ui_context_chosen" in j:
                j["ui_context_chosen"] = value is not None
    file = Path(folder) / "strata-run.json"
    file.write_text(json.dumps(j, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"argv": [str(PYTHON), str(CONTROL / "strata.py"), "serve", "--profile", str(file), "--port", str(PORT)], "env": {**env(), **({"STRATA_API_KEY": own_key} if own_key else {})},
            "lines": [f"profilo = {model['path']} (si avvia una copia)"] + [f"{r['key']} = {r['value']}" for r in rows]}


# ---------- prova ----------

ALONE = False  # la prova di Strata interroga il motore gia' acceso
CASES = {"short": "Testo breve", "prompt-4k": "Dopo 4K", "prompt-16k": "Dopo 16K"}


def _context_key(rows):
    return next((r["key"] for r in rows if r["key"] in ("max-context", "ctx")), "max-context")


def choices(model, rows, hw):
    """Cio' che si puo' provare con questo modello. La scelta automatica di Strata si mostra con il drafter che userebbe."""
    p, offered = model.get("profile") or {}, _drafters(model)
    now, auto = next((r["value"] for r in rows if r["key"] == "drafting"), None), model.get("auto_drafter")
    if _flags(p.get("args") or []).get("loop-adapter"):  # con Loop Strata tiene spento il drafter, qualunque sia la scelta
        offered = ["off"]
    if offered and "auto" not in offered:
        auto = offered[0]
    elif offered and auto not in offered:  # Qwen4 senza i suoi file parte senza; Flash-Next puo' ripiegare sull'altro
        auto = "off" if _kind(p) == "qwen4" or _unmeasured(p) else None
    now = auto if now in ("auto", BY_STRATA) or offered == ["off"] else now
    name = ONE_DRAFTER.get(_kind(p))
    gib = {int(k): v for k, v in (model.get("contexts") or {}).items()}
    return {"drafters": [bench.drafter(d, auto, now, name if d == "on" else None) for d in offered or ["profilo"] if d != "auto"],
            "contexts": bench.contexts(max(gib, default=262144), None, bench.number(rows, _context_key(rows)), gib.get),
            "vision": [False, True] if p.get("vision") or _flags(p.get("args") or []).get("vision") else [False]}


def pick(rows, drafter, context, vision):
    return {_context_key(rows): str(context), "vision": "on" if vision else "off", **({} if drafter == "profilo" else {"drafting": drafter})}


def read_bench(j):
    """I giri uno per uno, non il riassunto: li' un giro fallito sparisce senza dirlo."""
    write, read = {}, []
    for r in j["requests"]:
        if r["phase"] == "performance" and r["status"] in ("completed", "truncated") and r["metrics"]["decode_tps"]:
            write.setdefault(CASES.get(r["case_id"]), []).append(r["metrics"]["decode_tps"])
            if r["case_id"] == "prompt-16k":
                read.append(r["metrics"]["prompt_tps"])
    got = {"speeds": history.speeds(write, CASES.values()), "read": history.speed(read), "engine_version": j["software"]["engine_version"]}
    if j["request_counts"]["sanity"]["failed"]:
        raise ValueError("il motore non ha risposto a tutte le domande della prova")
    return {**got, "quality": {"right": j["quality"]["passed"], "of": j["quality"]["total"]}}


def check_drafter(asked, engine):
    """Strata puo' accenderne un altro se quello chiesto non parte: la misura avrebbe il nome sbagliato. False se non dice abbastanza per saperlo."""
    used, note = engine.get("drafting"), engine.get("drafting_note") or ""
    own = next((x[k].get("on") for f, k in (("nemochonk", "drafting"), ("ling32", "mtp")) if isinstance(x := engine.get(f), dict) and isinstance(x.get(k), dict)), None)
    if own is not None:  # queste famiglie lo dicono nella loro sezione, e in "drafting" scrivono sempre off
        used = "on" if own else "off"
    if asked == "profilo" or not used:
        return bool(used)
    if asked == "on":
        if used == "off" and (note or own is not None):
            raise ValueError(f"Strata è partita senza drafter. {note}".strip())
        return used != "off"
    if used == "on":
        raise ValueError("Strata ha acceso il drafter anche se era spento.")
    if used != asked:
        raise ValueError(f"Strata ha usato {bench.DRAFTERS.get(used, [used])[0]} al posto di {bench.DRAFTERS[asked][0]}. {note}".strip())
    return True


def check_running(job, want, key=""):
    if not check_drafter(want["drafter"], (runner.get(PORT, "/metrics", 10, key) or {}).get("engine") or {}):
        job.log("Strata non dice quale drafter sta usando: non posso controllarlo.")


def measure(job, model, plan, want, folder, key=""):
    """La prova standard di Strata sul motore acceso: tre giri di velocita' e 12 domande con risposta nota."""
    check_running(job, want, key)
    seen = {"Velocità": 0, "Domande": 0}

    def read(line):  # Strata scrive «[3/22] nome» quando comincia una richiesta: la prima scalda il motore, le ultime 12 sono le domande
        if at := re.match(r"\[\d+/\d+\] (\w+)-", line):
            name = "Domande" if at[1] == "sanity" else "Velocità"
            seen[name] += 1
            job.phase(name, f"{seen[name]} su {12 if name == 'Domande' else 10}")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        code, out, err = runner.run(job, _argv("bench", "run", "--url", f"http://127.0.0.1:{PORT}", "--out", str(Path(tmp) / "prova"), "--output", "json", "--skip-model-hash"),
                                    {**env(), **({"STRATA_API_KEY": key} if key else {})}, line=read)
        if job.cancelled:
            return None
        try:
            return read_bench(json.loads((Path(tmp) / "prova/results.json").read_text(encoding="utf-8")))
        except OSError:
            raise ValueError(f"la prova di Strata si è fermata (codice {code}): {runner.clean(' / '.join((err or out).strip().splitlines()[-3:]))}") from None


def ask(job, port):
    """Le stesse 12 domande a un altro motore, corrette con le regole di Strata. None se Strata non c'e'."""
    newest = LOCAL / "Strata/components/control" / (_control() or "-")
    if not PYTHON.is_file():
        return None
    done = []

    def read(line):
        if line.startswith("{"):
            done.append(line)
            job.phase("Domande", f"{len(done)} su 12")
    code, out, err = runner.run(job, [str(PYTHON), "-B", str(HERE / "strata_ask.py"), str(newest if newest.is_dir() else CONTROL), str(port)], env(), line=read)
    if job.cancelled:
        return None
    got = [json.loads(line) for line in out.splitlines() if line.startswith("{")]
    if code or len(got) < 12 or any(x["failed"] for x in got):
        raise ValueError(f"il motore non ha risposto a tutte le domande: {next((x['reason'] for x in got if x['failed']), runner.clean(err.strip()[-200:]))}")
    return {"right": sum(x["passed"] for x in got), "of": len(got)}


def weights(model):
    return _weights(_flags(model["profile"]["args"]))


# ---------- download, eliminazione, aggiornamento ----------

def _bases():
    return list(dict.fromkeys([*FOLDERS, MODELS_DIR]))


def _sub(model):
    return (model.get("repo") or "").replace("/", "--")


def _pieces(model, base):
    """Cio' che un'installazione interrotta ha lasciato qui. Una tabella intera da sola puo' essere di un altro modello: conta il primo file."""
    out = []
    for i, f in enumerate(model.get("files") or []):
        whole = Path(base) / f["dir"] / f["name"] if f.get("dir") else None
        got = whole and [p for p in [whole, *whole.parent.glob(glob.escape(whole.name) + ".*")] if p.is_file() and (p.name == whole.name and p.stat().st_size == f["bytes"] or re.fullmatch(r"\.(part|joining).*", p.name[len(whole.name):]))]
        if not got and not i:
            return []
        out += got or []
    return out


def base_for(model):
    """Un download interrotto riprende dov'era."""
    return next((b for b in _bases() if _pieces(model, b)), None) or hub.started(_bases(), _sub(model), model.get("files"))


def folder_for(model, base=None):
    """Strata mette ogni famiglia in una sua cartella; prima il launcher scaricava in una per repository."""
    first = next(iter(model.get("files") or []), {})
    return Path(base or base_for(model)) / (first.get("dir") or _sub(model))


def to_get(model, base):
    """(quanto manca, quanto pesa) in byte: il totale di Strata, o la somma dei file se e' di piu' (dal suo toglie le tabelle che trova sul PC)."""
    here = sum(p.stat().st_size for p in _pieces(model, base) if any(p.name == f["name"] for f in model["files"]))
    total = max(model["download"], sum(f["bytes"] for f in model["files"]))
    return total - here, total


def _data_dir():
    """Dove Strata tiene cio' che prepara: la cartella scelta nella sua app, altrimenti la sua."""
    try:
        return Path(json.loads((LOCAL / "Strata/app-settings.json").read_text(encoding="utf-8-sig")).get("data_dir") or LOCAL)
    except (OSError, ValueError, AttributeError, TypeError):
        return LOCAL


def copies(model):
    """Dei GGUF di Qwen4 Strata prepara una copia della prima parte: [(byte, dove)]."""
    f = (model.get("files") or [{"path": ""}])[0]
    return [(f["bytes"] + round(1.8 * GIB), _data_dir())] if model.get("family") == "qwen4-35b-a3b" and f["path"].endswith(".gguf") else []


def _control():
    """La cartella del Control in uso, "" se e' quello dell'app."""
    try:
        return json.loads((LOCAL / "Strata/components/control/active.json").read_text(encoding="utf-8"))["folder"]
    except (OSError, ValueError, KeyError):
        return ""


def idle():
    """L'app di Strata tiene la porta anche senza un modello: solo lei risponde qui, e dice se ne ha uno."""
    got = runner.get(PORT, "/api/health") or {}
    engine, backend = got.get("engine"), got.get("backend")
    return isinstance(engine, dict) and engine.get("running") is False and isinstance(backend, dict) and backend.get("kind") == "unavailable"


def _ask_drafter(model, hw):
    """Che drafter Strata usa con questo modello su questa scheda, e da dove lo prende."""
    ask = json.dumps({"drafter": {**model["pick"], "strata": model["files"][0]["path"].endswith(".strata"), "gpu": hw.get("gpu"), "vram": hw.get("vram_gib"), "ram": hw.get("ram_gib")}}).encode()
    try:
        r = subprocess.run([str(PYTHON), "-B", "-X", "utf8", str(HERE / "strata_fit.py"), str(CONTROL)], input=ask, capture_output=True, timeout=60, creationflags=NO_WINDOW)
        return json.loads(r.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return {"how": "?"}


def drafter(model, hw, base=None):
    """Il drafter di questo modello. Il suo peso di solito e' gia' nel totale che dice Strata; se il file c'e' gia', non pesa."""
    if not model.get("pick") or not model.get("files"):
        return {"how": "?"}
    d = _ask_drafter(model, hw)
    here = d.get("file") and Path(base or base_for(model)) / d["family"] / d["file"]
    return {**d, "bytes": 0} if here and here.is_file() else {"included": True, **d}


def drafted(model):
    """Il profilo installato ha il suo drafter sul disco?"""
    if any((model.get("ready") or {}).values()):  # quello di Flash-Next sta nella cartella dati e il profilo non lo nomina
        return True
    try:
        j = json.loads(Path(model["path"]).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return False
    return _has_drafter(j)


def _argv(*args):
    return [str(PYTHON), str(CONTROL / "strata.py"), *args]


def _follow(job, argv, read):
    """Esegue un comando di Strata passando ogni riga a `read`; il codice d'uscita, o None se annullato."""
    p = subprocess.Popen(argv, env=env(), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", creationflags=NO_WINDOW)

    def guard():  # la lettura delle righe si blocca: l'annullamento lo guarda un altro thread
        while p.poll() is None:
            if job.cancelled:
                runner.kill(p.pid)
            time.sleep(0.2)
    threading.Thread(target=guard, daemon=True).start()
    with p:
        for line in p.stdout:
            read(runner.clean(line.strip()))
    return None if job.cancelled else p.returncode


def install(job, argv):
    errors = []

    def read(line):
        try:
            e = json.loads(line)
            kind = e["event"]
        except (ValueError, KeyError, TypeError):
            return job.log(line) if line else None
        if kind == "progress":
            done, total = e.get("done_bytes") or 0, e.get("total_bytes") or 0
            job.update(100 * done / total if total else None, f"Strata: {e.get('label')}, {hub.num(done)} di {hub.num(total)} GiB")
        elif kind == "step":
            job.update(None, f"Strata: {e.get('title')}")
        elif kind != "done":
            text = " ".join(str(e[k]) for k in ("message", "hint") if e.get(k))
            job.log(text)
            if kind == "error":
                errors.append(text)
    code = _follow(job, argv, read)
    if code:
        raise ValueError(f"Strata non ha completato l'installazione: {errors[0] if errors else f'codice {code}'}")


def download(job, model, base=None, argv=_argv):
    """Scarica e installa Strata, con il nome che il modello ha nel suo catalogo."""
    if not model.get("pick"):
        raise ValueError("Strata non ha questo modello nel suo catalogo")
    if problem := lacks(HOME):
        raise ValueError(f"per scaricare e avviare un modello serve Strata: {problem}")
    args, base = ["install", "--family", model["pick"]["family"], "--model", model["pick"]["model"]], Path(base or base_for(model))
    if _path_key(base) != _path_key(MODELS_DIR):
        args += ["--models-dir", str(base)]
    install(job, argv(*args, "--yes", "--no-start", "--output", "jsonl"))


def _path_key(p):
    return os.path.normcase(os.path.abspath(p))


# i drafter che il launcher mette accanto a un modello, anche scaricati a meta' (allora hanno il nome pubblicato)
BESIDE = re.compile(r"(Qwen4-35B-A3B-MTP|NemoChonk-Nano-95B-A7B-DMTP5)\.strata|dflash2\.safetensors|(Qwen4-35B-A3B-MTP|NemoChonk-Nano-95B-A7B-DMTP5|Inkling-2-Mini-DFlash2)[\w-]*\.(strata|safetensors)\.\w{8}\.part")


def _used_by_others(model, install_dir):
    own = _path_key(model["path"] or "")
    return {_path_key(a) for p, j in _profiles(install_dir or INSTALL_DIR) if _path_key(p) != own for a in [*map(str, j["args"]), j.get("custom_source")] if _is_path(a)}


def _built(model, others):
    """Cio' che Strata ha preparato solo per questo profilo, in cartelle con il suo nome: lo rifa' reinstallando."""
    flags, out = _flags(model["profile"]["args"]), []
    for d in (flags.get("pack"), _is_path(flags.get("native")) and str(Path(flags["native"]).parent)):
        if _is_path(d) and Path(d).name.lower() == (model.get("version") or "").lower() and not any(Path(o).is_relative_to(_path_key(d)) for o in others):
            out += [f for f in Path(d).rglob("*") if f.is_file()]
    return out


def removable(model, install_dir=None):
    """I pesi che usa solo questo profilo, con l'originale se l'ha scaricato il launcher. Il profilo resta: e' di Strata."""
    others, source, note = _used_by_others(model, install_dir), model["profile"].get("custom_source"), ""
    weights = _weights(_flags(model["profile"]["args"]))
    if _is_path(source) and Path(source).is_file():
        ours = _path_key(Path(source).parent.parent) in map(_path_key, _bases()) and "--" in Path(source).parent.name
        beside = [f for f in Path(source).parent.iterdir() if f.is_file() and f != Path(source)]
        if ours and _path_key(source) not in others and all(BESIDE.fullmatch(f.name) for f in beside):  # nessun altro modello nella cartella: il drafter messo li' accanto non serve piu'
            weights += beside
        if ours or Path(_path_key(source)).is_relative_to(_path_key(MODELS_DIR)):
            weights.append(Path(source))
        elif _path_key(source) not in map(_path_key, weights):
            note = f"Resta l'originale, {source}. "
    mine = list({_path_key(w): w for w in [*weights, *_built(model, others)] if w.is_file()}.values())
    kept = [w.name for w in mine if _path_key(w) in others]
    note += (f"Resta {', '.join(kept)}, che serve anche ad altri modelli. " if kept else "") + "Il profilo di Strata resta."
    return [w for w in mine if _path_key(w) not in others], note


def leftover(model, install_dir=None):
    old = {Path(b) / _sub(model): hub.leftovers(Path(b) / _sub(model), model.get("files")) for b in _bases()}  # dove scaricava il launcher prima del catalogo
    new = [_pieces(model, b) for b in _bases()]
    if not any(new) and not any(old.values()):
        return []
    others = _used_by_others(model, install_dir)
    first = Path((model.get("files") or [{"path": ""}])[0]["path"]).name
    installed = lambda pieces: any(p.name == first and _path_key(p) in others for p in pieces)  # il profilo nomina solo la prima parte: le altre sono sue
    found = [p for pieces in new if not installed(pieces) for p in pieces]
    old = {folder: mine for folder, mine in old.items() if not installed(mine)}
    for folder, mine in old.items():
        if mine and "--" in folder.name and not any(Path(o).parent == Path(_path_key(folder)) for o in others):  # nessun modello installato usa il drafter li' accanto
            mine += [p for p in folder.iterdir() if BESIDE.fullmatch(p.name) and p not in mine]
        found += mine
    return [p for p in dict.fromkeys(found) if _path_key(p) not in others]


def update(job, argv=_argv):
    lines = []

    def read(line):
        if line:
            lines.append(line)
            job.log(line)
            job.update(None, f"Aggiorno Strata: {line[:120]}")
    code = _follow(job, argv("update"), read)
    if code:
        raise ValueError(f"Strata non si è aggiornata (codice {code}): {' '.join(lines[-2:])}")
