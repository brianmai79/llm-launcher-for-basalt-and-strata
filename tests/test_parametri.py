"""I parametri di un avvio, come li sceglie l'app di Strata: cio' che si vede e' cio' che il motore riceve."""
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import launcher
import strata

HW = {"gpu": "RTX 5090 Laptop", "vram_gib": 15.9, "ram_gib": 31.8, "disks": {}}
NEMO = {"model_name": "nemochonk-gsq-rco-iq2_xs", "arch": "nemochonk", "nemochonk_vision": "V", "nemochonk_vision_device": "cpu", "ui_vision_device": "yes", "ui_vision_enabled": True,
        "ui_resource_profile": "performance", "sampling": {"temperature": 1, "min_p": 0.005}, "args": ["--model", "M", "--ctx", "131072", "--vision", "V", "--vision-mode", "cpu"]}
QWEN = {"model_name": "qwen4-35b-a3b-gsq-rco-iq3_s", "arch": "qwen4exp_q4_lite", "effort": "high", "thinking": "on", "ui_thinking_written": "on", "drafting": "off", "ui_context_chosen": True, "ui_resource_profile": "performance",
        "vision": {"exe": "C:/x/strata-vision.exe", "mmproj": "C:/x/mm.gguf"}, "user_args": ["--vram-reserve-mib", "512"],
        "args": ["--native", "M", "--kv", "int8", "--vision", "--spec", "2", "--max-context", "262144", "--vram-reserve-mib", "512"]}
LOOP = ["--loop-adapter", "L", "--loop-passes", "2", "--loop-coda", "universal"]
CONTEXTS = {str(c): 1.5 for c in (8192, 32768, 65536, 131072, 262144, 524288)}


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        for name in ("m.gguf", "v.strata", "loop.safetensors"):
            (self.dir / name).write_bytes(b"x")
        patch = mock.patch.multiple(strata, FOLDERS=[self.dir / "altri"], MODELS_DIR=self.dir / "soliti")
        patch.start()
        self.addCleanup(patch.stop)

    def model(self, base, extras=None, **more):
        names = {"M": "m.gguf", "V": "v.strata", "L": "loop.safetensors"}
        put = lambda v: str(self.dir / names[v]) if isinstance(v, str) and v in names else [put(x) for x in v] if isinstance(v, list) else v
        j = {k: put(v) for k, v in {**base, **more}.items() if v is not None}
        (self.dir / f"strata-{j['model_name']}.json").write_text(json.dumps(j), encoding="utf-8")
        fit = {"v": "ok", "contexts": CONTEXTS, "extras": extras or {}, "ready": {"mtp": True, "dflash2": True}}
        return next(m for m in strata.list_models(HW, [], install_dir=self.dir, fits=lambda hw, items: {i["id"]: dict(fit) for i in items}) if m["version"] == j["model_name"])

    def rows(self, m, saved=None):
        return {r["key"]: r for r in strata.params(m, saved or {})}

    def run_with(self, m, saved):
        strata.command(m, strata.params(m, saved), self.dir)
        return json.loads((self.dir / "strata-run.json").read_text(encoding="utf-8"))


