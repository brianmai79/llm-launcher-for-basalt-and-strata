"""I conti dei grafici del Banco prova stanno nella pagina: qui girano con Node, se c'e'."""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

NODE = shutil.which("node")
RUN = """
const vm = require('vm'), fs = require('fs'), [file, names, call] = process.argv.slice(1);
const ctx = { LOCALE: 'it-IT', document: { addEventListener() {} }, ENGINES: { basalt: 'Basalt', strata: 'Strata' }, S: { engines: { basalt: { models: [] }, strata: { models: [] } } } };
const names_ = JSON.parse(names);
for (const [engine, version, name] of names_) ctx.S.engines[engine].models.push({ version, name, path: 'x' });
console.log(JSON.stringify(vm.runInNewContext(fs.readFileSync(file, 'utf8') + ';' + call, ctx)));
"""
NAMES = [["strata", "qwen4-35b-a3b-ad-q4_k_m", "Qwen4-35B-A3B AD-Q4_K_M"], ["strata", "qwen4-35b-a3b-gsq-iq3_s", "Qwen4-35B-A3B GSQ-IQ3_S"],
         ["basalt", "Qwen4-35B-A3B-NVFP4", "Qwen4 35B A3B"], ["basalt", "Mistral-5-Nano-Preview-MXFP4", "Mistral 5 Nano"]]


def row(n, model, drafter="off", speed=None, right=None, engine="strata", **more):
    return {"date": f"2026-12-23T12:{n:02}:00+00:00", "engine": engine, "model": model, "bytes": 1, "drafter": drafter, "name": drafter, "context": 131072, "vision": False, "watt": 175,
            "speeds": {}, "quality": None if right is None else {"right": right, "of": 12},
            "common": None if speed is None else {t: {"mean": speed, "min": speed, "max": speed} for t in ("Conversazione", "Codice", "Prosa")}, **more}


