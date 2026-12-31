"""Pi e Claude Code: programmi che stanno solo nel terminale, aperti gia' sul modello acceso.
Le scelte dell'utente non si toccano: a Pi si aggiunge un fornitore, Claude Code riceve un file di impostazioni del launcher."""
import json
import os
import re
import subprocess
from pathlib import Path

import codex
import opencode
from codex import PROVIDERS
from hw import NO_WINDOW
from runner import kill, path_now, which

SECONDS = 30  # quanto si aspetta l'elenco di Pi
TITLES = {"pi": "Pi", "claude": "Claude Code"}
SMALL = {"pi": 16384, "claude": 65536}  # misurato: la prima richiesta e' di 15 KB con Pi 0.86.1 e di 64 KB con Claude Code 2.1.316, senza estensioni
TAKES = {"pi": "4.000", "claude": "16.000"}  # quei KB, a circa 4 caratteri per token
PI_LEVELS = ("minimal", "low", "medium", "high", "xhigh", "max")
CLAUDE_LEVELS = ("low", "medium", "high", "xhigh", "max")
CLAUDE_MODELS = ("ANTHROPIC_MODEL", *(f"ANTHROPIC_DEFAULT_{m}_MODEL" for m in ("FABLE", "OPUS", "SONNET", "HAIKU")), "CLAUDE_CODE_SUBAGENT_MODEL")


def program(tool):
    """Il comando installato, o None."""
    if tool == "claude":
        native = Path.home() / ".local/bin/claude.exe"  # il suo installer non sempre aggiorna il PATH
        return which("claude") or (str(native) if native.is_file() else None)
    found = which("pi")
    try:  # un nome cosi' corto puo' essere di un altro programma
        near = [p for p in (Path(found), Path(found).with_name("package.json")) if p.suffix != ".exe" and p.is_file()] if found else []
        return found if any("pi-coding-agent" in p.read_text(encoding="utf-8", errors="replace") for p in near) else None
    except OSError:
        return None


def line(args):
    """Gli argomenti come si scrivono in una finestra: tra virgolette anche quelli con & e simili, che cmd leggerebbe come comandi."""
    return " ".join(a if re.fullmatch(r"[\w.:/\\+=-]+", a) else f'"{a}"' for a in args)


def pi_file():
    return Path(os.environ.get("PI_CODING_AGENT_DIR") or Path.home() / ".pi/agent").expanduser() / "models.json"


def _check(tool, live, key):
    context = int(live["context"] or 0)
    if context <= 0:
        raise ValueError("il motore non dichiara il contesto")
    if not re.fullmatch(r"[\w.:/+ -]{1,120}", live["slug"]):
        raise ValueError(f"nome del modello non valido per {TITLES[tool]}")
    if key and not re.fullmatch(codex.KEY, key, re.A):
        raise ValueError(f"la chiave del motore ha caratteri che {TITLES[tool]} non accetta")
    return context, codex._level({"effort": None, **live, "efforts": live["efforts"] or []})


def _said(tool, fresh, context):
    done = f"{TITLES[tool]} allineato." if fresh else f"{TITLES[tool]} era già allineato."
    if context < SMALL[tool]:
        done = f"{done} Attenzione: il contesto è di {context} token e le istruzioni di {TITLES[tool]} ne occupano circa {TAKES[tool]}. Alza il contesto ad almeno {SMALL[tool]} e riavvia il motore."
    return [done]


# ---------- Pi ----------

def listed(engine, slug):
    """Vero se Pi ha il modello nel suo elenco. ValueError se non si riesce a chiederglielo."""
    try:
        p = subprocess.Popen([program("pi") or "pi", "--list-models", slug], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", cwd=Path.home(),
                             env={**os.environ, "PATH": path_now(), "PI_OFFLINE": "1"}, creationflags=NO_WINDOW)
        try:
            out = p.communicate(timeout=SECONDS)[0]
        except subprocess.TimeoutExpired:
            kill(p.pid)  # anche i figli: pi.cmd avvia node, che terrebbe aperta la lettura
            out = p.communicate()[0]
    except OSError:
        p = None
    if not p or p.returncode:
        raise ValueError("Pi non risponde: non so se vede il modello")
    return any(f"{' '.join(row.split())} ".startswith(f"{engine} {slug} ") for row in out.splitlines())