class Vision(Base):
    def test_off_takes_the_reader_away_from_nemochonk(self):
        got = self.run_with(self.model(NEMO), {"vision": "off"})
        self.assertEqual([a for a in got["args"] if "vision" in a.lower() or a.endswith("v.strata")], [])
        self.assertFalse({"nemochonk_vision", "nemochonk_vision_device"} & set(got))

    def test_nemochonk_reader_goes_where_you_say(self):
        m = self.model(NEMO)
        self.assertEqual((self.rows(m)["vision"]["value"], self.rows(m)["vision"]["options"]), ("on", ["off", "on", "cpu", "gpu"]))
        got = self.run_with(m, {"vision": "gpu"})
        self.assertEqual((got["nemochonk_vision_device"], strata._flags(got["args"])["vision-mode"]), ("gpu", "gpu"))
        self.assertEqual(self.run_with(m, {})["nemochonk_vision_device"], "cpu")  # auto sotto i 24 GB
        self.assertNotIn("vision-mode", self.rows(m))

    def test_qwen4_reader_section(self):
        m = self.model(QWEN)
        self.assertIs(self.run_with(m, {"vision": "cpu"})["vision"]["gpu"], False)
        self.assertIs(self.run_with(m, {"vision": "gpu"})["vision"]["gpu"], True)
        self.assertNotIn("gpu", self.run_with(m, {})["vision"])
        off = self.run_with(m, {"vision": "off"})
        self.assertNotIn("vision", off)
        self.assertNotIn("--vision", off["args"])
        self.assertIn("--spec", off["args"])

    def test_without_a_reader_there_is_nothing_to_turn_on(self):
        m = self.model(QWEN, vision=None, args=["--native", "M", "--max-context", "8192"])
        self.assertEqual(self.rows(m)["vision"]["options"], ["off"])
        self.assertTrue(self.rows(m)["vision"]["note"])
        self.assertEqual(self.rows(m, {"vision": "on"})["vision"]["value"], "off")


    def test_the_switch_of_the_app_does_not_undo_your_choice(self):
        """Con ui_vision_enabled=false Strata toglie il lettore qualunque cosa dicano gli argomenti; DeepSeek senza la voce lo riaccende da solo."""
        m = self.model(QWEN, ui_vision_enabled=False)
        self.assertEqual(self.rows(m)["vision"]["value"], "off")
        self.assertIs(self.run_with(m, {"vision": "cpu"})["ui_vision_enabled"], True)
        (self.dir / "mmproj-Q8_0.gguf").write_bytes(b"x")
        deep = self.model(NEMO, model_name="ds", arch="deepseek41", nemochonk_vision=None, nemochonk_vision_device=None, ui_vision_enabled=None, args=["--model", "M", "--ctx", "131072"])
        self.assertEqual(self.rows(deep)["vision"]["value"], "on")
        self.assertIs(self.run_with(deep, {"vision": "off"})["ui_vision_enabled"], False)
        self.assertIn("--vision-resident", self.run_with(deep, {"vision": "gpu"})["args"])


class Effort(Base):
    def test_every_family_has_its_levels(self):
        for base, more, options, now in ((NEMO, {}, ["off", "low", "high", "max"], "high"), (NEMO, {"reasoning_effort": "none"}, ["off", "low", "high", "max"], "off"), (QWEN, {}, ["off", "low", "high", "xhigh"], "high"),
                                         (NEMO, {"model_name": "glimmer-x", "arch": "muse-glimmer"}, ["low", "medium", "high", "xhigh"], "xhigh"), (NEMO, {"model_name": "ds", "arch": "deepseek41"}, ["off", "low", "medium", "high", "max"], "high"),
                                         (NEMO, {"model_name": "ling-3.2-air", "arch": "ling32"}, ["off", "on"], "off"),
                                         (NEMO, {"model_name": "glimmer-x", "arch": "muse-glimmer", "reasoning_effort": "none"}, ["low", "medium", "high", "xhigh"], "low")):
            with self.subTest(more or base["arch"]):
                r = self.rows(self.model(base, **more))["effort"]
                self.assertEqual((r["options"], r["value"]), (options, now))

    def test_it_is_written_where_the_family_reads_it(self):
        nemo, qwen = self.model(NEMO), self.model(QWEN)
        self.assertEqual(self.run_with(nemo, {"effort": "off"})["reasoning_effort"], "none")
        self.assertNotIn("reasoning_effort", self.run_with(self.model(NEMO, reasoning_effort="max"), {"effort": "high"}))
        got = self.run_with(qwen, {"effort": "off"})
        self.assertEqual((got["effort"], got["thinking"]), ("off", "off"))
        self.assertEqual(self.run_with(self.model(QWEN, effort="off", thinking="off"), {"effort": "xhigh"})["thinking"], "on")


