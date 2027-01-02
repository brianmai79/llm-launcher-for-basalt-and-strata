"""LLM Launcher for Basalt and Strata: server locale e finestra."""
import ctypes
import hashlib
import http.client
import json
import os
import re
import secrets
import signal
import socket
import subprocess
import sys
import threading
import time
import tomllib
import webbrowser
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from statistics import mean
from urllib.parse import parse_qsl, urlsplit

import basalt
import bench
import bugs
import changes
import codex as codex_sync
import files
import harness
import hf
import history
import hw
import jobs
import novita
import opencode as opencode_sync
import release
import runner
import strata
import support
import terminal
import vault

HERE = Path(__file__).resolve().parent
TITLES = {"basalt": "Basalt", "strata": "Strata"}
CUT = re.compile(r"\.(part|joining)(\.|$)")  # un file arrivato a meta'
WEB = HERE / "web"
PORTS = range(47900, 47911)
TYPES = {".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".woff2": "font/woff2"}
PAGE = {p.name: p.read_bytes() for p in WEB.iterdir()}  # letti una volta: una pagina piu' nuova del programma chiederebbe dati che lui non ha
VERSION = hashlib.sha256(b"".join([*(p.read_bytes() for p in sorted(HERE.glob("*.py"))), *(PAGE[n] for n in sorted(PAGE))])).hexdigest()
PLACE = hashlib.sha256(str(HERE).lower().encode()).hexdigest()  # la cartella da cui gira, per riconoscerlo quando i file sono gia' cambiati
IDLE_SECONDS = 180  # i browser rallentano le pagine nascoste fino a un controllo al minuto
GRACE = 10  # una pagina ricaricata saluta e torna subito
NAME = "LLM Launcher for Basalt and Strata"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):  # con pythonw stderr non esiste
        pass

    def _send(self, status, body, kind="application/json"):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self'; img-src data:")
        self.end_headers()
        self.wfile.write(body)

    def _handle(self):
        port = self.server.server_address[1]
        try:  # letto sempre, anche se poi si rifiuta: con un corpo non letto Windows tronca la risposta
            self.body = self.rfile.read(min(max(int(self.headers.get("Content-Length") or 0), 0), 1 << 20))
        except ValueError:
            return self._send(400, {"error": "richiesta non leggibile"})
        # un sito esterno puo' puntare il suo dominio a 127.0.0.1: l'intestazione Host lo smaschera
        if self.headers.get("Host") not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            return self._send(403, {"error": "host non ammesso"})
        url = urlsplit(self.path)
        if url.path == "/ping":  # chi lo riapre sta per caricare la pagina
            self.server.last_seen = max(self.server.last_seen, time.monotonic() - IDLE_SECONDS + GRACE)
            return self._send(200, {"app": "engine-launcher", "version": VERSION, "place": PLACE, "busy": self.server.busy()})
        if url.path.startswith("/api/"):
            return self._api(url)
        name = "index.html" if url.path == "/" else url.path[1:]
        if self.command != "GET" or name not in PAGE:
            return self._send(404, {"error": "non trovato"})
        body = PAGE[name]
        if name == "index.html":
            body = body.replace(b"{{TOKEN}}", self.server.token.encode()).replace(b"{{LANG}}", self.server.lang().encode())
        self._send(200, body, TYPES.get(Path(name).suffix, "application/octet-stream"))

    def _api(self, url):
        if not secrets.compare_digest(self.headers.get("X-Launcher-Token", "").encode(), self.server.token.encode()):
            return self._send(403, {"error": "codice mancante"})
        now, page = time.monotonic(), self.headers.get("X-Launcher-Page", "")
        if url.path == "/api/bye":
            return self._bye(now, page)
        self.server.pages[page], self.server.last_seen, self.server.left = now, now, False
        self.server.ready.wait(60)  # la finestra si apre mentre l'elenco si sta ancora leggendo
        fn = self.server.api.get(url.path[5:])
        if not fn:
            return self._send(404, {"error": "non trovato"})
        args = dict(parse_qsl(url.query))
        if self.command == "POST":
            try:
                args = json.loads(self.body or b"{}")
            except ValueError:
                return self._send(400, {"error": "richiesta non leggibile"})
        try:
            self._send(200, fn(args))
        except Exception as e:  # l'errore arriva alla pagina
            self._send(500, {"error": str(e) or type(e).__name__})

    def _bye(self, now, page):
        """Una finestra si chiude: conta l'altra, se ce n'e' un'altra aperta."""
        srv = self.server
        srv.pages.pop(page, None)
        srv.left = not srv.pages  # una che non si sente da tempo puo' essere congelata: decide closed()
        srv.last_seen = max([now - IDLE_SECONDS + GRACE, *list(srv.pages.values())])
        self._send(200, {})

    do_GET = do_POST = _handle


class Server(ThreadingHTTPServer):
    allow_reuse_address = False  # su Windows lascerebbe due programmi sulla stessa porta


def make_server(port, token, api):
    srv = Server(("127.0.0.1", port), Handler)
    srv.daemon_threads = True
    srv.token, srv.api, srv.last_seen, srv.ready, srv.lang = token, api, time.monotonic(), threading.Event(), last_lang
    srv.pages, srv.left = {}, False
    srv.busy = lambda: False
    if api:
        srv.ready.set()
    return srv


def is_running(port):
    """Cio' che il launcher in ascolto dice di se', o None."""
    try:
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=1)
        c.request("GET", "/ping")
        said = json.loads(c.getresponse().read())
        return said if said.get("app") == "engine-launcher" else None
    except (OSError, ValueError, AttributeError, http.client.HTTPException):
        return None


def _replace(port, token):
    """Chiude il launcher di un'altra versione e ne prende la porta. Chiude solo lui: i motori che ha acceso restano accesi."""
    try:
        os.kill(runner.owner(port), signal.SIGTERM)
    except (OSError, TypeError):  # gia' chiuso da solo, o non si puo' chiudere: decide la porta
        pass
    for _ in range(20):
        try:
            return make_server(port, token, {})
        except OSError:
            time.sleep(0.25)
    return None


def close(ports=PORTS):
    """Per l'installer: chiude il launcher aperto da questa cartella. 2 = resta aperto, perche' lavora o perche' non si puo' chiudere."""
    for port in ports:
        found = is_running(port) if _listening(port) else None
        if not found or found.get("place") != PLACE:
            continue
        if found.get("busy"):
            return 2
        pid = runner.owner(port)
        born = pid and runner.born(pid)
        try:
            os.kill(pid, signal.SIGTERM)
        except PermissionError:  # aperto come amministratore
            return 2
        except (OSError, TypeError):  # gia' chiuso da solo
            continue
        for _ in range(40):  # finche' vive tiene aperti i suoi file
            if runner.born(pid) != born:
                break
            time.sleep(0.25)
        else:
            return 2
    return 0


def should_exit(now, last_seen, busy):
    return not busy and now - last_seen > IDLE_SECONDS


def closed(now, srv, app, window):
    """Vero quando il launcher deve chiudersi. window() = la finestra c'e' ancora: il browser puo' congelarne una ridotta a icona, e il modello acceso serve agli harness."""
    if not should_exit(now, srv.last_seen, False) or not srv.left and app.lit() and window():
        return False
    job = app.job.state()
    if job["running"] and job["step"]:  # un avvio senza piu' finestra non serve; download e prove invece finiscono
        app.job.cancel()
    return not job["running"]


def after_sleep(now, previous, last_seen):
    """Il ciclo gira ogni 5 secondi: un salto lungo vuol dire PC sospeso, non finestra chiusa."""
    return now if now - previous > 60 else last_seen


def start(ports=PORTS):
    """(server gia' in ascolto, None), oppure (None, porta) se il launcher e' gia' aperto. Uno di un'altra versione si sostituisce, se non sta lavorando."""
    for port in ports:
        token = secrets.token_urlsafe(24)
        try:
            srv = make_server(port, token, {})
        except OSError:  # si bussa solo alle porte occupate: su una chiusa Windows fa aspettare un secondo
            if not (found := is_running(port)):
                continue
            if found.get("place", PLACE) != PLACE:  # una copia in un'altra cartella ha i suoi dati: si apre accanto
                continue
            srv = None if found.get("version") == VERSION or found.get("busy") else _replace(port, token)
            if not srv:
                return None, port
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        return srv, None
    raise SystemExit("Porte da 47900 a 47910 tutte occupate.")


