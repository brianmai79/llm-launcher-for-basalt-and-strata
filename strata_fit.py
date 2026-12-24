"""Gira con il Python di Strata: calcola la memoria con le sue funzioni. JSON da stdin a stdout.

Uso: python -B strata_fit.py <cartella control>
"""
import json
import sys

GIB = 1 << 30


def num(x):
    return f"{x:.1f}".replace(".", ",")


def newest(control):
    """La cartella di Control da usare: `strata update` mette la nuova altrove, e Strata passa a quella con questa stessa funzione."""
    sys.path.insert(0, control)
    try:
        import strata_cli
        from strata_cli import handover
        folder = handover.find_target(strata_cli.version())[0]
    except Exception:  # una regola cambiata: i calcoli con la versione dell'app valgono piu' di nessun calcolo
        folder = None
    if folder:
        sys.path.insert(0, str(folder))
        for name in [n for n in sys.modules if n.split(".")[0] in ("strata_cli", "strata_control")]:
            del sys.modules[name]
    return str(folder or control)


def known(name, names):
    """Il nome di build piu' lungo contenuto in `name`; None se nessuno. gguf_plan su un nome ignoto darebbe i numeri di un altro modello."""
    flat = name.lower().replace("_", "-")
    return max((n for n in names if n.lower().replace("_", "-") in flat), key=len, default=None)


def result(source, vram, ram, ssd, total, why, **more):
    share = ssd / total if total else 0
    v = "ok" if ssd < 0.05 else "lento" if share <= 0.65 else "no"
    return {"v": v, "vram": round(vram, 1), "ram": round(ram, 1), "ssd": round(ssd, 1), "table": 0, "missing": None, "why": why, "source": source, **more}


def spread(source, need, ram_need, reserve, card, ram, note):
    """need = memoria veloce richiesta, ram_need = RAM richiesta (riserva di sistema compresa)."""
    on_ssd = max(0.0, ram_need - ram)
    in_ram = ram_need - reserve - on_ssd
    why = (f"{num(on_ssd)} GiB letti dall'SSD: scheda e RAM non bastano." if on_ssd >= 0.05 else "Diviso tra scheda e RAM, niente letto dall'SSD.") + note
    return result(source, min(need, card), in_ram, on_ssd, need + in_ram + on_ssd, why, need_vram=round(need, 1), need_ram=round(ram_need, 1))


def chooses(i, q, card):
    """Per la prova: il drafter che Strata accende con "auto" e quanto pesa la cache a ogni contesto ammesso."""
    out = {}
    try:
        from strata_control import drafting
        out["auto_drafter"] = drafting.choice_of("auto", model_name=i["name"], family="qwen4-35b-a3b", backend="cuda", vram_mib=card * 1024)
        out["contexts"] = {str(c): round(q.kv_gib(c, kv=i.get("kv")), 1) for c in (q.CONTEXTS_STRATA if i.get("strata") else q.CONTEXTS)}
    except Exception:  # regole cambiate con un aggiornamento: il verdetto sulla memoria vale lo stesso
        pass
    return out


def qwen4(i, card, ram):
    from strata_control import qwen4_family as fam
    from strata_control import qwen4_fit as q
    ctx, kv, size = i.get("ctx"), i.get("kv"), i.get("bytes") or 0
    if i.get("strata"):
        build = known(i["name"], q.BUILD_BYTES)
        if not build or not size:
            return None
        need = q.main_vram_need_gib(build, ctx, True, True, False, kv) + (size - q.BUILD_BYTES[build]) / GIB
        # la regola di mode_of per i pacchetti .strata sul motore principale
        engine = q.MAIN_ENGINE_RAM_GIB[build] + q.OS_RESERVE_GIB
        same = size == q.BUILD_BYTES[build]
        return spread("motore" if same else "stima", need, max(0.0, need - card) + engine, q.OS_RESERVE_GIB, card, ram, "") | chooses(i, q, card)
    build = known(i["name"], q.GGUF_QUANT_NAMES)
    if build:
        need, ram_need, _ = q.gguf_plan(card, ram, ctx=ctx, kv=kv, build=build)
        return {**spread("motore", need, ram_need, q.OS_RESERVE_GIB, card, ram, ""), "kv_options": fam.kv_choices(build), "repo": fam.gguf_source(build)[0], **chooses(i, q, card)}
    if not size:
        return None
    # file di un altro autore: la stessa somma di gguf_plan con il peso del suo file e la sua tabella n-gram; senza tabella, quella di Strata
    need = (size + q.GGUF_MTP_BYTES) / GIB + q.kv_gib(ctx, kv=kv) + q.WORK_GIB
    ram_need = (i.get("ple") or q.GGUF_PLE_BYTES) / GIB + max(0.0, need - card) + q.OS_RESERVE_GIB
    return {**spread("stima", need, ram_need, q.OS_RESERVE_GIB, card, ram, " Stima dal peso del file."), **chooses(i, q, card)}


