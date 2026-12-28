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


def ready(i, qwen4):
    """Quali drafter partono con questo profilo: i loro file ci sono e il motore li legge."""
    try:
        from strata_control import drafting
        args = i["args"]
        folder = drafting.data_dir_of(args)
        if not qwen4:
            return {"ready": {"mtp": drafting.mtp_ready(args) is True, "dflash2": drafting.drafter_ready(folder, i["name"], "cuda")}}
        from pathlib import Path
        from strata_control import qwen4_family as fam
        mtp, own = i.get("mtp"), bool(i.get("strata"))
        return {"ready": {"mtp": bool(mtp) and fam.mtp_files_missing(mtp, gguf=not own, main=own and Path(mtp).is_dir()) is None,
                          "dflash2": drafting.qwen4_pack_ready(folder, drafting.installed_qwen4_engine_exe(i["name"], "cuda"))}}
    except Exception:  # regole cambiate: decide il launcher dai file nominati nel profilo
        return {}


def qwen4(i, card, ram):
    from strata_control import qwen4_family as fam
    from strata_control import qwen4_fit as q
    ctx, kv, size, loop = i.get("ctx"), i.get("kv"), i.get("bytes") or 0, bool(i.get("loop"))
    mtp = i.get("drafter", True) and not loop
    if i.get("strata"):
        build = known(i["name"], q.BUILD_BYTES)
        if not build or not size:
            return None
        need = q.main_vram_need_gib(build, ctx, i.get("vision", True), mtp, loop, kv) + (size - q.BUILD_BYTES[build]) / GIB
        # la regola di mode_of per i pacchetti .strata sul motore principale
        engine = q.MAIN_ENGINE_RAM_GIB[build] + q.OS_RESERVE_GIB
        same = size == q.BUILD_BYTES[build]
        return spread("motore" if same else "stima", need, max(0.0, need - card) + engine, q.OS_RESERVE_GIB, card, ram, "") | chooses(i, q, card)
    build = known(i["name"], q.GGUF_QUANT_NAMES)
    if build:
        need, ram_need, _ = q.gguf_plan(card, ram, ctx=ctx, kv=kv, build=build, mtp=mtp, loop=loop)
        return {**spread("motore", need, ram_need, q.OS_RESERVE_GIB, card, ram, ""), "kv_options": fam.kv_choices(build), "repo": fam.gguf_source(build)[0], **chooses(i, q, card)}
    if not size:
        return None
    # file di un altro autore: la stessa somma di gguf_plan con il peso del suo file e la tabella n-gram di Strata
    need = (size + q.GGUF_MTP_BYTES * mtp + q.LOOP_BYTES * loop) / GIB + q.kv_gib(ctx, kv=kv) + q.WORK_GIB
    ram_need = q.GGUF_PLE_BYTES / GIB + max(0.0, need - card) + q.OS_RESERVE_GIB
    return {**spread("stima", need, ram_need, q.OS_RESERVE_GIB, card, ram, " Stima dal peso del file."), **chooses(i, q, card)}


def nemochonk(i, card, ram):
    from strata_control import nemochonk_family as fam
    from strata_control import nemochonk_fit as n
    build = known(i["name"], (*fam.ALL_BUILDS, "Balanced"))
    if not build:
        return None
    ctx, work = i.get("ctx") or n.DEFAULT_CONTEXT, bool(i.get("work"))
    p = n.plan(build, [card], ram, ctx=ctx, vision=i.get("vision", True), dmtp5=bool(i.get("drafter")), vision_device_choice=i["device"] if i.get("device") in ("cpu", "gpu") else None,
               **({"card": {"name": i.get("gpu"), "vram_gb": card}} if i.get("drafter") else {}),  # con la scheda Strata conta il drafter anche quando e' spento
               **({"profile": "work", "vram_reserve_gib": fam.vram_reserve_mib("work", card) / 1024} if work else {}))
    ssd = p["ssd_gib"]
    why = f"{num(ssd)} GiB di esperti letti dall'SSD." if ssd >= 0.05 else "Diviso tra scheda e RAM, niente letto dall'SSD."
    contexts = {str(c): round(n.kv_gib(c, dmtp5=bool(i.get("drafter"))), 1) for c in n.CONTEXTS}
    return result("motore", min(p["vram_use_gib"], card), min(p["ram_use_gib"], ram), ssd, p["vram_use_gib"] + p["ram_use_gib"] + ssd, why, contexts=contexts)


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