class Loop(Base):
    def on(self, **more):
        return self.model(QWEN, qwen4_loop="L", loop_direct_t1=True, args=[*QWEN["args"], *LOOP], **more)

    def test_with_loop_on_the_drafter_says_why_it_is_off(self):
        r = self.rows(self.on(), {"drafting": "mtp"})
        self.assertEqual((r["loop"]["value"], r["drafting"]["value"]), ("on", "off"))
        self.assertIn("Loop", r["drafting"]["blocked"])
        self.assertEqual(self.run_with(self.on(), {"drafting": "mtp"})["drafting"], "off")

    def test_loop_on_leaves_the_drafter_keys_alone(self):
        m = self.on(qwen4_mtp_mode="on")
        self.assertEqual(self.run_with(m, {})["qwen4_mtp_mode"], "on")

    def test_turning_loop_off_gives_the_drafter_back(self):
        saved = {"loop": "off", "drafting": "mtp"}
        r = self.rows(self.on(), saved)
        self.assertEqual((r["drafting"]["value"], r["drafting"].get("blocked")), ("mtp", None))
        got = self.run_with(self.on(user_args=LOOP), saved)
        self.assertEqual([a for a in got["args"] + got.get("user_args", []) if "loop" in a], [])
        self.assertNotIn("qwen4_loop", got)
        self.assertEqual(got["qwen4_mtp_mode"], "on")

    def test_turning_it_on_needs_its_file(self):
        pin = {"loop": {"name": "Loop", "file": "Qwen4-35B-A3B-Loop.safetensors", "repo": "a/b", "path": "p", "bytes": 147355424, "sha256": "0" * 64}}
        r = self.rows(self.model(QWEN, pin))["loop"]
        self.assertEqual((r["options"], r["get"]), (["off"], {"what": "loop", "name": "Loop", "bytes": 147355424}))
        (self.dir / pin["loop"]["file"]).write_bytes(b"x")
        m = self.model(QWEN, pin)
        self.assertEqual((self.rows(m)["loop"]["options"], self.rows(m)["loop"].get("get")), (["off", "on"], None))
        got = self.run_with(m, {"loop": "on"})
        self.assertEqual(got["args"][-6:], ["--loop-adapter", str(self.dir / pin["loop"]["file"]), "--loop-passes", "2", "--loop-coda", "universal"])
        self.assertEqual(got["qwen4_loop"], str(self.dir / pin["loop"]["file"]))

    def test_the_test_bench_follows_the_loop_you_chose(self):
        m = self.on()
        self.assertEqual([d["id"] for d in strata.choices(m, strata.params(m, {}), HW)["drafters"]], ["off"])
        self.assertIn("mtp", [d["id"] for d in strata.choices(m, strata.params(m, {"loop": "off"}), HW)["drafters"]])


class Drafter(Base):
    PIN = {"drafting": {"name": "DMTP 5", "file": "NemoChonk-Nano-95B-A7B-DMTP5.strata", "repo": "a/b", "path": "p", "bytes": 1075544064, "sha256": "0" * 64, "advised": True}}

    def test_a_missing_one_can_be_downloaded(self):
        r = self.rows(self.model(NEMO, self.PIN))["drafting"]
        self.assertEqual((r["value"], r["options"], r["get"]), ("off", ["off"], {"what": "drafting", "name": "DMTP 5", "bytes": 1075544064}))

    def test_one_beside_the_model_can_be_turned_on(self):
        file = self.dir / self.PIN["drafting"]["file"]
        file.write_bytes(b"x")
        m = self.model(NEMO, self.PIN)
        r = self.rows(m)["drafting"]
        self.assertEqual((r["value"], r["options"], r.get("get")), ("off", ["on", "off"], None))
        got = self.run_with(m, {"drafting": "on"})
        self.assertEqual((got["nemochonk_dmtp5"], got["mtp"]), (str(file), True))

    def test_download_checks_and_lands_beside_the_model(self):
        m, calls = self.model(NEMO, self.PIN), []

        def fetch(job, url, size, sha, part, name):
            calls.append((url, size, sha))
            part.write_bytes(b"x")
            return True
        strata.fetch_extra(mock.Mock(cancelled=False), m, "drafting", fetch)
        self.assertTrue((self.dir / self.PIN["drafting"]["file"]).is_file())
        self.assertEqual(calls, [("https://huggingface.co/a/b/resolve/main/p", 1075544064, "0" * 64)])
        with self.assertRaises(ValueError):
            strata.fetch_extra(mock.Mock(), m, "altro", fetch)


