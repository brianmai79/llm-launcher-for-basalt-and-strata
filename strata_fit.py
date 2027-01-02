"""Gira con il Python di Strata: calcola la memoria con le sue funzioni. JSON da stdin a stdout.

Uso: python -B strata_fit.py <cartella control> [make <cartella> <build> <prima parte> <cartella dei profili>]
"""
import json
import os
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


def layer(i):
    """Dove va lo strato di bozza di un Qwen4 GGUF e da cosa si prepara: (build, cartella, prima parte del modello o ""). None se Strata non lo sa fare per questo file.

    Le versioni nella stessa cartella ne condividono uno, e Strata lo rifa' per l'ultima installata: a un'altra versione ne tocca uno in una cartella sua."""
    from pathlib import Path
    from strata_control import drafter_source
    from strata_control import qwen4_family as fam
    from strata_control import qwen4_fit as q
    build, args = known(i["name"], q.GGUF_QUANT_NAMES), i.get("args") or []
    if i.get("own"):  # l'autore non da' un drafter, e quello di un altro Qwen4 non e' il suo
        return None
    places = [Path(args[args.index(k) + 1]).parent for k in ("--native", "--ple-gguf") if k in args[:-1]]
    if i.get("strata") or not build or not places:
        return None
    if not fam.gguf_mtp_in_file(build):
        return build, places[0] / fam.gguf_mtp_rt_name(build), ""
    name = fam.gguf_files(build)["shard1"][0].rsplit("/", 1)[-1]
    first = next((p / name for p in places if (p / name).is_file()), "")
    if not first:
        return None
    rt = places[0] / fam.gguf_mtp_rt_name(build)
    if i.get("mtp") and Path(i["mtp"]).name == rt.name:
        rt = Path(i["mtp"])
    mark = first.with_name(name + ".done")  # come Strata: solo se il file del modello e' quello che lei conosce
    if drafter_source.state(rt, build) == "old" and mark.is_file() and fam.GGUF_QUANTS[build]["shard1"][2] in mark.read_text(encoding="utf-8", errors="replace"):
        rt = places[0] / f"drafter-{build}" / fam.gguf_mtp_rt_name(build)
    return build, rt, str(first)


def whole(rt):
    """Preparato fino in fondo: il segno di Strata arriva per ultimo, dense.bin per primo."""
    return (rt / "dense.bin").is_file() and (rt / ".strata-prepared.json").is_file()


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
        own, made = bool(i.get("strata")), layer(i)
        mtp = i.get("mtp") or (made and whole(made[1]) and str(made[1]))
        exe = drafting.installed_qwen4_engine_exe(i["name"], "cuda")
        here = drafting.qwen4_pack_ready(folder, exe)
        at = None if here else next((d for d in map(drafting.data_dir_of, i.get("near") or ()) if drafting.qwen4_pack_ready(d, exe)), None)
        return {"ready": {"mtp": bool(mtp) and fam.mtp_files_missing(mtp, gguf=not own, main=own and Path(mtp).is_dir()) is None,
                          "dflash2": here or bool(at), **({"at": str(drafting.qwen4_pack_path(at, exe, vram_mib=i.get("vram") and i["vram"] * 1024, backend="cuda"))} if at else {})}}
    except Exception:  # regole cambiate: decide il launcher dai file nominati nel profilo
        return {}


def qwen4(i, card, ram):
    from strata_control import qwen4_family as fam
    from strata_control import qwen4_fit as q
    ctx, kv, size, loop = i.get("ctx"), i.get("kv"), i.get("bytes") or 0, bool(i.get("loop"))
    mtp, where = i.get("drafter", True) and not loop, i.get("device")
    # la memoria riservata toglie alla scheda solo cio' che supera la parte che il motore lascia comunque libera su Windows
    card = max(0.0, card - max(0, (i.get("reserve") or 0) - (fam.wddm_reserve_floor_mib(card) or 512)) / 1024)
    if i.get("strata"):
        build = known(i["name"], q.BUILD_BYTES)
        if not build or not size:
            return None
        need = q.main_vram_need_gib(build, ctx, i.get("vision", True) and where != "cpu", mtp, loop, kv) + (size - q.BUILD_BYTES[build]) / GIB
        # la regola di mode_of per i pacchetti .strata sul motore principale
        engine = q.MAIN_ENGINE_RAM_GIB[build] + q.OS_RESERVE_GIB
        same = size == q.BUILD_BYTES[build]
        return spread("motore" if same else "stima", need, max(0.0, need - card) + engine, q.OS_RESERVE_GIB, card, ram, "") | chooses(i, q, card)
    build = known(i["name"], q.GGUF_QUANT_NAMES)
    eye = q.VISION_GPU_GIB if i.get("vision") and where == "gpu" else 0.0  # gguf_plan non conta il lettore di immagini
    if build:
        need, ram_need, _ = q.gguf_plan(max(0.0, card - eye), ram, ctx=ctx, kv=kv, build=build, mtp=mtp, loop=loop)
        need += eye
        return {**spread("motore", need, ram_need, q.OS_RESERVE_GIB, card, ram, ""), "kv_options": fam.kv_choices(build), "repo": fam.gguf_source(build)[0], **chooses(i, q, card)}
    if not size:
        return None
    # file di un altro autore: la stessa somma di gguf_plan con il peso del suo file e la tabella n-gram di Strata
    need = (size + q.GGUF_MTP_BYTES * mtp + q.LOOP_BYTES * loop) / GIB + q.kv_gib(ctx, kv=kv) + q.WORK_GIB + eye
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


