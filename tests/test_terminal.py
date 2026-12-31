"""Pi e Claude Code: rilevati da soli, configurati senza toccare le scelte dell'utente, aperti nel terminale."""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import harness
import launcher
import opencode
import runner
import terminal
from tests import test_launch

LIVE = {"slug": "m-9b-q4", "name": "M 9B Q4", "context": 131072, "modalities": ["text", "image", "video"], "efforts": ["none", "low", "high"], "effort": None}
yes = lambda *a: True


class Folder(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)


class Pi(Folder):
    def setUp(self):
        super().setUp()
        self.file = self.dir / "agent/models.json"

    def sync(self, engine="strata", key="", check=yes, **live):
        return terminal.sync_pi(engine, {**LIVE, **live}, self.file, key, "it", check)

    def provider(self, name="strata"):
        return opencode.parse(self.file.read_text(encoding="utf-8"))["providers"][name]

    def test_scrive_il_suo_fornitore_e_dice_come_aprirlo(self):
        lines, args = self.sync(key="chiave-1")
        p = self.provider()
        self.assertEqual((p["baseUrl"], p["api"], p["apiKey"], p["name"]), ("http://127.0.0.1:47831/v1", "openai-completions", "chiave-1", "Strata (locale)"))
        self.assertEqual(p["models"], [{"id": "m-9b-q4", "name": "M 9B Q4", "reasoning": True, "thinkingLevelMap": {"off": "none", "minimal": None, "low": "low", "medium": None, "high": "high", "xhigh": None, "max": None},
                                        "input": ["text", "image"], "contextWindow": 131072, "maxTokens": 32000}])
        self.assertEqual((lines, args), (["Pi allineato."], ["--provider", "strata", "--model", "m-9b-q4"]))
        self.assertEqual(self.sync(key="chiave-1")[0], ["Pi era già allineato."])
        self.assertNotIn("chiave-1", json.dumps(args))

    def test_il_livello_scelto_nel_launcher(self):
        self.assertEqual(self.sync(effort="off")[1][-2:], ["--thinking", "off"])
        self.assertEqual(self.sync(effort="low")[1][-2:], ["--thinking", "low"])
        self.assertNotIn("--thinking", self.sync(efforts=[])[1])
        self.assertFalse(self.provider()["models"][0]["reasoning"])

    def test_il_resto_del_file_resta_com_era(self):
        self.file.parent.mkdir()
        before = '{\n  // i miei\n  "providers": {\n    "ollama": {"baseUrl": "http://x", "apiKey": "segreta"}\n  }\n}\n'
        self.file.write_text(before, encoding="utf-8")
        self.sync()
        self.sync("basalt")
        after = self.file.read_text(encoding="utf-8")
        self.assertIn("// i miei", after)
        self.assertIn('"ollama": {"baseUrl": "http://x", "apiKey": "segreta"}', after)
        self.assertEqual(set(opencode.parse(after)["providers"]), {"ollama", "strata", "basalt"})
        self.assertEqual(self.file.with_name("models.json.backup-engine-launcher").read_text(encoding="utf-8"), before)  # quella di prima del launcher
        self.assertEqual([p.name for p in self.file.parent.iterdir() if "settings" in p.name], [])

    def test_ripristino(self):
        self.assertFalse(terminal.restore_pi(self.file, {"strata"}))
        self.file.parent.mkdir()
        before = '{\n  // i miei\n  "providers": {\n    "ollama": {"baseUrl": "http://x"}\n  }\n}\n'
        self.file.write_text(before, encoding="utf-8", newline="\n")
        self.sync()
        self.assertTrue(terminal.restore_pi(self.file, {"strata"}))
        self.assertEqual(self.file.read_text(encoding="utf-8"), before)
        self.assertFalse(terminal.restore_pi(self.file, {"strata"}))

    def test_un_fornitore_con_lo_stesso_nome_scritto_dall_utente_finisce_nella_copia(self):
        self.file.parent.mkdir()
        before = '{"providers": {"strata": {"baseUrl": "http://altro", "apiKey": "mia"}}}'
        self.file.write_text(before, encoding="utf-8")
        self.sync()
        self.sync(context=65536)
        self.assertEqual(self.file.with_name("models.json.backup-engine-launcher").read_text(encoding="utf-8"), before)

    def test_un_file_rotto_o_dati_strani_non_scrivono_niente(self):
        for bad in ({"slug": 'x" & calc'}, {"context": 0}):
            with self.assertRaises(ValueError):
                self.sync(**bad)
        with self.assertRaises(ValueError):
            self.sync(key="!calc")  # per Pi un ! all'inizio e' un comando da eseguire
        self.assertFalse(self.file.exists())
        self.file.parent.mkdir()
        self.file.write_text("{ rotto", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "non lo tocco"):
            self.sync()
        self.assertEqual(self.file.read_text(encoding="utf-8"), "{ rotto")

    def test_se_pi_non_vede_il_modello_lo_dice(self):
        with self.assertRaisesRegex(ValueError, "^Pi non vede il modello"):
            self.sync(check=lambda *a: False)

    def test_l_elenco_di_pi(self):
        out = lambda text, code=0: mock.patch.object(terminal.subprocess, "Popen", return_value=mock.Mock(returncode=code, communicate=lambda timeout=None: (text, None)))
        with mock.patch.object(terminal, "program", lambda t: "pi.cmd"):
            with out("provider  model  context\nstrata    m-9b-q4  131.1K\n"):
                self.assertTrue(terminal.listed("strata", "m-9b-q4"))
                self.assertFalse(terminal.listed("strata", "m-9b"))
                self.assertFalse(terminal.listed("basalt", "m-9b-q4"))
            with out("", 1), self.assertRaisesRegex(ValueError, "Pi non risponde"):
                terminal.listed("strata", "m-9b-q4")

    def test_se_pi_si_blocca_si_chiude_con_i_suoi_figli(self):
        pi = self.dir / "pi.cmd"
        pi.write_text(f'@"{sys.executable}" -c "import time; time.sleep(15)"\n', encoding="utf-8")
        begin = time.monotonic()
        with mock.patch.object(terminal, "program", lambda t: str(pi)), mock.patch.object(terminal, "SECONDS", 1), self.assertRaisesRegex(ValueError, "Pi non risponde"):
            terminal.listed("strata", "m-9b-q4")
        self.assertLess(time.monotonic() - begin, 10)

    def test_contesto_piccolo(self):
        self.assertIn("Attenzione", self.sync(context=8192)[0][0])

    def test_cosa_mostra_la_pagina(self):
        self.assertEqual(terminal.read("pi", self.file, "strata"), {"model": None, "provider": None, "context": None, "url": None, "key": False})
        self.file.parent.mkdir()
        self.file.write_text('{\n  "providers": {\n    "mio": {"apiKey": "abc", "baseUrl": "https://u:p@casa.it/v1?k=1"}\n  }\n}\n', encoding="utf-8")
        self.sync(key="chiave-1")
        self.assertEqual(terminal.read("pi", self.file, "strata"), {"model": "m-9b-q4", "provider": "strata", "context": 131072, "url": "http://127.0.0.1:47831/v1", "key": True})
        self.assertIsNone(terminal.read("pi", self.file, "basalt")["model"])
        lines = terminal.view("pi", self.file)
        text = "\n".join(x["text"] for x in lines)
        for secret in ("chiave-1", "abc", "u:p", "k=1"):
            self.assertNotIn(secret, text)
        for seen in ('"id": "m-9b-q4"', '"contextWindow": 131072', '"maxTokens": 32000'):
            self.assertIn(seen, text)
        self.assertTrue(next(x for x in lines if "m-9b-q4" in x["text"])["own"])
        self.assertFalse(next(x for x in lines if '"mio"' in x["text"])["own"])


