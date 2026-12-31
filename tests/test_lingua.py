"""Italiano e inglese: ogni testo che la pagina puo' mostrare ha la sua traduzione, e la lingua scelta resta."""
import ast
import json
import re
import shutil
import subprocess
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from pathlib import Path
from unittest import mock

import codex
import launcher
from tests import test_app

HERE = Path(__file__).resolve().parent.parent
NODE = shutil.which("node")
TR = """
const vm = require('vm'), fs = require('fs'), web = process.argv[1];
const document = { documentElement: { lang: 'it' }, querySelectorAll: () => [], addEventListener() {} };
const ctx = vm.createContext({ document });
for (const f of ['en', 'lingua']) vm.runInContext(fs.readFileSync(`${web}/${f}.js`, 'utf8'), ctx);
ctx.list = JSON.parse(fs.readFileSync(0, 'utf8'));
console.log(JSON.stringify(vm.runInContext('list.map(tr)', ctx)));
"""
# parole che in inglese non esistono: una sola in uscita vuol dire testo non tradotto o tradotto a meta'
ITALIAN = re.compile(r"[àèéìòù]|\b(il|lo|la|gli|le|un|una|uno|di|del|dello|della|dei|degli|delle|dal|dalla|nel|nella|sul|sulla|al|alla|e|o|non|che|chi|con|senza|sono|ha|si|se|da|su|ma|poi|questo|questa|altri|altre"
                     r"|modello|modelli|motore|motori|scheda|disco|prova|prove|contesto|visione|accesa|acceso|spenta|spento|risposte|circa|nuovo|nuova|nessun|nessuna|versione|parametri|lento|profilo|profili|usati|liberi|misurato|misurare)\b", re.I)
# mai mostrati, oppure mandati ai modelli: cambiarli renderebbe le prove non confrontabili
HIDDEN = re.compile(r"^data-go=|\\[bsdwS(|]|^import sys|https?:|default-src|^You are Codex| is:issue |^Software|^(Che cosa vedi|Spiegami in|Scrivi in Python|Scrivi l'inizio)|^(name|base_url|env_key|wire_api) = |^Bearer |^PID eq| OR |^cmd\.exe ")
SAME = {"e", "o", "il 7", "7 di 7"}  # pezzi di codice, mai un testo da soli
# uguali nelle due lingue, o scritti nella lingua giusta dal programma. Una frase o una parola con la maiuscola che resta uguale e non e' qui manca in en.js.
# shortcut: una parola sola minuscola non si distingue da un nome del codice: la ferma solo ITALIAN
NAMES = {"Claude Code", "Environment", "Path", "Architecture id", "Base", "Card", "Dec", "Drafting", "For", "Free", "Kind", "Lang", "Like", "Main", "Many", "Moe", "Needs", "Off", "Video", "Loop", "Basalt 7: 7", "Auto", "DFly 2", "DMTP 5", "DSpark 3", "+ 7 GiB", "token/s · 7", "Basalt", "Strata", "Strata Control", "Drafter", "Harness", "Codex", "Codex Desktop", "OpenCode", "OpenCode Desktop", "Desktop", "Eng", "English", "Ita", "Italiano", "LLM Launcher for Basalt and Strata", "Hugging Face", "Hugging Face 7", "NVIDIA GeForce", "3. Harness", "Packages", 'cmd.exe /s /k ""7""',
         "Balanced", "Compact", "Ultra", "Help", "Guess", "Bypass", "Authorization", "Range", "Host", "Ciao", "Eff", "Fit", "Gib", "Need", "Only", "Opt", "Par", "Spec", "Vis", "UkisAI", "NemoChonk Nano 95B", "DFlash 2",
         "Where to save the model", "Where the engine is", "gate and up differ in type", "off, dynamic", "stream_idle_timeout_ms = 600000", "model_catalog_json = 7", "tg conv", "tg prose", "tg struct", "as JSON:", ", default", "default 7", ",| and", "use strict", "; charset=utf-8",
         "Strata: 7", "Hugging Face: 7", "left 7", "In 1 repository", "news strata", "may run slower", "Swift", "Coder", "Uncensored", "Hy4 Flash", "Ling 3.2 Air", "Mistral 5 Nano", "Muse Glimmer 1.5 30B", "Qwen3.8 Flash Next", "Qwen4 35B A3B", "7 UkisAI 7", "Local engine 7"} | set(codex.EFFORTS_EN.values())
