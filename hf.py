"""Modelli per Basalt e Strata pubblicati dai profili Hugging Face seguiti. Solo lettura, senza accesso."""
import json
import re
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote

import recipe

API = "https://huggingface.co/api/"
GIB = 1024 ** 3
NEW_FOR = timedelta(days=7)
OFFICIAL = ["jesdga", "strata-engine"]  # i cataloghi dei due motori, anche se non li segui
# file di servizio: tabella n-gram, bozze, lettore immagini, statistiche. Non sono modelli da caricare.
COMPANION = re.compile(r"mmproj|imatrix|^dspark-|[-_](PLE|MTP|Vision|Engram|Ngram|DMTP\d*|DFlash2?)([-_.]|$)", re.I)
SHARD = re.compile(r"-(\d{5})-of-(\d{5})$")
# modelli che Strata carica in GGUF anche se il file e' di un altro autore; si cercano nel nome del repository e in quello del modello di partenza
STRATA_GGUF = re.compile(r"qwen4-35b-a3b|qwen3\.8-flash-next|qwen3\.6-35b-a3b|inkling-2-mini", re.I)


def _fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "engine-launcher"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)


def _text(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "engine-launcher"}), timeout=20) as r:
        return r.read(500_000).decode("utf-8", "replace")


def _engine(path, repo, base):
    if COMPANION.search(Path(path).name) or COMPANION.search(path.split("/")[0] if "/" in path else ""):
        return None
    ext = path.rsplit(".", 1)[-1].lower()
    if ext in ("basalt", "strata"):
        return ext
    return "strata" if ext == "gguf" and STRATA_GGUF.search(f"{repo} {base}") else None


def _brief(info):
    """Quello che serve per dire se un repository gira qui: file, formato e modello di partenza (nelle fusioni quello col nome piu' corto)."""
    tags, paths = info.get("tags") or [], [s["rfilename"] for s in info.get("siblings") or []]
    bases = [t.split(":", 1)[1] for t in tags if t.count(":") == 1 and t.startswith("base_model:")]
    exts = {p.rsplit(".", 1)[-1].lower() for p in paths}
    return {"repo": info["id"], "paths": paths, "base": min(bases, key=lambda b: len(b.split("/")[-1]), default=""),
            "kind": "MLX" if "mlx" in tags else next((k for k in ("GGUF", "safetensors", "ONNX") if k.lower() in exts), "altro")}


def _root(repo, bases):
    """Il modello da cui parte tutto: una versione compressa indica quella intera, che indica l'originale."""
    seen = set()
    while bases.get(repo) and repo not in seen:
        seen.add(repo)
        repo = bases[repo]
    return repo if seen else ""


def _versions(info, base=""):
    """I file di un repository raccolti per versione: le parti di un file diviso contano come una."""
    found = {}
    for s in info["siblings"]:
        engine = _engine(s["rfilename"], info["id"], base)
        if not engine:
            continue
        version = SHARD.sub("", Path(s["rfilename"]).name.rsplit(".", 1)[0])
        r = found.setdefault(version, {"repo": info["id"], "author": info["id"].split("/")[0], "engine": engine, "version": version, "base": base,
                                       "files": [], "created": info["createdAt"], "updated": info["lastModified"]})
        r["files"].append({"path": s["rfilename"], "bytes": s["size"], "sha256": (s.get("lfs") or {}).get("sha256")})
    for r in found.values():
        r["files"].sort(key=lambda f: f["path"])
        r["gib"] = round(sum(f["bytes"] for f in r["files"]) / GIB, 1)
        r["main_gib"] = round(r["files"][0]["bytes"] / GIB, 1)
    return list(found.values())


def fresh(row, fetch=_fetch):
    """I file di una riga com'e' pubblicata adesso."""
    now = next((r for r in _versions(fetch(API + f"models/{quote(row['repo'])}?blobs=true"), row.get("base", "")) if r["files"][0]["path"] == row["files"][0]["path"]), None)
    if not now:
        raise ValueError("l'autore ha tolto questo file")
    return now["files"]


def fresh_recipe(row, fetch=_fetch, text=_text):
    """Le istruzioni dell'autore com'e' la pagina adesso."""
    return recipe.read(fetch(API + f"models/{quote(row['repo'])}?blobs=true"), fetch, text)


def renew(cache, row, files):
    """Salva nell'elenco i file appena riletti: fino al prossimo controllo la pagina confronta con questi."""
    saved = load(cache)
    for r in saved["rows"]:
        if r.get("files") and (r["repo"], r["files"][0]["path"]) == (row["repo"], row["files"][0]["path"]) and r["files"] != files:
            r.update(files=files, gib=round(sum(f["bytes"] for f in files) / GIB, 1), main_gib=round(files[0]["bytes"] / GIB, 1))
            tmp = Path(cache).with_suffix(".tmp")
            tmp.write_text(json.dumps(saved, ensure_ascii=False, indent=1), encoding="utf-8")
            tmp.replace(cache)


def load(cache):
    try:
        saved = json.loads(Path(cache).read_text(encoding="utf-8"))
        if isinstance(saved, dict) and isinstance(saved.get("rows"), list):
            return saved
    except (OSError, ValueError):
        pass
    return {"rows": [], "checked_at": None, "authors": [], "seen": {}}


def _proper(name, fetch):
    """Il nome di un profilo come lo scrive Hugging Face; quello dato se non risponde."""
    for kind, key in (("users", "user"), ("organizations", "name")):
        try:
            return str(fetch(API + f"{kind}/{quote(name)}/overview")[key])
        except (OSError, ValueError, KeyError, TypeError):
            pass
    return name


