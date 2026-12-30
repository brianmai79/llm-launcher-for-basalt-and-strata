import json
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import basalt
import bench
import history
import launcher
import runner
import strata
from tests import test_launch


class Bencher(test_launch.Fake):
    """Un motore finto con una prova finta: velocita' diverse per ogni drafter."""
    SPEED = {"mtp": 100, "off": 50}

    def __init__(self, alone=False):
        super().__init__("ok")
        self.ALONE, self.done, self.fail, self.during = alone, [], {}, lambda: None

    def params(self, m, saved):
        return [{"key": k, "type": "list", "value": saved.get(k, d), "default": d} for k, d in (("kv", "int8"), ("spec", "8"), ("drafting", "off"), ("max-context", "8192"), ("vision", "off"))]

    def choices(self, m, rows, hw):
        return {"drafters": [bench.drafter(d, "mtp", "off") for d in ("mtp", "off")], "contexts": bench.contexts(262144, None, 8192), "vision": [False, True]}

    def pick(self, rows, drafter, context, vision):
        return {"drafting": drafter, "max-context": str(context), "vision": "on" if vision else "off", **({"spec": "0"} if drafter == "off" else {})}  # come Basalt: senza drafter niente bozze

    def measure(self, job, m, plan, want, folder, key=""):
        self.done.append((want["drafter"], want["context"], want["vision"], want["quality"], bool(runner.owner(self.PORT))))
        self.during()
        if job.cancelled:
            return None
        if want["drafter"] in self.fail:
            raise ValueError(self.fail[want["drafter"]])
        v = self.SPEED[want["drafter"]]
        return {"speeds": {"Conversazione": history.speed([v, v + 1, v + 2])}, "read": history.speed([900, 901, 902]), **({} if self.ALONE else {"quality": {"right": 11, "of": 12}})}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        fast = mock.patch.object(launcher, "SETTLE", 0)
        fast.start()
        self.addCleanup(fast.stop)
        self.dir, self.used, self.watt, self.engine = Path(self.tmp.name), 1.0, 175, Bencher()

    def app(self, engine=None):
        self.engine = engine or self.engine
        hw = lambda: {"gpu": "X", "driver": "1", "vram_gib": 15.9, "vram_used_gib": self.used, "ram_gib": 31.8, "ram_used_gib": 9.0, "watt": self.watt, "disks": {}}
        app = launcher.App(data=self.dir / "data", engines={"strata": self.engine}, read_hw=hw, scan=lambda *a: {"errors": []}, old_params=self.dir / "no",
                           codex=self.dir / "codex/config.toml", opencode=self.dir / "opencode", sync=lambda *a: self.fail("una prova non tocca Codex"))
        app.ask = lambda job, port: {"right": 12, "of": 12}
        app.read_load = lambda: (100, self.watt)
        self.addCleanup(lambda: [runner.kill(p) for e in app.engines.values() if (p := runner.owner(e.PORT))])
        return app


