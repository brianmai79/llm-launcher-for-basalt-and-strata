"""Cosa e' cambiato dall'ultima volta: versioni, default, modelli, file, profili, scheda. Confronta due fotografie {area: {voce: valore}}."""
import json
from pathlib import Path

KEEP = 100


def _known(area):
    return {k: v for k, v in area.items() if v is not None}


def compare(old, new):
    out = []
    for area, then in old.items():
        now = _known(new.get(area) or {})
        if not now:  # illeggibile adesso: non vuol dire che sia sparito tutto
            continue
        for k in sorted({*then, *now}):
            if k not in now:
                if k not in (new[area] or {}):
                    out.append(f"{area}, {k}: non c'è più")
            elif k not in then:
                out.append(f"{area}, {k}: nuovo")
            elif then[k] != now[k]:
                short = all(isinstance(v, str) and 0 < len(v) <= 40 for v in (then[k], now[k]))
                out.append(f"{area}, {k}: {then[k]} → {now[k]}" if short else f"{area}, {k}: aggiornato")
    return out


def load(file):
    try:
        saved = json.loads(Path(file).read_text(encoding="utf-8"))
        return saved["snapshot"], saved["events"]
    except (OSError, ValueError, KeyError, TypeError):
        return {}, []


def record(file, snapshot, date):
    """Salva la fotografia e restituisce i cambiamenti, dal piu' recente."""
    old, events = load(file)
    events = ([{"date": date, "text": t} for t in compare(old, snapshot)] + events)[:KEEP]
    merged = dict(old)
    for area, values in snapshot.items():
        now = _known(values or {})
        if now:  # le voci illeggibili tengono l'ultimo valore noto
            merged[area] = {**now, **{k: old[area][k] for k in values if values[k] is None and k in old.get(area, {})}}
    tmp = Path(file).with_suffix(".tmp")
    tmp.write_text(json.dumps({"snapshot": merged, "events": events}, ensure_ascii=False), encoding="utf-8")
    tmp.replace(file)
    return events