class Claude(Folder):
    def setUp(self):
        super().setUp()
        self.file = self.dir / "claude-code.json"

    def sync(self, engine="basalt", key="", **live):
        lines, args = terminal.sync_claude(engine, {**LIVE, **live}, self.file, key)
        return lines, args, json.loads(self.file.read_text(encoding="utf-8"))["env"]

    def test_un_file_del_launcher_che_vince_sulle_impostazioni_dell_utente(self):
        lines, args, env = self.sync(key="chiave-1")
        self.assertEqual((lines, args), (["Claude Code allineato."], ["--settings", str(self.file)]))
        self.assertEqual((env["ANTHROPIC_BASE_URL"], env["ANTHROPIC_AUTH_TOKEN"], env["ANTHROPIC_API_KEY"]), ("http://127.0.0.1:8080", "chiave-1", ""))
        self.assertEqual({env[k] for k in env if k.endswith("_MODEL")}, {"m-9b-q4"})
        self.assertGreaterEqual(sum(k.endswith("_MODEL") for k in env), 6)
        self.assertEqual((env["CLAUDE_CODE_MAX_CONTEXT_TOKENS"], env["CLAUDE_CODE_MAX_OUTPUT_TOKENS"]), ("131072", "32000"))
        self.assertEqual({env[f"CLAUDE_CODE_USE_{x}"] for x in ("BEDROCK", "VERTEX", "FOUNDRY")}, {"0"})
        self.assertTrue(all(isinstance(v, str) for v in env.values()))
        self.assertEqual(self.sync(key="chiave-1")[0], ["Claude Code era già allineato."])

    def test_senza_chiave_serve_comunque_un_testo(self):
        self.assertTrue(self.sync()[2]["ANTHROPIC_AUTH_TOKEN"])  # vuoto chiederebbe l'accesso ad Anthropic

    def test_il_livello_scelto_nel_launcher(self):
        self.assertNotIn("CLAUDE_CODE_EFFORT_LEVEL", self.sync()[2])
        self.assertEqual(self.sync(effort="low")[2]["CLAUDE_CODE_EFFORT_LEVEL"], "low")
        off = self.sync(effort="off")[2]
        self.assertEqual((off["CLAUDE_CODE_EFFORT_LEVEL"], off["MAX_THINKING_TOKENS"]), ("auto", "0"))

    def test_contesto_piccolo_e_dati_strani(self):
        self.assertIn("Attenzione", self.sync(context=32768)[0][0])
        with self.assertRaises(ValueError):
            self.sync(slug="a\nb")

    def test_cosa_mostra_la_pagina(self):
        self.assertEqual(terminal.view("claude", self.file), [])
        self.sync("strata", key="chiave-1")
        self.assertEqual(terminal.read("claude", self.file, None), {"model": "m-9b-q4", "provider": "strata", "context": 131072, "url": "http://127.0.0.1:47831", "key": True})
        lines = terminal.view("claude", self.file)
        self.assertNotIn("chiave-1", str(lines))
        self.assertIn('"ANTHROPIC_MODEL": "m-9b-q4"', str(lines))
        self.assertTrue(all(x["own"] for x in lines))
        self.file.write_text("{ rotto", encoding="utf-8")
        self.assertIsNone(terminal.read("claude", self.file, None)["model"])