class Prove(Base):
    def go(self, app, drafters=("mtp", "off"), contexts=(32768,), visions=(False,), **more):
        got = app.bench({"engine": "strata", "id": "a", "drafters": list(drafters), "contexts": list(contexts), "visions": list(visions), **more})
        end = time.monotonic() + 30
        while app.job.state()["running"]:
            self.assertLess(time.monotonic(), end, app.job.state())
            time.sleep(0.05)
        return got, app.job.state()

    def rows(self):
        return history.load(self.dir / "data/history.json")

    def test_every_combination_is_measured_saved_and_the_engine_goes_off(self):
        app = self.app()
        got, s = self.go(app, contexts=(131072, 32768))
        self.assertEqual((got, s["error"]), ({"started": True}, None))
        self.assertEqual([(r["drafter"], r["context"]) for r in self.rows()], [("mtp", 32768), ("off", 32768), ("mtp", 131072), ("off", 131072)])
        r = self.rows()[0]
        self.assertEqual((r["model"], r["version"], r["watt"], r["bytes"], r["vision"]), ("finto", "1.0", 175, 5, False))
        self.assertEqual((r["params"], r["values"]), ({"kv": "int8", "spec": "8"}, {"drafting": "mtp", "max-context": "32768", "vision": "off"}))
        self.assertGreater(r["seconds"], 0)
        self.assertIsNone(runner.owner(self.engine.PORT))
        self.assertEqual(app.live({})["on"]["strata"], None)
        self.assertIn("4 combinazioni su 4", s["text"])

    def test_my_parameters_do_not_change(self):
        app = self.app()
        app.save({"engine": "strata", "id": "a", "values": {"kv": "nvfp4"}})
        self.go(app)
        self.assertEqual({p["key"]: p["value"] for p in app.params({"engine": "strata", "id": "a"})["params"]}, {"kv": "nvfp4", "spec": "8", "drafting": "off", "max-context": "8192", "vision": "off"})
        self.assertEqual(self.rows()[0]["params"], {"kv": "nvfp4", "spec": "8"})

    def test_quality_once_per_context_when_the_tool_does_not_include_it(self):
        app = self.app(Bencher(alone=True))
        self.go(app, contexts=(32768, 131072))
        self.assertEqual([d[3] for d in self.engine.done], [True, False, True, False])
        self.assertFalse(any(d[4] for d in self.engine.done))  # il suo strumento accende da solo il motore: la scheda deve essere libera
        self.assertEqual([r["quality"] for r in self.rows()], [{"right": 12, "of": 12}] * 4)
        self.assertEqual(sum(not r.get("copied") for r in self.rows()), 2)  # due contesti, due misure

    def test_every_drafter_writes_the_same_texts_on_both_engines(self):
        for alone in (False, True):
            with self.subTest(alone=alone):
                self.go(self.app(Bencher(alone=alone)))
                for r in self.rows()[-2:]:
                    self.assertEqual(list(r["common"]), ["Conversazione", "Codice", "Prosa"])
                    self.assertEqual(len(r["common"]["Codice"]["runs"]), 3)
                    self.assertTrue(0 < r["common"]["Codice"]["mean"] < 39 / 0.02)  # 40 token, il primo non ha un prima

    def test_only_the_comparison_skips_the_long_trial(self):
        app = self.app(Bencher(alone=True))
        _, s = self.go(app, short=True)
        self.assertEqual((self.engine.done, s["error"]), ([], None))
        self.assertEqual([(r["drafter"], r["speeds"], r["quality"], r["short"], r["watt"], bool(r["common"])) for r in self.rows()], [(d, {}, None, True, 175, True) for d in ("mtp", "off")])
        self.assertEqual(app.results({"engine": "strata", "id": "a"})["visions"], [])
        self.assertIsNone(runner.owner(self.engine.PORT))
        history.add(self.dir / "data/history.json", {**self.rows()[0], "seconds": 900})
        got = app.choices({"engine": "strata", "id": "a"})
        self.assertEqual((got["minutes"], got["quick"]), (3, 5))  # la durata breve non accorcia la stima di quella intera

    def test_only_the_comparison_checks_the_drafter_too(self):
        app = self.app()
        self.engine.check_running = lambda job, want, key: (_ for _ in ()).throw(ValueError("ha usato DFlash 2 al posto di MTP")) if want["drafter"] == "mtp" else None
        self.go(app, short=True)
        self.assertEqual([r["drafter"] for r in self.rows()], ["off"])

    def test_cancel_does_not_wait_for_a_slow_text(self):
        port = test_launch.free_port()
        p = subprocess.Popen([sys.executable, str(test_launch.FAKE), str(port), "slow"], stdout=subprocess.DEVNULL)
        self.addCleanup(lambda: (p.kill(), p.wait()))
        job = mock.Mock(cancelled=False)
        while not runner.get(port, "/health"):
            time.sleep(0.05)
        threading.Timer(0.5, lambda: setattr(job, "cancelled", True)).start()
        begin = time.monotonic()
        self.assertIsNone(bench.common(job, port, ""))
        self.assertLess(time.monotonic() - begin, 3)

    def test_the_page_knows_which_engine_is_busy(self):
        app = self.app()
        seen = []
        self.engine.during = lambda: seen.append(app.live({})["job"]["engine"])
        self.go(app, drafters=["mtp"])
        self.assertEqual(seen, ["strata"])

    def test_a_silent_engine_does_not_waste_the_speeds_but_is_an_error_alone(self):
        app = self.app()
        with mock.patch.object(bench, "common", side_effect=ValueError("il motore non ha scritto")):
            _, s = self.go(app, drafters=["mtp"])
            self.assertEqual((s["error"], self.rows()[0]["common"]), (None, None))
            self.assertIn("il motore non ha scritto", "\n".join(s["log"]))
            _, s = self.go(app, drafters=["mtp"], short=True)
        self.assertIn("il motore non ha scritto", s["error"])
        self.assertEqual(len(self.rows()), 1)

    def test_vision_measures_images(self):
        with mock.patch.object(bench, "SIZES", [(64, 48)]):
            self.go(self.app(), drafters=["off"], visions=(False, True))
        off, on = self.rows()
        self.assertEqual((off["images"], on["vision"]), (None, True))
        self.assertGreaterEqual(on["images"]["64x48"]["max"], on["images"]["64x48"]["min"])

    def test_cancel_keeps_what_is_done_and_turns_the_engine_off(self):
        app = self.app()
        self.engine.during = lambda: len(self.engine.done) == 2 and app.cancel({})
        _, s = self.go(app, contexts=(32768, 131072))
        self.assertEqual(s["error"], "annullato")
        self.assertIn("1 combinazione su 4", s["text"])
        self.assertEqual(len(self.rows()), 1)
        self.assertIsNone(runner.owner(self.engine.PORT))

    def test_one_failure_does_not_stop_the_others_and_is_told(self):
        app = self.app()
        self.engine.fail = {"mtp": "Strata ha usato DFlash 2 al posto di MTP."}
        _, s = self.go(app)
        self.assertIsNone(s["error"])
        self.assertEqual([r["drafter"] for r in self.rows()], ["off"])
        self.assertIn("MTP, contesto 32K: Strata ha usato DFlash 2", s["text"])
        self.assertIsNone(runner.owner(self.engine.PORT))

    def test_the_lower_limit_of_an_idle_card_is_not_a_change(self):
        """Visto dal vivo: 71 W a riposo, 55 mentre lavora."""
        app, seen = self.app(), iter([(0, 71), (3, 70)])
        app.read_load = lambda: next(seen, (97, 55))
        self.engine.during = lambda: time.sleep(0.2)
        with mock.patch.object(bench, "EVERY", 0.02):
            _, s = self.go(app, drafters=["mtp"])
        self.assertIsNone(s["error"])
        self.assertEqual(self.rows()[0]["watt"], 55)

    def test_watts_never_read_under_load_are_said(self):
        app = self.app()
        app.read_load = lambda: (12, 55)
        _, s = self.go(app, drafters=["mtp"])
        self.assertIsNone(self.rows()[0]["watt"])
        self.assertIn("Watt da misurare", "\n".join(s["log"]))

    def test_a_trial_shows_that_the_model_loads_here(self):
        app = self.app()
        self.go(app, drafters=["mtp"])
        self.assertTrue(app.state({})["engines"]["strata"]["models"][0]["reports"]["works"])

    def test_power_changed_during_a_combination_is_not_saved(self):
        app = self.app()
        app.read_load, read = lambda: (read.append(self.watt), (100, self.watt))[1], []

        def unplugged():
            while not read:
                time.sleep(0.005)
            self.watt = 65

        self.engine.during = unplugged
        _, s = self.go(app, drafters=["mtp"])
        self.assertIn("da 175 a 65 W", s["error"])
        self.assertEqual(self.rows(), [])

    def test_failed_questions_or_images_do_not_waste_the_speeds(self):
        app = self.app(Bencher(alone=True))
        app.ask = mock.Mock(side_effect=ValueError("strata_ask non risponde"))
        with mock.patch.object(bench, "images", side_effect=OSError("immagine rifiutata")):
            _, s = self.go(app, visions=(True,))
        self.assertIsNone(s["error"])
        self.assertEqual([(r["quality"], r["images"]) for r in self.rows()], [(None, None)] * 2)
        self.assertEqual(app.ask.call_count, 1)  # per quel contesto non si riprova a ogni drafter
        self.assertIn("strata_ask non risponde", "\n".join(s["log"]))
        self.assertIn("immagine rifiutata", "\n".join(s["log"]))

    def test_the_card_is_free_again_before_the_next_combination(self):
        app, order = self.app(), []
        self.engine.during = lambda: order.append("prova")
        app._settled = lambda: order.append("attesa")
        self.go(app)
        self.assertEqual(order, ["prova", "attesa", "prova"])

    def test_an_unexpected_error_does_not_stop_the_others(self):
        app = self.app()
        self.engine.during = lambda: len(self.engine.done) == 1 and {}["chiave nuova di un aggiornamento"]
        _, s = self.go(app)
        self.assertIsNone(s["error"])
        self.assertEqual([r["drafter"] for r in self.rows()], ["off"])

    def test_nothing_measured_is_an_error(self):
        app = self.app()
        self.engine.fail = {"mtp": "memoria finita"}
        _, s = self.go(app, drafters=["mtp"])
        self.assertIn("memoria finita", s["error"])
        self.assertEqual(self.rows(), [])

    def test_only_offered_choices(self):
        app = self.app()
        for bad in ({"drafters": ["dflash2"]}, {"drafters": []}, {"contexts": [8192]}, {"contexts": [1048576]}, {"contexts": ["32768"]}, {"visions": [2]}, {"drafters": "mtp"}):
            with self.assertRaises(ValueError, msg=bad):
                app.bench({"engine": "strata", "id": "a", "drafters": ["mtp"], "contexts": [32768], "visions": [False], **bad})

    def test_a_busy_card_asks_first(self):
        self.used = 14.8
        app = self.app()
        got, _ = self.go(app)
        self.assertIn("falsare", got["confirm"])
        self.assertEqual(self.rows(), [])
        self.assertEqual(self.go(app, confirm=got["key"])[0], {"started": True})

    def test_choices_say_how_long_it_takes(self):
        app = self.app()
        self.assertEqual(app.choices({"engine": "strata", "id": "a"})["minutes"], 3)
        history.add(self.dir / "data/history.json", {"engine": "strata", "model": "finto", "seconds": 600, "speeds": {}, "vision": False, "date": ""})
        self.assertEqual(app.choices({"engine": "strata", "id": "a"})["minutes"], 10)

    def test_a_model_that_reads_from_the_disk_is_not_promised_in_three_minutes(self):
        app = self.app()
        app.found["strata"]["models"][0]["fit"] = {**app.found["strata"]["models"][0]["fit"], "v": "lento"}
        got = app.choices({"engine": "strata", "id": "a"})
        self.assertEqual((got["minutes"], got["quick"]), (30, 3))  # Mistral 5 Nano il 23 dicembre: 31 minuti

    def test_results_and_use(self):
        app = self.app()
        self.assertEqual(app.results({"engine": "strata", "id": "a"})["visions"], [])
        self.go(app)
        got = app.results({"engine": "strata", "id": "a"})["visions"]
        self.assertEqual([(v["vision"], list(v["tests"])) for v in got], [(False, ["Conversazione"])])
        gone = app.found["strata"]["models"][0].get("version") or "a"  # tolto dagli elenchi: i risultati restano
        self.assertEqual(app.results({"engine": "strata", "id": f"storico/{gone}"})["visions"], got)
        best = got[0]["tests"]["Conversazione"]["best"]
        self.assertEqual((best["drafter"], best["context"]), ("mtp", 32768))
        app.use({"engine": "strata", "id": "a", "drafter": "mtp", "context": 32768, "vision": False})
        self.assertEqual({p["key"]: p["value"] for p in app.params({"engine": "strata", "id": "a"})["params"]}["drafting"], "mtp")
        with self.assertRaises(ValueError):
            app.use({"engine": "strata", "id": "a", "drafter": "inventato", "context": 32768, "vision": False})


