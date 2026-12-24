"""Segnalazioni aperte nei repository dei motori e dei modelli: quali dicono che un modello non si carica. Solo lettura, senza accesso.

I titoli li scrive chiunque: non decidono da soli, fanno comparire un avviso e una domanda prima di scaricare o avviare."""
import json
import re
import urllib.error
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote

import hf

FORMAT = 2  # cambia insieme a cio' che _facts salva: un file di un formato diverso si rilegge dalla rete

GITHUB = "https://api.github.com/search/issues?per_page=100&sort=updated"
# GitHub accetta al massimo cinque OR per domanda e dieci domande al minuto: (parole, pagine) per ogni motore
ASK = (("load OR start OR crash OR fail OR reject OR refuse", 3), ("cannot OR illegal OR unsupported OR incompatible OR abort OR vocabulary", 1), ("error OR import OR open OR run OR serve OR decode", 1))
LOAD = re.compile(r"\b(won.?t|\w+n.t|doesnt|didnt|does nt|not|cannot|never|unable to|fail(s|ed|ing)? to|refus\w+ to) (be )?(load|start|import|serve|decode|run|open)(s|ed|ing)?\b"
                  r"|\b(load|startup|start|import|launch)\w*( \S+){0,4} (fail|abort|reject|crash)\w*|\b(error|fail|crash|abort)\w* ((at|on|during|while|when) )?(\w+ )?(load|start|import)\w*"
                  r"|\b(every|any|all) (request|model)s? .{0,60}\bfail|outside vocabulary|incompatible matrix"
                  r"|\bunsupported (\w+ )?(model|architecture|gguf|format|quant)|\b(model|architecture|gguf|format|quant\w*) (is )?(not supported|unsupported)", re.I)
CRASH = re.compile(r"\bcrash|illegal (memory|instruction|access)|access.violat|never rang|corrupt", re.I)
PAGE = re.compile(r"\berror\b|\bno file\b|broken|\bfails?\b", re.I)  # sulla pagina di un modello basta meno: si parla gia' di quel file
ELSEWHERE = re.compile(r"\b(amd|hip|radeon|rocm|rx ?\d{4}|gfx\d+|vega|metal|macos|m[1-5] (max|pro|ultra)|sycl|intel|arc|wsl2?|docker|container|jetson|dgx|arm64|multi-?gpu|two (cards|gpus)|dual|[2-8][x×]|tp=\d|peer|layer.split|second card|nfs|pull_request_target)\b", re.I)
OTHER_MAKER = re.compile(r"\b(RX ?\d{4}|Radeon|Arc [AB]\d+)", re.I)
RTX = re.compile(r"\b[RG]TX ?(\d{1,2})\d{2}(?!\d)", re.I)
SM = {"75": "20", "86": "30", "89": "40", "120": "50"}  # l'architettura CUDA di ogni serie RTX
FAMILIES = {k: re.compile(v, re.I) for k, v in {"qwen4": r"qwen.?4(?!\d)|q4.?lite", "flash-next": r"flash.?next", "qwen3.8-27b": r"qwen.?3\.8.?27b", "qwen3.6": r"qwen.?3\.6|qwen35moe", "glimmer": r"glimmer",
                                                "mistral5": r"mistral.?5", "inkling": r"inkling", "hy4": r"hy4", "gemma4": r"gemma.?4", "deepseek4": r"deepseek.?v4", "nemochonk": r"nemochonk", "ernie": r"\bernie", "glm": r"\bglm"}.items()}
QUANT = re.compile(r"(?:\b|_)((?:ud|gsq-rco|gsq|rco)[-_ ])?(iq\d[-_][a-z]+|q\d[-_]k(?:[-_][a-z]+)?|q\d[-_]\d|nvfp4|mxfp[48]|sq(?:v2)?-\d+|dq\d|ultra|balanced|compact)(?![a-z0-9])", re.I)
VERSION = re.compile(r"(?<![\w.])v?(0\.\d+\.\d+)(?![\w]|\.\d)", re.I)