class Rest(Base):
    def test_context_is_a_list(self):
        r = self.rows(self.model(QWEN))["max-context"]
        self.assertEqual((r["options"], r["strict"]), (list(CONTEXTS), True))
        self.assertEqual(self.rows(self.model(QWEN), {"max-context": "5"})["max-context"]["value"], "262144")

    def test_room_for_my_work(self):
        nemo, qwen = self.model(NEMO), self.model(QWEN)
        self.assertEqual(self.run_with(nemo, {"computer": "work"})["ui_resource_profile"], "work")
        reserve = lambda saved: strata._flags(self.run_with(qwen, saved)["args"])["vram-reserve-mib"]
        self.assertEqual([reserve(s) for s in ({}, {"computer": "work"}, {"computer": "work", "vram-reserve-mib": "700"})], ["512", "512", "700"])  # come nell'app: il numero che hai scritto tu vince
        self.assertIn("0,5 GiB", self.rows(qwen, {"computer": "work"})["computer"]["note"])
        was = self.model(QWEN, ui_resource_profile="work")
        self.assertEqual(strata._flags(self.run_with(was, {})["args"])["vram-reserve-mib"], "512")
        qwen = self.model(QWEN, user_args=None)
        self.assertEqual([reserve(s) for s in ({}, {"computer": "work"}, {"computer": "work", "vram-reserve-mib": "700"})], ["512", "1536", "700"])
        self.assertIn("7 GiB", self.rows(nemo, {"computer": "work"})["computer"]["note"])

    def test_sampling_and_reasoning_limit(self):
        m = self.model(NEMO)
        r = self.rows(m)
        self.assertEqual((r["sampling.min_p"]["value"], r["sampling.top_k"]["value"], r["sampling.top_k"]["quiet"]), ("0.005", strata.BY_STRATA, True))
        got = self.run_with(m, {"sampling.min_p": "default", "sampling.temperature": "0.7", "sampling.top_k": "40", "reasoning_budget_tokens": "2000"})
        self.assertEqual((got["sampling"], got["reasoning_budget_tokens"]), ({"temperature": 0.7, "min_p": 0.005, "top_k": 40}, 2000))

    def test_only_sampling_the_engine_accepts(self):
        ling = self.model(NEMO, model_name="ling-3.2-air", arch="ling32")
        self.assertNotIn("sampling.repetition_penalty", self.rows(self.model(NEMO)))
        self.assertFalse({"sampling.repetition_penalty", "sampling.min_p"} & set(self.rows(ling)))
        self.assertIn("sampling.repetition_penalty", self.rows(self.model(QWEN)))

    def test_free_arguments_written_as_one_piece(self):
        for bad in ('"--host 0.0.0.0"', '--spec 4 "--port 80"', '"--config x"', '--spec "--profile x"', '"--spec 4" "--host=1"'):
            with self.subTest(bad), self.assertRaises(ValueError):
                strata.check_value({"key": "extra-args", "type": "text"}, bad)
        got = self.run_with(self.model(QWEN), {"extra-args": "--spec=4"})
        self.assertEqual([a for a in got["args"] if "spec" in a], ["--spec"])
        self.assertEqual(strata._flags(got["args"])["spec"], "4")

    def test_free_arguments(self):
        m = self.model(QWEN)
        got = self.run_with(m, {"extra-args": '--spec 4 --pool-workers 6 --cartella "C:/due parole"'})
        self.assertEqual(strata._flags(got["args"])["spec"], "4")
        self.assertEqual(got["args"][-4:], ["--pool-workers", "6", "--cartella", "C:/due parole"])
        for bad in ("--port 80", "--host 0.0.0.0", "--api-key x", "--hf-token x", "spec 4", "--spec=4 --port=80", "--config x"):
            with self.subTest(bad), self.assertRaises(ValueError):
                strata.check_value({"key": "extra-args", "type": "text"}, bad)

    def test_nothing_chosen_changes_nothing(self):
        for base in (NEMO, QWEN):
            m = self.model(base)
            was, now = json.loads(Path(m["path"]).read_text(encoding="utf-8")), self.run_with(m, {})
            self.assertEqual({k: v for k, v in now.items() if k != "mtp"}, was)

    def test_the_real_arguments_have_no_folders_and_no_secrets(self):
        m = self.model(QWEN, api_key="sk-segreto")
        with mock.patch.object(strata.subprocess, "run", return_value=mock.Mock(stdout=json.dumps({"args": ["--native", "C:\\m\\x.gguf", "--spec", "3", "--hf-token", "abc", "--api-key=sk-1", "--api-key sk-2"]}).encode())) as run:
            got = strata.started(m, strata.params(m, {}))
        self.assertEqual(got, ["--native", "x.gguf", "--spec", "3", "--hf-token", "***", "--api-key=***", "--api-key=***"])
        self.assertNotIn(b"sk-segreto", run.call_args.kwargs["input"])