def nemochonk(i, card, ram):
    from strata_control import nemochonk_fit as n
    build = known(i["name"], ("Compact", "Balanced", "Ultra"))
    if not build:
        return None
    p = n.plan(build, [card], ram, **({"ctx": i["ctx"]} if i.get("ctx") else {}))
    ssd = p["ssd_gib"]
    why = f"{num(ssd)} GiB di esperti letti dall'SSD." if ssd >= 0.05 else "Diviso tra scheda e RAM, niente letto dall'SSD."
    return result("motore", min(p["vram_use_gib"], card), min(p["ram_use_gib"], ram), ssd, p["vram_use_gib"] + p["ram_use_gib"] + ssd, why)


def gguf_sizes(module):
    return {k: b["file_gb"] * 1e9 for k, b in module.BUILDS.items() if b["format"] == "gguf"}


def nearest(sizes, size):
    return min(sizes, key=lambda k: abs(sizes[k] - size))


def _compute(module, name, i, card, ram):
    if not name:
        return None
    c = {k: v * 1e9 / GIB for k, v in module.compute(name, card, ram, i.get("ctx")).items() if k in ("vram_gb", "ram_gb", "ssd_gb")}
    why = f"{num(c['ssd_gb'])} GiB letti dall'SSD." if c["ssd_gb"] >= 0.05 else "Niente letto dall'SSD."
    return result("motore", min(c["vram_gb"], card), min(c["ram_gb"], ram), c["ssd_gb"], sum(c.values()), why)


def inkling(i, card, ram):
    from strata_control import inkling_fit as f
    name, size = known(i["name"].replace("SQv2", "SQ"), f.build_names()), i.get("bytes")
    if i.get("strata") or not size or (name and round(f.BUILDS[name]["file_gb"], 1) == round(size / 1e9, 1)):
        return _compute(f, name, i, card, ram)
    # GGUF di un altro autore: come fa Strata, la taglia piu' vicina portata al peso vero del file
    from strata_control import custom_models
    with custom_models.temporary_build(f, name or nearest(gguf_sizes(f), size), size) as build:
        got = _compute(f, build, i, card, ram)
    return {**got, "source": "stima", "why": got["why"] + " Stima dal peso del file."}


def hy4(i, card, ram):
    from strata_control import hy4_fit as f
    return _compute(f, known(i["name"], f.build_names()), i, card, ram)


def flashnext(i, card, ram):
    from strata_control import gpu_fit as g
    if not i.get("bytes"):
        return None
    size = i["bytes"] / GIB
    f = g.fit(size, ram, card)
    if not f["known"]:
        return None
    why = f"{num(f['spill_gb'])} GiB letti dall'SSD. Stima dal peso del file." if f["spill_gb"] >= 0.05 else "Diviso tra scheda e RAM. Stima dal peso del file."
    return result("stima", min(f["vram_use_gb"], card), min(f["ram_use_gb"], ram), f["spill_gb"], size, why)


FAMILIES = {"qwen4": qwen4, "nemochonk": nemochonk, "inkling": inkling, "hy4": hy4, "flashnext": flashnext}


def one(i, card, ram):
    blank = {"v": "?", "vram": None, "ram": None, "ssd": None, "table": None, "missing": None, "source": "stima"}
    family = FAMILIES.get(i.get("family"))
    try:
        return (family and family(i, card, ram)) or {**blank, "why": "Strata non ha un calcolo di memoria per questo file."}
    except Exception as e:  # una firma cambiata con un aggiornamento non deve nascondere gli altri modelli
        return {**blank, "why": f"Il calcolo di Strata non ha risposto: {type(e).__name__}: {e}"}


NAMES = {"qwen4": "qwen4-35b-a3b", "nemochonk": "nemochonk", "inkling": "inkling-2-mini", "hy4": "hy4-flash"}