def scan(user, cache, follow=(), fetch=_fetch, now=None, text=_text):
    """Elenco aggiornato e salvato; senza utente legge gli autori dei motori e `follow`, i profili e i repository aggiunti nel launcher.
    Cio' che non risponde resta com'era nell'ultimo controllo riuscito."""
    now = now or datetime.now(timezone.utc)
    old = load(cache)
    errors, repos, failed = [], set(), set()

    def get(path, what, read):
        """La risposta gia' interpretata da `read`; None se manca, e' interrotta o ha un'altra forma."""
        try:
            return read(fetch(API + path))
        except OSError as e:
            errors.append(f"{what}: {e}")
        except Exception:  # risposta tagliata o cambiata: vale solo per questa voce
            errors.append(f"{what}: risposta incompleta o inattesa")

    people = get(f"users/{quote(user)}/following", "profili seguiti", lambda j: [f["user"] for f in j]) if user else []
    groups = get(f"users/{quote(user)}/following/orgs", "organizzazioni seguite", lambda j: [f["name"] for f in j]) if user else []  # Hugging Face le elenca a parte
    following = [*(people or []), *(groups or [])]
    if people is None or groups is None:  # utente sbagliato o senza risposta: si rileggono gli autori gia' noti
        following += old["authors"]
    # l'elenco per autore distingue le maiuscole: di un profilo scritto a mano si chiede il nome giusto
    known = {a.lower(): a for a in [*(r["author"] for r in [*old["rows"], *old.get("hidden", [])]), *following, *OFFICIAL]}
    authors = list(dict.fromkeys(known.get(a.lower()) or _proper(a, fetch) for a in [*OFFICIAL, *following, *(f for f in follow if "/" not in f)]))
    likes = get(f"users/{quote(user)}/likes", "mi piace", lambda j: [x["repo"]["name"] for x in j if x["repo"].get("type") == "model"]) if user else []
    asked = {f for f in follow if "/" in f}
    repos.update(likes or [], asked)
    bases, listed = {}, []
    with ThreadPoolExecutor(8) as pool:
        # shortcut: di un profilo si leggono al massimo 1000 repository, seguire l'intestazione Link se non bastano
        for a, found in zip(authors, pool.map(lambda a: get(f"models?author={quote(a)}&full=true&limit=1000", a, lambda j: [_brief(m) for m in j]), authors)):
            if found is None:
                failed.add(a)
            else:
                listed += found
        if failed.issuperset(authors):  # niente rete: l'elenco resta quello, con la sua data
            return {**old, "errors": errors}
        bases.update({b["repo"]: b["base"] for b in listed})
        repos.update(b["repo"] for b in listed if any(_engine(p, b["repo"], _root(b["repo"], bases)) for p in b["paths"]))

        def read(info):
            b = _brief(info)
            b["base"] = _root(b["repo"], {b["repo"]: b["base"], **bases})
            rows = _versions(info, b["base"])
            if any(r["engine"] == "strata" for r in rows) and recipe.has_pack(b["paths"]):
                try:
                    said = recipe.read(info, fetch, text)
                except (OSError, ValueError, KeyError, TypeError, AttributeError):  # la ricetta e' in piu': senza, le versioni del repository si vedono lo stesso
                    said = {"missing": "La pagina o il modello da cui nasce non si leggono. Riprova con «Cerca novità»."}
                for r in rows:
                    if r["files"][0]["path"].rsplit("/", 1)[-1] == said.get("native") or "missing" in said:
                        r["recipe"] = said
            return b, rows
        repos = sorted(repos)
        rows, fresh = [], set()
        for repo, got in zip(repos, pool.map(lambda r: get(f"models/{quote(r)}?blobs=true", r, read), repos)):
            if got is None:
                failed.add(repo)
            elif got[0]["repo"] in fresh:  # lo stesso repository con un nome vecchio o con altre maiuscole
                fresh.add(repo)
            else:
                fresh.update((repo, got[0]["repo"]))
                rows += got[1]
                if not got[1] and repo in asked:
                    listed.append(got[0])
    rows += [r for r in old["rows"] if r["repo"] not in fresh
             and (r["author"] in failed or r["repo"] in failed or (likes is None and r["author"] not in authors))]

    here = {r["repo"] for r in rows} | failed
    hidden = {b["repo"]: {"repo": b["repo"], "author": b["repo"].split("/")[0], "base": _root(b["repo"], bases) or b["base"], "kind": b["kind"]} for b in listed if b["repo"] not in here}
    hidden = {**{h["repo"]: h for h in old.get("hidden", []) if h["author"] in failed or h["repo"] in failed}, **hidden}

    # di un profilo mai letto prima i modelli non sono novita': vale la data in cui sono nati
    seen, known = dict(old["seen"]), {*old["authors"], *("/".join(k.split("/")[:2]) for k in old["seen"])}
    for r in rows:
        key = r["repo"] + "/" + r["version"]
        first = seen.setdefault(key, now.isoformat() if r["author"] in known or r["repo"] in known else r["created"])
        r["is_new"] = now - datetime.fromisoformat(first) < NEW_FOR
    rows.sort(key=lambda r: (r["repo"].lower(), r["version"].lower()))
    out = {"rows": rows, "checked_at": now.isoformat(), "authors": authors, "hidden": list(hidden.values()), "seen": seen}
    Path(cache).parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(cache).with_suffix(".tmp")
    tmp.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    tmp.replace(cache)
    return {**out, "errors": errors}