def _families(text):
    return [k for k, rx in FAMILIES.items() if rx.search(text)]


def _quants(text):
    return sorted({f"{(a or '').lower().replace('gsq-rco', 'gsq').strip('-_ ')} {b.lower().replace('-', '_')}".strip() for a, b in QUANT.findall(text)})


def _facts(n, title, date, body="", page=False):
    """Cio' che serve a decidere quali modelli riguarda; None se non parla di un guasto o e' di un'altra macchina."""
    title, date = title[:240], datetime.fromisoformat(date).date().isoformat()
    kind = "load" if LOAD.search(title) else "crash" if CRASH.search(title) or (page and PAGE.search(title)) else None
    body = body[:4000]
    cards = {SM.get(x, "?") for x in re.findall(r"\bsm_(\d+)", title)} | set(RTX.findall(title))
    if not kind or ELSEWHERE.search(title) or (OTHER_MAKER.search(body) and not RTX.search(body)):
        return None
    return {"n": int(n), "title": title, "date": date, "kind": kind, "families": _families(title), "quants": _quants(title), "gguf": bool(re.search(r"\bgguf\b", title, re.I)),
            "repos": sorted({r.rstrip(".") for r in re.findall(r"huggingface\.co/([\w.-]+/[\w.-]+)", body)}), "only": sorted(cards), "cards": sorted(cards | set(RTX.findall(body))),
            "versions": sorted({*VERSION.findall(title), *VERSION.findall(body)})}


def load(cache):
    try:
        saved = json.loads(Path(cache).read_text(encoding="utf-8"))
        if isinstance(saved, dict) and saved.get("v") == FORMAT and all(isinstance(saved.get(k), dict) for k in ("engines", "repos")):
            return saved
    except (OSError, ValueError):
        pass
    return {"engines": {}, "repos": {}}


def _issues(repo, fetch):
    found, total = {}, 0
    for words, pages in ASK:
        for page in range(1, pages + 1):
            got = fetch(f"{GITHUB}&page={page}&q=" + quote(f"repo:{repo} is:issue is:open in:title {words}"))
            for i in got["items"]:
                if "pull_request" not in i:
                    found[i["number"]] = _facts(i["number"], i["title"], i["created_at"], i.get("body") or "")
            if page * 100 >= got["total_count"]:
                break
        else:
            total += got["total_count"] - pages * 100
    return {"rows": [r for r in found.values() if r], "unread": total}


def _talks(repo, fetch):
    found, page = [], 0
    while True:
        got = fetch(f"{hf.API}models/{quote(repo)}/discussions?status=open&type=discussion&p={page}")
        found += [_facts(d["num"], d["title"], d["createdAt"], page=True) for d in got["discussions"]]
        page += 1
        if not got["discussions"] or len(found) >= got["count"] or page == 5:
            return {"rows": [r for r in found if r], "unread": max(0, got["count"] - len(found))}


def scan(cache, engines, repos, fetch=hf._fetch, now=None):
    """Rilegge le segnalazioni e le salva. Cio' che non risponde resta com'era, con la data di allora."""
    now = now or datetime.now(timezone.utc)
    at, errors, saved = now.isoformat(), [], load(cache)

    def recent(r):  # GitHub accetta dieci domande al minuto: due controlli di fila le supererebbero
        got = saved["engines"].get(r)
        return got if got and timedelta(0) < now - datetime.fromisoformat(got["at"]) < timedelta(minutes=2) else None

    def read(how, where, repo):
        try:
            return {**how(repo, fetch), "at": at}
        except OSError as e:
            busy = isinstance(e, urllib.error.HTTPError) and e.code in (403, 429)
            errors.append(f"segnalazioni aperte di {repo}: {'troppe domande ravvicinate, riprova tra un minuto' if busy else e}")
        except Exception:  # risposta tagliata o cambiata: vale solo per questa voce
            errors.append(f"segnalazioni aperte di {repo}: risposta incompleta o inattesa")
        return where.get(repo)

    fresh = {"engines": {r: recent(r) or read(_issues, saved["engines"], r) for r in engines.values()}}
    with ThreadPoolExecutor(6) as pool:
        fresh["repos"] = dict(zip(repos, pool.map(lambda r: read(_talks, saved["repos"], r), repos)))
    fresh = {k: {r: x for r, x in v.items() if x} for k, v in fresh.items()} | {"names": engines, "v": FORMAT}
    Path(cache).parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(cache).with_suffix(".tmp")
    tmp.write_text(json.dumps(fresh, ensure_ascii=False), encoding="utf-8")
    tmp.replace(cache)
    return errors