@unittest.skipUnless(NODE, "Node non c'e'")
class Conti(unittest.TestCase):
    def js(self, call, rows, names=NAMES):
        r = subprocess.run([NODE, "-e", RUN, str(Path(__file__).parent.parent / "web/grafici.js"), json.dumps(names), f"const R = {json.dumps(rows)}; {call}"], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def one(self, rows, fast="true"):
        return self.js(f"(s => ({{ right: s.right, lo: s.lo, hi: s.hi, state: s.state, run: runOf(s, {fast})?.drafter, speed: runOf(s, {fast}) && average(runOf(s, {fast})) }}))(standings(R)[0])", rows)

    def test_risposte_medie_e_intervallo(self):
        got = self.one([row(1, "a", "mtp", 180, 8), row(2, "a", "mtp", 180, 7), row(3, "a", "mtp", 180, 6)])
        self.assertEqual((got["right"], got["lo"], got["hi"], got["state"]), (7, 6, 8, "no"))

    def test_un_file_cambiato_riparte_da_zero(self):
        got = self.one([row(1, "a", "mtp", 180, 12), row(2, "a", "mtp", 180, 5, bytes=2)])
        self.assertEqual((got["right"], got["lo"], got["hi"]), (5, 5, 5))

    def test_velocita_del_drafter_piu_veloce_o_senza(self):
        rows = [row(1, "a", "mtp", 180, 11), row(2, "a", "dflash2", 200), row(3, "a", "off", 130)]
        self.assertEqual(self.one(rows)["run"], "dflash2")
        self.assertEqual(self.one(rows, "false")["speed"], 130)
        self.assertIsNone(self.one(rows[:2], "false").get("speed"))

    def test_conta_l_ultima_prova_a_128k_con_la_visione_spenta(self):
        got = self.one([row(1, "a", "mtp", 250, 11), row(2, "a", "mtp", 210), row(3, "a", "mtp", 90, vision=True), row(4, "a", "mtp", 80, context=262144)])
        self.assertEqual(got["speed"], 210)
        self.assertEqual(self.one([row(1, "a", "mtp", 80, 11, context=262144)])["speed"], 80)

    def test_il_drafter_provato_solo_a_256k_non_sparisce(self):
        """Una prova senza drafter a 128K faceva scartare quella con il drafter a 256K: la scheda restava ferma sui numeri di prima."""
        rows = [row(1, "a", "off", 47, 11), row(2, "a", "off", 49, context=262144), row(3, "a", "on", 55, context=262144)]
        self.assertEqual((self.one(rows)["run"], self.one(rows)["speed"]), ("on", 55))
        self.assertEqual(self.one(rows, "false")["speed"], 47)

    def test_stessa_famiglia_stessa_tinta_toni_diversi(self):
        got = self.js("standings(R).map(s => [s.family, s.label, s.color, TONES.findIndex(t => t.includes(s.color))])",
                      [row(1, "qwen4-35b-a3b-ad-q4_k_m"), row(2, "Mistral-5-Nano-Preview-MXFP4", engine="basalt"), row(3, "Qwen4-35B-A3B-NVFP4", engine="basalt"), row(4, "qwen4-35b-a3b-gsq-iq3_s")])
        self.assertEqual([x[0] for x in got], ["Qwen4 35B A3B", "Mistral 5 Nano", "Qwen4 35B A3B", "Qwen4 35B A3B"])
        self.assertEqual([x[1] for x in got], ["AD-Q4_K_M", "Mistral 5 Nano", "Qwen4 NVFP4", "GSQ-IQ3_S"])
        self.assertEqual([x[3] for x in got], [0, 1, 0, 0])
        self.assertEqual(len({x[2] for x in got}), 4)

    def test_un_modello_nuovo_non_cambia_i_colori_degli_altri(self):
        old = [row(5, "qwen4-35b-a3b-ad-q4_k_m"), row(6, "Mistral-5-Nano-Preview-MXFP4", engine="basalt")]
        colors = "Object.fromEntries(standings(R).map(s => [s.model, s.color]))"
        before, after = self.js(colors, old), self.js(colors, [*old, row(7, "qwen4-35b-a3b-gsq-iq3_s"), row(8, "altro-9b-q4")])
        self.assertEqual(before, {k: after[k] for k in before})

    def test_la_stessa_misura_copiata_conta_una_volta(self):
        got = self.one([row(1, "a", "mtp", 180, 8), row(2, "a", "off", 130, 8, copied=True), row(3, "a", "on", 170, 8, copied=True), row(4, "a", "mtp", 180, 12)])
        self.assertEqual((got["right"], got["state"]), (10, "ok"))

    def test_due_versioni_con_lo_stesso_nome_si_distinguono(self):
        names = [["basalt", "Flash-Next-IQ1_S", "Qwen3.8 Flash-Next"], ["basalt", "Flash-Next-IQ2_XS", "Qwen3.8 Flash-Next"]]
        got = self.js("standings(R).map(s => s.label)", [row(1, "Flash-Next-IQ1_S", engine="basalt"), row(2, "Flash-Next-IQ2_XS", engine="basalt")], names)
        self.assertEqual(got, ["Qwen3.8 Flash Next IQ1_S", "Qwen3.8 Flash Next IQ2_XS"])

    def test_cancellare_un_file_non_cambia_nome_ne_colori(self):
        rows = [row(1, "FN-IQ1_S", engine="basalt"), row(2, "FN-IQ2_XS", engine="basalt"), row(3, "Mistral-5-Nano-Preview-MXFP4", engine="basalt")]
        names = [["basalt", "FN-IQ1_S", "Flash-Next"], ["basalt", "FN-IQ2_XS", "Flash-Next"], NAMES[3]]
        call = "standings(R).map(s => [s.label, s.color])"
        self.assertEqual(self.js(call, rows, names), self.js("S.engines.basalt.models[1].path = null; " + call, rows, names))


PAGE = """
const vm = require('vm'), fs = require('fs'), [web, state, call] = process.argv.slice(1);
const el = () => new Proxy({ dataset: {}, classList: {}, style: {} }, { get: (t, k) => k in t ? t[k] : () => [], set: (t, k, v) => (t[k] = v, true) });
const document = { documentElement: { lang: 'it' }, querySelector: () => ({ content: '' }), querySelectorAll: () => [], getElementById: el, addEventListener(type, f) { if (type === 'click') heard.push(f); } }, heard = [];
const ctx = vm.createContext({ document, heard, console, location: { hash: '' }, addEventListener() {}, setTimeout() {}, fetch: () => new Promise(() => {}) });
ctx.window = ctx;
for (const f of ['en', 'lingua', 'app', 'seguiti', 'percorso', 'grafici', 'place', 'prova', 'versione']) vm.runInContext(fs.readFileSync(`${web}/${f}.js`, 'utf8'), ctx);
console.log(JSON.stringify(vm.runInContext(`S = ${state}; ${call}`, ctx)));
"""


@unittest.skipUnless(NODE, "Node non c'e'")
class Pannelli(unittest.TestCase):
    """I pannelli disegnati davvero, con la pagina intera e uno storico scelto."""
    def draw(self, call, rows, version="m-9b-q4", name="M 9B Q4", path="x"):
        model = {"engine": "strata", "id": "m", "version": version, "name": name, "path": path, "fit": {"v": "ok"}}
        state = {"engines": {"basalt": {"models": []}, "strata": {"models": [model]}}, "history": rows}
        r = subprocess.run([NODE, "-e", PAGE, str(Path(__file__).parent.parent / "web"), json.dumps(state), f"const M = S.engines.strata.models[0]; {call}"], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)
        html = json.loads(r.stdout)
        self.assertNotRegex(html, "NaN|undefined|null")
        return html

    OLD = {"date": "2026-12-20", "engine": "strata", "version": "1", "model": "m-9b-q4", "vision": False, "watt": 65, "params": {"kv": "int8"}, "speeds": {"Conversazione": {"mean": 1, "min": 1, "max": 1, "runs": [1]}}, "quality": None}

    def test_storico_vuoto_o_solo_vecchio(self):
        for rows in ([], [self.OLD]):
            html = self.draw("mapPanel(M) + scoreCard(M) + usedLine(M)", rows)
            self.assertIn("Mai provato su questo PC", html)

    def test_un_testo_comune_rinominato_non_rompe_la_scheda(self):
        new = row(2, "m-9b-q4", "off", 120, 11, params={})
        new["common"] = {"Dialogo": new["common"]["Codice"]}
        self.assertIn('data-text="Dialogo"', self.draw("scoreCard(M) + mapPanel(M)", [row(1, "m-9b-q4", "off", 120, 11, params={}), new]))

    def test_la_barra_delle_risposte_ha_tre_colori(self):
        for right, want, word in ((12, "ok", "Affidabile"), (11, "ok", "Affidabile"), (10, "medio", "Qualche errore"), (8, "medio", "Qualche errore"), (7, "no", "Sbaglia troppo"), (0, "no", "Sbaglia troppo")):
            html = self.draw("scoreCard(M)", [row(1, "m-9b-q4", "mtp", 120, right)])
            self.assertIn(f'class="twelve {want}"', html)
            self.assertIn(word, html)
            self.assertEqual(html.count('<i class="yes">'), right)

    def test_il_guadagno_del_drafter_testo_per_testo(self):
        """Sulla conversazione puo' essere quasi zero e sul codice no: si vedono tutti insieme."""
        off, on = row(1, "m-9b-q4", "off", 50, 11), row(2, "m-9b-q4", "on", 50, 11)
        on["common"]["Codice"] = {"mean": 65, "min": 65, "max": 65}
        cells = {f"{r['drafter']}|131072": {"drafter": r["drafter"], "context": 131072, "name": "DFlash 2", "quality": None, "date": r["date"], "mean": v, "min": v, "max": v} for r, v in ((off, 40), (on, 60))}
        test = {"drafters": ["on", "off"], "contexts": [131072], "cells": cells, "best": None, "even": [], "tie": [], "wrong": [], "version": "1", "watt": 175, "date": on["date"]}
        html = self.draw(f"trials = {json.dumps([{'vision': False, 'tests': {'Testo breve': test}}]).replace('null', 'undefined')}; resultPanel(M)", [{**r, "params": {}} for r in (off, on)])
        self.assertIn("Quanto aggiunge DFlash 2 con contesto 128K: Testo breve +50%, Conversazione 0%, Codice +30%, Prosa 0%.", html)

    def test_provato_ma_senza_risposte_ne_testi_non_e_mai_provato(self):
        html = self.draw("mapPanel(M)", [row(1, "m-9b-q4", "mtp")])
        self.assertNotIn("mai provato", html)
        self.assertIn("risposte e velocità sui testi comuni da misurare", html)

    def test_una_casella_cliccata_non_ferma_il_ridisegno(self):
        # la casella ha value "on" e defaultValue "": sembrava un campo in modifica, e il grafico restava com'era
        got = self.draw("[{type: 'checkbox', value: 'on', defaultValue: ''}, {type: 'text', value: '8', defaultValue: '4'}, {type: 'text', value: '4', defaultValue: '4'}].map(a => { document.activeElement = {tagName: 'INPUT', ...a}; return editing(); }).join()", [])
        self.assertEqual(got, "false,true,false")

    def test_una_cartella_rifiutata_resta_scritta_con_il_motivo(self):
        call = "homeTry = {engine: 'strata', folder: 'D:\\\\Sbagliata', error: 'manca version.txt'}; sel = M; homeBox({path: 'D:\\\\Basalt', problem: null, auto: false})"
        html = self.draw(call, [])
        self.assertIn('value="D:\\Sbagliata"', html)
        self.assertIn("Cartella non cambiata: manca version.txt.", html)

    def test_la_cartella_trovata_da_sola_si_puo_cambiare(self):
        html = self.draw("sel = M; homeBox({path: 'D:\\\\Basalt', problem: null, auto: true})", [])
        self.assertIn("Trovata da sola.", html)
        self.assertIn('id="home-browse"', html)
        self.assertNotIn("home-search", html)

    def test_se_il_motore_manca_si_cerca_o_si_scarica(self):
        html = self.draw("sel = M; homeBox({path: 'D:\\\\Basalt', problem: 'manca', auto: false})", [])
        for piece in ('id="home"', 'id="home-browse"', 'id="home-search"', "https://github.com/"):
            self.assertIn(piece, html)

    def test_lo_stesso_drafter_ha_la_stessa_forma(self):
        got = self.draw("[shapeOf({drafter: 'on', name: 'MTP'}) === shapeOf({drafter: 'mtp', name: 'MTP'}), shapeOf({drafter: 'on', name: 'DFlash 2'}) === shapeOf({drafter: 'dflash2', name: 'DFlash 2'})].join()", [])
        self.assertEqual(got, "true,true")

    def test_un_modello_mai_provato_non_attenua_gli_altri(self):
        rows = [row(2, "altro-9b-q8", "mtp", 90, 10)]
        html = self.draw("mapPanel(M)", rows)
        self.assertNotRegex(html, r'class="[^"]*\bmine\b')
        self.assertEqual(html.count(" disabled"), 2)  # senza prove non c'e' un dettaglio in cui scendere
        self.assertIn("non è ancora nel grafico: va provato", html)
        self.assertIn('data-trial="m"', html)
        self.assertNotIn('data-trial="m"', self.draw("mapPanel(M)", rows, path=None))

    MANY = """const add = (engine, id, path, name = id) => { const m = {engine, id, name, version: id, group: id, author: 'u', gib: 9, path, fit: {v: 'ok'}}; S.engines[engine].models.push(m); return m; };
      add('basalt', 'b1', 'x'); add('strata', 's2', 'x'); add('basalt', 'b9', null); S.settings = {chosen: []};"""

    def test_l_elenco_mostra_solo_il_motore_scelto_e_i_suoi_modelli_scaricati_in_cima(self):
        html = self.draw(self.MANY + "sel = {engine: 'basalt', id: 'b1'}; restOpen = true; sideList()", [])
        self.assertEqual([html.count(f'data-go="{x}"') for x in ("b1", "b9", "m", "s2")], [1, 1, 0, 0])
        self.assertLess(html.index("Scaricati · 1"), html.index('data-go="b9"'))
        self.assertIn("2 modelli scaricati per Strata", html)
        self.assertIn('data-engine="strata"', html)

    def test_il_banco_mette_insieme_i_due_motori_e_i_modelli_provati_in_passato(self):
        old = [row(1, "b9", "mtp", 90, 10, engine="basalt", params={}), row(2, "sparito-9b-q4", "mtp", 80, 9, params={})]
        bench = "S.ssd = {}; S.hw = {disks: {}}; S.support = {}; for (const e of Object.values(S.engines)) { e.disk = 'D:'; e.reports = []; } for (const m of everyModel()) Object.assign(m, {reports: {stop: [], more: []}, note: '', author: 'u', gib: 9, group: m.id, fit: {v: 'ok', why: '', source: 'stima'}}); "
        html = self.draw(self.MANY + bench + "add('basalt', 'b7', null); sel = {engine: 'basalt', id: 'b1', view: 'banco'}; VIEW.banco(null, current())", old)
        self.assertEqual([html.count(f'data-go="{x}"') for x in ("b1", "m", "s2", "b9", "storico/sparito-9b-q4", "b7")], [1, 1, 1, 1, 1, 0])
        self.assertIn("Sul PC e provati · 5", html)
        self.assertLess(html.index("Sul PC · 3"), html.index("Provati in passato · 2"))
        self.assertLess(html.index('class="cards"'), html.index("panel hero"))  # prima si sceglie, poi si legge
        other = self.draw(self.MANY + "add('basalt', 'b2', null); " + bench + "for (const m of S.engines.basalt.models) m.group = 'g'; onlyMine = false; sel = {engine: 'basalt', id: 'b2', view: 'banco'}; VIEW.banco(null, current())", old)
        self.assertRegex(other, r'data-go="b2"[^>]*aria-pressed="true"')  # mai provata, ma dello stesso gruppo di una sul PC
        gone = self.draw(self.MANY + bench + "sel = {engine: 'strata', id: 'storico/sparito-9b-q4', view: 'banco'}; settle(); VIEW.banco(null, current())", old)
        self.assertIn("restano i risultati delle prove", gone)
        self.assertNotIn('data-act="', gone.split('aria-label="Disco"')[0])
        self.assertEqual(self.draw(self.MANY + "sel = {engine: 'strata', id: 'storico/sparito-9b-q4', view: 'mappa'}; settle(); sel.id", old), "m")

    def test_un_modello_riscaricato_o_doppio_non_compare_due_volte(self):
        self.assertEqual(self.draw("S.engines.strata.models.push({...M, id: 'doppio', path: null}); benched().map(m => m.id).join()", [row(1, "m-9b-q4")]), "m")

    def test_la_mappa_segue_i_parametri_del_cruscotto(self):
        html = self.draw(self.MANY + """S.hw = {vram_gib: 16, disks: {}}; S.support = {}; S.engines.strata.reports = []; M.group = 'm'; M.reports = {stop: [], more: []}; M.author = 'u'; M.note = ''; M.gib = 9; M.fit = {v: 'ok', why: '', source: 'stima', vram: 10, ram: 1, ssd: 0};
          const p = (key, value, more) => ({key, value, default: 'a', options: ['a', 'b'], ...more}); params = [p('secondario', 'b'), p('fermo', 'a', {quiet: true}), p('principale', 'a', {main: true})]; ahead = {id: 'm', fit: {v: 'limite', why: '', source: 'stima', vram: 15, ram: 7, ssd: 0}};
          sel = {engine: 'strata', id: 'm', view: 'mappa'}; VIEW.mappa(null, M)""", [])
        self.assertLess(html.index(">principale<"), html.index(">secondario<"))
        self.assertNotIn(">fermo<", html)
        self.assertIn("Scheda video 15, RAM 7 GiB", html)

    def test_il_download_dice_da_dove_arriva_il_drafter(self):
        for engine, d, want in (("strata", {"how": "down", "name": "DFlash 2", "bytes": 2 ** 29}, "scaricato insieme al modello</b>.*\\+ 0,5 GiB"), ("strata", {"how": "down", "name": "MTP", "bytes": 0}, "già sul PC"),
                                ("strata", {"how": "make", "name": "MTP", "bytes": 2 ** 30}, "lo scarica e lo prepara"), ("basalt", {"how": "in", "name": "MTP", "bytes": 0}, "MTP, già dentro il file</b>.*Incluso"),
                                ("basalt", {"how": "none"}, "Senza drafter"), ("strata", {"how": "?", "name": None, "bytes": None}, "Drafter da verificare")):
            self.assertRegex(self.draw(f"P = {{engine: '{engine}'}}; partsBox({{version: 'v', gib: 18}}, {json.dumps(d)})", []), want)

    OFFERS = """T = {short: false, on: new Set(['strata|m', 'basalt|b1', 'strata|s2']), errors: {}, touched: false, offers: {
        'strata|m': {drafters: [{id: 'mtp', name: 'MTP', default: true}, {id: 'dflash2', name: 'DFlash 2'}, {id: 'off', name: 'Senza drafter'}], contexts: [{tokens: 32768}, {tokens: 131072, default: true}], vision: [false, true], minutes: 6, quick: 2},
        'basalt|b1': {drafters: [{id: 'on', name: 'MTP', default: true}, {id: 'off', name: 'Senza drafter'}], contexts: [{tokens: 131072}, {tokens: 262144, no: 'non entra'}], vision: [false], minutes: 5, quick: 1},
        'strata|s2': {drafters: [{id: 'profile', name: 'Come nel profilo', default: true}], contexts: [{tokens: 131072}], vision: [false], minutes: 9, quick: 3}}};
      const see = k => { const r = runsOf(k); return [r.drafters.map(d => d.id).join('+'), r.contexts.join('+'), r.visions.join('+'), r.n, r.minutes].join(' '); }, all = () => ['strata|m', 'basalt|b1', 'strata|s2'].map(see).join(' / ');"""

    def test_piu_modelli_provano_solo_quello_che_hanno(self):
        run = lambda more: self.draw(self.MANY + self.OFFERS + f"choose(); {more} all()", [])
        self.assertEqual(run(""), "mtp+dflash2 131072 false 2 12 / on 131072 false 1 5 / profile 131072 false 1 9")
        # visione e contesto a cui uno solo arriva: gli altri restano fuori da quella combinazione
        self.assertEqual(run("T.pick = {drafters: ['MTP'], contexts: [32768, 262144], visions: [true]};"), "mtp 32768 true 1 6 / on   0 0 / profile   0 0")
        self.assertEqual(run("T.short = true; T.pick.visions = [true];"), "mtp+dflash2 131072 false 2 4 / on 131072 false 1 1 / profile 131072 false 1 3")

    def test_un_modello_solo_parte_dalle_sue_scelte(self):
        self.assertEqual(self.draw(self.MANY + self.OFFERS + "T.on = new Set(['strata|m']); choose(); see('strata|m')", []), "mtp+off 131072 false 2 12")
        # una scelta fatta a mano resta anche se aggiungi un modello
        self.assertEqual(self.draw(self.MANY + self.OFFERS + "T.touched = true; T.pick = {drafters: ['Senza drafter'], contexts: [32768], visions: [false]}; choose(); see('strata|m')", []), "off 32768 false 1 6")

    PLAN = """const plan = {started: 1000, begun: 1600, phases: [{name: 'Carica il modello', state: 'ok', text: ''}, {name: 'Velocità', state: 'run', text: 'giro 2 su 3'}, {name: 'Domande', state: 'wait', text: ''}],
      runs: [{engine: 'basalt', id: 'b1', name: 'Uno', minutes: 10, combos: [{label: 'MTP, 128K', state: 'ok', speed: 171.2, right: 10}]}, {engine: 'strata', id: 'm', name: 'Due', minutes: 10, combos: [{label: 'MTP, 128K', state: 'run'}, {label: 'DFlash 2, 128K', state: 'wait'}]},
             {engine: 'strata', id: 's2', name: 'Tre', minutes: 10, combos: [{label: 'MTP, 128K', state: 'no', why: 'memoria finita'}]}]};"""

    def test_l_avanzamento_conta_i_minuti_e_mostra_i_risultati(self):
        self.assertEqual(self.draw(self.PLAN + "const a = advance(plan, 1900); [a.pct, a.end, a.at].join()", []), "62,2800,1")
        html = self.draw(self.PLAN + "planPanel({running: true, plan})", [])
        for piece in ("<b>171,2</b> token/s · 10 su 12", "memoria finita", "non riuscita", "giro 2 su 3", "Adesso"):
            self.assertIn(piece, html)
        self.assertRegex(html, r'class="nowbox">.*<h3>Due</h3>')
        self.assertNotIn("Adesso", self.draw(self.PLAN + "plan.runs[1].combos.forEach(c => c.state = 'skip'); planPanel({running: false, plan})", []))

    def test_una_combinazione_piu_lenta_della_stima_non_arriva_alla_fine(self):
        self.assertEqual(self.draw(self.PLAN + "String(advance(plan, 1e6).pct)", []), "73")

    def points(self, rows, more=""):
        call = f"JSON.stringify(duos({more or 'M'}).map(p => [p.s.model, p.r.drafter, p.r.vision, +p.q.toFixed(2), p.v, p.n, p.soft]))"
        return json.loads(self.draw(call, rows))

    def test_un_punto_per_drafter_con_la_media_delle_prove(self):
        rows = [row(1, "m-9b-q4", "off", 100, 10), row(2, "m-9b-q4", "mtp", 200, 11), row(3, "m-9b-q4", "mtp", 220, 12, context=262144)]
        self.assertEqual(self.points(rows), [["m-9b-q4", "off", False, 10, 100, 1, ""], ["m-9b-q4", "mtp", False, 11.5, 210, 2, ""]])
        self.assertEqual(self.points(rows, "M, '', 262144"), [["m-9b-q4", "mtp", False, 12, 220, 1, ""]])

    def test_il_punto_segue_il_testo_scelto(self):
        one = row(1, "m-9b-q4", "off", 100, 10)
        one["common"]["Codice"]["mean"] = 160
        self.assertEqual([self.points([one], f"M, {t}")[0][4] for t in ("''", "'Codice'", "'Prosa'")], [120, 160, 100])

    def test_le_risposte_non_misurate_vengono_dalle_altre_prove_del_modello_e_si_dice(self):
        rows = [row(1, "m-9b-q4", "off", 100, 10), row(2, "m-9b-q4", "mtp", 200), row(3, "m-9b-q4", "dflash2", 300, 4, copied=True), row(4, "altro-9b-q8", "mtp", 90)]
        self.assertEqual([(p[1], p[3], p[6]) for p in self.points(rows)], [("off", 10, ""), ("mtp", 10, "rest"), ("dflash2", 4, "copied")])
        html = self.draw("mapPanel(M)", rows)
        self.assertEqual((html.count("risposte misurate in altre prove del modello"), html.count("risposte misurate con un altro drafter")), (2, 2))  # in aria-label e title
        self.assertRegex(html, "Fuori dal grafico.*<b>altro q8</b>")
        table = html.split("<tbody>")[1]
        self.assertEqual((table.count("non misurate"), table.count("media delle altre prove"), table.count("misurate con un altro drafter")), (1, 1, 1))  # la velocità resta nella tabella

    def test_le_risposte_prese_dalle_altre_prove_non_sono_arrotondate(self):
        """Senza drafter 10 e 11, con il drafter solo la velocità: arrotondando, il drafter sembrava più preciso."""
        rows = [row(1, "m-9b-q4", "off", 100, 10), row(2, "m-9b-q4", "off", 100, 11), row(3, "m-9b-q4", "mtp", 200)]
        self.assertEqual([p[3] for p in self.points(rows)], [10.5, 10.5])

    def test_un_testo_che_manca_e_un_contesto_senza_prove(self):
        rows = [row(1, "m-9b-q4", "off", 100, 10), row(2, "m-9b-q4", "mtp", 200, 11)]
        del rows[0]["common"]["Codice"]
        self.assertEqual([p[1] for p in self.points(rows, "M, 'Codice'")], ["mtp"])
        self.assertEqual(self.points(rows, "M, '', 262144"), [])
        other = row(3, "altro-9b-q8", "off", 100, 10, engine="basalt", context=262144)
        self.assertIn("Nessuna prova con questi filtri.", self.draw("shownCtx = 262144; shownEngine = 'strata'; mapPanel(M)", [*rows, other]))

    def test_con_la_sola_velocita_non_da_la_colpa_ai_filtri(self):
        html = self.draw("mapPanel(M)", [row(1, "m-9b-q4", "off", 100)])
        self.assertNotIn("Nessuna prova con questi filtri", html)
        self.assertIn("fuori dal grafico: 100 token al secondo, risposte da misurare", html)

    def test_il_modello_scelto_risalta_e_gli_altri_mostrano_solo_il_nome(self):
        html = self.draw("mapPanel(M)", [row(1, "m-9b-q4", "off", 80, 11), row(2, "m-9b-q4", "mtp", 120, 11), row(3, "altro-9b-q8", "mtp", 90, 10)])
        self.assertEqual((html.count('class="dot mine hollow"'), html.count('class="dot  hollow"'), html.count('class="who mine"')), (2, 1, 2))
        self.assertIn("11 risposte giuste su 12, da 80 token al secondo senza drafter a 120 con mtp", html)
        self.assertNotIn("10 su 12, 90 al secondo", html)
        self.assertIn("11 risposte giuste su 12, 120 token al secondo", self.draw("mapPanel(M)", [row(1, "m-9b-q4", "mtp", 120, 11)]))

    DEEP = [row(1, "m-9b-q4", "off", 100, 10), row(2, "m-9b-q4", "mtp", 200, 11), row(3, "m-9b-q4", "mtp", 220, 12), row(4, "m-9b-q4", "mtp", 180, 9, context=262144), row(5, "m-9b-q4", "mtp", 190, vision=True), row(6, "altro-9b-q8", "off", 50, 12)]

    def test_il_primo_livello_non_conta_la_visione_accesa(self):
        self.assertEqual(self.points(self.DEEP), [["m-9b-q4", "off", False, 10, 100, 1, ""], ["m-9b-q4", "mtp", False, 10.67, 200, 3, ""], ["altro-9b-q8", "off", False, 12, 50, 1, ""]])
        self.assertEqual(self.points(self.DEEP[4:5]), [])

    def test_solo_questo_un_segno_per_drafter_contesto_e_visione(self):
        html = self.draw("shownLevel = 2; mapPanel(M)", self.DEEP)
        self.assertEqual(html.count('class="dot '), 4)
        self.assertNotIn("altro", html)
        self.assertEqual(html.count("<polyline"), 1)  # solo a 128K con la visione spenta c'e' sia senza sia con il drafter
        self.assertIn("punto al centro: visione accesa", html)
        for piece in ("mtp, 128K</", "mtp, 256K</", "mtp, 128K, visione</", "2 prove", "media delle altre prove", "<b>11,5</b>", "<b>210</b>"):
            self.assertIn(piece, html)
        self.assertIn('data-deep="1" open', html)

    def test_ogni_prova_un_segno_con_lo_stesso_numero_della_tabella(self):
        html = self.draw("shownLevel = 3; mapPanel(M)", self.DEEP)
        self.assertEqual((html.count('class="dot '), html.count("<polyline")), (5, 0))
        self.assertEqual(re.findall(r'class="nth">(\d)<', html), list("54321"))  # l'ultima in cima
        self.assertEqual(sorted(re.findall(r'class="who [^>]*>(\d)<', html)), list("12345"))
        only = self.draw("shownLevel = 3; shownCtx = 262144; mapPanel(M)", self.DEEP)
        self.assertEqual(re.findall(r'class="nth">(\d)<', only), ["4"])  # filtrando i numeri non cambiano

    def test_le_barre_delle_risposte_seguono_i_tre_colori_e_le_mezze(self):
        html = self.draw("shownLevel = 2; mapPanel(M)", self.DEEP[1:3])
        cell = html.split("<tbody>")[1]
        self.assertIn('class="twelve ok"', cell)  # 11,5
        self.assertEqual((cell.count('<i class="yes">'), cell.count('class="half" style="--part:50.00%"')), (11, 1))
        self.assertIn('class="twelve no"', self.draw("shownLevel = 2; mapPanel(M)", [row(1, "m-9b-q4", "off", 100, 7)]))

    def test_le_barre_della_velocita_hanno_una_scala_sola(self):
        rows = [row(1, "m-9b-q4", "off", 100, 10), row(2, "m-9b-q4", "mtp", 226, 10)]
        for more in ("", "shownCtx = 131072; "):
            html = self.draw(more + "shownLevel = 2; mapPanel(M)", [*rows, row(3, "m-9b-q4", "off", 40, 10, context=262144)])
            self.assertIn("250 al secondo", html)
            self.assertEqual(html.count('width:40.00%'), 3)
        self.assertIn("3,5 al secondo", self.draw("shownLevel = 2; mapPanel(M)", [row(1, "m-9b-q4", "off", 3.2, 10)]))

    def test_un_testo_mai_misurato_non_ha_una_barra(self):
        rows = [row(1, "m-9b-q4", "off", 100, 10), row(2, "m-9b-q4", "mtp", 200, 11)]
        del rows[0]["common"]["Codice"]
        self.assertEqual(self.draw("shownLevel = 2; mapPanel(M)", rows).count('class="speed"'), 5)

    def test_da_usare_solo_i_modelli_con_un_segno_nella_zona_giusta(self):
        for speed, right, want in ((100, 10, 1), (99, 12, 0), (300, 9, 0), (300, None, 0)):
            self.assertEqual(self.draw("mapPanel(M)", [row(1, "m-9b-q4", "mtp", speed, right)]).count("Da usare:"), want, (speed, right))
        rows = [row(1, "m-9b-q4", "mtp", 150, 11), row(2, "m-9b-q4", "mtp", 30, context=262144)]  # la media, 90, e' fuori
        self.assertNotIn("Da usare:", self.draw("mapPanel(M)", rows))

    def test_le_risposte_copiate_restano_nel_loro_contesto(self):
        """In una prova completa le risposte si misurano una volta per contesto: con la media del modello sembrava che il drafter le cambiasse."""
        rows = [row(1, "m-9b-q4", "off", 100, 12), row(2, "m-9b-q4", "off", 100, 6, context=262144), row(3, "m-9b-q4", "mtp", 200, 12, copied=True), row(4, "m-9b-q4", "mtp", 200, 6, context=262144, copied=True)]
        for level in (2, 3):
            html = self.draw(f"shownLevel = {level}; mapPanel(M)", rows)
            self.assertEqual(sorted(re.findall(r"contesto (\d+)K: (\d+) risposte giuste", html)), [("128", "12")] * 4 + [("256", "6")] * 4)
            self.assertEqual(html.split("<tbody>")[1].count("misurate con un altro drafter"), 2)
            self.assertNotIn("media delle altre prove", html)

    def test_solo_visione_accesa_o_sola_velocita_lo_dice(self):
        self.assertIn("provato solo con la visione accesa", self.draw("mapPanel(M)", [row(1, "m-9b-q4", "off", 100, 10, vision=True)]))
        self.assertIn("non è ancora nel grafico: mancano le risposte", self.draw("mapPanel(M)", [row(1, "m-9b-q4", "off", 100)]))

    def test_un_contesto_con_la_sola_visione_accesa_si_sceglie_solo_nel_dettaglio(self):
        rows = [row(1, "m-9b-q4", "off", 100, 10), row(2, "m-9b-q4", "off", 90, 10, context=262144, vision=True)]
        self.assertNotIn('data-ctx="262144"', self.draw("mapPanel(M)", rows))
        self.assertIn('data-ctx="262144"', self.draw("shownLevel = 2; mapPanel(M)", rows))

    def test_il_clic_su_un_segno_scende_nel_suo_modello(self):
        call = """let went; go = x => { went = x; }; for (const f of heard) if (String(f).includes('d.into')) f({target: {closest: () => ({dataset: {into: 'strata|storico/a|b'}})}}); [shownLevel, went.engine, went.id].join()"""
        self.assertEqual(self.draw(call, []), "2,strata,storico/a|b")

    def test_senza_risposte_resta_la_tabella(self):
        html = self.draw("shownLevel = 2; mapPanel(M)", [row(1, "m-9b-q4", "off", 100)])
        self.assertNotIn('class="field', html)
        self.assertEqual(html.count('class="speed"'), 3)
        self.assertIn("non misurate", html)

    def test_un_modello_senza_prove_torna_a_tutti_i_modelli(self):
        html = self.draw("shownLevel = 3; mapPanel(M)", [row(1, "altro-9b-q8", "off", 50, 12)])
        self.assertRegex(html, r'data-level="1"[^>]*aria-pressed="true"')
        self.assertEqual(html.count('class="dot '), 1)

    def test_il_motore_si_filtra_solo_nel_primo_livello(self):
        rows = [row(1, "m-9b-q4", "off", 100, 10), row(2, "altro-9b-q8", "off", 90, 11, engine="basalt")]
        self.assertEqual(self.draw("mapPanel(M)", rows).count('class="dot '), 2)
        html = self.draw("shownEngine = 'basalt'; mapPanel(M)", rows)
        self.assertEqual((html.count('class="dot '), html.count('data-only="')), (1, 3))
        deep = self.draw("shownEngine = 'basalt'; shownLevel = 2; mapPanel(M)", rows)
        self.assertEqual((deep.count('class="dot '), deep.count('data-only="')), (1, 0))
        self.assertNotIn('data-only="', self.draw("mapPanel(M)", rows[:1]))  # un motore solo: niente da scegliere

    def test_un_segno_apre_il_suo_modello(self):
        html = self.draw("mapPanel(M)", [row(1, "m-9b-q4", "off", 100, 10), row(2, "altro-9b-q8", "off", 90, 11)])
        self.assertIn('data-into="strata|m"', html)
        self.assertIn('data-into="strata|storico/altro-9b-q8"', html)
        self.assertNotIn('data-into="strata', self.draw("scoreCard(M)", [row(1, "m-9b-q4", "off", 100, 10)]))

    def test_il_punto_della_visione_si_vede_anche_nei_segni_vuoti(self):
        css = (Path(__file__).parent.parent / "web/style.css").read_text(encoding="utf-8")
        self.assertRegex(css, r"\.hollow \.mark circle \{ fill: var\(--ink\)")

    def test_una_riga_per_modello_continua_per_basalt_tratteggiata_per_strata(self):
        rows = [row(1, "m-9b-q4", "off", 100, 10), row(2, "m-9b-q4", "mtp", 180, 10), row(3, "m-9b-q4", "dflash2", 200, 10), row(4, "altro-9b-q8", "off", 90, 11, engine="basalt"), row(5, "altro-9b-q8", "on", 120, 11, engine="basalt"), row(6, "solo-9b-q8", "off", 50, 9)]
        lines = re.findall(r"<polyline[^>]*>", self.draw("mapPanel(M)", rows).split('class="field')[1])
        self.assertEqual(len(lines), 2)
        self.assertEqual(sorted("dasharray" in x for x in lines), [False, True])
        self.assertEqual(max(x.split('points="')[1].split('"')[0].count(",") for x in lines), 3)  # tre drafter, una riga sola

    def test_i_segni_sovrapposti_si_aprono_ma_restano_nella_loro_riga(self):
        rows = [row(n, "m-9b-q4", d, 200, 10) for n, d in enumerate(("off", "mtp", "dflash2"))]
        tops = [float(x) for x in re.findall(r'class="dot mine hollow"[^>]*top:([\d.]+)px', self.draw("mapPanel(M)", rows))]
        grid = {m[1]: float(m[0]) for m in re.findall(r'<em class="y" style="top:([\d.]+)px">(\d+)', self.draw("mapPanel(M)", rows))}
        self.assertEqual(len(set(tops)), 3)
        lane = grid["10"] - grid["11"]
        self.assertTrue(all(abs(t - grid["10"]) < lane / 2 for t in tops), (tops, grid))

    def test_il_cruscotto_ha_lo_stesso_grafico_in_piccolo(self):
        html = self.draw("scoreCard(M)", [row(1, "m-9b-q4", "off", 100, 10), row(2, "m-9b-q4", "mtp", 180, 10)])
        self.assertIn("Con e senza drafter: precisione e velocità", html)
        self.assertEqual((html.count('class="dot mine hollow"'), html.count('class="who')), (2, 0))
        self.assertNotIn('class="field', self.draw("scoreCard(M)", [row(1, "m-9b-q4", "off", 100)]))  # senza risposte non c'e' un punto da mettere

    def test_i_nomi_dei_file_non_entrano_come_html(self):
        bad = "m-9b-<img src=x onerror=1>\"'"
        self.assertNotIn("<img", self.draw("mapPanel(M) + scoreCard(M) + usedLine(M)", [row(1, bad, "mtp", 120, 11, name=bad, params={bad: bad})], bad, bad))


if __name__ == "__main__":
    unittest.main()