CODE = re.compile(r"\S*[-./_()\\]\S*|[A-Z][a-z]+([A-Z][A-Za-z]*)+|[7 ·]*(GiB|min)?[7 ·]*|\^.*")


def english(texts):
    r = subprocess.run([NODE, "-e", TR, str(HERE / "web")], input=json.dumps(texts), capture_output=True, text=True, encoding="utf-8")
    if r.returncode:
        raise AssertionError(r.stderr)
    return json.loads(r.stdout)


def python_texts(path):
    tree, skip = ast.parse(path.read_text(encoding="utf-8")), set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant):
            skip.add(id(n.value))
        if isinstance(n, ast.JoinedStr):
            skip |= {id(v) for v in n.values}
    for n in ast.walk(tree):
        if isinstance(n, ast.JoinedStr):
            yield "".join(v.value if isinstance(v, ast.Constant) else "7" for v in n.values)
        elif isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in skip:
            yield n.value


def page_texts(code):
    """I testi di un file JavaScript o HTML: stringhe e modelli `...`, con 7 al posto di ogni ${...}, divisi dove ci sono i tag."""
    out = []

    def scan(i, stop=None):
        last = ""
        while i < len(code):
            c = code[i]
            if c == stop:
                return i + 1
            if code.startswith("//", i):
                i = code.find("\n", i)
                continue
            if c == "{":
                i = scan(i + 1, "}")
            elif c in "'\"":
                j = i + 1
                while code[j] != c:
                    j += 2 if code[j] == "\\" else 1
                out.append(re.sub(r"\\(.)", r"\1", code[i + 1:j]))
                i = j + 1
            elif c == "`":
                text, i = "", i + 1
                while code[i] != "`":
                    if code.startswith("${", i):
                        i, text = scan(i + 2, "}"), text + "7"
                    else:
                        step = 2 if code[i] == "\\" else 1
                        text, i = text + code[i + step - 1:i + step], i + step
                out.append(text)
                i += 1
            elif c == "/" and last in "(,=:[!&|?{};>":  # un'espressione regolare
                j, inside = i + 1, False
                while code[j] != "/" or inside:
                    inside = code[j] == "[" or inside and code[j] != "]"
                    j += 2 if code[j] == "\\" else 1
                i = j + 1
            else:
                i += 1
            last = c if not c.isspace() else last
        return i
    scan(0)
    return [t for raw in out for t in html_texts(raw)]


def html_texts(raw):
    inside = [v for tag in re.findall(r"<[a-z][^>]*>", raw) for v in re.findall(r'(?:aria-label|title|placeholder)="([^"]*)"', tag)]
    return [re.sub(r"\s+", " ", t).strip() for t in [*inside, *re.split(r"<[^>]*>", raw)]]


class CercaTest(unittest.TestCase):
    """Chi cerca i testi deve trovarli: altrimenti il controllo passerebbe a vuoto."""
    def test_trova_i_testi_annidati(self):
        got = page_texts("const a = x => `<p title=\"Ciao a ${b}\">Uno ${c ? `<b>Due</b> tre` : 'Quat\\'tro'} cinque</p>`; // l'altro\nconst r = /['`]/g, s = 'Sei';")
        self.assertEqual({t for t in got if t}, {"Ciao a 7", "Uno 7 cinque", "Due", "tre", "Quat'tro", "Sei"})


