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
from urllib.parse import quote

import bench
import files as hub
import hf
import history
import novita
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
EXPERTS = "expert-profile-40x256.bin"  # come lo chiama Strata: l'ordine di partenza degli esperti nella scheda
OWN = None  # i profili scritti dal launcher, per le versioni che Strata non ha nel catalogo
OFFICIAL, REPO = "strata-engine", "niko1221/strata"
PORT = 47831
BY_STRATA = "deciso da Strata"
SECRET = re.compile(r"api[-_]?key|secret|password|token(?!s)", re.I)
FAMILY = (("nemochonk", "nemochonk"), ("inkling2mini", "inkling"), ("hy4flash", "hy4"), ("qwen38flashnext", "flashnext"), ("qwen435ba3b", "qwen4"))
FAMILIES = {"nemochonk": "nemochonk", "inkling": "inkling-2-mini", "hy4": "hy4-flash", "flashnext": "qwen", "qwen4": "qwen4-35b-a3b"}  # come le chiama il catalogo
ARCHS = {"ling32": "ling", "muse-glimmer": "glimmer", "deepseek41": "deepseek", "qwen35moe": "qwen36", "qwen4exp_q4_lite": "qwen4", "hy4-flash": "hy4gguf"}  # le famiglie che si riconoscono da "arch" nel profilo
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
    "effort": "Quanto ragiona il modello.",
    "drafting": "Chi propone i token in anticipo.",
    "loop-passes": "Passaggi del modulo Loop di Qwen4.",
    "loop-coda": "Quale parte finale usa il modulo Loop.",
    "loop": "Qwen4 rilegge ogni parola due volte: va più piano e risponde meglio, ragionando meno.",
    "computer": "Quanta memoria resta agli altri programmi mentre il modello è acceso.",
    "sampling.temperature": "Quanto variano le risposte. 0 = sempre la parola più probabile.",
    "sampling.top_p": "Sceglie tra le parole più probabili che insieme arrivano a questa quota.",
    "sampling.top_k": "Sceglie tra questo numero di parole più probabili.",
    "sampling.min_p": "Scarta le parole molto meno probabili della prima.",
    "sampling.repetition_penalty": "Sopra 1 scoraggia le ripetizioni.",
    "reasoning_budget_tokens": "Token massimi di ragionamento per ogni risposta. 0 = nessun limite.",
    "parallel": "Quante richieste il motore serve insieme. Ognuna occupa memoria.",
    "extra-args": "Argomenti passati così come sono al motore di Strata, per esempio --spec 3. Quelli già presenti vengono sostituiti.",
}
OPTIONS = {"effort": ["off", "low", "high", "xhigh"], "drafting": ["auto", "mtp", "dflash2", "off"]}
# famiglia -> (voce del profilo, {scelta: cosa ci scrive l'app; None = toglie la voce}): le *EffortPatch dell'app
EFFORTS = {"qwen4": ("effort", {"off": "off", "low": "low", "high": "high", "xhigh": "xhigh"}), "nemochonk": ("reasoning_effort", {"off": "none", "low": "low", "high": None, "max": "max"}),
           "glimmer": ("reasoning_effort", {"low": "low", "medium": "medium", "high": "high", "xhigh": None}), "deepseek": ("reasoning_effort", {"off": "none", "low": "low", "medium": "medium", "high": None, "max": "max"}),
           "ling": ("thinking", {"off": "off", "on": "on"})}
READERS = {"nemochonk": "nemochonk_vision", "glimmer": "glimmer_mmproj", "deepseek": "dsv41_mmproj"}  # chi nomina il file del lettore di immagini nel profilo
DEVICES = {"nemochonk": "nemochonk_vision_device", "glimmer": "glimmer_vision_device", "deepseek": "dsv41_vision_device"}
# il file che l'installer mette accanto al modello e la voce con cui l'app lo accende
BESIDES = {"nemochonk": ("nemochonk_dmtp5", "NemoChonk-Nano-95B-A7B-DMTP5.strata"), "ling": ("ling32_mtp", "Ling-3.2-Air-MTP.strata"), "glimmer": ("glimmer_draft", "dflash-Muse-Glimmer-1.5-30B-Q4_K.gguf"),
           "deepseek": ("dsv41_dspark", "dspark-DeepSeek-V4.1-Flash-1214-MXFP4.gguf"), "qwen4": ("qwen4_mtp", "Qwen4-35B-A3B-MTP.strata")}
# lo stesso per il lettore di immagini: l'argomento del motore e il file. DeepSeek accende da solo quello che trova
EYES = {"glimmer": ("--mmproj", "mmproj-Muse-Glimmer-1.5-30B-Q8_0.gguf"), "nemochonk": ("--vision", "NemoChonk-Nano-95B-A7B-Vision.strata")}
LOOP_FILE = "Qwen4-35B-A3B-Loop.safetensors"
LOOP_FLAGS = ("--loop-adapter", "--loop-passes", "--loop-coda", "--loop-direct-t1", "--loop", "--loop-file")
VISION_FLAGS = ("--vision", "--vision-mode", "--mmproj", "--vision-shard", "--vision-device", "--vision-max-pixels", "--vision-resident", "--vision-lazy")
GROUPS = {"kv": "Contesto", "sampling": "Stile delle risposte", "reasoning_budget_tokens": "Ragionamento", "loop-passes": "Ragionamento", "loop-coda": "Ragionamento", "parallel": "Richieste", "extra-args": "Altri parametri"}  # quelle della tabella ce l'hanno scritto
SAMPLING = {"temperature": (0, 10), "top_p": (0.01, 1), "top_k": (1, 64), "min_p": (0, 1), "repetition_penalty": (0.01, 10)}
REFUSED = {"nemochonk": {"repetition_penalty"}, "ling": {"repetition_penalty", "min_p"}}  # con queste nel profilo il motore rifiuta ogni richiesta
WORK_MIB = 1536  # quanta scheda lascia l'app con «Lascia spazio»; 1024 sopra i 16 GB
DATA = json.loads((HERE / "strata_params.json").read_text(encoding="utf-8"))
KEYS = (*(x["K"] for x in DATA["params"] if x.get("At") == "config"), "args", "user_args", "effort", "reasoning_effort", "thinking", "drafting", "mtp", "qwen4_mtp", "qwen4_mtp_mode", "qwen4_loop", "model_name", "ui_context_chosen", "ui_vision_enabled", "ui_vision_device", "ui_resource_profile",
        "sampling", "reasoning_budget_tokens", "parallel", "custom_source", "launcher", "arch", "nemochonk_dmtp5", "ling32_mtp", "ling32_mtp_mode", "glimmer_draft", "dsv41_dspark", "drafting_probe", *READERS.values(), *DEVICES.values())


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


def news(update, _installed, fetch=None):
    """Le note delle versioni con un motore piu' nuovo del componente piu' vecchio. Parametri e file nuovi Strata li dichiara solo da installata."""
    was = min((_numbers(p.split(" → ")[0].split()[-1]) for p in update["parts"]), default=[])

    def after(_, body):
        engine = re.search(r"badge/engine-([\d.]+)-", body)
        return bool(engine) and _numbers(engine[1]) > was
    return {"releases": novita.releases(REPO, after, fetch), "params": [], "gone": []}


# ---------- cio' che puo' cambiare ----------

def _engine_dirs():
    return [LOCAL / "Strata/components/engine", *sorted((LOCAL / "Strata/components/shapes").glob("*/engine"))]


def watched():
    found = list(_known())
    return [CONTROL / "VERSION", LOCAL / "Strata/components/control/active.json", FEED, *_engine_dirs(), *(p for p, _ in found), *(w for _, j in found for w in _parts(j))]


def _numbers(v):
    return [int(x) for x in re.findall(r"\d+", v.split("-")[0])]


def _newest(d):
    return max([x.name for x in d.iterdir() if x.is_dir()] if d.is_dir() else [], key=_numbers, default="").split("-")[0] or None


def engine_versions():
    return sorted(filter(None, map(_newest, _engine_dirs())), key=_numbers)