def edge():
    return next((e for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles")) if (e := Path(base or "") / "Microsoft/Edge/Application/msedge.exe").is_file()), None)


def open_window(port):
    url = f"http://127.0.0.1:{port}/"
    if exe := edge():
        subprocess.Popen([str(exe), f"--app={url}", "--window-size=1460,1060"])
    else:
        webbrowser.open(url)


def window_there():
    """Vero se la finestra del launcher e' ancora sullo schermo o tra le icone. Senza Edge e' una scheda, che da qui si vede solo se sta davanti: allora si risponde di si' e conta il saluto."""
    if not edge():
        return True
    found = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def look(h, _):
        text = ctypes.create_unicode_buffer(200)
        if ctypes.windll.user32.IsWindowVisible(ctypes.c_void_p(h)) and ctypes.windll.user32.GetWindowTextW(ctypes.c_void_p(h), text, 200) and NAME in text.value:
            found.append(h)
        return True
    ctypes.windll.user32.EnumWindows(look, None)
    return bool(found)


FOLLOW = re.compile(r"\w[\w.-]{0,95}(/\w[\w.-]{0,95})?", re.ASCII)  # un profilo o un repository di Hugging Face
HF_USER = re.compile(r"[\w.-]{0,96}", re.ASCII)  # vuoto = solo gli autori dei motori
WEEK = 7
LANGS = ("it", "en")
FULL_GIB = 3  # senza motori accesi, Windows e il browser ne usano 1-2
SETTLE = 1.5
CHOSEN = ("max-context", "ctx", "vision", "drafter", "drafting")  # cio' che cambia da una combinazione all'altra
OPEN_SECONDS = 60
DISK_SECONDS = 4  # per ognuna delle letture
DISK_READS = ("In fila, file grandi", "A caso, blocchi 2 MiB", "A caso, blocchi 64 KiB", "A caso, blocchi 4 KiB")
RETRY_SECONDS = 3600  # senza rete il controllo periodico non riprova a ogni giro


def check_due(now, checked_at, days):
    """days = 0: solo a mano."""
    if not days:
        return False
    try:
        return now - datetime.fromisoformat(checked_at) >= timedelta(days=days)
    except (TypeError, ValueError):
        return True


def newer(a, b):
    return [int(x) for x in re.findall(r"\d+", a or "")] > [int(x) for x in re.findall(r"\d+", b or "")]


def read_json(path, default):
    try:
        got = json.loads(Path(path).read_text(encoding="utf-8"))
        return got if isinstance(got, type(default)) else default
    except (OSError, ValueError):
        return default


def write_json(path, value):
    tmp = Path(path).with_suffix(".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def keep_aside(path):
    """Prima di riscrivere un file: se il contenuto non si capisce ne tiene una copia. False se adesso non si legge: allora non va riscritto."""
    try:
        json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        pass
    except ValueError:
        path.replace(path.with_name(path.stem + "-rovinato.json"))
    except OSError:
        return False
    return True


def last_lang(data=HERE / "data"):
    """La lingua scelta l'ultima volta. Si legge dal file: la pagina si apre prima che l'elenco sia pronto."""
    got = read_json(Path(data) / "settings.json", {}).get("lang")
    return got if isinstance(got, str) and got in LANGS else LANGS[0]


class App:
    """Lo stato mostrato dalla pagina. Legge soltanto: non avvia motori e non scarica modelli."""

    def __init__(self, data=HERE / "data", engines=None, read_hw=hw.read, scan=hf.scan, old_params=Path.home() / "Desktop/engine-launcher-params.json",
                 codex=Path.home() / ".codex/config.toml", sync=None, opencode=None, pi=None):
        self.data, self.engines, self.read_hw, self.scan, self.codex = Path(data), engines or {"basalt": basalt, "strata": strata}, read_hw, scan, codex
        self.sync = sync or codex_sync.sync
        self.fresh, self.fresh_recipe, self.ask, self.read_load = hf.fresh, hf.fresh_recipe, strata.ask, hw.under_load
        self.read_bugs = bugs.scan
        self.read_support, self.support = support.update, None
        # Codex legge config.toml quando parte: codex.exe e' il suo motore, sia nell'app (lo accende ChatGPT.exe) sia nel terminale o in un editor
        self.codex_open, self.codex_errors = lambda: runner.opened("codex.exe", "ChatGPT.exe"), {}
        self.harness = harness
        written = read_json(self.data / "codex.json", {})
        self.codex_at, self.opencode_at = written.get("at"), written.get("opencode")
        # i fornitori scritti da qui in OpenCode e Pi; fino alla 1.21 non si segnavano
        self.wrote = {t: set(w) if isinstance(w := (written.get("wrote") or {}).get(t), list) else set(self.engines) for t in ("opencode", "pi")}
        self.opencode, self.opencode_sync = Path(opencode or opencode_sync.home()), opencode_sync.sync
        self.opencode_open, self.opencode_errors = harness.opencode_open, {}
        # Pi e Claude Code: per ognuno {at, engine, args, window}, cioe' l'ultima scrittura e la finestra aperta da qui
        self.pi, self.sync_pi, self.sync_claude, self.window_since = Path(pi or terminal.pi_file()), terminal.sync_pi, terminal.sync_claude, harness.since
        self.cli, self.cli_errors = {t: w if isinstance(w := written.get(t), dict) else {} for t in terminal.TITLES}, {t: {} for t in terminal.TITLES}
        self.open_file = lambda path: subprocess.Popen(["notepad.exe", str(path)])
        self.measured = read_json(self.data / "measured.json", {})
        self.ran = read_json(self.data / "caricati.json", {})
        self.own_key, self.using, self.paces = vault.load(self.data / "chiave-strata.bin"), {}, {}
        self.newest, self.answers, self.asking = {}, {}, {"fit": threading.Lock(), "args": threading.Lock()}
        self.job, self.lock, self.errors = jobs.Job(), threading.Lock(), []
        self.refreshing, self.revision, self.tried, self.card = threading.Lock(), 0, None, None
        self.data.mkdir(parents=True, exist_ok=True)
        self.blind = False  # impostazioni bloccate da un altro programma: quelle in memoria sono solo i default e non vanno salvate da sole
        try:
            (self.data / "settings.json").read_bytes()
        except FileNotFoundError:
            pass
        except OSError:
            self.blind = True
        self.settings = {"check_days": WEEK, "hf_user": "", **read_json(self.data / "settings.json", {}), "lang": last_lang(self.data)}
        self.settings["local"] = self.settings.get("local") is not False  # OpenCode solo con modelli di questo PC, finche' non si toglie la spunta
        if not isinstance(self.settings["hf_user"], str) or not HF_USER.fullmatch(self.settings["hf_user"]):
            self.settings["hf_user"] = ""
        homes = self.settings.get("homes")
        self.settings["homes"] = {n: p for n, p in homes.items() if isinstance(p, str)} if isinstance(homes, dict) else {}
        for k in ("follow", "mute", "chosen", "auto"):  # seguiti da qui, profili da non mostrare, versioni scelte, motori trovati da soli
            v = self.settings.get(k)
            self.settings[k] = v if isinstance(v, list) and all(isinstance(x, str) for x in v) else []
        if not isinstance(self.settings.get("seen"), str) or not release.TAG.fullmatch("v" + self.settings["seen"]):
            # fino alla 1.9 la versione letta non si segnava: chi ha gia' usato il launcher vede le novita', una copia appena installata no
            self.settings["seen"] = "1.9" if (self.data / "hf.json").exists() else release.NUMBER
            if keep_aside(self.data / "settings.json"):
                self._save(lambda _: {})
        release.tidy(self.data / "aggiornamento")
        for e in self.engines.values():
            if hasattr(e, "OWN"):
                e.OWN = self.data / "strata-profili"
        self.releases, self.asked, self.port = read_json(self.data / "releases.json", []), False, PORTS[0]
        try:
            self._release(), [r["file"] for r in self.releases], [release.order(r["version"]) for r in self.releases]
        except Exception:  # scritto da un'altra versione o a mano: lo riscrive il prossimo controllo
            self.releases = []
        self.handing = False  # l'aggiornamento e' pronto e chi lo installa puo' chiudere questo launcher
        self.rescan = False  # utente cambiato mentre c'era un altro lavoro
        self.updates = read_json(self.data / "updates.json", {})
        self.notes = read_json(self.data / "notes.json", {})  # cosa porta l'aggiornamento di ogni motore
        self.left = []  # file di modelli che non sono installati
        self.updated = set()  # motori aggiornati da quando il launcher e' aperto
        self.params_file, self.browsing = self.data / "params.json", threading.Lock()
        for n, path in self.settings["homes"].items():
            if hasattr(self.engines.get(n), "move"):
                self.engines[n].move(path)
        for n, paths in self.settings.get("folders", {}).items():
            if n in self.engines:
                self.engines[n].FOLDERS = [Path(p) for p in paths]
        self._seek()
        self.saved = self._load_params(old_params)
        self.mark = self.before = self._mark()
        self.refresh()

    def _load_params(self, old):
        for source in (self.params_file, old):
            try:
                # il launcher precedente usa "basalt|Nome del README": qui vale per tutte le versioni di quel modello
                return {k if source == self.params_file else k.split("|")[0] + "|" + basalt.norm(k.split("|")[1]): dict(v)
                        for k, v in json.loads(source.read_text(encoding="utf-8-sig")).items()}
            except OSError:
                continue
            except (ValueError, IndexError, AttributeError, TypeError):
                if source == self.params_file:  # il prossimo salvataggio lo riscriverebbe
                    source.replace(source.with_name("params-rovinato.json"))
        return {}

    def refresh(self):
        with self.refreshing:  # il controllo periodico e un file cambiato possono arrivare insieme
            self._refresh()

    def _refresh(self):
        cached, now = hf.load(self.data / "hf.json"), self.read_hw()
        versions = {n: e.version() for n, e in self.engines.items()}
        releases = support.load(self.data / "strata-support.json")
        found, catalogue = {}, None
        for name, engine in self.engines.items():
            more = {}
            try:
                if hasattr(engine, "catalog"):
                    more["remote_known"] = engine.catalog(self.data)
                if hasattr(engine, "read_catalog"):
                    catalogue = engine.read_catalog(now, self.data, self.refresh)
                    more["catalogue"] = catalogue["models"]
                found[name] = {"models": engine.list_models(now, cached["rows"], **more), "error": None}
            except Exception as e:  # un motore illeggibile non deve nascondere l'altro
                found[name] = {"models": [], "error": str(e) or type(e).__name__}
        rows, backed = self._official(found, cached, releases, catalogue)
        for n, f in found.items():  # di un profilo non piu' seguito resta quello che e' sul PC
            f["models"] = [m for m in f["models"] if m["path"] or m.get("pick") or not self._muted(m.get("repo")) or self._rest(n, m)]
        events = changes.record(self.data / "changes.json", self._snapshot(found, versions, now, [r for r in rows if not self._muted(r.get("repo"))], {a for a in cached["authors"] if not self._muted(a)}), datetime.now(timezone.utc).isoformat())
        left = [p for n, f in found.items() for m in f["models"] for p in self._leftover(n, m)]
        reports = bugs.load(self.data / "bugs.json")
        mine = {n: {"versions": [versions[n], *getattr(e, "engine_versions", list)()], "gpu": now.get("gpu")} for n, e in self.engines.items()}
        with self.lock:
            self.reports, self.mine, self.left = reports, mine, left
            self.found, self.hw, self.checked_at, self.versions = found, now, cached["checked_at"], versions
            self.authors = [a for a in cached["authors"] if a not in hf.OFFICIAL and not self._muted(a)]
            self.authors = [*(a for a in hf.OFFICIAL if a in cached["authors"]), *self.authors] or cached["authors"]
            self.hidden = [h for h in cached["hidden"] if not self._muted(h["repo"])] if "hidden" in cached else None
            self.support = backed
            moved = {m["was"]: m["id"] for f in found.values() for m in f["models"] if m.get("was")}  # fino alla 1.13 una versione scelta aveva il nome del file su Hugging Face
            if any(x in moved for x in self.settings["chosen"]):
                self.settings = {**self.settings, "chosen": list(dict.fromkeys(moved.get(x, x) for x in self.settings["chosen"]))}
            self.bases = {r["repo"]: r["base"] for r in cached["rows"] if r.get("base")}
            self.events, self.revision, self.read_at = events, self.revision + 1, datetime.now(timezone.utc).isoformat()

    def _official(self, found, cached, releases, catalogue):
        """Da quando Strata supporta i modelli del suo catalogo, e quali file per Strata pubblicati dai profili seguiti non ci sono. Restituisce le righe rimaste e cio' che la pagina dice del catalogo."""
        rows, e = cached["rows"], next((x for x in self.engines.items() if hasattr(x[1], "read_catalog")), None)
        if not e or not catalogue:
            return rows, None
        n = e[0]
        listed = {m["id"] if not m["path"] else f"{m['repo']}/{m['pick']['model']}": m for m in found[n]["models"] if m.get("pick")}
        old = {m["was"] for m in listed.values() if m.get("was")}
        names = {Path(f["path"]).name for m in listed.values() for f in m["files"]}
        out = [r for r in rows if r["engine"] == n and f"{r['repo']}/{r['version']}" not in old]
        since, news = support.history(releases, [*({"repo": m["repo"], "version": m["pick"]["model"], "files": m["files"]} for m in listed.values()), *out])
        for i, m in listed.items():
            m["since"] = since.get(i)
        for m in found[n]["models"]:
            custom = (m.get("profile") or {}).get("custom_source")
            m["unofficial"] = m.get("unofficial") or bool(custom) and not m.get("pick") and Path(str(custom)).name not in names
        left, why, told = {}, {}, {f"{r['repo']}/{r['version']}" for r in out if (r.get("recipe") or {}).get("files")}
        for r in out:
            if (r.get("recipe") or {}).get("missing"):
                why[f"{r['repo']}/{r['version']}"] = r["recipe"]["missing"]
            if f"{r['repo']}/{r['version']}" in told:
                continue
            if catalogue["version"] and not self._muted(r["repo"]):
                left.setdefault(r["repo"], []).append(r["version"])
        repos = {m["repo"] for m in listed.values()}
        if "hidden" in cached:  # il launcher non ne legge i file, ma stanno nel catalogo
            cached["hidden"] = [h for h in cached["hidden"] if h["repo"] not in repos]
        news = [{**x, "add": a, "drop": x["drop"]} for x in news for a in [[i for i in x["add"] if i in listed]] if a or x["drop"]]
        last = releases[-1] if releases else {"tag": None, "date": None}
        newer_one = last["tag"] if last["tag"] and catalogue["version"] and newer(last["tag"].removeprefix("v"), catalogue["version"]) else None
        return [r for r in rows if r["engine"] != n or f"{r['repo']}/{r['version']}" in {*old, *told}], {"why": why, "tag": last["tag"], "date": last["date"], "left": left, "news": news, "newer": newer_one, "total": len(listed), **{k: catalogue[k] for k in ("at", "version", "installed", "error", "waiting")}}

    def reread(self, _):
        """Il tasto Aggiorna: rilegge questo PC, senza rete."""
        self._seek()
        for e in self.engines.values():
            if hasattr(e, "ask_again"):
                e.ask_again()
        self.refresh()
        return {}

    # ---------- adattamento: cio' che cambia su questo PC si vede subito, cio' che sta in rete a intervalli ----------

    def _snapshot(self, found, versions, now, rows, whole):
        nets = {}
        for r in rows:
            if r.get("files"):  # un'area per profilo, o per repository se il profilo non si segue: aggiungere o lasciare non e' un cambiamento dei modelli
                author, name = r["repo"].split("/")
                area, key = (author, f"{name}/{r['version']}") if author in whole else (r["repo"], r["version"])
                nets.setdefault(f"Hugging Face: {area}", {})[key] = "".join(f["sha256"] or "" for f in r["files"])
        out = {"PC": {"scheda video": now.get("gpu"), "driver": now.get("driver"), "RAM": now.get("ram_gib") and f"{basalt.num(now['ram_gib'])} GiB"}, **nets}
        for n, e in self.engines.items():
            areas = e.snapshot(found[n]["models"], self.data) if hasattr(e, "snapshot") else {"": {"versione": versions[n]}}
            out.update({TITLES.get(n, n) + area: values for area, values in areas.items()})
        return out

    def _mark(self):
        """L'impronta di tutto cio' che puo' cambiare qui: file dei motori, modelli, profili, scheda, RAM."""
        def stamp(p):
            try:
                s = os.stat(p)
                return str(p), s.st_mtime_ns, s.st_size
            except OSError:
                return str(p), None, None
        now = self.read_hw()
        if now.get("vram_gib"):
            self.card = (now.get("gpu"), now.get("driver"), now["vram_gib"])
        return tuple(stamp(p) for e in self.engines.values() for p in getattr(e, "watched", list)()), self.card, now.get("ram_gib")

    def watch(self):
        """Chiamata ogni pochi secondi dal ciclo principale."""
        now = self._mark()
        if now == self.before != self.mark:  # fermo da un giro all'altro: un file che cresce si legge alla fine
            versions, self.mark = self.versions, now
            self.refresh()
            if versions != self.versions and self.settings["check_days"]:
                self.start_scan({})
        elif not all(p.exists() for p in self.left):  # cancellati a mano; di quanto crescono non importa
            self.refresh()
        self.before = now
        if self.settings["check_days"] and not self.asked and all(r["version"] != release.NUMBER for r in self.releases):
            self.asked = True  # le note di questa versione, se non le ha lette quella di prima
            try:
                self._ask_release()
            except Exception:  # riprova la prossima ricerca
                pass
        if self.rescan:
            self.rescan = not self.start_scan({})["started"]
        waited = self.tried is None or time.monotonic() - self.tried > RETRY_SECONDS
        due = check_due(datetime.now(timezone.utc), self.checked_at, self.settings["check_days"]) or (self.settings["check_days"] and (self.hidden is None or self._repos() and not self.reports["engines"]))
        if waited and due and self.start_scan({})["started"]:
            self.tried = time.monotonic()

    def set_settings(self, a):
        days, lang = a.get("check_days", self.settings["check_days"]), a.get("lang", self.settings["lang"])
        user = a.get("hf_user", self.settings["hf_user"])
        if type(days) is not int or not 0 <= days <= 365:
            raise ValueError("l'intervallo va da 0 (solo a mano) a 365 giorni")
        if not isinstance(lang, str) or lang not in LANGS:
            raise ValueError("lingua non disponibile")
        if not isinstance(user, str) or not HF_USER.fullmatch(user := user.strip()):
            raise ValueError("l'utente di Hugging Face può avere solo lettere, numeri, punti e trattini")
        with self.lock:
            settings = {**self.settings, "check_days": days, "lang": lang, "hf_user": user}
            write_json(self.data / "settings.json", settings)
            changed = user != self.settings["hf_user"]
            self.settings, self.tried = settings, None
        if changed:
            self.rescan = not self.start_scan({})["started"]
        return {"settings": settings}

    def _muted(self, name):
        """Un profilo, o un repository, che hai smesso di seguire qui. Un repository aggiunto a mano vale piu' del suo profilo."""
        name = (name or "").lower()
        mute, follow = ([x.lower() for x in self.settings[k]] for k in ("mute", "follow"))
        return name.split("/")[0] in mute and name not in follow

    def _save(self, change):
        """`change` riceve le impostazioni di adesso, con il blocco preso: due salvataggi vicini si sommano."""
        with self.lock:
            settings = {**self.settings, **change(self.settings)}
            write_json(self.data / "settings.json", settings)
            self.settings = settings
        return {"settings": settings}

    def follow(self, a):
        """Segue o lascia un profilo o un repository. Vale solo qui: su Hugging Face non cambia niente."""
        name = a.get("name")
        name = re.sub(r"^(https?://)?(www\.)?huggingface\.co/", "", name.strip()) if isinstance(name, str) else ""
        name = "/".join(name.strip("/").split("/")[:2])
        if not FOLLOW.fullmatch(name):
            raise ValueError("scrivi il nome di un profilo o di un repository di Hugging Face, per esempio ukisai")
        low = name.lower()
        if low in hf.OFFICIAL and not a.get("on"):
            raise ValueError("i cataloghi dei motori si leggono sempre")

        def change(s):  # il profilo porta con se' i suoi repository
            both = {k: [x for x in s[k] if x.lower() != low and x.lower().split("/")[0] != low] for k in ("follow", "mute")}
            both["follow" if a.get("on") else "mute"].append(name)
            return both
        got = self._save(change)
        if a.get("on"):
            self.rescan = not self.start_scan({})["started"]
        self.refresh()
        return got

    def choose(self, a):
        """Una versione che interessa: resta nell'elenco dei modelli e nella Mappa anche se non e' sul PC."""
        i = a.get("id")
        if a.get("on") and not any(m["id"] == i for f in self.found.values() for m in f["models"]):
            raise ValueError("modello non in elenco")
        return self._save(lambda s: {"chosen": [x for x in s["chosen"] if x != i] + ([i] if a.get("on") else [])})

    def _repos(self):
        return {n: e.REPO for n, e in self.engines.items() if hasattr(e, "REPO")}

    def _reports(self, n, m):
        """Le segnalazioni aperte su questo modello. works: qui, con questa versione, si e' gia' caricato."""
        return {**bugs.about(self.reports, {**m, "engine": n}, self.mine[n]), "works": bool(m["path"]) and self.ran.get(self._key(n, m)) == self._proof(n, m)}

    def _proof(self, n, m):
        return [m.get("local_bytes"), *self.mine[n]["versions"]]

    def _ran(self, n, m):
        """Questo file con questi motori si e' caricato qui: le segnalazioni degli altri non lo fermano piu'."""
        with self.lock:
            self.ran = {**self.ran, self._key(n, m): self._proof(n, m)}
            write_json(self.data / "caricati.json", self.ran)

    def _doubt(self, n, m, new=False):
        """La domanda da fare prima di scaricare o avviare un modello che altri non riescono a caricare."""
        r = self._reports(n, m)
        if not r["stop"] or (r["works"] and not new):
            return None
        first = r["stop"][0]
        return f"Potrebbe non caricarsi: nel repository c'è una segnalazione aperta del {'/'.join(reversed(first['date'].split('-')))}, «{first['title']}»" + (f", e altre {len(r['stop']) - 1}." if len(r["stop"]) > 1 else ".")

    def _update_for(self, n):
        u = self.updates.get(n) or {}
        if "latest" in u:
            return u if newer(u["latest"], self.versions[n]) else None
        return u if u.get("parts") and u.get("for") == self.versions[n] else None

    def _news(self, n):
        """Cosa porta l'aggiornamento ai modelli sul PC. Vale solo per quello di cui si sono lette le note."""
        u, got = self._update_for(n), self.notes.get(n)
        try:
            if not u or got["for"] != [self.versions[n], self._published(u)]:
                return None
            return {**novita.about(got, [m for m in self.found[n]["models"] if m["path"]]), "releases": got["releases"]}
        except (KeyError, TypeError):  # mai lette, o scritte da un'altra versione: le riscrive il prossimo controllo
            return None

    def _codex(self):
        """Il modello scritto in Codex e se l'app e il terminale aperti l'hanno gia' letto: chiusa, pronta, vecchia (aperta prima della scrittura), aperta (non si sa)."""
        try:
            c = tomllib.loads(self.codex.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            c = {}
        changed = self.codex.stat().st_mtime if self.codex.is_file() else None
        app, terminal = ("chiusa" if t is None else "aperta" if self.codex_at is None else "pronta" if t >= self.codex_at else "vecchia" for t in self.codex_open())
        return {"model": c.get("model"), "provider": c.get("model_provider"), "context": c.get("model_context_window"), "errors": dict(self.codex_errors),
                "app": app, "terminal": terminal, "path": str(self.codex), "at": self.codex_at, "changed": changed}

    def _opencode(self):
        """Come _codex. OpenCode rilegge il file da solo: se e' aperto e' pronto, basta una sessione nuova."""
        file = opencode_sync.target(self.opencode)
        return {**opencode_sync.read(self.opencode), "errors": dict(self.opencode_errors), **dict(zip(("app", "terminal"), ("pronta" if t else "chiusa" for t in self.opencode_open()))),
                "path": str(file), "at": self.opencode_at, "changed": file.stat().st_mtime if file.is_file() else None, "local": self.settings["local"], "old": opencode_sync.old()}

    def _cli_file(self, t):
        return self.pi if t == "pi" else self.data / "claude-code.json"

    def _cli_stamp(self, t):
        file = self._cli_file(t)
        return file.stat().st_mtime_ns if file.is_file() else None

    def _cli(self, t):
        """Come _codex, per Pi e Claude Code: conta solo la finestra aperta da qui, le altre possono usare modelli diversi."""
        w, file = self.cli[t], self._cli_file(t)
        since = self.window_since(w.get("window"))
        state = "chiusa" if since is None else "pronta" if since >= (w.get("at") or 0) else "vecchia"
        return {**terminal.read(t, file, w.get("engine")), "errors": dict(self.cli_errors[t]), "app": state, "terminal": state, "path": str(file), "at": w.get("at"),
                "changed": file.stat().st_mtime if file.is_file() else None, "command": f"{t} {terminal.line(w['args'])}" if w.get("args") else None}

    @staticmethod
    def _tool(h):
        """Il programma a cui appartiene un harness."""
        return next((t for t in ("opencode", *terminal.TITLES) if isinstance(h, str) and h.startswith(t)), "codex")

    def _save_opened(self):
        try:
            write_json(self.data / "codex.json", {"at": self.codex_at, "opencode": self.opencode_at, "wrote": {t: sorted(w) for t, w in self.wrote.items()}, **self.cli})
        except OSError:
            pass  # si perde solo il «da riaprire» dopo aver riavviato il launcher

    def config(self, a):
        t = self._tool(a.get("harness"))
        if t in self.cli:
            return {"path": str(self._cli_file(t)), "lines": terminal.view(t, self._cli_file(t))}
        if t == "opencode":
            return {"path": str(opencode_sync.target(self.opencode)), "lines": opencode_sync.view(self.opencode)}
        return {"path": str(self.codex), "lines": codex_sync.view(self.codex)}

    def edit(self, a):
        t = self._tool(a.get("harness"))
        file = self._cli_file(t) if t in self.cli else opencode_sync.target(self.opencode) if t == "opencode" else self.codex
        if not file.is_file():
            raise ValueError(f"{file} non esiste ancora: lo crea il primo avvio di un modello")
        self.open_file(file)
        return {}

    def pick(self, a):
        """L'harness scelto nella pagina e la casella «Solo modelli locali» di OpenCode."""
        h, local = a.get("harness"), a.get("local")
        if h is not None and (not isinstance(h, str) or h not in self.harness.NAMES):
            raise ValueError("harness sconosciuto")
        if local is not None:
            if type(local) is not bool:
                raise ValueError("richiesta non leggibile")
            opencode_sync.only_local(self.opencode, local)
        return self._save(lambda _: {**({} if h is None else {"harness": h}), **({} if local is None else {"local": local})})

    def _own_find(self, n):
        """La cartella di questo motore non l'ha scelta l'utente: la segue il launcher."""
        return n not in self.settings["homes"] or n in self.settings["auto"]

    def _home(self, n):
        if not hasattr(self.engines[n], "home"):
            return None
        h = self.engines[n].home()
        return {**h, "auto": not h["problem"] and self._own_find(n)}

    def _seek(self):
        """Cerca i motori che non sono dove dovrebbero. Non cambia una cartella scelta a mano, ne' una su un disco staccato."""
        for n, e in self.engines.items():
            if self.blind or not hasattr(e, "search") or not self._own_find(n):
                continue
            h, known = e.home(), n in self.settings["homes"]
            try:
                if not h["problem"]:
                    if not known:  # da ricordare: se un giorno manca il disco, non se ne prende un'altra
                        self._move(n, h["path"], True)
                    continue
                disks = self.read_hw()["disks"]
                if not (known and Path(h["path"]).drive.upper() not in disks) and (found := e.search(disks)):
                    self._move(n, found, True)
            except (OSError, ValueError):  # impostazioni non scrivibili o un lavoro in corso: riprova la prossima volta
                pass

    def state(self, _):
        with self.lock:
            engines = {n: {"version": self.versions[n], "folder": str(self._bases(n)[0]), "disk": self._bases(n)[0].drive, "port": self.engines[n].PORT, "error": f["error"], "home": self._home(n), "update": self._update_for(n), "news": self._news(n), "updated": n in self.updated, "reports": bugs.general(self.reports, n, self.mine[n]),
                           "models": [{**{k: v for k, v in m.items() if k not in ("profile", "files", "was", "extras", "hw")}, "fit": self._fit(n, m), "reports": self._reports(n, m), "partial": self._partial(n, m), "rest": self._rest(n, m), "key": self._key_from(n, m), "drive": self._drive(n, m), "downloadable": bool(m.get("files")) and (not m.get("unofficial") or bool(m.get("recipe")) and not m["path"])} for m in f["models"]]} for n, f in self.found.items()}
            return {"hw": self.hw, "checked_at": self.checked_at, "read_at": self.read_at, "authors": self.authors, "hidden": self.hidden, "support": self.support, "bases": self.bases, "errors": self.errors, "engines": engines,
                    "release": self._release(), "settings": self.settings, "changes": self.events, "revision": self.revision, "history": history.load(self.data / "history.json"), "ssd": read_json(self.data / "ssd.json", {})}

    def live(self, _):
        return {"revision": self.revision, "waiting": self.rescan, "hw": self.read_hw(), "job": self.job.state(), "on": {n: self._on(n) for n in self.engines}, "codex": self._codex(), "opencode": self._opencode(), **{t: self._cli(t) for t in self.cli}, "harness": {h: self.harness.installed(h) for h in self.harness.NAMES}}

    def speed(self, a):
        n = a.get("engine")
        if n not in self.engines:
            raise ValueError("motore sconosciuto")
        return {"speed": runner.pace(self.engines[n].PORT, self.using.get(n, ""), self.paces)}

    # ---------- motori ----------

    def _mine(self, n):
        """La riga del motore avviato da qui, se e' ancora quello: resta valida anche riaprendo il launcher."""
        rec = read_json(self.data / "running.json", {}).get(n)
        if not rec or runner.born(rec["pid"]) != rec["born"]:
            return None
        pid = runner.owner(self.engines[n].PORT)  # il mio processo puo' essere vivo mentre sulla porta c'e' un altro motore
        return rec if not pid or runner.descends(pid, rec["pid"]) else None

    def _live_model(self, n):
        """Il modello acceso. La chiave che vuole si trova provando: quella dell'ultima volta, nessuna, poi quelle conosciute."""
        e = self.engines[n]
        known = [e.api_key(m, own)[0] for m in self.found[n]["models"] for own in (self.own_key, "")] if hasattr(e, "api_key") else []
        for key in dict.fromkeys([self.using.get(n, ""), "", *known]):
            if got := runner.live_model(e.PORT, key):
                self.using[n] = key
                return got

    def set_key(self, a):
        """La chiave API scritta nella pagina; vuota = toglila. Vale dal prossimo avvio."""
        value = str(a.get("value") or "").strip()
        if not hasattr(self.engines.get(a.get("engine")), "api_key"):
            raise ValueError("questo motore non usa una chiave")
        if value and not re.fullmatch(codex_sync.KEY, value, re.A) or 0 < len(value) < 8 or len(value) > 200:
            raise ValueError("la chiave va da 8 a 200 caratteri: lettere, cifre e . _ ~ + / = -")
        vault.save(self.data / "chiave-strata.bin", value)
        self.own_key = value
        return {}

    def _on(self, n):
        port = self.engines[n].PORT
        if not _listening(port):
            return None
        loaded = (runner.get(port, "/health") or {}).get("loaded") is True
        mine, model = self._mine(n), self._live_model(n) if loaded else None  # il nome c'e' gia' durante il caricamento
        return {"mine": bool(mine), "slug": model and model["slug"], "context": model and model["context"], "id": mine and mine["id"], **({"values": mine["values"]} if mine and "values" in mine else {})}

    def _remember(self, n, rec):
        write_json(self.data / "running.json", {**{k: v for k, v in read_json(self.data / "running.json", {}).items() if k != n}, **({n: rec} if rec else {})})

    def _who(self, n):
        """Il motore acceso sulla sua porta: numero del processo e come dirlo."""
        port = self.engines[n].PORT
        pid = runner.owner(port)
        if not pid:
            return None
        on = self._on(n) or {}
        return {"engine": n, "pid": pid, "mine": bool(on.get("mine")),
                "text": f"{TITLES.get(n, n)} è acceso sulla porta {port}" + (f" con {on['slug']}" if on.get("slug") else "") +
                        f" (processo {runner.name_of(pid)}, numero {pid}, {'avviato da qui' if on.get('mine') else 'non avviato da qui'})."}

    def _sig(self, n, m):
        """Cio' da cui dipende la memoria usata: se cambia qualcosa, la misura non vale piu'."""
        return {"motore": self.versions[n], "byte": m.get("local_bytes"), "scheda": [self.hw.get("gpu"), self.hw.get("vram_gib")],
                "valori": self._values(n, m)}

    def _fit(self, n, m):
        got = self.measured.get(self._key(n, m))
        if not got or {**got["sig"], "valori": None} != {**self._sig(n, m), "valori": None} or not self._alike(n, m, got["sig"]["valori"]):
            return m["fit"]
        return {**m["fit"], "v": "ok" if m["fit"]["v"] in ("?", "no") else m["fit"]["v"], "vram": got["vram"], "ram": got["ram"], "missing": None, "source": "misurato",
                "why": f"Caricato qui: {basalt.num(got['vram'])} GiB sulla scheda e {basalt.num(got['ram'])} di RAM, contesto compreso."}

    def _has(self, n, m):
        """Questo modello e' gia' acceso, con i parametri di adesso?"""
        on = self._on(n)
        same = bool(on and on["slug"]) and (on["id"] == m["id"] if on["id"] else on["slug"] == (m["version"] or "").lower())
        return same and ("values" not in on or self._alike(n, m, on["values"]))

    def _alike(self, n, m, was, rows=None):
        """I valori di allora sono quelli di adesso? Una voce che allora non c'era vale se e' rimasta come nel profilo."""
        rows = {p["key"]: p for p in rows or self.engines[n].params(m, self._saved_for(n, m))}
        return was.keys() - {"vision-mode"} <= rows.keys() and all(p["value"] == was.get(k, p.get("profile")) for k, p in rows.items())  # vision-mode adesso e' dentro vision

    def _values(self, n, m):
        return {p["key"]: p["value"] for p in self.engines[n].params(m, self._saved_for(n, m))}

    def start_engine(self, a):
        """Con "harness" esegue tutta la catena (motore, modello, file di configurazione, harness) e salta cio' che e' gia' fatto. None = nessun harness da aprire."""
        n, m, h = a.get("engine"), self._model(a), a.get("harness")
        if h is not None and (not isinstance(h, str) or h not in self.harness.NAMES):
            raise ValueError("harness sconosciuto")
        if h and not self.harness.installed(h):
            raise ValueError(f"{self.harness.NAMES[h]} non è installato su questo PC")
        if not m["path"]:
            raise ValueError("il modello non è sul PC")
        self._must_fit(self._ahead(n, m))
        if m.get("needs_update"):
            raise ValueError(f"la versione installata di {TITLES.get(n, n)} non conosce questo modello: aggiornala")
        loaded, c = "harness" in a and self._has(n, m), self._codex()
        reopen = h == "codex" and c["app"] != "chiusa" and not (loaded and c["app"] == "pronta" and self._aligned(n))
        busy, question = self._clear(a, f"Per avviare {m['name']} lo spengo: le richieste in corso si interrompono.", f"{m['name']} potrebbe non entrare.", None if loaded else self._doubt(n, m), loaded, reopen)
        return question or {"started": self.job.start(f"Avvio di {m['name']}", lambda job: self._chain(job, n, m, busy, h, loaded, reopen), n, h)}

    def _aligned(self, n):
        c, on = self._codex(), self._on(n)
        return bool(on and on["slug"]) and (c["provider"], c["model"]) == (n, on["slug"])

    def _chain(self, job, n, m, busy, h, loaded, reopen):
        text = "" if loaded else self._load(job, n, m, busy)
        if text is None:
            return
        job.at("config")
        ok, said = self._align(n, m["name"], job, h)
        text = f"{text} {said}".strip()
        job.update(100, text)
        if not h or not ok or job.cancelled:  # con il modello sbagliato nel file non si apre niente: il motivo e' gia' nel testo
            return
        name, t = self.harness.NAMES[h], self._tool(h)
        state = lambda: (self._cli(t) if t in self.cli else self._opencode() if t == "opencode" else self._codex())["app" if h in ("codex", "opencode") else "terminal"]
        if state() == "pronta":
            return
        job.at("harness")
        if h == "codex" and state() != "chiusa":
            if not reopen:  # aperto durante il caricamento: nessuno ha detto si' alla chiusura
                return job.update(100, f"{text} {name} è aperto con il modello di prima: chiudilo e riaprilo.")
            job.update(None, f"Chiudo {name}")
            self.harness.close()
        job.update(None, f"Apro {name}")
        if t in self.cli:
            self.cli[t]["window"] = self.harness.open(h, self.cli[t]["args"])
            self._save_opened()
        else:
            self.harness.open(h)
        end = time.monotonic() + OPEN_SECONDS
        while state() == "chiusa":
            if job.cancelled:
                return
            if time.monotonic() > end:
                raise RuntimeError(f"Il modello è acceso, ma {name} non si è aperto: aprilo tu.")
            time.sleep(0.3)
        job.update(100, f"{re.sub(r':\sriaprilo per usare il modello', '', text)} {name} è aperto.")

    def _clear(self, a, if_on, if_full, doubt=None, loaded=False, reopen=False):
        """(motori accesi da spegnere, domanda da fare prima oppure None). loaded: il modello c'e' gia', nessun motore si spegne."""
        busy = [] if loaded else [w for w in map(self._who, self.engines) if w]
        used = 0 if loaded else self.read_hw().get("vram_used_gib") or 0
        key = ",".join(str(w["pid"]) for w in busy) or ("scheda" if used >= FULL_GIB else None)
        asked = " ".join(filter(None, [key, doubt and "segnalato", reopen and "codex"]))
        if not asked or a.get("confirm") == asked:
            return busy, None
        text = " ".join([*(w["text"] for w in busy), if_on]) if busy else f"Sulla scheda ci sono già {basalt.num(used)} GiB occupati da altri programmi: {if_full}"
        return busy, {"confirm": " ".join(filter(None, [doubt, key and text, reopen and "Codex Desktop è aperto e legge il modello solo quando parte: lo chiudo e lo riapro, le risposte in corso si interrompono."])), "key": asked}

    @staticmethod
    def _must_fit(fit, what=""):
        if fit["v"] == "no":
            raise ValueError(f"non entra su questo PC ({what}): {fit['why']}" if what else f"non entra su questo PC: {fit['why']}")

    def _ahead(self, n, m):
        """La memoria con i parametri scelti adesso; quella di partenza se il motore non sa rifare il conto."""
        return self.preview({"engine": n, "id": m["id"]}).get("fit") or m["fit"]

    def _settled(self):
        """La memoria quando ha smesso di scendere: dopo la chiusura di un motore Windows la libera in qualche secondo."""
        now = self.read_hw()
        for _ in range(20):
            time.sleep(SETTLE)
            last, now = now, self.read_hw()
            if all((last.get(k) or 0) - (now.get(k) or 0) < 0.15 for k in ("vram_used_gib", "ram_used_gib")):
                break
        return now

    def _load(self, job, n, m, busy):
        """Accende il modello: il testo che lo dice, o None se annullato."""
        engine = self.engines[n]
        job.at("engine")
        for w in busy:
            job.update(None, f"Spengo {TITLES.get(w['engine'], w['engine'])}")
            self._kill(w)
        before = self._settled() if busy else self.read_hw()
        sig, log = self._sig(n, m), self.data / f"{n}.log"
        rows = engine.params(m, self._saved_for(n, m))
        if hasattr(engine, "prepare"):
            engine.prepare(job, m, rows)
            if job.cancelled:
                return None
        plan = engine.command(m, rows, self.data, **({"own_key": self.own_key} if hasattr(engine, "api_key") else {}))
        self.using.pop(n, None)
        for line in [f"Avvio: {' '.join(plan['argv'])}", *plan["lines"]]:
            job.log(runner.clean(line))
        begin = time.monotonic()
        proc = runner.launch(plan, log)
        self._remember(n, {"pid": proc.pid, "born": runner.born(proc.pid), "id": m["id"], "values": sig["valori"]})
        job.at("model")
        try:
            if not runner.wait(proc, engine.PORT, log, job, m["name"]):
                return self._remember(n, None)
        finally:
            runner.mask(log)
        self._ran(n, m)
        took, after = round(time.monotonic() - begin), self.read_hw()
        if after.get("vram_used_gib") is not None and before.get("vram_used_gib") is not None:
            got = {"sig": sig, **{k: round(after[f"{k}_used_gib"] - before[f"{k}_used_gib"], 1) for k in ("vram", "ram")}}
            if min(got["vram"], got["ram"]) > 0:
                with self.lock:
                    self.measured = {**self.measured, self._key(n, m): got}
                    write_json(self.data / "measured.json", self.measured)
                job.log(f"Memoria usata: {basalt.num(got['vram'])} GiB di scheda, {basalt.num(got['ram'])} GiB di RAM")
            else:
                job.log("Memoria non misurata: nel frattempo altri programmi ne hanno liberata.")
        return f"{m['name']} acceso in {took} secondi."

    def _align(self, n, name, job, h=None):
        """(riuscito, cosa dire). Il motore resta acceso anche se l'harness non si allinea."""
        t = self._tool(h)
        tool, errors = (terminal.TITLES[t], self.cli_errors[t]) if t in self.cli else ("OpenCode", self.opencode_errors) if t == "opencode" else ("Codex", self.codex_errors)
        stamp = lambda: self._cli_stamp(t) if t in self.cli else file.stat().st_mtime_ns if t == "opencode" and (file := opencode_sync.target(self.opencode)).is_file() else None
        before = stamp()
        if t in self.wrote:
            self.wrote[t] = {n, *(self.wrote[t] if (self.opencode_at if t == "opencode" else self.cli["pi"].get("engine")) else ())}
        try:
            live = self._live_model(n)
            if not live:
                raise ValueError("il motore non dice quale modello ha caricato")
            values = (self._mine(n) or {}).get("values") or {}
            effort = values.get("effort") or values.get("reasoning-effort")  # il nome in Strata, quello in Basalt
            effort = None if effort == basalt.BY_MODEL else effort
            # Strata non elenca i livelli del modello: vale quello con cui e' partito
            known = live["efforts"] or (effort and list(dict.fromkeys(["none", "high", {"off": "none", "on": "high"}.get(effort, effort)])) or [])
            live = {**live, "name": name, "effort": effort, "efforts": known}
            if t in self.cli:
                lines, args = (self.sync_pi if t == "pi" else self.sync_claude)(n, live, self._cli_file(t), self.using[n], self.settings["lang"])
                self.cli[t] = {**self.cli[t], "engine": n, "args": args, **({} if args == self.cli[t].get("args") else {"at": time.time()})}  # argomenti diversi: la finestra di prima non li ha
                self._save_opened()
            else:
                lines = self.opencode_sync(n, live, self.opencode, self.using[n], self.settings["lang"], self.settings["local"]) if t == "opencode" else self.sync(n, live, self.codex.parent, self.using[n], self.settings["lang"])
        except (OSError, ValueError) as e:
            if stamp() != before:  # il file e' scritto anche se il controllo dopo non riesce: le finestre di prima non lo hanno, e va ripristinato
                if t in self.cli:
                    self.cli[t].update(at=time.time(), engine=n)
                else:
                    self.opencode_at = time.time()
                self._save_opened()
            errors[n] = str(e)
            return False, f"{tool} non è allineato: {e}"
        errors.pop(n, None)
        if "Attenzione:" in "".join(lines[-1:]):
            errors[n] = lines[-1]
        if not "".join(lines[-1:]).startswith(f"{tool} era già allineato"):  # la riga può proseguire con un avvertimento
            if t in self.cli:
                self.cli[t]["at"] = time.time()
            elif t == "opencode":
                self.opencode_at = time.time()
            else:
                self.codex_at = time.time()
            self._save_opened()
        for line in lines:
            job.log(line)
        return True, " ".join(lines[-1:])

    def align(self, a):
        n = a.get("engine")
        if n not in self.engines or not _listening(self.engines[n].PORT):
            raise ValueError("il motore è spento")
        mine = self._mine(n)
        with self.lock:
            m = next((m for m in self.found[n]["models"] if mine and m["id"] == mine["id"]), None)
        live = self._live_model(n)
        return {"text": self._align(n, m["name"] if m else live["slug"] if live else "", self.job, a.get("harness"))[1]}

    def _kill(self, who):
        mine = self._mine(who["engine"]) if who["mine"] else None
        for pid in {who["pid"], *([mine["pid"]] if mine else [])}:
            runner.kill(pid)
        runner.free(self.engines[who["engine"]].PORT)
        self._remember(who["engine"], None)
        runner.mask(self.data / f"{who['engine']}.log")

    def stop_engine(self, a):
        if a.get("engine") not in self.engines:
            raise ValueError("motore sconosciuto")
        who = self._who(a["engine"])
        if not who:
            raise ValueError("il motore è già spento")
        if not who["mine"] and a.get("confirm") != str(who["pid"]):
            return {"confirm": who["text"] + " Lo spengo lo stesso? Le richieste in corso si interrompono.", "key": str(who["pid"])}
        self._kill(who)
        text = self.restore({who["engine"]})
        return {"stopped": True, **({"text": text} if text else {})}

    def restore(self, gone):
        """Rimette le configurazioni di prima negli harness scritti da qui che indicano un motore in gone. Restituisce cosa l'utente deve sapere."""
        said = []
        for t, wrote, back in (("codex", self.codex_at, lambda: codex_sync.restore(self.codex.parent, gone)), ("opencode", self.opencode_at, lambda: opencode_sync.restore(self.opencode, gone & self.wrote["opencode"])),
                               ("pi", self.cli["pi"].get("engine"), lambda: terminal.restore_pi(self.pi, gone & self.wrote["pi"]))):
            if not wrote:
                continue
            try:
                if not back():
                    continue
            except (OSError, ValueError) as e:
                said.append(f"Configurazione di prima non ripristinata: {e}")
                continue
            if t == "codex":
                self.codex_at = None
                if self.codex_open()[0] is not None:
                    said.append("Codex Desktop è aperto e legge la configurazione solo quando parte: chiudilo e riaprilo per tornare alle tue impostazioni.")
                continue
            self.wrote[t] -= gone
            if not self.wrote[t] and t == "opencode":
                self.opencode_at = None
            elif not self.wrote[t]:
                self.cli["pi"] = {"window": self.cli["pi"].get("window")}
        self._save_opened()
        return " ".join(said)

    def recover(self):
        """All'apertura: se l'ultima volta il launcher si e' chiuso di colpo, gli harness indicano un motore che non c'e' piu'."""
        return self.restore({n for n, e in self.engines.items() if not _listening(e.PORT)})

    def lit(self):
        """Un motore acceso, anche di altri: gli harness possono usarlo."""
        return any(_listening(e.PORT) or self._mine(n) for n, e in self.engines.items())

    def shut(self):
        """La finestra e' chiusa: spegne i motori avviati da qui e rimette tutti gli harness com'erano."""
        for n in self.engines:
            try:
                if mine := self._mine(n):
                    self._kill({"engine": n, "pid": mine["pid"], "mine": True})
            except Exception:  # uno che non si spegne non ferma il resto
                pass
        self.restore(set(self.engines))

    # ---------- prove ----------

    def _offered(self, n, m):
        return self.engines[n].choices(m, self.engines[n].params(m, self._saved_for(n, m)), self.hw)

    def _tried(self, n, m):
        return [r for r in history.load(self.data / "history.json") if r["engine"] == n and r["model"] == (m.get("version") or m["id"])]

    def choices(self, a):
        """Cio' che si puo' provare, e quanto dura una combinazione secondo le prove gia' fatte."""
        n, m = a.get("engine"), self._model(a)
        return {**self._offered(n, m), "minutes": self._lasts(n, m, False), "quick": self._lasts(n, m, True)}

    def _fit_picked(self, n, m, drafter, context, vision):
        e, mine = self.engines[n], self._saved_for(n, m)
        rows = hasattr(e, "fit_with") and e.params(m, {**mine, **e.pick(e.params(m, mine), drafter, context, vision)})
        got = self.measured.get(self._key(n, m))
        if rows and got and {**got["sig"], "valori": None} == {**self._sig(n, m), "valori": None} and self._alike(n, m, got["sig"]["valori"], rows):  # con questi valori si e' gia' caricato qui
            return {**m["fit"], "v": "ok"}
        return rows and e.fit_with(m, rows, self.hw) or m["fit"]

    def _lasts(self, n, m, short):
        """Minuti di una combinazione: la media delle ultime, o una stima se non ce ne sono."""
        took = [r["seconds"] for r in self._tried(n, m) if r.get("seconds") and bool(r.get("short")) == short][-6:]
        slow = self._fit(n, m)["v"] == "lento"
        return max(1, round(sum(took) / len(took) / 60)) if took else (3 if slow else 1) if short else 30 if slow else 3

    def results(self, a):
        gone = str(a.get("id")).removeprefix("storico/")  # provato in passato e non piu' in elenco: resta solo lo storico
        rows = self._tried(a.get("engine"), {"id": gone} if gone != a.get("id") else self._model(a))
        out = [{"vision": v, "tests": {t: got for t in dict.fromkeys(t for r in rows for t in r["speeds"]) if (got := history.compare(rows, v, t))}} for v in (False, True)]
        return {"visions": [x for x in out if x["tests"]]}

    @staticmethod
    def _label(want):
        k = want["context"] / 1024
        return f"{want['name']}, contesto {f'{k / 1024:g}M' if k >= 1024 else f'{k:g}K'}" + (", visione accesa" if want["vision"] else "")

    def bench(self, a):
        """Prova ogni combinazione chiesta di uno o piu' modelli, uno alla volta. Ognuna si salva appena finita."""
        asked, short = a.get("models", [a]), a.get("short") is True
        if not isinstance(asked, list) or not asked or not all(isinstance(x, dict) for x in asked):
            raise ValueError("scegli almeno un modello")
        runs = [self._wanted(x, short) for x in asked]
        if len({(n, m["id"]) for n, m, _ in runs}) < len(runs):
            raise ValueError("lo stesso modello è chiesto due volte")
        busy, question = self._clear(a, "Per la prova lo spengo: le richieste in corso si interrompono. Alla fine resta spento.", "la prova può fallire e i numeri si possono falsare. Meglio chiuderli prima.",
                                     " ".join(f"{m['name']}. {d}" if len(runs) > 1 else d for n, m, _ in runs if (d := self._doubt(n, m))))
        name = runs[0][1]["name"] if len(runs) == 1 else f"{len(runs)} modelli"
        return question or {"started": self.job.start(f"Prova di {name}", lambda job: self._bench(job, name, runs, busy), runs[0][0])}

    def _wanted(self, a, short):
        """(motore, modello, combinazioni) di una richiesta controllata."""
        n, m = a.get("engine"), self._model(a)
        if not m["path"]:
            raise ValueError("il modello non è sul PC")
        offered = self._offered(n, m)
        allowed = {"drafters": [d["id"] for d in offered["drafters"]], "contexts": [c["tokens"] for c in offered["contexts"] if not c["no"]], "visions": offered["vision"]}
        for k, ok in allowed.items():
            if not isinstance(a.get(k), list) or not a[k] or any(type(x) is not type(ok[0]) or x not in ok for x in a[k]):
                raise ValueError("scegli almeno un drafter, un contesto e uno stato della visione tra quelli offerti")
        names, top, seen = {d["id"]: d["name"] for d in offered["drafters"]}, max(a["contexts"]), max(a["visions"])
        for d in a["drafters"]:  # il contesto piu' lungo e la visione occupano di piu': se entra cosi', entrano anche le altre combinazioni
            self._must_fit(self._fit_picked(n, m, d, top, seen), self._label({'name': names[d], 'context': top, 'vision': seen}))
        return n, m, [{"drafter": d, "name": names[d], "lit": allowed["drafters"][0], "context": c, "vision": v, "short": short} for c in sorted(set(a["contexts"])) for v in sorted(set(a["visions"])) for d in allowed["drafters"] if d in a["drafters"]]

    def skip(self, a):
        """Salta il modello in prova: si passa al prossimo e quello che è salvato resta."""
        if type(a.get("run")) is not int or not self.job.state()["plan"]:
            raise ValueError("non c'è una prova in corso")
        self.job.skip(a["run"])
        return {}

    def _phases(self, n, want):
        load, quality, last = "Carica il modello", ["Domande"] if want["quality"] else [], ["Testi del confronto", *(["Immagini"] if want["vision"] and not want["short"] else [])]
        return [load, *last] if want["short"] else ["Velocità", load, *quality, *last] if self.engines[n].ALONE else [load, "Velocità", "Domande", *last]

    def _bench(self, job, name, runs, busy):
        job.plan([{"engine": n, "id": m["id"], "name": m["name"], "minutes": self._lasts(n, m, todo[0]["short"]), "combos": [{"label": self._label(w), "state": "wait"} for w in todo]} for n, m, todo in runs])
        for w in busy:
            job.update(None, f"Spengo {TITLES.get(w['engine'], w['engine'])}")
            self._kill(w)
        if busy:
            self._settled()
        saved, failed, total = 0, [], sum(len(todo) for *_, todo in runs)
        steps = [(r, i, want) for r, (*_, todo) in enumerate(runs) for i, want in enumerate(todo)]
        for at, (r, i, want) in enumerate(steps):
            n, m, _ = runs[r]
            if not i:
                job.part(r)
                quality = {}  # il drafter non cambia le risposte: la qualita' si misura una volta per contesto
            if job.stopped:
                break
            if job.cancelled:  # modello saltato
                job.combo(i, state="skip")
                continue
            label = (f"{m['name']}, " if len(runs) > 1 else "") + self._label(want)
            want = {**want, "quality": not want["short"] and want["context"] not in quality}
            job.combo(i, self._phases(n, want), state="run")
            job.update(100 * at / total, f"Combinazione {at + 1} di {total}: {label}")
            if at:  # la scheda deve tornare libera: altrimenti il primo drafter e' sempre favorito
                self._settled()
            try:
                row = self._measure(job, n, m, want)
                if row:
                    quality.setdefault(want["context"], row["quality"])
                    if not row["quality"] and quality[want["context"]]:  # la stessa misura: nelle medie conta una volta
                        row.update(quality=quality[want["context"]], copied=True)
                    history.add(self.data / "history.json", row)
            except Exception as e:  # anche un formato cambiato con un aggiornamento: le altre combinazioni si provano lo stesso
                if job.cancelled:  # interrotta a meta': non e' un difetto del modello
                    job.combo(i, state="skip")
                    continue
                failed.append(f"{label}: {e}")
                job.combo(i, state="no", why=str(e))
                job.log(f"Non salvata. {failed[-1]}")
                continue
            if not row:
                job.combo(i, state="skip")
                continue
            job.combo(i, state="ok", right=(row["quality"] or {}).get("right"), speed=history.speed([s["mean"] for s in (row["common"] or row["speeds"]).values()])["mean"])
            saved += 1
            job.log(f"Salvata. {label}: " + ", ".join(f"{t} {s['mean']}" for t, s in (row["speeds"] or row["common"]).items()) + f" token al secondo, {row['watt']} W")
        text = f"{saved} {'combinazione' if saved == 1 else 'combinazioni'} su {total}"
        if failed and not saved and not job.cancelled:
            raise RuntimeError(failed[0])
        job.update(100, f"{name}, prova salvata: {text}." + "".join(f" Non riuscita {f.rstrip('.')}." for f in failed[:2]))

    def _measure(self, job, n, m, want):
        """Una riga dello storico, None se annullata. Alla fine il motore e' sempre spento. want["short"] = solo i testi comuni."""
        e, begin, mine, log = self.engines[n], time.monotonic(), self._saved_for(n, m), self.data / f"{n}.log"
        picked = e.pick(e.params(m, mine), want["drafter"], want["context"], want["vision"])
        rows = e.params(m, {**mine, **picked})
        lit = {**mine, **e.pick(e.params(m, mine), want["lit"], want["context"], want["vision"])}  # senza drafter le bozze sono 0: per confrontare vale la lunghezza di quando e' acceso
        keyed = hasattr(e, "api_key")
        key = e.api_key(m, self.own_key)[0] if keyed else ""
        if hasattr(e, "prepare"):
            e.prepare(job, m, rows)
            if job.cancelled:
                return None
        plan = e.command(m, rows, self.data, **({"own_key": self.own_key} if keyed else {}))
        watts = bench.Watts(self.read_load)
        got, texts = {}, None
        if e.ALONE and not want["short"]:
            job.phase("Velocità", "3 giri")
            with watts:
                got = e.measure(job, m, plan, want, self.data, key)
        images = None

        def also(what, fn):
            """Quello che si aggiunge alle velocita': se non riesce, le velocita' gia' misurate si salvano lo stesso."""
            try:
                return fn()
            except Exception as err:
                job.log(f"{what}: da misurare, non riuscita. {err}")
        if got is not None and not job.cancelled:
            job.phase("Carica il modello")
            proc = runner.launch(plan, log)
            self._remember(n, {"pid": proc.pid, "born": runner.born(proc.pid), "id": m["id"]})
            try:
                if not runner.wait(proc, e.PORT, log, job, m["name"]):
                    return None
                if want["short"]:
                    if hasattr(e, "check_running"):
                        e.check_running(job, want, key)
                    with watts:
                        texts = bench.common(job, e.PORT, key)
                    got = {"speeds": {}, "short": True}
                elif not e.ALONE:
                    job.phase("Velocità")
                    with watts:
                        got = e.measure(job, m, plan, want, self.data, key)
                elif want["quality"]:
                    job.phase("Domande")
                    got["quality"] = {**(got.get("quality") or {}), **(also("Domande", lambda: self.ask(job, e.PORT)) or {})} or None
                if got and not want["short"] and not job.cancelled:
                    texts = also("Testi comuni", lambda: bench.common(job, e.PORT, key))
                if want["vision"] and got and not want["short"] and not job.cancelled:
                    images = also("Prova delle immagini", lambda: bench.images(job, e.PORT, key))
            except RuntimeError as err:
                if not got:
                    raise
                job.log(f"Il motore non è partito per testi comuni, domande e immagini: {err}. Le velocità restano valide.")
            finally:
                runner.kill(proc.pid)
                runner.mask(log)
                runner.free(e.PORT)
                self._remember(n, None)
        if not got or job.cancelled:
            return None
        self._ran(n, m)
        watt = watts.steady()
        if watt is None:
            job.log("Watt da misurare: la scheda non ha mai lavorato abbastanza da leggerne il limite.")
        return {"date": datetime.now(timezone.utc).isoformat(), "engine": n, "version": self.versions[n], "model": m.get("version") or m["id"], "bytes": m.get("local_bytes"), "watt": watt,
                "drafter": want["drafter"], "name": want["name"], "context": want["context"], "vision": want["vision"], "values": {r["key"]: r["value"] for r in rows if r["key"] in picked},
                "params": {r["key"]: r["value"] for r in e.params(m, lit) if r["key"] not in CHOSEN}, "profile": {r["key"]: r["profile"] for r in e.params(m, lit) if "profile" in r and r["key"] not in CHOSEN}, **got, "quality": got.get("quality"), "images": images, "common": texts, "seconds": round(time.monotonic() - begin)}

    def _heavy(self, n, m):
        """Il file piu' pesante del modello: sta sul disco che conta."""
        found = [p for p in self.engines[n].weights(m) if p.is_file()] if m["path"] and hasattr(self.engines[n], "weights") else []
        return max(found, key=lambda p: p.stat().st_size, default=None)

    def _drive(self, n, m):
        p = self._heavy(n, m)
        return p.drive if p else None

    def disk(self, a):
        """Velocita' di lettura del disco dove sta il modello. Legge soltanto."""
        file = self._heavy(a.get("engine"), self._model(a))
        if not file:
            raise ValueError("il modello non è sul PC")

        def work(job):
            job.update(None, f"Leggo dal disco {file.drive}")
            code, out, err = runner.run(job, ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(HERE / "ssd.ps1"), "-File", str(file), "-Seconds", str(DISK_SECONDS)], seconds=120)
            if job.cancelled:
                return
            got = [float(x) for x in out.split()] if not code else []
            names = DISK_READS
            if len(got) != len(names):
                raise ValueError(f"lettura del disco non riuscita: {err.strip()[:200]}")
            write_json(self.data / "ssd.json", {**read_json(self.data / "ssd.json", {}), file.drive: {"date": datetime.now(timezone.utc).isoformat()[:10], **dict(zip(names, got))}})
            job.update(100, f"Disco {file.drive} misurato")
        return {"started": self.job.start(f"Prova del disco {file.drive}", work)}

    def use(self, a):
        """Salva nel modello i parametri di una combinazione."""
        n, m = a.get("engine"), self._model(a)
        offered = self._offered(n, m)
        if a.get("drafter") not in [d["id"] for d in offered["drafters"]] or a.get("context") not in [c["tokens"] for c in offered["contexts"]] or a.get("vision") not in offered["vision"]:
            raise ValueError("questa combinazione non è tra quelle del modello")
        return self.save({**a, "values": self.engines[n].pick(self.engines[n].params(m, self._saved_for(n, m)), a["drafter"], a["context"], a["vision"])})

    # ---------- file ----------

    def _partial(self, n, m):
        e = self.engines[n]
        if (m.get("pick") or m.get("recipe")) and not m["path"]:
            left, total = e.to_get(m, e.base_for(m))
            return int(100 * (total - left) / total) if total else 0
        return files.partial(e.folder_for(m), m["files"]) if m.get("files") and (not m["path"] or m.get("newer")) and hasattr(e, "folder_for") else 0

    def _leftover(self, n, m):
        e = self.engines[n]
        return e.leftover(m) if not m["path"] and hasattr(e, "leftover") else []

    def _rest(self, n, m):
        """I file di un modello che non e' installato. cut = un download fermo a meta' di un file; senza, sono interi: di solito li lascia chi toglie il modello da Strata tenendo i file."""
        left = self._leftover(n, m)
        whole = [p.name + "." for p in left if not CUT.search(p.name)]
        return {"cut": any(CUT.search(p.name) and not p.name.startswith(tuple(whole)) for p in left), "gib": max(.1, round(sum(p.stat().st_size for p in left if p.exists()) / files.GIB, 1))} if left else None

    def _key_from(self, n, m):
        """Da dove arriva la chiave API, mai la chiave. None = il motore non la chiede."""
        e = self.engines[n]
        return e.api_key(m, self.own_key)[1] if hasattr(e, "api_key") else None

    def _busy_with(self, n, m=None):
        """Un file in uso non si tocca. Di un motore non avviato da qui non si sa quale file usa."""
        on = self._on(n)
        if on and (not m or not on["mine"] or on["id"] == m["id"]):
            raise ValueError(f"{TITLES.get(n, n)} è acceso: spegnilo prima")

    def _bases(self, n):
        e = self.engines[n]
        return list(dict.fromkeys([*getattr(e, "FOLDERS", []), getattr(e, "MODELS_DIR", Path("C:/"))]))

    def place(self, a):
        """Dove andrebbe il modello e cosa resterebbe su ogni disco. Calcola soltanto."""
        n, m = a.get("engine"), self._model(a)
        e, disks, problem = self.engines[n], self.read_hw()["disks"], None
        base, fixed = e.base_for(m), bool(m["path"])  # la versione nuova di un file prende il posto di quella di adesso
        try:
            base = files.folder(a["folder"], disks) if a.get("folder") and not fixed else base
        except ValueError as err:
            problem, base = str(err), None
        need = [(base, e.to_get(m, base)[0] if m.get("pick") or m.get("recipe") else sum(f["bytes"] for f in m["files"]) - sum(min(p.stat().st_size, f["bytes"]) for f in m["files"] for p in [files.part_of(e.folder_for(m, base), f)] if p.is_file()))] if base else []
        draft = e.drafter(m, self.hw, base) if base and hasattr(e, "drafter") and not hasattr(e, "FAR") and m.get("files") else None
        extra = [(where, size) for size, where in (e.copies(m) if hasattr(e, "copies") else [])]
        if draft and draft.get("bytes") and not draft.get("included"):
            need.append((base, draft["bytes"]))
        near = None
        if base and m.get("recipe"):
            try:
                near = e.companions(m, base)
                need += [(base, f["bytes"]) for f in near.values() if f.get("bytes")]
            except ValueError as err:
                problem = str(err)
        gib = lambda needs, d: round(sum(size for where, size in needs if Path(where).drive.upper() == d) / files.GIB, 1)
        if not problem:
            try:
                files.room([*need, *extra], lambda p: disks.get(p.drive, {}).get("free_gib", 0) * files.GIB)
            except ValueError as err:
                problem = str(err)
        drives = []
        for d, x in disks.items():
            known = next((b for b in [*([base] if base else []), *self._bases(n)] if b.drive.upper() == d), Path(f"{d}/llm-models/{TITLES.get(n, n)}"))
            down, copy = gib(need, d), gib(extra, d)
            drives.append({"name": d, "label": x["label"], "removable": x["removable"], "total": x["total_gib"], "before": x["free_gib"], "download": down, "copy": copy,
                           "after": round(x["free_gib"] - down - copy, 1), "folder": str(known), "here": bool(base) and base.drive.upper() == d})
        return {"folder": str(base) if base else a["folder"], "target": str(e.folder_for(m, base)) if base else None, "usual": str(e.MODELS_DIR), "fixed": fixed, "drives": drives, "problem": problem, "drafter": draft, "near": near and {k: {x: f.get(x) for x in ("name", "bytes", "repo", "path")} for k, f in near.items()}}

    def browse(self, a):
        """La finestra di Windows per scegliere una cartella, in un processo suo: tkinter non sopporta i thread del server."""
        title = {"it": ("Dove salvo il modello", "Dove sta il motore"), "en": ("Where to save the model", "Where the engine is")}[self.settings["lang"]][bool(a.get("engine"))]
        code = ("import sys, tkinter; from tkinter import filedialog; r = tkinter.Tk(); r.withdraw(); r.attributes('-topmost', True); r.focus_force(); "
                "sys.stdout.buffer.write(filedialog.askdirectory(parent=r, initialdir=sys.argv[1], title=sys.argv[2]).encode())")
        if not self.browsing.acquire(blocking=False):
            raise ValueError("la finestra per scegliere la cartella è già aperta")
        try:
            r = subprocess.run([sys.executable, "-I", "-c", code, str(a.get("folder") or ""), title], capture_output=True, timeout=600, creationflags=hw.NO_WINDOW)
        except subprocess.TimeoutExpired:
            return {"folder": None}
        finally:
            self.browsing.release()
        if r.returncode:
            raise ValueError("la finestra non si è aperta: scrivi il percorso a mano")
        return {"folder": r.stdout.decode().replace("/", "\\") or None}

    def move_engine(self, a):
        """La cartella di un motore, scelta o cercata. Si cambia solo se li' il motore c'e' davvero."""
        n = a.get("engine")
        e, disks, auto = self.engines[n], self.read_hw()["disks"], bool(a.get("search"))
        base = None if auto else e.settle(files.folder(a.get("folder"), disks))
        if self.job.state()["running"]:
            raise ValueError("c'è un altro lavoro in corso")
        if auto and not (base := e.search(disks)):
            raise ValueError("non l'ho trovato in questo PC: scrivi o scegli la sua cartella")
        if problem := e.lacks(base):
            raise ValueError(problem)
        self._move(n, base, auto)
        self.refresh()
        return {}

    def _move(self, n, base, auto):
        e = self.engines[n]
        if self.job.state()["running"]:  # anche se e' partito durante la ricerca
            raise ValueError("c'è un altro lavoro in corso")
        with self.lock:
            old, back, before = e.MODELS_DIR, e.home()["path"], e.FOLDERS
            e.move(base)
            read = [e.MODELS_DIR if p == old else p for p in e.FOLDERS]
            if any(old.glob("*.basalt*")) and old != e.MODELS_DIR:  # modelli e download a meta' rimasti dov'erano: si leggono ancora
                read = [*(read or [e.MODELS_DIR]), old]
            e.FOLDERS = list(dict.fromkeys(read))
            settings = {**self.settings, "homes": {**self.settings["homes"], n: str(base)}, "auto": [*(x for x in self.settings["auto"] if x != n), *([n] if auto else [])], "folders": {**self.settings.get("folders", {}), n: [str(p) for p in e.FOLDERS]}}
            try:
                write_json(self.data / "settings.json", settings)
            except OSError:  # non salvata = non cambiata
                e.move(back)
                e.FOLDERS = before
                raise
            self.settings = settings

    def format(self, a):
        """Il drafter che il file pubblicato ha dentro. None se non c'e' niente da leggere."""
        e, m = self.engines[a.get("engine")], self._model(a)
        return {"drafter": e.drafter(m, self.hw) if hasattr(e, "FAR") and m.get("files") else None}

    def _use_folder(self, n, base, keep):
        """keep = d'ora in poi si scarica qui; altrimenti la cartella si continua solo a leggere."""
        old = self._bases(n)
        new = list(dict.fromkeys([base, *old] if keep else [*old, base]))
        if new != old:
            with self.lock:
                settings = {**self.settings, "folders": {**self.settings.get("folders", {}), n: [str(p) for p in new]}}
                write_json(self.data / "settings.json", settings)
                self.settings, self.engines[n].FOLDERS = settings, new

    def download(self, a):
        n, m = a.get("engine"), self._model(a)
        if not m.get("files"):
            raise ValueError("non c'è nessun file da scaricare")
        if m.get("unofficial") and not m.get("recipe"):
            raise ValueError("Strata non ha questo modello nel suo catalogo")
        self._must_fit(m["fit"])
        base = files.folder(a["folder"], self.read_hw()["disks"]) if a.get("folder") and not m["path"] else None
        if m["path"]:
            self._busy_with(n, m)
        if (doubt := self._doubt(n, m, new=True)) and a.get("confirm") != "segnalato":
            return {"confirm": doubt, "key": "segnalato"}

        def work(job):
            new = m
            try:
                if m.get("recipe"):
                    job.update(None, "Rileggo la pagina dell'autore")
                    if self.fresh_recipe(m) != m["recipe"]:
                        raise ValueError("l'autore ha cambiato file o istruzioni dall'ultimo controllo: premi «Cerca novità», rileggili e riprova")
                elif not m.get("pick"):  # quelli del catalogo li scarica e li controlla Strata
                    job.update(None, "Rileggo la pagina dell'autore")
                    now = self.fresh(m)  # dall'ultimo controllo il file puo' essere cambiato
                    hf.renew(self.data / "hf.json", m, now)
                    new = {**m, "files": now}
                if base:
                    self._use_folder(n, base, a.get("keep") is True)
                if hasattr(self.engines[n], "drafter"):
                    new = {**new, "drafter": self.engines[n].drafter(new, self.hw, base)}
                self.engines[n].download(job, new, **({"base": base} if base else {}))
            finally:
                self.refresh()
            if not job.cancelled:
                job.update(100, f"{m['name']} è sul PC{self._drafted(n, m, new.get('drafter') or {})}")
        return {"started": self.job.start(f"Download di {m['name']}", work)}

    def _drafted(self, n, m, promised):
        """Il drafter annunciato prima del download c'e' davvero?"""
        now = next((x for x in self.found.get(n, {}).get("models", []) if x["path"] and x.get("repo") == m.get("repo") and (x["version"] == m["version"] or [f["path"] for f in x["files"][:1]] == [f["path"] for f in m["files"][:1]])), None)  # Strata installa con un nome suo
        if not now or not promised.get("name"):
            return ""
        return f", con il suo drafter ({promised['name']})" if self.engines[n].drafted(now) else f", ma il drafter manca ({promised['name']}): funziona lo stesso, più lento"

    def delete(self, a):
        n, m = a.get("engine"), self._model(a)
        if m["path"]:
            if not (hasattr(self.engines[n], "idle") and self.engines[n].idle()):
                self._busy_with(n, m)
            gone, note = self.engines[n].removable(m)
        else:
            gone, note = [], ""
        gone = list(dict.fromkeys([*gone, *self.engines[n].leftover(m)]))
        with self.lock:
            rest = [x for x in self.found[n]["models"] if not x["path"] and x["id"] != m["id"]]
        needed = {p for x in rest for l in [self.engines[n].leftover(x)] if l and l[0] not in gone for p in l}  # l[0] e' il primo file: se e' anche qui sono lo stesso modello
        if shared := [p.name for p in gone if p in needed]:
            gone, note = [p for p in gone if p not in needed], f"Resta {', '.join(shared)}, che serve anche a un download interrotto. {note}"
        if not gone:
            raise ValueError(f"non c'è niente da eliminare. {note}".strip())
        if self.job.state()["running"]:
            raise ValueError("c'è un altro lavoro in corso")
        if used := next((p for p in gone if runner.in_use(p)), None):
            raise ValueError(f"{used.name} è in uso da un altro programma")
        size = sum(p.stat().st_size for p in gone)
        key = "|".join(f"{p}:{p.stat().st_size}" for p in gone)
        if a.get("confirm") != key:
            dirs = {p.parent for p in gone}
            shown = sorted(gone, key=lambda p: -p.stat().st_size)[:3]
            names = ", ".join(p.name for p in shown) + (f" e altri {len(gone) - 3} file" if len(gone) > 3 else "")
            again = " Si può riscaricare." if m.get("files") else " Nessuno dei profili che segui lo pubblica: potresti non ritrovarlo."
            return {"confirm": f"Elimino per sempre {names} ({basalt.num(size / files.GIB)} GiB) da {', '.join(sorted(str(d) for d in dirs if not dirs & set(d.parents)))}. {note}{again}", "key": key}
        try:
            for p in gone:
                p.unlink()
                p.with_name(p.name + ".done").unlink(missing_ok=True)  # il segno di Strata che il file e' completo
        except PermissionError:
            raise ValueError(f"{p.name} è in uso da un altro programma") from None
        finally:
            self.refresh()
        return {"deleted": True}

    @staticmethod
    def _published(u):
        return u.get("latest") or "; ".join(u["parts"])

    def update_engine(self, a):
        n = a.get("engine")
        u = self._update_for(n) if n in self.engines else None
        if not u:
            raise ValueError("nessun aggiornamento da installare")
        self._busy_with(n)
        key = self._published(u)
        if a.get("confirm") != key:
            what = f"alla versione {key}. Quella di adesso resta sul disco, e la nuova si usa solo se supera i controlli." if "latest" in u else f"con il suo comando: {key}."
            return {"confirm": f"Aggiorno {TITLES.get(n, n)} {what}", "key": key}

        def work(job):
            job.update(None, "Ricontrollo la versione pubblicata")
            self._ask_update(n, self.engines[n])
            now = self._update_for(n)
            if not now or self._published(now) != key:
                raise ValueError(f"nel frattempo è cambiata la versione pubblicata ({self._published(now) if now else 'nessuna novità'}). Se la vuoi, premi di nuovo Aggiorna")
            if job.cancelled:
                return
            self.engines[n].update(job)
            if not job.cancelled:
                self.updated.add(n)
                self.refresh()
                self._ask_update(n, self.engines[n])
                job.update(100, f"{TITLES.get(n, n)} aggiornato")
        return {"started": self.job.start(f"Aggiornamento di {TITLES.get(n, n)}", work)}

    def catalogue(self, _):
        """Senza Strata: scarica il suo componente ufficiale, che sa quali modelli supporta."""
        n, e = next((x for x in self.engines.items() if hasattr(x[1], "fetch_catalog_part")), (None, None))
        if not e or not e.home()["problem"]:
            raise ValueError("l'elenco lo dà la Strata installata")

        def work(job):
            job.update(None, "Cerco l'ultima versione di Strata")
            e.fetch_catalog_part(job, self.data)
            if not job.cancelled:
                job.update(None, "Leggo quali modelli supporta Strata")
                self.refresh()
                if self.support["error"]:
                    raise ValueError(f"Strata non ha dato l'elenco dei modelli: {self.support['error']}")
        return {"started": self.job.start("Catalogo di Strata", work)}

    def cancel(self, _):
        self.job.cancel()
        return {}

    def _model(self, a):
        with self.lock:
            m = next((m for m in self.found.get(a.get("engine"), {}).get("models", []) if m["id"] == a.get("id")), None)
        if not m:
            raise ValueError("modello non in elenco")
        return m

    def _key(self, engine, m):
        """Il nome del file: l'id cambia quando il repository non e' raggiungibile."""
        return f"{engine}|{m.get('version') or m['id']}"

    def _saved_for(self, engine, m):
        own = self.saved.get(self._key(engine, m))
        return own if own is not None else self.saved.get(f"{engine}|{basalt.norm(m.get('model_id'))}", {})

    def params(self, a):
        m = self._model(a)
        return {"params": self.engines[a["engine"]].params(m, self._saved_for(a["engine"], m))}

    def preview(self, a):
        """Con i valori scelti adesso: la memoria, o con "args" gli argomenti che il motore ricevera'. None = non si sa, o nel frattempo la scelta e' cambiata."""
        n, m = a.get("engine"), self._model(a)
        what, e = "args" if a.get("args") else "fit", self.engines[n]
        if not m["path"] or not hasattr(e, "started"):
            return {what: None}
        if what == "fit" and (known := self._fit(n, m)).get("source") == "misurato":
            return {"fit": known}
        rows = e.params(m, self._saved_for(n, m))
        key = json.dumps([what, self.revision, n, m["id"], [r["value"] for r in rows]])
        with self.lock:
            self.newest[what] = key
        with self.asking[what]:  # una domanda alla volta: chi aspettava con una scelta gia' cambiata rinuncia
            if key not in self.answers:
                if self.newest[what] != key:
                    return {what: None}
                got = e.started(m, rows) if what == "args" else e.fit_with(m, rows, self.hw)
                with self.lock:  # l'altra domanda puo' aver risposto intanto
                    self.answers = {**dict(list(self.answers.items())[-40:]), key: got}
                return {what: got}
            return {what: self.answers.get(key)}

    def extra(self, a):
        """Scarica un file che manca a un modello installato: il drafter, il lettore di immagini o Loop."""
        n, m, what = a.get("engine"), self._model(a), a.get("what")
        x = (m.get("extras") or {}).get(what) if isinstance(what, str) else None
        if not x or not m["path"]:
            raise ValueError("Strata non dice da dove prendere questo file")

        def work(job):
            try:
                got = self.engines[n].fetch_extra(job, m, what)
            finally:
                self.refresh()
            if got:
                job.update(100, f"{x['name']} è sul PC: adesso puoi accenderlo nei parametri")
        return {"started": self.job.start(f"Download di {x['name']}" if x["bytes"] else f"Preparazione di {x['name']}", work)}

    def save(self, a):
        """values = {parametro: valore}; None torna al consigliato, "default" segue il default del motore."""
        m, values = self._model(a), a.get("values") or {}
        rows = {p["key"]: p for p in self.engines[a["engine"]].params(m, {})}
        for k, v in values.items():
            if k not in rows:
                raise ValueError("questo modello non ha quel parametro")
            if v is None or v == "default":
                continue
            if rows[k].get("strict") and v not in [*rows[k]["options"], rows[k].get("profile")]:
                raise ValueError(f"valore non valido per {k}")
            if hasattr(self.engines[a["engine"]], "check_value"):
                self.engines[a["engine"]].check_value(rows[k], str(v))
            if rows[k].get("type") == "text":
                continue
            if not re.fullmatch(r"[\w.,:+-]{1,40}", str(v)):
                raise ValueError(f"valore non valido per {k}")
            # alcune voci accettano anche una parola, come "auto": si riconoscono dalle scelte o dal valore attuale
            if rows[k].get("type") == "num" and v not in rows[k].get("options", ()) and not re.fullmatch(r"[a-z_-]+", rows[k]["value"]) and not re.fullmatch(r"-?\d+([.]\d+)?", str(v)):
                raise ValueError(f"{k} vuole un numero")
        with self.lock:
            mine = {**self._saved_for(a["engine"], m), **values}
            mine = {k: str(v) for k, v in mine.items() if v is not None}
            saved = {**self.saved, self._key(a["engine"], m): mine}
            write_json(self.params_file, saved)
            self.saved = saved
        return self.params(a)

    def start_scan(self, _):
        def work(job):
            job.update(None, "Leggo i modelli su Hugging Face")
            # i repository dei file sul PC si leggono anche se il profilo non e' piu' seguito: servono per il link e per le nuove versioni
            mine = {m["repo"] for f in self.found.values() for m in f["models"] if m["path"] and self._muted(m.get("repo"))}
            mine.update(*(e.declared(self.data) for e in self.engines.values() if hasattr(e, "declared")))
            errors = self.scan(self.settings["hf_user"], self.data / "hf.json", [*self.settings["follow"], *sorted(mine)])["errors"]
            if any(hasattr(e, "read_catalog") for e in self.engines.values()):
                job.update(None, "Leggo quali modelli supporta Strata")
                try:
                    self.read_support(self.data / "strata-support.json")
                except (OSError, ValueError) as e:
                    errors.append(f"modelli supportati da Strata: {e}")
                except Exception:
                    errors.append("modelli supportati da Strata: risposta incompleta o inattesa")
            job.update(None, "Controllo cataloghi e versioni dei motori")
            for name, engine in self.engines.items():
                for what, ask in (("catalogo", lambda: getattr(engine, "fetch_catalog", lambda folder: None)(self.data)), ("aggiornamenti", lambda: self._ask_update(name, engine)), ("note", lambda: self._ask_notes(name, engine))):
                    try:
                        ask()
                    except (OSError, subprocess.TimeoutExpired) as e:
                        errors.append(f"{what} {name}: {e}")
                    except Exception:
                        errors.append(f"{what} {name}: risposta incompleta o inattesa")
            try:
                self._ask_release()
            except OSError as e:
                errors.append(f"versioni del launcher: {e}")
            except Exception:
                errors.append("versioni del launcher: risposta incompleta o inattesa")
            if where := self._repos():
                job.update(None, "Leggo le segnalazioni aperte su motori e modelli")
                rows = [*hf.load(self.data / "hf.json")["rows"], *(m for f in self.found.values() for m in f["models"])]
                errors += self.read_bugs(self.data / "bugs.json", where, sorted({r["repo"] for r in rows if r.get("repo")}))
            self.errors = errors
            job.update(None, "Calcolo cosa entra su questo PC")
            self.refresh()
        return {"started": self.job.start("Cerca novità", work)}

    # ---------- la versione del launcher ----------

    def _ask_release(self):
        self.releases = release.check()
        write_json(self.data / "releases.json", self.releases)
        self.revision += 1  # la pagina rilegge

    def _next(self):
        return self.releases[0] if self.releases and newer(self.releases[0]["version"], release.NUMBER) else None

    def _way(self):
        new, way = self._next(), release.way()
        return way if new and (way != "installer" or new["file"]) else None

    def _release(self):
        new = self._next()
        return {"number": release.NUMBER, "seen": self.settings["seen"], "next": new and new["version"], "way": self._way(), "page": release.PAGE,
                "list": [{k: r[k] for k in ("version", "date", "en", "it")} for r in self.releases]}

    def seen(self, _):
        return self._save(lambda _: {"seen": release.NUMBER})

    def busy(self):
        """Se chiuderlo adesso interromperebbe qualcosa. La finestra delle cartelle e' un processo che gli sopravvive."""
        return self.job.state()["running"] and not self.handing or self.browsing.locked()

    def upgrade(self, _):
        new, way = self._next(), self._way()
        if not new or not way:
            raise ValueError("nessuna versione nuova da installare qui")
        if self.browsing.locked():
            raise ValueError("chiudi prima la finestra di scelta della cartella")

        def work(job):
            job.update(None, "Ricontrollo la versione pubblicata")
            self._ask_release()  # l'elenco puo' avere una settimana
            new, way = self._next(), self._way()
            if not new or not way:
                raise ValueError("nessuna versione nuova da installare qui")
            if way == "git":
                job.update(None, f"Passo alla versione {new['version']} con Git")
                release.from_git(new["version"])
                argv = [sys.executable, str(release.HERE / "launcher.py"), "--no-window", f"--port={self.port}"]
            elif not (argv := release.download(job, new, self.data / "aggiornamento", self.port)):
                return
            job.update(None, f"Installo la versione {new['version']}. Il launcher si riapre da solo")
            self.handing = True
            try:
                code = release.run(argv)
            finally:
                self.handing = False
            raise ValueError("la versione nuova è pronta, ma il launcher non si è riaperto: chiudilo e riaprilo" if way == "git" else f"l'installer si è fermato (codice {code}). Il launcher è rimasto alla versione di prima")
        return {"started": self.job.start("Aggiornamento del launcher", work)}

    def _ask_update(self, name, engine):
        if hasattr(engine, "check_update"):
            self.updates = {**self.updates, name: {**engine.check_update(), "for": self.versions[name]}}
            write_json(self.data / "updates.json", self.updates)

    def _ask_notes(self, name, engine):
        """Dopo _ask_update e senza fermarlo: un aggiornamento si installa anche se le note non si leggono."""
        u = self._update_for(name)
        if u and hasattr(engine, "news"):
            self.notes = {**self.notes, name: {**engine.news(u, self.versions[name]), "for": [self.versions[name], self._published(u)]}}
            write_json(self.data / "notes.json", self.notes)

    def api(self):
        return {"preview": self.preview, "extra": self.extra, "upgrade": self.upgrade, "catalogue": self.catalogue, "seen": self.seen, "follow": self.follow, "choose": self.choose, "choices": self.choices, "results": self.results, "bench": self.bench, "skip": self.skip, "use": self.use, "disk": self.disk, "refresh": self.reread, "place": self.place, "browse": self.browse, "home": self.move_engine, "format": self.format, "download": self.download, "delete": self.delete, "update": self.update_engine, "start": self.start_engine, "stop": self.stop_engine, "cancel": self.cancel, "align": self.align, "config": self.config, "edit": self.edit, "pick": self.pick, "settings": self.set_settings, "key": self.set_key, "state": self.state, "live": self.live, "speed": self.speed, "params": self.params, "save": self.save, "scan": self.start_scan}


def _listening(port):
    try:
        socket.create_connection(("127.0.0.1", port), 0.3).close()
        return True
    except OSError:
        return False


def wanted_ports(argv):
    """Dopo un aggiornamento la pagina aspetta sulla porta di prima, anche se nel frattempo se n'e' liberata un'altra."""
    asked = next((a.removeprefix("--port=") for a in argv if a.startswith("--port=")), "")
    return [*(p for p in PORTS if str(p) == asked), *PORTS]


def main():
    if "--close" in sys.argv:
        raise SystemExit(close())
    if "--remove" in sys.argv:  # prima di disinstallare
        if not (code := close()):
            App().shut()
        raise SystemExit(code)
    srv, running = start(wanted_ports(sys.argv))
    port = running or srv.server_address[1]
    if "--no-window" not in sys.argv:
        open_window(port)
    if running:
        return
    app = App()
    app.port = port
    srv.api, srv.busy = app.api(), app.busy
    try:
        if said := app.recover():
            app.errors = [said]
    except Exception as e:  # non deve impedire l'apertura
        app.errors = [f"configurazione degli harness: {e}"]
    srv.ready.set()
    previous = time.monotonic()
    while not closed(now := time.monotonic(), srv, app, window_there):
        srv.last_seen = after_sleep(now, previous, srv.last_seen)
        previous = now
        try:
            app.watch()
        except Exception as e:  # un file illeggibile in quel momento non deve chiudere il launcher
            app.errors = [f"lettura dei cambiamenti: {e}"]
        time.sleep(5)
    srv.shutdown()  # chi riapre adesso trova la porta libera e ne avvia uno nuovo
    srv.server_close()
    app.shut()


if __name__ == "__main__":
    main()