def placed(source, vram, ram, ssd, card, have, fits, note=""):
    """Una ripartizione gia' fatta da Strata: se entra lo dice lei."""
    why = (f"{num(ssd)} GiB letti dall'SSD." if ssd >= 0.05 else "Niente letto dall'SSD.") + note
    why = why if fits else "Per Strata la scheda o la RAM di questo PC non bastano."
    return {**result(source, min(vram, card), min(ram, have), ssd, 0, why), "v": "no" if not fits else "lento" if ssd >= 0.05 else "ok"}


def ling(i, card, ram):
    from strata_control import ling32_fit as f
    p = f.plan(card, ram, ctx=i.get("ctx"), vision=i.get("vision", True), vision_device=i["device"] if i.get("device") in ("cpu", "gpu") else "auto", mtp="auto" if i.get("auto") else bool(i.get("drafter")), backend="cuda")
    return placed("motore", p["vram_total_planned"] / GIB, p["ram_total_planned"] / GIB, p["ssd_bytes"] / GIB, card, ram, p["ok"])


def deepseek(i, card, ram):
    from strata_control import dsv41_family as fam
    from strata_control import dsv41_fit as f
    build = known(i["name"], fam.ALL_BUILDS)
    if not build:
        return None
    ask = {"context": i.get("ctx") or fam.DEFAULT_CONTEXT, "dspark": bool(i.get("drafter")), "vision_mode": i["device"] if i.get("device") in ("cpu", "gpu") else None}
    p, row = f.plan(card, ram, build=build, **ask), f.fit_row(build, card, ram, vision=i.get("vision", True), **ask)
    near = (fam.DSPARK_GIB if p.dspark_mode == "on" else fam.DSPARK_TRUNK_GIB) if p.use_dspark else 0.0  # fit_row non mette nel conto il drafter
    at = row["placement"]
    return placed("motore", at["vram_gb"] + near, at["ram_gb"] + (fam.DSPARK_GIB - near if p.use_dspark else 0.0), at["ssd_gb"], card, ram, row["feasible"])


CELL = {"fp16": 2, "q8_0": 34 / 32, "q5_0": 22 / 32, "q4_1": 20 / 32, "nvfp4": 9 / 16, "q4_0": 18 / 32}  # byte per numero nella cache del contesto


def glimmer(i, card, ram):
    from strata_control import glimmer_family as fam
    from strata_control import glimmer_fit as f
    build = known(i["name"], fam.MODEL_FILES)
    if not build:
        return None
    ctx = i.get("ctx") or fam.DEFAULT_CONTEXT
    row = f.fit_row(build, card, ram, context=ctx, vision=i.get("vision", True), vision_mode=i["device"] if i.get("device") in ("cpu", "gpu") else None, draft=bool(i.get("drafter")), kv=i.get("kv"))
    # Strata conta i pesi e non la cache del contesto: si aggiunge dalla forma del modello
    cache = (ctx * fam.GLOBAL_LAYERS + min(ctx, fam.SLIDING_WINDOW) * fam.LOCAL_LAYERS) * 2 * fam.KV_HEADS * fam.HEAD_DIM * CELL.get(row["kv"], 2) / GIB
    at, room = row["placement"], max(0.0, card - 0.94)  # la parte di scheda che anche fit_row lascia libera
    over = max(0.0, at["vram_gb"] + cache - room)
    used = at["ram_gb"] + over
    return placed("stima", at["vram_gb"] + cache - over, used, 0.0, card, ram, row["feasible"] and used <= max(0.0, ram - 6.0))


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


FAMILIES = {"qwen4": qwen4, "nemochonk": nemochonk, "inkling": inkling, "hy4": hy4, "flashnext": flashnext, "ling": ling, "deepseek": deepseek, "glimmer": glimmer}