def snapshot(models, folder):
    return {"": {"versione": version(), **{"motore" if d.parent.name == "components" else f"motore {d.parent.name}": _newest(d) for d in _engine_dirs()}},
            ", profili": {j["model_name"]: hashlib.sha256(json.dumps(j["args"]).encode()).hexdigest() for _, j in _known()},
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


def _known(install_dir=None):
    """I profili di Strata, poi quelli del launcher."""
    yield from _profiles(install_dir or INSTALL_DIR)
    if OWN:
        yield from _profiles(OWN)


def _weights(flags):
    return [Path(flags[k]) for k in ("model", "native", "ple-gguf") if _is_path(flags.get(k))]


def _parts(j):
    """I pesi con tutte le loro parti: il profilo nomina solo la prima. Di Qwen4 no: la seconda e' la tabella, che sta a parte e puo' venire da un altro modello."""
    out = _weights(_flags(j["args"]))
    for p in [] if j.get("arch") == "qwen4exp_q4_lite" else list(out):
        if got := re.fullmatch(r"(.+-)00001(-of-(\d{5})\.gguf)", p.name):
            out += [p.with_name(f"{got[1]}{i:05}{got[2]}") for i in range(2, int(got[3]) + 1)]
    return list(dict.fromkeys(out))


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
    for path, j in _known(install_dir):
        files = _parts(j)
        gone = [p.name for p in files if not p.is_file()]
        if gone and j.get("launcher"):  # torna tra quelli da scaricare
            continue
        size, counted = (sum(p.stat().st_size for p in l if p.is_file()) for l in (files, _weights(_flags(j["args"]))))  # le misure gia' fatte valgono per i byte dei file nominati
        gib = None if gone else round(size / GIB, 1) or None
        # il profilo di un modello del catalogo si chiama come lui; quello di un file tuo si riconosce dal file
        c = offered.pop(path.stem.removeprefix("strata-").lower(), None)
        source = Path(str(j.get("custom_source") or "")).name
        r = c or next((r for (_, p), r in published.items() if source and Path(p).name == source), None)
        name = j["model_name"]
        shown = j.get("display_name") or _pretty(name)
        m = {"id": f"installato/{path.stem if j.get('launcher') else name}", "engine": "strata", "group": r["repo"] if r else f"installato/{name}", "name": f"{c['title']} {c['version']}" if c and shown == name else shown,
             "version": name, "author": r["author"] if r else "installato", "repo": r["repo"] if r else None, "gib": gib or (r and r["gib"]),
             "path": None if gone else str(path), "note": f"Strata ha il profilo, ma sul disco non c'è più {', '.join(gone)}." if gone else "",
             "is_new": False, "updated": r and r["updated"], "needs_update": False, "fit": _saved_plan(j), "files": r["files"] if r else [], "local_bytes": counted,
             "family": c["family"] if c else j.get("base_family") or j.get("family") or FAMILIES.get(family_of(name)), **({k: c[k] for k in ("pick", "title", "download", "was")} if c else {}),
             "hw": {k: hw.get(k) for k in ("vram_gib", "ram_gib")},
             "profile": {k: j.get(k) for k in KEYS} | {"vision": {k: v.get(k) for k in ("max_tokens", "min_tokens")} if isinstance(v := j.get("vision"), dict) else bool(v), "env": {x["K"]: j["env"].get(x["K"]) for x in DATA["params"] if x.get("At") == "env"} if isinstance(j.get("env"), dict) else {}}}
        out.append(m)
        ask.append(_item(m, j, r["files"][0]["bytes"] if r and r["files"] else 0) | {"gpu": hw.get("gpu")})
        if mine := j.get("launcher"):
            m.update(repo=mine["repo"], author=mine["repo"].split("/")[0], group=mine["repo"], unofficial=True, recipe=mine)
        m["theirs"] = c and c["fit"]
    here = {m["repo"] for m in out if m["path"] and m.get("recipe")}
    for r in published.values():  # quelli che Strata non ha, ma con il comando scritto dal loro autore
        if (told := r.get("recipe") or {}).get("files") and r["repo"] not in here and f"{r['repo']}/{r['version']}" not in [c["was"] for c in offered.values()]:
            weigh = [f for f in told["files"] if f["sha256"]]
            m = {"id": f"{r['repo']}/{r['version']}", "engine": "strata", "group": r["repo"], "name": _titled(r["repo"]), "version": r["version"], "author": r["author"], "repo": r["repo"], "gib": round(sum(f["bytes"] for f in weigh) / GIB, 1),
                 "path": None, "note": "", "is_new": bool(r.get("is_new")), "updated": r["updated"], "needs_update": False, "unofficial": True, "recipe": told, "profile": None, "files": weigh, "fit": None, "family": FAMILIES["qwen4"]}
            out.append(m)
            ask.append(_item(m, _written(m, Path(), Path("tabella.gguf"), None), r["files"][0]["bytes"]) | {"gpu": hw.get("gpu")})
    for i in ask:
        if i["own"]:
            i["near"] = [x["args"] for x in ask if x["family"] == "qwen4" and not x["own"]]
    answers = calc(hw, ask)
    for m in out:
        theirs, plan, got = m.pop("theirs", None), m["fit"], answers[m["id"]]
        own = {k: got[k] for k in ("kv_options", "repo", "auto_drafter", "contexts", "ready", "extras") if k in got}
        m["fit"] = {**((plan or theirs) if (plan or theirs) and got["v"] == "?" else got), **own}  # senza un conto di adesso vale quello di quando fu installato, o del catalogo
        m["kv_options"], repo = m["fit"].pop("kv_options", []), m["fit"].pop("repo", None)
        m["auto_drafter"], m["contexts"], m["ready"] = m["fit"].pop("auto_drafter", None), m["fit"].pop("contexts", {}), m["fit"].pop("ready", None)
        m["extras"] = m["fit"].pop("extras", {})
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


def _item(m, j, published=0):
    """La domanda per strata_fit: questo modello, avviato con questo profilo."""
    f, files = _flags(j["args"]), _weights(_flags(j["args"]))
    ctx, pack, name, kind = f.get("max-context") or f.get("ctx"), bool(files) and files[0].suffix == ".strata", j["model_name"], _kind(j)
    where, keep = _vision(j), f.get("vram-reserve-mib")
    if where == "on" and isinstance(j.get("vision"), dict) and j["vision"].get("gpu") is True:  # nessuna scelta nell'app, ma il profilo lo mette sulla scheda
        where = "gpu"
    if where == "on" and j.get(DEVICES.get(kind)) in ("cpu", "gpu"):
        where = j[DEVICES[kind]]
    return {"id": m["id"], "name": name, "family": kind if kind in ("ling", "glimmer", "deepseek") else family_of(name) or family_of(j.get("base_family")), "bytes": next((p.stat().st_size for p in files[:1] if p.is_file()), published), "strata": pack,
            "ctx": int(ctx) if str(ctx).isdigit() else None, "kv": f.get("kv") if isinstance(f.get("kv"), str) else None, "args": j["args"], "mtp": j.get("qwen4_mtp") or (pack and _kind(j) == "qwen4" and _side(j, BESIDES["qwen4"][1])) or None,
            "catalog": m["family"], "own": bool(j.get("launcher")), "vision": where != "off", "device": where, "reserve": int(keep) if str(keep).isdigit() else None, "drafter": _drafting(j) != "off", "auto": _drafting(j) == "auto", "loop": _loop(j) == "on", "work": j.get("ui_resource_profile") == "work"}


# ---------- parametri ----------

def _kind(j):
    return ARCHS.get(j.get("arch")) or family_of(j.get("model_name"))


def _side(j, name):
    """Un file che va accanto al modello: li', o nella cartella della sua famiglia dove Strata mette i modelli. None se non c'e'."""
    places = [*(w.parent for w in _weights(_flags(j["args"]))), *(b / FAMILIES.get(_kind(j), _kind(j) or "") for b in map(Path, _bases()))]
    return next((str(d / name) for d in places if (d / name).is_file()), None)


def _has_drafter(j):
    """Il drafter e' sul disco, anche se il profilo non lo nomina?"""
    return _names_drafter(j) or _kind(j) in BESIDES and _kind(j) != "qwen4" and bool(_side(j, BESIDES[_kind(j)][1]))


def _names_drafter(j):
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
    if not _names_drafter(j) or "off" in (flags.get("draft"), flags.get("dspark")) or said == "off" and kind in ("inkling", "hy4", "deepseek", "qwen36") or j.get("mtp") is False and kind not in ("inkling", "hy4", "hy4gguf"):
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
    if value in ("on", "mtp") and kind in BESIDES and not j.get(BESIDES[kind][0]) and not _names_drafter(j) and (side := _side(j, BESIDES[kind][1])):  # come l'app: il file accanto al modello, se il profilo non lo nomina
        j[BESIDES[kind][0]] = side
        if flag := {"glimmer": "--draft", "deepseek": "--dspark-gguf"}.get(kind):
            j["args"] = _set(j["args"], flag, side)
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
    if p.get("launcher"):  # DFlash 2 e' uno solo per tutta la famiglia, e il motore controlla ogni sua proposta; MTP invece nasce da una versione precisa
        return ["dflash2", "off"] if ready and ready["dflash2"] else ["off"]
    if ready is None and Path(model.get("path") or "").is_file() and not drafted(model):
        return ["off"]
    return ["auto", *(d for d in ("mtp", "dflash2") if ready is None or ready[d]), "off"]


def _drop(args, *flags):
    """Toglie le voci e il loro valore, se ce l'hanno."""
    out, skip = [], False
    for a in map(str, args or []):
        if a in flags:
            skip = True
        elif skip and not a.startswith("--"):
            skip = False
        else:
            out.append(a)
            skip = False
    return out


def _beside_deepseek(j):
    """DeepSeek accende da solo il lettore che trova accanto al modello, anche se il profilo non lo nomina."""
    return _kind(j) == "deepseek" and any(any(w.parent.glob("mmproj*.gguf")) for w in _weights(_flags(j["args"])))


def _names_reader(j):
    flag = _flags(j["args"]).get("vision")
    return bool(j.get("vision") or j.get(READERS.get(_kind(j))) or _flags(j["args"]).get("mmproj") or (flag if _kind(j) in ("inkling", "hy4", "ling") else _is_path(flag)))


def _eyes(j):
    """Il lettore di immagini accanto al modello, se il profilo non ne nomina uno."""
    return None if _names_reader(j) or _kind(j) not in EYES else _side(j, EYES[_kind(j)][1])


def _sees(j):
    """C'e' un lettore di immagini, nel profilo o accanto al modello?"""
    return _names_reader(j) or _beside_deepseek(j) or bool(_eyes(j))


def _vision(j):
    """off, on (dove gira lo decide Strata), cpu o gpu."""
    flags = _flags(j["args"])
    if j.get("ui_vision_enabled") is False or not (flags.get("vision") or flags.get("mmproj") or j.get("vision") or _beside_deepseek(j)):
        return "off"
    said = j.get("ui_vision_device") or j.get(DEVICES.get(_kind(j)))
    return said if said in ("cpu", "gpu") and (_kind(j) in DEVICES or j.get("vision")) else "on"


def _set_vision(j, value, place):
    """place = dove Strata metterebbe il lettore di immagini su questa scheda."""
    kind, was = _kind(j), _vision(j)
    if (value != "off") != (_vision(j) != "off"):  # l'interruttore dell'app: per Strata conta piu' degli argomenti
        j["ui_vision_enabled"] = value != "off"
    if value == "off":
        j["args"] = _drop(j["args"], *VISION_FLAGS)
        for k in ("vision", READERS.get(kind), DEVICES.get(kind)):  # con la voce presente Strata rimette il lettore da sola
            j.pop(k, None)
        return
    if isinstance(j.get("vision"), dict) and value != "on":
        cpu = value == "cpu" and j["vision"].pop("cpu_exe", None)
        j["vision"].update({"gpu": value == "gpu", **({"exe": cpu} if cpu else {})})
    if added := _eyes(j):  # come l'installer di Strata, che scrive sempre anche dove gira
        j[READERS[kind]] = added
        j["args"] = _set(j["args"], EYES[kind][0], added)
    if kind in DEVICES and (value != "on" or kind == "nemochonk" or added):
        said = j.get(DEVICES[kind])
        where = value if value != "on" else said if was == "on" and said in ("cpu", "gpu") else place
        j[DEVICES[kind]] = where
        j["args"] = _set(_drop(j["args"], "--vision-resident"), "--vision-mode", where)
        if kind == "deepseek" and where == "gpu":
            j["args"].append("--vision-resident")


def _place(model):
    """La regola della versione installata; se non la dice, quella di prima: sulla scheda da 24 GB in su."""
    return ((model.get("extras") or {}).get("vision") or {}).get("where") or ("gpu" if ((model.get("hw") or {}).get("vram_gib") or 0) >= 23 else "cpu")


def _effort(j):
    kind = _kind(j)
    if kind not in EFFORTS:
        return j.get("effort")
    key, words = EFFORTS[kind]
    said = str(j.get(key) or "").lower()
    if kind == "ling":
        return "on" if said in ("on", "true", "1", "yes", "high") else "off"  # senza la voce Strata lo tiene spento
    if kind == "qwen4" and not said:
        said = "off" if j.get("thinking") in ("off", False) else "high"
    said = {"none": "off", "minimal": "low", "med": "medium"}.get(said, said)
    if said == "off" and "off" not in words:
        return "low"
    return said if said in words else "max" if said == "xhigh" and "max" in words else next((k for k in words if words[k] is None), "high")


def _set_effort(j, value):
    if _kind(j) not in EFFORTS:
        j["effort"] = value
        return
    key, words = EFFORTS[_kind(j)]
    j.pop("reasoning_effort", None)  # dove c'e', vince sulle altre voci
    j.update({key: words[value]} if words[value] else {})
    if key == "effort":
        j["thinking"] = j["ui_thinking_written"] = "off" if value == "off" else "on"


def _loop(j):
    return "on" if j.get("qwen4_loop") or _flags(j["args"]).get("loop-adapter") else "off"


def _loop_file(j):
    named = j.get("qwen4_loop") or _flags(j["args"]).get("loop-adapter")
    return named if _is_path(named) and Path(named).is_file() else _side(j, LOOP_FILE)


def _set_loop(j, value):
    file, model = _loop_file(j), next(iter(_weights(_flags(j["args"]))), Path())
    for k in ("args", "user_args"):
        if k in j:
            j[k] = _drop(j[k], *LOOP_FLAGS)
    if value == "off":
        j.pop("qwen4_loop", None)
        j.pop("loop_direct_t1", None)
        return
    # i pacchetti di Strata scelgono da soli la parte finale
    j["args"] = [*j["args"], "--loop-adapter", file, "--loop-passes", "2", *([] if model.suffix == ".strata" else ["--loop-coda", "universal"])]
    j.update(qwen4_loop=file, loop_direct_t1=True)


def _num(x):
    return f"{x:.1f}".replace(".", ",")


def _get(model, what):
    x = (model.get("extras") or {}).get(what)
    return x and {"what": what, "name": x["name"], "bytes": x["bytes"]}


def _table(kind, flags, card):
    """Le voci di strata_params.json per questa famiglia, {nome: voce}. main e' il motore di Flash-Next, Qwen3.6 e Qwen4: il profilo lo dice con --native."""
    mine = {kind, *(["main"] if kind in (None, "flashnext", "qwen36", "qwen4") and "native" in flags else [])}
    return {x["K"]: x for x in DATA["params"] if mine & {*x.get("For", mine)} and kind not in x.get("No", ()) and (card or 0) <= x.get("Card", 1e9)}


def _off_flag(x, kind):
    """L'argomento che spegne una voce, dove non basta toglierla."""
    return (x.get("Off") or {}).get(kind) or (x.get("Off") or {}).get("main")


def _in_profile(x, p, flags, kind):
    """Il valore che il profilo da' a una voce della tabella, None se non la nomina."""
    at, key = x.get("At", "args"), x["K"]
    v = flags.get(key) if at == "args" else ((p.get(at) if isinstance(p.get(at), dict) else None) or {}).get(key.removeprefix(f"{at}.")) if at != "config" else p.get(key)
    if x.get("Kind") == "bool":
        if at == "args" and v is None and (_off_flag(x, kind) or "")[2:] in flags:
            return "off"
        return None if v is None else "off" if v in (False, "0", "") else "on"
    if x.get("Kind") in ("file", "dir", "new"):  # i percorsi del profilo non si mostrano: finche' non scegli resta il suo
        return None
    return ", ".join(map(str, v)) if isinstance(v, list) else None if v is None or v is True else str(v)


def params(model, saved):
    """Cio' che si puo' scegliere per il prossimo avvio, percorsi e chiavi segrete esclusi. Quelle in user_args (o il contesto scelto nell'app) sono modifiche tue: il default lo decide Strata."""
    p = model.get("profile")
    if not p:
        return []
    kind, flags, mine, out = _kind(p), _flags(p["args"]), _flags(p.get("user_args")), []

    def add(key, value, options=(), changed=False, **more):
        default, strict = BY_STRATA if changed else value, more.get("strict")
        now = saved.get(key)
        now = default if now == "default" else value if now is None or strict and now not in [*options, value] else now
        out.append({"key": key, "type": "list" if options or strict else "num", "options": list(options), "default": default, "default_source": "profilo Strata", "recommended": value if changed else None,
                    "why": "Scelto da te in Strata." if changed else "", "value": now, "profile": value, "help": HELP.get(key, "Voce del profilo Strata."), "group": GROUPS.get(key.split(".")[0], "Altri parametri"), "note": "", **more})
        return out[-1]

    ctx = next((k for k in ("max-context", "ctx") if isinstance(flags.get(k), str)), None)
    if ctx:
        gib = {int(k): v for k, v in (model.get("contexts") or {}).items()}
        r = add(ctx, flags[ctx], [str(c) for c in sorted(gib)], ctx in mine or bool(p.get("ui_context_chosen")), main=True, **({"strict": True} if gib else {"min": 4096, "max": 1048576, "int": True}))
        size = gib.get(int(r["value"])) if r["value"].isdigit() else None
        r["note"] = f"La cache del contesto occupa {_num(size)} GiB." if size else ""
    places = ["on", "cpu", "gpu"] if kind in DEVICES or p.get("vision") else ["on"]
    vision = add("vision", _vision(p), ["off", *places] if _sees(p) else ["off"], main=True, strict=True, **({} if _sees(p) or not _get(model, "vision") else {"get": _get(model, "vision")}))
    if not _sees(p):
        vision["note"] = "Il profilo non ha il lettore di immagini." if vision.get("get") else "Il profilo non ha il lettore di immagini: si aggiunge dall'app di Strata."
    elif kind == "nemochonk":
        vision["note"] = "Il lettore di immagini occupa 1,6 GiB di RAM se gira sul processore. Sulla scheda prende posto solo mentre legge un'immagine." if _place(model) == "gpu" and ((model.get("hw") or {}).get("vram_gib") or 0) < 23 else "Il lettore di immagini occupa 1,6 GiB: di RAM se gira sul processore, della scheda se gira lì."
    loop = None
    if kind == "qwen4":
        there = bool(_loop_file(p))
        loop = add("loop", _loop(p) if there else "off", ["off", "on"] if there else ["off"], main=True, strict=True, **({} if there or not _get(model, "loop") else {"get": _get(model, "loop")}))
        loop["note"] = HELP["loop"]
    now, offered = _drafting(p), _drafters(model)
    if now:
        absent = ("" if "dflash2" in offered else "Strata non ha detto se il drafter DFlash 2 è su questo PC." if model.get("ready") is None else "Può usare DFlash 2, il drafter di Qwen4-35B-A3B. Manca il file: lo scarica l'app di Strata, se scegli DFlash 2 per un Qwen4 del suo catalogo.") if p.get("launcher") else f"Il profilo non ha il suo drafter ({ONE_DRAFTER.get(kind) or (_get(model, 'drafting') or {}).get('name', 'DFlash 2')})." if offered and not {"on", "mtp", "dflash2"} & set(offered) else ""
        get = absent and _get(model, "drafting")
        r = add("drafting", now, offered or OPTIONS["drafting"], main=True, strict=True, name=ONE_DRAFTER.get(kind), **({"get": get} if get else {}))
        r["note"] = absent + ("" if get or not absent else " Accendilo nell'app di Strata, che lo scarica se manca." if not p.get("launcher") else "")
        if p.get("launcher") and not absent:
            r["note"] = "DFlash 2 è il drafter di Qwen4-35B-A3B, da cui nasce questo modello. Il motore controlla ogni parola che propone."
        if (model.get("extras") or {}).get("drafting", {}).get("advised") and r["value"] == "off":
            r["note"] = f"{r['note']} Strata, su questa scheda, lo accende nelle installazioni nuove.".strip()
        if _unmeasured(p) and "on" in (offered or []):
            r["note"] = "Con «auto» parte senza drafter finché Strata non ha misurato se conviene, e lo fa solo con «strata launch». Per averlo scegli «on»."
        r["why"] = r["note"]
        x = (model.get("extras") or {}).get("drafting", {})
        if x.get("mine") and not x.get("at") and r["value"] in ("auto", "mtp") and not (loop and loop["value"] == "on"):
            r["note"] = f"Il drafter del profilo è nato da un'altra versione. Al primo avvio Strata prepara quello di questa, accanto al modello: {_num(x['size'] / 1e9)} GB su disco, niente da scaricare."
        if loop and loop["value"] == "on":
            r.update(value="off", default="off", blocked="Con Loop acceso Strata tiene spento il drafter. Spegni Loop per sceglierlo.")
    if effort := _effort(p):
        add("effort", effort, EFFORTS[kind][1] if kind in EFFORTS else OPTIONS["effort"], main=True, strict=True)
    if kind in ("nemochonk", "qwen4"):
        r = add("computer", "work" if p.get("ui_resource_profile") == "work" else "performance", ["performance", "work"], main=True, strict=True)
        hw = model.get("hw") or {}
        own = saved.get("vram-reserve-mib") if saved.get("vram-reserve-mib") not in (None, "default") else mine.get("vram-reserve-mib")
        card, ram = _num((int(own) if str(own).isdigit() else _work_mib(hw)) / 1024), hw.get("ram_gib") or 0
        keep = min(8, max(5, -int(-ram * 0.2 // 1)))
        r["note"] = (f"Lascia liberi almeno {card} GiB della scheda." if kind == "qwen4" else f"Lascia liberi {keep} GiB di RAM e {card} GiB della scheda.") if r["value"] == "work" else "Usa tutta la scheda, tranne la memoria riservata." if kind == "qwen4" else "Lascia liberi 2 GiB di RAM."
    if told := p.get("launcher"):
        for r in out:
            r["default_source"] = "scelto dal launcher"
    table = _table(kind, flags, (model.get("hw") or {}).get("vram_gib"))
    many = kind in ("inkling", "deepseek", "flashnext", "glimmer") or kind == "qwen4" and any(w.suffix == ".strata" for w in _weights(flags))
    hidden = {ctx, "vision", *(["parallel"] if many else []), *(k for k in table if k != "kv"), *(x["Off"][k][2:] for x in table.values() if "Off" in x for k in x["Off"]), *(["vision-mode"] if kind in DEVICES else []), *(["loop-passes", "loop-coda"] if loop and loop["value"] == "off" else [])}
    for key, value in flags.items():
        if key not in hidden and isinstance(value, str) and not _is_path(value) and not SECRET.search(key):
            add(key, value, model.get("kv_options") or _choices(table.get("kv"), kind) if key == "kv" else (), key in mine, **({"type": "list"} if key == "kv" else {}))
            if told:
                out[-1]["default_source"] = "comando dell'autore" if f"--{key}" in told["args"] else "scelto dal launcher"
    for key, (low, high) in ((k, v) for k, v in SAMPLING.items() if k not in REFUSED.get(kind, ())):
        add(f"sampling.{key}", _said((p.get("sampling") or {}).get(key)), min=low, max=high, int=key == "top_k")
    for r in out if told else ():
        if r["key"].startswith("sampling."):
            r["default_source"] = "modello da cui nasce" if r["key"][9:] in ((told.get("sampling") or {}).get("values") or {}) else "motore"
    add("reasoning_budget_tokens", _said(p.get("reasoning_budget_tokens")), min=0, max=1048576, int=True)
    has = {r["key"] for r in out}
    for key, x in table.items():
        at = x.get("At", "args")
        if key in has or at == "vision" and not isinstance(p.get("vision"), dict) or x.get("Needs") and not now and key not in flags:
            continue
        said, own = _in_profile(x, p, flags, kind), {k: x[k.capitalize()] for k in ("min", "max") if k.capitalize() in x}
        options, what = ["off", "on"] if x.get("Kind") == "bool" else _choices(x, kind), x.get("Kind", "num")
        r = add(key, said or x.get("Base") or BY_STRATA, options, said is not None and key in mine, type={"num": "num", "bool": "list", "list": "list"}.get(what, "text"), kind=what, at=at, help=x["Help"], group=x["G"],
                **own, **({"int": not x.get("Dec")} if own else {}), **({"free": True} if x.get("Free") or what == "dir" else {"strict": True} if options else {}), **({"like": x["Like"]} if "Like" in x else {}))
        if said is None:
            r["default_source"] = "motore"
        elif told and at == "args":
            r["default_source"] = "comando dell'autore" if f"--{key}" in told["args"] else "scelto dal launcher"
        stop = _stopped(x["Needs"], next((d["value"] for d in out if d["key"] == "drafting"), None), model.get("auto_drafter")) if x.get("Needs") else \
            "Loop è spento: accendilo nella voce Loop." if x.get("If") == "loop" and loop["value"] == "off" else "La visione è spenta: accendila nella voce Visione." if at == "vision" and vision["value"] == "off" else None
        if stop:  # resta in elenco, cosi' si salva e si azzera come le altre
            r.update(value=r["profile"], blocked=stop)
    if many:
        r = add("parallel", _said(flags.get("parallel") or p.get("parallel")), min=1, max=64 if kind in ("qwen4", "glimmer") else 8, int=True)  # l'argomento vince sulla voce
        if loop and loop["value"] == "on":
            r.update(value=r["default"], blocked="Con Loop acceso il motore serve una richiesta per volta.")
    add("extra-args", BY_STRATA, type="text")
    for r in out:
        r["quiet"] = r["value"] == r["default"] and not r.get("main") and r["key"] not in flags and (r["value"] == BY_STRATA or "at" in r or r["key"].startswith("sampling."))
    return out


def _stopped(needs, drafter, auto):
    """Perche' una voce del drafter adesso non conta: e' spento, o e' quella dell'altro, che Strata toglie."""
    if drafter == "off":
        return "Il drafter è spento: accendilo nella voce Drafter."
    names, used = {"mtp": "MTP", "dflash2": "DFlash 2"}, auto if drafter == "auto" else drafter
    return f"Vale solo con {names[needs]}: sceglilo nella voce Drafter." if needs in names and used in names and used != needs else None


def _choices(x, kind):
    return [o for o in ((x or {}).get("OptBy", {}).get(kind) or (x or {}).get("Opt") or "").split(",") if o]


def _said(v):
    return BY_STRATA if v is None else str(v)


def _work_mib(hw):
    return 1024 if (hw.get("vram_gib") or 0) > 16 else WORK_MIB


JOINED = re.compile(r"(--[\w-]+)(?:\s+|=)(\S.*)")


def _split(text):
    """Una voce e il suo valore scritti in un pezzo solo («--spec=4», «"--spec 4"») si dividono, come fa Strata: altrimenti il controllo sui nomi non li vedrebbe."""
    out, todo = [], [a.strip('"') for a in re.findall(r'"[^"]*"|\S+', text)]
    for a in todo:
        while m := JOINED.fullmatch(a):
            out.append(m[1])
            a = m[2].strip()
        out.append(a)
    return out


def check_value(row, value):
    """I limiti dell'app di Strata sui valori scritti a mano."""
    if row["key"] != "extra-args":
        if value in (*row.get("options", ()), row.get("default"), row.get("profile")):
            return
        if len(value) > 2000 or not value.isprintable():
            raise ValueError(f"valore non valido per {row['key']}")
        hub.check_path(row["key"], row.get("kind"), value, ".bin", fresh=True)
        if "like" in row and (not re.fullmatch(row["like"], value) or row["key"] == "aliases" and len(names := [a.strip() for a in value.split(",")]) != len({*names} - {""})):
            raise ValueError(f"valore non valido per {row['key']}")
        if "min" in row:
            if not re.fullmatch(r"\d+" if row["int"] else r"\d+([.]\d+)?", value) or not row["min"] <= float(value) <= row["max"]:
                raise ValueError(f"{row['key']} vuole un numero intero tra {row['min']} e {row['max']}" if row["int"] else f"{row['key']} vuole un numero tra {row['min']} e {row['max']}")
        return
    parts = _split(value)
    if len(value) > 400 or not value.isprintable() or not parts or not parts[0].startswith("--"):
        raise ValueError("gli argomenti cominciano con --, per esempio --spec 3")
    names = [a[2:].split("=")[0].lower() for a in parts if a.startswith("--")]
    if bad := next((n for n in names if n in ("host", "port", "config", "profile") or SECRET.search(n)), None):
        raise ValueError(f"--{bad} non si può scrivere qui")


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


def _write(j, r):
    """Una voce della tabella, dove Strata la legge. Gli argomenti vanno anche tra quelli «tuoi» (user_args): altrimenti Strata ne ricalcola alcuni."""
    key, value, at = r["key"], r["value"], r["at"]
    x = next(x for x in DATA["params"] if x["K"] == key)
    switch = x.get("Kind") == "bool"
    gone = value == BY_STRATA or value == "off" and "off" in r["options"] and (switch or x.get("Base") == "off")  # dove spento non e' il default, si scrive
    if at == "args":
        off = _off_flag(x, _kind(j))
        for where in ("args", "user_args"):
            had = j.get(where) or []
            new = _drop(had, f"--{key}", *([off] if off else [])) if switch or gone else _set(had, f"--{key}", value)
            if switch and (value == "on" or value == "off" and off):
                new.append(f"--{key}" if value == "on" else off)
            if where in j or new:
                j[where] = new
        return
    if at == "vision" and not isinstance(j.get("vision"), dict):  # visione spenta
        return
    where = j if at == "config" else j.setdefault(at, {})
    if value == BY_STRATA or gone and at == "env":
        where.pop(key.removeprefix(f"{at}."), None)
    elif switch:
        where[key] = x.get("On", "1") if at == "env" else value == "on"
    elif x.get("Kind") == "text":
        where[key] = [a.strip() for a in value.split(",")]  # l'unica e' aliases
    else:
        where[key.removeprefix(f"{at}.")] = value if at == "env" or not re.fullmatch(r"\d+([.]\d+)?", value) else float(value) if "." in value else int(value)


def _applied(model, rows):
    """Il profilo con i valori scelti, scritti dove li scrive l'app di Strata per quella famiglia."""
    j = json.loads(Path(model["path"]).read_text(encoding="utf-8-sig"))
    flags, now, hw, was = _flags(j["args"]), {r["key"]: r["value"] for r in rows}, model.get("hw") or {}, j.get("ui_resource_profile")
    if "loop" in now and now["loop"] != _loop(j):
        _set_loop(j, now["loop"])
    special = {"loop", "vision", "effort", "drafting", "computer", "reasoning_budget_tokens", "parallel", "extra-args"}
    for r in rows:
        key, value = r["key"], r["value"]
        layer, named = (model.get("extras") or {}).get("drafting", {}), Path(j.get("qwen4_mtp") or "-").exists()
        if key == "drafting" and _kind(j) == "qwen4" and value in ("auto", "mtp") and (layer.get("mine") or not named):  # arrivato dopo l'installazione, o nato da un'altra versione: il profilo di Strata non nomina quello giusto
            pack = any(w.suffix == ".strata" for w in _weights(flags))
            if made := layer.get("at") or (pack and not named and _side(j, BESIDES["qwen4"][1])):
                j["qwen4_mtp"] = made
        if key == "effort" and value != _effort(j):
            _set_effort(j, value)
        elif key == "drafting" and not r.get("blocked") and (value != _drafting(j) or value == "off" and _kind(j) in ONE_DRAFTER):  # spento nell'app: va scritto lo stesso, vedi _set_drafting
            _set_drafting(j, value)
        elif key == "vision" and (value != "off" or _vision(j) != "off" or _sees(j)):
            _set_vision(j, value, _place(model))
        elif key == "computer" and value != (j.get("ui_resource_profile") or "performance"):
            j["ui_resource_profile"] = value
        elif "at" in r:
            if value != r["profile"]:
                _write(j, r)
        elif key.startswith("sampling.") or key in ("reasoning_budget_tokens", "parallel"):
            where, name = (j.get("sampling") or {}, key[9:]) if key.startswith("sampling.") else (j, key)
            if value != r["profile"]:
                for args in ("args", "user_args"):  # parallel di Glimmer: conta l'argomento
                    if f"--{key}" in (j.get(args) or []):
                        j[args] = _set(j[args], f"--{key}", None if value == BY_STRATA else value)
                where.pop(name, None) if value == BY_STRATA else where.update({name: int(value) if value.isdigit() else float(value)})
                if where is not j:
                    j["sampling"] = where
        elif key not in special and value != flags.get(key):
            value = None if value == BY_STRATA else value
            j["args"] = _set(j["args"], f"--{key}", value)
            if f"--{key}" in (j.get("user_args") or []):
                j["user_args"] = _set(j["user_args"], f"--{key}", value)
            if key in ("max-context", "ctx") and "ui_context_chosen" in j:
                j["ui_context_chosen"] = value is not None
    if j.get("launcher") and now.get("drafting") == "dflash2" and (pack := (model.get("ready") or {}).get("at")):  # sta tra i dati di un altro Qwen4: Strata lo cercherebbe accanto a questo
        j["dflash2"] = {"pack": pack, "tap": "block-input"}
    reserve = next((r for r in rows if r["key"] == "vram-reserve-mib"), None)
    if _kind(j) == "qwen4" and now.get("computer") == "work" != was and "vram-reserve-mib" not in _flags(j.get("user_args")) and (not reserve or reserve["value"] in (reserve["profile"], BY_STRATA)):  # come l'app: almeno questa, se non l'hai scritta tu
        had = _flags(j["args"]).get("vram-reserve-mib")
        j["args"] = _set(j["args"], "--vram-reserve-mib", str(max(int(had) if str(had).isdigit() else 0, _work_mib(hw))))
    if now.get("extra-args", BY_STRATA) != BY_STRATA:
        parts = _split(now["extra-args"])
        names = [a for a in parts if a.startswith("--")]
        j["args"] = [*_drop(j["args"], *names), *parts]
        j["user_args"] = [*_drop(j.get("user_args"), *names), *parts]
    return j


def command(model, rows, folder, own_key=""):
    """Avvia una copia del profilo con i valori scelti: quello di Strata resta com'e'. own_key sostituisce la chiave del profilo e non finisce su disco."""
    file = Path(folder) / "strata-run.json"
    file.write_text(json.dumps(_applied(model, rows), ensure_ascii=False, indent=1), encoding="utf-8")
    return {"argv": [str(PYTHON), str(CONTROL / "strata.py"), "serve", "--profile", str(file), "--port", str(PORT)], "env": {**env(), **({"STRATA_API_KEY": own_key} if own_key else {})},
            "lines": [f"profilo = {model['path']} (si avvia una copia)"] + [f"{r['key']} = {r['value']}" for r in rows if not r.get("quiet")]}


def fit_with(model, rows, hw):
    """La memoria con i valori scelti adesso; None se Strata non ha un conto per questo modello."""
    got = fits(hw, [_item(model, _applied(model, rows)) | {"gpu": hw.get("gpu")}])[model["id"]]
    return None if got["v"] == "?" else {k: v for k, v in got.items() if k not in ("kv_options", "repo", "auto_drafter", "contexts", "ready", "extras")}


def started(model, rows):
    """{list, bare}: gli argomenti che il motore ricevera' davvero (bare = mancano visione e drafter, perche' il motore non e' installato), chiesti alla funzione con cui Strata lo avvia. La prima risposta puo' volere un quarto di minuto: Strata chiede a Windows che schede ci sono."""
    j = {k: v for k, v in _applied(model, rows).items() if not SECRET.search(k)}
    try:
        r = subprocess.run([str(PYTHON), "-B", "-X", "utf8", str(HERE / "strata_fit.py"), str(CONTROL)], input=json.dumps({"start": j}).encode(), env=env(), capture_output=True, timeout=90, creationflags=NO_WINDOW)
        got = json.loads(r.stdout)
        args = got["args"]
    except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired):
        raise ValueError("Strata non ha detto quali argomenti userebbe") from None
    out = []
    for a in map(str, args):
        if (m := JOINED.fullmatch(a)) and SECRET.search(m[1]):
            a = f"{m[1]}=***"
        out.append("***" if out and out[-1].startswith("--") and SECRET.search(out[-1]) and not a.startswith("--") else Path(a).name if _is_path(a) else a)
    return {"list": out, "bare": bool(got.get("bare"))}


def _fingerprint(x, revision):
    """L'impronta pubblicata sulla pagina, per un file di cui Strata dichiara solo la dimensione."""
    page = hf._fetch(f"{hf.API}models/{quote(x['repo'])}/revision/{quote(revision)}?blobs=true")
    f = next((f for f in page.get("siblings") or [] if f.get("rfilename") == x["path"]), {})
    sha = (f.get("lfs") or {}).get("sha256")
    if f.get("size") != x["bytes"] or not re.fullmatch(r"[0-9a-f]{64}", str(sha)):
        raise ValueError(f"{x['name']}: la pagina non dà un'impronta per il file che Strata si aspetta")
    return sha


def _make(job, model, x):
    """Lo strato di bozza di un Qwen4 GGUF lo prepara Strata, dal modello o dai pezzi che scarica."""
    hub.room([(x["folder"], x["room"])])
    said = []

    def read(line):
        if line.startswith("[!]"):
            said.append(line[3:].strip())
        if m := re.search(r"(\d+\.\d+) / (\d+\.\d+) GB", line):
            job.update(100 * float(m[1]) / max(float(m[2]), 0.01), f"Scarico {x['name']}: {_num(float(m[1]))} di {_num(float(m[2]))} GB")
        elif line:
            job.log(line)
    job.update(None, f"Strata prepara {x['name']}")
    made = Path(x["folder"]) / x["file"]
    fresh = not made.exists()
    code = _follow(job, [str(PYTHON), "-B", "-X", "utf8", str(HERE / "strata_fit.py"), str(CONTROL), "make", x["folder"], *x["make"], str(Path(model["path"]).parent)], read)
    if code != 0 and fresh and made.is_dir():  # interrotto: a meta' sembrerebbe pronto. I pezzi scaricati stanno altrove e restano
        shutil.rmtree(made)
    if code == 0 and not (made / ".strata-prepared.json").is_file():  # resto di un'interruzione, che Strata tiene per buono
        raise ValueError(f"{made} è incompleta: eliminala e riprova")
    if code:
        raise ValueError(f"Strata non ha preparato {x['name']}: {said[-1] if said else f'codice {code}'}")
    return code == 0


def _pre(model):
    """Fino alla 1.21 il tokenizer dei modelli fuori catalogo si preparava come qwen35: basta il nome giusto, le parole sono le stesse."""
    own = json.loads(Path(model["path"]).read_text(encoding="utf-8-sig"))  # model["profile"] porta solo le voci che servono alla pagina
    file = Path(own.get("tokenizer") or "") / "tokenizer.json"
    if not own.get("launcher") or not file.is_file():
        return
    j = json.loads(file.read_text(encoding="utf-8"))
    if isinstance(j, dict) and j.get("pre") == "qwen35":
        tmp = file.with_suffix(".tmp")
        tmp.write_text(json.dumps({**j, "pre": "qwen4"}, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(file)


def prepare(job, model, rows):
    """Prima di ogni avvio il tokenizer. Poi, con MTP: se il drafter del profilo e' nato da un'altra versione, Strata prepara quello di questa. Se non riesce si parte con l'altro, come fa la sua app."""
    try:
        _pre(model)
    except (OSError, ValueError) as e:
        job.log(f"Tokenizer non corretto: {e}")
    x = (model.get("extras") or {}).get("drafting", {})
    if not x.get("mine") or next((r["value"] for r in rows if r["key"] == "drafting"), None) not in ("auto", "mtp"):
        return
    made = Path(x["folder"]) / x["file"]
    if x.get("at") and (made / ".strata-prepared.json").is_file():
        return
    x.pop("at", None)
    try:
        if made.is_dir() and not (made / ".strata-prepared.json").is_file():  # interrotto a meta': e' una cartella del launcher
            shutil.rmtree(made)
        if _make(job, model, x):
            x["at"] = str(made)
    except (OSError, ValueError) as e:
        job.log(f"Parto con il drafter nato da un'altra versione: {e}")


def fetch_extra(job, model, what, fetch=None):
    """Il drafter, il lettore di immagini o il file di Loop, dalla pagina ufficiale e con l'impronta attesa, accanto al modello. True se e' arrivato."""
    x = (model.get("extras") or {}).get(what)
    if not x or not model.get("path"):
        raise ValueError("Strata non dice da dove prendere questo file")
    if x.get("make"):
        return _make(job, model, x)
    target = _weights(_flags(model["profile"]["args"]))[0].with_name(x["file"])
    if target.is_file():
        return True
    part = target.with_name(target.name + ".part")
    hub.room([(target.parent, x["bytes"] - (part.stat().st_size if part.is_file() else 0))])
    revision = x.get("revision") or "main"
    if not (fetch or hub.fetch)(job, f"{hub.HOST}/{x['repo']}/resolve/{quote(revision)}/{quote(x['path'])}", x["bytes"], x["sha256"] or _fingerprint(x, revision), part, x["name"]):
        return False
    part.replace(target)
    return True


# ---------- prova ----------

ALONE = False  # la prova di Strata interroga il motore gia' acceso
CASES = {"short": "Testo breve", "prompt-4k": "Dopo 4K", "prompt-16k": "Dopo 16K"}


def _context_key(rows):
    return next((r["key"] for r in rows if r["key"] in ("max-context", "ctx")), "max-context")


def choices(model, rows, hw):
    """Cio' che si puo' provare con questo modello. La scelta automatica di Strata si mostra con il drafter che userebbe."""
    p, offered = model.get("profile") or {}, _drafters(model)
    now, auto = next((r["value"] for r in rows if r["key"] == "drafting"), None), model.get("auto_drafter")
    if next((r["value"] for r in rows if r["key"] == "loop"), _loop({"args": [], **p})) == "on":  # con Loop Strata tiene spento il drafter, qualunque sia la scelta
        offered = ["off"]
    if offered and "auto" not in offered:
        auto = _drafting(p) if p.get("launcher") else offered[0]
    elif offered and auto not in offered:  # Qwen4 senza i suoi file parte senza; Flash-Next puo' ripiegare sull'altro
        auto = "off" if _kind(p) == "qwen4" or _unmeasured(p) else None
    now = auto if now in ("auto", BY_STRATA) or offered == ["off"] else now
    name = ONE_DRAFTER.get(_kind(p))
    gib = {int(k): v for k, v in (model.get("contexts") or {}).items()}
    return {"drafters": [bench.drafter(d, auto, now, name if d == "on" else None) for d in offered or ["profilo"] if d != "auto"],
            "contexts": bench.contexts(max(gib, default=262144), None, bench.number(rows, _context_key(rows)), gib.get),
            "vision": [False, True] if p.get("vision") or _flags(p.get("args") or []).get("vision") or p.get("args") and _sees(p) else [False]}


def pick(rows, drafter, context, vision):
    now = next((r["value"] for r in rows if r["key"] == "vision"), "on")  # se hai scelto dove gira il lettore di immagini, resta li'
    return {_context_key(rows): str(context), "vision": "off" if not vision else now if now != "off" else "on", **({} if drafter == "profilo" else {"drafting": drafter})}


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
        if used == "off" and (note or own is not None or engine.get("arch") == "muse-glimmer"):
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
    if model.get("recipe"):
        total = sum(f["bytes"] for f in model["files"])
        return total - _got(Path(base) / _sub(model), model["files"]), total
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
    if model.get("recipe"):  # arriva gia' preparato
        return []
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


# ---------- versioni fuori dal catalogo, con il comando del loro autore ----------

def _got(folder, files):
    """Byte gia' sul PC, interi o a meta'."""
    return sum(f["bytes"] if whole.is_file() and whole.stat().st_size == f["bytes"] else min(part.stat().st_size, f["bytes"]) if part.is_file() else 0
               for f in files for whole, part in [(folder / f["dir"] / f["name"], hub.part_of(folder / f["dir"], f))])


def companions(model, base=None, python=None):
    """Cio' che il comando lascia prendere altrove: {table, vision} -> {path} se un Qwen4 di questo PC ce l'ha gia', altrimenti da dove si scarica. La tabella dell'autore vince."""
    here, folder = {}, Path(base or base_for(model)) / _sub(model)
    for _, j in _known():
        if _kind(j) == "qwen4":
            for k, p in (("table", _flags(j["args"]).get("ple-gguf")), ("vision", (j.get("vision") or {}).get("mmproj") if isinstance(j.get("vision"), dict) else None)):
                if _is_path(p) and Path(p).is_file():
                    here.setdefault(k, {"path": p, "name": Path(p).name})
    if own := model["recipe"].get("table"):
        here["table"] = {"path": str(folder / own), "name": own}
    if len(here) < 2:
        try:
            r = subprocess.run([str(python or PYTHON), "-B", "-X", "utf8", str(HERE / "strata_fit.py"), str(CONTROL), "companions"], env=env(), capture_output=True, timeout=60, creationflags=NO_WINDOW)
            for k, f in json.loads(r.stdout).items():
                there = folder / f["name"]
                here.setdefault(k, {"path": str(there), "name": f["name"]} if there.is_file() and there.stat().st_size == f["bytes"] else {"name": f["name"], "bytes": f["bytes"], "repo": f["repo"], "file": {**f, "dir": ""}})
        except (OSError, ValueError, KeyError, AttributeError, subprocess.TimeoutExpired):
            pass
    if "table" not in here:
        raise ValueError("manca la tabella n-gram di Qwen4, e Strata non dice da dove prenderla")
    return here


def _written(model, folder, table, vision):
    """Il profilo di una versione fuori dal catalogo: il comando dell'autore, con i file di qui. Cio' che lui non dice lo sceglie il launcher, e si cambia nella pagina."""
    told, slug, native = model["recipe"], re.sub(r"[^a-z0-9._-]", "-", model["version"].lower()), folder / model["recipe"]["native"]
    args = ["--pack", str(folder / "pack"), "--native", str(native), "--native-dense-gguf", str(native), "--ple-gguf", str(table), "--expert-profile", str(folder / EXPERTS), *(x for pair in told["args"].items() for x in pair)]
    for flag, value in (("--max-context", "131072"), ("--kv", "int8"), ("--spec", "2")):  # senza contesto il motore si ferma a 4096 token; senza --spec non parte, e Strata mette 2 anche a drafter spento
        if flag not in args:
            args += [flag, value]
    engine = LOCAL / "Strata/components/shapes/q4_lite/engine"
    newest = max((d.name for d in engine.iterdir() if (d / "strata-vision.exe").is_file()) if engine.is_dir() else [], key=_numbers, default=None)
    sees = {"vision": {"exe": str(engine / newest / "strata-vision.exe"), "mmproj": str(vision), "model": str(native), "gpu": False, "max_tokens": 300, "threads": max(1, min((os.cpu_count() or 8) // 2, 16))}, "ui_vision_enabled": False} if vision and newest else {}
    return {"exe": "component:strata-q4-lite", "args": [*args, *(["--vision"] if sees else [])], "cwd": str(CONTROL), "tokenizer": str(folder / "tokenizer"), "model_name": slug, "display_name": _titled(model["repo"]), "arch": "qwen4exp_q4_lite",
            "log": str(Path(OWN or folder) / f"{_sub(model)}.log"), "lib_dirs": [], "port": PORT, "drafting": "off", "mtp": False, "effort": "high", "thinking": "on", "ui_thinking_written": "on", "base_family": FAMILIES["qwen4"],
            "custom_source": str(native), **({"sampling": told["sampling"]["values"]} if told.get("sampling") else {}), **sees, "launcher": {**told, "repo": model["repo"]}}


def _plan(model):
    return Path(OWN) / f"da-finire-{_sub(model)}.json"


def _install_told(job, model, base, get=None, small=None, python=None):
    """Scarica i file dell'autore e quelli che mancano, prepara il tokenizer con lo strumento di Strata e scrive il profilo per ultimo: finche' non c'e', il modello non risulta sul PC."""
    get, small, folder, told = get or hub.get, small or hub.small, Path(base) / _sub(model), model["recipe"]
    if not _newest(LOCAL / "Strata/components/shapes/q4_lite/engine"):
        raise ValueError("manca il motore di Strata per Qwen4: arriva con il primo modello Qwen4 del suo catalogo")
    if not OWN:
        raise ValueError("il launcher non ha una cartella per il profilo")
    near = companions(model, base, python)
    fetched = [n["file"] for n in near.values() if n.get("file")]
    chat = told["tokenizer"]
    groups = [(model["repo"], told["files"]), *((f["repo"], [f]) for f in fetched), (chat["repo"], chat["files"])]
    hub.room([(folder, sum(f["bytes"] for _, files in groups for f in files) - sum(_got(folder, [f for f in files if f["sha256"]]) for _, files in groups))])
    plan = _plan(model)
    if fetched:  # se il download si ferma, «Elimina» deve sapere anche di questi
        plan.parent.mkdir(parents=True, exist_ok=True)
        plan.write_text(json.dumps(fetched), encoding="utf-8")
    for repo, files in groups:
        for d in dict.fromkeys(f["dir"] for f in files):
            if (heavy := [f for f in files if f["dir"] == d and f["sha256"]]) and get(job, repo, heavy, folder / d) is None:
                return
        for f in files:
            if job.cancelled:
                return
            if not f["sha256"]:
                small(repo, f, folder / f["dir"])
    job.update(None, "Strata prepara il tokenizer e l'ordine degli esperti")
    r = subprocess.run([str(python or PYTHON), "-B", "-X", "utf8", str(HERE / "strata_fit.py"), str(CONTROL), "prepare", str(folder / "tokenizer-hf"), str(folder)], env=env(), capture_output=True, timeout=300, creationflags=NO_WINDOW)
    if r.returncode or any(not (folder / "tokenizer" / n).is_file() or not (folder / "tokenizer" / n).stat().st_size for n in ("vocab.json", "merges.txt", "chat_template.jinja")) or not (folder / EXPERTS).is_file():
        last = (r.stderr.decode("utf-8", "replace").strip().splitlines() or [f"codice {r.returncode}"])[-1][:200]
        raise ValueError(f"Strata non ha preparato i file del modello: {last}")
    path = lambda k: near[k].get("path") or folder / near[k]["name"]
    Path(OWN).mkdir(parents=True, exist_ok=True)
    j = _written(model, folder, path("table"), path("vision") if "vision" in near else None)
    if any(x["model_name"] == j["model_name"] and (x.get("launcher") or {}).get("repo") != model["repo"] for _, x in _known()):
        j["model_name"] = f"{_sub(model)}-{j['model_name']}".lower()
    j["launcher"]["put"] = [*(str(folder / n["name"]) for n in near.values() if n.get("path") and _path_key(n["path"]) == _path_key(folder / n["name"])), *(str(folder / f["dir"] / f["name"]) for _, files in groups for f in files), str(folder / EXPERTS)] + [str(p) for p in sorted((folder / "tokenizer").iterdir())]
    to = Path(OWN) / f"strata-{_sub(model)}--{model['version']}.json"
    to.with_suffix(".tmp").write_text(json.dumps(j, ensure_ascii=False, indent=1), encoding="utf-8")
    to.with_suffix(".tmp").replace(to)
    plan.unlink(missing_ok=True)


def download(job, model, base=None, argv=_argv):
    """Scarica e installa Strata, con il nome che il modello ha nel suo catalogo."""
    if model.get("recipe") and not lacks(HOME):
        return _install_told(job, model, base or base_for(model))
    if not model.get("pick") and not model.get("recipe"):
        raise ValueError("Strata non ha questo modello nel suo catalogo")
    if problem := lacks(HOME):
        raise ValueError(f"per scaricare e avviare un modello serve Strata: {problem}")
    args, base = ["install", "--family", model["pick"]["family"], "--model", model["pick"]["model"]], Path(base or base_for(model))
    if _path_key(base) != _path_key(MODELS_DIR):
        args += ["--models-dir", str(base)]
    install(job, argv(*args, "--yes", "--no-start", "--output", "jsonl"))


def _path_key(p):
    return os.path.normcase(os.path.abspath(p))


# i drafter e i lettori di immagini che il launcher mette accanto a un modello, anche scaricati a meta' (allora hanno il nome pubblicato)
BESIDE = re.compile(r"(Qwen4-35B-A3B-MTP|NemoChonk-Nano-95B-A7B-(?:DMTP5|Vision)|Ling-3\.2-Air-MTP)\.strata(\.part)?|(dflash-Muse-Glimmer-1\.5-30B-Q4_K|mmproj-Muse-Glimmer-1\.5-30B-Q8_0|mmproj-DeepSeek-V4\.1-Flash-1214-Q8_0|dspark-DeepSeek-V4\.1-Flash-1214-MXFP4)\.gguf(\.part)?|Qwen4-35B-A3B-Loop\.safetensors(\.part)?|Inkling-2-Mini-DFlash2[\w-]*\.\w+\.part|dflash2\.safetensors|(Qwen4-35B-A3B-MTP|NemoChonk-Nano-95B-A7B-DMTP5|Inkling-2-Mini-DFlash2)[\w-]*\.(strata|safetensors)\.\w{8}\.part")


def _used_by_others(model, install_dir):
    own = lambda p, j: _path_key(p) == _path_key(model["path"]) if model["path"] else bool(model.get("profile")) and j["model_name"] == model["version"]  # senza path il profilo c'e' ma manca un peso
    return {_path_key(a) for p, j in _known(install_dir) if not own(p, j) for a in [*map(str, j["args"]), j.get("custom_source"), *([j["vision"].get("mmproj")] if isinstance(j.get("vision"), dict) else [])] if _is_path(a)}


def _needed(path, others):
    """Un altro profilo nomina questo file, o la cartella in cui sta (quella del pacchetto e del tokenizer)."""
    return _path_key(path) in others or _path_key(Path(path).parent) in others


def _built(model, others):
    """Cio' che Strata ha preparato solo per questo profilo, in cartelle con il suo nome: lo rifa' reinstallando."""
    flags, out = _flags(model["profile"]["args"]), []
    for d in (flags.get("pack"), _is_path(flags.get("native")) and str(Path(flags["native"]).parent)):
        if _is_path(d) and Path(d).name.lower() == (model.get("version") or "").lower() and not any(Path(o).is_relative_to(_path_key(d)) for o in others):
            out += [f for f in Path(d).rglob("*") if f.is_file()]
    x, weights = (model.get("extras") or {}).get("drafting", {}), _weights(flags)
    if x.get("make") and weights and _path_key(weights[0]) not in others:  # il drafter di questa versione, preparato dal launcher
        out += [f for f in weights[0].with_name(f"drafter-{x['make'][0]}").rglob("*") if f.is_file()]
    return out


def removable(model, install_dir=None):
    """I pesi che usa solo questo profilo, con l'originale se l'ha scaricato il launcher. Il profilo resta: e' di Strata."""
    others, source, note = _used_by_others(model, install_dir), model["profile"].get("custom_source"), ""
    if told := model["profile"].get("launcher"):  # file e profilo li ha messi il launcher: va via tutto
        mine = [p for p in map(Path, told.get("put") or []) if p.is_file()]
        kept = [p.name for p in mine if _needed(p, others)]
        return [*(p for p in mine if not _needed(p, others)), Path(model["path"])], f"Resta {', '.join(kept)}, che serve anche ad altri modelli. " if kept else ""
    weights = _parts(model["profile"])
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
    if model.get("recipe"):
        if model.get("path") or not OWN:
            return []
        try:
            more = json.loads(_plan(model).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            more = []
        others = _used_by_others(model, install_dir)
        groups = [(d, [f for f in [*model["recipe"]["files"], *model["recipe"]["tokenizer"]["files"], *more] if f["dir"] == d and f["sha256"]]) for d in ("", "pack", "tokenizer-hf")]
        return [p for b in _bases() for d, files in groups for p in hub.leftovers(Path(b) / _sub(model) / d, files) if not _needed(p, others)]
    old = {Path(b) / _sub(model): hub.leftovers(Path(b) / _sub(model), model.get("files")) for b in _bases()}  # dove scaricava il launcher prima del catalogo
    new = [_pieces(model, b) for b in _bases()]
    parts = [p for p in _parts(model["profile"]) if p.is_file()] if model.get("profile") and not model["path"] else []  # un modello a cui manca una parte
    if [str(p) for p in parts] == [str(Path(str(_flags((model.get("profile") or {}).get("args")).get("ple-gguf"))))]:  # la tabella da sola puo' essere di un altro modello
        parts = []
    if not any(new) and not any(old.values()) and not parts:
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
    return [p for p in dict.fromkeys([*found, *parts]) if _path_key(p) not in others]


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