class Panel(Base):
    """Le azioni della pagina, con la vera strata.py e senza Strata."""
    def app(self, m):
        hw = lambda: {**HW, "driver": "1", "vram_used_gib": 1.0, "ram_used_gib": 9.0, "watt": 175}
        with mock.patch.object(strata, "list_models", return_value=[m]):
            app = launcher.App(data=self.dir / "data", engines={"strata": strata}, read_hw=hw, scan=lambda *a: {"errors": []}, old_params=self.dir / "no", codex=self.dir / "codex/config.toml", sync=lambda *a: [])
        self.at = {"engine": "strata", "id": m["id"]}
        return app

    def test_only_values_the_panel_offers_are_saved(self):
        app = self.app(self.model(QWEN))
        for bad in ({"vision": "forse"}, {"max-context": "5"}, {"effort": "max"}, {"sampling.top_k": "65"}, {"sampling.top_p": "1.5"}, {"reasoning_budget_tokens": "1.5"}, {"extra-args": "--port 80"}):
            with self.subTest(bad), self.assertRaises(ValueError):
                app.save({**self.at, "values": bad})
        got = {r["key"]: r["value"] for r in app.save({**self.at, "values": {"vision": "cpu", "max-context": "131072", "extra-args": "--pool-workers 6"}})["params"]}
        self.assertEqual((got["vision"], got["max-context"], got["extra-args"]), ("cpu", "131072", "--pool-workers 6"))

    def test_a_value_of_the_profile_is_always_accepted(self):
        app = self.app(self.model(QWEN, args=["--native", "M", "--max-context", "200000"]))
        app.save({**self.at, "values": {"max-context": "200000"}})

    def test_two_questions_at_once_keep_both_answers(self):
        app = self.app(self.model(QWEN))

        def slow(*a):
            app.preview(self.at)  # la memoria arriva mentre Strata cerca gli argomenti
            return ["--spec", "3"]
        with mock.patch.object(strata, "started", slow), mock.patch.object(strata, "fit_with", return_value={"v": "ok"}) as fit:
            app.preview({**self.at, "args": True})
            app.preview(self.at)
        self.assertEqual(fit.call_count, 1)

    def test_the_memory_follows_the_values_and_a_measure_wins(self):
        m = self.model(NEMO)
        app, asked = self.app(m), []

        def fits(hw, items):
            asked.append(items[0])
            return {items[0]["id"]: {"v": "ok", "vram": 14.0, "ram": 18.0, "ssd": 0, "why": "", "source": "motore"}}
        with mock.patch.object(strata, "fits", fits):
            app.save({**self.at, "values": {"max-context": "262144", "vision": "off"} if "max-context" in self.rows(m) else {"ctx": "262144", "vision": "off"}})
            self.assertEqual(app.preview(self.at)["fit"]["ram"], 18.0)
            self.assertEqual((asked[0]["ctx"], asked[0]["vision"]), (262144, False))
            app.preview(self.at)
            self.assertEqual(len(asked), 1)  # la stessa domanda non si rifà
            app.measured = {app._key("strata", m): {"sig": app._sig("strata", m), "vram": 13.0, "ram": 17.0}}
            self.assertEqual((app.preview(self.at)["fit"]["source"], app.preview(self.at)["fit"]["ram"]), ("misurato", 17.0))

    def test_a_measure_taken_before_the_new_rows_still_counts(self):
        m = self.model(NEMO)
        app = self.app(m)
        sig = app._sig("strata", m)
        old = {k: v for k, v in sig["valori"].items() if k in ("ctx", "vision", "drafting")} | {"vision-mode": "cpu"}
        app.measured = {app._key("strata", m): {"sig": {**sig, "valori": old}, "vram": 13.0, "ram": 17.0}}
        self.assertEqual(app._fit("strata", m)["source"], "misurato")
        app.save({**self.at, "values": {"computer": "work"}})
        self.assertNotEqual(app._fit("strata", m).get("source"), "misurato")

    def test_real_arguments_are_asked_once(self):
        app = self.app(self.model(QWEN))
        with mock.patch.object(strata, "started", return_value=["--spec", "3"]) as ask:
            self.assertEqual([app.preview({**self.at, "args": True})["args"] for _ in range(2)], [["--spec", "3"]] * 2)
        self.assertEqual(ask.call_count, 1)

    def test_the_missing_file_arrives_as_a_job(self):
        m = self.model(NEMO, Drafter.PIN)
        app = self.app(m)
        with mock.patch.object(strata, "fetch_extra", return_value=True) as get, mock.patch.object(app, "refresh"):
            self.assertTrue(app.extra({**self.at, "what": "drafting"})["started"])
            for _ in range(100):
                if not app.job.state()["running"]:
                    break
                time.sleep(0.05)
        self.assertEqual((get.call_args.args[1:], app.job.state()["error"]), ((m, "drafting"), None))
        with self.assertRaises(ValueError):
            app.extra({**self.at, "what": "loop"})