@unittest.skipUnless(NODE, "Node non c'e'")
class TraduzioneTest(unittest.TestCase):
    def missing(self, texts):
        texts = sorted({t for t in texts if re.search("[a-zà-ù]", t, re.I) and not HIDDEN.search(t) and t not in SAME})
        self.assertGreater(len(texts), 0)
        def stuck(t):
            t = t.strip()
            return re.search("[a-zà-ù]{3}", t, re.I) and (" " in t or re.match(r"\W*[A-Z][a-zà-ù]", t)) and t not in NAMES and not CODE.fullmatch(t)
        return [f"{a}  →  {b}" for a, b in zip(texts, english(texts)) if ITALIAN.search(b) or a == b and stuck(a)]

    def test_una_frase_nuova_non_tradotta_si_vede(self):
        new = ["Caricamento fallito", "Riavvia", "Errore interno, riprova", "Interrompi download"]
        self.assertEqual(len(self.missing(new)), len(new))

    def test_ogni_messaggio_del_programma(self):
        texts = [t for p in sorted(HERE.glob("*.py")) if p.name != "prerequisites.py" for t in python_texts(p) if " " in t or t[:1].isupper()]  # prerequisites.py parla all'installer e ha gia' le due lingue
        self.assertEqual(self.missing(texts), [])

    def test_ogni_testo_della_pagina(self):
        texts = [t for p in sorted((HERE / "web").glob("*.js")) if p.name not in ("en.js", "lingua.js") for t in page_texts(p.read_text(encoding="utf-8"))]
        self.assertGreater(len(texts), 300)
        self.assertEqual(self.missing([*texts, *html_texts((HERE / "web/index.html").read_text(encoding="utf-8"))]), [])

    def test_ogni_spiegazione_dei_parametri(self):
        def walk(x):
            return [x] if isinstance(x, str) else [t for k, v in (x.items() if isinstance(x, dict) else enumerate(x)) if k not in ("Opt", "OptBy", "OptFrom", "Kv", "Eff", "Vis", "Need", "K", "Kind", "Like", "Only", "Free", "Many", "For", "No", "Off", "left") for t in walk(v)] if isinstance(x, (dict, list)) else []
        for name in ("basalt_data.json", "strata_params.json"):
            self.assertEqual(self.missing(walk(json.loads((HERE / name).read_text(encoding="utf-8")))), [])

    def test_frasi_composte(self):
        for it, en in {
            "Cruscotto": "Dashboard",
            "Scheda video 12.9, SSD a ogni token 27.9 GiB": "Graphics card 12.9, SSD for every token 27.9 GiB",
            "default deciso da Strata": "default decided by Strata",
            "UkisAI GSQ-RCO-IQ3_S acceso in 41 secondi. Codex era già allineato.": "UkisAI GSQ-RCO-IQ3_S running after 41 seconds. Codex was already aligned.",
            "Download di Qwen4-35B: non riuscito. non scaricato. In 12 strati su 40 gate e up degli esperti hanno formati diversi: Strata non li carica.":
                "Download of Qwen4-35B: failed. not downloaded. In 12 layers out of 40 the experts' gate and up have different formats: Strata doesn't load them.",
            "Prova di Mistral 5 Nano: annullato. Combinazione 2 di 6: Senza drafter, contesto 1M, visione accesa": "Test of Mistral 5 Nano: cancelled. Combination 2 of 6: Without a drafter, context 1M, vision on",
            "Salvata. MTP, contesto 32K: Conversazione 17.4, Codice 19, Prosa 16 token al secondo, 175 W": "Saved. MTP, context 32K: Conversation 17.4, Code 19, Prose 16 tokens per second, 175 W",
            "Basalt è acceso sulla porta 8080 con qwen4 (processo basalt.exe, numero 43, avviato da qui). Per avviare Mistral lo spengo: le richieste in corso si interrompono.":
                "Basalt is running on port 8080 with qwen4 (process basalt.exe, number 43, started from here). Starting Mistral will turn it off and interrupt any requests in progress.",
            "Elimino per sempre a.gguf, b.gguf e altri 3 file (20,4 GiB) da D:\\llm. Il profilo di Strata resta. Si può riscaricare.":
                "This permanently deletes a.gguf, b.gguf and 3 other files (20.4 GiB) from D:\\llm. The Strata profile stays. It can be downloaded again.",
            # i percorsi e i numeri dei comandi restano quelli veri
            "Elimino per sempre a.gguf (20,4 GiB) da D:\\Modelli e prove. Si può riscaricare.": "This permanently deletes a.gguf (20.4 GiB) from D:\\Modelli e prove. It can be downloaded again.",
            "Elimino per sempre a.gguf (20,4 GiB) da D:\\v1,2\\su disco. Si può riscaricare.": "This permanently deletes a.gguf (20.4 GiB) from D:\\v1,2\\su disco. It can be downloaded again.",
            "Elimino per sempre a.gguf (20,4 GiB) da D:\\llm su disco, E:\\x con spazi. Resta l'originale, D:\\Giochi e modelli\\y.gguf. Resta mmproj-BF16.gguf, che serve anche ad altri modelli. Il profilo di Strata resta.":
                "This permanently deletes a.gguf (20.4 GiB) from D:\\llm su disco, E:\\x con spazi. The original stays, D:\\Giochi e modelli\\y.gguf. mmproj-BF16.gguf stays, because other models need it too. The Strata profile stays.",
            "12,3 GiB in D:\\Modelli e prove\\unsloth. Il download parte solo se dopo restano almeno 5 GiB liberi.": "12.3 GiB in D:\\Modelli e prove\\unsloth. The download only starts if it leaves at least 5 GiB free.",
            "Avvio: D:\\Basalt\\bin\\basalt.exe serve --gpu 0,1 --tensor-split 1,2,3": "Start: D:\\Basalt\\bin\\basalt.exe serve --gpu 0,1 --tensor-split 1,2,3",
            "Basalt è acceso sulla porta 8080 con qwen4 (processo basalt.exe, numero 43, avviato da qui). Strata è acceso sulla porta 47831 con q (processo python.exe, numero 44, non avviato da qui). Per la prova lo spengo: le richieste in corso si interrompono. Alla fine resta spento.":
                "Basalt is running on port 8080 with qwen4 (process basalt.exe, number 43, started from here). Strata is running on port 47831 with q (process python.exe, number 44, not started from here). The test stops any running engine and interrupts requests in progress. Engines stay off afterwards.",
            "Mistral 5 Nano, prova salvata: 1 combinazione su 3. Non riuscita MTP, contesto 32K: il motore non ha scritto abbastanza testo da misurare. Non riuscita DFlash 2, contesto 32K: il motore non ha scritto abbastanza testo da misurare.":
                "Mistral 5 Nano, test saved: 1 combination out of 3. Failed MTP, context 32K: the engine didn't write enough text to measure. Failed DFlash 2, context 32K: the engine didn't write enough text to measure.",
            "Non hanno risposto: catalogo basalt: <urlopen error [Errno 11001] getaddrinfo failed>; aggiornamenti strata: risposta incompleta o inattesa. Per questi vedi l'elenco dell'ultimo controllo riuscito.":
                "No answer from: basalt catalogue: <urlopen error [Errno 11001] getaddrinfo failed>; strata updates: incomplete or unexpected answer. For these you are seeing the list from the last successful check.",
            "Catalogo di Codex aggiornato: qwen4, contesto 262144, text, image. Codex allineato: riaprilo per usare il modello.": "Codex catalogue updated: qwen4, context 262144, text, image. Codex aligned: reopen it to use the model.",
            "D:\\a e b\\config.toml non esiste ancora: lo crea il primo avvio di un modello": "D:\\a e b\\config.toml doesn't exist yet: it is created the first time you start a model",
            "Potrebbe non caricarsi: nel repository c'è una segnalazione aperta del 20/12/2026, «Crash. Fails su GPU 0,1», e altre 2. Sulla scheda ci sono già 4,2 GiB occupati da altri programmi: Mistral potrebbe non entrare.":
                "It may not load: the repository has an open issue from 20/12/2026, “Crash. Fails su GPU 0,1”, and 2 more. Other programs already use 4.2 GiB of the card: Mistral may not fit.",
            "Per «conversazione» conviene DFlash 2 con 128K": "For “conversation” the best choice is DFlash 2 with 128K",
            "In D:\\Prova uno non c'è Basalt: manca version.txt.": "D:\\Prova uno doesn't contain Basalt, missing: version.txt.",
            "Su D: non c'è posto: 5 GiB liberi": "Not enough space on D:, 5 GiB free",
            "Lettura di un'immagine: 0.5 s a 512×512.": "Reading an image: 0.5 s at 512×512.",
            "Con 32K e 64K va alla pari: con 128K puoi usare testi più lunghi.": "Same speed with 32K and 64K: with 128K you can use longer texts.",
            "Non riuscito: il disco E: non c'è": "Failed: drive E: not found",
            "Strata, sul PC, qwen4-35b: non c'è più": "Strata, on the PC, qwen4-35b: gone",
            "Caricato qui: 9,8 GiB sulla scheda e 12,25 di RAM, contesto compreso.": "When loaded here it used 9.8 GiB on the card and 12.25 of RAM, context included.",
            "Il disco E: non c'è.": "Drive E: not found.",  # la pagina mette maiuscola e punto agli errori
        }.items():
            self.assertEqual(english([it]), [en])

    def test_l_avanzamento_di_una_prova(self):
        self.assertEqual(english(["Conversazione, giro 1 su 3", "Prova di 2 modelli", "7 su 12", "2 combinazioni", "1 combinazione"]), ["Conversation, round 1 of 3", "Test of 2 models", "7 of 12", "2 combinations", "1 combination"])

    def test_la_fine_dell_avvio_si_traduce_tutta(self):
        self.assertEqual(english(["M acceso in 42 secondi. OpenCode allineato: usa una sessione nuova. OpenCode Desktop è aperto.", "opencode.jsonc di OpenCode", "Allinea OpenCode", "opencode.jsonc allineato", "opencode.jsonc da allineare", "Apre OpenCode nel terminale",
                                  "OpenCode non è allineato: opencode.jsonc non è leggibile (riga 3): non lo tocco", "Indica un altro modello: premi «Allinea OpenCode»", "OpenCode era già allineato. Attenzione: i titoli delle conversazioni li scrive nube/q, che riceve la prima richiesta."]),
                         ["M running after 42 seconds. OpenCode aligned: start a new session. OpenCode Desktop is open.", "OpenCode opencode.jsonc", "Align OpenCode", "opencode.jsonc aligned", "opencode.jsonc not aligned yet", "Opens OpenCode in the terminal",
                          "OpenCode isn't aligned: opencode.jsonc can't be read (line 3), so it was left unchanged", "Set to another model: press “Align OpenCode”", "OpenCode was already aligned. Warning: conversation titles are written by nube/q, which receives the first request."])
        self.assertEqual(english(["M acceso in 42 secondi. Codex allineato. Codex Desktop è aperto."]), ["M running after 42 seconds. Codex aligned. Codex Desktop is open."])

    def test_nomi_numeri_e_inglese_restano_uguali(self):
        same = ["Qwen4-35B-A3B AD-Q4_K_M", "strata-engine", "262,144 tokens", "error: failed to load the model", "constructor", "", " ", "0.10.0", "kv = int8", "17.4", "Model crashes on load, RTX 5090", "in", "no",
                "free 38.1 GiB RAM, or --gpu 0,1 --gpu-mode peer", "load tensors   0  1   2", "top_p 0,9 and 1,5", "C:\\Users\\Anna e Marco\\.codex\\config.toml"]
        self.assertEqual(english(same), same)

    def test_gli_spazi_intorno_restano(self):
        self.assertEqual(english([" usati "]), [" used "])


