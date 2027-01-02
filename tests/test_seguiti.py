"""Il riquadro dei repository e gli elenchi che ne dipendono: i conti stanno nella pagina e qui girano con Node, se c'e'."""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

NODE = shutil.which("node")
RUN = """
const vm = require('vm'), fs = require('fs'), [web, state, call] = process.argv.slice(1);
const app = fs.readFileSync(`${web}/app.js`, 'utf8'), cut = (a, b) => app.slice(app.indexOf(a), app.indexOf(b)); // di app.js solo l'ordine dei gruppi
const ctx = vm.createContext({ LOCALE: 'it-IT', document: { addEventListener() {} } });
vm.runInContext(cut('const VERDICT', 'const PARTS') + `const ENGINES = { basalt: 'Basalt', strata: 'Strata' }; let S = ${state}, sel = { engine: S._engine, id: '' };` + cut('const rank', 'const current') + fs.readFileSync(`${web}/seguiti.js`, 'utf8') + fs.readFileSync(`${web}/catalogo.js`, 'utf8').replace("'use strict';", ''), ctx);
console.log(JSON.stringify(vm.runInContext(call, ctx)));
"""


def model(engine, repo, version, v="ok", gib=10, **more):
    return {"engine": engine, "id": f"{repo}/{version}", "repo": repo, "group": repo, "author": repo.split("/")[0], "name": repo.split("/")[1], "version": version, "gib": gib, "path": None, "fit": {"v": v}, **more}


def state(models, engine="basalt", **more):
    return {"_engine": engine, "engines": {k: {"models": [m for m in models if m["engine"] == k]} for k in ("basalt", "strata")}, "authors": ["jesdga", "strata-engine", "ukisai"], "hidden": [], "bases": {},
            "settings": {"follow": [], "mute": [], "chosen": []} | more.pop("settings", {}), **more}


