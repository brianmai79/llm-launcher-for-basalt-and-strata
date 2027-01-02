"""La colonna guidata: i segni dicono cosa e' vero adesso, «Avvia» dice cosa fara'. Pagina vera, dati scelti."""
import json
import re
import subprocess
import unittest
from pathlib import Path

from tests.test_grafici import NODE, PAGE, row

WEB = Path(__file__).parent.parent / "web"
OFF = {"model": None, "provider": None, "context": None, "app": "chiusa", "terminal": "chiusa", "errors": {}, "path": "C:\\x\\config.toml", "at": None, "changed": None}
MINE = {"mine": True, "slug": "m-9b-q4", "context": 131072, "id": "m"}
DONE = {**OFF, "model": "m-9b-q4", "provider": "strata", "context": 131072, "at": 1766500000, "changed": 1766500000}
OC = {**OFF, "path": "C:\\x\\opencode.jsonc", "url": None, "key": False, "local": True, "old": False}
OC_DONE = {**OC, "model": "m-9b-q4", "provider": "strata", "context": 131072, "url": "http://127.0.0.1:47831/v1", "key": True, "at": 1766500000, "changed": 1766500000}
CLI = {**OFF, "path": "C:\\x\\models.json", "url": None, "key": False, "command": None}
CLI_DONE = {**CLI, "model": "m-9b-q4", "provider": "strata", "context": 131072, "url": "http://127.0.0.1:47831/v1", "key": True, "at": 1766500000, "changed": 1766500000, "command": "pi --provider strata --model m-9b-q4"}
ALL = {"codex": True, "terminal": True, "opencode": True, "opencode_terminal": True, "pi": True, "claude": True}
IDLE = {"running": False, "name": "", "pct": None, "text": "", "log": [], "error": None, "engine": None, "step": None}


