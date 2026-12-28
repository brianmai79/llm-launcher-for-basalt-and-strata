"""Storico delle prove e confronto tra combinazioni."""
import json
import time
from pathlib import Path

RUNS = 3
ORDER = ("dmtp", "on", "dflash2", "mtp", "profilo", "off")


def speed(runs):
    short = [round(x) if x >= 20 else round(x, 1) for x in runs]
    mean = sum(runs) / len(runs)
    return {"mean": round(mean) if mean >= 20 else round(mean, 1), "min": min(short), "max": max(short), "runs": short}


def speeds(tests, wanted):
    """{nome: velocita'} dai giri di ogni prova; con un giro in meno la prova non vale."""
    for name in wanted:
        if len(tests.get(name, [])) < RUNS:
            raise ValueError(f"prova incompleta. {name}: {len(tests.get(name, []))} giri su {RUNS}")
    return {name: speed(tests[name]) for name in wanted}


def load(file):
    try:
        got = json.loads(Path(file).read_text(encoding="utf-8"))
        return got if isinstance(got, list) else []
    except (OSError, ValueError):
        return []


def add(file, row):
    file, old = Path(file), load(file)
    if not old and file.is_file():  # illeggibile: ogni riga e' costata minuti, si mette da parte
        file.replace(file.with_name("history-rovinato.json"))
    tmp = file.with_suffix(".tmp")
    tmp.write_text(json.dumps([*old, row], ensure_ascii=False, indent=1), encoding="utf-8")
    for left in range(20, -1, -1):  # Windows non sostituisce un file mentre la pagina lo legge
        try:
            return tmp.replace(file)
        except PermissionError:
            if not left:
                raise
            time.sleep(0.1)


def compare(rows, vision, test):
    """Le combinazioni provate nelle stesse condizioni dell'ultima. best solo se il suo giro piu' lento batte il piu' veloce di ogni altra; se no tie dice quali si sovrappongono.
    Lo stesso drafter alla pari su piu' contesti vince con il contesto piu' grande; even sono gli altri."""
    rows = sorted((r for r in rows if r.get("drafter") and r["vision"] == vision and test in r["speeds"]), key=lambda r: r["date"])
    if not rows:
        return None
    last = rows[-1]
    params = lambda r: {**(last.get("profile") or {}), **{k: v for k, v in r["params"].items() if k != "vision-mode"}}  # una voce che allora non c'era vale come nel profilo; vision-mode adesso e' dentro vision
    same = lambda r: all(r[k] == last[k] for k in ("engine", "model", "version", "bytes")) and params(r) == params(last) and r.get("engine_version") == last.get("engine_version") and abs((r["watt"] or 0) - (last["watt"] or 0)) <= 0.1 * (last["watt"] or 0)
    cells = {f"{r['drafter']}|{r['context']}": {**r["speeds"][test], **{k: r[k] for k in ("drafter", "context", "quality", "date")}, "name": r.get("name") or r["drafter"]} for r in rows if same(r)}
    right = lambda c: (c["quality"] or {}).get("right")
    top_right = max((right(c) for c in cells.values() if right(c) is not None), default=0)
    good = sorted((c for c in cells.values() if right(c) is None or right(c) > top_right - 2), key=lambda c: -c["mean"])
    tie = [c for c in good if c["max"] >= good[0]["min"]]
    rest = max((c["max"] for c in good if c not in tie), default=None)  # il piu' veloce degli altri
    best = max((c for c in tie if c["min"] > rest), key=lambda c: c["context"]) if rest is not None and len({c["drafter"] for c in tie}) == 1 else None
    return {"drafters": sorted({c["drafter"] for c in cells.values()}, key=ORDER.index), "contexts": sorted({c["context"] for c in cells.values()}), "cells": cells,
            "best": best, "even": sorted(c["context"] for c in tie if c is not best) if best else [], "tie": tie if len(tie) > 1 and not best else [],
            "wrong": [c for c in cells.values() if c not in good], "version": last["version"], "watt": last["watt"], "date": last["date"]}