class Memory(unittest.TestCase):
    """Con le funzioni della Strata installata su questo PC."""
    @classmethod
    def setUpClass(cls):
        if not strata.PYTHON.exists():
            raise unittest.SkipTest("Strata non installata")

    def test_the_arguments_go_through_what_strata_does_before_a_start(self):
        with tempfile.TemporaryDirectory() as d:
            j = {"model_name": "x", "arch": "nemochonk", "ui_vision_enabled": False, "args": ["--model", str(Path(d) / "m.gguf"), "--ctx=8192", "--vision", "v.strata"]}
            (Path(d) / "p.json").write_text(json.dumps(j), encoding="utf-8")
            got = strata.started({"path": str(Path(d) / "p.json")}, [])
        self.assertEqual((strata._flags(got)["ctx"], "--vision" in got), ("8192", False))

    def test_every_choice_moves_the_memory(self):
        base = {"family": "nemochonk", "name": "nemochonk-gsq-rco-iq2_xs", "bytes": 0, "ctx": 131072, "kv": None, "gpu": "NVIDIA GeForce RTX 5080 Laptop GPU"}
        qwen = {"family": "qwen4", "name": "qwen4-35b-a3b-gsq-rco-iq3_s", "bytes": 0, "ctx": 131072, "kv": "int8"}
        asked = {"a": base, "ctx": {**base, "ctx": 262144}, "novis": {**base, "vision": False}, "bozze": {**base, "drafter": True}, "q": qwen, "qoff": {**qwen, "drafter": False}, "qloop": {**qwen, "loop": True}}
        got = strata.fits(HW, [{"id": k, **v} for k, v in asked.items()])
        self.assertEqual(got["a"]["source"], "motore")
        self.assertGreater(got["ctx"]["ram"], got["a"]["ram"])
        self.assertLess(got["novis"]["ram"], got["a"]["ram"])
        self.assertGreater(got["bozze"]["ram"], got["a"]["ram"])
        self.assertLess(got["qoff"]["need_vram"], got["q"]["need_vram"])
        self.assertLess(got["qloop"]["need_vram"], got["q"]["need_vram"])  # Loop pesa meno del drafter che spegne
        self.assertIn("1048576", got["a"]["contexts"])


if __name__ == "__main__":
    unittest.main()