def sync_pi(engine, live, file, key="", lang="it", check=listed):
    """live e key come in codex.sync. (cosa ha fatto, argomenti con cui aprirlo); ValueError se non ha scritto niente o se Pi non vede il modello."""
    file, slug = Path(file), live["slug"]
    context, level = _check("pi", live, key)
    raw, doc = opencode.open_doc(file, "{}\n")
    ours = isinstance(was := doc.get("providers"), dict) and any(p in was for p in PROVIDERS)
    efforts, (title, port) = live["efforts"] or [], PROVIDERS[engine]
    doc.set("providers", engine, value={
        "name": title.replace("(locale)", "(local)") if lang == "en" else title, "baseUrl": f"http://127.0.0.1:{port}/v1", "api": "openai-completions",
        "apiKey": key or "local",  # senza, Pi nasconde il modello
        "compat": {"supportsDeveloperRole": False, "supportsStore": False},
        "models": [{"id": slug, "name": live["name"], "reasoning": any(e != "none" for e in efforts),
                    "thinkingLevelMap": {"off": "none" if "none" in efforts else None, **{e: e if e in efforts else None for e in PI_LEVELS}},
                    "input": [x for x in codex._inputs(live["modalities"]) if x != "audio"], "contextWindow": context, "maxTokens": min(context // 4, 32000)}]})
    new = doc.text.encode("utf-8")
    if new != raw:
        file.parent.mkdir(parents=True, exist_ok=True)
        backup = file.with_name(file.name + ".backup-engine-launcher")
        if raw.strip() and not (backup.exists() and ours):  # come per OpenCode
            backup.write_bytes(raw)
        codex._write(file, doc.text)
    if not check(engine, slug):
        raise ValueError("Pi non vede il modello: il file è scritto, ma il modello non è nel suo elenco")
    think = "off" if level == "none" else level if level in PI_LEVELS else None
    return _said("pi", new != raw, context), ["--provider", engine, "--model", slug, *(["--thinking", think] if think else [])]


def restore_pi(file, gone):
    """Toglie da Pi i fornitori scritti dal launcher per i motori in gone, o rimette quelli che c'erano con lo stesso nome. True se ha scritto."""
    file = Path(file)
    if not file.is_file():
        return False
    _, doc = opencode.open_doc(file, "{}\n")
    was = doc.text
    opencode._undo(doc, opencode._before(file.with_name(file.name + ".backup-engine-launcher")), gone)
    if doc.text == was:
        return False
    codex._write(file, doc.text)
    return True


# ---------- Claude Code ----------

def sync_claude(engine, live, file, key="", lang="it"):
    """Come sync_pi. Il file e' tutto del launcher: passato con --settings vince su quello dell'utente, solo per quella finestra."""
    file, slug = Path(file), live["slug"]
    context, level = _check("claude", live, key)
    env = {"ANTHROPIC_BASE_URL": f"http://127.0.0.1:{PROVIDERS[engine][1]}", "ANTHROPIC_AUTH_TOKEN": key or "local", "ANTHROPIC_API_KEY": "",
           **dict.fromkeys(CLAUDE_MODELS, slug),
           "CLAUDE_CODE_MAX_CONTEXT_TOKENS": str(context), "CLAUDE_CODE_MAX_OUTPUT_TOKENS": str(min(context // 4, 32000)),
           **dict.fromkeys(("CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY"), "0"),
           **({"CLAUDE_CODE_EFFORT_LEVEL": "auto", "MAX_THINKING_TOKENS": "0"} if level == "none" else {"CLAUDE_CODE_EFFORT_LEVEL": level} if level in CLAUDE_LEVELS else {})}
    text = json.dumps({"env": env}, ensure_ascii=False, indent=2) + "\n"
    fresh = not file.is_file() or file.read_bytes() != text.encode("utf-8")
    if fresh:
        file.parent.mkdir(parents=True, exist_ok=True)
        codex._write(file, text)
    return _said("claude", fresh, context), ["--settings", str(file)]


# ---------- per la pagina ----------

def read(tool, file, engine):
    """Il modello scritto nel file; engine = il motore dell'ultima scrittura, che per Pi non si ricava dal file."""
    out = {"model": None, "provider": None, "context": None, "url": None, "key": False}
    try:
        d = opencode.parse(Path(file).read_text(encoding="utf-8"))
        if tool == "pi":
            p = d["providers"][engine]
            m = p["models"][0]
            return {"model": m["id"], "provider": engine, "context": m["contextWindow"], "url": opencode._bare(p["baseUrl"]), "key": bool(p.get("apiKey"))}
        env = d["env"]
        url = env["ANTHROPIC_BASE_URL"]
        return {"model": env["ANTHROPIC_MODEL"], "provider": next(n for n, (_, port) in PROVIDERS.items() if url == f"http://127.0.0.1:{port}"),
                "context": int(env["CLAUDE_CODE_MAX_CONTEXT_TOKENS"]), "url": url, "key": bool(env.get("ANTHROPIC_AUTH_TOKEN"))}
    except (OSError, ValueError, KeyError, IndexError, TypeError, StopIteration):
        return out


def view(tool, file):
    if tool == "pi":
        return opencode.view(file, pi=True)
    try:
        lines = Path(file).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    return [{"n": i + 1, "text": re.sub(r'("ANTHROPIC_(?:AUTH_TOKEN|API_KEY)"\s*:\s*)"[^"]+"?', r'\1"***"', x), "own": True} for i, x in enumerate(lines)]