class Disk(Base):
    """Lettura vera di un file temporaneo, breve."""

    def test_the_disk_of_the_biggest_model_is_read_not_written(self):
        big = self.dir / "grande.bin"
        big.write_bytes(bytes(80 * 2 ** 20))
        app = self.app()
        self.engine.weights = lambda m: [big, self.dir / "manca.bin"]
        before = (big.stat().st_mtime_ns, big.stat().st_size)
        with mock.patch.object(launcher, "DISK_SECONDS", 0.2):
            self.assertEqual(app.disk({"engine": "strata", "id": "a"}), {"started": True})
            while app.job.state()["running"]:
                time.sleep(0.05)
        self.assertIsNone(app.job.state()["error"])
        got = app.state({})["ssd"][big.drive]
        self.assertEqual(list(got), ["date", "In fila, file grandi", "A caso, blocchi 2 MiB", "A caso, blocchi 64 KiB", "A caso, blocchi 4 KiB"])
        self.assertTrue(all(v > 0 for k, v in got.items() if k != "date"), got)
        self.assertEqual((big.stat().st_mtime_ns, big.stat().st_size), before)
        self.assertEqual(app.state({})["engines"]["strata"]["models"][0]["drive"], big.drive)


class Drafter(unittest.TestCase):
    def test_another_drafter_is_not_accepted(self):
        strata.check_drafter("mtp", {"drafting": "mtp", "drafting_note": ""})
        strata.check_drafter("mtp", {})
        with self.assertRaisesRegex(ValueError, "ha usato MTP al posto di DFlash 2. poca memoria"):
            strata.check_drafter("dflash2", {"drafting": "mtp", "drafting_note": "poca memoria"})