class SceltaTest(unittest.TestCase):
    setUp, app = test_app.AppTest.setUp, test_app.AppTest.app

    def test_la_lingua_scelta_resta(self):
        app = self.app()
        self.assertEqual(app.state({})["settings"]["lang"], "it")
        app.set_settings({"lang": "en"})
        again = self.app().state({})["settings"]
        self.assertEqual((again["lang"], again["check_days"]), ("en", 7))
        app.set_settings({"check_days": 1})
        self.assertEqual(self.app().state({})["settings"]["lang"], "en")
        for bad in ("fr", "", None, 1, ["en"], '"><script>'):
            with self.assertRaises(ValueError):
                app.set_settings({"lang": bad})

    def test_la_pagina_arriva_gia_nella_lingua_giusta(self):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder)
        srv = launcher.make_server(0, "x", {})
        srv.lang = lambda: launcher.last_lang(folder)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)

        def page():
            c = HTTPConnection("127.0.0.1", srv.server_address[1], timeout=5)
            c.request("GET", "/")
            body = c.getresponse().read().decode()
            c.close()
            return re.search("<html lang=(.*?)>", body).group(1)
        self.assertEqual(page(), '"it"')
        for saved, want in (("en", '"en"'), ("it", '"it"'), ('"><script>', '"it"'), (["en"], '"it"')):
            (folder / "settings.json").write_text(json.dumps({"lang": saved}), encoding="utf-8")
            self.assertEqual(page(), want)

    def test_la_finestra_della_cartella_segue_la_lingua(self):
        app = self.app()
        for lang, title in (("it", "Dove salvo il modello"), ("en", "Where to save the model")):
            app.set_settings({"lang": lang})
            with mock.patch("launcher.subprocess.run", return_value=mock.Mock(returncode=0, stdout=b"")) as run:
                app.browse({})
            self.assertIn(title, run.call_args.args[0])


if __name__ == "__main__":
    unittest.main()