@unittest.skipUnless(NODE, "Node non c'e'")
class SeguitiTest(unittest.TestCase):
    def js(self, call, s):
        r = subprocess.run([NODE, "-e", RUN, str(Path(__file__).parent.parent / "web"), json.dumps(s), call], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_della_versione_resta_quello_che_il_repository_non_dice(self):
        for repo, version, short in (("u/Swift-Qwen4-35B-A3B-Basalt", "Swift-Qwen4-35B-A3B-NVFP4", "NVFP4"), ("u/Swift-1.5-Qwen3.8-Flash-Next-GGUF", "Swift-Qwen3.8-Flash-Next-GSQ-RCO-IQ3_S", "GSQ-RCO-IQ3_S"),
                                     ("s/Qwen4-35B-A3B-Strata", "Qwen4-35B-A3B-Compact-v3", "Compact-v3"), ("y/Q-Pi", "Q-Pi", "Q-Pi")):
            self.assertEqual(self.js("shortName(S.engines.basalt.models[0])", state([model("basalt", repo, version)])), short)

    def test_il_modello_di_partenza_da_il_nome(self):
        s = state([], bases={"u/Swift-Inkling-2-GGUF": "thinkingmachines/Inkling-2-Mini"})
        self.assertEqual(self.js("[familyName('u/Swift-Inkling-2-GGUF'), familyName('u/Mio-Modello-GGUF'), familyName('u/B', 'p/Bonsai-2-27B-gguf')]", s), ["Inkling 2 Mini", "Mio Modello", "Bonsai 2 27B"])

    def test_ogni_modello_sta_in_uno_scaffale_solo(self):
        ms = [model("basalt", "u/A", "A-1", path="x"), model("basalt", "u/A", "A-2"), model("strata", "u/B", "B-1"), model("strata", "u/B", "B-2"), model("strata", "u/C", "C-1"), model("basalt", "u/A", "A-3")]
        got = self.js("(({mine, chosen, rest}) => [mine.map(m => m.id), chosen.map(m => m.id), rest.map(g => g.best.id)])(shelves())",
                      state(ms, settings={"chosen": ["u/B/B-2", "u/A/A-1", "tolta/x/y"]}))
        self.assertEqual(got, [["u/A/A-1"], ["u/B/B-2"], ["u/C/C-1"]])  # una scelta gia' sul PC sta solo tra quelle sul PC

    def test_senza_ancora_un_profilo_il_riquadro_si_apre_lo_stesso(self):
        s = state([], authors=[], hidden=None)
        html = self.js("(live = null, $ = () => box, editing = () => false, put = (el, h) => { el.html = h; }, esc = String, box = {}, sel.view = 'cruscotto', followOpen = true, followPanel(), box.html)", s)
        self.assertIn('id="follow-form"', html)
        self.assertIn("Ancora nessun elenco", html)

    def test_una_versione_nuova_si_vede_anche_se_in_elenco_ce_ne_un_altra(self):
        ms = [model("basalt", "u/A", "A-1", path="x"), model("basalt", "u/A", "A-2", is_new=True), model("basalt", "u/B", "B-1", path="x")]
        got = self.js("(doubtful = () => false, S.engines.basalt.models.map(m => marks(m).includes('Nuovo')))", state(ms))
        self.assertEqual(got, [True, True, False])
        self.assertIn("Nuovo", self.js("(RING = {}, esc = String, icon = () => '', num = String, repoRow(byRepo(S.engines.basalt.models)[0]))", state(ms)))
        html = self.js("(RING = {}, esc = String, icon = () => '', num = String, unfolded.add('u/A'), repoRow(byRepo(S.engines.basalt.models)[0]))", state(ms))
        names = self.js("S.engines.basalt.models.slice(0, 2).map(m => shortName(m))", state(ms))
        self.assertEqual([re.search(rf"<b>{re.escape(n)} ", html) is not None for n in names], [True, True])

    def test_i_file_della_pagina_non_si_pestano_i_nomi(self):
        web = Path(__file__).parent.parent / "web"  # nel browser i file condividono i nomi: uno dichiarato due volte ferma il secondo file
        page = "\n".join((web / n).read_text(encoding="utf-8") for n in re.findall(r'<script src="(.+?)">', (web / "index.html").read_text(encoding="utf-8")))
        r = subprocess.run([NODE, "--check", "-"], input=page, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_uno_stile_che_toglie_dal_suo_posto_vale_in_un_file_solo(self):
        web = Path(__file__).parent.parent / "web"  # .who del grafico spostava anche i nomi dei repository e dei dischi
        loose = set(re.findall(r"(?:^|\} )\.([\w-]+) \{ position: (?:absolute|fixed)", (web / "style.css").read_text(encoding="utf-8"), re.M))
        used = {c: [p.name for p in web.glob("*.js") if re.search(rf'class="(?:[^"]* )?{re.escape(c)}[ "]', p.read_text(encoding="utf-8"))] for c in loose}
        self.assertEqual({c: n for c, n in used.items() if len(n) > 1}, {})

    def test_profili_seguiti(self):
        ms = [model("basalt", "ukisai/A", "A-1"), model("strata", "ukisai/B", "B-1"), model("strata", "ukisai/B", "B-2"), model("basalt", "piaciuto/M", "M-1"), model("basalt", "lasciato/L", "L-1", path="x")]
        s = state(ms, hidden=[{"repo": "ukisai/C", "author": "ukisai", "base": "", "kind": "MLX"}], settings={"follow": ["UkisAI", "nuovo", "terzo/solo"], "mute": ["lasciato"]})
        got = {p["name"]: [p["runs"], p["total"], p["from"]] for p in self.js("profiles().map(({name, runs, total, from}) => ({name, runs: runs.length, total, from}))", s)}
        self.assertEqual(got, {"ukisai": [2, 3, "aggiunto qui"], "nuovo": [0, 0, "aggiunto qui"], "terzo": [0, 0, "solo alcuni repository"], "piaciuto": [1, 1, "solo alcuni repository"],
                               "jesdga": [0, 0, "catalogo di Basalt"], "strata-engine": [0, 0, "catalogo di Strata"]})
        self.assertEqual(list(got)[-2:], ["jesdga", "strata-engine"])

    PAGE = "$ = () => box, box = {}, editing = () => false, put = (el, h) => { el.html = h; }, esc = String, num = String, icon = v => `[${v}]`, day = String, shortDay = String, RING = {}, GET = { strata: 'x' }, current = () => null, sel.view = 'cruscotto', live = null"

    def catalogue(self, models=None, then="0", **support):
        ms = models if models is not None else [strata("ISTA/Q-GGUF", "GSQ-RCO-IQ3_S"), strata("ISTA/Q-GGUF", "GSQ-RCO-CHiPS-Q9", "lento"), strata("ukisai/Swift-GGUF", "IQ2_XS", family="swift"), strata("ISTA/M-GGUF", "Compact", family="nuova-7b", title="Nuova-7B"),
                                                   model("strata", "y/Mio", "mio", path="x", family="qwen4-35b-a3b", unofficial=True)]
        s = state(ms, engine="strata", support={"version": "0.2.42", "at": "ora", "installed": True, "error": None, "waiting": False, "newer": None, "tag": "v0.2.42", "left": {}, "news": [], **support}, settings={"mute": ["jesdga"]})
        return self.js(f"({self.PAGE}, {then}, catalogPanel(), box.html)", s)

    def test_il_catalogo_di_strata_e_diviso_per_famiglia(self):
        html = self.catalogue(then="catOpen = true")
        self.assertEqual(re.findall(r'data-family="(.+?)"', html), ["Qwen4 35B A3B", "Nuova 7B", "Qwen3.8 Flash Next"])
        self.assertIn("Tutti gli autori · 4<", html)  # il tuo file si vede ma non e' nel catalogo
        self.assertIn("Solo quelli che segui · 1<", html)
        self.assertIn("4 versioni, 3 entrano", html)
        self.assertEqual(re.findall(r"<b>([^<]+?) ?</b><span class=\"small muted\">", html), ["Mio", "GSQ-RCO IQ3_S", "GSQ-RCO CHiPS Q9"])  # prima chi segui, e chi ha un file gia' sul PC
        self.assertIn("tuo file", html)

    def test_il_catalogo_segue_il_motore_scelto(self):
        ms = [strata("ISTA/Q-GGUF", "GSQ-RCO-IQ3_S"), model("basalt", "jesdga/Mistral-5-Nano-Basalt", "Mistral-5-Nano-Preview-MXFP4", "lento", model_id="Mistral-5-Nano", path="x"),
              model("basalt", "jesdga/Qwen4-35B-A3B-Basalt", "Qwen4-35B-A3B-MXFP8", "no", model_id="Qwen4-35B-A3B", needs_update=True), model("basalt", "ukisai/Swift-Qwen4-35B-A3B-Basalt", "Swift-Qwen4-35B-A3B-NVFP4", model_id="Qwen4-35B-A3B"),
              {**model("basalt", "nessun file/GLM-5.3-Flash", None, "no", model_id="GLM-5.3-Flash"), "author": "nessun file", "repo": None, "gib": None, "fit": {"v": "no", "why": "Nessun file pubblicato."}}]
        s = state(ms, support=None)  # l'elenco di Strata qui non c'entra: quello di Basalt lo dice la versione installata
        s["engines"]["basalt"]["version"] = "0.12.0"
        shown = lambda then: self.js(f"({self.PAGE}, {then}, catalogPanel(), box.hidden ? '' : box.html)", s)
        shut = shown("catOpen = false")
        self.assertIn("<h2>Modelli di Basalt</h2>", shut)
        self.assertIn("Basalt 0.12.0: 3 versioni, 1 entra", shut)
        html = shown("catOpen = true")
        self.assertEqual(re.findall(r'data-family="(.+?)"', html), ["Qwen4 35B A3B", "Mistral 5 Nano", "GLM 5.3 Flash"])
        self.assertNotIn("ISTA", html)
        self.assertNotIn("Strata", html)
        self.assertEqual(re.findall(r"<b>([^<]+?) ?</b><span class=\"small muted\">", html), ["MXFP8", "NVFP4"])
        self.assertIn("serve l'aggiornamento", html)
        self.assertIn("Nessun file pubblicato.", shown("catOpen = true, catFamily = 'GLM 5.3 Flash'"))
        self.assertIn("3 versioni", shown("catOpen = true, catWho = 'ISTA'"))  # un autore scelto per l'altro motore non svuota questo elenco
        self.assertEqual(shown("sel.engine = 'strata'"), "")

    def test_i_filtri_del_catalogo(self):
        self.assertIn("1 versione, 1 entra", self.catalogue(then="catOpen = true, catWho = 'mine'"))
        self.assertIn("3 versioni, 2 entrano", self.catalogue(then="catOpen = true, catWho = 'ISTA'"))
        self.assertIn("3 versioni, 3 entrano", self.catalogue(then="catOpen = true, catFit = true"))
        self.assertIn("Nessuna versione con questi filtri", self.catalogue([strata("ISTA/Q-GGUF", "GSQ-RCO-IQ3_S", "no")], then="catOpen = true, catFit = true"))

    def test_senza_strata_il_riquadro_dice_cosa_fare(self):
        none = {"version": None, "at": None, "installed": False}
        self.assertIn('data-act="catalogue"', self.catalogue([], **none))
        self.assertIn('value="58"', self.catalogue([], then="live = { job: { running: true, name: 'Catalogo di Strata', text: 't', pct: 58 } }", **none))
        self.assertIn("serve Strata", self.catalogue(then="catOpen = true", installed=False))
        self.assertIn("Scarica l'elenco nuovo", self.catalogue(then="catOpen = true", installed=False, newer="v0.2.43"))
        self.assertIn("ed è uscita la 0.2.43", self.catalogue(then="catOpen = true, S.engines.strata.update = {}", newer="v0.2.43"))
        self.assertIn("guasto", self.catalogue([], version=None, error="guasto"))

    def test_le_novita_delle_release_di_strata(self):
        news = [{"tag": "v0.2.42", "date": "g", "add": ["ISTA/Q-GGUF/GSQ-RCO-IQ3_S"], "drop": ["z/Via-GGUF/Via-Q4"]}, {"tag": "v0.2.40", "date": "g", "add": ["ISTA/M-GGUF/Compact"], "drop": []}]
        html = self.catalogue(then="catOpen = true", news=news)
        self.assertIn('Qwen4 35B A3B, ISTA: <span translate="no">GSQ-RCO IQ3_S</span>', html)
        self.assertIn('Via, z: <span translate="no">Q4</span>', html)
        self.assertNotIn("0.2.40", html)
        self.assertIn("0.2.40", self.catalogue(then="catOpen = true, unfolded.add('news strata')", news=news))

    def test_il_catalogo_non_fa_seguire_nessuno(self):
        s = state([strata("ukisai/S-GGUF", "A"), strata("altri/S-GGUF", "A"), model("basalt", "ukisai/B", "B-1")])
        self.assertEqual(self.js("profiles().map(p => [p.name, p.strata.length, p.total])", s), [["ukisai", 1, 2], ["jesdga", 0, 0], ["strata-engine", 0, 0]])


def strata(repo, version, v="ok", family="qwen4-35b-a3b", title=None, **more):
    return model("strata", repo, version, v, family=family, title=title, pick={"family": family, "model": version}, **more)


if __name__ == "__main__":
    unittest.main()