class Trovati(Folder):
    """I quattro harness si riconoscono da soli, anche se installati a launcher aperto."""

    def put(self, name, text=""):
        p = self.dir / name
        p.parent.mkdir(exist_ok=True, parents=True)
        p.write_text(text, encoding="utf-8")
        return str(p)

    def test_i_file_del_launcher_non_sono_programmi(self):
        here = Path(launcher.__file__).parent
        with mock.patch.dict(os.environ, {"PATHEXT": ".EXE;.CMD;.PY", "PATH": f".;{here}"}), mock.patch.object(runner, "registry_path", lambda: []):
            os.environ.pop("NoDefaultCurrentDirectoryInExePath", None)
            old = os.getcwd()
            self.addCleanup(os.chdir, old)
            os.chdir(here)
            self.assertEqual([runner.which(n) for n in ("codex", "opencode")], [None, None])

    def test_il_path_scritto_dopo_l_avvio(self):
        codex = self.put("dopo/codex.cmd")
        with mock.patch.dict(os.environ, {"PATH": ""}), mock.patch.object(runner, "registry_path", lambda: [str(self.dir / "dopo")]):
            self.assertEqual(runner.which("codex"), codex)
            self.assertTrue(harness.installed("terminal"))
        self.assertIsInstance(runner.registry_path(), list)

    def test_pi_e_claude(self):
        with mock.patch.dict(os.environ, {"PATH": str(self.dir)}), mock.patch.object(runner, "registry_path", lambda: []), mock.patch.object(terminal.Path, "home", lambda: self.dir):
            self.assertEqual((harness.installed("pi"), harness.installed("claude")), (False, False))
            self.put("pi.cmd", "echo un altro programma")
            self.assertFalse(harness.installed("pi"))
            pi = self.put("pi.cmd", "node node_modules\\@earendil-works\\pi-coding-agent\\cli.js")
            claude = self.put(".local/bin/claude.exe")  # il suo installer non sempre aggiorna il PATH
            self.assertEqual((harness.installed("pi"), harness.installed("claude")), (True, True))
            with mock.patch.object(harness.subprocess, "Popen") as run, mock.patch.object(runner, "born", lambda pid: 7):
                run.return_value.pid = 42
                self.assertEqual(harness.open("pi", ["--model", "m"]), {"pid": 42, "born": 7})
                harness.open("claude", ["--settings", "C:\\con spazi\\x.json"])
            self.assertEqual([c.args[0] for c in run.call_args_list], [f'cmd.exe /s /k ""{pi}" --model m"', f'cmd.exe /s /k ""{claude}" --settings "C:\\con spazi\\x.json""'])

    def test_un_percorso_con_caratteri_di_cmd(self):
        self.assertEqual(terminal.line(["--settings", "C:\\R&D\\x.json", "--model", "a/b:c+d-1.5"]), '--settings "C:\\R&D\\x.json" --model a/b:c+d-1.5')

    def test_il_programma_riceve_il_path_di_adesso(self):
        with mock.patch.dict(os.environ, {"PATH": "C:\\prima"}), mock.patch.object(runner, "registry_path", lambda: ["C:\\prima", "C:\\node"]), \
                mock.patch.object(harness, "_command", lambda n: "pi.cmd"), mock.patch.object(harness.subprocess, "Popen") as run, mock.patch.object(runner, "born", lambda pid: 7):
            harness.open("pi")
        self.assertEqual(run.call_args.kwargs["env"]["PATH"], "C:\\prima;C:\\node")

    def test_la_finestra_aperta_dal_launcher(self):
        at = lambda s: (s + 11644473600) * 10**7
        rows = [(10, 1, "cmd.exe"), (11, 10, "conhost.exe")]
        with mock.patch.object(runner, "_processes", lambda: rows), mock.patch.object(runner, "born", lambda pid: at(50) if pid == 10 else None):
            w = {"pid": 10, "born": at(50)}
            self.assertIsNone(harness.since(None))
            self.assertIsNone(harness.since(w))  # il programma e' finito, resta solo la finestra
            rows.append((12, 10, "node.exe"))
            self.assertEqual(harness.since(w), 50)
            self.assertIsNone(harness.since({"pid": 10, "born": at(49)}))  # il numero e' di un altro programma