def flash_drafter(i, card):
    try:
        from strata_control import drafting
        return {"auto_drafter": drafting.choice_of("auto", model_name=i["name"], family=i.get("catalog"), backend="cuda", vram_mib=card * 1024)}
    except Exception:
        return {}


def flashnext(i, card, ram):
    from strata_control import gpu_fit as g
    if not i.get("bytes"):
        return None
    size = i["bytes"] / GIB
    f = g.fit(size, ram, card)
    if not f["known"]:
        return None
    why = f"{num(f['spill_gb'])} GiB letti dall'SSD. Stima dal peso del file." if f["spill_gb"] >= 0.05 else "Diviso tra scheda e RAM. Stima dal peso del file."
    return result("stima", min(f["vram_use_gb"], card), min(f["ram_use_gb"], ram), f["spill_gb"], size, why) | flash_drafter(i, card)


FAMILIES = {"qwen4": qwen4, "nemochonk": nemochonk, "inkling": inkling, "hy4": hy4, "flashnext": flashnext}


def one(i, card, ram):
    blank = {"v": "?", "vram": None, "ram": None, "ssd": None, "table": None, "missing": None, "source": "stima"}
    family = FAMILIES.get(i.get("family"))
    try:
        got = (family and family(i, card, ram)) or {**blank, "why": "Strata non ha un calcolo di memoria per questo file."}
        return got | ({"extras": extras({**i, "vram": card})} if i.get("args") else {}) | (ready(i, i["family"] == "qwen4") if i.get("args") and i.get("family") in ("qwen4", "flashnext") else {})
    except Exception as e:  # una firma cambiata con un aggiornamento non deve nascondere gli altri modelli
        return {**blank, "why": f"Il calcolo di Strata non ha risposto: {type(e).__name__}: {e}"}


def extras(i):
    """I file che si possono aggiungere a un modello installato: solo quelli di cui Strata dichiara dimensione e impronta."""
    def pin(name, file, repo, path, bytes_sha, **more):
        return {"name": name, "file": file, "repo": repo, "path": path, "bytes": bytes_sha[0], "sha256": bytes_sha[1], **more}
    try:
        if i["family"] == "qwen4":
            from strata_control import qwen4_family as fam
            files = {"loop": ("Loop", fam.LOOP_FILE), **({"drafting": ("MTP", fam.MTP_FILE)} if i.get("strata") else {})}
            return {k: pin(name, f, fam.HF_REPO, fam.REMOTE_NAMES.get(f, f), fam.FILES[f]) for k, (name, f) in files.items()}
        if i["family"] == "nemochonk":
            from strata_control import nemochonk_family as n
            advised = n.default_dmtp5("cuda", {"vendor": "nvidia", "name": i.get("gpu")}, vram_gib=i.get("vram"))
            return {"drafting": pin("DMTP 5", n.DMTP5_FILE, n.HF_REPO, n.DMTP5_FILE, n.FILES[n.DMTP5_FILE], advised=advised)}
        if i["family"] == "inkling":
            from strata_control import inkling_family as k
            return {"drafting": pin("DFlash 2", k.DFLASH2_FILE, k.DFLASH2_REPO, k.DFLASH2_Q_FILE, k.DFLASH2_Q_PIN)}
    except Exception:  # nomi cambiati con un aggiornamento: si aggiungono dall'app di Strata
        pass
    return {}


ALONE = ("hy4flash", "inkling2_loop", "ling32", "nemochonk", "muse-glimmer", "deepseek41")  # le famiglie a cui Strata non applica le regolazioni salvate


def start(cfg):
    """Gli argomenti con cui Strata avvierebbe il motore. Quello che dice intanto va altrove: stdout e' la risposta."""
    import contextlib
    import io
    with contextlib.redirect_stdout(io.StringIO()):
        from serve import server
        for step in ("split_joined_args", "apply_saved_tuning", "lift_reasoning_effort_arg", "apply_vision_defaults", "vision_policy"):  # i passi di serve prima dell'avvio, nel suo ordine
            if hasattr(server, step) and (step != "apply_saved_tuning" or cfg.get("arch") not in ALONE):
                cfg = getattr(server, step)(cfg) or cfg
        return [str(a) for a in server.engine_args(cfg, None)]


