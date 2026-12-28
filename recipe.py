"""Versioni per Strata che lei non ha nel catalogo: il comando scritto dall'autore nella pagina e i file che lascia da prendere altrove.

La pagina e' testo di sconosciuti: non si esegue. Se ne tengono solo le voci note con valori della forma giusta, e i percorsi diventano file di quel repository."""
import re
import shlex
from pathlib import PurePosixPath
from urllib.parse import quote

from files import plain

API, HOST = "https://huggingface.co/api/", "https://huggingface.co"
MODEL = "qwen4-35b-a3b"  # shortcut: solo la famiglia di cui il launcher sa scrivere il profilo; per un'altra servono motore, tokenizer e tabella suoi
PATHS = ("--pack", "--native", "--native-dense-gguf", "--ple-gguf")
VALUES = {"--expert-cache": r"auto|\d{1,6}", "--prefill": r"auto|\d{1,6}", "--max-context": r"\d{4,7}", "--kv": r"fp16|int8|q4_0|fp8|k8v4", "--kv-resident": r"\d{1,7}",
          "--spec": r"\d{1,2}", "--spec-min-p": r"[01]|0?\.\d{1,4}", "--vram-reserve-mib": r"\d{1,5}", "--ple-io": r"direct|mmap|ram|anon"}
NEEDED = {"index.txt", "dense.bin", "native_experts.txt"}
CHAT = ("tokenizer.json", "tokenizer_config.json", "chat_template.jinja")
SAMPLING = {"temperature": (0, 10), "top_p": (0.01, 1), "top_k": (1, 64), "min_p": (0, 1), "repetition_penalty": (0.01, 10)}
SMALL = 4_000_000  # sopra, un file senza SHA-256 non si scarica


def has_pack(paths):
    """Il repository porta gia' la cartella che Strata prepara da un GGUF?"""
    return any(p.endswith("/native_experts.txt") for p in paths)


def _blocks(text):
    """Le righe dei riquadri di codice; quella che finisce con \\, ` o ^ continua nella successiva. Riga per riga: un'espressione regolare su un testo ostile terrebbe fermo il launcher."""
    inside, lines, open_line = False, [], False
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("```"):
            if inside:
                yield lines
            inside, lines, open_line = not inside, [], False
        elif inside and len(line) <= 4000:
            more = line.endswith(("\\", "`", "^"))
            body = line[:-1].rstrip() if more else line
            if open_line and len(lines[-1]) <= 4000:
                lines[-1] += " " + body
            else:
                lines.append(body)
            open_line = more


def command(text):
    """({voce: valore}, voci non riconosciute) dal primo comando «strata» con pacchetto e modello; None se non c'e'."""
    for block in _blocks(text[:200_000]):
        for line in block:
            try:
                words = shlex.split(line.strip().removeprefix("$ ").replace("\\", "/"))
            except ValueError:
                continue
            if not words or PurePosixPath(words[0]).name not in ("strata", "strata.exe"):
                continue
            got, other, i = {}, [], 1
            while i < len(words):
                flag, eq, value = words[i].partition("=")
                i += 1
                if not flag.startswith("--"):
                    continue
                if not eq and i < len(words) and not words[i].startswith("--"):
                    value, i = words[i], i + 1
                if flag not in got and (flag in PATHS and value or re.fullmatch(VALUES.get(flag, r"(?!)"), value)):
                    got[flag] = value
                else:
                    other.append(f"{flag} {value}".strip()[:80])
            if "--pack" in got and "--native" in got:
                return got, other
    return None


def _file(value, paths):
    """Il file del repository che l'autore intende: quello con quel nome, se e' uno solo. Un segnaposto come <tabella.gguf> non lo e'."""
    found = [p for p in paths if PurePosixPath(p).name == PurePosixPath(value).name]
    return found[0] if len(found) == 1 else None


def _entry(sibling, where):
    path = sibling["rfilename"]
    return {"path": path, "dir": where, "name": PurePosixPath(path).name, "bytes": sibling["size"], "sha256": (sibling.get("lfs") or {}).get("sha256"), "blob": sibling.get("blobId")}