def one(i, card, ram):
    blank = {"v": "?", "vram": None, "ram": None, "ssd": None, "table": None, "missing": None, "source": "stima"}
    family = FAMILIES.get(i.get("family"))
    try:
        got = (family and family(i, card, ram)) or {**blank, "why": "Strata non ha un calcolo di memoria per questo file."}
        return got | ({"extras": extras({**i, "vram": card})} if i.get("args") else {}) | (ready({**i, "vram": card}, i["family"] == "qwen4") if i.get("args") and i.get("family") in ("qwen4", "flashnext") else {})
    except Exception as e:  # una firma cambiata con un aggiornamento non deve nascondere gli altri modelli
        return {**blank, "why": f"Il calcolo di Strata non ha risposto: {type(e).__name__}: {e}"}


EYES = "Lettore di immagini"


def eyes(i):
    """Dove questa versione di Strata mette il lettore di immagini se non lo scegli tu; None se non lo dice."""
    try:
        if i["family"] == "nemochonk":
            from strata_control import nemochonk_fit as n
            from strata_control import nemochonk_family as fam
            return n.vision_device(None, i["vram"], build=known(i["name"], fam.ALL_BUILDS))
        from strata_control import dsv41_family, glimmer_family
        return {"glimmer": glimmer_family, "deepseek": dsv41_family}[i["family"]].vision_device(i["vram"])
    except Exception:  # prima della 0.2.47 alcune non c'erano
        return None


def extras(i):
    """I file che si possono aggiungere a un modello installato, con la dimensione e l'impronta che dichiara Strata."""
    def pin(name, file, repo, path, bytes_sha, **more):
        return {"name": name, "file": file, "repo": repo, "path": path, "bytes": bytes_sha[0], "sha256": bytes_sha[1], **more}
    try:
        if i["family"] == "qwen4":
            from strata_control import qwen4_family as fam
            files = {"loop": ("Loop", fam.LOOP_FILE), **({"drafting": ("MTP", fam.MTP_FILE)} if i.get("strata") else {})}
            got = {k: pin(name, f, fam.HF_REPO, fam.REMOTE_NAMES.get(f, f), fam.FILES[f]) for k, (name, f) in files.items()}
            if made := layer(i):
                from strata_control import drafter_source
                from strata_control import qwen4_fit as q
                build, rt, first = made
                mine = bool(i.get("mtp")) and rt.parent.name == f"drafter-{build}"
                done = whole(rt) and not (mine and drafter_source.state(rt, build) == "old")
                load = q.gguf_mtp_fetch_bytes(build)
                got["drafting"] = {"name": "MTP", "file": rt.name, "folder": str(rt.parent), "make": [build, first], "bytes": load, "room": load + 2 * q.gguf_mtp_bytes(build), "size": q.gguf_mtp_bytes(build), **({"mine": True} if mine else {}), **({"at": str(rt)} if done else {})}
            return got
        if i["family"] == "nemochonk":
            from strata_control import nemochonk_family as n
            advised = n.default_dmtp5("cuda", {"vendor": "nvidia", "name": i.get("gpu")}, vram_gib=i.get("vram"))
            return {"drafting": pin("DMTP 5", n.DMTP5_FILE, n.HF_REPO, n.DMTP5_FILE, n.FILES[n.DMTP5_FILE], advised=advised), "vision": pin(EYES, n.VISION_FILE, n.HF_REPO, n.VISION_FILE, n.FILES[n.VISION_FILE], where=eyes(i))}
        if i["family"] == "inkling":
            from strata_control import inkling_family as k
            return {"drafting": pin("DFlash 2", k.DFLASH2_FILE, k.DFLASH2_REPO, k.DFLASH2_Q_FILE, k.DFLASH2_Q_PIN)}
        if i["family"] == "ling":
            from strata_control import ling32_family as l
            return {"drafting": pin("MTP", l.MTP_FILE, "strata-engine/Ling-3.2-Air-Strata", l.MTP_FILE, l.MTP_PINS[l.MTP_FILE])}
        if i["family"] == "glimmer":
            from strata_control import glimmer_family as g
            return {"drafting": pin("DFlash 2", g.DFLASH_FILE, g.gsq_repo(), g.DFLASH_FILE, g.pin_of(g.DFLASH_FILE), revision=g.gsq_revision()),
                    "vision": pin(EYES, g.MMPROJ_FILE, g.gsq_repo(), g.MMPROJ_FILE, g.pin_of(g.MMPROJ_FILE), revision=g.gsq_revision(), where=eyes(i))}
        if i["family"] == "deepseek":  # di questo Strata dichiara solo la dimensione: l'impronta si legge dalla pagina prima di scaricare
            from strata_control import dsv41_family as v
            return {"drafting": pin("DSpark 3", v.DSPARK_FILE, v.gsq_repo(), v.DSPARK_FILE, (v.DSPARK_BYTES, None), revision=v.gsq_revision()),
                    "vision": pin(EYES, v.MMPROJ_FILE, v.gsq_repo(), v.MMPROJ_FILE, (v.VISION_BYTES, v.VISION_SHA256), revision=v.gsq_revision(), where=eyes(i))}
    except Exception:  # nomi cambiati con un aggiornamento: si aggiungono dall'app di Strata
        pass
    return {}


