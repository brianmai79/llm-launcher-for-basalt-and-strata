"""Cosa porta ai modelli sul PC un aggiornamento del motore, prima di installarlo: note di versione e parametri che il launcher non ha.

I testi li scrivono gli autori, in inglese: si mostrano com'e' il titolo, senza interpretarlo. Un modello conta se il testo ne nomina la famiglia."""
import json
import re
import textwrap

import bugs
import release

API = "https://api.github.com/repos/{}/releases?per_page=10"  # shortcut: chi e' indietro di oltre 10 versioni vede le ultime 10; quelle di Strata pesano 100 KB l'una
MOST = 80  # punti per versione
SKIP = re.compile(r"contributor|credits|sponsor|bug reports|^(updating|downloads?)\b", re.I)
OTHER = re.compile(r"\b(macs?|apple|linux|rdna ?\d)\b", re.I)  # solo nel titolo: i nomi delle sezioni ne mettono insieme tante


def _clean(text):
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    return re.sub(r"\s+", " ", re.sub(r"\*\*|`", "", text)).strip()


def families(text):
    """DeepSeek si nomina anche senza la v; NemoChonk e' il Mistral 5 Nano di Strata."""
    got = {"mistral5" if f == "nemochonk" else f for f in bugs._families(text)} | ({"deepseek4"} if "deepseek" in text.lower() else set())
    return sorted(got)


def _only(found):
    """Una sezione che mette insieme piu' modelli non dice di quale parla il punto."""
    return found if len(found) == 1 else []


def points(body):
    """I punti elenco che cominciano con un titolo in grassetto. warn: da sapere prima di aggiornare. here: non parla di altre schede o sistemi."""
    out, section = [], ""
    for line in (body or "").splitlines():
        line = line[:4000]
        if h := re.match(r"#{2,4} (.+)", line):
            section = _clean(h[1])
        elif (p := re.match(r"[-*] \*\*(.+?)\*\*(.*)", line)) and not SKIP.search(section):
            title = re.sub(r"\s*\([^()]*#\d+[^()]*\)", "", _clean(p[1])).rstrip(" :.")[:200]
            out.append({"title": title, "text": textwrap.shorten(_clean(p[2]), 600, placeholder="…"), "section": section[:120], "warn": section.lower() == "upgrading",
                        "here": not (bugs.ELSEWHERE.search(f"{title} {section}") or OTHER.search(title))})
    spare = MOST - sum(p["warn"] for p in out)  # gli avvisi stanno in fondo alle note: si tagliano gli altri
    plain = [id(p) for p in out if not p["warn"]][:max(spare, 0)]
    return [p for p in out if p["warn"] or id(p) in plain][:MOST]


def releases(repo, wanted, fetch=None):
    """Le versioni pubblicate che servono, dalla piu' nuova. wanted(versione, testo) dice quali."""
    out = []
    for r in json.loads((fetch or release._get)(API.format(repo))):
        version, body = (r.get("tag_name") or "").removeprefix("v"), r.get("body") or ""
        if not r.get("draft") and not r.get("prerelease") and re.fullmatch(r"\d+(\.\d+){1,3}", version, re.A) and wanted(version, body):
            out.append({"version": version, "date": r.get("published_at"), "page": f"https://github.com/{repo}/releases/tag/v{version}", "points": points(body)})
    return sorted(out, key=lambda r: release.order(r["version"]), reverse=True)


def about(news, models):
    """Una riga per ogni famiglia di modelli sul PC, piu' gli avvisi su modelli che non ci sono."""
    own = {}
    for m in models:
        key = tuple(families(m.get("version") or "") or families(m.get("name") or "")) or m.get("name")
        own.setdefault(key, []).append(m.get("name"))
    every = [p for r in news["releases"] for p in r["points"]]
    rows = []
    for key, names in own.items():
        mine = set(key) if isinstance(key, tuple) else set()
        named = [p for p in every if p["here"] and mine & set(families(p["title"]))]
        # un titolo generico conta se il testo nomina il modello; uno che ne nomina un altro no
        told = [p for p in every if p["here"] and not p["warn"] and not families(p["title"]) and mine & {*families(p['text']), *_only(families(p['section']))}]
        rows.append({"names": list(dict.fromkeys(names)), "titles": list(dict.fromkeys(p["title"] for p in [*(p for p in named if not p["warn"]), *told])),
                     "warn": [p["title"] for p in named if p["warn"]],
                     "params": [p["name"] for p in news["params"] if not p["families"] or mine & set(p["families"])]})
    here = {f for key in own if isinstance(key, tuple) for f in key}
    absent = [p["title"] for p in every if p["warn"] and p["here"] and families(p["title"]) and not here & set(families(p["title"]))]
    return {"rows": rows, "absent": absent, "gone": news["gone"],
            "general": sum(p["warn"] and p["here"] and not families(p["title"]) for p in every)}
