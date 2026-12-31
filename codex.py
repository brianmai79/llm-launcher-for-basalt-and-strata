"""Allinea Codex al modello acceso: catalogo dei modelli e config.toml. O riesce tutto, o i file restano com'erano."""
import json
import os
import re
import subprocess
import tempfile
import tomllib
import winreg
from pathlib import Path

from hw import NO_WINDOW
from runner import clean

ACCEPTED = ("text", "image", "audio")  # con altro (per esempio "video") Codex non parte
EFFORTS = {"none": "Senza ragionamento", "low": "Ragionamento breve", "medium": "Ragionamento medio", "high": "Ragionamento approfondito",
           "xhigh": "Ragionamento molto approfondito", "max": "Ragionamento massimo", "ultra": "Ragionamento ultra"}
EFFORTS_EN = {"none": "No reasoning", "low": "Light reasoning", "medium": "Medium reasoning", "high": "Deep reasoning", "xhigh": "Very deep reasoning", "max": "Maximum reasoning", "ultra": "Ultra reasoning"}
KEY = r"[\w.~+/=-]+"
# senza questi Codex non parte (provato con codex-cli 0.179.0)
FIELDS = {"base_instructions": "You are Codex, a coding agent. You and the user share the same workspace and collaborate to achieve the user's goals.",
          "shell_type": "unified_exec", "truncation_policy": {"mode": "tokens", "limit": 10000}, "support_verbosity": False, "experimental_supported_tools": []}
SMALL = 32768  # misurato: le istruzioni di Codex 0.179.0 occupano 6.223 token con un progetto vuoto, fino a 14.000 con le skill
PACKAGES = r"Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppModel\Repository\Packages"
PROVIDERS = {"basalt": ("Basalt (locale)", 8080), "strata": ("Strata (locale)", 47831)}


def _level(live):
    """Il livello di Codex che vale quanto la scelta fatta nel launcher; None se il modello non ne ha uno. Codex ne manda sempre uno, e nel motore vince quello della richiesta."""
    same = {"off": ["none"], "on": ["high"], "max": ["max", "xhigh"], "xhigh": ["xhigh", "max"]}.get(live.get("effort"), [live.get("effort")])
    return next((e for e in same if e and e in (live["efforts"] or [])), None)


def _remember(file, now, level):
    """(livello da scrivere, vero se la riga va tolta, cosa ricordare): il livello che c'era prima del launcher torna quando il modello acceso non ne ha uno scelto qui."""
    try:
        was = json.loads(file.read_text(encoding="utf-8"))
        ours = isinstance(was, dict) and was["wrote"] == now
    except (OSError, ValueError, KeyError):
        was, ours = {}, False
    if level:
        return level, False, {"wrote": level, "before": was.get("before") if ours else now}
    return (was.get("before"), not was.get("before"), None) if ours else (None, False, None)


def _norm(s):
    return re.sub(r"[^a-z0-9]", "", str(s or "").lower())


def _inputs(found):
    return [x for x in ACCEPTED if x in (found or [])] or ["text"]


def program():
    """Il codex.exe dell'app installata, o None."""
    found = None
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, PACKAGES) as key:
            for i in range(winreg.QueryInfoKey(key)[0]):
                if (name := winreg.EnumKey(key, i)).startswith("OpenAI.Codex_"):
                    try:
                        with winreg.OpenKey(key, name) as k:
                            exe = Path(winreg.QueryValueEx(k, "PackageRootFolder")[0]) / "app/resources/codex.exe"
                        found = exe if exe.exists() else found
                    except OSError:  # una versione tolta a meta' non nasconde quella buona
                        continue
    except OSError:
        pass
    return found


