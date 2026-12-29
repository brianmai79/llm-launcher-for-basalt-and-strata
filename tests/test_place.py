"""Dove si salva un modello: cartelle, dischi, formato controllato prima di scaricare."""
import json
import tempfile
import time
import unittest
from pathlib import Path

import basalt
import files
import hw
import launcher
import strata

GIB = 1024 ** 3
FIT = {"v": "ok", "vram": 1, "ram": 1, "ssd": 0, "table": 0, "missing": None, "why": "", "source": "stima"}


def gguf_model(ext="gguf", size=1000):
    return {"id": "x", "name": "x", "version": "Qwen4-35B-A3B-v5-Q4", "author": "tizio", "repo": "tizio/Qwen4-35B-A3B-X", "path": None, "family": "qwen4-35b-a3b",
            "files": [{"path": f"Qwen4-35B-A3B-v5-Q4.{ext}", "bytes": size, "sha256": "a" * 64}]}


class Temp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

    def swap(self, mod, name, value):
        self.addCleanup(setattr, mod, name, getattr(mod, name))
        setattr(mod, name, value)


class Folders(Temp):
    def test_what_is_refused(self):
        disks = {"C:": {}, "D:": {}}
        for bad in ("", "modelli", "D:modelli", r"\\nas\x", "Z:\\x", "D:\\a<b", "D:\\a\\..\\b", "D:\\a\nb", "D:\\con ", "D:\\" + "a" * 300, None, 3):
            with self.assertRaises(ValueError, msg=repr(bad)):
                files.folder(bad, disks)
        self.assertEqual(files.folder(" d:/llm models/è/ ", disks), Path("D:/llm models/è"))

    def test_room_is_counted_disk_by_disk(self):
        five, free = 5 * GIB, {"C:": 5 * GIB + 10, "D:": 5 * GIB + 10}
        room = lambda needs: files.room(needs, lambda p: free[str(p)[:2]])
        room([(Path("D:/x"), 10), (Path("C:/y"), 10)])
        with self.assertRaisesRegex(ValueError, "C:"):
            room([(Path("D:/x"), 10), (Path("C:/y"), 11)])
        with self.assertRaisesRegex(ValueError, "D:"):
            room([(Path("D:/x"), 6), (Path("D:/y"), 5)])
        room([(Path("D:/x"), 0)])

    def test_basalt_reads_every_folder_and_starts_from_the_chosen_one(self):
        one, two = self.dir / "uno", self.dir / "due"
        for d, n in ((one, "A.basalt"), (two, "B.basalt")):
            d.mkdir()
            (d / n).write_bytes(b"x")
        self.swap(basalt, "MODELS_DIR", one)
        self.swap(basalt, "FOLDERS", [two])
        got = {m["version"]: m["path"] for m in basalt.list_models({}, [], known=[])}
        self.assertEqual(got, {"A": str(one / "A.basalt"), "B": str(two / "B.basalt")})
        self.assertIn(two / "B.basalt", basalt.watched())
        self.assertEqual(basalt.folder_for({"files": []}), two)

    def test_a_download_resumes_where_it_started(self):
        f = {"path": "A.basalt", "bytes": 10, "sha256": "a" * 64}
        one, two = self.dir / "uno", self.dir / "due"
        one.mkdir()
        files.part_of(one, f).write_bytes(b"x")
        for mod, m, sub in ((basalt, {"files": [f]}, ""), (strata, {"repo": "t/q", "path": None, "files": [f]}, "t--q")):
            self.swap(mod, "MODELS_DIR", one)
            self.swap(mod, "FOLDERS", [two])
            if sub:
                (one / sub).mkdir()
                files.part_of(one / sub, f).write_bytes(b"x")
            self.assertEqual(mod.folder_for(m), one / sub)
            self.assertEqual(mod.folder_for(m, two), two / sub)
            self.assertEqual(len(mod.leftover(m)), 1)

    def test_strata_drafter_already_here_weighs_nothing(self):
        d = {"how": "down", "name": "MTP", "file": "d.strata", "family": "fam", "bytes": 1}
        self.swap(strata, "_ask_drafter", lambda m, hw: dict(d))
        m = {"pick": {"family": "fam", "model": "X"}, "files": [{"path": "x.strata"}]}
        got = strata.drafter(m, {}, self.dir)
        self.assertEqual((got["bytes"], got["included"]), (1, True))  # il suo peso e' gia' nel totale di Strata
        (self.dir / "fam").mkdir()
        (self.dir / "fam/d.strata").write_bytes(b"x")
        self.assertEqual(strata.drafter(m, {}, self.dir)["bytes"], 0)
        self.assertEqual(strata.drafter({"repo": "t/q", "files": [{"path": "x.gguf"}]}, {}, self.dir), {"how": "?"})

    def test_strata_makes_its_copy_on_its_own_disk(self):
        m = gguf_model(size=GIB)
        self.swap(strata, "LOCAL", self.dir)
        (size, where), = strata.copies(m)
        self.assertEqual(where, self.dir)
        (self.dir / "Strata").mkdir()
        (self.dir / "Strata/app-settings.json").write_text('{"data_dir": "E:\\\\dati"}', encoding="utf-8")
        self.assertEqual(strata.copies(m)[0][1], Path("E:/dati"))
        self.assertGreater(size, GIB)
        self.assertEqual(strata.copies({**m, "family": "glimmer"}), [])
        self.assertEqual(strata.copies(gguf_model(ext="strata")), [])

    def test_deleting_takes_the_original_only_from_the_folder_the_launcher_made(self):
        base = self.dir / "scelta"
        self.swap(strata, "FOLDERS", [base])
        ours, yours = base / "tizio--q/a.gguf", base / "a.gguf"
        ours.parent.mkdir(parents=True)
        for f in (ours, yours):
            f.write_bytes(b"x")
        m = lambda src: {"path": str(self.dir / "p.json"), "version": "v", "profile": {"args": [], "custom_source": str(src)}}
        self.assertEqual(strata.removable(m(ours), self.dir)[0], [ours])
        gone, note = strata.removable(m(yours), self.dir)
        self.assertEqual(gone, [])
        self.assertIn(str(yours), note)