def published(name, file, repo, path, pin, family):
    return {"how": "down", "name": name, "file": file, "repo": repo, "path": path, "bytes": pin[0], "sha256": pin[1], "family": family}


def drafter(i):
    """Il drafter che Strata usa con questo file: in = dentro il modello, down = un file in piu', make = lo scarica a pezzi e lo prepara, none = su questa scheda non lo usa, ? = non si sa."""
    build, family = i["model"], i["family"]
    if family == "qwen4-35b-a3b":
        from strata_control import qwen4_family as fam
        from strata_control import qwen4_fit as q
        if not q.mtp_auto_on(i.get("vram"), False, build, i.get("gpu"), "cuda"):
            return {"how": "none"}
        if i.get("strata"):
            return published("MTP", fam.MTP_FILE, fam.HF_REPO, fam.REMOTE_NAMES.get(fam.MTP_FILE, fam.MTP_FILE), fam.FILES[fam.MTP_FILE], family)
        fetch = q.gguf_mtp_fetch_bytes(build)
        return {"how": "make", "name": "MTP", "bytes": fetch} if fetch else {"how": "in", "name": "MTP", "bytes": 0}
    if family == "nemochonk":
        from strata_control import nemochonk_family as n
        if not n.default_dmtp5("cuda", {"vendor": "nvidia", "name": i.get("gpu")}, vram_gib=i.get("vram")):
            return {"how": "none"}
        return published("DMTP 5", n.DMTP5_FILE, n.HF_REPO, n.DMTP5_FILE, n.FILES[n.DMTP5_FILE], family)
    if family == "inkling-2-mini":
        from strata_control import inkling_family as k
        return published("DFlash 2", k.DFLASH2_FILE, k.DFLASH2_REPO, k.DFLASH2_Q_FILE, k.DFLASH2_Q_PIN, family)
    if family == "ling-3.2-air":
        from strata_control import ling32_family as l
        from strata_control import ling32_fit
        if not ling32_fit.mtp_wanted(None, default_on=l.DEFAULT_MTP, vram_gib=i.get("vram")):
            return {"how": "none"}
        return {"how": "down", "name": "MTP", "file": l.MTP_FILE, "bytes": l.MTP_PINS[l.MTP_FILE][0], "family": family}
    if family == "glimmer":
        from strata_control import glimmer_family as g
        from strata_control import glimmer_fit
        if not glimmer_fit.plan(i["vram"], i["ram"], build=build).use_dflash:
            return {"how": "none"}
        return {"how": "down", "name": "DFlash 2", "file": g.DFLASH_FILE, "bytes": g.FILE_BYTES[g.DFLASH_FILE], "family": family}
    if family == "deepseek41":
        from strata_control import dsv41_family as v
        from strata_control import dsv41_fit
        if not dsv41_fit.plan(i["vram"], i["ram"], build=build).use_dspark:
            return {"how": "none"}
        return {"how": "down", "name": "DSpark 3", "file": v.DSPARK_FILE, "bytes": v.DSPARK_BYTES, "family": family, "included": False}
    if family == "hy4-flash":
        return {"how": "in", "name": "DFly 2" if i.get("strata") else "MTP", "bytes": 0}
    if family in ("qwen36", "ornith"):
        return {"how": "in", "name": "MTP", "bytes": 0}
    if family in ("qwen", "unsloth", "coder", "gyro", "swift", "nvfp4"):  # Flash-Next: DFlash 2, o lo strato MTP preso a pezzi
        from strata_control import discovery, drafting
        if drafting.choice_of("auto", model_name=f"{family}-{build}", family=family, backend="cuda", vram_mib=i["vram"] * 1024) == "dflash2":
            return {"how": "down", "name": "DFlash 2", "bytes": round(drafting.DOWNLOAD_GB * 1e9), "included": False}
        return {"how": "make", "name": "MTP", "bytes": round(discovery.MTP_FETCH_GB * 1e9), "included": False}
    return {"how": "?"}


if __name__ == "__main__":
    newest(sys.argv[1])
    ask = json.loads(sys.stdin.buffer.read())
    if "start" in ask:
        sys.stdout.buffer.write(json.dumps({"args": start(ask["start"])}).encode())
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