class Check(unittest.TestCase):
    """Il controllo vero, con le risposte del motore finte."""

    def test_strata_checks_the_drafter_of_the_engine_that_is_on(self):
        with mock.patch.object(runner, "get", return_value={"engine": {"drafting": "mtp"}}):
            strata.check_running(mock.Mock(), {"drafter": "mtp"})
            with self.assertRaisesRegex(ValueError, "ha usato MTP al posto di DFlash 2"):
                strata.check_running(mock.Mock(), {"drafter": "dflash2"})
            with self.assertRaisesRegex(ValueError, "ha usato MTP"):
                strata.measure(mock.Mock(), {}, {}, {"drafter": "dflash2"}, None)


class Commands(unittest.TestCase):
    """Con che comando si misura: il programma vero e' sostituito, i suoi risultati sono quelli veri."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir, self.job = Path(self.tmp.name), mock.Mock(cancelled=False)

    def test_basalt(self):
        sample = json.loads((test_launch.FAKE.parent / "fixtures/bench-basalt.json").read_text(encoding="utf-8"))
        q = json.loads((test_launch.FAKE.parent / "fixtures/bench-basalt-qualita.json").read_text(encoding="utf-8"))["quality"]
        (self.dir / "riferimenti").mkdir()
        (self.dir / "riferimenti/ref_qwen4_35b_assistant.safetensors").touch()
        plan = {"argv": ["D:\\B\\bin\\basalt.exe", "serve", "--config", "c.json"]}
        with mock.patch.object(runner, "run", return_value=(0, "\ufeff" + json.dumps({**sample, "quality": q}), "")) as run:
            got = basalt.measure(self.job, {"model_id": "Qwen4-35B-A3B"}, plan, {"vision": True, "quality": True}, self.dir)
            argv = run.call_args[0][1]
            self.assertEqual((argv[0], argv[1:3]), ("D:\\B\\bin\\basalt-bench.exe", ["--config", "c.json"]))
            self.assertEqual((argv[argv.index("--vision") + 1][:1], argv[argv.index("-r") + 1], "--smoke" in argv), ("-", "3", True))  # senza valore: basalt-bench 0.10.0 rifiuta «dynamic»
            self.assertEqual(got["quality"]["top1"], 94.2)
            basalt.measure(self.job, {"model_id": "Mistral-5-Nano"}, plan, {"vision": False, "quality": True}, self.dir)
            self.assertFalse({"--vision", "--quality"} & set(run.call_args[0][1]))
        with mock.patch.object(runner, "run", return_value=(1, "", "carico\nerror: out of memory api_key=sk-segreto\n")), self.assertRaisesRegex(ValueError, "out of memory") as e:
            basalt.measure(self.job, {"model_id": "x"}, plan, {"vision": False, "quality": False}, self.dir)
        self.assertNotIn("segreto", str(e.exception))

    def test_nothing_started_by_a_command_survives_it(self):
        """Il comando muore da solo e lascia acceso un figlio che tiene aperti i tubi: Basalt fa cosi' con il motore."""
        child = "import subprocess,sys;p=subprocess.Popen([sys.executable,'-c','import time;time.sleep(25)']%s);print(p.pid,flush=True);sys.exit(4)"
        for quiet in ("", ",stdin=-3,stdout=-3,stderr=-3"):
            begin = time.monotonic()
            code, out, _ = runner.run(mock.Mock(cancelled=False), [sys.executable, "-c", child % quiet])
            self.assertEqual(code, 4)
            self.assertLess(time.monotonic() - begin, 8)
            time.sleep(0.3)
            self.assertIsNone(runner.born(int(out)), "il figlio è ancora acceso")

    def test_the_lines_of_strata_move_the_phases(self):
        def run(job, argv, env=None, line=None):
            for x in ("[1/22] warmup-1 (up to 9 tokens)", "[2/22] perf-1", "    completed: prompt", "[11/22] sanity-I1", "[12/22] sanity-I2"):
                line(x)
            return 1, "", "basta"
        with mock.patch.object(runner, "run", run), mock.patch.object(strata, "check_running"), self.assertRaises(ValueError):
            strata.measure(self.job, {}, {}, {}, self.dir)
        self.assertEqual([c.args for c in self.job.phase.call_args_list], [("Velocità", "1 su 10"), ("Velocità", "2 su 10"), ("Domande", "1 su 12"), ("Domande", "2 su 12")])

    def test_run_tells_every_line_as_it_comes(self):
        seen, begin = [], time.monotonic()
        code, out, err = runner.run(mock.Mock(cancelled=False), [sys.executable, "-u", "-c", "import sys,time;print('uno');print('due',file=sys.stderr);time.sleep(1);print('tre')"], line=lambda x: seen.append((x, time.monotonic() - begin)))
        self.assertEqual((code, out, err), (0, "uno\ntre\n", "due\n"))
        self.assertEqual({x for x, _ in seen}, {"uno", "due", "tre"})
        self.assertGreater(dict(seen)["tre"] - dict(seen)["uno"], 0.7)

    def test_run_stops_when_cancelled_and_after_the_limit(self):
        begin = time.monotonic()
        self.assertNotEqual(runner.run(self.job, [sys.executable, "-c", "import time;time.sleep(30)"], seconds=1)[0], 0)
        self.job.cancelled = True
        self.assertNotEqual(runner.run(self.job, [sys.executable, "-c", "import time;time.sleep(30)"])[0], 0)
        self.assertLess(time.monotonic() - begin, 10)
        self.assertEqual(basalt._run(mock.Mock(cancelled=False), [sys.executable, "-c", "import sys;print(1);sys.exit(5)"]), (5, "1"))  # un controllo che fallisce subito non e' superato
        self.assertEqual(runner.run(mock.Mock(cancelled=False), [sys.executable, "-c", "import sys;print(1);print(2,file=sys.stderr);sys.exit(5)"]), (5, "1\n", "2\n"))


