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
vm.runInContext(cut('const VERDICT', 'const PARTS') + `const ENGINES = { basalt: 'Basalt', strata: 'Strata' }; let S = ${state}, sel = { engine: 'basalt', id: '' };` + cut('const rank', 'const current') + fs.readFileSync(`${web}/seguiti.js`, 'utf8'), ctx);
console.log(JSON.stringify(vm.runInContext(call, ctx)));
"""


def model(engine, repo, version, v="ok", gib=10, **more):
    return {"engine": engine, "id": f"{repo}/{version}", "repo": repo, "group": repo, "author": repo.split("/")[0], "name": repo.split("/")[1], "version": version, "gib": gib, "path": None, "fit": {"v": v}, **more}


def state(models, **more):
    return {"engines": {k: {"models": [m for m in models if m["engine"] == k]} for k in ("basalt", "strata")}, "authors": ["jesdga", "strata-engine", "ukisai"], "hidden": [], "bases": {},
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

    def test_i_file_della_pagina_non_si_pestano_i_nomi(self):
        web = Path(__file__).parent.parent / "web"  # nel browser i file condividono i nomi: uno dichiarato due volte ferma il secondo file
        page = "\n".join((web / n).read_text(encoding="utf-8") for n in re.findall(r'<script src="(.+?)">', (web / "index.html").read_text(encoding="utf-8")))
        r = subprocess.run([NODE, "--check", "-"], input=page, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_profili_seguiti(self):
        ms = [model("basalt", "ukisai/A", "A-1"), model("strata", "ukisai/B", "B-1"), model("strata", "ukisai/B", "B-2"), model("basalt", "piaciuto/M", "M-1"), model("basalt", "lasciato/L", "L-1", path="x")]
        s = state(ms, hidden=[{"repo": "ukisai/C", "author": "ukisai", "base": "", "kind": "MLX"}], settings={"follow": ["UkisAI", "nuovo", "terzo/solo"], "mute": ["lasciato"]})
        got = {p["name"]: [p["runs"], p["total"], p["from"]] for p in self.js("profiles().map(({name, runs, total, from}) => ({name, runs: runs.length, total, from}))", s)}
        self.assertEqual(got, {"ukisai": [2, 3, "aggiunto qui"], "nuovo": [0, 0, "aggiunto qui"], "terzo": [0, 0, "solo alcuni repository"], "piaciuto": [1, 1, "solo alcuni repository"],
                               "jesdga": [0, 0, "catalogo di Basalt"], "strata-engine": [0, 0, "catalogo di Strata"]})
        self.assertEqual(list(got)[-2:], ["jesdga", "strata-engine"])


if __name__ == "__main__":
    unittest.main()
