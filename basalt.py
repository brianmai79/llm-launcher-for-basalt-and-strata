"""Basalt: modelli, dove stanno in memoria e parametri con i default dichiarati dalla versione installata."""
import functools
import http.client
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import tomllib
import urllib.request
import zipfile
from pathlib import Path

import bench
import files
import history
import novita
import release
import runner
from hw import NO_WINDOW

HERE = Path(__file__).resolve().parent
ROOT = USUAL = Path("D:/Basalt")  # se non si trova altrove e non si sceglie nella pagina
DEPTH = 3  # shortcut: si cerca nei primi livelli dei dischi, piu' in fondo la cartella si indica a mano
MODELS_DIR = ROOT / "models"
FOLDERS = []  # scelte nella pagina: la prima e' per i prossimi download, tutte si leggono
MODELS_URL = "https://raw.githubusercontent.com/jesdga95/basalt/main/docs/models/models.json"
REPO = "jesdga95/basalt"
RELEASE_URL = f"https://api.github.com/repos/{REPO}/releases/latest"
DOCS_URL = f"https://raw.githubusercontent.com/{REPO}/v{{}}/docs/configuration/index.md"
GIB = 1024 ** 3
PORT = 8080
DATA = json.loads((HERE / "basalt_data.json").read_text(encoding="utf-8"))
BY_MODEL = "deciso dal modello"
BY_BASALT = "deciso da Basalt"


