import json
import os
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock

import codex

CONFIG = """# le mie note
model_reasoning_effort = "high"
model = "vecchio" # scelto a mano
model_provider = "altro"

[model_providers.altro]
name = "Altro"
model = "non toccare"

[mcp_servers.x]
command = 'C:\\\\x.exe'
"""
REAL = codex.program()
LIVE = {"slug": "qwen4-35b-a3b", "name": "Qwen4 35B A3B", "context": 262144, "modalities": ["text", "image", "video"], "efforts": ["high", "none", "xhigh"]}


class SyncTest(unittest.TestCase):
    def setUp(self):
        self.program = mock.patch.object(codex, "program", lambda: None)  # il Codex del PC solo nel test che lo dice
        self.program.start()
        self.addCleanup(self.program.stop)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        self.config, self.catalog = self.home / "config.toml", self.home / "basalt-codex-models.json"
        self.config.write_text(CONFIG, encoding="utf-8", newline="\n")

    def toml(self):
        return tomllib.loads(self.config.read_text(encoding="utf-8"))

    def models(self, name="basalt"):
        return json.loads((self.home / f"{name}-codex-models.json").read_text(encoding="utf-8"))["models"]

    def test_config_points_to_the_running_model(self):
        codex.sync("basalt", LIVE, self.home)
        t = self.toml()
        self.assertEqual({k: t[k] for k in ("model", "model_provider", "model_context_window", "model_auto_compact_token_limit", "model_catalog_json")},
                         {"model": "qwen4-35b-a3b", "model_provider": "basalt", "model_context_window": 262144, "model_auto_compact_token_limit": 222822,
                          "model_catalog_json": str(self.catalog)})
        self.assertEqual(t["model_providers"]["basalt"]["base_url"], "http://127.0.0.1:8080/v1")

    def test_labels_follow_the_language(self):
        for lang, title, effort, provider in (("it", "Motore locale", "Ragionamento approfondito", "(locale)"), ("en", "Local engine", "Deep reasoning", "(local)")):
            with self.subTest(lang), tempfile.TemporaryDirectory() as home:
                codex.sync("basalt", LIVE, home, lang=lang)
                model = json.loads((Path(home) / "basalt-codex-models.json").read_text(encoding="utf-8"))["models"][0]
                self.assertTrue(model["description"].startswith(title), model["description"])
                self.assertIn({"effort": "high", "description": effort}, model["supported_reasoning_levels"])
                self.assertIn(provider, tomllib.loads((Path(home) / "config.toml").read_text(encoding="utf-8"))["model_providers"]["basalt"]["name"])

    def test_my_label_changes_with_the_language_yours_stays(self):
        for old, want in (("Motore locale basalt - Qwen4 35B A3B", "Local engine basalt - Qwen4 35B A3B"), ("il mio modello", "il mio modello")):
            self.catalog.write_text(json.dumps({"models": [{"slug": LIVE["slug"], "description": old}]}), encoding="utf-8")
            codex.sync("basalt", LIVE, self.home, lang="en")
            self.assertEqual(self.models()[0]["description"], want)

    def test_the_rest_of_the_file_is_untouched(self):
        codex.sync("basalt", LIVE, self.home)
        text, t = self.config.read_text(encoding="utf-8"), self.toml()
        self.assertIn("# le mie note", text)
        self.assertIn(CONFIG[CONFIG.index("[model_providers.altro]"):], text)
        self.assertEqual((t["model_reasoning_effort"], t["model_providers"]["altro"]["model"]), ("high", "non toccare"))

    def test_backup_has_the_previous_file(self):
        codex.sync("basalt", LIVE, self.home)
        self.assertEqual((self.home / "config.toml.backup-engine-launcher").read_text(encoding="utf-8"), CONFIG)

    def test_backup_of_my_settings_survives_the_next_starts(self):
        codex.sync("basalt", LIVE, self.home)
        codex.sync("strata", {**LIVE, "slug": "altro"}, self.home)
        self.assertEqual((self.home / "config.toml.backup-engine-launcher").read_text(encoding="utf-8"), CONFIG)
        mine = CONFIG + "\n# rimesso a mano\n"
        self.config.write_bytes(mine.encode("utf-8"))
        codex.sync("basalt", LIVE, self.home)
        self.assertEqual((self.home / "config.toml.backup-engine-launcher").read_text(encoding="utf-8"), mine)

    def test_note_beside_a_changed_line_stays(self):
        self.config.write_text('model = "a#b" # il mio preferito\nmodel_context_window = 5# corto\n', encoding="utf-8")
        codex.sync("basalt", LIVE, self.home)
        text = self.config.read_text(encoding="utf-8")
        self.assertIn('model = "qwen4-35b-a3b" # il mio preferito\n', text)
        self.assertIn("model_context_window = 262144# corto\n", text)

    def test_already_aligned_writes_nothing(self):
        codex.sync("basalt", LIVE, self.home)
        backup, stamp = self.home / "config.toml.backup-engine-launcher", self.config.stat().st_mtime_ns
        backup.unlink()
        self.assertIn("già", codex.sync("basalt", LIVE, self.home)[-1])
        self.assertFalse(backup.exists())
        self.assertEqual(self.config.stat().st_mtime_ns, stamp)

    def test_catalog_with_one_model_is_a_list_and_has_no_video(self):
        codex.sync("basalt", LIVE, self.home)
        m, = self.models()
        self.assertEqual((m["slug"], m["input_modalities"], m["context_window"]), ("qwen4-35b-a3b", ["text", "image"], 262144))
        self.assertEqual([r["effort"] for r in m["supported_reasoning_levels"]], ["none", "high", "xhigh"])
        self.assertTrue(all(isinstance(r["description"], str) for r in m["supported_reasoning_levels"]))

    def test_a_new_model_has_every_field_codex_needs(self):
        codex.sync("basalt", LIVE, self.home)
        self.assertEqual({"shell_type", "base_instructions", "truncation_policy", "support_verbosity", "experimental_supported_tools"} - set(self.models()[0]), set())

    def test_an_entry_left_incomplete_is_repaired_and_the_rest_stays(self):
        self.catalog.write_text(json.dumps({"models": [{"slug": "altro", "shell_type": "disabled"}]}), encoding="utf-8")
        codex.sync("basalt", LIVE, self.home)
        other = self.models()[0]
        self.assertEqual((other["shell_type"], other["support_verbosity"]), ("disabled", False))
        self.assertNotIn("include_skills_usage_instructions", other)  # quelli facoltativi non si toccano nei modelli altrui

    def test_a_codex_entry_without_folder_does_not_hide_the_installed_one(self):
        good = self.home / "app/resources/codex.exe"
        good.parent.mkdir(parents=True)
        good.touch()
        self.program.stop()
        names = ["OpenAI.Codex_1", "OpenAI.Codex_2"]
        with mock.patch.multiple(codex.winreg, OpenKey=mock.MagicMock(side_effect=lambda k, n: mock.MagicMock(__enter__=lambda s: n)), QueryInfoKey=lambda k: (2, 0, 0),
                                 EnumKey=lambda k, i: names[i], QueryValueEx=mock.Mock(side_effect=[OSError("manca"), (str(self.home), 1)])):
            self.assertEqual(codex.program(), good)

    def test_a_catalog_codex_refuses_is_not_written(self):
        said = "Error: failed to parse model_catalog_json path `x` as JSON: missing field `nuovo` at line 1"
        with mock.patch.object(codex, "program", lambda: "codex.exe"), mock.patch.object(codex.subprocess, "run", return_value=mock.Mock(returncode=1, stderr=said)):
            with self.assertRaisesRegex(ValueError, "missing field `nuovo`"):
                codex.sync("basalt", LIVE, self.home)
        self.assertFalse(self.catalog.exists())
        self.assertEqual(self.config.read_text(encoding="utf-8"), CONFIG)

    def test_a_check_that_cannot_run_does_not_stop(self):
        for run in ({"side_effect": OSError("negato")}, {"return_value": mock.Mock(returncode=1, stderr="altro guasto")}):
            with mock.patch.object(codex, "program", lambda: "codex.exe"), mock.patch.object(codex.subprocess, "run", **run):
                codex.sync("basalt", LIVE, self.home)
            self.assertTrue(self.catalog.exists())

    @unittest.skipUnless(REAL, "Codex non è installato")
    def test_the_installed_codex_accepts_the_catalog(self):
        with mock.patch.object(codex, "program", lambda: REAL):
            codex.sync("basalt", LIVE, self.home)
            codex.sync("basalt", {**LIVE, "slug": "mistral-5-nano", "name": "Mistral 5 Nano", "efforts": ["low", "high", "max"]}, self.home)
            self.assertEqual(len(self.models()), 2)
            with self.assertRaisesRegex(ValueError, "slug"):
                codex._accepted(json.dumps({"models": [{}]}))

    def test_the_reasoning_you_chose_is_the_one_codex_sends(self):
        """Codex manda sempre un livello, e nel motore vince la richiesta: senza scriverlo qui la scelta del launcher non vale."""
        for chosen, efforts, want in (("off", ["none", "high"], "none"), ("on", ["none", "high"], "high"), ("max", ["low", "xhigh"], "xhigh"), ("xhigh", ["low", "max"], "max"), ("low", ["low", "high"], "low")):
            with self.subTest(chosen):
                codex.sync("strata", {**LIVE, "efforts": efforts, "effort": chosen}, self.home, "k")
                text = self.config.read_text(encoding="utf-8")
                self.assertEqual(tomllib.loads(text)["model_reasoning_effort"], want)
                self.assertEqual(json.loads((self.home / "strata-codex-models.json").read_text(encoding="utf-8"))["models"][0]["default_reasoning_level"], want)
                self.assertTrue(next(r for r in codex.view(self.config) if r["text"].startswith("model_reasoning_effort"))["own"])
        codex.sync("basalt", LIVE, self.home)
        self.assertFalse(next(r for r in codex.view(self.config) if r["text"].startswith("model_reasoning_effort"))["own"])

    def test_your_own_level_comes_back(self):
        level = lambda: tomllib.loads(self.config.read_text(encoding="utf-8")).get("model_reasoning_effort")
        for mine in ("medium", None):
            with self.subTest(mine):
                self.config.write_text(f'model_reasoning_effort = "{mine}"\n' if mine else 'a = 1\n', encoding="utf-8")
                for chosen in ("off", "on"):  # due avvii di fila: il primo valore resta quello da ricordare
                    codex.sync("strata", {**LIVE, "efforts": ["none", "high"], "effort": chosen}, self.home, "k")
                self.assertEqual(level(), "high")
                codex.sync("basalt", LIVE, self.home)
                self.assertEqual(level(), mine)
        codex.sync("strata", {**LIVE, "effort": "off"}, self.home, "k")
        self.config.write_text(self.config.read_text(encoding="utf-8").replace('effort = "none"', 'effort = "xhigh"'), encoding="utf-8")  # cambiato dentro Codex
        codex.sync("basalt", LIVE, self.home)
        self.assertEqual(level(), "xhigh")

    def test_restore_brings_your_settings_back(self):
        for engine in ("basalt", "strata"):  # due avvii di fila: contano le impostazioni di prima del primo
            codex.sync(engine, {**LIVE, "effort": "off"}, self.home, "k")
        self.assertTrue(codex.restore(self.home, {"strata"}))
        t = self.toml()
        self.assertEqual({k: v for k, v in t.items() if k != "model_providers"}, {k: v for k, v in tomllib.loads(CONFIG).items() if k != "model_providers"})
        self.assertIn('model = "vecchio" # scelto a mano\n', self.config.read_text(encoding="utf-8"))
        self.assertEqual(t["model_providers"]["altro"]["name"], "Altro")
        self.assertFalse(codex.restore(self.home, {"strata", "basalt"}))

    def test_restore_keeps_what_you_changed_meanwhile(self):
        codex.sync("basalt", LIVE, self.home)
        self.config.write_text(self.config.read_text(encoding="utf-8").replace("C:\\\\x.exe", "C:\\\\y.exe"), encoding="utf-8")
        codex.restore(self.home, {"basalt"})
        self.assertIn("y.exe", self.toml()["mcp_servers"]["x"]["command"])
        yours = self.config.read_bytes().replace(b'"altro"', b'"openai"', 1)
        codex.sync("basalt", LIVE, self.home)
        self.config.write_bytes(yours)  # un altro modello scelto dentro Codex
        self.assertFalse(codex.restore(self.home, {"basalt"}))
        self.assertEqual(self.config.read_bytes(), yours)

    def test_restore_without_a_copy_from_before_goes_back_to_the_codex_default(self):
        """La copia era gia' di un modello locale: tolte le righe, Codex usa il modello del suo account."""
        codex.sync("basalt", LIVE, self.home)
        (self.home / "config.toml.backup-engine-launcher").write_bytes(self.config.read_bytes())
        codex.restore(self.home, {"basalt"})
        self.assertEqual({k: v for k, v in self.toml().items() if not isinstance(v, dict)}, {"model_reasoning_effort": "high"})

    def test_an_account_chosen_by_hand_does_not_keep_the_local_catalog(self):
        local = {"model_catalog_json", "model_context_window", "model_auto_compact_token_limit"}
        for again in (False, True):  # subito, o dopo un altro avvio che rifa' la copia
            with self.subTest(again=again):
                codex.sync("basalt", LIVE, self.home)
                self.config.write_text(self.config.read_text(encoding="utf-8").replace('model_provider = "basalt"', 'model_provider = "openai"').replace('model = "qwen4-35b-a3b"', 'model = "gpt"'), encoding="utf-8")
                if again:
                    codex.sync("basalt", LIVE, self.home)
                self.assertTrue(codex.restore(self.home, {"basalt"}))
                t = self.toml()
                self.assertEqual((t["model"], t["model_provider"], local & t.keys()), ("gpt", "openai", set()))

    def test_restore_leaves_the_other_engine_and_missing_files_alone(self):
        self.assertFalse(codex.restore(self.home / "niente", {"basalt"}))
        codex.sync("basalt", LIVE, self.home)
        self.assertFalse(codex.restore(self.home, {"strata"}))
        self.assertEqual(self.toml()["model_provider"], "basalt")

    def test_the_catalog_default_is_a_level_the_model_has(self):
        read = lambda: json.loads((self.home / "strata-codex-models.json").read_text(encoding="utf-8"))["models"][0]["default_reasoning_level"]
        codex.sync("strata", {**LIVE, "effort": "off"}, self.home, "k")
        codex.sync("strata", {**LIVE, "efforts": ["low", "max"]}, self.home, "k")
        self.assertEqual(read(), "max")

    def test_a_level_the_model_does_not_have_is_left_alone(self):
        for more in ({}, {"effort": None}, {"effort": "low", "efforts": ["none", "high"]}):
            with self.subTest(more):
                before = tomllib.loads(self.config.read_text(encoding="utf-8")).get("model_reasoning_effort")
                codex.sync("basalt", {**LIVE, **more}, self.home)
                self.assertEqual(tomllib.loads(self.config.read_text(encoding="utf-8")).get("model_reasoning_effort"), before)

    def test_a_context_too_small_for_codex_is_told(self):
        self.assertIn("Attenzione", codex.sync("basalt", {**LIVE, "context": 8192}, self.home)[-1])
        self.assertIn("Attenzione", codex.sync("basalt", {**LIVE, "context": 8192}, self.home)[-1])  # anche se era già allineato
        self.assertIn("consigliato", codex.sync("basalt", {**LIVE, "context": 16384}, self.home)[-1])  # con le skill Codex arriva a 14.000
        self.assertNotIn("Attenzione", codex.sync("basalt", {**LIVE, "context": 32768}, self.home)[-1])

    def test_no_byte_order_mark(self):
        self.config.write_text(CONFIG, encoding="utf-8-sig")
        codex.sync("basalt", LIVE, self.home)
        for f in (self.config, self.catalog):
            self.assertNotEqual(f.read_bytes()[:3], b"\xef\xbb\xbf", f.name)

    def test_entry_found_by_name_takes_the_slug_of_the_engine(self):
        self.catalog.write_text(json.dumps({"models": {"slug": "vecchio-slug", "display_name": "Qwen4 35B A3B", "mio": 1}}), encoding="utf-8-sig")
        codex.sync("basalt", LIVE, self.home)
        m, = self.models()
        self.assertEqual((m["slug"], m["mio"]), ("qwen4-35b-a3b", 1))

    def test_other_models_of_the_catalog_stay_and_lose_video(self):
        other = {"slug": "mistral", "display_name": "Mistral", "input_modalities": ["text", "video"]}
        self.catalog.write_text(json.dumps({"models": [other]}), encoding="utf-8")
        codex.sync("basalt", LIVE, self.home)
        self.assertEqual([(m["slug"], m["input_modalities"]) for m in self.models()], [("mistral", ["text"]), ("qwen4-35b-a3b", ["text", "image"])])

    def test_similar_name_is_another_model(self):
        self.catalog.write_text(json.dumps({"models": [{"slug": "swift-qwen4-35b-a3b", "display_name": "Swift Qwen4 35B A3B"}]}), encoding="utf-8")
        codex.sync("basalt", LIVE, self.home)
        self.assertEqual([m["slug"] for m in self.models()], ["swift-qwen4-35b-a3b", "qwen4-35b-a3b"])

    def test_unreadable_files_are_left_alone(self):
        for file, text in ((self.config, "rotto = ["), (self.catalog, "{")):
            self.config.write_text(CONFIG, encoding="utf-8", newline="\n")
            file.write_text(text, encoding="utf-8")
            before = {p.name: p.read_bytes() for p in self.home.iterdir()}
            with self.assertRaises(ValueError):
                codex.sync("basalt", LIVE, self.home)
            self.assertEqual({p.name: p.read_bytes() for p in self.home.iterdir()}, before)

    def test_strange_name_cannot_write_other_settings(self):
        with self.assertRaises(ValueError):
            codex.sync("basalt", {**LIVE, "slug": 'x"\napproval_policy = "never'}, self.home)
        self.assertEqual(self.config.read_text(encoding="utf-8"), CONFIG)

    def test_multiline_value_that_looks_like_a_key_is_refused_not_broken(self):
        text = 'note = """\nmodel = "dentro un testo"\n"""\n'
        self.config.write_text(text, encoding="utf-8", newline="\n")
        with self.assertRaises(ValueError):
            codex.sync("basalt", LIVE, self.home)
        self.assertEqual(self.config.read_text(encoding="utf-8"), text)

    def test_unknown_context_changes_nothing(self):
        with self.assertRaises(ValueError):
            codex.sync("basalt", {**LIVE, "context": 0}, self.home)

    def test_first_time_without_files(self):
        self.config.unlink()
        codex.sync("strata", LIVE, self.home)
        self.assertEqual(self.toml()["model_providers"]["strata"]["base_url"], "http://127.0.0.1:47831/v1")
        self.assertEqual(self.toml()["model_providers"]["strata"]["env_key"], "STRATA_API_KEY")
        self.assertEqual((self.home / ".env").read_text(encoding="utf-8"), "STRATA_API_KEY=strata-local\n")
        self.assertEqual(len(self.models("strata")), 1)

    def strata(self, env=None, extra='env_key = "CHIAVE_DI_PROVA"\n'):
        self.assertNotIn("CHIAVE_DI_PROVA", os.environ)
        self.config.write_text(CONFIG + f'\n[model_providers.strata]\nname = "Strata"\nbase_url = "http://127.0.0.1:47831/v1"\n{extra}', encoding="utf-8")
        self.env = self.home / ".env"
        if env is not None:
            self.env.write_bytes(env.encode())

    def test_without_a_key_codex_still_finds_the_variable(self):
        # senza la variabile Codex si ferma; il motore senza chiave non guarda cosa contiene
        self.strata("ALTRA=1")
        codex.sync("strata", LIVE, self.home)
        self.assertEqual(self.env.read_bytes(), b"ALTRA=1\nCHIAVE_DI_PROVA=strata-local\n")

    def test_a_key_already_there_is_left_alone_when_none_is_needed(self):
        self.strata("CHIAVE_DI_PROVA=mia-chiave\r\nALTRA=1\r\n")
        done = codex.sync("strata", LIVE, self.home)
        self.assertEqual(self.env.read_bytes(), b"CHIAVE_DI_PROVA=mia-chiave\r\nALTRA=1\r\n")
        self.assertNotIn("Attenzione", " ".join(done))

    def test_the_key_of_the_engine_goes_to_codex_and_nothing_else_changes(self):
        self.strata('# note\r\nexport CHIAVE_DI_PROVA="vecchia"\r\nALTRA=1\r\n')
        done = codex.sync("strata", LIVE, self.home, "sk-strata-nuova")
        self.assertEqual(self.env.read_bytes(), b"# note\r\nexport CHIAVE_DI_PROVA=sk-strata-nuova\r\nALTRA=1\r\n")
        self.assertIn(b"vecchia", (self.home / ".env.backup-engine-launcher").read_bytes())
        self.assertNotIn("sk-strata", " ".join(done) + self.config.read_text(encoding="utf-8"))
        self.assertEqual(codex.sync("strata", LIVE, self.home, "sk-strata-nuova"), ["Codex era già allineato."])

    def test_a_key_codex_would_not_send_is_told(self):
        self.strata(extra="")
        self.assertIn("env_key", codex.sync("strata", LIVE, self.home, "sk-strata-nuova")[-1])