def _accepted(models):
    """Fa leggere il catalogo al Codex installato, in una cartella a parte: i campi che pretende cambiano con le versioni. ValueError se lo rifiuta."""
    if not (exe := program()):
        return
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as home:
        (Path(home) / "models.json").write_text(models, encoding="utf-8")
        (Path(home) / "config.toml").write_text(f"model_catalog_json = {json.dumps(str(Path(home) / 'models.json'))}\n", encoding="utf-8")
        try:
            p = subprocess.run([str(exe), "debug", "models"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15,
                               env={**os.environ, "CODEX_HOME": home}, creationflags=NO_WINDOW)
        except (OSError, subprocess.TimeoutExpired):
            return  # non si e' potuto provare: non e' un rifiuto
    if p.returncode and "model_catalog_json" in p.stderr:
        raise ValueError(f"Codex rifiuta il catalogo dei modelli ({p.stderr.strip().splitlines()[-1].split('as JSON: ')[-1]}): non scrivo niente")


def _catalog(file, engine, live, limit, lang="it"):
    try:
        models = json.loads(file.read_text(encoding="utf-8-sig"))["models"]
        models = models if isinstance(models, list) else [models]
        if not all(isinstance(m, dict) for m in models):
            raise TypeError
    except OSError:
        models = []
    except (ValueError, KeyError, TypeError):
        raise ValueError(f"{file.name} non è leggibile: non lo tocco") from None
    title, slug = f"{engine} - {live['name']}", live["slug"]
    entry = next((m for m in models if m.get("slug") == slug), None) or \
        next((m for m in models if _norm(m.get("display_name")) in (_norm(live["name"]), _norm(title))), None)
    labels = {"it": f"Motore locale {title}", "en": f"Local engine {title}"}
    if entry is None:
        entry = {"slug": slug, "display_name": title, "description": labels[lang], "default_reasoning_level": "high", "visibility": "list",
                 "supported_in_api": True, "priority": -6,
                 "include_skills_usage_instructions": True, "include_plugin_usage_instructions": True, "supports_reasoning_summary_parameter": False}
        models.append(entry)
    if entry.get("description") in labels.values():
        entry["description"] = labels[lang]
    order = list(EFFORTS)
    efforts = sorted(live["efforts"] or ["none", "high"], key=lambda e: order.index(e) if e in order else len(order))
    # lo slug e' quello del motore: config.toml punta a quello
    entry.update(slug=slug, context_window=live["context"], max_context_window=live["context"], auto_compact_token_limit=limit, input_modalities=live["modalities"],
                 supported_reasoning_levels=[{"effort": e, "description": (EFFORTS_EN if lang == "en" else EFFORTS).get(e, e)} for e in efforts], )
    if _level(live) or entry.get("default_reasoning_level") not in efforts:
        entry["default_reasoning_level"] = _level(live) or ("high" if "high" in efforts else efforts[-1])
    models = [{**FIELDS, **m} for m in models]
    for m in models:
        if "input_modalities" in m:
            m["input_modalities"] = _inputs(m["input_modalities"])
    return json.dumps({"models": models}, ensure_ascii=False, indent=2)


def _top(text):
    """(le righe prima della prima tabella, il resto, dove comincia la tabella)."""
    table = re.search(r"^\[", text, re.M)
    return (text[:table.start()], text[table.start():], table) if table else (text, "", None)


def _put(top, key, value, nl):
    """La riga key con un altro valore, scritto in TOML; None la toglie."""
    if value is None:
        return re.sub(rf"^{key}[ \t]*=[^\r\n]*(?:\r?\n|$)", "", top, count=1, flags=re.M)
    line = f"{key} = {value}"
    # il commento a fine riga resta; un valore scritto in modo insolito non si riconosce e il controllo di chi chiama ferma tutto
    top, n = re.subn(rf"""^{key}[ \t]*=[ \t]*(?:"(?:[^"\\\r\n]|\\.)*"|'[^'\r\n]*'|[^"'#\s]+)([ \t]*(?:#[^\r\n]*)?)(?=\r?$)""", lambda m: line + m[1], top, count=1, flags=re.M)
    return top if n else (top.rstrip() + nl if top.strip() else "") + line + nl


def _config(text, engine, slug, catalog, context, limit, lang="it", level=None, drop=False):
    """Cambia le righe prima della prima tabella; il resto del file resta uguale carattere per carattere. drop = toglie il livello di ragionamento scritto da qui."""
    path = str(catalog)
    values = {"model": json.dumps(slug), "model_provider": json.dumps(engine), "model_catalog_json": f"'{path}'" if "'" not in path else json.dumps(path),
              "model_context_window": str(context), "model_auto_compact_token_limit": str(limit), **({"model_reasoning_effort": json.dumps(level)} if level else {})}
    try:
        before = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise ValueError(f"config.toml non è leggibile ({e}): non lo tocco") from None
    nl = "\r\n" if "\r\n" in text else "\n"
    top, rest, table = _top(text)
    for key, value in values.items():
        top = _put(top, key, value, nl)
    if drop:
        top = _put(top, "model_reasoning_effort", None, nl)
        before.pop("model_reasoning_effort", None)
    if rest and not top.endswith("\n" + nl) and not table_follows(text, table):
        top += nl
    if engine not in before.get("model_providers", {}):
        name, port = PROVIDERS[engine]
        name = name.replace("(locale)", "(local)") if lang == "en" else name
        lines = [f"[model_providers.{engine}]", f'name = "{name}"', f'base_url = "http://127.0.0.1:{port}/v1"', 'wire_api = "responses"', "stream_idle_timeout_ms = 600000",
                 *(['env_key = "STRATA_API_KEY"'] if engine == "strata" else [])]
        rest = (rest.rstrip() + nl if rest else "") + nl + nl.join(lines) + nl
    try:
        after = tomllib.loads(top + rest)
    except tomllib.TOMLDecodeError:
        after = {}
    providers = {k: v for k, v in after.get("model_providers", {}).items() if k in before.get("model_providers", {})}
    expected = {**before, **tomllib.loads("\n".join(f"{k} = {v}" for k, v in values.items()))}
    if {**after, "model_providers": providers} != {**expected, "model_providers": before.get("model_providers", {})}:
        raise ValueError("config.toml ha una forma che non so modificare senza rischi: non lo tocco")
    return top + rest, after


def table_follows(text, table):
    """Vero se nel file di partenza la prima tabella veniva subito dopo l'ultima riga, senza riga vuota."""
    return not re.search(r"\n[ \t]*\r?\n$", text[:table.start()])


def _dotenv(raw, name, key, engine):
    """Il file .env di Codex con la variabile che cerca; None se va gia' bene. Senza chiave da dare basta che non sia vuota: il motore non la guarda, ma Codex si ferma se manca."""
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise ValueError("il file .env di Codex non è in UTF-8: non lo tocco") from None
    line = re.compile(rf"^([ \t]*(?:export[ \t]+)?{re.escape(name)}[ \t]*=)([^\r\n]*)", re.M)
    found = [v.strip().strip("\"'") for _, v in line.findall(text)]
    if (found and found[-1] == key) if key else (found[-1] if found else os.environ.get(name)):
        return None
    value = key or f"{engine}-local"
    if found:
        return line.sub(lambda m: m[1] + value, text)
    return text + ("\n" if text and not text.endswith("\n") else "") + f"{name}={value}\n"


MINE = ("model", "model_provider", "model_catalog_json", "model_context_window", "model_auto_compact_token_limit", "model_reasoning_effort")
PRIVATE = re.compile(r"(?<!env_)key|token|secret|passw|auth|bearer|credential|cookie|headers$|^(env|set|query_params|mcp_servers)$", re.I)
OPAQUE = re.compile(r"\b(?:sk|pk|ghp|gho|github_pat|hf|xox[a-z]|AKIA|eyJ)[-_A-Za-z0-9]{6,}|[A-Za-z0-9_-]{32,}")
# di un indirizzo si mostra il server; il resto puo' contenere una chiave, tranne il percorso di un motore di questo PC
URL = [(re.compile(r"(?<=://)[^/\s\"']*@"), ""), (re.compile(r"(://[^\s\"'?#]*)[?#][^\s\"']*"), r"\1?***"), (re.compile(r"(://)(?!127\.0\.0\.1|localhost)([^/?\s\"']+)[/?][^\s\"']*"), r"\1\2/***")]


def _steps(d):
    """Il percorso di una riga TOML letta da sola, e il suo valore."""
    path = []
    while isinstance(d, dict) and len(d) == 1:
        key, d = next(iter(d.items()))
        path.append(key)
    return path, d


def _bare(line):
    """La riga senza il commento in fondo, che puo' contenere di tutto."""
    for i in (i for i, c in enumerate(line) if c == "#"):
        try:
            tomllib.loads(line[:i])
            return line[:i] + "# ***"
        except tomllib.TOMLDecodeError:
            continue
    return line


def view(file):
    """config.toml da mostrare nella pagina: [{n, text, own}]. own = la imposta il launcher. Elenchi, blocchi e testi che possono contenere una chiave sono ***."""
    try:
        lines = Path(file).read_text(encoding="utf-8-sig", errors="replace").splitlines()
    except OSError:
        return []
    out, table, i = [], [], 0
    while i < len(lines):
        line, end, got = lines[i], i + 1, None
        while end <= len(lines):  # un valore puo' continuare su piu' righe: finisce dove si legge da solo
            try:
                got = tomllib.loads("\n".join(lines[i:end]))
                break
            except tomllib.TOMLDecodeError:
                end += 1
        if got is None:  # file rovinato: del resto non si sa cosa contiene
            out += [{"n": k + 1, "text": f"{m[0]}= ***" if (m := re.match(r"\s*[\w.-]+\s*(?==)", lines[k])) else "***", "own": False} for k in range(i, len(lines))]
            break
        if line.lstrip().startswith("["):
            path = re.findall(r"""[\w-]+|"[^"]*"|'[^']*'""", line.split("]")[0])
            table, show, own = [p.strip("\"'") for p in path], _bare(line), False
        elif not line.strip() or line.lstrip().startswith("#"):
            show, own = line if re.fullmatch(r"\s*(#\s*[\w.-]{1,31}(:\w{1,31})?)?\s*", line) else "# ***", False
        else:
            path, value = _steps(got)
            own = not table and path[0] in MINE
            plain = isinstance(value, (bool, int, float)) or isinstance(value, str) and end == i + 1 and not any(PRIVATE.search(p) for p in table + path)
            line = _bare(line) if end == i + 1 else line
            key, _, rest = line.partition("=")
            for pattern, seen in URL:
                rest = pattern.sub(seen, rest)
            show = line if own else f"{key}={OPAQUE.sub('***', rest)}" if plain else f"{key.rstrip()} = ***"
        own = own or line.strip()[:1] not in ("", "#") and table[:1] == ["model_providers"] and table[1:] in [[k] for k in PROVIDERS]
        out += [{"n": i + 1, "text": clean(show), "own": own}, *({"n": k + 1, "text": "  ***", "own": own} for k in range(i + 1, end))]
        i = end
    if not any(x["own"] and re.match(rf"model_provider\s*=\s*[\"'](?:{'|'.join(PROVIDERS)})[\"']", x["text"]) for x in out):
        out = [{**x, "own": False} for x in out]  # il modello scelto non e' di questo PC: quelle righe non sono del launcher
    if not any(x["own"] and re.match(r"model_provider\s*=\s*[\"']strata", x["text"]) for x in out):  # il livello di ragionamento lo scrive solo per Strata
        out = [{**x, "own": x["own"] and not x["text"].startswith("model_reasoning_effort")} for x in out]
    return out


def _write(file, text):
    tmp = file.with_name(file.name + ".tmp")
    tmp.write_bytes(text.encode("utf-8"))  # senza BOM: Codex lo rifiuta
    tmp.replace(file)


def sync(engine, live, home, key="", lang="it"):
    """live = {slug, name, context, modalities, efforts, effort (la scelta del launcher, se c'e')}, key = quella che il motore chiede, lang = per le voci che Codex mostra. Restituisce cosa ha fatto; ValueError se non ha toccato niente."""
    home, context = Path(home), int(live["context"] or 0)
    if context <= 0:
        raise ValueError("il motore non dichiara il contesto")
    if not re.fullmatch(r"[\w.:/+ -]{1,120}", live["slug"]):
        raise ValueError("nome del modello non valido per Codex")
    if key and not re.fullmatch(KEY, key, re.A):
        raise ValueError("la chiave del motore ha caratteri che il file .env di Codex non accetta")
    live, limit = {**live, "context": context, "modalities": _inputs(live["modalities"])}, int(context * 0.85)
    config, catalog = home / "config.toml", home / f"{engine}-codex-models.json"
    raw = config.read_bytes() if config.exists() else b""
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError("config.toml non è in UTF-8: non lo tocco") from None
    models = _catalog(catalog, engine, live, limit, lang)
    _accepted(models)
    note = home / ".effort-engine-launcher.json"
    try:
        now = tomllib.loads(text).get("model_reasoning_effort")
    except tomllib.TOMLDecodeError:
        now = None  # lo dice _config, qui sotto
    level, drop, memo = _remember(note, now, _level(live))
    text, parsed = _config(text, engine, live["slug"], catalog, context, limit, lang, level, drop)
    variable, env = parsed["model_providers"][engine].get("env_key"), home / ".env"
    old = env.read_bytes() if env.exists() else b""
    secrets = _dotenv(old, variable, key, engine) if variable else None
    done = []
    if not catalog.exists() or catalog.read_bytes() != models.encode("utf-8"):
        home.mkdir(parents=True, exist_ok=True)
        _write(catalog, models)
        done.append(f"Catalogo di Codex aggiornato: {live['slug']}, contesto {context}, {', '.join(live['modalities'])}.")
    if secrets is not None:
        saved = home / ".env.backup-engine-launcher"
        if old and not saved.exists():
            saved.write_bytes(old)
        home.mkdir(parents=True, exist_ok=True)
        _write(env, secrets)
        done.append(f"Scritta {variable} nel file .env di Codex.")
    if text.encode("utf-8") != raw:
        backup = home / "config.toml.backup-engine-launcher"
        # la copia serve a tornare alle impostazioni di prima: una versione gia' scritta da qui non la sostituisce
        if raw and not (backup.exists() and tomllib.loads(raw.decode("utf-8-sig")).get("model_provider") in PROVIDERS):
            if backup.exists():  # un account scelto a mano dopo un avvio: nella copia non va il catalogo del launcher
                was = _undo(raw.decode("utf-8-sig"), home, PROVIDERS)
                raw = was.encode("utf-8") if was else raw
            backup.write_bytes(raw)
        if memo:
            _write(note, json.dumps(memo))
        _write(config, text)
        done.append("Codex allineato: riaprilo per usare il modello.")
    else:
        done.append("Codex era già allineato." if not done else "Codex allineato: riaprilo per usare il modello.")
    if not memo:
        note.unlink(missing_ok=True)
    if key and not variable:
        done.append(f'{done.pop()} Attenzione: il motore chiede una chiave, ma in config.toml la sezione model_providers.{engine} non ha env_key = "STRATA_API_KEY", quindi Codex non la manda.')
    if context < SMALL:
        done.append(f"{done.pop()} Attenzione: il contesto è di {context} token e le istruzioni di Codex ne occupano da 6.000 a 14.000. Alza il contesto al valore consigliato, almeno 32768, e riavvia il motore.")
    return done


def _undo(text, home, gone):
    """Il testo con le impostazioni di prima al posto di quelle scritte dal launcher per i motori in gone; None se non ce ne sono."""
    note, backup = home / ".effort-engine-launcher.json", home / "config.toml.backup-engine-launcher"
    try:
        now = tomllib.loads(text)
        keys = [k for k in MINE if k != "model_reasoning_effort"]
        if now.get("model_provider") not in gone:  # scelto un altro account: resta quello, ma il catalogo locale non e' il suo
            if str(now.get("model_catalog_json")) not in [str(home / f"{n}-codex-models.json") for n in gone]:
                return None
            keys = keys[2:]
        before = tomllib.loads(backup.read_text(encoding="utf-8-sig")) if backup.is_file() else {}
    except ValueError as e:  # anche un file non in UTF-8
        raise ValueError(f"config.toml non è leggibile ({e}): non lo tocco") from None
    if before.get("model_provider") in PROVIDERS:  # la copia e' di quando c'era gia' un modello locale
        before = {}
    values = {k: before.get(k) for k in keys}
    level, drop, _ = _remember(note, now.get("model_reasoning_effort"), None)
    if level or drop:
        values["model_reasoning_effort"] = level
    (top, rest, _), nl = _top(text), "\r\n" if "\r\n" in text else "\n"
    for key, value in values.items():
        top = _put(top, key, None if value is None else json.dumps(value, ensure_ascii=False), nl)
    if rest and top.strip() and not top.endswith("\n" + nl):
        top += nl
    want = {k: v for k, v in {**now, **values}.items() if v is not None}
    try:
        ok = tomllib.loads(top + rest) == want
    except tomllib.TOMLDecodeError:
        ok = False
    if not ok:
        raise ValueError("config.toml ha una forma che non so modificare senza rischi: non lo tocco")
    return top + rest


def restore(home, gone):
    """Rimette le impostazioni di prima del launcher per i motori in gone; il resto resta com'e' adesso. True se ha scritto.
    Il fornitore e la chiave in .env restano: senza le righe in cima Codex non li usa."""
    home = Path(home)
    config = home / "config.toml"
    if not config.is_file():
        return False
    try:
        text = config.read_text(encoding="utf-8-sig", newline="")
    except UnicodeDecodeError:
        raise ValueError("config.toml non è in UTF-8: non lo tocco") from None
    new = _undo(text, home, gone)
    if new is None:
        return False
    _write(config, new)
    (home / ".effort-engine-launcher.json").unlink(missing_ok=True)
    return True