@unittest.skipUnless(NODE, "Node non c'e'")
class Catena(unittest.TestCase):
    def page(self, call, on=None, codex=OFF, job=IDLE, harness=None, opencode=OC, cli=CLI, **model):
        m = {"engine": "strata", "id": "m", "version": "M-9B-Q4", "name": "M 9B Q4", "path": "x", "fit": {"v": "ok"}, **model}
        state = {"engines": {"basalt": {"models": []}, "strata": {"models": [m]}}, "history": []}
        live = {"on": {"basalt": None, "strata": None, **(on or {})}, "codex": codex, "opencode": opencode, "pi": cli, "claude": cli, "job": {**IDLE, **job}, "harness": harness or {"codex": True, "terminal": False}, "revision": 1, "hw": {}}
        js = f"live = {json.dumps(live)}; sel = {{engine: 'strata', id: 'm', view: 'cruscotto'}}; const M = S.engines.strata.models[0]; {call}"
        r = subprocess.run([NODE, "-e", PAGE, str(WEB), json.dumps(state), js], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def signs(self, **k):
        return self.page("stages(M).map(s => s[0])", **k)

    def test_velocita_dal_vivo(self):
        show = lambda pace, on={"strata": MINE}, **k: self.page(f"speed = {{of: 'strata', ...{json.dumps(pace)}}}; [paceBox('strata').replace(/<[^>]+>/g, ' ').replace(/\\s+/g, ' ').trim(), (paceBox('strata').match(/pace now/g) || []).length]", on=on, **k)
        self.assertEqual(show({"state": "read", "read": 4071.4, "write": None}), ["Legge 4071 token/s Scrittura in attesa Legge la richiesta", 1])
        self.assertEqual(show({"state": "read", "read": None, "write": None})[0], "Legge misuro Scrittura in attesa Legge la richiesta")
        self.assertEqual(show({"state": "write", "read": 3457.3, "write": 93.1}), ["Lettura 3457 token/s Scrive 93 token/s Scrive la risposta", 1])
        self.assertEqual(show({"state": "write", "read": 21, "write": 4.6})[0], "Lettura 21 token/s Scrive 4,6 token/s Scrive la risposta")
        self.assertEqual(show({"state": "idle", "read": 3435, "write": 83.3}), ["Lettura 3435 token/s Scrittura 83 token/s Ultima richiesta", 0])
        self.assertEqual(show({"state": "idle", "read": None, "write": None})[0], "Lettura da misurare Scrittura da misurare Ancora nessuna richiesta")
        # niente riquadro: motore spento, modello che si carica, prova in corso, dati di un altro motore
        idle = {"state": "idle", "read": 1, "write": 1}
        self.assertEqual(show(idle, on={})[0], "")
        self.assertEqual(show(idle, on={"strata": {**MINE, "slug": None}})[0], "")
        self.assertEqual(show(idle, job={"running": True, "name": "Prova di M", "engine": "strata"})[0], "")
        self.assertEqual(show({**idle, "of": "basalt"})[0], "")

    def test_ferma_e_colorato_solo_con_un_modello_caricato(self):
        show = lambda on: self.page("stopBtn('strata')", on=on)
        self.assertEqual(show({}), "")
        self.assertIn("btn halt", show({"strata": MINE}))
        self.assertIn("Spegni Strata", show({"strata": MINE}))
        idle = show({"strata": {**MINE, "mine": False, "slug": None}})  # l'app di Strata aperta senza un modello
        self.assertIn("Spegni Strata", idle)
        self.assertNotIn("halt", idle)

    def test_i_file_rimasti_non_sono_un_download_a_meta(self):
        setup = "sel.view = 'banco'; S.support = {installed: true}; S.settings = {chosen: []}; "
        show = lambda **m: re.sub(r"<[^>]+>", " ", self.page(setup + "actions(M)", path=None, gib=20, downloadable=True, pick={}, **m))
        self.assertIn("Scarica 20 GiB", show(partial=0, rest=None))
        cut = show(partial=40, rest={"cut": True, "gib": 8})
        for want in ("Riprendi il download (40%)", "Elimina la parte scaricata", "8 GiB dei suoi file"):
            self.assertIn(want, cut)
        self.assertIn("Riprendi il download…", show(partial=0, rest={"cut": True, "gib": 8}))
        whole = show(partial=100, rest={"cut": False, "gib": 20})
        for want in ("Installa di nuovo…", "Elimina i file rimasti"):
            self.assertIn(want, whole)
        self.assertNotIn("Riprendi", whole)
        self.assertIn("Scarica ciò che manca (5%)…", show(partial=95, rest={"cut": False, "gib": 19}))

    def test_dice_cosa_succede_chiudendo_la_finestra(self):
        show = lambda **k: self.page("closing()", **k)
        self.assertEqual(show(), "")
        self.assertEqual(show(on={"strata": {**MINE, "mine": False}}), "")  # non avviato da qui: resta acceso
        self.assertIn("il modello si spegne", show(on={"strata": MINE}))
        self.assertNotIn("Codex", show(on={"strata": MINE}, codex=DONE))
        self.assertIn("poi riaprilo", show(on={"strata": MINE}, codex={**DONE, "app": "pronta"}))

    def test_i_segni_dicono_cosa_e_vero_adesso(self):
        self.assertEqual(self.signs(), ["wait"] * 4)
        self.assertEqual(self.signs(on={"strata": {**MINE, "slug": None, "context": None}}), ["ok", "wait", "wait", "wait"])
        self.assertEqual(self.signs(on={"strata": {**MINE, "slug": "altro", "id": "altro"}}), ["ok", "warn", "wait", "wait"])
        self.assertEqual(self.signs(on={"strata": MINE}), ["ok", "ok", "wait", "wait"])
        self.assertEqual(self.signs(on={"strata": MINE}, codex=DONE), ["ok", "ok", "ok", "wait"])
        self.assertEqual(self.signs(on={"strata": MINE}, codex={**DONE, "app": "vecchia"}), ["ok", "ok", "ok", "warn"])
        self.assertEqual(self.signs(on={"strata": MINE}, codex={**DONE, "app": "pronta"}), ["ok"] * 4)
        # acceso da un altro programma: conta il nome
        self.assertEqual(self.signs(on={"strata": {**MINE, "mine": False, "id": None}}, codex={**DONE, "app": "pronta"}), ["ok"] * 4)

    def test_si_apre_sul_modello_acceso(self):
        self.assertEqual(self.page("firstHash({basalt: null, strata: null})"), "")
        self.assertEqual(self.page("firstHash(live.on)", on={"strata": MINE}), "#strata/m/cruscotto")
        self.assertEqual(self.page("firstHash(live.on)", on={"strata": {**MINE, "mine": False, "id": None}}), "#strata/m/cruscotto")
        self.assertEqual(self.page("firstHash(live.on)", on={"strata": {**MINE, "id": "sparito"}}), "#strata//cruscotto")

    def test_codex_usa_questo_modello_solo_se_e_quello_scelto(self):
        k = {"on": {"strata": MINE}, "codex": {**DONE, "app": "pronta"}}
        self.assertIn("Aperta, usa questo modello", self.page("harnessBox(M)", **k))
        k["on"] = {"strata": {**MINE, "id": "altro", "slug": "altro"}}
        k["codex"] = {**k["codex"], "model": "altro"}
        html = self.page("harnessBox(M)", **k)
        self.assertNotIn("questo modello", html)
        self.assertIn(">Aperta<", html)

    def test_i_tasti_dei_motori_dicono_se_c_e_un_aggiornamento(self):
        novita = "S.engines.strata.version = '0.2.41'; S.engines.strata.update = {parts: ['motore 1 → 2']}; "
        fatto = "S.engines.strata.version = '0.2.42'; S.engines.strata.updated = true; "
        both = "[engineSeg(), notes().join('')]"
        tasti, avviso = self.page(both)
        self.assertNotIn("badge", tasti)
        self.assertEqual(avviso, "")
        tasti, avviso = self.page(novita + both)
        self.assertRegex(tasti, r'data-engine="basalt"[^>]*>Basalt</button>.*class="new"[^>]*>Strata .*Da aggiornare')
        self.assertIn('class="line note new"', avviso)
        self.assertIn('data-act="update"', avviso)
        corso = {"running": True, "name": "Aggiornamento di Strata"}
        tasti, avviso = self.page(novita + both, job=corso)
        self.assertRegex(tasti, r'class="work"[^>]*>Strata .*Aggiorno…')
        self.assertNotIn("data-act", avviso)
        tasti, avviso = self.page(fatto + both)
        self.assertRegex(tasti, r'class="done"[^>]*>Strata .*Aggiornato')
        self.assertIn("0.2.42", avviso)
        # chiuso l'avviso il tasto resta verde; una novità uscita dopo torna a farsi vedere
        self.assertEqual(self.page(fatto + "hushed.add('strata0.2.42'); " + both)[1], "")
        self.assertIn('class="new"', self.page(fatto + novita + both)[0])

    def test_ogni_motore_mostra_la_sua_versione(self):
        seg = lambda v: self.page(f"S.engines.basalt.version = {json.dumps(v)}, S.engines.strata.version = '0.2.47', engineSeg().replace(/<[^>]+>/g, '|').replace(/[|]+/g, '|')")
        self.assertEqual(seg("0.12.0"), "|Basalt |0.12.0|Strata |0.2.47|")
        self.assertEqual(seg(None), "|Basalt|Strata |0.2.47|")  # non installato: niente numero

    def test_l_avviso_dice_cosa_porta_ai_modelli_sul_pc(self):
        riga = {"names": ["Qwen4 35B A3B NVFP4"], "titles": ["Uno <b>", "Due", "Tre", "Quattro", "Cinque"], "warn": ["Occhio"], "params": ["terse"]}
        vuota = {"names": ["Boh 9B"], "titles": [], "warn": [], "params": []}
        news = {"rows": [riga, vuota], "absent": ["Qwen3.6 is gone"], "gone": ["spec"], "general": 2, "releases": []}
        dopo = "S.engines.basalt.version = '0.11.0'; S.engines.basalt.update = {latest: '0.12.0'}; S.engines.basalt.news = %s; notes().join('')"
        html = self.page(dopo % json.dumps(news))
        for piece in ("Qwen4 35B A3B</th>", "Uno &#60;b&#62;", "Occhio", "Altre 2 nelle note", "terse", "Niente che lo nomini", "Qwen3.6 is gone", "spec", "2 avvisi generali", "0.11.0 → 0.12.0", 'data-act="update"', 'data-brings="basalt"'):
            self.assertIn(piece, html)
        self.assertNotIn("Quattro", html)
        senza = self.page(dopo % json.dumps({"rows": [vuota], "absent": [], "gone": [], "general": 0, "releases": []}))
        self.assertNotIn("Non ancora nel launcher</th>", senza)

    def test_un_aggiornamento_riuscito_si_annuncia_una_volta_sola(self):
        fine = {"name": "Aggiornamento di Strata", "pct": 100}
        self.assertFalse(self.page("tells(live.job)", job=fine))  # lo dice gia' l'avviso verde
        self.assertTrue(self.page("tells(live.job)", job={**fine, "error": "rete caduta"}))
        self.assertTrue(self.page("tells(live.job)", job={**fine, "name": "Scarico x"}))

    def test_un_errore_di_codex_si_legge_sul_terzo_segno(self):
        k = {"on": {"strata": MINE}, "codex": {**DONE, "app": "pronta", "errors": {"strata": "Codex rifiuta il catalogo"}}}
        got = self.page("stages(M)", **k)
        self.assertEqual((got[2][0], got[2][2], got[3][0]), ("warn", "Codex rifiuta il catalogo", "wait"))
        self.assertEqual(self.page("todo(M)", **k)[0], "allinea config.toml")

    def test_un_avviso_non_e_un_errore(self):
        k = {"on": {"strata": MINE}, "codex": {**DONE, "app": "pronta", "errors": {"strata": "Codex era già allineato. Attenzione: contesto piccolo."}}}
        self.assertEqual(self.signs(**k), ["ok", "ok", "warn", "ok"])
        self.assertEqual(self.page("todo(M)", **k), [])

    def test_i_parametri_cambiati_chiedono_un_nuovo_avvio(self):
        params = "params = [{key: 'kv', value: 'fp16'}]; "
        k = {"on": {"strata": {**MINE, "values": {"kv": "int8"}}}, "codex": {**DONE, "app": "pronta"}}
        self.assertEqual(self.page(params + "stages(M)[1]", **k)[:2], ["warn", "Parametri cambiati"])
        self.assertEqual(self.page(params + "todo(M)", **k), ["spegne Strata", "carica M 9B Q4", "chiude e riapre Codex Desktop"])
        k["on"]["strata"]["values"] = {"kv": "fp16"}
        self.assertEqual(self.page(params + "todo(M)", **k), [])

    def test_un_modello_senza_versione_non_ferma_la_pagina(self):
        self.assertEqual(self.signs(version=None, on={"strata": {**MINE, "mine": False, "id": None}})[1], "warn")

    def test_un_motore_senza_modelli_tiene_i_suoi_comandi(self):
        call = "const els = {}; document.getElementById = id => ['g-engine', 'tune-open'].includes(id) ? null : els[id] ??= {contains: () => false, innerHTML: ''}; S.engines.basalt = {models: []}; sel = {engine: 'basalt', id: '', view: 'cruscotto'}; routeBar(); els.steps.innerHTML"
        html = self.page(call, on={"strata": MINE}, codex=DONE)
        for want in ("Basalt è spento", "Spegni Strata", "Mostra il file", "Allinea Codex"):
            self.assertIn(want, html)
        self.assertIn('data-engine="strata"', self.page("sel = {engine: 'basalt', id: '', view: 'cruscotto'}; whichBox(null)"))
        self.assertEqual(self.page("whichBox(M)"), "")

    def test_durante_una_prova_non_e_tutto_pronto(self):
        html = self.page("launchBox(M)", on={"strata": MINE}, codex={**DONE, "app": "pronta"}, job={"running": True, "name": "Prova di M 9B Q4", "engine": "strata"})
        self.assertIn("In corso…", html)

    def test_durante_l_avvio_un_passo_alla_volta(self):
        for i, step in enumerate(("engine", "model", "config", "harness")):
            job = {"running": True, "name": "Avvio di M 9B Q4", "engine": "strata", "step": step, "text": "Carico M 9B Q4: 40%", "pct": 40}
            got = self.page("stages(M)", job=job, on={"strata": MINE if i > 1 else None})
            self.assertEqual([s[0] for s in got], ["ok"] * i + ["busy"] + ["wait"] * (3 - i))
            self.assertNotRegex(json.dumps(got[:i], ensure_ascii=False), "spento|da caricare|da allineare")
        # un caricamento senza percentuale non scrive null
        self.assertNotIn("null", json.dumps(self.page("stages(M)[1]", job={**job, "step": "model", "pct": None})))
        # finito: lo stato torna quello vero
        self.assertEqual(self.signs(job={**job, "running": False}), ["wait"] * 4)

    def test_l_avvio_di_un_altro_modello_non_e_di_questo(self):
        job = {"running": True, "name": "Avvio di Altro", "engine": "basalt", "step": "model", "pct": 40}
        self.assertNotIn("busy", self.signs(job=job))
        job["engine"] = "strata"
        self.assertNotIn("busy", self.signs(job=job))

    def test_avvia_elenca_solo_quello_che_manca(self):
        todo = lambda **k: self.page("todo(M)", **k)
        self.assertEqual(todo(), ["carica M 9B Q4", "allinea config.toml", "apre Codex Desktop"])
        self.assertEqual(todo(on={"basalt": {**MINE, "slug": "b", "id": "b"}}, codex={**OFF, "app": "vecchia"}), ["spegne Basalt", "carica M 9B Q4", "allinea config.toml", "chiude e riapre Codex Desktop"])
        self.assertEqual(todo(on={"strata": MINE}, codex=DONE), ["apre Codex Desktop"])
        self.assertEqual(todo(on={"strata": MINE}, codex={**DONE, "app": "pronta"}), [])
        self.assertEqual(self.page("harness = 'terminal'; todo(M)", on={"strata": MINE}, codex={**DONE, "app": "pronta", "terminal": "vecchia"}, harness={"codex": True, "terminal": True}), ["apre Codex nel terminale"])  # quelli aperti non si toccano

    def test_senza_codex_il_motore_si_avvia_lo_stesso(self):
        none = {"codex": False, "terminal": False}
        self.assertEqual(self.page("todo(M)", harness=none), ["carica M 9B Q4", "allinea config.toml"])
        self.assertEqual(self.page("stages(M)[3][2]", harness=none), "Non installato")

    def test_avvia_e_spento_con_il_motivo(self):
        for want, k in (("Prima scarica il modello.", {"path": None}), ("troppo grande", {"fit": {"v": "no"}}), ("Prima aggiorna Strata.", {"needs_update": True}), 
                        ("Tutto pronto.", {"on": {"strata": MINE}, "codex": {**DONE, "app": "pronta"}})):
            html = self.page("launchBox(M)", **k)
            self.assertIn(want, html)
            self.assertIn('data-off="1"', html)
        self.assertIn('data-off=""', self.page("launchBox(M)"))
        ahead = lambda v, **k: self.page(f"ahead = {{ id: M.id, fit: {{ v: '{v}' }} }}; launchBox(M)", **k)  # con i parametri scelti adesso
        self.assertIn("Con questi parametri", ahead("no"))
        self.assertIn('data-off="1"', ahead("no"))
        self.assertIn('data-off=""', ahead("ok", fit={"v": "no"}))

    def test_il_tasto_dice_pronto_a_partire_e_avviato(self):
        on, done = {"strata": MINE}, {**DONE, "app": "pronta"}
        look = lambda **k: re.search(r'class="btn main ?(\w*)".*?>(\w+)</button>', self.page("launchBox(M)", **k)).groups()
        self.assertEqual(look(), ("ready", "Avvia"))
        self.assertEqual(look(on=on, codex=DONE), ("ready", "Avvia"))  # manca ancora Codex
        self.assertEqual(look(on=on, codex=done), ("done", "Avviato"))
        self.assertEqual(look(path=None), ("", "Avvia"))
        self.assertEqual(look(on=on, codex=done, job={"running": True, "name": "Prova di M 9B Q4", "engine": "strata"}), ("", "Avvia"))

    def test_gli_harness_sono_raggruppati_e_quelli_mancanti_non_si_scelgono(self):
        html = self.page("harnessBox()")
        self.assertEqual(re.findall(r'data-tool="(\w+)"[^>]*?(disabled)?>', html), [("codex", ""), ("opencode", "disabled"), ("pi", "disabled"), ("claude", "disabled")])
        self.assertIn("Non trovati su questo PC: OpenCode, Pi, Claude Code", html)
        self.assertNotIn("Non trovati", self.page("harnessBox()", harness=ALL))
        off = re.findall(r'data-harness="(\w+)"[^>]*?(disabled)?>', html)
        self.assertEqual(off, [("codex", ""), ("terminal", "disabled")])
        self.assertIn("Non installato", html)

    def oc(self, call, **k):
        return self.page("harness = 'opencode'; " + call, **{"harness": ALL, **k})

    def test_opencode_ha_la_sua_colonna(self):
        html = self.oc("harnessBox(M)", opencode={**OC, "terminal": "pronta"})
        self.assertEqual(re.findall(r'data-harness="(\w+)"', html), ["opencode", "opencode_terminal"])
        self.assertIn("Chiuso", html)
        self.assertIn(">Aperto<", html)
        self.assertNotIn("disabled", html)
        old = self.page("harnessBox(M)", opencode={**OC, "old": True})
        self.assertIn("Aggiorna OpenCode", old)

    def test_opencode_segni_e_lista_di_avvio(self):
        todo, on = (lambda **k: self.oc("todo(M)", **k)), {"strata": MINE}
        self.assertEqual(todo(), ["carica M 9B Q4", "allinea opencode.jsonc", "apre OpenCode Desktop"])
        self.assertEqual(todo(opencode={**OC, "app": "pronta"}), ["carica M 9B Q4", "allinea opencode.jsonc"])  # aperto resta aperto
        self.assertEqual(todo(on=on, opencode=OC_DONE), ["apre OpenCode Desktop"])
        self.assertEqual(todo(on=on, opencode={**OC_DONE, "app": "pronta"}), [])
        self.assertEqual(self.page("harness = 'opencode_terminal'; todo(M)", harness=ALL, on=on, opencode={**OC_DONE, "app": "pronta"}), ["apre OpenCode nel terminale"])
        got = self.oc("stages(M)", on=on, opencode={**OC_DONE, "app": "pronta"}, codex={**OFF, "errors": {"strata": "guasto"}})
        self.assertEqual([s[0] for s in got], ["ok"] * 4)
        self.assertEqual((got[2][1], got[3][1:]), ("opencode.jsonc allineato", ["OpenCode Desktop", "Aperto: usa una sessione nuova"]))

    def test_opencode_non_vede_il_modello(self):
        k = {"on": {"strata": MINE}, "opencode": {**OC_DONE, "errors": {"strata": "OpenCode non vede il modello: il file è scritto, ma il modello non è nel suo elenco"}}}
        got = self.oc("stages(M)", **k)
        self.assertEqual(got[2], ["warn", "OpenCode non vede il modello", "Il file è scritto, ma il modello non è nel suo elenco"])
        self.assertEqual(got[3], ["wait", "OpenCode Desktop", "Non aperto: userebbe un altro modello"])
        self.assertEqual(self.oc("todo(M)", **k), ["allinea opencode.jsonc", "apre OpenCode Desktop"])

    def test_opencode_file_di_configurazione(self):
        call = "const els = {}; document.getElementById = id => ['tune-open'].includes(id) ? null : els[id] ??= {contains: () => false, innerHTML: ''}; routeBar(); els.config.innerHTML"
        html = self.oc(call, on={"strata": MINE}, opencode=OC_DONE)
        for want in ("opencode.jsonc", "strata/m-9b-q4", "http://127.0.0.1:47831/v1", "***", "Solo modelli locali", "checked", "Allinea OpenCode"):
            self.assertIn(want, html)
        self.assertNotIn("Codex", html)
        self.assertNotIn("checked", self.oc(call, opencode={**OC, "local": False}))
        self.assertNotIn("Solo modelli locali", self.page(call, harness=ALL))

    def test_pi_e_claude_code_hanno_una_riga_sola(self):
        for h, name in (("pi", "Pi"), ("claude", "Claude Code")):
            run = lambda call, **k: self.page(f"harness = '{h}'; " + call, **{"harness": ALL, **k})
            html = run("harnessBox(M)")
            self.assertEqual(re.findall(r'data-harness="(\w+)"', html), [h])
            self.assertIn("Nel terminale", html)
            self.assertIn(">Chiuso<", html)
            self.assertEqual(run("todo(M)"), ["carica M 9B Q4", "allinea models.json", f"apre {name}"])
            on = {"strata": MINE}
            self.assertEqual(run("todo(M)", on=on, cli={**CLI_DONE, "app": "pronta", "terminal": "pronta"}), [])
            old = {**CLI_DONE, "app": "vecchia", "terminal": "vecchia"}
            self.assertEqual(run("todo(M)", on=on, cli=old), [f"apre {name}"])
            self.assertEqual(run("stages(M)[3]", on=on, cli=old), ["warn", name, "Da riaprire: usa ancora il modello di prima"])
            panel = run("const els = {}; document.getElementById = id => ['tune-open'].includes(id) ? null : els[id] ??= {contains: () => false, innerHTML: ''}; routeBar(); els.config.innerHTML", on=on, cli=CLI_DONE)
            for want in ("m-9b-q4", "***", f"Allinea {name}", "pi --provider strata", f"models.json di {name}"):
                self.assertIn(want, panel)
            blind = {**CLI_DONE, "errors": {"strata": f"{name} non vede il modello: il file è scritto"}}
            self.assertEqual(run("stages(M)[2][1]", on=on, cli=blind), f"{name} non vede il modello")

    def test_si_parte_dal_primo_harness_installato(self):
        only = {**dict.fromkeys(ALL, False), "claude": True}
        call = "document.getElementById = id => null; S.settings = {}; keepHarness(); harness"
        self.assertEqual(self.page(call, harness=only), "claude")
        self.assertEqual(self.page(call, harness=dict.fromkeys(ALL, False)), "codex")

    def test_i_tasti_dei_motori_hanno_il_loro_colore(self):
        html = self.page("engineSeg()")
        self.assertRegex(html, r'data-engine="basalt" style="--h:#d55181"')
        self.assertRegex(html, r'data-engine="strata" style="--h:#c98500"')

    def test_l_harness_scelto_si_ricorda_se_c_e_ancora(self):
        call = "document.getElementById = id => null; S.settings = {harness: 'opencode'}; keepHarness(); harness"
        self.assertEqual(self.page(call, harness=ALL), "opencode")
        self.assertEqual(self.page(call), "codex")
        run = {"running": True, "name": "Avvio di M 9B Q4", "engine": "strata", "step": "config", "harness": "codex"}
        self.assertEqual(self.oc("keepHarness(); harness", job=run), "codex")  # durante l'avvio si vede quello che si sta avviando
        self.assertEqual(self.page("S.settings = {}; keepHarness(); harness = 'opencode'; keepHarness(); harness"), "codex")  # tolto mentre la pagina è aperta

    def test_i_grafici_dicono_il_modello_scelto(self):
        for panel in ("diskTable(M, ofModel(M))",):
            self.assertIn('class="of"', self.page(f"S.ssd = {{}}; S.engines.strata.disk = 'D:'; S.history = {json.dumps([row(1, 'M-9B-Q4', 'mtp', 120, 11)])}; {panel}"), panel)

    def test_i_parametri_si_cambiano_anche_dal_banco_prova(self):
        html = self.page("sel.view = 'banco'; actions(M)")
        self.assertLess(html.index("Parametri del motore"), html.index("Prova…"))
        self.assertIn("Prova…", self.page("actions(M)"))


if __name__ == "__main__":
    unittest.main()
