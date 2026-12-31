import hashlib
import json
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import basalt
import harness
import launcher
import opencode
import runner
import strata

FIX = Path(__file__).parent / "fixtures"
FAKE = Path(__file__).parent / "fake_engine.py"
KNOWN = json.loads((FIX / "basalt-models.json").read_text(encoding="utf-8"))["models"]
DOCS = (FIX / "basalt-configuration.md").read_text(encoding="utf-8")
UKISAI = FIX / "strata-qwen4-35b-a3b-ukisai-gsq-rco-iq3_s.json"


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class BasaltCommand(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

    def entry(self, saved):
        m = {"id": "x", "model_id": "Qwen4-35B-A3B", "name": "Qwen4 35B A3B", "path": "D:/m/Qwen4.basalt"}
        plan = basalt.command(m, basalt.params(m, saved, docs=DOCS, known=KNOWN), self.dir)
        self.assertEqual(plan["argv"][1:], ["serve", "--config", str(self.dir / "basalt-run.json")])
        self.config = json.loads((self.dir / "basalt-run.json").read_text(encoding="utf-8"))
        return self.config["models"][0]

    def test_only_what_differs_from_the_default_is_written(self):
        e = self.entry({"max-context": "8192", "spec": "default", "vram-reserve-mib": "default", "max-running": "2"})
        self.assertEqual(e, {"model": "D:/m/Qwen4.basalt", "alias": "qwen4-35b-a3b", "gpu": "0", "kv": "int8", "vision": "dynamic", "max-running": 2})
        self.assertEqual(self.config["server"], {"host": "127.0.0.1", "port": 8080})

    def test_values_have_the_type_of_the_config(self):
        e = self.entry({"media-cache": "on", "max-context": "262144", "vision": "off"})
        self.assertIs(e["media-cache"], True)
        self.assertEqual(e["max-context"], 262144)
        self.assertNotIn("vision", e)


class StrataDrafter(unittest.TestCase):
    def test_the_choice_is_written_as_strata_reads_it(self):
        base = json.loads(UKISAI.read_text(encoding="utf-8-sig"))
        for before, value, after in (({}, "off", ("off", False, None)), ({}, "mtp", ("mtp", True, "on")), ({"mtp": False}, "dflash2", ("dflash2", None, None)),
                                     ({"mtp": False}, "auto", ("auto", None, None)), ({"mtp": False}, "off", (base["drafting"], False, base.get("qwen4_mtp_mode")))):
            with self.subTest(before=before, value=value), tempfile.TemporaryDirectory() as tmp:
                j = {**base, **before}
                path = Path(tmp) / "strata-x.json"
                path.write_text(json.dumps(j), encoding="utf-8")
                m = {"id": "x", "name": "x", "path": str(path), "profile": j, "ready": {"mtp": True, "dflash2": True}}
                strata.command(m, strata.params(m, {"drafting": value}), tmp)
                got = json.loads((Path(tmp) / "strata-run.json").read_text(encoding="utf-8"))
                self.assertEqual((got.get("drafting"), got.get("mtp"), got.get("qwen4_mtp_mode")), after)


class StrataCommand(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.original = self.dir / "strata-x.json"
        shutil.copy(UKISAI, self.original)

    def run_with(self, saved, profile=None):
        if profile:
            self.original.write_text(json.dumps(profile), encoding="utf-8")
        before = hashlib.sha256(self.original.read_bytes()).hexdigest()
        j = json.loads(self.original.read_text(encoding="utf-8-sig"))
        m = {"id": "x", "name": "x", "path": str(self.original), "profile": j}
        plan = strata.command(m, strata.params(m, saved), self.dir)
        copy = self.dir / "strata-run.json"
        self.assertEqual(plan["argv"][-5:], ["serve", "--profile", str(copy), "--port", "47831"])
        self.assertEqual(hashlib.sha256(self.original.read_bytes()).hexdigest(), before)
        return json.loads(copy.read_text(encoding="utf-8")), j, plan

    def test_untouched_profile_is_copied_as_it_is(self):
        got, j, _ = self.run_with({})
        self.assertEqual(got, j)

    def test_vision_off_removes_the_flag_and_the_section(self):
        got, _, _ = self.run_with({"vision": "off"})
        self.assertNotIn("--vision", got["args"])
        self.assertNotIn("vision", got)

    def test_values_are_changed_in_place(self):
        got, _, _ = self.run_with({"kv": "int8", "effort": "low"})
        self.assertEqual(got["args"][got["args"].index("--kv") + 1], "int8")
        self.assertEqual(got["effort"], "low")

    def test_the_default_of_something_i_set_removes_it(self):
        got, _, _ = self.run_with({"vram-reserve-mib": "default", "max-context": "default"})
        for flag in ("--vram-reserve-mib", "--max-context"):
            self.assertNotIn(flag, got["args"])
            self.assertNotIn(flag, got["user_args"])
        self.assertIn("--kv-resident", got["args"])
        self.assertFalse(got["ui_context_chosen"])

    def test_the_key_written_here_goes_to_the_engine_and_not_to_disk(self):
        j = json.loads(UKISAI.read_text(encoding="utf-8"))
        m = {"id": "x", "name": "x", "path": str(self.original), "profile": j}
        plan = strata.command(m, strata.params(m, {}), self.dir, "sk-segreto-qui")
        self.assertEqual(plan["env"]["STRATA_API_KEY"], "sk-segreto-qui")
        self.assertNotIn("segreto", json.dumps([plan["argv"], plan["lines"]]) + (self.dir / "strata-run.json").read_text(encoding="utf-8"))

    def saved(self, profile):
        """Un modello come lo dà list_models: la chiave sta solo nel file."""
        (self.dir / "chiave.json").write_text(json.dumps(profile), encoding="utf-8")
        return {"path": str(self.dir / "chiave.json"), "profile": {}}

    def test_where_the_key_comes_from(self):
        with mock.patch.dict("os.environ"):
            import os
            os.environ.pop("STRATA_API_KEY", None)
            self.assertEqual(strata.api_key(self.saved({})), ("", None))
            self.assertEqual(strata.api_key(self.saved({"api_key": "none"})), ("", None))
            self.assertEqual(strata.api_key(self.saved({"api_key": ["k1", "k2"]})), ("k1", "profilo"))
            self.assertEqual(strata.api_key(self.saved({"api_key": "k1, k2"}), "mia"), ("mia", "launcher"))
            os.environ["STRATA_API_KEY"] = "w"
            self.assertEqual(strata.api_key(self.saved({"api_key": "k1"})), ("w", "windows"))
            os.environ["STRATA_API_KEY"] = "none"  # per Strata vuol dire: senza chiave, qualunque cosa dica il profilo
            self.assertEqual(strata.api_key(self.saved({"api_key": "k1"})), ("", None))

    def test_no_secret_in_what_is_shown(self):
        p = json.loads(UKISAI.read_text(encoding="utf-8")) | {"api_key": "sk-segreto"}
        p["args"] = [*p["args"], "--api-key", "sk-segreto"]
        got, _, plan = self.run_with({}, p)
        self.assertEqual(got["api_key"], "sk-segreto")
        self.assertNotIn("segreto", json.dumps(plan["lines"]))


class Clean(unittest.TestCase):
    def test_keys_never_reach_the_page(self):
        for line in ("api_key=sk-segreto", "--api-key sk-segreto", '"token": "segreto"', "Authorization: Bearer segreto", "PASSWORD = segreto", "hf_token: segreto"):
            self.assertNotIn("segreto", runner.clean(line), line)
        self.assertEqual(runner.clean("read 1200 tokens: 35 tok/s"), "read 1200 tokens: 35 tok/s")


class Fake:

    def __init__(self, mode):
        self.PORT, self.mode = free_port(), mode

    def version(self):
        return "1.0"

    def list_models(self, hw, remote):
        fit = {"v": "?", "vram": None, "ram": None, "ssd": None, "table": None, "missing": None, "why": "", "source": "stima"}
        return [{"id": "a", "name": "Finto", "version": "finto", "path": "x", "local_bytes": 5, "fit": fit},
                {"id": "grande", "name": "Grande", "version": "g", "path": "x", "fit": {**fit, "v": "no", "why": "troppo grande"}},
                {"id": "lontano", "name": "Lontano", "version": "l", "path": None, "fit": fit}]

    def params(self, m, saved):
        return [{"key": "kv", "type": "list", "value": saved.get("kv", "int8"), "default": "fp16"}]

    def command(self, m, rows, folder):
        return {"argv": [sys.executable, str(FAKE), str(self.PORT), self.mode], "env": None, "lines": ["kv = int8"]}


class Keyed(Fake):
    """Come Strata: chiede la chiave se ne ha una, dal profilo o da quella scritta nel launcher."""
    profile = {}

    def api_key(self, m, own=""):
        profile = m.get("profile") or {}
        return (own, "launcher") if own else (profile.get("api_key", ""), "profilo" if profile.get("api_key") else None)

    def list_models(self, hw, remote):
        return [{**m, "profile": self.profile} for m in super().list_models(hw, remote)]

    def command(self, m, rows, folder, own_key=""):
        import os
        return {**super().command(m, rows, folder), "env": {**os.environ, "STRATA_API_KEY": own_key or m["profile"].get("api_key", "")}}


class Launch(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.used = [1.0, 9.0]
        self.synced = []

    def app(self, mode="ok", other=None):
        hw = lambda: {"gpu": "X", "driver": "1", "vram_gib": 15.9, "vram_used_gib": self.used[0], "ram_gib": 31.8, "ram_used_gib": self.used[1], "watt": 1, "disks": {}}
        self.engine = Fake(mode)
        app = launcher.App(data=self.dir / "data", engines={"basalt": self.engine, "strata": other or Fake("ok")}, read_hw=hw, scan=lambda *a: {"errors": []},
                           old_params=self.dir / "no", codex=self.dir / "codex/config.toml", sync=lambda *a: self.synced.append(a) or ["Codex allineato."], opencode=self.dir / "opencode")
        self.addCleanup(lambda: [runner.kill(p) for e in app.engines.values() if (p := runner.owner(e.PORT))])
        return app

    def test_the_engine_prepares_what_it_needs_before_the_command(self):
        app, seen = self.app(), []
        self.engine.pick = lambda *a: {}
        self.engine.prepare = lambda job, m, rows: seen.append((m["id"], isinstance(rows, list)))
        with mock.patch.object(self.engine, "command", side_effect=ValueError("fermo qui")):
            m = self.engine.list_models({}, {})[0]
            for go in (lambda: app._load(mock.Mock(cancelled=False), "basalt", m, []), lambda: app._measure(mock.Mock(cancelled=False), "basalt", m, {"drafter": "off", "lit": "off", "context": 8192, "vision": False, "short": True})):
                with self.assertRaisesRegex(ValueError, "fermo qui"):
                    go()
        self.assertEqual(seen, [(m["id"], True)] * 2)

    def wait(self, app, seconds=15):
        end = time.monotonic() + seconds
        while app.job.state()["running"]:
            self.assertLess(time.monotonic(), end, app.job.state())
            time.sleep(0.05)
        return app.job.state()

    def foreign(self, port):
        p = subprocess.Popen([sys.executable, str(FAKE), str(port), "ok"], stdout=subprocess.DEVNULL)
        self.addCleanup(p.wait)
        self.addCleanup(p.kill)
        while not launcher._listening(port):
            time.sleep(0.05)
        return p

    def test_loaded_means_health_says_so_and_memory_is_measured(self):
        app = self.app()
        self.assertEqual(app.start_engine({"engine": "basalt", "id": "a"}), {"started": True})
        while not launcher._listening(self.engine.PORT):
            time.sleep(0.02)
        self.assertTrue(app.job.state()["running"])  # la porta aperta non basta
        self.assertEqual(app.live({})["on"]["basalt"], {"mine": True, "slug": None, "context": None, "id": "a", "values": {"kv": "int8"}})
        self.used = [13.5, 16.0]
        s = self.wait(app)
        self.assertIsNone(s["error"])
        self.assertIn("kv = int8", s["log"])
        self.assertNotIn("segreto", json.dumps(s))
        fit = app.state({})["engines"]["basalt"]["models"][0]["fit"]
        self.assertEqual((fit["vram"], fit["ram"], fit["source"], fit["ssd"]), (12.5, 7.0, "misurato", None))
        self.assertEqual(app.live({})["on"]["basalt"], {"mine": True, "slug": "finto", "context": 1000, "id": "a", "values": {"kv": "int8"}})
        self.assertEqual(self.synced[0][0], "basalt")
        # altri parametri, altra memoria: la misura vale solo per com'era avviato
        app.save({"engine": "basalt", "id": "a", "values": {"kv": "nvfp4"}})
        self.assertEqual(app.state({})["engines"]["basalt"]["models"][0]["fit"]["source"], "stima")

    def test_key_of_the_strata_profile_is_used_everywhere(self):
        strata_like = Keyed("ok")
        strata_like.profile = {"api_key": "sk-del-profilo"}
        app = self.app(other=strata_like)
        self.assertEqual(app.state({})["engines"]["strata"]["models"][0]["key"], "profilo")
        self.assertNotIn("sk-del-profilo", json.dumps(app.state({})))
        app.start_engine({"engine": "strata", "id": "a"})
        self.assertIsNone(self.wait(app)["error"])
        self.assertEqual(self.synced[0][3], "sk-del-profilo")
        self.assertEqual(app.live({})["on"]["strata"]["slug"], "finto")

    def test_codex_gets_the_reasoning_the_engine_was_started_with(self):
        app = self.app()
        for values, want in (({"effort": "off"}, "off"), ({"reasoning-effort": "low"}, "low"), ({"reasoning-effort": launcher.basalt.BY_MODEL}, None), ({}, None), (None, None)):
            with mock.patch.object(app, "_mine", return_value=values if values is None else {"id": "a", "values": values}), mock.patch.object(app, "_live_model", return_value={"slug": "x", "efforts": ["none"]}):
                app.using["basalt"] = ""
                app._align("basalt", "X", mock.Mock())
            self.assertEqual(self.synced[-1][1]["effort"], want)

    def test_a_level_the_engine_does_not_declare_still_reaches_the_harness(self):
        """Strata non elenca i livelli: senza questo la scelta fatta nel launcher si perdeva."""
        app = self.app()
        app.using["basalt"] = ""
        for chosen, declared, want in (("low", [], ["none", "high", "low"]), ("high", [], ["none", "high"]), ("off", [], ["none", "high"]), ("on", [], ["none", "high"]), (None, [], []), ("low", ["high"], ["high"])):
            with mock.patch.object(app, "_mine", return_value={"id": "a", "values": {"effort": chosen}}), mock.patch.object(app, "_live_model", return_value={"slug": "x", "efforts": declared}):
                app._align("basalt", "X", mock.Mock())
            self.assertEqual(self.synced[-1][1]["efforts"], want)

    def test_key_written_in_the_page(self):
        app = self.app(other=Keyed("ok"))
        for bad in ("corta", "con spazio dentro", "a\nb=cccccccc"):
            with self.assertRaises(ValueError):
                app.set_key({"engine": "strata", "value": bad})
        with self.assertRaises(ValueError):
            app.set_key({"engine": "basalt", "value": "sk-abcdefgh"})
        app.set_key({"engine": "strata", "value": " sk-abcdefgh "})
        self.assertEqual(app.state({})["engines"]["strata"]["models"][0]["key"], "launcher")
        self.assertFalse(any(b"sk-abcdefgh" in f.read_bytes() for f in (self.dir / "data").iterdir()))  # salvata cifrata
        app.start_engine({"engine": "strata", "id": "a"})
        self.assertIsNone(self.wait(app)["error"])
        self.assertEqual(self.synced[0][3], "sk-abcdefgh")
        app.set_key({"engine": "strata", "value": ""})  # quello acceso vuole ancora la chiave con cui e' partito
        self.assertEqual(app.live({})["on"]["strata"]["slug"], "finto")
        again = launcher.App(data=self.dir / "data", engines=app.engines, read_hw=app.read_hw, old_params=self.dir / "no", codex=app.codex, opencode=self.dir / "opencode")
        self.assertIsNone(again.state({})["engines"]["strata"]["models"][0]["key"])

    def test_saved_key_is_read_back_and_a_broken_one_is_not_fatal(self):
        self.app(other=Keyed("ok")).set_key({"engine": "strata", "value": "sk-abcdefgh"})
        key = lambda: self.app(other=Keyed("ok")).state({})["engines"]["strata"]["models"][0]["key"]
        self.assertEqual(key(), "launcher")
        (self.dir / "data/chiave-strata.bin").write_bytes(b"di un altro pc")
        self.assertIsNone(key())

    def test_memory_is_measured_from_when_the_previous_engine_has_let_go(self):
        app, reads = self.app(), iter([(14.8, 28.5), (1.3, 24.0), (1.3, 19.0), (1.3, 15.9), (1.3, 15.8), (1.3, 15.8)])
        app.read_hw = lambda: dict(zip(("vram_used_gib", "ram_used_gib"), next(reads)))
        with mock.patch.object(launcher, "SETTLE", 0):
            self.assertEqual(app._settled()["ram_used_gib"], 15.8)

    def test_early_exit_shows_the_last_lines_of_the_engine(self):
        app = self.app("dies")
        app.start_engine({"engine": "basalt", "id": "a"})
        s = self.wait(app)
        self.assertIn("memoria finita", s["error"])
        self.assertIn("codice 3", s["error"])
        self.assertEqual(self.synced, [])

    def test_slow_start_is_told_and_can_be_stopped(self):
        app = self.app("slow")
        real, runner.SLOW_SECONDS = runner.SLOW_SECONDS, 0.5
        self.addCleanup(setattr, runner, "SLOW_SECONDS", real)
        self.assertEqual(real, 180)
        app.start_engine({"engine": "basalt", "id": "a"})
        time.sleep(3)
        s = app.job.state()
        self.assertTrue(s["running"])
        self.assertEqual(s["pct"], 40)
        self.assertIn("più di", s["text"])
        app.cancel({})
        self.assertEqual(self.wait(app)["error"], "annullato")
        self.assertIsNone(runner.owner(self.engine.PORT))

    def test_a_process_i_did_not_start_survives_without_confirmation(self):
        app = self.app()
        p = self.foreign(self.engine.PORT)
        for a in ({}, {"confirm": "123"}, {"confirm": True}):
            got = app.start_engine({"engine": "basalt", "id": "a", **a})
            self.assertIn(str(p.pid), got["confirm"])
            self.assertIn(str(p.pid), app.stop_engine({"engine": "basalt", **a})["confirm"])
        self.assertIsNone(p.poll())
        self.assertFalse(app.job.state()["running"])
        self.assertEqual(app.live({})["on"]["basalt"]["mine"], False)
        app.start_engine({"engine": "basalt", "id": "a", "confirm": got["key"]})
        self.assertIsNone(self.wait(app)["error"])
        self.assertIsNotNone(p.poll())
        self.assertTrue(app.live({})["on"]["basalt"]["mine"])

    def test_starting_one_engine_asks_before_closing_the_other(self):
        app = self.app()
        p = self.foreign(app.engines["strata"].PORT)
        self.assertIn("confirm", app.start_engine({"engine": "basalt", "id": "a"}))
        self.assertIsNone(p.poll())

    def test_card_already_full_of_something_else(self):
        self.used = [6.0, 9.0]
        got = self.app().start_engine({"engine": "basalt", "id": "a"})
        self.assertIn("6,0 GiB", got["confirm"])

    def test_my_engine_stops_without_questions_even_after_reopening(self):
        app = self.app()
        app.start_engine({"engine": "basalt", "id": "a"})
        self.wait(app)
        again = launcher.App(data=self.dir / "data", engines=app.engines, read_hw=app.read_hw, scan=app.scan, old_params=self.dir / "no", codex=app.codex, opencode=self.dir / "opencode")
        self.assertTrue(again.live({})["on"]["basalt"]["mine"])
        self.assertEqual(again.stop_engine({"engine": "basalt"}), {"stopped": True})
        self.assertIsNone(runner.owner(self.engine.PORT))
        self.assertIsNone(again.live({})["on"]["basalt"])

    def test_closing_the_window_stops_my_engine_and_restores_codex(self):
        app = self.app()
        app.sync = lambda *a: launcher.codex_sync.sync(*a)
        app.codex_open = lambda: (time.time(), None)
        app.codex.parent.mkdir()
        app.codex.write_text('model = "mio"\n', encoding="utf-8")
        other = self.foreign(app.engines["strata"].PORT)
        with mock.patch.object(launcher.codex_sync, "program", lambda: None):
            for end in (app.shut, lambda: app.stop_engine({"engine": "basalt"})):
                app.start_engine({"engine": "basalt", "id": "a", "confirm": str(other.pid)})
                if app.job.state()["running"]:
                    self.wait(app)
                if other.poll() is not None:
                    other = self.foreign(app.engines["strata"].PORT)
                self.assertIn('model_provider = "basalt"', app.codex.read_text(encoding="utf-8"))
                said = end()
                self.assertIsNone(runner.owner(self.engine.PORT))
                self.assertEqual({k: v for k, v in launcher.tomllib.loads(app.codex.read_text(encoding="utf-8")).items() if k != "model_providers"}, {"model": "mio"})
                self.assertIsNone(other.poll())  # non l'ha avviato il launcher
        self.assertIn("riaprilo", said["text"])

    def test_an_unreadable_file_is_told_and_the_engine_stops_anyway(self):
        app = self.app()
        app.start_engine({"engine": "basalt", "id": "a"})
        self.wait(app)
        app.codex.parent.mkdir(exist_ok=True)
        app.codex.write_text("rotto = = 1", encoding="utf-8")
        self.assertIn("config.toml", app.stop_engine({"engine": "basalt"})["text"])
        self.assertIsNone(runner.owner(self.engine.PORT))

    def test_a_file_written_but_not_seen_by_the_harness_is_restored_too(self):
        app = self.app()
        app.pi = self.dir / "pi/models.json"
        app.using["basalt"] = ""
        app.opencode_sync = lambda *a: launcher.opencode_sync.sync(*a, check=lambda *w: False)
        app.sync_pi = lambda *a: launcher.terminal.sync_pi(*a, check=lambda *w: False)
        live = {"slug": "m", "context": 99999, "modalities": ["text"], "efforts": []}
        with mock.patch.object(app, "_live_model", return_value=live):
            for h in ("opencode", "pi"):
                self.assertFalse(app._align("basalt", "M", mock.Mock(), h)[0])
        file = launcher.opencode_sync.target(app.opencode)
        yours = launcher.opencode_sync.parse(file.read_text(encoding="utf-8"))
        yours["providers"]["strata"] = {"name": "scritto a mano"}
        file.write_text(json.dumps(yours), encoding="utf-8")
        app.restore({"basalt", "strata"})
        left = launcher.opencode_sync.parse(file.read_text(encoding="utf-8"))
        self.assertEqual((left.get("model"), left["providers"]), (None, {"strata": {"name": "scritto a mano"}}))
        self.assertNotIn("basalt", app.pi.read_text(encoding="utf-8"))

    def test_files_never_written_from_here_are_not_restored(self):
        app = self.app()
        app.codex.parent.mkdir()
        app.codex.write_text('model_provider = "strata"\n', encoding="utf-8")
        app.restore({"strata", "basalt"})
        self.assertEqual(app.codex.read_text(encoding="utf-8"), 'model_provider = "strata"\n')

    def test_after_a_crash_the_next_opening_restores_only_what_points_to_a_stopped_engine(self):
        app = self.app()
        app.codex_at, seen = 1.0, []
        self.foreign(app.engines["strata"].PORT)
        with mock.patch.object(app, "restore", seen.append):
            app.recover()
        self.assertEqual(seen, [{"basalt"}])

    def test_a_recycled_process_number_is_not_mine(self):
        app = self.app()
        p = self.foreign(self.engine.PORT)
        launcher.write_json(self.dir / "data/running.json", {"basalt": {"pid": p.pid, "born": 1, "id": "a"}})
        self.assertFalse(app.live({})["on"]["basalt"]["mine"])

    def test_another_engine_on_the_port_is_not_mine_even_if_my_process_lives(self):
        app = self.app()
        mine = subprocess.Popen([sys.executable, "-c", "import time;time.sleep(30)"])
        self.addCleanup(mine.wait)
        self.addCleanup(mine.kill)
        launcher.write_json(self.dir / "data/running.json", {"basalt": {"pid": mine.pid, "born": runner.born(mine.pid), "id": "a"}})
        p = self.foreign(self.engine.PORT)
        self.assertIn(str(p.pid), app.stop_engine({"engine": "basalt"})["confirm"])
        self.assertIsNone(p.poll())

    def test_child_of_the_engine_counts_as_the_engine(self):
        parent = subprocess.Popen([sys.executable, "-c", "import subprocess,sys;p=subprocess.Popen([sys.executable,'-c','import time;time.sleep(30)']);print(p.pid,flush=True);p.wait()"],
                                  stdout=subprocess.PIPE, text=True)
        self.addCleanup(parent.stdout.close)
        self.addCleanup(parent.wait)
        child = int(parent.stdout.readline())
        self.addCleanup(runner.kill, parent.pid)
        self.assertTrue(runner.descends(child, parent.pid))
        self.assertTrue(runner.descends(parent.pid, parent.pid))
        self.assertFalse(runner.descends(parent.pid, child))

    def test_no_key_stays_in_the_log_file(self):
        app = self.app()
        app.start_engine({"engine": "basalt", "id": "a"})
        self.wait(app)
        text = (self.dir / "data/basalt.log").read_text(encoding="utf-8")
        self.assertIn("caricamento", text)
        self.assertNotIn("segreto", text)

    def test_memory_freed_by_others_is_not_a_measure(self):
        app = self.app()
        app.start_engine({"engine": "basalt", "id": "a"})
        self.used = [0.5, 8.0]
        self.assertIsNone(self.wait(app)["error"])
        self.assertIsNone(app.state({})["engines"]["basalt"]["models"][0]["fit"]["vram"])

    def test_refuses_what_cannot_run(self):
        app = self.app()
        app.found["basalt"]["models"].append({"id": "nuovo", "name": "Nuovo", "path": "x", "needs_update": True, "fit": {"v": "ok"}})
        for i, why in (("grande", "troppo grande"), ("lontano", "non è sul PC"), ("nuovo", "aggiorna")):
            with self.assertRaisesRegex(ValueError, why):
                app.start_engine({"engine": "basalt", "id": i})

    def test_codex_problem_does_not_hide_a_running_engine(self):
        app = self.app()

        def broken(*a):
            raise ValueError("config.toml illeggibile")
        app.sync = broken
        app.start_engine({"engine": "basalt", "id": "a"})
        s = self.wait(app)
        self.assertIsNone(s["error"])
        self.assertIn("config.toml illeggibile", s["text"])
        self.assertIn("config.toml illeggibile", app.live({})["codex"]["errors"]["basalt"])
        self.assertNotIn("strata", app.live({})["codex"]["errors"])  # l'errore di un motore non si attribuisce all'altro
        app.sync = lambda *a: ["Codex era già allineato. Attenzione: la chiave non parte."]
        app.align({"engine": "basalt"})
        self.assertIn("Attenzione", app.live({})["codex"]["errors"]["basalt"])
        app.sync = lambda *a: ["Codex era già allineato."]
        app.align({"engine": "basalt"})
        self.assertEqual(app.live({})["codex"]["errors"], {})

    def test_the_page_knows_what_codex_will_use_and_if_it_must_be_reopened(self):
        app = self.app()
        app.codex_open = lambda: (None, None)
        self.assertEqual(app.live({})["codex"], {"model": None, "provider": None, "context": None, "app": "chiusa", "terminal": "chiusa", "errors": {}, "path": str(app.codex), "at": None, "changed": None})
        app.codex.parent.mkdir()
        app.codex.write_text('model = "finto"\nmodel_provider = "basalt"\nmodel_context_window = 131072\n', encoding="utf-8")
        app.start_engine({"engine": "basalt", "id": "a"})
        self.wait(app)
        self.assertEqual(app.live({})["codex"], {"model": "finto", "provider": "basalt", "context": 131072, "app": "chiusa", "terminal": "chiusa", "errors": {}, "path": str(app.codex), "at": app.codex_at, "changed": app.codex.stat().st_mtime})
        now = time.time()
        for opened, word in ((now - 60, "vecchia"), (now + 60, "pronta")):
            app.codex_open = lambda: (opened, None)
            self.assertEqual([app.live({})["codex"][k] for k in ("app", "terminal")], [word, "chiusa"])
        app.codex_open = lambda: (now + 60, now - 60)  # l'app è a posto, nel terminale ne resta uno vecchio
        self.assertEqual([app.live({})["codex"][k] for k in ("app", "terminal")], ["pronta", "vecchia"])
        app.sync = lambda *a: ["Codex era già allineato."]  # niente di scritto: l'app aperta dopo l'ultima scrittura resta buona
        app.align({"engine": "basalt"})
        self.assertEqual(app.live({})["codex"]["app"], "pronta")
        self.assertEqual(self.app().codex_at, app.codex_at)  # vale anche dopo aver riaperto il launcher

    def test_a_date_that_cannot_be_saved_does_not_fail_the_start(self):
        app = self.app()
        (app.data / "codex.json").mkdir()  # al suo posto c'è una cartella: non si scrive
        app.start_engine({"engine": "basalt", "id": "a"})
        self.assertIsNone(self.wait(app)["error"])

    def test_open_with_no_written_date_is_not_called_ready(self):
        app = self.app()
        app.codex_open = lambda: (5.0, None)
        self.assertEqual(app.live({})["codex"]["app"], "aperta")

    def test_the_page_reads_the_file_of_codex_and_opens_it(self):
        app, opened = self.app(), []
        app.open_file = opened.append
        with self.assertRaisesRegex(ValueError, "non esiste ancora"):
            app.edit({})
        self.assertEqual(app.config({}), {"path": str(app.codex), "lines": []})
        app.codex.parent.mkdir()
        app.codex.write_text('model = "finto"\nmodel_provider = "basalt"\n', encoding="utf-8")
        self.assertEqual(app.config({})["lines"], [{"n": 1, "text": 'model = "finto"', "own": True}, {"n": 2, "text": 'model_provider = "basalt"', "own": True}])
        app.edit({"path": "C:/Windows/altro.txt"})  # il percorso lo decide il launcher, non la pagina
        self.assertEqual(opened, [app.codex])

    def test_the_codex_of_the_app_is_told_from_the_one_in_the_terminal(self):
        rows = [(1, 0, "ChatGPT.exe"), (2, 1, "ChatGPT.exe"), (3, 2, "codex.exe"), (4, 0, "powershell.exe"), (5, 4, "codex.exe"), (6, 5, "codex.exe"), (7, 99, "Codex.exe")]
        ages = {3: 50, 5: 40, 6: 45, 7: 30}
        with mock.patch.object(runner, "_processes", lambda: rows), mock.patch.object(runner, "born", lambda pid: (ages[pid] + 11644473600) * 10**7):
            self.assertEqual(runner.opened("codex.exe", "chatgpt.exe"), (50, 30))
        self.assertEqual(runner.opened("non-esiste.exe", "chatgpt.exe"), (None, None))
        self.assertLess(abs(time.time() - runner.opened(Path(sys.executable).name.upper(), "nessuno")[1]), 7 * 86400)

    # ---------- la catena: motore, modello, config.toml, harness ----------

    def chain(self, app_at=None):
        """Un launcher con un Codex finto: self.did racconta cosa gli è stato chiesto."""
        app, self.did, self.codex_at = self.app(), [], app_at
        app.codex.parent.mkdir(exist_ok=True)

        def sync(n, live, *a):
            self.did.append(("allinea", app.job.state()["step"]))
            text = f'model = "{live["slug"]}"\nmodel_provider = "{n}"\n'
            if app.codex.is_file() and app.codex.read_text(encoding="utf-8") == text:
                return ["Codex era già allineato."]
            app.codex.write_text(text, encoding="utf-8")
            return ["Codex allineato: riaprilo per usare il modello."]

        def open_(name):
            self.did.append(("apre " + name, app.job.state()["step"]))
            self.codex_at = time.time() + 1

        def close():
            self.did.append(("chiude", app.job.state()["step"]))
            self.codex_at = None
        app.sync, app.codex_open = sync, lambda: (self.codex_at, None)
        app.harness = mock.Mock(NAMES=harness.NAMES, installed=lambda name: name == "codex", open=open_, close=close)
        return app

    GO = {"engine": "basalt", "id": "a", "harness": "codex"}

    def test_start_runs_the_whole_chain_and_opens_the_harness(self):
        app = self.chain()
        self.assertEqual(app.live({})["harness"], {"codex": True, "terminal": False, "opencode": False, "opencode_terminal": False, "pi": False, "claude": False})
        self.assertEqual(app.start_engine(self.GO), {"started": True})
        steps = set()
        while (s := app.job.state())["running"]:
            steps.add(s["step"])
            time.sleep(0.01)
        self.assertIsNone(s["error"])
        self.assertLessEqual({"engine", "model"}, steps)
        self.assertEqual(self.did, [("allinea", "config"), ("apre codex", "harness")])
        self.assertRegex(s["text"], r"secondi\. Codex allineato\. Codex Desktop è aperto\.$")
        self.assertEqual(app.live({})["codex"]["app"], "pronta")

    def test_what_is_already_done_is_not_done_again(self):
        app = self.chain()
        app.start_engine(self.GO)
        self.wait(app)
        pid, self.did[:] = runner.owner(self.engine.PORT), []
        self.assertEqual(app.start_engine(self.GO), {"started": True})
        self.assertIsNone(self.wait(app)["error"])
        self.assertEqual((runner.owner(self.engine.PORT), self.did), (pid, [("allinea", "config")]))
        self.codex_at = None  # chiusa a mano: il modello resta, si riapre solo lei
        app.start_engine(self.GO)
        self.wait(app)
        self.assertEqual((runner.owner(self.engine.PORT), self.did[-1]), (pid, ("apre codex", "harness")))

    def test_an_open_codex_is_restarted_only_after_a_yes(self):
        app = self.chain(app_at=time.time() - 60)
        got = app.start_engine(self.GO)
        self.assertIn("Codex Desktop è aperto", got["confirm"])
        self.assertIn("confirm", app.start_engine({**self.GO, "confirm": "sì"}))
        self.assertEqual((self.did, app.job.state()["running"]), ([], False))
        self.assertEqual(app.start_engine({**self.GO, "confirm": got["key"]}), {"started": True})
        self.assertIsNone(self.wait(app)["error"])
        self.assertEqual([d[0] for d in self.did], ["allinea", "chiude", "apre codex"])

    def test_one_question_tells_both_the_engine_and_codex(self):
        app = self.chain(app_at=time.time() - 60)
        p = self.foreign(app.engines["strata"].PORT)
        got = app.start_engine(self.GO)
        self.assertIn(str(p.pid), got["confirm"])
        self.assertIn("Codex Desktop è aperto", got["confirm"])
        self.assertIn("confirm", app.start_engine({**self.GO, "confirm": str(p.pid)}))
        self.assertIsNone(p.poll())

    def test_a_codex_opened_meanwhile_is_not_closed(self):
        app = self.chain()
        app.start_engine(self.GO)
        self.codex_at = time.time() - 60  # aperta mentre il modello si carica: nessuno ha detto sì alla chiusura
        s = self.wait(app)
        self.assertEqual([d[0] for d in self.did], ["allinea"])
        self.assertIn("chiudilo e riaprilo", s["text"])

    def test_codex_does_not_open_on_the_wrong_model(self):
        app = self.chain()

        def broken(*a):
            raise ValueError("Codex rifiuta il catalogo")
        app.sync = broken
        app.codex.write_text('model = "finto"\nmodel_provider = "basalt"\n', encoding="utf-8")  # scritto un'altra volta: stesso modello, ma l'allineamento di adesso è fallito
        app.start_engine(self.GO)
        s = self.wait(app)
        self.assertIsNone(s["error"])
        self.assertTrue(s["text"].endswith("Codex non è allineato: Codex rifiuta il catalogo"), s["text"])
        self.assertEqual(self.did, [])

    def test_a_warning_of_codex_does_not_stop_the_chain(self):
        app = self.chain()
        real = app.sync
        app.sync = lambda *a: [real(*a)[0] + " Attenzione: contesto piccolo."]
        app.start_engine(self.GO)
        self.wait(app)
        self.assertEqual(self.did[-1][0], "apre codex")

    def test_changed_parameters_load_the_model_again(self):
        app = self.chain()
        app.start_engine(self.GO)
        self.wait(app)
        pid = runner.owner(self.engine.PORT)
        app.save({"engine": "basalt", "id": "a", "values": {"kv": "fp16"}})
        got = app.start_engine(self.GO)
        self.assertIn(str(pid), got["confirm"])
        app.start_engine({**self.GO, "confirm": got["key"]})
        self.assertIsNone(self.wait(app)["error"])
        self.assertNotEqual(runner.owner(self.engine.PORT), pid)
        self.assertEqual(app.live({})["on"]["basalt"]["values"], {"kv": "fp16"})

    def test_without_a_harness_a_loaded_model_is_only_aligned(self):
        app = self.chain()
        app.start_engine(self.GO)
        self.wait(app)
        self.did[:] = []
        self.assertEqual(app.start_engine({**self.GO, "harness": None}), {"started": True})
        self.wait(app)
        self.assertEqual([d[0] for d in self.did], ["allinea"])

    def test_a_harness_that_does_not_open_is_told(self):
        app = self.chain()
        app.harness.open = lambda name: None
        with mock.patch.object(launcher, "OPEN_SECONDS", 0.2):
            app.start_engine(self.GO)
            s = self.wait(app)
        self.assertIn("non si è aperto", s["error"])
        self.assertEqual(app.live({})["on"]["basalt"]["slug"], "finto")  # il motore resta acceso

    def test_a_cancelled_start_does_not_touch_codex(self):
        app = self.chain()
        self.engine.mode = "slow"
        app.start_engine(self.GO)
        time.sleep(1)
        app.cancel({})
        self.assertEqual(self.wait(app)["error"], "annullato")
        self.assertEqual(self.did, [])

    def test_only_a_known_and_installed_harness(self):
        app = self.chain()
        for bad, why in (("terminal", "non è installato"), ("altro", "sconosciuto"), ("cmd.exe", "sconosciuto"), (["codex"], "sconosciuto"), ("", "sconosciuto")):
            with self.assertRaisesRegex(ValueError, why):
                app.start_engine({**self.GO, "harness": bad})
        self.assertFalse(app.job.state()["running"])

    # ---------- OpenCode: rilegge il file da solo, quindi non si chiude mai ----------

    OC = {"engine": "basalt", "id": "a", "harness": "opencode"}

    def opencode(self, seen=True, app_at=None):
        app = self.chain()
        app.harness.installed, self.oc_at, self.checks = lambda name: name != "terminal", app_at, []
        app.opencode_sync = lambda *a: opencode.sync(*a, check=lambda *w: self.checks.append(w) or seen)

        def open_(name):
            self.did.append(("apre " + name, app.job.state()["step"]))
            self.oc_at = time.time()
        app.harness.open, app.opencode_open = open_, lambda: (self.oc_at, None)
        return app

    def test_opencode_is_aligned_and_opened_and_codex_is_left_alone(self):
        app = self.opencode()
        self.assertEqual(app.start_engine(self.OC), {"started": True})
        s = self.wait(app)
        self.assertIsNone(s["error"])
        self.assertEqual((self.did, self.checks), ([("apre opencode", "harness")], [("basalt", "finto")]))
        self.assertRegex(s["text"], r"OpenCode allineato: usa una sessione nuova\..* OpenCode Desktop è aperto\.$")
        o = app.live({})["opencode"]
        self.assertEqual({k: o[k] for k in ("model", "provider", "app", "terminal", "errors", "local")}, {"model": "finto", "provider": "basalt", "app": "pronta", "terminal": "chiusa", "errors": o["errors"], "local": True})
        self.assertIn("Attenzione", o["errors"]["basalt"])  # il motore finto ha un contesto di 1000 token
        self.assertEqual((o["path"], o["url"], o["key"]), (str(self.dir / "opencode/opencode.jsonc"), "http://127.0.0.1:8080/v1", False))
        self.assertEqual(self.app().live({})["opencode"]["at"], o["at"])
        self.assertFalse(app.codex.exists())

    def test_an_open_opencode_is_never_closed_nor_asked_about(self):
        app = self.opencode(app_at=time.time() - 60)
        self.assertEqual(app.start_engine(self.OC), {"started": True})
        s = self.wait(app)
        self.assertEqual(self.did, [])
        self.assertIn("OpenCode allineato: usa una sessione nuova.", s["text"])

    def test_opencode_does_not_open_if_it_does_not_see_the_model(self):
        app = self.opencode(seen=False)
        app.start_engine(self.OC)
        s = self.wait(app)
        self.assertEqual((s["error"], self.did), (None, []))
        self.assertIn("OpenCode non vede il modello", s["text"])
        self.assertIn("non vede il modello", app.live({})["opencode"]["errors"]["basalt"])
        self.assertEqual(app.live({})["codex"]["errors"], {})

    def test_the_harness_chosen_in_the_page_decides_the_file(self):
        app, opened = self.opencode(), []
        app.open_file = opened.append
        app.start_engine({**self.GO, "harness": None})
        self.wait(app)
        self.assertIn("OpenCode allineato", app.align({"engine": "basalt", "harness": "opencode_terminal"})["text"])
        self.assertIn("Codex", app.align({"engine": "basalt"})["text"])
        self.assertEqual(app.config({"harness": "opencode"})["path"], str(self.dir / "opencode/opencode.jsonc"))
        self.assertIn('"model": "basalt/finto"', "".join(x["text"] for x in app.config({"harness": "opencode"})["lines"]))
        app.edit({"harness": "opencode"})
        self.assertEqual(opened, [self.dir / "opencode/opencode.jsonc"])

    def test_the_choice_and_the_local_box_are_remembered(self):
        app = self.opencode()
        app.start_engine(self.OC)
        self.wait(app)
        file = self.dir / "opencode/opencode.jsonc"
        self.assertIn("policies", opencode.parse(file.read_text(encoding="utf-8")))
        app.pick({"harness": "opencode", "local": False})
        self.assertEqual(opencode.parse(file.read_text(encoding="utf-8"))["policies"], [])
        again = self.app()
        self.assertEqual((again.settings["harness"], again.live({})["opencode"]["local"]), ("opencode", False))
        app.align({"engine": "basalt", "harness": "opencode"})
        self.assertEqual(opencode.parse(file.read_text(encoding="utf-8"))["policies"], [])
        for bad in ({"harness": "cmd.exe"}, {"harness": ["codex"]}, {"local": "no"}):
            with self.assertRaises(ValueError):
                app.pick(bad)
        app.pick({"local": True})
        file.write_text("{ rotto", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "non lo tocco"):
            app.pick({"local": False})
        self.assertTrue(app.live({})["opencode"]["local"])  # la casella resta com'è il file


class Harness(unittest.TestCase):
    def test_opencode_in_the_terminal_is_told_from_its_service(self):
        rows = [(1, 0, "opencode-desktop.exe"), (2, 1, "opencode-cli.exe"), (3, 0, "cmd.exe"), (4, 3, "opencode-cli.exe"), (5, 4, "opencode-cli.exe"), (6, 99, "opencode-cli.exe"), (7, 3, "opencode.exe"), (8, 9, "opencode-cli.exe"), (9, 0, "notepad.exe")]
        ages = {1: 10, 2: 11, 3: 5, 4: 30, 5: 31, 6: 1, 7: 40, 8: 12, 9: 60}  # il 9 è nato dopo l'8: ha solo ripreso il numero di suo padre
        with mock.patch.object(runner, "_processes", lambda: rows), mock.patch.object(runner, "born", lambda pid: ages.get(pid) and (ages[pid] + 11644473600) * 10**7):
            self.assertEqual(harness.opencode_open(), (10, 30))
        with mock.patch.object(runner, "_processes", lambda: [(2, 1, "opencode-cli.exe")]), mock.patch.object(runner, "born", lambda pid: 5):
            self.assertEqual(harness.opencode_open(), (None, None))

    def test_opencode_is_opened_from_where_it_is(self):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder)
        for name in ("opencode-desktop.exe", "opencode-cli.exe"):
            (folder / name).write_bytes(b"")
        note = folder / "opencode-cli.version"
        with mock.patch.object(opencode, "DESKTOP", folder), mock.patch.object(opencode, "which", lambda name: None), mock.patch.object(harness.subprocess, "Popen") as run:
            note.write_text("1.4.2")
            self.assertEqual((harness.installed("opencode"), harness.installed("opencode_terminal"), opencode.old()), (False, False, True))
            note.write_text("2.6.7")
            self.assertEqual((harness.installed("opencode"), harness.installed("opencode_terminal"), opencode.old()), (True, True, False))
            harness.open("opencode")
            harness.open("opencode_terminal")
            self.assertEqual([c.args[0] for c in run.call_args_list], [[str(folder / "opencode-desktop.exe")], f'cmd.exe /s /k ""{folder / "opencode-cli.exe"}""'])
            (folder / "opencode-desktop.exe").unlink()
            self.assertFalse(harness.installed("opencode"))
            (folder / "opencode-cli.exe").unlink()
            self.assertEqual((harness.installed("opencode_terminal"), opencode.old()), (False, False))

    def test_the_codex_app_is_the_outermost_chatgpt_that_runs_codex(self):
        rows = [(1, 0, "explorer.exe"), (2, 1, "ChatGPT.exe"), (3, 2, "ChatGPT.exe"), (4, 3, "codex.exe"), (5, 1, "ChatGPT.exe"), (6, 1, "powershell.exe"), (7, 6, "codex.exe")]
        with mock.patch.object(runner, "_processes", lambda: rows):
            self.assertEqual(runner.tops("codex.exe", "chatgpt.exe"), {2})  # il 5 è un'altra app con lo stesso nome, il 7 sta nel terminale

    def test_close_ends_the_app_even_if_it_does_not_answer(self):
        p = subprocess.Popen([sys.executable, "-c", "import time;time.sleep(60)"])
        self.addCleanup(p.wait)
        self.addCleanup(p.kill)
        with mock.patch.object(runner, "tops", lambda *a: {p.pid}), mock.patch.object(harness, "CLOSE_SECONDS", 0.3):
            harness.close()
        self.assertIsNotNone(p.poll())

    def test_close_never_ends_the_program_that_started_the_launcher(self):
        import os
        with mock.patch.object(runner, "tops", lambda *a: {os.getppid()}), mock.patch.object(harness.subprocess, "run") as run, mock.patch.object(runner, "kill") as kill:
            with self.assertRaisesRegex(RuntimeError, "aperto da Codex"):
                harness.close()
        self.assertEqual((run.call_count, kill.call_count), (0, 0))

    def test_what_is_opened(self):
        with mock.patch.object(harness.subprocess, "Popen") as run, mock.patch.object(runner, "which", lambda name: "C:/con spazi/codex.cmd"):
            self.assertTrue(harness.installed("terminal"))
            harness.open("codex")
            harness.open("terminal")
        self.assertEqual([c.args[0] for c in run.call_args_list], [["explorer.exe", "shell:AppsFolder\\OpenAI.Codex_2p2nqsd0c76g0!App"], 'cmd.exe /s /k ""C:/con spazi/codex.cmd""'])
        with mock.patch.object(runner, "which", lambda name: None):
            self.assertFalse(harness.installed("terminal"))


if __name__ == "__main__":
    unittest.main()