ALONE = ("hy4flash", "inkling2_loop", "ling32", "nemochonk", "muse-glimmer", "deepseek41")  # le famiglie a cui Strata non applica le regolazioni salvate


ASKED = ("hy4flash", "inkling2_loop", "ling32")  # per queste Strata chiede al programma del motore se sa usare visione e drafter


def start(cfg):
    """Gli argomenti con cui Strata avvierebbe il motore. Quello che dice intanto va altrove: stdout e' la risposta."""
    import contextlib
    import io
    with contextlib.redirect_stdout(io.StringIO()):
        from serve import server
        for step in ("split_joined_args", "apply_saved_tuning", "lift_reasoning_effort_arg", "apply_vision_defaults", "vision_policy"):  # i passi di serve prima dell'avvio, nel suo ordine
            if hasattr(server, step) and (step != "apply_saved_tuning" or cfg.get("arch") not in ALONE):
                cfg = getattr(server, step)(cfg) or cfg
        exe = None
        if cfg.get("arch") in ASKED:
            try:
                exe = server.with_component_engine(cfg).get("exe")
                exe = exe if exe and os.path.isfile(exe) else None
            except (Exception, SystemExit):  # motore non installato: gli argomenti escono senza quelle due voci, e la pagina lo dice
                pass
        return {"args": [str(a) for a in server.engine_args(cfg, exe)], "bare": cfg.get("arch") in ASKED and not exe}


def make(folder, build, first, install):
    """Lo strato di bozza di un Qwen4 GGUF, preparato dalle funzioni dell'installer di Strata come fa la sua app. 0 se c'e'."""
    from pathlib import Path
    os.environ.update(STRATA_CONTROL_INSTALL="1", STRATA_INSTALL_DIR=install)  # come la sua app: solo i suoi strumenti
    import setup
    return 0 if (setup.qwen4_gguf_file_mtp_rt(Path(folder), build, Path(first)) if first else setup.qwen4_gguf_mtp_rt(Path(folder), build)) else 1


def prepare(raw, out):
    """I file del tokenizer come li pubblica Hugging Face, nella forma che legge il server di Strata: la scrive in <out>/tokenizer il suo stesso strumento.
    Accanto, l'ordine di partenza degli esperti: senza, un pacchetto gia' pronto non si avvia."""
    from strata_control import qwen4_family as fam
    sys.path.insert(0, os.path.join(sys.path[0], "tools"))
    import strata_tokenizer
    strata_tokenizer.extract_hf(raw, out, pre="qwen4")  # Strata qui metterebbe qwen35: divide in modo diverso alcune parole cinesi e russe
    fam.write_uniform_profile(os.path.join(out, fam.GGUF_PROFILE_FILE))


def companions():
    """La tabella n-gram e il lettore di immagini di un Qwen4 qualsiasi, i piu' leggeri tra quelli che Strata scarica."""
    from strata_control import qwen4_family as fam
    pins = [fam.gguf_files(b) for b in fam.GGUF_BUILDS]
    got = {k: min((p[role] for p in pins if p[role][1] and p[role][2]), key=lambda p: p[1]) for k, role in (("table", "shard2"), ("vision", "mmproj"))}
    at = {s[0]: s[3] for s in fam.GGUF_PLE_SHARDS.values()}  # nel repository la tabella sta in una sottocartella
    return {k: {"repo": fam.GGUF_REPO, "path": at.get(p[0], p[0]), "name": p[0].rsplit("/", 1)[-1], "bytes": p[1], "sha256": p[2]} for k, p in got.items()}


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
    if sys.argv[2:3] == ["make"]:
        sys.exit(make(*sys.argv[3:]))
    if sys.argv[2:3] == ["prepare"]:
        sys.exit(prepare(*sys.argv[3:]))
    if sys.argv[2:3] == ["companions"]:
        sys.stdout.buffer.write(json.dumps(companions()).encode())
        sys.exit()
    ask = json.loads(sys.stdin.buffer.read())
    if "start" in ask:
        sys.stdout.buffer.write(json.dumps(start(ask["start"])).encode())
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