def _parents(info):
    base = (info.get("cardData") or {}).get("base_model") or [t.split(":", 1)[1] for t in info.get("tags") or [] if t.count(":") == 1 and t.startswith("base_model:")]
    return [b for b in ([base] if isinstance(base, str) else base) if isinstance(b, str) and re.fullmatch(r"\w[\w.-]*/\w[\w.-]*", b)]


def read(info, fetch, text):
    """La ricetta di un repository con la cartella pronta: {args, files, tokenizer, sampling, ignored}, o {missing: perche' non si puo' avviare}."""
    found = {s["rfilename"]: s for s in info["siblings"]}
    said = command(text(f"{HOST}/{quote(info['id'])}/raw/main/README.md")) if "README.md" in found else None
    if not said:
        return {"missing": "La pagina non dice con quale comando avviarlo."}
    (args, ignored), folder = said, PurePosixPath(said[0]["--pack"]).name
    packs = {str(PurePosixPath(p).parent) for p in found if p.endswith("/native_experts.txt")}
    pack = next((p for p in packs if PurePosixPath(p).name == folder), None)
    native = _file(args["--native"], [p for p in found if p.endswith(".gguf")])
    if not pack or not native or not NEEDED <= {PurePosixPath(p).name for p in found if str(PurePosixPath(p).parent) == pack}:
        return {"missing": "Il comando nomina file che nel repository non ci sono."}
    dense = args.get("--native-dense-gguf")
    if dense and _file(dense, found) != native:
        return {"missing": "Il comando divide il modello in più file: il launcher sa avviare solo un file unico."}
    table = _file(args.get("--ple-gguf", ""), [p for p in found if p.endswith(".gguf")])
    files = [_entry(found[native], ""), *(_entry(found[p], "pack") for p in sorted(found) if str(PurePosixPath(p).parent) == pack and p.endswith((".bin", ".txt", ".json")))]
    if table and table != native:
        files.append(_entry(found[table], ""))

    chain, page, names = [], info, [info["id"]]
    for _ in range(4):  # la versione compressa indica quella intera, che indica l'originale
        parents = _parents(page)
        if not parents or parents[0] in names:
            break
        names.append(parents[0])
        page = fetch(f"{API}models/{quote(parents[0])}?blobs=true")
        chain.append(page)
    if not any(MODEL in n.lower() for n in names):
        return {"missing": "Il launcher sa avviare così solo i modelli nati da Qwen4-35B-A3B."}
    chat = sampling = None
    for page in chain:
        there = {s["rfilename"]: s for s in page.get("siblings") or []}
        where = next((d for d in ("tokenizer-compat/", "tokenizer/", "") if all((there.get(d + n) or {}).get("size") for n in CHAT)), None)
        if not chat and where is not None:
            chat = {"repo": page["id"], "files": [_entry(there[where + n], "tokenizer-hf") for n in CHAT]}
        if not sampling and "generation_config.json" in there:
            said = fetch(f"{HOST}/{quote(page['id'])}/raw/main/generation_config.json")
            values = {k: said[k] for k, (low, high) in SAMPLING.items() if type(said.get(k)) in (int, float) and low <= said[k] <= high}
            sampling = {"repo": page["id"], "values": values} if values else None
    if not chat:
        return {"missing": "Nel modello da cui nasce non ci sono tokenizer e modello di chat."}
    if any(not f["sha256"] and (not f["blob"] or f["bytes"] > SMALL) for f in [*files, *chat["files"]]):
        return {"missing": "Di alcuni file la pagina non dà l'impronta: non potrei controllarli."}
    if not all(plain(f["name"]) for f in [*files, *chat["files"]]):
        return {"missing": "Alcuni file hanno un nome che il launcher non accetta."}
    line = {k: v for k, v in args.items() if k not in PATHS}
    return {"args": line, "native": files[0]["name"], "table": PurePosixPath(table).name if table else None, "files": files, "tokenizer": chat, "sampling": sampling, "ignored": ignored}