class View(unittest.TestCase):
    """Cio' che la pagina mostra di config.toml."""

    def show(self, text):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "config.toml").write_text(text, encoding="utf-8")
            return codex.view(Path(d) / "config.toml")

    def test_the_lines_of_the_launcher_are_marked(self):
        got = self.show('model_reasoning_effort = "high"\nmodel = "qwen"\nmodel_provider = "strata"\n\n[tools]\nmodel = "mio"\n[model_providers.strata]\nname = "Strata"\nenv_key = "STRATA_API_KEY"\n[model_providers.altro]\nname = "Altro"\n')
        self.assertEqual([(x["n"], x["text"]) for x in got if x["own"]], [(1, 'model_reasoning_effort = "high"'), (2, 'model = "qwen"'), (3, 'model_provider = "strata"'), (7, "[model_providers.strata]"), (8, 'name = "Strata"'), (9, 'env_key = "STRATA_API_KEY"')])
        self.assertEqual((len(got), got[0]["text"], got[5]["text"]), (11, 'model_reasoning_effort = "high"', 'model = "mio"'))

    def test_no_secret_reaches_the_page(self):
        text = '''tool_output_token_limit = 30000
# la mia api_key = SEGRETO1
notify = ["x", "--token", "SEGRETO2"]
altro = [
  "--api-key",
  "SEGRETO3",
]
dopo = "si vede"
strano = "sk-SEGRETO4"
istruzioni = """
la password e' SEGRETO5
"""
[mcp_servers.git]
command = "npx"
args = [
  "SEGRETO6",
]
env = { X = "SEGRETO7" }
[mcp_servers.git.env]
QUALCOSA = "SEGRETO8"
LUNGO = """
SEGRETO9
"""
[model_providers.strata]
base_url = "http://127.0.0.1:47831/v1"
experimental_bearer_token = "SEGRETO10"
requires_openai_auth = false
[model_providers.strata.http_headers]
X = 'SEGRETO11'
[shell_environment_policy]
set = { A = "SEGRETO12" }
[otel.exporter.otlp-http.headers]
"x-honeycomb-team" = "SEGRETO13"
[altro.query_params]
code = "SEGRETO14"
[fine] # SEGRETO24
# "x-honeycomb-team" = "SEGRETO15"
#NOME: SEGRETO16
# blocco:start
attivo = true # pin SEGRETO17
testo = "con # dentro" # SEGRETO18
avviso = "https://hooks.example.com/servizi/SEGRETO19?x=SEGRETO20"
locale = "http://io:SEGRETO22@127.0.0.1:1/a?chiave=SEGRETO23"
utente = "https://io:SEGRETO21@example.com:81/a"
visibile = "ecco"
'''
        got = self.show(text)
        shown = "\n".join(x["text"] for x in got)
        self.assertNotIn("SEGRETO", shown)
        for line in ("tool_output_token_limit = 30000", 'dopo = "si vede"', 'base_url = "http://127.0.0.1:47831/v1"', "requires_openai_auth = false", "[mcp_servers.git.env]", "# blocco:start", 'locale = "http://127.0.0.1:1/a?***"', "attivo = true # ***", 'testo = "con # dentro" # ***', 'avviso = "https://hooks.example.com/***"', 'utente = "https://example.com:81/***"', 'visibile = "ecco"'):
            self.assertIn(line, shown.splitlines())
        self.assertEqual(len(got), len(text.splitlines()))

    def test_with_another_provider_the_lines_are_the_users(self):
        self.assertFalse(any(x["own"] for x in self.show('model = "gpt-x"\nmodel_provider = "openai"\n[model_providers.strata]\nname = "Strata"\n')))

    def test_a_broken_file_is_shown_without_values(self):
        got = self.show('model = "a"\nrotto = [\n  "SEGRETO"\nx\n')
        self.assertNotIn("SEGRETO", str(got))
        self.assertEqual(len(got), 4)

    def test_a_missing_file_is_empty(self):
        self.assertEqual(codex.view(Path("non-esiste.toml")), [])


if __name__ == "__main__":
    unittest.main()
