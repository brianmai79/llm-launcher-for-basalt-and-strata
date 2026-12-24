"""I conti dei grafici del Banco prova stanno nella pagina: qui girano con Node, se c'e'."""
import json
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
        return self.js(f"(s => ({{ right: s.right, lo: s.lo, hi: s.hi, state: s.state, run: runOf(s, {fast})?.drafter, speed: runOf(s, {fast}) && average(runOf(s, {fast})), good: useful(s, runOf(s, {fast})) }}))(standings(R)[0])", rows)

    def test_risposte_medie_e_intervallo(self):
        got = self.one([row(1, "a", "mtp", 180, 8), row(2, "a", "mtp", 180, 7), row(3, "a", "mtp", 180, 6)])
        self.assertEqual((got["right"], got["lo"], got["hi"], got["state"], got["good"]), (7, 6, 8, "no", False))

    def test_veloce_ma_senza_risposte_misurate_non_e_da_usare(self):
        got = self.one([row(1, "a", "mtp", 300)])
        self.assertEqual((got["right"], got["state"], got["good"]), (None, "nd", False))

    def test_la_zona_giusta_vuole_risposte_e_velocita(self):
        self.assertTrue(self.one([row(1, "a", "mtp", 100, 10)])["good"])
        self.assertFalse(self.one([row(1, "a", "mtp", 99, 12)])["good"])
        self.assertFalse(self.one([row(1, "a", "mtp", 300, 9)])["good"])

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
const document = { documentElement: { lang: 'it' }, querySelector: () => ({ content: '' }), querySelectorAll: () => [], getElementById: el, addEventListener() {} };
const ctx = vm.createContext({ document, console, location: { hash: '' }, addEventListener() {}, setTimeout() {}, fetch: () => new Promise(() => {}) });
ctx.window = ctx;
for (const f of ['en', 'lingua', 'app', 'percorso', 'grafici', 'place', 'prova']) vm.runInContext(fs.readFileSync(`${web}/${f}.js`, 'utf8'), ctx);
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
            html = self.draw("mapPanel(M) + timePanel(M) + scoreCard(M) + usedLine(M)", rows)
            self.assertIn("Mai provato su questo PC", html)

    def test_un_testo_comune_rinominato_non_rompe_la_scheda(self):
        new = row(2, "m-9b-q4", "off", 120, 11, params={})
        new["common"] = {"Dialogo": new["common"]["Codice"]}
        self.assertIn("dialogo", self.draw("scoreCard(M) + timePanel(M) + mapPanel(M)", [row(1, "m-9b-q4", "off", 120, 11, params={}), new]))

    def test_la_barra_delle_risposte_ha_tre_colori(self):
        for right, want, word in ((12, "ok", "Affidabile"), (11, "ok", "Affidabile"), (10, "medio", "Qualche errore"), (8, "medio", "Qualche errore"), (7, "no", "Sbaglia troppo"), (0, "no", "Sbaglia troppo")):
            html = self.draw("scoreCard(M)", [row(1, "m-9b-q4", "mtp", 120, right)])
            self.assertIn(f'class="twelve {want}"', html)
            self.assertIn(word, html)
            self.assertEqual(html.count('<i class="yes">'), right)

    def test_senza_drafter_dice_cosa_manca(self):
        self.assertIn("Senza drafter, da misurare: Q4", self.draw("fastest = false; mapPanel(M)", [row(1, "m-9b-q4", "mtp", 120, 11)]))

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

    def test_i_nomi_dei_file_non_entrano_come_html(self):
        bad = "m-9b-<img src=x onerror=1>\"'"
        self.assertNotIn("<img", self.draw("mapPanel(M) + timePanel(M) + scoreCard(M) + usedLine(M)", [row(1, bad, "mtp", 120, 11, name=bad, params={bad: bad})], bad, bad))


if __name__ == "__main__":
    unittest.main()
