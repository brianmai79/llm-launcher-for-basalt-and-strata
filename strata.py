"""Strata: modelli installati e scaricabili, memoria calcolata dalle sue funzioni, parametri del profilo. I profili si leggono soltanto."""
import functools
import hashlib
import http.client
import json
import os
import re
import subprocess
import tempfile
import threading
import time
import winreg
from pathlib import Path

import bench
import files as hub
import gguf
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
    return [CONTROL / "VERSION", LOCAL / "Strata/components/control/active.json", *_engine_dirs(), *(p for p, _ in found), *(w for _, j in found for w in _weights(_flags(j["args"])))]


def _numbers(v):
    return [int(x) for x in re.findall(r"\d+", v.split("-")[0])]


def _newest(d):
    return max([x.name for x in d.iterdir() if x.is_dir()] if d.is_dir() else [], key=_numbers, default="").split("-")[0] or None


def engine_versions():
    return sorted(filter(None, map(_newest, _engine_dirs())), key=_numbers)


def snapshot(models, folder):
    return {"": {"versione": version(), **{"motore" if d.parent.name == "components" else f"motore {d.parent.name}": _newest(d) for d in _engine_dirs()}},
            ", profili": {j["model_name"]: hashlib.sha256(json.dumps(j["args"]).encode()).hexdigest() for _, j in _profiles(INSTALL_DIR)},
            ", sul PC": {m["version"]: m["local_bytes"] for m in models if m["path"]}}


def family_of(name):
    n = norm(name)
    return next((f for key, f in FAMILY if key in n), None)


def _family(row):
    """Dal nome del file, poi da quello del repository, poi dal modello di partenza."""
    return family_of(row["version"]) or family_of(row["repo"]) or family_of(row.get("base"))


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
            return f"{shown} {rest.capitalize() if raw == 'nemochonk' else rest.upper()}"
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


