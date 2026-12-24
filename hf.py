"""Modelli per Basalt e Strata pubblicati dai profili Hugging Face seguiti. Solo lettura, senza accesso."""
import json
import re
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote

API = "https://huggingface.co/api/"
GIB = 1024 ** 3
NEW_FOR = timedelta(days=7)
OFFICIAL = ["jesdga", "strata-engine"]  # i cataloghi dei due motori, anche se non li segui
# file di servizio: tabella n-gram, bozze, lettore immagini, statistiche. Non sono modelli da caricare.
COMPANION = re.compile(r"mmproj|imatrix|[-_](PLE|MTP|Vision|Engram|DMTP\d*|DFlash2?)([-_.]|$)", re.I)
SHARD = re.compile(r"-(\d{5})-of-(\d{5})$")
# architetture GGUF che Strata carica anche se il file e' di un altro autore (qwen4exp e qwen35moe)
STRATA_GGUF = re.compile(r"qwen4-35b-a3b|qwen3\.8-flash-next|qwen3\.6-35b-a3b", re.I)


def _fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "engine-launcher"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)


def _engine(path, repo):
    if COMPANION.search(Path(path).name) or COMPANION.search(path.split("/")[0] if "/" in path else ""):
        return None
    ext = path.rsplit(".", 1)[-1].lower()
    if ext in ("basalt", "strata"):
        return ext
    return "strata" if ext == "gguf" and STRATA_GGUF.search(repo) else None


def _versions(info):
    """I file di un repository raccolti per versione: le parti di un file diviso contano come una."""
    found = {}
    for s in info["siblings"]:
        engine = _engine(s["rfilename"], info["id"])
        if not engine:
            continue
        version = SHARD.sub("", Path(s["rfilename"]).name.rsplit(".", 1)[0])
        r = found.setdefault(version, {"repo": info["id"], "author": info["id"].split("/")[0], "engine": engine, "version": version,
                                       "files": [], "created": info["createdAt"], "updated": info["lastModified"]})
        r["files"].append({"path": s["rfilename"], "bytes": s["size"], "sha256": (s.get("lfs") or {}).get("sha256")})
    for r in found.values():
        r["files"].sort(key=lambda f: f["path"])
        r["gib"] = round(sum(f["bytes"] for f in r["files"]) / GIB, 1)
        r["main_gib"] = round(r["files"][0]["bytes"] / GIB, 1)
    return list(found.values())


def fresh(row, fetch=_fetch):
    """I file di una riga com'e' pubblicata adesso."""
    now = next((r for r in _versions(fetch(API + f"models/{quote(row['repo'])}?blobs=true")) if r["files"][0]["path"] == row["files"][0]["path"]), None)
    if not now:
        raise ValueError("l'autore ha tolto questo file")
    return now["files"]


def renew(cache, row, files):
    """Salva nell'elenco i file appena riletti: fino al prossimo controllo la pagina confronta con questi."""
    saved = load(cache)
    for r in saved["rows"]:
        if r.get("files") and (r["repo"], r["files"][0]["path"]) == (row["repo"], row["files"][0]["path"]) and r["files"] != files:
            r.update(files=files, gib=round(sum(f["bytes"] for f in files) / GIB, 1), main_gib=round(files[0]["bytes"] / GIB, 1))
            tmp = Path(cache).with_suffix(".tmp")
            tmp.write_text(json.dumps(saved, ensure_ascii=False, indent=1), encoding="utf-8")
            tmp.replace(cache)


def _wanted(info):
    return any(_engine(s["rfilename"], info["id"]) for s in info.get("siblings") or [])


def load(cache):
    try:
        saved = json.loads(Path(cache).read_text(encoding="utf-8"))
        if isinstance(saved, dict) and isinstance(saved.get("rows"), list):
            return saved
    except (OSError, ValueError):
        pass
    return {"rows": [], "checked_at": None, "authors": [], "seen": {}}


def scan(user, cache, fetch=_fetch, now=None):
    """Elenco aggiornato e salvato; senza utente legge solo gli autori dei motori. Cio' che non risponde resta com'era nell'ultimo controllo riuscito."""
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

    following = get(f"users/{quote(user)}/following", "profili seguiti", lambda j: [f["user"] for f in j]) if user else []
    if following is None:  # utente sbagliato o senza risposta: si rileggono gli autori gia' noti
        following = old["authors"]
    authors = list(dict.fromkeys(OFFICIAL + following))
    likes = get(f"users/{quote(user)}/likes", "mi piace", lambda j: [x["repo"]["name"] for x in j if x["repo"].get("type") == "model"]) if user else []
    repos.update(likes or [])
    with ThreadPoolExecutor(8) as pool:
        for a, found in zip(authors, pool.map(lambda a: get(f"models?author={quote(a)}&full=true&limit=200", a, lambda j: [m["id"] for m in j if _wanted(m)]), authors)):
            if found is None:
                failed.add(a)
            else:
                repos.update(found)
        if failed.issuperset(authors):  # niente rete: l'elenco resta quello, con la sua data
            return {**old, "errors": errors}
        repos = sorted(repos)
        rows, fresh = [], set()
        for repo, versions in zip(repos, pool.map(lambda r: get(f"models/{quote(r)}?blobs=true", r, _versions), repos)):
            if versions is None:
                failed.add(repo)
            else:
                fresh.add(repo)
                rows += versions
    rows += [r for r in old["rows"] if r["repo"] not in fresh
             and (r["author"] in failed or r["repo"] in failed or (likes is None and r["author"] not in authors))]

    # di un profilo mai letto prima i modelli non sono novita': vale la data in cui sono nati
    seen, known = dict(old["seen"]), {*old["authors"], *("/".join(k.split("/")[:2]) for k in old["seen"])}
    for r in rows:
        key = r["repo"] + "/" + r["version"]
        first = seen.setdefault(key, now.isoformat() if r["author"] in known or r["repo"] in known else r["created"])
        r["is_new"] = now - datetime.fromisoformat(first) < NEW_FOR
    rows.sort(key=lambda r: (r["repo"].lower(), r["version"].lower()))
    out = {"rows": rows, "checked_at": now.isoformat(), "authors": authors, "seen": seen}
    Path(cache).parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(cache).with_suffix(".tmp")
    tmp.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    tmp.replace(cache)
    return {**out, "errors": errors}
