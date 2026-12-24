"""Dove si salva un modello: cartelle, dischi, formato controllato prima di scaricare."""
import json
import struct
import tempfile
import threading
import time
import unittest
from pathlib import Path

import basalt
import files
import gguf
import hw
import launcher
import strata

GIB = 1024 ** 3
FIT = {"v": "ok", "vram": 1, "ram": 1, "ssd": 0, "table": 0, "missing": None, "why": "", "source": "stima"}


def header(tensors, **meta):
    """Un'intestazione GGUF vera, con un vocabolario in mezzo come nei file reali."""
    s = lambda t: struct.pack("<Q", len(t)) + t.encode()
    keys = [s("tokenizer.ggml.tokens") + struct.pack("<IIQ", 9, 8, 3) + s("a") + s("bb") + s("")]
    keys += [s(f"qwen4exp.{k}") + struct.pack("<II", 4, v) for k, v in meta.items()]
    body = b"".join(s(n) + struct.pack("<I", len(d)) + struct.pack(f"<{len(d)}Q", *d) + struct.pack("<IQ", t, 0) for n, d, t in tensors)
    return b"GGUF" + struct.pack("<IQQ", 3, len(tensors), len(keys)) + b"".join(keys) + body


def layer(n, gate=12, up=12, tail=()):
    return [(f"blk.{n}.ffn_{r}_exps.weight", (64, 32, 256, *tail), t) for r, t in (("gate", gate), ("up", up), ("down", 14))]


