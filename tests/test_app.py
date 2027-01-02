import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import launcher

HW = {"gpu": "RTX 5090 Laptop", "vram_gib": 15.9, "vram_used_gib": 1, "watt": 175, "ram_gib": 31.8, "ram_used_gib": 9, "disks": {"C:": {"free_gib": 88, "total_gib": 900}}}


class FakeEngine:
    PORT = 1

    def __init__(self, models):
        self.models, self.seen = models, []

    def version(self):
        return "1.0"

    def list_models(self, hw, remote):
        self.seen.append(remote)
        return [dict(m) for m in self.models]

    def params(self, model, saved):
        return [{"key": "kv", "default": "fp16", "recommended": "int8", "value": saved.get("kv") or "int8"}]


def model(id, model_id="Qwen4-35B-A3B", path="x"):
    return {"id": id, "model_id": model_id, "path": path, "name": id, "profile": {"api_key": "sk-segreto"}, "fit": {"v": "ok"}}


class AppTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.old = self.dir / "engine-launcher-params.json"

    def app(self, scan=None, **engines):
        engines = engines or {"basalt": FakeEngine([model("a/q/NVFP4")]), "strata": FakeEngine([])}
        return launcher.App(data=self.dir / "data", engines=engines, read_hw=lambda: HW, old_params=self.old, codex=self.dir / "config.toml", opencode=self.dir / "opencode",
                            scan=scan or (lambda user, cache, follow: {"rows": [], "checked_at": "2026-12-22T12:00:00+00:00", "errors": [], "authors": ["x"]}))

    def finish(self, app):
        for _ in range(300):
            if not app.job.state()["running"]:
                return
            time.sleep(0.01)
        self.fail("controllo mai finito")

    def test_state_has_both_engines_and_no_profile_contents(self):
        s = self.app().state({})
        self.assertEqual(set(s["engines"]), {"basalt", "strata"})
        self.assertEqual(s["engines"]["basalt"]["models"][0]["id"], "a/q/NVFP4")
        self.assertNotIn("segreto", json.dumps(s))

    def test_the_engine_folder_can_move_and_is_remembered(self):
        class Movable(FakeEngine):
            def __init__(self, root):
                super().__init__([])
                self.FOLDERS = []
                self.move(root)

            def move(self, folder):
                self.root, self.MODELS_DIR = Path(folder), Path(folder) / "models"

            def lacks(self, folder):
                return None if (Path(folder) / "version.txt").is_file() else "qui non c'è"

            def settle(self, folder):
                return Path(folder)

            def home(self):
                return {"path": str(self.root), "problem": self.lacks(self.root)}

        old, new = self.dir / "vecchia", self.dir / "nuova"
        for d in (old, new):
            (d / "models").mkdir(parents=True)
            (d / "version.txt").write_text("1")
        disks = mock.patch.dict(HW, {"disks": {self.dir.drive.upper(): {"free_gib": 88, "total_gib": 900}}})
        disks.start()
        self.addCleanup(disks.stop)
        engine = Movable(old)
        app = self.app(basalt=engine, strata=FakeEngine([]))
        with self.assertRaisesRegex(ValueError, "qui non c'è"):
            app.move_engine({"engine": "basalt", "folder": str(self.dir)})
        self.assertEqual(engine.root, old)
        app.move_engine({"engine": "basalt", "folder": str(new)})
        self.assertEqual(app.state({})["engines"]["basalt"]["home"], {"path": str(new), "problem": None, "auto": False})
        self.assertEqual((engine.FOLDERS, app.state({})["engines"]["basalt"]["folder"]), ([], str(new / "models")))
        again = Movable(old)
        self.app(basalt=again, strata=FakeEngine([]))
        self.assertEqual(again.root, new)
        # i modelli rimasti dov'erano si leggono ancora, ma i prossimi vanno nella cartella nuova
        (new / "models/a.basalt").write_text("x")
        app.move_engine({"engine": "basalt", "folder": str(old)})
        self.assertEqual(engine.FOLDERS, [old / "models", new / "models"])

    def lost(self, here, usual="solita"):
        class Lost(FakeEngine):
            FOLDERS, searched = [], 0

            def move(self, folder):
                self.root, self.MODELS_DIR = Path(folder), Path(folder) / "models"

            def lacks(self, folder):
                return None if Path(folder) == self.here else "qui non c'è"

            def settle(self, folder):
                return Path(folder)

            def home(self):
                return {"path": str(self.root), "problem": self.lacks(self.root)}

            def search(self, disks):
                self.searched += 1
                return self.here

        e = Lost([])
        e.move(self.dir / usual)
        e.here = here
        return e

    def test_an_engine_on_a_detached_disk_is_not_replaced(self):
        usual, other = self.dir / "solita", self.dir / "vecchia copia"
        here = {self.dir.drive.upper(): {"free_gib": 88, "total_gib": 900}}
        with mock.patch.dict(HW, {"disks": here}):
            self.app(basalt=self.lost(usual), strata=FakeEngine([]))  # vista li' una volta
        with mock.patch.dict(HW, {"disks": {}}):
            e = self.lost(other)
            self.app(basalt=e, strata=FakeEngine([]))
        self.assertEqual((e.root, e.searched), (usual, 0))
        with mock.patch.dict(HW, {"disks": here}):  # il disco c'e', il motore no: spostato
            e = self.lost(other)
            self.app(basalt=e, strata=FakeEngine([]))
        self.assertEqual(e.root, other)

    def test_settings_locked_at_start_are_not_rewritten(self):
        file = self.dir / "data/settings.json"
        file.parent.mkdir(exist_ok=True)
        saved = json.dumps({"hf_user": "qualcuno", "seen": "1.9", "homes": {"basalt": str(self.dir / "mia")}})
        file.write_text(saved)
        read, path = Path.read_bytes, Path.read_text
        locked = lambda real: lambda p, *a, **k: (_ for _ in ()).throw(PermissionError("occupato")) if p == file else real(p, *a, **k)
        with mock.patch.object(Path, "read_bytes", locked(read)), mock.patch.object(Path, "read_text", locked(path)):
            app = self.app(basalt=self.lost(self.dir / "altra"), strata=FakeEngine([]))
        app.reread({})
        self.assertEqual(file.read_text(), saved)

    def test_strange_engine_settings_do_not_stop_the_launcher(self):
        (self.dir / "data").mkdir(exist_ok=True)
        for homes, auto in ((None, None), ({"basalt": None}, "basalt"), ({"basalt": str(self.dir / "a")}, None), ([], {})):
            (self.dir / "data/settings.json").write_text(json.dumps({"homes": homes, "auto": auto}))
            self.app(basalt=self.lost(self.dir / "altra"), strata=FakeEngine([]))

    def test_a_job_started_during_the_search_keeps_its_folder(self):
        e = self.lost(None)
        app = self.app(basalt=e, strata=FakeEngine([]))
        e.here = self.dir / "trovata"
        with mock.patch.object(app.job, "state", side_effect=[{"running": False}, {"running": True}, {"running": True}]), self.assertRaisesRegex(ValueError, "altro lavoro"):
            app.move_engine({"engine": "basalt", "search": True})
        self.assertEqual(e.root, self.dir / "solita")

    def test_a_missing_engine_is_searched_unless_the_folder_was_chosen(self):
        lost, state = self.lost, lambda app: app.state({})["engines"]["basalt"]["home"]
        disks = mock.patch.dict(HW, {"disks": {self.dir.drive.upper(): {"free_gib": 88, "total_gib": 900}}})
        disks.start()
        self.addCleanup(disks.stop)
        e = lost(None)
        app = self.app(basalt=e, strata=FakeEngine([]))
        self.assertEqual(state(app), {"path": str(self.dir / "solita"), "problem": "qui non c'è", "auto": False})
        with self.assertRaisesRegex(ValueError, "non l'ho trovato"):
            app.move_engine({"engine": "basalt", "search": True})
        e.here = self.dir / "trovata"  # estratto mentre il launcher e' aperto
        app.reread({})
        self.assertEqual(state(app), {"path": str(e.here), "problem": None, "auto": True})
        # al prossimo avvio e' ancora li' e non si cerca
        again = lost(e.here)
        self.assertEqual((state(self.app(basalt=again, strata=FakeEngine([])))["auto"], again.searched), (True, 0))
        # le impostazioni non si scrivono: il launcher si apre lo stesso
        with mock.patch.object(launcher.App, "_move", side_effect=PermissionError("occupato")):
            self.assertTrue(state(self.app(basalt=lost(self.dir / "altrove"), strata=FakeEngine([])))["problem"])
        # spostata: si cerca di nuovo
        again = lost(self.dir / "altrove")
        app = self.app(basalt=again, strata=FakeEngine([]))
        self.assertEqual(state(app)["path"], str(self.dir / "altrove"))
        # scelta a mano: non si cambia da sola, ma il tasto la cerca
        with mock.patch.dict(HW, {"disks": {self.dir.drive.upper(): {"free_gib": 88, "total_gib": 900}}}):
            app.move_engine({"engine": "basalt", "folder": f'"{self.dir / "altrove"}"'})  # «Copia come percorso» mette le virgolette
        again = lost(self.dir / "terza")
        app = self.app(basalt=again, strata=FakeEngine([]))
        self.assertEqual((state(app)["path"], state(app)["problem"], again.searched), (str(self.dir / "altrove"), "qui non c'è", 0))
        app.move_engine({"engine": "basalt", "search": True})
        self.assertEqual(state(app), {"path": str(self.dir / "terza"), "problem": None, "auto": True})

    def test_a_half_download_is_not_lost_and_a_failed_save_moves_nothing(self):
        old, new = self.dir / "vecchia", self.dir / "nuova"
        for d in (old, new):
            (d / "models").mkdir(parents=True)
        (old / "models/a.basalt.12345678.part").write_text("x")
        engine = FakeEngine([])
        engine.FOLDERS, engine.settle, engine.lacks, engine.home = [], Path, lambda folder: None, lambda: {"path": str(engine.root), "problem": None}
        engine.move = lambda folder: vars(engine).update(root=Path(folder), MODELS_DIR=Path(folder) / "models")
        engine.move(old)
        app = self.app(basalt=engine, strata=FakeEngine([]))
        with mock.patch.dict(HW, {"disks": {self.dir.drive.upper(): {"free_gib": 88, "total_gib": 900}}}):
            with mock.patch.object(launcher, "write_json", side_effect=PermissionError("occupato")), self.assertRaises(PermissionError):
                app.move_engine({"engine": "basalt", "folder": str(new)})
            self.assertEqual((engine.root, engine.FOLDERS), (old, []))
            app.move_engine({"engine": "basalt", "folder": str(new)})
        self.assertEqual(engine.FOLDERS, [new / "models", old / "models"])

    def test_one_broken_engine_does_not_hide_the_other(self):
        class Broken(FakeEngine):
            def list_models(self, hw, remote):
                raise RuntimeError("cartella illeggibile")
        s = self.app(basalt=Broken([]), strata=FakeEngine([model("s")])).state({})
        self.assertEqual(s["engines"]["basalt"]["error"], "cartella illeggibile")
        self.assertEqual(len(s["engines"]["strata"]["models"]), 1)

    def test_save_and_reset_a_parameter(self):
        app = self.app()
        app.save({"engine": "basalt", "id": "a/q/NVFP4", "values": {"kv": "nvfp4"}})
        self.assertEqual(app.params({"engine": "basalt", "id": "a/q/NVFP4"})["params"][0]["value"], "nvfp4")
        self.assertEqual(self.app().params({"engine": "basalt", "id": "a/q/NVFP4"})["params"][0]["value"], "nvfp4")
        app.save({"engine": "basalt", "id": "a/q/NVFP4", "values": {"kv": None}})
        self.assertEqual(app.params({"engine": "basalt", "id": "a/q/NVFP4"})["params"][0]["value"], "int8")

    def test_save_refuses_what_the_model_does_not_have(self):
        app = self.app()
        with self.assertRaises(ValueError):
            app.save({"engine": "basalt", "id": "a/q/NVFP4", "values": {"--porta": "1"}})
        with self.assertRaises(ValueError):
            app.save({"engine": "basalt", "id": "mai visto", "values": {"kv": "1"}})
        with self.assertRaises(ValueError):
            app.save({"engine": "basalt", "id": "a/q/NVFP4", "values": {"kv": "a b\nc"}})

    def test_first_start_imports_the_old_launcher_values_read_only(self):
        self.old.write_text(json.dumps({"basalt|Qwen4-35B-A3B": {"kv": "fp16"}, "basalt|Mistral 5 Nano": {"kv": "int8"}}), encoding="utf-8-sig")
        before = self.old.read_bytes()
        app = self.app(basalt=FakeEngine([model("a/q/NVFP4"), model("a/m/MX", "Mistral-5-Nano")]), strata=FakeEngine([]))
        self.assertEqual(app.params({"engine": "basalt", "id": "a/q/NVFP4"})["params"][0]["value"], "fp16")
        self.assertEqual(app.params({"engine": "basalt", "id": "a/m/MX"})["params"][0]["value"], "int8")
        self.assertEqual(self.old.read_bytes(), before)

    def test_changing_one_version_leaves_the_others_alone(self):
        self.old.write_text(json.dumps({"basalt|Qwen4-35B-A3B": {"kv": "fp16"}}), encoding="utf-8")
        app = self.app(basalt=FakeEngine([model("uno"), model("due")]), strata=FakeEngine([]))
        app.save({"engine": "basalt", "id": "uno", "values": {"kv": "nvfp4"}})
        got = [app.params({"engine": "basalt", "id": i})["params"][0]["value"] for i in ("uno", "due")]
        self.assertEqual(got, ["nvfp4", "fp16"])

    def test_reset_of_an_imported_value_stays_reset(self):
        self.old.write_text(json.dumps({"basalt|Qwen4-35B-A3B": {"kv": "fp16"}}), encoding="utf-8")
        app = self.app()
        app.save({"engine": "basalt", "id": "a/q/NVFP4", "values": {"kv": None}})
        self.assertEqual(self.app().params({"engine": "basalt", "id": "a/q/NVFP4"})["params"][0]["value"], "int8")

    def test_scan_runs_in_the_background_and_updates_the_list(self):
        e = FakeEngine([])

        def scan(user, cache, follow):  # come hf.scan: salva l'elenco e restituisce anche gli errori
            self.assertEqual(user, "")  # nessun utente finche' non lo scrive chi usa il launcher
            got = {"rows": [{"engine": "basalt"}], "checked_at": "2026-12-22T13:00:00+00:00", "authors": [], "seen": {}}
            cache.write_text(json.dumps(got), encoding="utf-8")
            return {**got, "errors": ["x: rete"]}
        app = self.app(scan=scan, basalt=e, strata=FakeEngine([]))
        self.assertTrue(app.start_scan({})["started"])
        self.finish(app)
        s = app.state({})
        self.assertEqual((s["checked_at"], s["errors"]), ("2026-12-22T13:00:00+00:00", ["x: rete"]))
        self.assertEqual(e.seen[-1], [{"engine": "basalt"}])

    def test_catalog_failure_is_reported_and_the_scan_goes_on(self):
        class Offline(FakeEngine):
            def fetch_catalog(self, folder):
                raise OSError("rete assente")
        app = self.app(basalt=Offline([model("a")]), strata=FakeEngine([]))
        app.start_scan({})
        self.finish(app)
        s = app.state({})
        self.assertEqual(s["errors"], ["catalogo basalt: rete assente"])
        self.assertEqual(len(s["engines"]["basalt"]["models"]), 1)

    def test_values_follow_the_file_even_when_its_repository_is_unknown(self):
        online, offline = {**model("jesdga/repo/F1"), "version": "F1"}, {**model("solo sul PC/F1"), "version": "F1"}
        self.app(basalt=FakeEngine([online]), strata=FakeEngine([])).save({"engine": "basalt", "id": online["id"], "values": {"kv": "nvfp4"}})
        app = self.app(basalt=FakeEngine([offline]), strata=FakeEngine([]))
        self.assertEqual(app.params({"engine": "basalt", "id": offline["id"]})["params"][0]["value"], "nvfp4")

    def test_damaged_saved_values_are_set_aside(self):
        (self.dir / "data").mkdir()
        for text in ("{rotto", "[1]", '{"basalt|x": 3}'):
            (self.dir / "data/params.json").write_text(text, encoding="utf-8")
            app = self.app()
            app.save({"engine": "basalt", "id": "a/q/NVFP4", "values": {"kv": "nvfp4"}})
            self.assertEqual((self.dir / "data/params-rovinato.json").read_text(encoding="utf-8"), text)

    def test_a_failed_write_changes_nothing(self):
        app = self.app()
        app.params_file = self.dir / "non esiste" / "params.json"
        with self.assertRaises(OSError):
            app.save({"engine": "basalt", "id": "a/q/NVFP4", "values": {"kv": "nvfp4"}})
        self.assertEqual(app.params({"engine": "basalt", "id": "a/q/NVFP4"})["params"][0]["value"], "int8")

    def test_a_number_stays_a_number(self):
        class Numbers(FakeEngine):
            def params(self, model, saved):
                return [{"key": k, "type": "num", "default": d, "value": d} for k, d in (("max-context", "8192"), ("reserve", "deciso dal modello"), ("cache", "auto"))]
        app = self.app(basalt=Numbers([model("a")]), strata=FakeEngine([]))
        for key in ("max-context", "reserve"):
            with self.assertRaises(ValueError):
                app.save({"engine": "basalt", "id": "a", "values": {key: "ciao"}})
            app.save({"engine": "basalt", "id": "a", "values": {key: "4096"}})
            app.save({"engine": "basalt", "id": "a", "values": {key: "default"}})
        app.save({"engine": "basalt", "id": "a", "values": {"cache": "piena"}})

    def test_a_word_among_the_choices_is_good_even_when_the_value_is_a_number(self):
        engine = FakeEngine([model("a")])
        row = {"key": "expert-cache", "type": "num", "value": "0", "options": ["auto", "host"], "default": "deciso da Basalt"}
        engine.params = lambda m, saved: [{**row, "value": saved.get("expert-cache", "0")}]
        app = self.app(basalt=engine, strata=FakeEngine([]))
        for value in ("auto", "host", "120", "-1"):
            got = app.save({"engine": "basalt", "id": "a", "values": {"expert-cache": value}})
            self.assertEqual(got["params"][0]["value"], value)
        with self.assertRaises(ValueError):
            app.save({"engine": "basalt", "id": "a", "values": {"expert-cache": "tanti"}})

    def test_strange_catalog_does_not_stop_the_scan(self):
        class Strange(FakeEngine):
            def fetch_catalog(self, folder):
                raise KeyError("models")
        app = self.app(basalt=Strange([model("a")]), strata=FakeEngine([]))
        app.start_scan({})
        self.finish(app)
        self.assertIsNone(app.job.state()["error"])
        self.assertEqual(len(app.state({})["errors"]), 1)

    # ---------- adattamento ai cambiamenti ----------

    def test_check_is_due_after_the_chosen_days(self):
        from datetime import datetime, timedelta, timezone
        now = datetime(2026, 12, 22, tzinfo=timezone.utc)
        ago = lambda **k: (now - timedelta(**k)).isoformat()
        for checked, days, due in ((None, 7, True), (ago(days=6), 7, False), (ago(days=7), 7, True), (ago(hours=25), 1, True), (ago(days=400), 0, False), ("rotto", 7, True)):
            self.assertEqual(launcher.check_due(now, checked, days), due, (checked, days))

    def test_interval_is_weekly_until_changed_and_is_remembered(self):
        app = self.app()
        self.assertEqual(app.state({})["settings"]["check_days"], 7)
        app.set_settings({"check_days": 1})
        self.assertEqual(self.app().state({})["settings"]["check_days"], 1)
        for bad in (-1, 3.5, "7", None, 9999, True):
            with self.assertRaises(ValueError):
                app.set_settings({"check_days": bad})

    def test_periodic_check_starts_by_itself_and_does_not_insist_offline(self):
        calls = []

        def offline(user, cache, follow):
            calls.append(1)
            return {"errors": ["rete"]}
        app = self.app(scan=offline)
        app.watch()
        self.finish(app)
        app.watch()
        self.finish(app)
        self.assertEqual(len(calls), 1)

    def test_periodic_check_off_never_starts(self):
        calls = []
        app = self.app(scan=lambda *a: calls.append(1))
        app.set_settings({"check_days": 0})
        app.watch()
        self.finish(app)
        self.assertEqual(calls, [])

    def test_a_file_that_changes_updates_the_list_when_it_stops_growing(self):
        e = FakeEngine([])
        f = self.dir / "modello.basalt"
        e.watched = lambda: [f]
        app = self.app(basalt=e, strata=FakeEngine([]))
        app.set_settings({"check_days": 0})
        app.watch()
        before, rev = len(e.seen), app.live({})["revision"]
        for size in (1, 2):  # sta ancora scaricando
            f.write_bytes(b"x" * size)
            app.watch()
        self.assertEqual(len(e.seen), before)
        app.watch()
        self.assertEqual(len(e.seen), before + 1)
        self.assertNotEqual(app.live({})["revision"], rev)
        app.watch()
        self.assertEqual(len(e.seen), before + 1)

    def test_files_left_behind_and_deleted_by_hand_leave_the_list(self):
        left, e = self.dir / "resto.gguf", FakeEngine([])
        left.write_bytes(b"x")
        e.list_models = lambda *a, **k: [{"id": "a", "engine": "strata", "repo": "x/a", "path": None, "fit": {"v": "ok"}}] if left.exists() else []
        e.leftover = lambda m: [left] if left.exists() else []
        app = self.app(basalt=FakeEngine([]), strata=e)
        app.set_settings({"check_days": 0})
        app.watch()
        rev = app.live({})["revision"]
        left.write_bytes(b"xx")  # un download che cresce non fa rileggere niente
        app.watch()
        app.watch()
        self.assertEqual((app.live({})["revision"], len(app.found["strata"]["models"])), (rev, 1))
        left.unlink()
        for _ in range(4):
            app.watch()
        self.assertEqual((app.live({})["revision"], app.found["strata"]["models"]), (rev + 1, []))  # una rilettura sola

    def test_a_new_engine_version_is_noticed_and_told(self):
        e = FakeEngine([])
        f = self.dir / "version.txt"
        f.write_text("1.0")
        e.watched, e.version = lambda: [f], lambda: f.read_text()
        app = self.app(basalt=e, strata=FakeEngine([]))
        app.set_settings({"check_days": 0})
        app.watch()
        f.write_text("2.0.1")
        app.watch()
        app.watch()
        s = app.state({})
        self.assertEqual(s["engines"]["basalt"]["version"], "2.0.1")
        self.assertIn("Basalt, versione: 1.0 → 2.0.1", [c["text"] for c in s["changes"]])

    def test_a_different_card_recalculates_everything(self):
        e, card = FakeEngine([]), dict(HW)
        app = launcher.App(data=self.dir / "data", engines={"basalt": e}, read_hw=lambda: card, old_params=self.old, codex=self.dir / "c", opencode=self.dir / "opencode", scan=lambda *a: {"errors": []})
        app.set_settings({"check_days": 0})
        app.watch()
        n = len(e.seen)
        card["vram_used_gib"] = 9  # usare la scheda non e' un cambiamento
        app.watch(), app.watch()
        self.assertEqual(len(e.seen), n)
        card.update(gpu="RTX 6090", vram_gib=32)
        app.watch(), app.watch()
        self.assertEqual(len(e.seen), n + 1)
        card.update(gpu=None, vram_gib=None)  # nvidia-smi che non risponde una volta non e' una scheda tolta
        app.watch(), app.watch()
        self.assertEqual(len(e.seen), n + 1)

    def test_engine_update_is_offered_only_while_it_is_newer(self):
        e = FakeEngine([])
        e.check_update = lambda: {"latest": "1.1"}
        app = self.app(basalt=e, strata=FakeEngine([]))
        app.start_scan({})
        self.finish(app)
        self.assertEqual(app.state({})["engines"]["basalt"]["update"]["latest"], "1.1")
        app.versions["basalt"] = "1.10"
        self.assertIsNone(app.state({})["engines"]["basalt"]["update"])
        self.assertIsNone(app.state({})["engines"]["strata"]["update"])

    def test_the_notes_of_an_update_are_shown_until_it_changes(self):
        e = FakeEngine([model("Qwen4 35B"), {**model("Mistral 5 Nano"), "path": None}])
        e.check_update = lambda: {"latest": "1.1"}
        point = {"title": "Qwen4 is faster", "text": "", "section": "", "warn": False, "here": True}
        e.news = lambda update, installed: {"releases": [{"version": update["latest"], "date": None, "page": "p", "points": [point]}], "params": [], "gone": []}
        app = self.app(basalt=e, strata=FakeEngine([]))
        self.assertIsNone(app.state({})["engines"]["basalt"]["news"])
        app.start_scan({})
        self.finish(app)
        got = app.state({})["engines"]["basalt"]["news"]
        self.assertEqual([(r["names"], r["titles"]) for r in got["rows"]], [(["Qwen4 35B"], ["Qwen4 is faster"])])
        app.versions["basalt"] = "1.0.5"  # aggiornato a mano: il confronto era con un'altra versione
        self.assertIsNone(app.state({})["engines"]["basalt"]["news"])
        again = self.app(basalt=e, strata=FakeEngine([]))
        self.assertEqual(again.state({})["engines"]["basalt"]["news"], got)
        e.check_update = lambda: {"latest": "1.2"}
        e.news = mock.Mock(side_effect=OSError("senza rete"))
        again.start_scan({})
        self.finish(again)
        s = again.state({})
        self.assertEqual((s["engines"]["basalt"]["update"]["latest"], s["engines"]["basalt"]["news"]), ("1.2", None))  # l'aggiornamento resta offerto
        self.assertIn("note basalt: senza rete", s["errors"])
        again.notes = {"basalt": {"for": ["1.0", "1.2"], "releases": "rotto"}}
        self.assertIsNone(again.state({})["engines"]["basalt"]["news"])

    def test_codex_model_is_read_only(self):
        (self.dir / "config.toml").write_text('model = "qwen4-pi"\n[x]\nmodel = "altro"\n', encoding="utf-8")
        self.assertEqual(self.app().live({})["codex"]["model"], "qwen4-pi")
        (self.dir / "config.toml").write_text("rotto = [", encoding="utf-8")
        self.assertIsNone(self.app().live({})["codex"]["model"])

    def test_live(self):
        live = self.app().live({})
        self.assertEqual((live["hw"]["vram_used_gib"], live["on"]), (1, {"basalt": None, "strata": None}))


    def test_a_new_install_has_no_measures_of_other_people(self):
        s = self.app().state({})
        self.assertEqual((s["history"], s["ssd"]), ([], {}))

    def test_hugging_face_user_is_chosen_in_the_page(self):
        asked = []

        def scan(user, cache, follow):
            asked.append(user)
            return {"rows": [], "checked_at": "2026-12-22T13:00:00+00:00", "authors": [], "seen": {}, "errors": []}
        app = self.app(scan=scan, basalt=FakeEngine([]), strata=FakeEngine([]))
        self.assertEqual(app.state({})["settings"]["hf_user"], "")
        app.set_settings({"hf_user": " qualcuno-1 "})
        self.finish(app)
        self.assertEqual(asked, ["qualcuno-1"])  # si rilegge subito
        app.set_settings({"check_days": 1})
        self.finish(app)
        self.assertEqual(asked, ["qualcuno-1"])
        for bad in ("a/b", "a b", "../x", "x" * 97, 3, None, ["a"]):
            with self.assertRaisesRegex(ValueError, "utente"):
                app.set_settings({"hf_user": bad})
        self.assertEqual(self.app().state({})["settings"]["hf_user"], "qualcuno-1")

    def test_hugging_face_user_changed_during_another_job_is_read_afterwards(self):
        asked, go = [], threading.Event()
        self.addCleanup(go.set)
        def scan(user, cache, follow):
            asked.append(user)
            return {"rows": [], "checked_at": "2026-12-22T13:00:00+00:00", "authors": [], "seen": {}, "errors": []}
        app = self.app(scan=scan, basalt=FakeEngine([]), strata=FakeEngine([]))
        app.set_settings({"check_days": 0})
        app.job.start("Altro", lambda job: go.wait(5))
        app.set_settings({"hf_user": "qualcuno"})
        app.watch()
        self.assertEqual(asked, [])
        go.set()
        self.finish(app)
        app.watch()
        self.finish(app)
        self.assertEqual(asked, ["qualcuno"])
        app.watch()
        self.finish(app)
        self.assertEqual(asked, ["qualcuno"])

    def followed(self):
        """Un launcher con i modelli di due profili, uno anche sul PC, e l'elenco di quello che e' stato chiesto a Hugging Face."""
        asked, repo = [], lambda author, path=None: {**model(f"{author}/Q-GGUF/Q-IQ3"), "path": path, "author": author, "repo": f"{author}/Q-GGUF"}
        rows = [{"repo": f"{a}/Q-GGUF", "author": a, "version": "Q-IQ3", "engine": "basalt", "base": "Qwen/Q", "files": [{"path": "q", "bytes": 1, "sha256": "a"}]} for a in ("uno", "due")]
        got = {"rows": rows, "checked_at": "2026-12-22T13:00:00+00:00", "authors": ["jesdga", "strata-engine", "uno", "due"], "seen": {},
               "hidden": [{"repo": "due/MLX", "author": "due", "base": "Qwen/Q", "kind": "MLX"}]}

        def scan(user, cache, follow):
            asked.append(list(follow))
            launcher.write_json(cache, got)
            return {**got, "errors": []}
        e = FakeEngine([repo("uno"), repo("due"), {**repo("due", "x"), "id": "due/Q-GGUF/Q-IQ4"}])
        app = self.app(scan=scan, basalt=e, strata=FakeEngine([]))
        app.start_scan({})
        self.finish(app)
        return app, asked

    def names(self, app):
        return [m["id"] for m in app.state({})["engines"]["basalt"]["models"]]

    def test_a_pack_the_engine_declares_is_read_wherever_it_is(self):
        asked = []

        def scan(user, cache, follow):
            asked.append(list(follow))
            return {"errors": []}
        e = FakeEngine([])
        e.declared = lambda folder: ["altri/ERNIE-Basalt", "jesdga/Q-Basalt"]
        app = self.app(scan=scan, basalt=e, strata=FakeEngine([]))
        app.start_scan({})
        self.finish(app)
        self.assertEqual(asked, [["altri/ERNIE-Basalt", "jesdga/Q-Basalt"]])

    def test_following_a_profile_from_the_launcher(self):
        app, asked = self.followed()
        for typed, name in (("ukisai", "ukisai"), (" https://huggingface.co/ukisai/Swift-GGUF/tree/main ", "ukisai/Swift-GGUF"), ("huggingface.co/altro/", "altro")):
            app.follow({"name": typed, "on": True})
            self.finish(app)
            self.assertIn(name, asked[-1])
        app.follow({"name": "UkisAI", "on": True})  # maiuscole diverse: lo stesso profilo
        self.finish(app)
        self.assertEqual(asked[-1], ["altro", "UkisAI"])  # il profilo comprende i suoi repository
        for bad in ("", "a b", "../x", "a/../b", "x" * 97, 3, None, ["a"]):
            with self.assertRaisesRegex(ValueError, "profilo"):
                app.follow({"name": bad, "on": True})
        self.assertEqual(self.app().settings["follow"], ["altro", "UkisAI"])

    def test_no_longer_followed_leaves_only_what_is_on_the_pc(self):
        app, asked = self.followed()
        n = len(asked)
        app.follow({"name": "due", "on": False})
        self.assertEqual(self.names(app), ["uno/Q-GGUF/Q-IQ3", "due/Q-GGUF/Q-IQ4"])  # subito, senza rete
        s = app.state({})
        self.assertEqual((s["authors"], s["hidden"], len(asked)), (["jesdga", "strata-engine", "uno"], [], n))
        app.start_scan({})
        self.finish(app)
        self.assertEqual(asked[-1], ["due/Q-GGUF"])  # il repository di un file sul PC si legge ancora
        app.follow({"name": "due", "on": True})
        self.finish(app)
        self.assertEqual((len(self.names(app)), len(app.state({})["hidden"])), (3, 1))
        with self.assertRaisesRegex(ValueError, "cataloghi"):
            app.follow({"name": "jesdga", "on": False})

    def test_following_and_leaving_do_not_fill_the_list_of_changes(self):
        app, _ = self.followed()
        app.follow({"name": "due", "on": False})
        app.follow({"name": "due", "on": True})
        self.finish(app)
        self.assertEqual([c["text"] for c in app.state({})["changes"] if "Hugging" in c["text"]], [])

    def test_from_one_repository_to_the_whole_profile_and_back_nothing_is_news(self):
        def rows(*names):
            return [{"repo": f"due/{n}", "author": "due", "version": "v", "engine": "basalt", "base": "", "files": [{"path": "q", "bytes": 1, "sha256": "a"}]} for n in names]

        def scan(user, cache, follow):
            whole = "due" in follow
            got = {"rows": rows("A", "B", *new) if whole else rows("A"), "checked_at": "2026-12-22T13:00:00+00:00", "authors": ["jesdga", *(["due"] if whole else [])], "seen": {}, "hidden": []}
            launcher.write_json(cache, got)
            return {**got, "errors": []}
        new, app = [], self.app(scan=scan, basalt=FakeEngine([]), strata=FakeEngine([]))
        said = lambda: [c["text"] for c in app.state({})["changes"] if "Hugging" in c["text"]]
        for name, on in (("due/A", True), ("due", True), ("due", False), ("due/A", True), ("due", True)):
            app.follow({"name": name, "on": on})
            self.finish(app)
            self.assertEqual(said(), [], (name, on))
        new.append("C")
        app.start_scan({}), self.finish(app)
        self.assertEqual(said(), ["Hugging Face: due, C/v: nuovo"])

    def test_two_ticks_close_together_are_both_kept(self):
        app, _ = self.followed()
        with app.lock:  # la pagina sta leggendo lo stato mentre arrivano le due spunte
            ticks = [threading.Thread(target=app.choose, args=({"id": f"{a}/Q-GGUF/Q-IQ3", "on": True},)) for a in ("uno", "due")]
            [t.start() for t in ticks]
            time.sleep(0.1)
        [t.join() for t in ticks]
        self.assertEqual(sorted(app.settings["chosen"]), ["due/Q-GGUF/Q-IQ3", "uno/Q-GGUF/Q-IQ3"])

    def test_the_page_knows_when_a_check_is_waiting(self):
        app, _ = self.followed()
        self.assertFalse(app.live({})["waiting"])
        app.rescan = True
        self.assertTrue(app.live({})["waiting"])

    def test_chosen_versions_are_remembered(self):
        app, _ = self.followed()
        app.choose({"id": "uno/Q-GGUF/Q-IQ3", "on": True})
        app.choose({"id": "due/Q-GGUF/Q-IQ3", "on": True})
        self.assertEqual(app.choose({"id": "uno/Q-GGUF/Q-IQ3", "on": False})["settings"]["chosen"], ["due/Q-GGUF/Q-IQ3"])
        self.assertEqual(self.app().state({})["settings"]["chosen"], ["due/Q-GGUF/Q-IQ3"])
        with self.assertRaises(ValueError):
            app.choose({"id": "mai/visto/x", "on": True})

    def test_a_list_saved_by_an_older_launcher_is_read_again(self):
        app, asked = self.followed()
        app.start_scan({}), self.finish(app)
        saved = launcher.read_json(self.dir / "data/hf.json", {})
        launcher.write_json(self.dir / "data/hf.json", {k: v for k, v in saved.items() if k != "hidden"} | {"checked_at": launcher.datetime.now(launcher.timezone.utc).isoformat()})
        app.refresh()
        self.assertIsNone(app.state({})["hidden"])
        n = len(asked)
        app.watch(), self.finish(app)
        self.assertEqual(len(asked), n + 1)

    def test_broken_saved_choices_are_ignored(self):
        self.app()
        for bad in (3, "x", {"a": 1}, [1, None]):
            launcher.write_json(self.dir / "data/settings.json", {"follow": bad, "mute": bad, "chosen": bad})
            s = self.app().state({})["settings"]
            self.assertEqual((s["follow"], s["mute"], s["chosen"]), ([], [], []))

    def test_broken_saved_hugging_face_user_is_ignored(self):
        for bad in (3, None, ["a"], "a/../b"):
            self.app()
            launcher.write_json(self.dir / "data/settings.json", {"hf_user": bad})
            app = self.app()
            self.assertEqual(app.settings["hf_user"], "", bad)
            app.set_settings({"lang": "en"})


if __name__ == "__main__":
    unittest.main()