def _old(versions, mine):
    """Parla solo di versioni piu' vecchie di quella installata (0.1.x e 0.2.x sono due numerazioni: si confronta la stessa)."""
    parts = lambda v: [int(x) for x in v.split(".")]
    line = lambda v: tuple(parts(v)[:1 if len(mine) == 1 else 2])
    have = {}
    for v in filter(lambda v: v and re.fullmatch(r"\d+(\.\d+)+", v), mine):
        have[line(v)] = min(parts(v), have.get(line(v), parts(v)))  # di motori ne ha piu' d'uno: conta il piu' indietro
    known = [(parts(v), have[line(v)]) for v in versions if line(v) in have]
    return bool(known) and all(v < h for v, h in known)


def _row(r, repo_url):
    return {"n": r["n"], "title": r["title"], "date": r["date"], "url": f"{repo_url}/{r['n']}"}


def _card(mine):
    return (RTX.findall(mine.get("gpu") or "") or [None])[0]


def general(saved, engine, mine):
    """I guasti aperti del motore che non nominano un modello e possono riguardare questo PC."""
    repo = saved.get("names", {}).get(engine)
    rows = (saved["engines"].get(repo) or {"rows": []})["rows"]
    return [_row(r, f"https://github.com/{repo}/issues") for r in sorted(rows, key=lambda r: r["date"], reverse=True)
            if not r["families"] and not r["repos"] and not _old(r["versions"], mine["versions"]) and not (r["only"] and _card(mine) not in r["only"])]


def about(saved, m, mine):
    """{stop: probabilmente non si carica, more: altri guasti da sapere, at: la lettura piu' vecchia, None se ne manca una}.

    mine: {versions: del motore installato, gpu}."""
    name, card = f"{m.get('version') or ''} {m.get('name') or ''} {m.get('repo') or ''}", _card(mine)
    families, quants = _families(m.get("version") or "") or _families(name), _quants(m.get("version") or "")
    engine = saved["engines"].get(saved.get("names", {}).get(m["engine"]))
    page = saved["repos"].get(m.get("repo"))
    gguf = any(re.search(r"\bi?q\d", q) for q in quants) or any(f["path"].endswith(".gguf") for f in m.get("files") or [])
    stop, more = [], []

    def put(r, url, whole):
        """whole: se il titolo non dice il tipo di file, vale per tutti."""
        if (r["quants"] and not set(r["quants"]) & set(quants)) or (r["gguf"] and not gguf) or _old(r["versions"], mine["versions"]) or (r["only"] and card not in r["only"]):
            return
        sure = r["kind"] == "load" and (r["quants"] or whole)
        (stop if sure else more).append(_row(r, url))

    for r in engine["rows"] if engine else []:
        if set(r["families"]) & set(families) or (not r["families"] and m.get("repo") in r["repos"]):
            put(r, f"https://github.com/{saved['names'][m['engine']]}/issues", card in r["cards"])
    for r in page["rows"] if page else []:
        put(r, f"https://huggingface.co/{m['repo']}/discussions", True)
    for rows in (stop, more):
        rows.sort(key=lambda r: r["date"], reverse=True)
    dates = [x["at"] if x else None for x in [engine, *([page] if m.get("repo") else [])]]
    return {"stop": stop, "more": more, "at": min(dates) if dates and all(dates) else None, "unread": engine["unread"] if engine else 0}