def match(i):
    """Famiglia e taglia di Strata per un file: quella nel nome, altrimenti la piu' vicina di peso. None se Strata non lo carica."""
    import setup
    name, size = i["name"].replace("SQv2", "SQ"), i.get("bytes") or 0
    if i.get("family") == "flashnext":
        family = "swift" if "swift" in (name + i["repo"]).lower() else "qwen"
        sizes = {k: v["download_gb"] * 1e9 for k, v in setup.MODELS.items() if family in (v.get("families") or ("qwen", "swift"))}
    elif i.get("family") in NAMES:
        family = NAMES[i["family"]]
        tables = (setup.HY4_FAMILIES, setup.INKLING_FAMILIES, setup.NEMOCHONK_FAMILIES, setup.QWEN4_FAMILIES)
        sizes = dict.fromkeys(setup.sizes_of_family(next(t[family] for t in tables if family in t)), 0)
        if family == "qwen4-35b-a3b":
            from strata_control import qwen4_family as q
            from strata_control import qwen4_fit
            native = dict(qwen4_fit.BUILD_BYTES)
            sizes = {k: v for k, v in native.items() if k in sizes} if i.get("strata") else \
                {k: q.GGUF_QUANTS.get(k, {}).get("shard1", (0, 0))[1] for k in sizes if k not in native and not k.startswith("UkisAI")}
        elif family == "inkling-2-mini" and not i.get("strata"):
            from strata_control import inkling_fit
            sizes = {k: v for k, v in gguf_sizes(inkling_fit).items() if k in sizes}
    else:
        return None
    weighed = {k: v for k, v in sizes.items() if v}
    model = known(name, sizes) or (nearest(weighed, size) if weighed and size else None)
    return model and {"family": family, "model": model}


def published(name, file, repo, path, pin, family):
    return {"how": "down", "name": name, "file": file, "repo": repo, "path": path, "bytes": pin[0], "sha256": pin[1], "family": family}


def drafter(i):
    """Il drafter che Strata usa con questo file: in = dentro il modello, down = un file in piu', make = lo scarica a pezzi e lo prepara, none = su questa scheda non lo usa, ? = non si sa."""
    got = match(i) or {}
    build, family = got.get("model"), got.get("family")
    if i.get("family") == "qwen4" and build:
        from strata_control import qwen4_family as fam
        from strata_control import qwen4_fit as q
        if not q.mtp_auto_on(i.get("vram"), False, build, i.get("gpu"), "cuda"):
            return {"how": "none"}
        if i.get("strata"):
            return published("MTP", fam.MTP_FILE, fam.HF_REPO, fam.REMOTE_NAMES.get(fam.MTP_FILE, fam.MTP_FILE), fam.FILES[fam.MTP_FILE], family)
        fetch = q.gguf_mtp_fetch_bytes(build)
        return {"how": "make", "name": "MTP", "bytes": fetch} if fetch else {"how": "in", "name": "MTP", "bytes": 0}
    if i.get("family") == "nemochonk" and i.get("strata"):
        from strata_control import nemochonk_family as n
        if not n.default_dmtp5("cuda", {"vendor": "nvidia", "name": i.get("gpu")}, vram_gib=i.get("vram")):
            return {"how": "none"}
        return published("DMTP 5", n.DMTP5_FILE, n.HF_REPO, n.DMTP5_FILE, n.FILES[n.DMTP5_FILE], family)
    if i.get("family") == "inkling" and build:
        from strata_control import inkling_family as k
        return published("DFlash 2", k.DFLASH2_FILE, k.DFLASH2_REPO, k.DFLASH2_Q_FILE, k.DFLASH2_Q_PIN, family)
    return {"how": "in", "name": "DFly 2", "bytes": 0} if i.get("family") == "hy4" else {"how": "?"}


if __name__ == "__main__":
    newest(sys.argv[1])
    ask = json.loads(sys.stdin.buffer.read())
    if "match" in ask:
        sys.stdout.buffer.write(json.dumps(match(ask["match"])).encode())
        sys.exit()
    if "drafter" in ask:
        try:
            got = drafter(ask["drafter"])
        except Exception:  # nomi cambiati con un aggiornamento: il modello si scarica lo stesso
            got = {"how": "?"}
        sys.stdout.buffer.write(json.dumps(got).encode())
        sys.exit()
    answers = {i["id"]: one(i, ask["vram"], ask["ram"]) for i in ask["items"]}
    sys.stdout.buffer.write(json.dumps(answers).encode())