class Format(unittest.TestCase):
    def facts(self, data):
        return gguf.facts(lambda n: data[:n])

    def test_facts(self):
        self.assertEqual(self.facts(header(layer(0) + layer(1), block_count=2)), {"layers": 2, "split": 0, "extra_dim": False})
        self.assertEqual(self.facts(header(layer(0, 12, 14) + layer(1), block_count=2))["split"], 1)
        self.assertTrue(self.facts(header(layer(0, tail=(1,)), block_count=1))["extra_dim"])

    def test_the_draft_layer_inside_the_file_does_not_count(self):
        self.assertEqual(self.facts(header(layer(0) + layer(1, 12, 14), block_count=2, nextn_predict_layers=1)), {"layers": 1, "split": 0, "extra_dim": False})

    def test_a_long_header_is_read_in_more_steps_and_a_broken_one_gives_nothing(self):
        data, asked = header(layer(0), block_count=1), []

        def read(n):
            asked.append(n)
            return data if len(asked) > 1 else data[:40]
        self.assertEqual(gguf.facts(read)["layers"], 1)
        for bad in (b"", b"boh", data[:60], header([("token_embd.weight", (4, 4), 0)])):
            self.assertIsNone(self.facts(bad), bad[:10])

    def test_a_hostile_header_does_not_keep_the_launcher_busy(self):
        name = struct.pack("<Q", 1) + b"k"
        bad = b"GGUF" + struct.pack("<IQQ", 3, 0, 1) + name + struct.pack("<IIQ", 9, 4, 2 ** 60)
        t = threading.Thread(target=lambda: got.append(gguf.facts(lambda n: bad)), daemon=True)
        got = []
        t.start()
        t.join(3)
        self.assertEqual(got, [None])

    def test_verdict(self):
        say = lambda split=0, extra=False, version="0.1.90": strata.verdict({"layers": 40, "split": split, "extra_dim": extra}, version)
        self.assertEqual(say()["v"], "ok")
        self.assertEqual(say(40, True)["v"], "no")
        self.assertIn("40", say(40)["why"])
        self.assertEqual(say(extra=True)["v"], "attesa")
        self.assertEqual(say(extra=True, version="0.1.91")["v"], "?")  # la correzione potrebbe esserci
        self.assertEqual(strata.verdict({"layers": 40, "split": 40, "extra_dim": False}, "0.2", refuses=False)["v"], "?")
        self.assertEqual(strata.verdict(None, "0.1.90")["v"], "?")

    def test_checked_once_per_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            m, asked = gguf_model(), []
            read = lambda repo, path: lambda n: asked.append(path) or header(layer(0, 12, 14), block_count=1)
            for _ in range(2):
                self.assertEqual(strata.check(m, tmp, read)["v"], "no")
            self.assertEqual(asked, [m["files"][0]["path"]])
            m["files"][0]["sha256"] = "b" * 64
            strata.check(m, tmp, read)
            self.assertEqual(len(asked), 2)

    def test_no_network_is_a_question_mark_and_is_asked_again(self):
        def read(repo, path):
            raise OSError("rete")
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(strata.check(gguf_model(), tmp, read)["v"], "?")
            self.assertEqual(strata.check(gguf_model(), tmp, lambda r, p: lambda n: header(layer(0), block_count=1))["v"], "ok")

    def test_only_what_strata_would_convert_is_checked(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(strata.check({**gguf_model(), "author": strata.OFFICIAL}, tmp, None))
            self.assertIsNone(strata.check(gguf_model(ext="strata"), tmp, None))


def gguf_model(ext="gguf", size=1000):
    return {"id": "x", "name": "x", "version": "Qwen4-35B-A3B-v5-Q4", "author": "tizio", "repo": "tizio/Qwen4-35B-A3B-X", "path": None,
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
        self.assertEqual(strata.drafter({"author": strata.OFFICIAL, "repo": "s/q"}, {}, self.dir)["bytes"], 1)
        (self.dir / "fam").mkdir()
        (self.dir / "fam/d.strata").write_bytes(b"x")
        self.assertEqual(strata.drafter({"author": strata.OFFICIAL, "repo": "s/q"}, {}, self.dir)["bytes"], 0)
        self.assertEqual(strata.drafter({"author": "tizio", "repo": "t/q"}, {}, self.dir)["bytes"], 1)

    def test_strata_makes_its_copy_on_its_own_disk(self):
        m = gguf_model(size=GIB)
        self.swap(strata, "LOCAL", self.dir)
        (size, where), = strata.copies(m)
        self.assertEqual(where, self.dir)
        (self.dir / "Strata").mkdir()
        (self.dir / "Strata/app-settings.json").write_text('{"data_dir": "E:\\\\dati"}', encoding="utf-8")
        self.assertEqual(strata.copies(m)[0][1], Path("E:/dati"))
        self.assertGreater(size, GIB)
        self.assertEqual(strata.copies({**m, "author": strata.OFFICIAL}), [])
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

    def check(self, m, data):
        return self.format

    def download(self, job, m, base=None):
        self.got.append(base)


HW = {"gpu": "x", "vram_gib": 16, "vram_used_gib": 0, "ram_gib": 32, "ram_used_gib": 1,
      "disks": {"C:": {"free_gib": 100, "total_gib": 900, "label": "Windows", "removable": False}, "D:": {"free_gib": 20, "total_gib": 500, "label": "Dati", "removable": False},
                "E:": {"free_gib": 50, "total_gib": 200, "label": "", "removable": True}}}


class FromTheApp(Temp):
    def app(self, **model):
        m = {"id": "a", "name": "Finto", "version": "finto", "path": None, "gib": 10, "repo": "t/q", "files": [{"path": "a.gguf", "bytes": 10 * GIB, "sha256": "a" * 64}], "fit": FIT, **model}
        self.engine = FakeEngine(m, Path("C:/solita"))
        self.engine.format = {"v": "ok", "why": ""}
        app = launcher.App(data=self.dir / "data", engines={"strata": self.engine}, read_hw=lambda: HW, old_params=self.dir / "no", codex=self.dir / "c", scan=lambda *a: {"errors": []})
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

    def test_a_drafter_strata_prepares_weighs_on_its_disk(self):
        app = self.app()
        self.engine.drafter = lambda m, hw, base=None: {"how": "make", "name": "MTP", "bytes": 5 * GIB}
        d = {x["name"]: x for x in app.place({"engine": "strata", "id": "a", "folder": "D:\\llm"})["drives"]}
        self.assertEqual((d["D:"]["download"], d["C:"]["copy"]), (10, 6))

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

    def test_a_refused_format_stops_before_downloading(self):
        app = self.app()
        for v in ("no", "attesa"):
            self.engine.format = {"v": v, "why": "gate e up diversi"}
            self.assertEqual(app.format({"engine": "strata", "id": "a"})["format"]["v"], v)
            app.download({"engine": "strata", "id": "a"})
            self.assertIn("gate e up", self.end(app))
        self.assertEqual(self.engine.got, [])
        self.engine.format = {"v": "?", "why": "rete"}
        app.download({"engine": "strata", "id": "a"})
        self.assertIsNone(self.end(app))
        self.assertEqual(len(self.engine.got), 1)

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
