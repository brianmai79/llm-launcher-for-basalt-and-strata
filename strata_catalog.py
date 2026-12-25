"""Gira con il Python di Strata: l'elenco dei suoi modelli, fatto dalla stessa funzione che usa la sua app. JSON da stdin a stdout.

Uso: python -B strata_catalog.py <cartella control> <cartella vuota>
"""
import importlib
import importlib.util
import json
import os
import re
import sys
from pathlib import Path

import strata_fit

HUB = re.compile(r"huggingface\.co/([\w.-]+/[\w.-]+)/resolve/[^/]+/(.+)")
# famiglia di Strata -> nome del suo modulo; delle altre l'indirizzo e' in setup.py
MODULES = {"hy4-flash": "hy4", "inkling-2-mini": "inkling", "ling-3.2-air": "ling32", "nemochonk": "nemochonk", "qwen4-35b-a3b": "qwen4", "glimmer": "glimmer", "deepseek41": "dsv41"}
FIT = {"qwen4-35b-a3b": "qwen4", "qwen": "flashnext", "swift": "flashnext", "coder": "flashnext", "unsloth": "flashnext", "gyro": "flashnext"}


def url(S, family, model, name):
    """Da dove Strata scarica questo file."""
    if family == "hy4-flash":
        from strata_control import hy4_gguf
        if hy4_gguf.is_build(model):
            return hy4_gguf.url_of(name)
    if family in MODULES:
        m = importlib.import_module(f"strata_control.{MODULES[family]}_family")
        if family == "qwen4-35b-a3b" and m.is_gguf_build(model):
            role = next(r for r, f in m.gguf_files(model).items() if f[0].rsplit("/", 1)[-1] == name)
            repo, revision = m.gguf_source(model, role)
            return f"https://huggingface.co/{repo}/resolve/{revision}/{m.gguf_remote(model)[role]}"
        if family == "glimmer":
            repo, revision, file = m.build_repo(model)
            return f"https://huggingface.co/{repo}/resolve/{revision}/{file}"
        if family == "deepseek41":
            return m.urls_for(name)[0]
        find = getattr(m, "sources_for_file", None) or getattr(m, "sources_for", None) or (lambda _: m.sources())
        return m.urls_for(name, find(name)[0])[0]
    if family in (getattr(S, "OWN_PATH_FAMILIES", None) or {}):
        return S.OWN_PATH_FAMILIES[family]["hf"].format(q=model) + name
    return S.model_hf(S.FAMILIES[family], model) + name


def files(mcp, S, family, model):
    """I file del modello: nome, byte, repository e percorso su Hugging Face. Senza cio' che non si riesce a sapere."""
    ready = (getattr(S, "MODELS", None) or {}).get(model, {}).get("repo") if family in S.FAMILIES else None
    out = []
    for f in mcp.expected_files(S, family, model, Path("m"), False):
        path, size, repo, remote = Path(f["path"]), f["bytes"], None, None
        try:
            if ready:
                repo, remote = ready, path.relative_to(Path("m") / ready.replace("/", "--")).as_posix()
            else:
                at = url(S, family, model, path.name)
                if got := HUB.search(at):
                    repo, remote = got.groups()
                size = size or S.file_pin(at)[0]
        except Exception:  # una tabella spostata da un aggiornamento: il modello resta in elenco, senza il link
            pass
        if f["role"] == "model":
            out.append({"path": remote or path.name, "name": path.name, "dir": path.parent.relative_to("m").as_posix(), "bytes": size or 0, "repo": repo})
    return out


def split(family, s, card, ram, size):
    """Come si divide tra scheda, RAM e SSD: il posto calcolato da Strata, o la stima che il launcher fa con le sue funzioni."""
    if family in FIT:
        strata = s["model"] in ("Compact", "Balanced", "Ultra")
        name = s["model"]
        if strata and family == "qwen4-35b-a3b":
            from strata_control import qwen4_fit
            size = qwen4_fit.BUILD_BYTES.get(name)
        got = strata_fit.one({"name": name, "family": FIT[family], "bytes": size, "strata": strata, "ctx": 131072 if family == "qwen4-35b-a3b" else None, "kv": None}, card, ram)
        return got if got["vram"] is not None else None
    p = next((v["placement"] for v in s.values() if isinstance(v, dict) and isinstance(v.get("placement"), dict)), None)
    if not p:
        return None
    ssd = p.get("ssd_gb") or 0
    why = f"{strata_fit.num(ssd)} GiB letti dall'SSD." if ssd >= 0.05 else "Niente letto dall'SSD."
    return strata_fit.result("motore", min(p["vram_gb"], card), min(p["ram_gb"], ram), ssd, 0, why)


def fit(family, s, card, ram, size):
    """Il giudizio e' quello che mostra l'app di Strata; la divisione della memoria la completa."""
    v = {"fits": "ok", "may run slower": "lento"}.get(s["on_this_pc"], "?")
    try:
        got = split(family, s, card, ram, size) if card and ram else None
    except Exception:  # una firma cambiata: il giudizio di Strata vale da solo
        got = None
    blank = {"vram": None, "ram": None, "ssd": None, "table": None, "missing": None, "source": "motore"}
    why = {"ok": "Per Strata entra in questo PC.", "lento": "Per Strata su questo PC può andare lento.", "?": "Strata non dà un giudizio per questo PC."}[v]
    return {**(got or {**blank, "why": why}), "v": v, **({} if got and got["v"] == v else {"why": why})}


def table(control, root, ask):
    """Una riga per modello offerto su questo PC, nell'ordine di Strata."""
    spec = importlib.util.spec_from_file_location("strata_mcp", Path(control) / "tools/strata_mcp.py")
    mcp = importlib.util.module_from_spec(spec)
    sys.modules["strata_mcp"] = mcp
    spec.loader.exec_module(mcp)
    s = mcp.Strata(Path(root), Path(control))
    card, ram = ask.get("vram"), ask.get("ram")
    if card and ram:
        hw = {"ram_gb": ram, "gpus": [{"index": 0, "name": ask.get("gpu") or "", "vram_gb": card, "usable": True, "vendor": "nvidia"}], "engine_vendor": "nvidia"}
    else:  # una scheda che il launcher non conosce: la cerca Strata, e ci mette mezzo minuto
        hw = s.hardware()
        card = max((g["vram_gb"] for g in s.engine_gpus(hw)), default=0)
    S, out = s.setup_module(), []
    for f in s.model_table(hw):
        for m in f["sizes"]:
            if m.get("offered") is False or f.get("available") is False:
                continue
            parts = files(mcp, S, f["family"], m["model"])
            size = sum(p["bytes"] for p in parts)
            out.append({"family": f["family"], "title": f["title"], "model": m["model"], "tag": m["id"], "download": round(m["download_gb"] * 1e9), "images": bool(m["images"]),
                        "files": parts, "fit": fit(f["family"], m, card, hw.get("ram_gb"), size)})
    import strata_cli
    return {"version": strata_cli.PRODUCT_VERSION, "models": out}


if __name__ == "__main__":
    os.environ["STRATA_CONTROL_INSTALL"] = "1"
    control = strata_fit.newest(sys.argv[1])
    sys.path.insert(1, str(Path(control) / "tools"))
    ask = json.loads(sys.stdin.buffer.read())
    said, sys.stdout = sys.stdout, sys.stderr  # cio' che i suoi moduli scrivono non deve finire nella risposta
    got = table(control, sys.argv[2], ask)
    said.buffer.write(json.dumps(got).encode())