def list_models(hw, remote, install_dir=None, fits=None):
    calc = fits or globals()["fits"]
    remote = [r for r in remote if r["engine"] == "strata"]
    # Strata installa sempre la revisione piu' recente dei suoi modelli: le altre non si possono scegliere
    base = {id(r): re.sub(r"v\d+(?=-|$)", "", r["version"]).strip("-") for r in remote if r["author"] == OFFICIAL and not r.get("unknown")}
    newest = {}
    for r in remote:
        if id(r) in base and len(r["version"]) >= len(newest.get(base[id(r)], "")):
            newest[base[id(r)]] = r["version"]
    remote = [r for r in remote if id(r) not in base or newest[base[id(r)]] == r["version"]]
    out, ask = [], []
    for path, j in _profiles(install_dir or INSTALL_DIR):
        f = _flags(j["args"])
        files = _weights(f)
        gone = [p.name for p in files if not p.is_file()]
        size = sum(p.stat().st_size for p in files if p.is_file())
        gib = None if gone else round(size / GIB, 1) or None
        # lo stesso file pubblicato da un profilo seguito: una riga sola, con autore e repository
        names = {p.name for p in files[:1]} | {Path(str(j.get("custom_source") or "")).name}
        r = next((r for r in remote if Path(r["files"][0]["path"]).name in names), None)
        if r:
            remote.remove(r)
        name = j["model_name"]
        m = {"id": f"installato/{name}", "engine": "strata", "group": r["repo"] if r else f"installato/{name}", "name": j.get("display_name") or _pretty(name),
             "version": name, "author": r["author"] if r else "installato", "repo": r["repo"] if r else None, "gib": gib or (r and r["gib"]),
             "path": None if gone else str(path), "note": f"Strata ha il profilo, ma sul disco non c'è più {', '.join(gone)}." if gone else "",
             "is_new": False, "updated": r and r["updated"], "needs_update": False, "fit": _saved_plan(j), "files": r["files"] if r else [], "local_bytes": size,
             "profile": {k: j.get(k) for k in ("args", "user_args", "effort", "drafting", "mtp", "qwen4_mtp_mode", "model_name", "ui_context_chosen", "sampling", "custom_source")} | {"vision": bool(j.get("vision"))}}
        out.append(m)
        if not m["fit"]:
            ctx = f.get("max-context") or f.get("ctx")
            size = next((p.stat().st_size for p in files[:1] if p.is_file()), (r["files"][0]["bytes"] if r else 0))
            ask.append({"id": m["id"], "name": name, "family": family_of(name) or family_of(j.get("base_family")), "bytes": size, "strata": bool(files) and files[0].suffix == ".strata",
                        "ctx": int(ctx) if str(ctx).isdigit() else None, "kv": f.get("kv") if isinstance(f.get("kv"), str) else None})
    for r in remote:
        m = {"id": f"{r['repo']}/{r['version']}", "engine": "strata", "group": r["repo"], "name": re.sub(r"(-Preview)?-(Strata|GGUF)$", "", r["repo"].split("/")[1]), "version": r["version"], "author": r["author"],
             "repo": r["repo"], "gib": r["gib"], "path": None, "note": "", "is_new": r["is_new"], "updated": r["updated"], "needs_update": False, "fit": None, "profile": None, "files": r["files"], "base": r.get("base")}
        out.append(m)
        family = _family(r)
        # nei GGUF di Qwen4 la seconda parte e' la tabella n-gram, che il calcolo conta a parte
        parts = [f["bytes"] for f in r["files"]]
        size, ple = (parts[0], sum(parts[1:])) if family == "qwen4" else (sum(parts), 0)
        ask.append({"id": m["id"], "name": r["version"], "family": family, "bytes": size, "ple": ple,
                    "strata": r["files"][0]["path"].endswith(".strata"), "ctx": 131072, "kv": None})
    answers = calc(hw, ask)
    for m in out:
        m["fit"] = m["fit"] or answers[m["id"]]
        m["kv_options"], repo = m["fit"].pop("kv_options", []), m["fit"].pop("repo", None)
        m["auto_drafter"], m["contexts"] = m["fit"].pop("auto_drafter", None), m["fit"].pop("contexts", {})
        if repo and not m["repo"]:  # installato da Strata: lei sa da dove l'ha preso
            m["repo"], m["author"] = repo, repo.split("/")[0]
    return out


# ---------- parametri ----------

def _drafting(j):
    """Il drafter scelto nel profilo. In quelli Qwen4 Strata scrive sempre drafting=off e lo spento vero e' mtp=false (qwen4MtpChoice nella sua app)."""
    said = j.get("drafting")
    if family_of(j.get("model_name")) != "qwen4":
        return said
    if j.get("mtp") is False:
        return "off"
    return said if said in ("dflash2", "mtp") else "mtp" if j.get("mtp") or j.get("qwen4_mtp_mode") == "on" else "auto"


