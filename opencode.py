"""Allinea OpenCode al modello acceso: cambia solo le proprie voci di opencode.jsonc, commenti e resto del file restano com'erano."""
import json
import os
import re
import subprocess
import time
from fnmatch import fnmatchcase
from pathlib import Path

import codex
from codex import OPAQUE, PRIVATE, PROVIDERS, URL
from hw import NO_WINDOW
from runner import which

NAMES = ("opencode.json", "opencode.jsonc")  # con tutti e due OpenCode da' ragione al secondo
RULE = {"action": "provider.use", "resource": "opencode", "effect": "deny"}  # senza, un modello che manca diventa in silenzio uno gratuito nel cloud
SMALL = 32768  # misurato con la 2.6.7: la prima richiesta e' di circa 11.000 token con una quarantina di skill; con 16384 si ferma
SECONDS, PAUSE = 10, 0.5  # il servizio di OpenCode rilegge il file da solo, in meno di due secondi
DESKTOP = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/ai.opencode.desktop"
HIDDEN = re.compile(r"^(mcp|command|environment)$", re.I)
# di cio' che ha scritto l'utente si mostrano solo le voci che si sa cosa contengono; nomi di voci strani compresi
SHOWN = {"$schema", "model", "small_model", "name", "npm", "package", "baseURL", "api", "action", "resource", "effect", "shell", "theme", "share", "logLevel", "reasoningField", "reasoningEffort", "input", "output", "effort", "context", "limit", "reserved", "timeout"}
PI_SHOWN = {"id", "baseUrl", "contextWindow", "off", "minimal", "low", "medium", "high", "xhigh", "max"}  # le voci in piu' del file di Pi
PLAIN_KEY = re.compile(r"[\w.$@/:*-]{1,60}")
SPACE = re.compile(r"(?:[ \t\r\n]+|//[^\r\n]*|/\*.*?\*/)*", re.S)
COMMENT = re.compile(r"//[^\r\n]*|/\*.*?\*/", re.S)
STRING = re.compile(r'"(?:[^"\\\x00-\x1f]|\\.)*"')
PLAIN = re.compile(r"-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?|true|false|null")


# ---------- il programma ----------

def home():
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "opencode"


def _found():
    # shortcut: Desktop si cerca solo dove lo mette il suo installer, da rivedere se un giorno lascia scegliere la cartella
    return [p for p in (DESKTOP / "opencode-cli.exe", *map(Path, filter(None, [which("opencode")]))) if p.is_file()]


def program(terminal=False):
    """Il comando di OpenCode, dalla versione 2 in poi: quello dentro Desktop o, per il terminale, prima quello nel PATH. None se manca."""
    return next((p for p in _found()[::-1 if terminal else 1] if _major(p, p.stat().st_mtime) >= 2), None)


def old():
    """C'e' solo una versione 1: il suo file e' diverso."""
    return bool(_found()) and not program()


def _major(exe, changed):
    note = exe.with_suffix(".version")  # Desktop lo scrive accanto al programma
    try:
        text = note.read_text(encoding="utf-8") if note.is_file() else _version(exe, changed)
    except OSError:
        return 0
    return int(m[1]) if (m := re.search(r"(\d+)\.\d+", text)) else 0


_versions = {}


def _version(exe, changed):
    text, at = _versions.get((exe, changed), ("", None))
    if text or at is not None and time.monotonic() - at < 60:  # una risposta mancata si richiede, ma non a ogni giro della pagina
        return text
    text = _ask_version(exe)
    _versions[exe, changed] = text, time.monotonic()
    return text