class Catena(test_launch.Launch):
    """Avvia con Pi e con Claude Code: motore, modello, file, finestra."""
    for _n in [n for n in dir(test_launch.Launch) if n.startswith("test")]:
        locals()[_n] = None
    del _n

    def cli(self, seen=True):
        app = self.app()
        self.opened, self.since = [], None
        app.pi, app.sync_pi = self.dir / "pi/models.json", lambda *a: terminal.sync_pi(*a, check=lambda *w: seen)

        def open_(name, args=()):
            self.opened.append((name, list(args)))
            self.since = time.time() + 1
            return {"pid": 1, "born": 1}
        app.harness = mock.Mock(NAMES=harness.NAMES, installed=lambda name: True, open=open_)
        app.window_since = lambda w: self.since if w else None
        return app

    def go(self, app, h):
        self.assertEqual(app.start_engine({"engine": "basalt", "id": "a", "harness": h}), {"started": True})
        return self.wait(app)

    def test_pi(self):
        app = self.cli()
        s = self.go(app, "pi")
        self.assertIsNone(s["error"])
        self.assertRegex(s["text"], r"Pi allineato\..* Pi è aperto\.$")
        self.assertEqual(self.opened, [("pi", ["--provider", "basalt", "--model", "finto"])])
        got = app.live({})["pi"]
        self.assertEqual((got["model"], got["provider"], got["app"], got["terminal"], got["path"]), ("finto", "basalt", "pronta", "pronta", str(self.dir / "pi/models.json")))
        self.assertIn("--provider basalt --model finto", got["command"])
        self.assertFalse(app.codex.exists())
        self.assertEqual(self.go(app, "pi")["error"], None)
        self.assertEqual(len(self.opened), 1)  # e' gia' aperto con questo modello

    def test_claude_code(self):
        app = self.cli()
        self.assertRegex(self.go(app, "claude")["text"], r"Claude Code allineato\..* Claude Code è aperto\.$")
        file = app.data / "claude-code.json"
        self.assertEqual(self.opened, [("claude", ["--settings", str(file)])])
        self.assertEqual(app.live({})["claude"]["provider"], "basalt")
        self.assertIn("ANTHROPIC_MODEL", str(app.config({"harness": "claude"})["lines"]))
        self.assertEqual(app.config({"harness": "claude"})["path"], str(file))

    def test_una_finestra_con_il_modello_di_prima_si_riapre(self):
        app = self.cli()
        self.go(app, "claude")
        self.since = time.time() - 60
        self.assertEqual(app.live({})["claude"]["terminal"], "vecchia")
        self.go(app, "claude")
        self.assertEqual(len(self.opened), 2)

    def test_un_file_cambiato_vale_anche_se_poi_pi_non_risponde(self):
        app = self.cli()
        self.go(app, "pi")
        self.since = time.time()
        time.sleep(0.05)
        file = opencode.parse(app.pi.read_text(encoding="utf-8"))
        file["providers"]["basalt"]["models"][0]["contextWindow"] = 5  # come se il contesto fosse cambiato
        app.pi.write_text(json.dumps(file), encoding="utf-8")
        good, app.sync_pi = app.sync_pi, lambda *a: terminal.sync_pi(*a, check=lambda *w: False)
        self.go(app, "pi")
        app.sync_pi = good
        self.assertEqual(app.live({})["pi"]["terminal"], "vecchia")
        self.go(app, "pi")
        self.assertEqual(len(self.opened), 2)

    def test_resta_dopo_aver_riaperto_il_launcher(self):
        app = self.cli()
        self.go(app, "pi")
        again = self.app()
        again.pi = app.pi
        self.assertEqual((again.live({})["pi"]["model"], again.live({})["pi"]["command"]), ("finto", app.live({})["pi"]["command"]))

    def test_non_si_apre_se_pi_non_vede_il_modello(self):
        app = self.cli(seen=False)
        self.assertIn("Pi non vede il modello", self.go(app, "pi")["text"])
        self.assertEqual(self.opened, [])
        self.assertIn("non vede il modello", app.live({})["pi"]["errors"]["basalt"])


if __name__ == "__main__":
    unittest.main()