def params(model, saved):
    """Le voci del profilo, percorsi e chiavi segrete esclusi. Quelle in user_args (o il contesto scelto nell'app) sono modifiche tue: il default lo decide Strata."""
    p = model.get("profile")
    if not p:
        return []
    flags, mine = _flags(p["args"]), _flags(p.get("user_args"))
    vision = "on" if flags.pop("vision", None) else "off"
    rows = {k: v for k, v in flags.items() if isinstance(v, str) and not _is_path(v) and not SECRET.search(k)}
    rows = {**rows, "vision": vision, **{k: v for k, v in (("effort", p.get("effort")), ("drafting", _drafting(p))) if v}}
    out = []
    for key, value in rows.items():
        changed = key in mine or (key in ("max-context", "ctx") and p.get("ui_context_chosen"))
        default = BY_STRATA if changed else value
        out.append({"key": key, "type": "list" if key in OPTIONS or key == "kv" else "num",
                    "options": model.get("kv_options") or [] if key == "kv" else OPTIONS.get(key, []),
                    "default": default, "default_source": "profilo Strata", "recommended": value if changed else None,
                    "why": "Scelto da te in Strata." if changed else "", "value": default if saved.get(key) == "default" else saved.get(key) or value, "help": HELP.get(key, "Voce del profilo Strata.")})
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
            if value == (_drafting(j) if key == "drafting" else j.get(key)):
                continue
            j[key] = value
            if key == "drafting" and family_of(j.get("model_name")) == "qwen4":
                for k, v in (("mtp", {"off": False, "mtp": True}.get(value)), ("qwen4_mtp_mode", "on" if value == "mtp" else None)):
                    j.pop(k, None) if v is None else j.update({k: v})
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
    now, auto = next((r["value"] for r in rows if r["key"] == "drafting"), None), model.get("auto_drafter")
    known = (family_of(model["version"]) or "") == "qwen4" and now
    now = auto if now in ("auto", BY_STRATA) else now
    p = model.get("profile") or {}
    loop = known and _flags(p.get("args") or []).get("loop-adapter")  # con Loop Strata tiene spento il drafter, qualunque sia la scelta
    if loop:
        now = auto = "off"
    # un drafter che non e' sul disco non si puo' provare
    gib = {int(k): v for k, v in (model.get("contexts") or {}).items()}
    return {"drafters": [bench.drafter(d, auto, now) for d in (("off",) if loop or known and Path(model.get("path") or "").is_file() and not drafted(model) else ("mtp", "dflash2", "off") if known else ("profilo",))],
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
    """Strata puo' accenderne un altro se quello chiesto non parte: la misura avrebbe il nome sbagliato."""
    used = engine.get("drafting")
    if asked != "profilo" and used and used != asked:
        raise ValueError(f"Strata ha usato {bench.DRAFTERS.get(used, [used])[0]} al posto di {bench.DRAFTERS[asked][0]}. {engine.get('drafting_note') or ''}".strip())


def check_running(job, want, key=""):
    engine = (runner.get(PORT, "/metrics", 10, key) or {}).get("engine") or {}
    if not engine.get("drafting"):
        job.log("Strata non dice quale drafter sta usando: non posso controllarlo.")
    check_drafter(want["drafter"], engine)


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
    newest = LOCAL / "Strata/components/control" / (_control()[0] or "-")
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


def base_for(model):
    """Un download interrotto riprende dov'era."""
    return hub.started(_bases(), _sub(model), model.get("files"))


def folder_for(model, base=None):
    return Path(base or base_for(model)) / _sub(model)


def _converted(model):
    """Il GGUF che Strata trasforma, se e' di un altro autore."""
    f = (model.get("files") or [{"path": ""}])[0]
    return f if model["author"] != OFFICIAL and f["path"].endswith(".gguf") else None


def _data_dir():
    """Dove Strata tiene cio' che prepara: la cartella scelta nella sua app, altrimenti la sua."""
    try:
        return Path(json.loads((LOCAL / "Strata/app-settings.json").read_text(encoding="utf-8-sig")).get("data_dir") or LOCAL)
    except (OSError, ValueError, AttributeError, TypeError):
        return LOCAL


def copies(model):
    """Dei GGUF di altri autori Strata prepara una copia della prima parte, sempre nella sua cartella: [(byte, dove)]."""
    f = _converted(model)
    return [(f["bytes"] + round(1.8 * GIB), _data_dir())] if f else []


# ---------- formato, controllato prima di scaricare ----------

WAITING = "0.1.90"  # l'ultima versione provata che rifiuta gli esperti con una dimensione in piu'


def _control():
    """(versione, programma che converte i GGUF) del Control in uso."""
    home = LOCAL / "Strata/components/control"
    try:
        v = json.loads((home / "active.json").read_text(encoding="utf-8"))["folder"]
        return v, (home / v / "tools/iq_pack.py").read_text(encoding="utf-8")
    except (OSError, ValueError, KeyError):
        return "", ""


def idle():
    """L'app di Strata tiene la porta anche senza un modello: solo lei risponde qui, e dice se ne ha uno."""
    got = runner.get(PORT, "/api/health") or {}
    engine, backend = got.get("engine"), got.get("backend")
    return isinstance(engine, dict) and engine.get("running") is False and isinstance(backend, dict) and backend.get("kind") == "unavailable"


def tables():
    """I file che la Strata installata conosce, letti come testo dal Control in uso. Vuoto se non si trovano."""
    folder = LOCAL / "Strata/components/control" / (_control()[0] or "-")
    try:
        return _tables(folder if folder.is_dir() else CONTROL)
    except OSError:  # Strata non c'e', o si sta aggiornando
        return set()


@functools.lru_cache(1)  # ogni versione sta in una cartella sua: non cambia sotto
def _tables(folder):
    out = set()
    for p in [folder / "setup.py", *folder.glob("strata_control/*.py"), *folder.glob("data/*.json")]:
        if support.is_table(p.relative_to(folder).as_posix()):
            out |= support.tokens(p.read_text(encoding="utf-8", errors="ignore"))
    return out


def verdict(facts, version, refuses=True):
    """refuses = questa Strata rifiuta ancora gli strati con gate e up diversi."""
    if not facts:
        return {"v": "?", "why": "Il formato non si legge a distanza: lo dirà Strata dopo il download."}
    split = f"In {facts['split']} strati su {facts['layers']} gate e up degli esperti hanno formati diversi"
    if facts["split"]:
        return {"v": "no", "why": f"{split}: Strata non li carica."} if refuses else {"v": "?", "why": f"{split}: fino alla {WAITING} Strata non li caricava, con la tua non è provato."}
    if facts["extra_dim"]:
        extra = "Gli esperti hanno una dimensione in più"
        return {"v": "attesa", "why": f"{extra}: Strata {WAITING} non la accetta. Una correzione è proposta ma non ancora uscita."} if version == WAITING else \
            {"v": "?", "why": f"{extra}: Strata {WAITING} non la accettava, con la tua non è provato."}
    return {"v": "ok", "why": "Strata accetta il formato di questo file."}


def check(model, folder, read=hub.head):
    """Il verdetto sul formato, None se non serve. L'intestazione si scarica una volta per file; il verdetto segue la versione di Strata."""
    f = _converted(model)
    if not f or _family(model) != "qwen4":  # solo di questi si conoscono le regole
        return None
    store = Path(folder) / "formati.json"
    try:
        known = json.loads(store.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        known = {}
    if f["sha256"] not in known:
        try:
            got = gguf.facts(read(model["repo"], f["path"]))
        except (OSError, http.client.HTTPException) as e:
            return {"v": "?", "why": f"Formato non controllato: {e}"}
        if got:
            known[f["sha256"]] = got
            store.write_text(json.dumps(known), encoding="utf-8")
    version, packer = _control()
    return verdict(known.get(f["sha256"]), version, not packer or "gate and up differ in type" in packer)


def match(model):
    """Con che nome Strata installa questo file: {family, model} tra i suoi, il piu' vicino se e' di un altro autore. None se non lo carica."""
    f = model["files"][0]
    ask = json.dumps({"match": {"name": model["version"], "repo": model["repo"], "strata": f["path"].endswith(".strata"), "bytes": f["bytes"],
                                "family": _family(model)}}).encode()
    try:
        r = subprocess.run([str(PYTHON), "-B", "-X", "utf8", str(HERE / "strata_fit.py"), str(CONTROL)], input=ask, capture_output=True, timeout=60, creationflags=NO_WINDOW)
        return json.loads(r.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


def _ask_drafter(model, hw):
    """Che drafter Strata usa con questo file su questa scheda, e da dove lo prende."""
    f = model["files"][0]
    ask = json.dumps({"drafter": {"name": model["version"], "repo": model["repo"], "strata": f["path"].endswith(".strata"), "bytes": f["bytes"], "family": _family(model),
                                  "gpu": hw.get("gpu"), "vram": hw.get("vram_gib")}}).encode()
    try:
        r = subprocess.run([str(PYTHON), "-B", "-X", "utf8", str(HERE / "strata_fit.py"), str(CONTROL)], input=ask, capture_output=True, timeout=60, creationflags=NO_WINDOW)
        return json.loads(r.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return {"how": "?"}


def drafter(model, hw, base=None):
    """Il drafter di questo modello; se il suo file e' gia' sul PC non pesa."""
    d, base = _ask_drafter(model, hw), Path(base or base_for(model))
    here = d.get("file") and (folder_for(model, base) if model["author"] != OFFICIAL else base / d["family"]) / d["file"]
    return {**d, "bytes": 0} if here and here.is_file() else d


def drafted(model):
    """Il profilo installato ha il suo drafter sul disco?"""
    try:
        j = json.loads(Path(model["path"]).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return False
    if family_of(j.get("model_name")) == "hy4":  # dentro il modello
        return True
    flags = _flags(j["args"])
    named = [v for k, v in [*j.items(), *flags.items()] if re.search("mtp|dflash|dspark", k) and _is_path(v)]
    return any(Path(p).exists() for p in [*named, *(w.with_name("dflash2.safetensors") for w in _weights(flags))])


def _put_beside(job, d, folder):
    """Il drafter di un file di un altro autore Strata non lo scarica: lo usa se lo trova accanto, col suo nome."""
    if (folder / d["file"]).is_file():
        return
    try:
        got = hub.get(job, d["repo"], [{k: d[k] for k in ("path", "bytes", "sha256")}], folder)
        if got:
            got[0].replace(folder / d["file"])
    except (OSError, ValueError) as e:
        job.log(f"Drafter non scaricato: {e}")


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


def download(job, model, base=None, argv=_argv, match=match):
    """I modelli di Strata li installa Strata; quelli di altri autori si scaricano qui e poi si registrano, senza toccare quelli ufficiali."""
    job.update(None, "Chiedo a Strata come installarlo")
    known = match(model)
    if not known:
        raise ValueError("Strata non sa caricare questo modello")
    args, base = ["install", "--family", known["family"], "--model", known["model"]], Path(base or base_for(model))
    if model["author"] == OFFICIAL and _path_key(base) != _path_key(MODELS_DIR):
        args += ["--models-dir", str(base)]
    if model["author"] != OFFICIAL:
        paths = hub.get(job, model["repo"], model["files"], folder_for(model, base), copies(model))
        if not paths:
            return
        draft = model.get("drafter") or {}
        if draft.get("how") == "down":
            _put_beside(job, draft, paths[0].parent)
            if job.cancelled:
                return
        args += ["--gguf-dir", str(paths[0]), "--custom-label", model["version"], *(["--mtp", "on"] if draft.get("how") == "make" else [])]  # con i pesi gia' sul disco Strata lo rimanda, se non lo si nomina
        if _converted(model) and known["family"] == "qwen4-35b-a3b":  # solo qui Strata cerca i pezzi con il nome ufficiale, se non glieli si indica
            args += ["--gguf-file", f"shard1={paths[0]}"]
            eyes = MODELS_DIR / known["family"] / "mmproj-BF16.gguf"
            if eyes.is_file():
                args += ["--gguf-file", f"mmproj={eyes}"]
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
    others, out = _used_by_others(model, install_dir), []
    for folder in (folder_for(model, b) for b in _bases()):
        mine = hub.leftovers(folder, model.get("files"))
        if mine and "--" in folder.name and not any(Path(o).parent == Path(_path_key(folder)) for o in others):  # nessun modello installato usa il drafter li' accanto
            mine += [p for p in folder.iterdir() if BESIDE.fullmatch(p.name) and p not in mine]
        out += [p for p in mine if _path_key(p) not in others]
    return out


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