class DrafterAssente(unittest.TestCase):
    def test_un_profilo_senza_file_del_drafter_prova_solo_senza(self):
        with tempfile.TemporaryDirectory() as d:
            p, rows = Path(d) / "strata-qwen4-35b-a3b-x.json", [{"key": "drafting", "value": "off"}]
            offered = lambda: [x["id"] for x in strata.choices({"version": "qwen4-35b-a3b-x", "path": str(p), "profile": json.loads(p.read_text())}, rows, {})["drafters"]]
            p.write_text(json.dumps({"model_name": "qwen4-35b-a3b-x", "args": []}))
            self.assertEqual(offered(), ["off"])
            (Path(d) / "mtp.strata").write_bytes(b"x")
            p.write_text(json.dumps({"model_name": "qwen4-35b-a3b-x", "args": ["--mtp", str(Path(d) / "mtp.strata")]}))
            self.assertEqual(offered(), ["mtp", "dflash2", "off"])


class PiuModelli(Base):
    """Una prova sola con modelli dei due motori: uno alla volta, ognuno con le sue combinazioni."""
    def app(self):
        self.fast = Bencher(alone=True)
        self.addCleanup(lambda: runner.kill(p) if (p := runner.owner(self.fast.PORT)) else None)
        app = super().app()
        app.engines["basalt"] = self.fast
        app.refresh()
        return app

    def ask(self, *more, **top):
        one = lambda engine, *drafters: {"engine": engine, "id": "a", "drafters": list(drafters), "contexts": [32768], "visions": [False]}
        return {"models": [one("basalt", "mtp", "off"), one("strata", "mtp"), *more], **top}

    def end(self, app):
        end = time.monotonic() + 40
        while app.job.state()["running"]:
            self.assertLess(time.monotonic(), end, app.job.state())
            time.sleep(0.05)
        return app.job.state()

    def test_one_after_the_other_each_with_its_drafters(self):
        app = self.app()
        self.assertEqual(app.bench(self.ask()), {"started": True})
        s = self.end(app)
        rows = history.load(self.dir / "data/history.json")
        self.assertEqual([(r["engine"], r["drafter"]) for r in rows], [("basalt", "mtp"), ("basalt", "off"), ("strata", "mtp")])
        self.assertIsNone(s["error"])
        self.assertIn("3 combinazioni su 3", s["text"])
        self.assertEqual(s["name"], "Prova di 2 modelli")
        self.assertEqual([[c["state"] for c in r["combos"]] for r in s["plan"]["runs"]], [["ok", "ok"], ["ok"]])
        first = s["plan"]["runs"][0]
        self.assertEqual((first["engine"], first["id"], first["name"], first["minutes"]), ("basalt", "a", "Finto", 3))
        self.assertEqual((first["combos"][0]["label"], first["combos"][0]["right"]), ("MTP, contesto 32K", 12))
        self.assertGreater(first["combos"][0]["speed"], 0)

    def test_the_page_can_follow_every_phase(self):
        app, seen = self.app(), []
        self.engine.during = lambda: seen.append(app.job.state())
        self.fast.during = lambda: seen.append(app.job.state())
        app.bench(self.ask())
        self.end(app)
        a, b = seen[0], seen[-1]
        self.assertEqual((a["engine"], b["engine"]), ("basalt", "strata"))
        self.assertEqual([p["name"] for p in a["plan"]["phases"]], ["Velocità", "Carica il modello", "Domande", "Testi del confronto"])
        self.assertEqual([(p["name"], p["state"]) for p in b["plan"]["phases"]], [("Carica il modello", "ok"), ("Velocità", "run"), ("Domande", "wait"), ("Testi del confronto", "wait")])
        self.assertEqual([[c["state"] for c in r["combos"]] for r in b["plan"]["runs"]], [["ok", "ok"], ["run"]])
        self.assertLessEqual(b["plan"]["begun"], time.time())

    def test_the_next_one_is_shown_while_the_card_gets_free(self):
        app, seen = self.app(), []
        app._settled = lambda: seen.append([c["state"] for r in app.job.state()["plan"]["runs"] for c in r["combos"]]) or app.read_hw()
        app.bench(self.ask())
        self.end(app)
        self.assertTrue(seen)
        for states in seen:
            self.assertIn("run", states)

    def test_a_model_can_be_skipped_without_losing_the_others(self):
        app = self.app()
        self.fast.during = lambda: app.skip({"run": 0})
        app.bench(self.ask())
        s = self.end(app)
        self.assertEqual([r["engine"] for r in history.load(self.dir / "data/history.json")], ["strata"])
        self.assertIsNone(s["error"])
        self.assertEqual([[c["state"] for c in r["combos"]] for r in s["plan"]["runs"]], [["skip", "skip"], ["ok"]])
        self.assertIn("1 combinazione su 3", s["text"])

    def test_skipping_the_last_one_is_not_a_cancelled_job_and_a_late_click_does_nothing(self):
        app = self.app()
        self.engine.during = lambda: (app.skip({"run": 0}), app.skip({"run": 1}))
        app.bench(self.ask())
        s = self.end(app)
        self.assertEqual(([[c["state"] for c in r["combos"]] for r in s["plan"]["runs"]], s["error"]), ([["ok", "ok"], ["skip"]], None))

    def test_cancel_stops_every_model(self):
        app = self.app()
        self.fast.during = lambda: (app.skip({"run": 0}), app.cancel({}))
        app.bench(self.ask())
        s = self.end(app)
        self.assertEqual((s["error"], history.load(self.dir / "data/history.json")), ("annullato", []))
        self.assertEqual([[c["state"] for c in r["combos"]] for r in s["plan"]["runs"]], [["skip", "skip"], ["skip"]])

    def test_one_that_fails_leaves_the_others(self):
        app = self.app()
        self.fast.fail = {"mtp": "memoria finita", "off": "memoria finita"}
        app.bench(self.ask())
        s = self.end(app)
        self.assertIsNone(s["error"])
        self.assertIn("memoria finita", s["text"])
        self.assertEqual([[c["state"] for c in r["combos"]] for r in s["plan"]["runs"]], [["no", "no"], ["ok"]])
        self.assertIn("memoria finita", s["plan"]["runs"][0]["combos"][0]["why"])

    def test_wrong_requests_start_nothing(self):
        app = self.app()
        for bad in ({"models": []}, {"models": "a"}, {"models": [1]}, self.ask({"engine": "strata", "id": "a", "drafters": ["mtp"], "contexts": [32768], "visions": [False]}),
                    self.ask({"engine": "strata", "id": "z", "drafters": ["mtp"], "contexts": [32768], "visions": [False]}), {"models": [{"engine": "strata", "id": "a", "drafters": ["x"], "contexts": [32768], "visions": [False]}]}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                app.bench(bad)
        self.assertFalse(app.job.state()["running"])


if __name__ == "__main__":
    unittest.main()