def _ask_version(exe):
    try:
        return subprocess.run([str(exe), "--version"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20, creationflags=NO_WINDOW).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def listed(engine, slug):
    """Vero se OpenCode ha il modello nel suo elenco. ValueError se non si riesce a chiederglielo."""
    exe = program()
    if not exe:
        raise ValueError("OpenCode 2 non è installato su questo PC")
    end = time.monotonic() + SECONDS
    while True:
        try:
            r = subprocess.run([str(exe), "models"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20, cwd=Path.home(), creationflags=NO_WINDOW)
        except (OSError, subprocess.TimeoutExpired):
            raise ValueError("OpenCode non risponde: non so se vede il modello") from None
        if f"{engine}/{slug}" in r.stdout.split():
            return True
        if time.monotonic() > end:
            if r.returncode:
                raise ValueError("OpenCode non risponde: non so se vede il modello")
            return False
        time.sleep(PAUSE)


# ---------- JSON con i commenti ----------

class Node:
    """Un valore e dove sta nel testo. kids: {chiave: (inizio della chiave, Node)} o [Node]; comma = c'e' gia' una virgola dopo l'ultimo."""

    def __init__(self, value, start, end, kids=None, comma=False):
        self.value, self.start, self.end, self.kids, self.comma = value, start, end, kids, comma


def _tree(text):
    comments = {}

    def skip(i):
        m = SPACE.match(text, i)
        comments.update((c.start(), c.end()) for c in COMMENT.finditer(text, i, m.end()))
        return m.end()

    def bad(i):
        raise ValueError(f"riga {text.count(chr(10), 0, i) + 1}")

    def string(i):
        m = STRING.match(text, i) or bad(i)
        return json.loads(m[0]), m.end()

    def value(i):
        c = text[i:i + 1]
        if c == '"':
            v, end = string(i)
            return Node(v, i, end)
        if c not in ("{", "["):
            m = PLAIN.match(text, i) or bad(i)
            return Node(json.loads(m[0]), i, m.end())
        shut, kids, comma, at = "}" if c == "{" else "]", {} if c == "{" else [], False, skip(i + 1)
        while text[at:at + 1] != shut:
            if kids and not comma:
                bad(at)
            if c == "{":
                key, end = string(at)
                colon = skip(end)
                if text[colon:colon + 1] != ":":
                    bad(colon)
                kids[key] = (at, node := value(skip(colon + 1)))
            else:
                kids.append(node := value(at))
            at = skip(node.end)
            if comma := text[at:at + 1] == ",":
                at = skip(at + 1)
        return Node({k: n.value for k, (_, n) in kids.items()} if c == "{" else [n.value for n in kids], i, at + 1, kids, comma)

    try:
        root = value(skip(0))
    except (RecursionError, json.JSONDecodeError):
        raise ValueError("riga 1") from None
    if skip(root.end) != len(text):
        bad(skip(root.end))
    if not isinstance(root.value, dict):
        raise ValueError("riga 1")
    root.comments = comments
    return root


def parse(text):
    return _tree(text.lstrip("\ufeff")).value


def _odd(name):
    return ValueError(f"{name} ha una forma che non so modificare senza rischi: non lo tocco")


class Doc:
    """Il testo di un file e le modifiche, ognuna controllata: i valori devono essere quelli di prima piu' il cambiamento."""

    def __init__(self, name, text):
        self.name, self.text = name, text

    @property
    def value(self):
        return _tree(self.text).value

    def get(self, *path):
        v = self.value
        for k in path:
            v = v.get(k) if isinstance(v, dict) else None
        return v

    def _change(self, text, want):
        try:
            ok = parse(text) == want
        except ValueError:
            ok = False
        if not ok:
            raise _odd(self.name)
        self.text = text

    def _margin(self, i):
        return re.match(r"[ \t]*", self.text[self.text.rfind("\n", 0, i) + 1:])[0]

    def _show(self, value, margin):
        nl = "\r\n" if "\r\n" in self.text else "\n"
        return json.dumps(value, ensure_ascii=False, indent=2).replace("\n", nl + margin)

    def set(self, *path, value):
        want = json.loads(json.dumps(self.value))
        into = want
        for k in path[:-1]:
            into = into.setdefault(k, {}) if isinstance(into, dict) else None
        if not isinstance(into, dict):
            raise _odd(self.name)
        if path[-1] in into and into[path[-1]] == value:
            return
        into[path[-1]] = value
        node, left = _tree(self.text), list(path)
        while left and left[0] in node.kids:
            node = node.kids[left.pop(0)][1]
        if not left:
            return self._change(self.text[:node.start] + self._show(value, self._margin(node.start)) + self.text[node.end:], want)
        for k in reversed(left[1:]):
            value = {k: value}
        self._change(self._add(node, value, left[0]), want)

    def append(self, key, item):
        """Aggiunge un elemento in fondo all'elenco key, creandolo se manca."""
        if key not in self.value:
            return self.set(key, value=[item])
        node = _tree(self.text).kids[key][1]
        if not isinstance(node.value, list):
            raise _odd(self.name)
        self._change(self._add(node, item), {**self.value, key: [*node.value, item]})

    def _add(self, node, value, key=None):
        t, nl = self.text, "\r\n" if "\r\n" in self.text else "\n"
        kids = [(a, n) for a, n in node.kids.values()] if isinstance(node.kids, dict) else [(n.start, n) for n in node.kids]
        outer = self._margin(node.start)
        first = kids[0][0] if kids else None
        inner = self._margin(first) if kids and "\n" in t[node.start:first] else outer + "  "
        new = (f"{json.dumps(key, ensure_ascii=False)}: " if key is not None else "") + self._show(value, inner)
        shut, tail = node.end - 1, len(t[:node.end - 1].rstrip(" \t\r\n"))
        gap = t[tail:shut]
        new = nl + inner + new + ("" if "\n" in gap else nl + outer)
        if kids and not node.comma:
            last = kids[-1][1].end
            return t[:last] + "," + t[last:tail] + new + t[tail:]
        return t[:tail] + new + t[tail:]

    def drop(self, *path):
        """Toglie una voce, o un elemento se l'ultimo passo e' un numero."""
        want, node = json.loads(json.dumps(self.value)), _tree(self.text)
        into = want
        for k in path[:-1]:
            into, node = into[k], node.kids[k][1]
        del into[path[-1]]
        got = node.kids[path[-1]]
        start, end = (got[0], got[1].end) if isinstance(got, tuple) else (got.start, got.end)
        after = SPACE.match(self.text, end).end()
        if self.text[after:after + 1] == ",":
            if self.text[end:after].strip():  # un commento prima della virgola resta
                return self._change(self.text[:start] + self.text[end:after] + self.text[after + 1:], want)
            end = after + 1
        else:  # era l'ultima: se ne va anche la virgola che la separava da quella prima
            kids = node.kids.values() if isinstance(node.kids, dict) else [(n.start, n) for n in node.kids]
            if ends := [n.end for _, n in kids if n.end < start]:
                comma = SPACE.match(self.text, max(ends)).end()
                self.text, start, end = self.text[:comma] + self.text[comma + 1:], start - 1, end - 1
        line = self.text.rfind("\n", 0, start) + 1
        if not self.text[line:start].strip() and (m := re.compile(r"[ \t]*\r?\n").match(self.text, end)):
            start, end = line, m.end()
        self._change(self.text[:start] + self.text[end:], want)


# ---------- la configurazione ----------

def target(folder):
    """Il file da modificare: quello che per OpenCode vince."""
    return next((p for n in reversed(NAMES) if (p := Path(folder) / n).is_file()), Path(folder) / NAMES[-1])


def _docs(folder):
    """I file che ci sono, dal meno al piu' importante; uno rotto OpenCode lo salta."""
    out = []
    for n in NAMES:
        try:
            out.append(parse((Path(folder) / n).read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass
    return out


def _dig(d, *path):
    for k in path:
        d = d.get(k) if isinstance(d, dict) else None
    return d


def _pair(v):
    """(fornitore, modello) di una scelta, scritta "a/b#variante" o come oggetto."""
    if isinstance(v, dict):
        v = f"{v.get('providerID')}/{v.get('model') or v.get('modelID') or v.get('id')}"
    return tuple(v.split("#")[0].split("/", 1)) if isinstance(v, str) and "/" in v else None


def read(folder):
    docs = _docs(folder)
    provider, model = next((p for d in reversed(docs) if (p := _pair(d.get("model")))), (None, None))
    own = lambda *path: next((v for d in reversed(docs) if (v := _dig(d, "providers", provider, *path)) is not None), None) if provider in PROVIDERS else None
    return {"model": model, "provider": provider, "context": own("models", model, "limit", "context"), "url": _bare(own("settings", "baseURL")), "key": bool(own("settings", "apiKey"))}


def _bare(v):
    """Un indirizzo o un testo senza le parti che possono contenere una chiave."""
    for pattern, seen in URL if isinstance(v, str) else ():
        v = pattern.sub(seen, v)
    return v


def _titles(folder):
    """(chi scrive i titoli delle conversazioni, vero se sta su questo PC); None = il modello principale."""
    docs = _docs(folder)
    got = next((p for d in reversed(docs) for v in (_dig(d, "agents", "title", "model"), _dig(d, "agent", "title", "model"), d.get("small_model")) if (p := _pair(v))), None)
    if not got:
        return None
    urls = [_dig(d, *path) for d in docs for path in (("providers", got[0], "settings", "baseURL"), ("provider", got[0], "options", "baseURL"), ("provider", got[0], "api"))]
    return got, got[0] in PROVIDERS or any(isinstance(u, str) and re.match(r"https?://(127\.\d+\.\d+\.\d+|localhost|\[::1\])(?=[:/]|$)", u) for u in urls)


def _blocked(policies):
    """Vero se l'ultima regola che riguarda il fornitore cloud di OpenCode lo vieta."""
    last = [p for p in policies if isinstance(p, dict) and p.get("action") == RULE["action"] and isinstance(p.get("resource"), str) and fnmatchcase(RULE["resource"], p["resource"].replace("[", "[[]"))][-1:]
    return bool(last) and last[0].get("effect") == "deny"


def open_doc(file, empty='{\n  "$schema": "https://opencode.ai/config.json"\n}\n'):
    raw = file.read_bytes() if file.exists() else b""
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError(f"{file.name} non è in UTF-8: non lo tocco") from None
    if not text.strip():
        text = empty
    try:
        _tree(text)
    except ValueError as e:
        raise ValueError(f"{file.name} non è leggibile ({e}): non lo tocco") from None
    return raw, Doc(file.name, text)


def _store(file, raw, doc):
    """Scrive il file, con accanto la copia delle impostazioni di prima: una versione gia' scritta da qui non la sostituisce, come per Codex."""
    backup = file.with_name(file.name + ".backup-engine-launcher")
    if raw.strip() and not (backup.exists() and _ours(parse(raw.decode("utf-8-sig")).get("model"))):
        if backup.exists():  # cambiato a mano dopo un avvio: nella copia non vanno le voci scritte da qui
            was = Doc(file.name, raw.decode("utf-8-sig"))
            _undo(was, _before(backup), PROVIDERS)
            raw = raw if was.text == raw.decode("utf-8-sig") else was.text.encode("utf-8")
        backup.write_bytes(raw)
    codex._write(file, doc.text)


def _ours(v):
    return (_pair(v) or ("",))[0] in PROVIDERS


def _before(backup):
    """Le impostazioni di prima del launcher; vuote se la copia manca o e' di quando c'era gia' un modello locale."""
    try:
        got = parse(backup.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    return {} if _ours(got.get("model")) else got


def _undo(doc, before, gone):
    """Toglie da doc le voci scritte dal launcher per i motori in gone, e rimette quelle che c'erano."""
    def back(*path):
        if (was := _dig(before, *path)) is not None:
            return doc.set(*path, value=was)
        doc.drop(*path)
        while path := path[:-1]:  # i contenitori rimasti vuoti, se li aveva creati il launcher
            if doc.get(*path) or _dig(before, *path) is not None:
                break
            doc.drop(*path)

    for path in (("model",), ("agents", "title", "model")):
        if (_pair(doc.get(*path)) or ("",))[0] in gone:
            back(*path)
    for n in gone:
        if doc.get("providers", n) is not None:
            back("providers", n)
    if RULE in _policies(doc) and RULE not in (before.get("policies") or []) and not _ours(doc.get("model")):
        doc.drop("policies", _policies(doc).index(RULE))
        if not _policies(doc) and "policies" not in before:
            doc.drop("policies")


def restore(folder, gone):
    """Rimette le impostazioni di prima del launcher per i motori in gone; il resto resta com'e' adesso. True se ha scritto."""
    file = target(folder)
    if not file.is_file():
        return False
    raw, doc = open_doc(file)
    was = doc.text
    _undo(doc, _before(file.with_name(file.name + ".backup-engine-launcher")), gone)
    for n in gone:
        if "{file:%s.key}" % n not in doc.text:
            (file.parent / f"{n}.key").unlink(missing_ok=True)
    if doc.text == was:
        return False
    codex._write(file, doc.text)
    return True


def _policies(doc):
    p = doc.get("policies")
    if p is not None and not isinstance(p, list):
        raise _odd(doc.name)
    return p or []


def only_local(folder, on):
    """La casella «Solo modelli locali»: mette o toglie la regola, se il file indica gia' un modello di qui. Le altre regole restano."""
    file = target(folder)
    if not file.is_file() or on and read(folder)["provider"] not in PROVIDERS:
        return
    raw, doc = open_doc(file)
    was = doc.text
    if on and not _blocked(_policies(doc)):
        doc.append("policies", RULE)
    while not on and RULE in _policies(doc):
        doc.drop("policies", _policies(doc).index(RULE))
    if doc.text != was:
        _store(file, raw, doc)


def sync(engine, live, folder, key="", lang="it", local=True, check=listed):
    """live e key come in codex.sync; local = blocca i modelli cloud di OpenCode; check = chiede a OpenCode se vede il modello.
    Restituisce cosa ha fatto; ValueError se non ha toccato niente o se OpenCode non vede il modello."""
    folder, context, slug = Path(folder), int(live["context"] or 0), live["slug"]
    if context <= 0:
        raise ValueError("il motore non dichiara il contesto")
    if not re.fullmatch(r"[\w.:/+ -]{1,120}", slug):
        raise ValueError("nome del modello non valido per OpenCode")
    if key and not re.fullmatch(codex.KEY, key, re.A):
        raise ValueError("la chiave del motore ha caratteri che OpenCode non accetta")
    file = target(folder)
    raw, doc = open_doc(file)
    level, titles = codex._level({"effort": None, **live, "efforts": live["efforts"] or []}), _titles(folder)
    title, port = PROVIDERS[engine]
    doc.set("model", value=f"{engine}/{slug}")
    if doc.get("providers", engine, "name") is None:
        doc.set("providers", engine, "name", value=title.replace("(locale)", "(local)") if lang == "en" else title)
    doc.set("providers", engine, "package", value="@opencode/ai/providers/openai-compatible")
    doc.set("providers", engine, "settings", "baseURL", value=f"http://127.0.0.1:{port}/v1")
    if key:
        doc.set("providers", engine, "settings", "apiKey", value=f"{{file:{engine}.key}}")
    elif "apiKey" in doc.get("providers", engine, "settings"):
        doc.drop("providers", engine, "settings", "apiKey")
    doc.set("providers", engine, "models", value={slug: {
        "name": live["name"],
        "capabilities": {"tools": True, "input": codex._inputs(live["modalities"]), "output": ["text"], **({"reasoning": {"supported": True, "effort": live["efforts"]}} if live["efforts"] else {})},
        "compatibility": {"reasoningField": "reasoning_content"},
        "limit": {"context": context, "output": min(context // 4, 32000)},
        **({"settings": {"reasoningEffort": level}} if level else {})}})
    if titles and titles[1]:
        doc.set("agents", "title", "model", value=f"{engine}/{slug}")
    if local and not _blocked(_policies(doc)):
        doc.append("policies", RULE)

    folder.mkdir(parents=True, exist_ok=True)
    secret, new = folder / f"{engine}.key", doc.text.encode("utf-8")
    fresh = bool(key) and (not secret.exists() or secret.read_bytes() != key.encode())
    if fresh:
        codex._write(secret, key)
    if new != raw:
        _store(file, raw, doc)
    if not check(engine, slug):
        raise ValueError("OpenCode non vede il modello: il file è scritto, ma il modello non è nel suo elenco")
    done = "OpenCode allineato: usa una sessione nuova." if fresh or new != raw else "OpenCode era già allineato."
    if titles and not titles[1]:
        done = f"{done} Attenzione: i titoli delle conversazioni li scrive {'/'.join(titles[0])}, che riceve la prima richiesta."
    if context < SMALL:
        done = f"{done} Attenzione: il contesto è di {context} token e le istruzioni di OpenCode ne occupano circa 11.000. Alza il contesto ad almeno 32768 e riavvia il motore."
    return [done]


# ---------- il file nella pagina ----------

def view(where, pi=False):
    """Il file da mostrare: [{n, text, own}]. own = la scrive il launcher. Commenti e testi che possono contenere una chiave sono ***.
    where = la cartella di OpenCode o, con pi, il file di Pi: anche li' il launcher scrive in providers."""
    try:
        text = (Path(where) if pi else target(where)).read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return []
    try:
        root = _tree(text)
    except ValueError:  # file rovinato: non si sa cosa contiene
        return [{"n": i + 1, "text": "***" if x.strip() else "", "own": False} for i, x in enumerate(text.splitlines())]
    swaps, own, shown_keys = [], [], SHOWN | PI_SHOWN if pi else SHOWN

    def walk(node, path):
        if isinstance(node.kids, dict):
            for k, (at, n) in node.kids.items():
                if not ours_at([*path, k]) and (not PLAIN_KEY.fullmatch(k) or OPAQUE.search(k)):
                    swaps.append((at, STRING.match(text, at).end(), '"***"'))
                walk(n, [*path, k])
        elif node.kids is not None:
            for n in node.kids:
                walk(n, path)
        elif node.value is not None and not isinstance(node.value, bool):
            safe = pi and ours_at(path) and not isinstance(node.value, str) or path and path[-1] in shown_keys and not any(PRIVATE.search(p) or HIDDEN.search(p) for p in path)
            shown = _bare(node.value) if safe else "***"
            if isinstance(shown, str) and not ours_at(path):
                shown = OPAQUE.sub("***", shown)
            if shown != node.value:
                swaps.append((node.start, node.end, json.dumps(shown, ensure_ascii=False)))

    def ours_at(path):
        return path == ["model"] and mine or path[:1] == ["providers"] and path[1:2] and path[1] in PROVIDERS

    ours = lambda v: (_pair(v) or ("",))[0] in PROVIDERS
    mine = pi or ours(root.value.get("model"))
    walk(root, [])
    if mine:
        kid = lambda node, k: node.kids.get(k) if isinstance(node.kids, dict) else None
        spans = [kid(root, "model")]
        if p := kid(root, "providers"):
            spans += [kid(p[1], n) for n in PROVIDERS]
        if (a := kid(root, "agents")) and (t := kid(a[1], "title")) and ours(_dig(t[1].value, "model")):
            spans.append(kid(t[1], "model"))
        if (r := kid(root, "policies")) and isinstance(r[1].kids, list):
            spans += [(n.start, n) for n in r[1].kids if n.value == RULE]
        own = [(text.count("\n", 0, s[0]), text.count("\n", 0, s[1].end)) for s in spans if s]
    for a, b in root.comments.items():
        swaps.append((a, b, "\n".join(["// ***" if text[a + 1] == "/" else "/* ***"] + ["***"] * text.count("\n", a, b))))
    for a, b, shown in sorted(swaps, reverse=True):
        text = text[:a] + shown + text[b:]
    return [{"n": i + 1, "text": x.rstrip("\r"), "own": any(a <= i <= b for a, b in own)} for i, x in enumerate(text.rstrip("\n").split("\n"))]
