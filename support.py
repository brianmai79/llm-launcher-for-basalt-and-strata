"""Quali file Strata supporta ufficialmente, release per release.

Strata fissa nei suoi sorgenti l'impronta SHA-256, il repository e il nome di ogni file che installa. Qui si leggono come testo dal repository pubblico,
senza eseguire niente: strata_data.json porta la storia fino alla versione con cui esce il launcher, le release successive si aggiungono con «Cerca novità»."""
import json
import re
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

REPO = "Niko1221/Strata"
SHIPPED = Path(__file__).with_name("strata_data.json")
TABLES = re.compile(r"(setup\.py|[a-z0-9]+_family\.py|[a-z0-9]+-sources\.json|gguf_fingerprints\.json|own_path_fit\.py)$")
ELSEWHERE = re.compile(r"(^|/)(tests?|docs)/|(^|/)test_")
SHA = re.compile(r"\b[0-9a-f]{64}\b")
WORDS = (SHA, re.compile(r"[\w.+-]+\.(?:gguf|strata)\b"), re.compile(r"huggingface\.co/([A-Za-z0-9][\w.-]*/[A-Za-z0-9][\w.-]*)"), re.compile(r"[\"']([A-Za-z0-9][\w-]*/[A-Za-z0-9][\w.-]*)[\"']"))


def tokens(text):
    """Impronte, nomi di file e repository scritti in una tabella di Strata."""
    return {w for rx in WORDS for w in rx.findall(text)}


def is_table(path):
    return bool(TABLES.search("/" + path) and re.search(r"(^|/)" + TABLES.pattern, path)) and not ELSEWHERE.search(path)


def _get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "engine-launcher"}), timeout=30) as r:
        return r.read().decode("utf-8", "ignore")


def _read(file):
    try:
        got = json.loads(Path(file).read_text(encoding="utf-8"))
        return [r for r in got if isinstance(r["tag"], str) and isinstance(r["date"], str) and isinstance(r["add"], list) and isinstance(r["drop"], list)]
    except (OSError, ValueError, KeyError, TypeError):
        return []


def load(cache):
    """Le release dalla piu' vecchia: [{tag, date, add, drop}]."""
    shipped = _read(SHIPPED)
    last = shipped[-1]["date"] if shipped else ""  # dopo un aggiornamento del launcher quello allegato puo' essere piu' nuovo
    return shipped + [r for r in _read(cache) if r["date"] > last]


def now(releases):
    have = set()
    for r in releases:
        have = have - set(r["drop"]) | set(r["add"])
    return have


def has(have, repo, files):
    """Tutti i file sono quelli di Strata: stessa impronta, o stesso nome in un repository che lei nomina (l'autore puo' averli ricaricati)."""
    return bool(files) and all(f["sha256"] in have or (repo in have and Path(f["path"]).name in have) for f in files)


def history(releases, rows):
    """Per ogni riga di Hugging Face da quale release e' supportata; e le release che hanno cambiato qualcosa, dalla piu' recente."""
    since, news, have = {}, [], set()
    for r in releases:
        have = have - set(r["drop"]) | set(r["add"])
        got = {f"{x['repo']}/{x['version']}" for x in rows if has(have, x["repo"], x["files"])}
        add, drop = sorted(got - since.keys()), sorted(since.keys() - got)
        since = {**{k: v for k, v in since.items() if k in got}, **{k: r["tag"] for k in add}}
        if add or drop:
            news.append({"tag": r["tag"], "date": r["date"], "add": add, "drop": drop})
    return since, news[::-1]


def update(cache, fetch=_get):
    """Aggiunge le release uscite dopo l'ultima conosciuta. Una release illeggibile ferma qui: si riprova la prossima volta, dalla stessa."""
    known = load(cache)
    listed = json.loads(fetch(f"https://api.github.com/repos/{REPO}/releases?per_page=100"))
    last = known[-1]["date"] if known else ""
    fresh = sorted((r["published_at"], r["tag_name"]) for r in listed if not r["draft"] and not r["prerelease"])
    have, tags = now(known), {r["tag"] for r in known}
    for date, tag in fresh:
        if tag in tags or date <= last:
            continue
        tree = json.loads(fetch(f"https://api.github.com/repos/{REPO}/git/trees/{tag}?recursive=1"))
        paths = [x["path"] for x in tree["tree"] if is_table(x["path"])]
        with ThreadPoolExecutor(6) as pool:
            got = set().union(*pool.map(lambda p: tokens(fetch(f"https://raw.githubusercontent.com/{REPO}/{tag}/{p}")), paths))
        if tree.get("truncated") or 2 * sum(map(bool, map(SHA.fullmatch, got))) < sum(map(bool, map(SHA.fullmatch, have))):
            raise ValueError(f"le tabelle dei modelli di Strata {tag} non sono dove erano prima")
        known.append({"tag": tag, "date": date, "add": sorted(got - have), "drop": sorted(have - got)})
        have = got
        shipped = {r["tag"] for r in _read(SHIPPED)}
        tmp = Path(cache).with_suffix(".tmp")
        tmp.write_text(json.dumps([r for r in known if r["tag"] not in shipped]), encoding="utf-8")
        tmp.replace(cache)
    return known