def norm(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def num(x):
    return f"{x:.1f}".replace(".", ",")


def move(folder):
    """Da adesso Basalt sta qui: programma, versione e modelli."""
    global ROOT, MODELS_DIR
    ROOT = Path(folder)
    MODELS_DIR = ROOT / "models"


def _version(folder):
    """version.txt lo scrive l'aggiornamento del launcher; con gli archivi estratti a mano vale la cartella piu' nuova tra quelle pronte (uv sync crea .venv)."""
    try:
        return (Path(folder) / "version.txt").read_text(encoding="utf-8-sig").split()[0]
    except (OSError, IndexError, UnicodeDecodeError):
        found = [p.parent.parent for p in Path(folder).glob("basalt-v[0-9]*-windows-x64/bin/basalt.exe")]
        best = max(found, key=lambda d: ((d / ".venv").is_dir(), [int(n) for n in re.findall(r"\d+", d.name)]), default=None)
        return best and best.name[8:-12]


def lacks(folder):
    """Perche' questa cartella non e' quella di Basalt, None se lo e'."""
    v = _version(folder)
    if not re.fullmatch(r"\d[\w.-]*", v or ""):
        if (Path(folder) / "bin/basalt.exe").is_file():
            return f"la cartella {folder} è stata rinominata: ridalle il nome dell'archivio, basalt-v…-windows-x64"
        return f"in {folder} non c'è Basalt: manca {'version.txt' if v else 'basalt-v…-windows-x64'}"
    exe = f"basalt-v{v}-windows-x64\\bin\\basalt.exe"
    return None if (Path(folder) / exe).is_file() else f"in {folder} non c'è Basalt: manca {exe}"


def settle(folder):
    """Chi sceglie la cartella della versione, bin o basalt.exe intende quella che li contiene."""
    folder = Path(folder)
    chosen = next((p for p, inside in zip((folder, *folder.parents), ("", "bin", "bin/basalt.exe")) if re.fullmatch(r"basalt-v\d[\w.-]*-windows-x64", p.name) and p / inside == folder), None)
    if not chosen or lacks(chosen.parent):
        return folder
    if (v := _version(chosen.parent)) != chosen.name[8:-12]:
        raise ValueError(f"in {chosen.parent} è in uso Basalt {v}: per usare la {chosen.name[8:-12]} spostala in una cartella a parte")
    return chosen.parent


def search(disks):
    """Dove e' stato estratto Basalt, None se non si trova: prima la cartella solita, poi la copia gia' preparata e la piu' nuova."""
    if not lacks(USUAL):
        return USUAL
    level, found = [Path.home(), *(Path(f"{d}\\") for d, x in disks.items() if not x.get("removable"))], set()
    for _ in range(DEPTH + 1):
        below = []
        for folder in level:
            try:
                with os.scandir(folder) as entries:
                    names = [e.name for e in entries if e.name[0] not in ".$" and e.is_dir(follow_symlinks=False)]
            except OSError:  # cartelle di sistema
                continue
            if any(n.startswith("basalt-v") for n in names) and not lacks(folder):
                found.add(folder)
            below += [folder / n for n in names if n.lower() not in ("windows", "node_modules")]
        level = below
    return max(found, key=lambda f: ((f / f"basalt-v{_version(f)}-windows-x64/.venv").is_dir(), [int(n) for n in re.findall(r"\d+", _version(f))]), default=None)


def home():
    return {"path": str(ROOT), "problem": lacks(ROOT)}


def version():
    return _version(ROOT)


def _docs():
    return ROOT / f"basalt-v{version()}-windows-x64" / "docs"


def read_docs():
    try:
        return (_docs() / "configuration" / "index.md").read_text(encoding="utf-8")
    except OSError:
        return ""


@functools.lru_cache(2)
def _toml(path, stamp):
    return tomllib.loads(path.read_text(encoding="utf-8"))


def read_flags():
    """Tutte le opzioni che la versione installata dichiara; vuoto con le versioni che non ne hanno l'elenco."""
    p = _docs().parent / "data" / "flags.toml"
    try:
        return _toml(p, p.stat().st_mtime_ns)
    except (OSError, ValueError):
        return {}


def read_index():
    try:
        return (_docs() / "models" / "index.md").read_text(encoding="utf-8")
    except OSError:
        return ""


def installed_models():
    """I modelli che la versione installata sa caricare."""
    try:
        return json.loads((_docs() / "models" / "models.json").read_text(encoding="utf-8"))["models"]
    except (OSError, ValueError, KeyError):
        return []


def catalog(folder):
    """L'elenco dei modelli del repository Basalt all'ultimo controllo: puo' averne di piu' della versione installata."""
    try:
        return json.loads((Path(folder) / "basalt-models.json").read_text(encoding="utf-8"))["models"]
    except (OSError, ValueError, KeyError):
        return []


def declared(folder):
    """I repository dei pacchetti ufficiali, anche quando stanno sul profilo di un altro autore."""
    found = (re.fullmatch(r"https://huggingface\.co/([\w.-]+/[\w.-]+)", k.get("pack") or "") for k in [*installed_models(), *catalog(folder)])
    return sorted({m[1] for m in found if m})


def _get(url):
    with urllib.request.urlopen(url, timeout=20) as r:
        return r.read()


def check_update(fetch=_get):
    rel = json.loads(fetch(RELEASE_URL))
    return {"latest": rel["tag_name"].removeprefix("v")}


def _table(docs):
    return {k: (where, values, text) for k, where, values, text in re.findall(r"^\| `([\w-]+)` \| ([^|\n]*) \| ([^|\n]*) \| [^|\n]* \| ?([^|\n]*)", docs, re.M)}


def compare_docs(old, new):
    """I parametri e i valori che la versione nuova aggiunge e il launcher non ha, e quelli che usa e che spariscono. Quelli del server non riguardano un modello."""
    was, now, known = _table(old), _table(new), {p["K"] for p in DATA["params"]}
    if not was or not now:
        return [], []
    found = [{"name": k, "families": novita.families(text), "text": text.strip()[:300]} for k, (where, _, text) in now.items() if k not in was and k not in known and "entry" in where]
    for k in now.keys() & was.keys() & known - {"kv"}:  # i formati della cache si rileggono da soli dalla documentazione
        for v, names in re.findall(r"`([\w-]+)`(?: \(([^)]*)\))?", now[k][1]):
            if f"`{v}`" not in was[k][1]:
                found.append({"name": f"{k} {v}", "families": novita.families(names), "text": ""})
    return found, sorted(known & was.keys() - now.keys())


def news(update, installed, fetch=None, docs=None):
    fetch = fetch or release._get
    after = lambda v, _: release.order(installed) < release.order(v) <= release.order(update["latest"])
    found = novita.releases(REPO, after, fetch)
    try:
        table = fetch(DOCS_URL.format(update["latest"])).decode("utf-8", "replace")
    except (OSError, http.client.HTTPException):
        table = ""  # le note valgono anche senza il confronto dei parametri
    params, gone = compare_docs(read_docs() if docs is None else docs, table)
    return {"releases": found, "params": params, "gone": gone}


# ---------- cio' che puo' cambiare ----------

def _bases():
    return list(dict.fromkeys([*FOLDERS, MODELS_DIR]))


def watched():
    return [ROOT / "version.txt", _docs() / "configuration" / "index.md", _docs() / "models" / "models.json", _docs() / "models" / "index.md", _docs().parent / "data" / "flags.toml", *(p for d in _bases() for p in sorted(d.glob("*.basalt")))]


def snapshot(models, folder):
    cells = dict(re.findall(r"^\| `([\w-]+)` \|(?:[^|\n]*\|){2} ([^|\n]*) \|", read_docs(), re.M))
    return {"": {"versione": version()}, ", default": cells, ", catalogo": {k["id"]: "" for k in catalog(folder) or installed_models()},
            ", sul PC": {m["version"]: m["local_bytes"] for m in models if m["path"]}}


def fetch_catalog(folder, fetch=_get):
    models = [m for m in json.loads(fetch(MODELS_URL))["models"] if m["id"]]
    (Path(folder) / "basalt-models.json").write_text(json.dumps({"models": models}), encoding="utf-8")


# ---------- memoria ----------

def definition(model_id, known):
    if model_id in DATA["models"]:
        return DATA["models"][model_id]
    i = next((k for k in known if k["id"] == model_id), None)
    if not i:
        return None
    # modello che la tabella non conosce: stima prudente dai campi di models.json
    return {"Fit": "gpu" if i.get("type") == "dense" or not i.get("expertsInRam") else "ram", "Gib": 0, "Kv": "", "Eff": "", "Spec": "",
            "Vis": "off, dynamic" if "image" in (i.get("input") or []) else "", "Par": True, "Guess": True}


def fit(d, gib, hw, ssd=True):
    """Verdetto e ripartizione stimata: scheda, RAM, SSD a ogni token, tabella che resta sull'SSD per progetto."""
    out = {"v": "?", "vram": None, "ram": None, "ssd": None, "table": None, "missing": None, "why": "", "source": "stima"}
    if not d:
        return {**out, "why": "Modello sconosciuto: memoria non stimabile."}
    if d.get("NoPack"):
        return {**out, "v": "no", "why": d["NoPack"][0].upper() + d["NoPack"][1:] + "."}
    gib = gib or d["Gib"]
    vram, ram = hw.get("vram_gib"), hw.get("ram_gib")
    if not gib:
        return {**out, "why": "Dimensione del file sconosciuta."}
    if not vram or not ram:
        return {**out, "why": "Scheda NVIDIA o RAM non rilevate: memoria non stimabile."}
    new = " Stima per un modello nuovo." if d.get("Guess") else ""

    def say(v, why, on_card, in_ram=0, on_ssd=0, table=0, missing=None):
        parts = {"vram": on_card, "ram": in_ram, "ssd": on_ssd, "table": table}
        return {**out, "v": v, "why": why + new, "missing": missing, **{k: round(x, 1) for k, x in parts.items()}}

    if d["Fit"] == "gpu":
        # pesi + riserva (~1 GiB) + cache a 8K e grafi (~0,8 GiB); Windows tiene per se' ~0,6 GiB della scheda
        need, have = gib + 1.8, vram - 0.6
        if need <= have - 1:
            return say("ok", "Sta tutto sulla scheda.", gib)
        if need <= have:
            return say("limite", "Sta tutto sulla scheda, ma quasi senza margine: contesto corto.", gib)
        return say("no", f"Deve stare intero sulla scheda: servono {num(need)} GiB, liberi {num(have)} su {num(vram)}.", have, missing=max(0.1, round(need - have, 1)))
    table = min(d.get("SsdFree") or 0, gib)
    card = min(gib - table, vram - 3)  # ~3 GiB vanno a parte densa, cache e grafi
    if d["Fit"] == "ram":
        # shortcut: tetto della RAM page-locked misurato con 32 GB di RAM (31%); con altri driver o altra RAM va rimisurato
        spill, cap = gib - card, 0.31 * ram
        if spill < cap + 0.05:
            return say("ok", "Una parte degli esperti sta nella RAM." if spill else "Sta tutto sulla scheda.", card, spill)
        return say("no", f"{num(spill)} GiB di esperti andrebbero in RAM bloccata: Windows ne concede {num(cap)}.", card, cap, missing=round(spill - cap, 1))
    in_ram = min(gib - table - card, 0.45 * ram)  # 45% = tetto di Basalt su Windows
    on_ssd = gib - table - card - in_ram
    if on_ssd < 0.05:
        return say("ok", "Esperti tra scheda e RAM, niente letto dall'SSD a ogni token.", card, in_ram, 0, table)
    pct = round(100 * on_ssd / gib)
    if not ssd:
        return say("no", f"{num(on_ssd)} GiB andrebbero letti a ogni token da un disco che non è un SSD.", card, in_ram, on_ssd, table)
    if pct <= 65:
        return say("lento", f"{num(on_ssd)} GiB ({pct}%) letti dall'SSD a ogni token.", card, in_ram, on_ssd, table)
    return say("no", f"{num(on_ssd)} GiB ({pct}%) da leggere dall'SSD a ogni token: troppi.", card, in_ram, on_ssd, table)


# ---------- elenco ----------

def model_of(name, known):
    """L'id del modello contenuto nel nome del file: Swift-Qwen4-35B-A3B-NVFP4 -> Qwen4-35B-A3B."""
    n = norm(name)
    hits = [k["id"] for k in known if any(x and x in n for x in (norm(k["id"]), norm(k.get("name"))))]
    return max(hits, key=len, default=None)


def is_whole(path):
    """Un .basalt dichiara la sua dimensione totale al byte 16: dice se il file e' completo senza leggerlo tutto."""
    with open(path, "rb") as f:
        head = f.read(24)
    return head[:8] == b"BASALTMF" and int.from_bytes(head[16:24], "little") == Path(path).stat().st_size


def sections(path):
    """Le parti dentro un .basalt; vuoto se non si legge (altra versione, file a pezzi)."""
    try:
        with open(path, "rb") as f:
            return parts(f.read(65536))
    except OSError:
        return set()


def parts(head):
    """Le parti dichiarate dall'indice in testa a un .basalt."""
    if head[:8] != b"BASALTMF" or int.from_bytes(head[8:12], "little") != 2:
        return set()
    names = (head[64 + 128 * i:128 + 128 * i].split(b"\0")[0] for i in range(min(int.from_bytes(head[12:16], "little"), 511)))
    return {n.decode("utf-8", "replace").split("/")[0] for n in names if n}


def list_models(hw, remote, models_dir=None, known=None, remote_known=()):
    known = installed_models() if known is None else known
    installed_ids = {k["id"] for k in known}
    every = [*known, *(k for k in remote_known if k["id"] not in installed_ids)]
    local = {p.name: p for d in reversed([Path(models_dir)] if models_dir else _bases()) for p in d.glob("*.basalt")}
    out = []

    def add(version, author, repo, gib, model_id, path=None, note="", **more):
        k = next((k for k in every if k["id"] == model_id), {})
        # il repository ufficiale prende il nome del modello, quello di un altro autore il suo
        official = not repo or f"https://huggingface.co/{repo}" == k.get("pack")
        name = (k.get("name") if official else re.sub(r"-Basalt$", "", repo.split("/")[1])) or version or model_id
        out.append({"id": f"{repo or author}/{version or model_id}", "engine": "basalt", "group": f"{repo or author}/{model_id or version}",
                    "name": name, "version": version, "model_id": model_id, "author": author, "repo": repo,
                    "gib": gib or None, "path": path and str(path), "note": note, "is_new": False, "updated": None,
                    "needs_update": bool(model_id) and model_id not in installed_ids,
                    "fit": fit(definition(model_id, every), gib, hw), **more})

    for r in remote:
        if r["engine"] != "basalt":
            continue
        name, path, note, newer = Path(r["files"][0]["path"]).name, None, "", False
        if name in local:
            newer = local[name].stat().st_size != r["files"][0]["bytes"]
            if not newer or is_whole(local[name]):
                path = local[name]
                note = "L'autore ha pubblicato una nuova versione di questo file: la tua resta usabile." if newer else ""
            else:
                note = "Sul PC c'è un file con lo stesso nome, ma incompleto."
        add(r["version"], r["author"], r["repo"], r["gib"], model_of(r["version"], every) or model_of(r["repo"], every), path, note,
            is_new=r["is_new"], updated=r["updated"], files=r["files"], newer=bool(newer and path), local_bytes=path and path.stat().st_size)
    claimed = {Path(r["files"][0]["path"]).name for r in remote if r["engine"] == "basalt"}
    for name, p in sorted(local.items()):
        if name not in claimed:
            add(p.stem, "solo sul PC", None, round(p.stat().st_size / GIB, 1), model_of(p.stem, every), p, local_bytes=p.stat().st_size)
    covered = {m["model_id"] for m in out}
    for k in every:
        if k["id"] not in covered:
            pack = (k.get("pack") or "").removeprefix("https://huggingface.co/")
            add(None, pack.split("/")[0] or "nessun file", pack or None, DATA["models"].get(k["id"], {}).get("Gib"), k["id"])
    return out


# ---------- parametri ----------

def _doc_default(docs, key):
    """La cella "Default" della tabella ufficiale; None se la versione installata non la dichiara."""
    m = re.search(rf"^\| `{re.escape(key)}` \|(?:[^|\n]*\|){{2}} ([^|\n]*) \|", docs, re.M)
    return m and m.group(1).strip()


def _same(name, model_id):
    a, b = norm(name), norm(model_id)
    return bool(a) and (a in b or b in a)


def _column(index, model_id):
    """Cio' che la tabella dei modelli dice di questo: {riga: testo}."""
    rows = [[c.strip() for c in line.strip().strip("|").split("|")] for line in index[max(index.find("| |"), 0):].splitlines() if line.startswith("|")]
    head = rows[0] if rows else []
    i = next((i for same in (lambda n: norm(n) == norm(model_id), lambda n: _same(n, model_id)) for i, n in enumerate(head) if same(n)), None)
    return {r[0]: r[i] for r in rows if len(r) == len(head)} if i else {}


def _facts(flags, key):
    """Come Basalt dichiara un'opzione. Motore e server possono averla tutti e due: dove scriverla lo dice il server."""
    engine, server = (flags.get(place, {}).get(key, {}) for place in ("engine", "server"))
    flag = {**engine.get("flag", {}), **server.get("flag", {})}
    return {**flag, "place": "server" if server and "scope" not in flag else "entry", "doc": {**engine.get("doc", {}), **server.get("doc", {})}, "help": server.get("help") or engine.get("help")} if engine or server else {}


def _new_ones(flags):
    """Le opzioni che questa versione ha e il launcher non conosce ancora: si vedono con le parole dell'autore."""
    known = {p["K"] for p in DATA["params"]} | {k for v in DATA["left"].values() for k in v}
    for key in dict.fromkeys(k for place in ("engine", "server") for k in flags.get(place, {}) if k not in known):
        f = _facts(flags, key)
        if f.get("by_hand") or f.get("scope") == "command-line" or "CLI" in f["doc"].get("binary", ""):
            continue
        text = f["doc"].get("text") or f["help"] or ""
        text = text if isinstance(text, str) else " ".join(x.get("text", "") for x in text)
        yield {"K": key, "G": "Altri parametri", "Help": " ".join(text.replace("`", "").split())[:400], "Lang": "en"}


def _takes(p, d, model_id, arch, facts, flags):
    if (p.get("Only") and model_id not in p["Only"]) or (p.get("Need") and not d.get(p["Need"])):
        return False
    if not flags:
        return "T" in p
    if not facts:
        return False  # la versione installata non ce l'ha
    if facts.get("models") and p["K"] != "drafter":  # la chiave vale per chi ne ha piu' d'uno, la voce per tutti
        return arch in facts["models"] if arch else "T" in p
    return arch not in facts.get("except", [])


NUMBERS = {"int", "i64", "f64", "count", "float", "sampling", "budget", "running-count", "video-tokens"}


def _type(p, facts):
    if kind := p.get("T") or p.get("Kind"):
        return kind if kind in ("num", "list", "bool") else "text"
    if facts.get("action") in ("switch", "on-off") or not {"value", "type", "choices"} & facts.keys():
        return "bool"
    return "list" if facts.get("choices") else "num" if facts.get("type") in NUMBERS else "text"


def _plain(facts, options):
    """La cella "Default" dell'elenco ridotta a un valore; None se lo decide il modello."""
    cell = facts["doc"].get("default")
    if cell is None:
        return facts.get("default") if facts.get("default") in options else None
    word = cell.strip("` ").split(" ")[0].strip("`,;")
    word = {"none": "off", "true": "on"}.get(word, word)
    return word if word in ("on", "off", "auto", *options) or re.fullmatch(r"-?\d+([.]\d+)?", word) else None


def default_of(key, model_id, d, docs, column=None):
    if key == "spec" and (m := re.search(r"`--spec` default (\d+)", (column or {}).get("Drafting", ""))):
        return m[1]
    if key == "spec" and d and d["Spec"] == "auto":
        return BY_MODEL
    cell = _doc_default(docs, key)
    if cell is None:
        return None
    if key == "kv":  # "Flash-Next `fp16`, DeepSeek `fp8`, ..."
        listed = re.search(r"(\w+) \(default", (column or {}).get("`--kv`", ""))
        return next((v for name, v in re.findall(r"([^,`]+?) `(\w+)`", cell) if _same(name, model_id)), listed and listed[1])
    if key == "spec":  # "8 (MTP; 4 on Mistral 5 Nano), 6 (DeepSeek DSpark / Hy4 DFly2), ..., else 0"
        if d and d["Spec"] in ("", "0"):
            return "0"
        special = re.search(r"(\d+) on ([^);,]+)", cell)
        if special and _same(special.group(2), model_id):
            return special.group(1)
        for n, names in re.findall(r"(\d+) \(([^)]*)\)", cell):
            if any(_same(re.sub(r"\b(DSpark|DFly2|MTP)\b.*", "", x), model_id) for x in re.split(r"[,/;]", names)):
                return n
        return re.match(r"\d+", cell).group() if re.match(r"\d+", cell) else None
    if cell.startswith("unset"):
        return BY_MODEL
    return re.split(r"[ (]", cell.strip("`"))[0].strip("`")


def _kv_choices(model_id, docs):
    """I formati che la versione installata dichiara per il modello: "Mistral 5 Nano: `fp8`, `int8`; ..."."""
    m = re.search(r"^\| `kv` \|[^|\n]*\| ([^|\n]*) \|", docs, re.M)
    for part in (m.group(1).split(";") if m else []):
        names, _, values = part.partition(":")
        if any(_same(n, model_id) for n in re.split(r",| and ", names)):
            return re.findall(r"`(\w+)`", values)
    return []


def _drafter_name(model_id, column):
    m = re.search(r"DFly2(?:\.\d+)?|DFlash 2|DSpark|MTP|assistant|next-n", column.get("Drafting", ""))
    return m[0] if m else ONE_DRAFTER.get(model_id)


def params(model, saved, docs=None, known=None, flags=None, index=None):
    """Solo le righe che il modello accetta. Valore = salvato, altrimenti consigliato qui, altrimenti default.
    Il drafter si sceglie nella sua voce anche dove Basalt ne ha uno solo; spec, che lo spegne con 0, la segue."""
    here = docs is None
    docs, flags, index = read_docs() if here else docs, (read_flags() if here else {}) if flags is None else flags, (read_index() if here else "") if index is None else index
    known = installed_models() if known is None else known
    mid = model["model_id"]
    d = definition(mid, known)
    if not d:
        return []
    k = next((k for k in known if k["id"] == mid), {})
    d = {**d, "Moe": k.get("type") != "dense", "Video": "video" in (k.get("input") or [])}
    column = _column(index, mid)
    arch, only = column.get("Architecture id", "").strip("`"), _drafter_name(mid, column)
    rec = DATA["recommended"].get(mid, {})
    out, off = [], False
    for p in [*DATA["params"], *_new_ones(flags)]:
        key, facts = p["K"], _facts(flags, p["K"])
        if not _takes(p, d, mid, arch, facts, flags) or key == "drafter" and not (only or mid in p["Many"]):
            continue
        kind = _type(p, facts)
        options = [o.strip() for o in (d.get(p["OptFrom"]) if p.get("OptFrom") else p.get("OptBy", {}).get(mid) or p.get("Opt") or "").split(",") if o.strip()]
        options = ["off", "on"] if kind == "bool" else options or [str(o) for o in facts.get("choices", [])]
        default = default_of(key, mid, d, docs, column) if "T" in p else p.get("Base") or _plain(facts, options) or ("off" if kind == "bool" else BY_MODEL)
        value, why = rec.get(key, ["", ""])
        if value and DATA["tested"] != version():
            why = f"{why} Consiglio verificato con Basalt {DATA['tested']}, non con la tua {version() or 'versione'}."
        if key == "vision" and not value:
            value, why = "dynamic", DATA["why_vision"]
        if key == "kv":
            options = _kv_choices(mid, docs) or options
        if key == "max-context":
            options = [str(n) for n in bench.CONTEXTS if n <= (k.get("maxContext") or 262144)]
        free = mid in p["Free"] if isinstance(p.get("Free"), list) else p.get("Free")
        kept, more = saved.get(key), {}
        if key == "drafter":
            steps = default_of("spec", mid, d, docs, column)
            if mid not in p["Many"]:
                options, default, more = ["on", "off"], "off" if steps in ("0", "1") else "on", {"name": only}
            else:
                if model.get("path") and (inside := [o for o in options if o in sections(model["path"])]):
                    options, default = inside, default if default in inside else inside[0]  # senza la parte dmtp Basalt passa a dflash2 senza dirlo
                options = [*options, "off"]
            kept = kept if kept in (*options, "default") else "off" if saved.get("spec") in ("0", "1") else None
        if key == "spec" and any(r["key"] == "drafter" for r in out):
            kept = "0" if off else None if kept in ("0", "1") else kept
            value = value or ("5" if default == "0" and not off else "")  # GLM parte senza: acceso vuole una lunghezza
            more = {"blocked": "Il drafter è spento: accendilo nella voce Drafter."} if off else {}
        shown = default or "non dichiarato"
        row = {"key": key, "type": kind, "options": options, "default": shown, "profile": shown,
               "default_source": f"docs di Basalt {version() or ''}".strip(), "recommended": value or None, "why": why,
               "value": shown if kept == "default" else kept or value or shown, "help": p["Help"], "group": p.get("G", ""), "place": facts.get("place", "entry"), "kind": p.get("Kind", ""), **more,
               **{k: True for k, on in (("main", p.get("Main")), ("free", free), ("strict", options and not free and key != "vision")) if on}, **({"lang": p["Lang"]} if "Lang" in p else {})}
        row["quiet"] = "T" not in p and row["value"] == shown
        off = off or key == "drafter" and row["value"] == "off"
        out.append(row)
    return out


def refusal(row, value):
    """Cosa dice Basalt di questo valore; None se va bene o se non risponde."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        file = Path(tmp) / "prova.json"
        file.write_text(json.dumps(_config({"path": "x.basalt", "name": "x"}, [{**row, "value": value}])[0]), encoding="utf-8")
        try:
            r = subprocess.run([str(_exe()), "config", "check", str(file), "--json"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20, cwd=tmp, creationflags=NO_WINDOW)
            return json.loads(r.stdout)["errors"][0]["message"] if r.returncode == 1 else None
        except (OSError, ValueError, LookupError, subprocess.SubprocessError):
            return None


def check_value(row, value):
    """Un valore scritto a mano: qui cio' che si vede subito, il resto lo dice Basalt senza caricare niente."""
    key, kind = row["key"], row["kind"]
    if key == "spec" and value in ("0", "1"):
        raise ValueError("per spegnere il drafter usa la voce Drafter")
    if value in (*row["options"], row["default"]):
        return
    if len(value) > 260 or not value.isprintable():
        raise ValueError(f"valore non valido per {key}")
    if kind == "adapter":  # un file o la sua cartella
        file = value.split(",")[0]
        files.check_path(key, "dir" if Path(file).is_dir() else "file", file, "")
    files.check_path(key, kind, value, ".prof")
    if kind == "adapter" and not re.fullmatch(r"(,(scale=\d+([.]\d+)?|layers=\d+-\d+|mode=(add|project)|decode-only=[01]))*", value[len(value.split(",")[0]):]):
        raise ValueError("dopo il percorso adapter accetta ,scale=0.8 ,layers=12-29 ,mode=add ,mode=project ,decode-only=1")
    if row["type"] == "num" and not re.fullmatch(r"-?\d+([.]\d+)?", value) or key == "kv-pool" and not re.fullmatch(r"\d+k?", value):
        raise ValueError(f"{key} vuole un numero")
    if row["type"] != "list" and (said := refusal(row, value)):
        raise ValueError(f"Basalt non accetta {key}: {said}")


# ---------- avvio ----------

def slug(name):
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def _adapter(value):
    """"C:/lora.gguf,scale=0.8,layers=12-29" come lo vuole la configurazione."""
    file, *more = value.split(",")
    out = {"file": file}
    for k, _, v in (x.partition("=") for x in more):
        out[k] = [int(n) for n in v.split("-")] if k == "layers" else float(v) if k == "scale" else v in ("1", "true") if k == "decode-only" else v
    return out


def _typed(row):
    if row["kind"] == "adapter":
        return _adapter(row["value"])
    if row["type"] == "bool":
        return row["value"] == "on"
    v = row["value"]
    return int(v) if re.fullmatch(r"-?\d+", v) else float(v) if re.fullmatch(r"\d+\.\d+", v) else v


def _exe():
    return ROOT / f"basalt-v{version()}-windows-x64" / "bin" / "basalt.exe"


def _config(model, rows):
    """(configurazione, voci scritte). Cio' che vale il default non si scrive: decide Basalt."""
    chosen = {r["key"]: r for r in rows if r["value"] not in (r["default"], BY_MODEL, BY_BASALT, "non dichiarato") and not (r["key"] == "drafter" and r["value"] in ("on", "off"))}  # quelli li dice spec
    put = lambda place: {k: _typed(r) for k, r in chosen.items() if r["place"] == place}
    return {"version": 2, "models": [{"model": model["path"], "alias": slug(model["name"]), "gpu": "0", **put("entry")}], "server": {"host": "127.0.0.1", "port": PORT, **put("server")}}, chosen


def command(model, rows, folder):
    """Scrive la configurazione e dice come avviare."""
    config, chosen = _config(model, rows)
    file = Path(folder) / "basalt-run.json"
    file.write_text(json.dumps(config, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"argv": [str(_exe()), "serve", "--config", str(file)], "env": None,
            "lines": [f"modello = {model['path']}"] + [f"{r['key']} = {r['value']}{'' if r['key'] in chosen else ' (default)'}" for r in rows if not r["quiet"]]}


# ---------- prova ----------

ALONE = True  # basalt-bench accende un motore suo
ONE_DRAFTER = {"Qwen3.8-Flash-Next": "MTP", "Qwen3.6-35B-A3B": "MTP", "Mistral-5-Nano": "MTP", "DeepSeek-V4.1-Flash": "DSpark", "Inkling-2-Mini": "DSpark", "ERNIE-5.5-Flash": "DSpark",
               "Hy4-flash": "DFly2", "Hy4.1-flash": "DFly2.1", "Qwen3.8-27B": "DFlash 2", "Muse-Glimmer-1.5-30B": "DFlash 2", "GLM-5.3-Flash": "next-n",
               "Gemma-4-12B": "assistant", "Gemma-4-31B": "assistant", "Gemma-4-26B-A4B": "assistant"}
# byte di cache per token con int8: li dichiara il motore (kv_room, Basalt 0.10.0). Gli altri modelli restano da misurare
CACHE = {"Qwen4-35B-A3B": 12058}
KV_SIZE = {"fp16": 2, "int8": 1, "fp8": 1, "nvfp4": 0.5}
DENSE_GIB = 6.3  # cio' che resta sulla scheda oltre alla cache, per Qwen4: Basalt stima che parta fino a 858.112 token
REFERENCES = {"Qwen4-35B-A3B": "ref_qwen4_35b_assistant.safetensors"}
TESTS = {"tg conv": "Conversazione", "tg struct": "Strutturato", "tg prose": "Prosa", "pp16384": "Lettura"}


def choices(model, rows, hw, known=None):
    """Cio' che si puo' provare con questo modello."""
    mid = model["model_id"]
    r = next((x for x in rows if x["key"] == "drafter"), {"options": ["off"], "default": "off", "value": "off"})
    top = next((k.get("maxContext") for k in (installed_models() if known is None else known) if k["id"] == mid), None) or 262144
    cache = CACHE.get(mid, 0) * KV_SIZE.get(next((r["value"] for r in rows if r["key"] == "kv"), ""), 0)
    base = next((int(r["default"]) for r in rows if r["key"] == "max-context" and r["default"].isdigit()), None)
    return {"drafters": [bench.drafter(d, r["default"], r["value"], r.get("name") if d == "on" else None) for d in r["options"]],
            "contexts": bench.contexts(top, base, bench.number(rows, "max-context"), lambda n: n * cache / GIB or None, (hw.get("vram_gib") or 99) - DENSE_GIB),
            "vision": [False, True] if any(r["key"] == "vision" for r in rows) else [False]}


def pick(rows, drafter, context, vision):
    """I parametri di una combinazione. Con il drafter acceso la lunghezza delle bozze resta la tua."""
    has = {x["key"] for x in rows}
    return {"max-context": str(context), **({"vision": "dynamic" if vision else "off"} if "vision" in has else {}), **({"drafter": drafter} if "drafter" in has else {})}


def read_bench(j):
    tests = {}
    for r in j["results"]:
        if r["test"] in TESTS and (v := r.get("tok_s") or r.get("engine_tok_s")):
            tests.setdefault(TESTS[r["test"]], []).append(v)
    got = history.speeds(tests, TESTS.values())
    return {"read": got.pop("Lettura"), "speeds": got}


def read_quality(j):
    q = j.get("quality") or {}
    if not q.get("ran"):
        raise ValueError(q.get("error") or "il controllo di qualità non è partito")
    return {"top1": round(q["top1_pct"], 1), "ppl": round(q["ppl_ratio"], 3)}


def measure(job, model, plan, want, folder, key=""):
    """Tre giri di velocita' con lo strumento di Basalt; con want["quality"] anche il confronto con il modello originale, se il riferimento e' sul PC."""
    ref = Path(folder) / "riferimenti" / REFERENCES.get(model["model_id"], "nessuno")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        argv = [str(Path(plan["argv"][0]).with_name("basalt-bench.exe")), "--config", plan["argv"][3], *(["--vision"] if want["vision"] else []),  # dalla configurazione non la prende; qui e' un'opzione del motore, senza valore
                "-p", "16384", "-t", "conv,struct,prose", "-r", str(history.RUNS), "--seed", "1", "-o", "json", "--logs", tmp, *(["--quality", str(ref), "--smoke"] if want["quality"] and ref.is_file() else [])]
        code, out, err = runner.run(job, argv)
    if job.cancelled:
        return None
    try:
        j = json.loads(out.lstrip("\ufeff"))
    except ValueError:
        raise ValueError(f"la prova di Basalt si è fermata (codice {code}): {runner.clean(' / '.join((err or out).strip().splitlines()[-3:]))}") from None
    got = read_bench(j)
    if "--quality" in argv:
        try:
            got["quality"] = read_quality(j)
        except ValueError as e:  # le velocita' valgono lo stesso
            job.log(f"Confronto con il modello originale non riuscito: {e}")
    return got


def weights(model):
    return [Path(model["path"])]


# ---------- download, eliminazione, aggiornamento ----------

def base_for(model):
    """Un aggiornamento va dove sta il file di adesso, un download interrotto riprende dov'era."""
    return Path(model["path"]).parent if model.get("path") else files.started(_bases(), "", model.get("files"))


def folder_for(model, base=None):
    return Path(base or base_for(model))


FAR = True  # il drafter si legge dal file pubblicato: serve Internet
INSIDE = {"mtp": "MTP", "dflash2": "DFlash 2", "dspark": "DSpark", "dfly": "DFly2"}  # le parti di un .basalt che sono un drafter
_seen = {}


def _drafter_in(model, found):
    if not found:
        return {"how": "?"}
    names = [name for part, name in INSIDE.items() if part in found] or [n for n in [ONE_DRAFTER.get(model["model_id"])] if n]
    return {"how": "in", "name": ", ".join(names), "bytes": 0} if names else {"how": "none"}


def drafter(model, hw, base=None):
    """Il drafter del file pubblicato, che in Basalt sta gia' dentro il modello. Si legge solo l'inizio, una volta per file."""
    f = model["files"][0]
    if f["sha256"] not in _seen:
        try:
            found = parts(files.head(model["repo"], f["path"])(65536))
        except (OSError, http.client.HTTPException):
            found = set()
        if not found:
            return {"how": "?"}
        _seen[f["sha256"]] = found
    return _drafter_in(model, _seen[f["sha256"]])


def drafted(model):
    return _drafter_in(model, sections(model["path"]))["how"] == "in"


def download(job, model, base=None):
    files.get(job, model["repo"], model["files"], folder_for(model, base))


def removable(model):
    return [Path(model["path"])], ""


def leftover(model):
    return [p for d in _bases() for p in files.leftovers(d, model.get("files"))]


def _run(job, argv, env=None):
    code, out, err = runner.run(job, argv, env, 900)
    return code, (out + err).strip()


def update(job, fetch=_get, run=None):
    """La versione nuova va in una cartella sua e si usa solo se supera i controlli; quella di prima resta sul disco."""
    rel = json.loads(fetch(RELEASE_URL))
    new, old = rel["tag_name"].removeprefix("v"), version()
    if not re.fullmatch(r"[\w.-]+", new):
        raise ValueError("numero di versione inatteso")
    name = f"basalt-v{new}-windows-x64"
    asset = next((a for a in rel["assets"] if a["name"] == name + ".zip"), None)
    if not asset:
        raise ValueError(f"la versione {new} non ha un pacchetto per Windows")
    sha = re.fullmatch(r"sha256:([0-9a-f]{64})", asset.get("digest") or "")
    if not sha:
        raise ValueError("GitHub non pubblica lo SHA-256 del pacchetto: non lo installo")
    run = run or (lambda argv, env: _run(job, argv, env))
    target, tmp = ROOT / name, ROOT / ".aggiornamento-launcher"
    mark = tmp / "in-corso"
    if new != old and mark.is_file() and mark.read_text(encoding="ascii") == name:  # interrotto a meta': la cartella e' nostra
        shutil.rmtree(target, ignore_errors=True)
    if target.exists():
        raise ValueError(f"la cartella {target} esiste già: spostala e riprova")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir()
    pinned = old and not (ROOT / "version.txt").is_file()
    if pinned:  # se no la cartella nuova varrebbe subito, prima dei controlli
        (ROOT / "version.txt").write_text(old, encoding="ascii")
    done = False
    try:
        if not files.fetch(job, asset["browser_download_url"], asset["size"], sha.group(1), tmp / "pacchetto.part", asset["name"]):
            return
        job.update(None, f"Installo Basalt {new}")
        with zipfile.ZipFile(tmp / "pacchetto.part") as z:
            z.extractall(tmp / "x")
        mark.write_text(name, encoding="ascii")
        (tmp / "x" / name).rename(target)
        for pattern in ("cublas*.dll", "av*.dll", "sw*.dll"):
            for dll in (ROOT / f"basalt-v{old}-windows-x64" / "bin").glob(pattern):
                shutil.copy2(dll, target / "bin")
        exe = str(target / "bin" / "basalt.exe")
        configs = [str(c) for c in (ROOT / "basalt_config.json", ROOT / "basalt_config_leggero.json") if c.is_file()]
        uv = {**os.environ, "UV_PYTHON_INSTALL_DIR": str(ROOT / "uv/python"), "UV_CACHE_DIR": str(ROOT / "uv/cache")}
        steps = [["uv", "sync", "--frozen", "--quiet", "--project", str(target)], *([exe, "config", "check", c] for c in configs), *([exe, "doctor", "--config", c] for c in configs[:1])]
        for argv in steps:
            job.log(" ".join(argv))
            code, text = run(argv, uv)
            if job.cancelled:
                return
            if code:
                raise ValueError(f"la versione {new} non supera il controllo «{' '.join(Path(a).name for a in argv[:3])}», resta la {old}: {text[-300:]}")
        chosen = ROOT / "version.tmp"
        chosen.write_text(new, encoding="ascii")
        chosen.replace(ROOT / "version.txt")
        done = True
        job.log(f"Basalt aggiornato a {new}. La {old} resta in {ROOT}.")
    finally:
        if not done:
            shutil.rmtree(target, ignore_errors=True)
            if pinned and not target.exists():
                (ROOT / "version.txt").unlink(missing_ok=True)
        shutil.rmtree(tmp, ignore_errors=True)  # per ultima: dice di chi e' la cartella nuova