class FakeEngine:
    PORT, FOLDERS = 1, []

    def __init__(self, model, base):
        self.model, self.MODELS_DIR, self.got, self.lists = model, base, [], 0

    def version(self):
        return "1"

    def list_models(self, hw, remote):
        self.lists += 1
        return [dict(self.model)]

    def params(self, m, saved):
        return []

    def folder_for(self, m, base=None):
        return Path(base or [*self.FOLDERS, self.MODELS_DIR][0]) / "t--q"

    def base_for(self, m):
        return [*self.FOLDERS, self.MODELS_DIR][0]

    def leftover(self, m):
        return []

    def copies(self, m):
        return [(GIB, Path("C:/strata"))]

    def download(self, job, m, base=None):
        self.got.append(base)


HW = {"gpu": "x", "vram_gib": 16, "vram_used_gib": 0, "ram_gib": 32, "ram_used_gib": 1,
      "disks": {"C:": {"free_gib": 100, "total_gib": 900, "label": "Windows", "removable": False}, "D:": {"free_gib": 20, "total_gib": 500, "label": "Dati", "removable": False},
                "E:": {"free_gib": 50, "total_gib": 200, "label": "", "removable": True}}}


class FromTheApp(Temp):
    def app(self, **model):
        m = {"id": "a", "name": "Finto", "version": "finto", "path": None, "gib": 10, "repo": "t/q", "files": [{"path": "a.gguf", "bytes": 10 * GIB, "sha256": "a" * 64}], "fit": FIT, **model}
        self.engine = FakeEngine(m, Path("C:/solita"))
        app = launcher.App(data=self.dir / "data", engines={"strata": self.engine}, read_hw=lambda: HW, old_params=self.dir / "no", codex=self.dir / "c", opencode=self.dir / "opencode", scan=lambda *a: {"errors": []})
        app.fresh = lambda m: m["files"]
        return app

    def end(self, app):
        while app.job.state()["running"]:
            time.sleep(0.01)
        return app.job.state()["error"]

    def test_disks_before_and_after(self):
        got = self.app().place({"engine": "strata", "id": "a", "folder": "D:\\llm"})
        self.assertEqual((got["folder"], got["target"], got["usual"]), ("D:\\llm", "D:\\llm\\t--q", "C:\\solita"))
        d = {x["name"]: x for x in got["drives"]}
        self.assertEqual((d["D:"]["download"], d["D:"]["copy"], d["D:"]["before"], d["D:"]["after"], d["D:"]["here"]), (10, 0, 20, 10, True))
        self.assertEqual((d["C:"]["download"], d["C:"]["copy"], d["C:"]["after"]), (0, 1, 99))
        self.assertEqual((d["C:"]["folder"], d["E:"]["folder"]), ("C:\\solita", "E:\\llm-models\\Strata"))
        self.assertTrue(d["E:"]["removable"])
        self.assertIsNone(got["problem"])

    def test_the_drafter_counts_in_the_space(self):
        app = self.app()
        self.engine.drafter = lambda m, hw, base=None: {"how": "down", "name": "MTP", "bytes": 5 * GIB}
        got = app.place({"engine": "strata", "id": "a", "folder": "D:\\llm"})
        d = next(x for x in got["drives"] if x["name"] == "D:")
        self.assertEqual((d["download"], d["after"], got["drafter"]["name"]), (15, 5, "MTP"))
        self.assertIsNone(app.format({"engine": "strata", "id": "a"})["drafter"])
        self.engine.FAR = True  # si legge da Internet: la finestra non lo aspetta
        self.assertIsNone(app.place({"engine": "strata", "id": "a", "folder": "D:\\llm"})["drafter"])
        self.assertEqual(app.format({"engine": "strata", "id": "a"})["drafter"]["name"], "MTP")

    def test_a_drafter_already_in_the_total_is_not_counted_twice(self):
        app = self.app()
        self.engine.drafter = lambda m, hw, base=None: {"how": "make", "name": "MTP", "bytes": 5 * GIB, "included": True}
        d = {x["name"]: x for x in app.place({"engine": "strata", "id": "a", "folder": "D:\\llm"})["drives"]}
        self.assertEqual((d["D:"]["download"], d["C:"]["copy"]), (10, 1))

    def test_a_disk_too_small_is_told_before(self):
        self.assertIn("D:", self.app(files=[{"path": "a.gguf", "bytes": 16 * GIB, "sha256": "a" * 64}]).place({"engine": "strata", "id": "a", "folder": "D:\\llm"})["problem"])

    def test_a_wrong_folder_is_a_problem_not_a_crash(self):
        got = self.app().place({"engine": "strata", "id": "a", "folder": "Q:\\x"})
        self.assertIn("Q:", got["problem"])
        self.assertEqual(len(got["drives"]), 3)

    def test_the_chosen_folder_is_used_and_remembered_only_if_asked(self):
        app = self.app()
        base = lambda: app.place({"engine": "strata", "id": "a"})["folder"]
        app.download({"engine": "strata", "id": "a", "folder": "D:\\una"})
        self.assertIsNone(self.end(app))
        self.assertEqual((self.engine.got, base()), ([Path("D:/una")], "C:\\solita"))
        self.assertIn("D:\\una", app.settings["folders"]["strata"])  # si continua a leggerla
        app.download({"engine": "strata", "id": "a", "folder": "D:\\due", "keep": True})
        self.end(app)
        self.assertEqual(base(), "D:\\due")
        app = self.app()
        self.assertEqual(base(), "D:\\due")
        self.assertEqual([str(p) for p in self.engine.FOLDERS], ["D:\\due", "C:\\solita", "D:\\una"])
        app.set_settings({"check_days": 1})
        self.assertEqual(app.settings["folders"]["strata"][0], "D:\\due")

    def test_a_wrong_folder_never_downloads(self):
        with self.assertRaises(ValueError):
            self.app().download({"engine": "strata", "id": "a", "folder": "\\\\nas\\x"})

    def test_a_new_version_goes_where_the_old_one_is(self):
        app = self.app(path="E:/mia/finto", newer=True)
        self.assertTrue(app.place({"engine": "strata", "id": "a", "folder": "D:\\llm"})["fixed"])
        app.download({"engine": "strata", "id": "a", "folder": "D:\\llm"})
        self.assertIsNone(self.end(app))
        self.assertEqual(self.engine.got, [None])
        self.assertNotIn("folders", app.settings)

    def test_refresh_reads_this_pc_again(self):
        app = self.app()
        at, n = app.state({})["read_at"], self.engine.lists
        app.scan = lambda *a: self.fail("ha usato la rete")
        time.sleep(0.01)
        app.reread({})
        self.assertEqual(self.engine.lists, n + 1)
        self.assertGreater(app.state({})["read_at"], at)
        self.assertEqual(app.state({})["engines"]["strata"]["folder"], "C:\\solita")


class Disks(unittest.TestCase):
    def test_each_disk_has_a_name(self):
        for d in hw.read()["disks"].values():
            self.assertEqual(set(d), {"free_gib", "total_gib", "label", "removable"})
            self.assertIsInstance(d["label"], str)


if __name__ == "__main__":
    unittest.main()
