import hashlib
import io
import json
import re
import sys
import tempfile
import threading
import time
import unittest
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import basalt
import files
import jobs
import launcher
import strata

BODY = bytes(range(256)) * 20000  # 5 MB
SHA = hashlib.sha256(BODY).hexdigest()
FILE = {"path": "sub/modello.basalt", "bytes": len(BODY), "sha256": SHA}
FIT = {"v": "ok", "vram": 1, "ram": 1, "ssd": 0, "table": 0, "missing": None, "why": "", "source": "stima"}


class Hub(BaseHTTPRequestHandler):
    """Un finto Hugging Face con la ripresa, che puo' interrompersi o andare piano."""
    asked, body, cut, slow, status = [], BODY, 0, 0, 200

    def log_message(self, *a):
        pass

    def do_GET(self):
        cls = type(self)
        cls.asked.append((self.path, self.headers.get("Range")))
        if cls.status != 200:
            return self.send_error(cls.status)
        start = int(re.match(r"bytes=(\d+)-", self.headers.get("Range") or "bytes=0-").group(1))
        self.send_response(206 if start else 200)
        self.send_header("Content-Length", str(len(cls.body) - start))
        self.end_headers()
        data = cls.body[start:]
        if cls.cut:
            cls.cut -= 1
            data = data[:1_500_000]
        try:
            for i in range(0, len(data), 200_000):
                self.wfile.write(data[i:i + 200_000])
                time.sleep(cls.slow)
        except OSError:
            pass
        self.close_connection = True


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.hub = type("H", (Hub,), {"asked": []})
        srv = ThreadingHTTPServer(("127.0.0.1", 0), self.hub)
        threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        self.swap(files, "HOST", f"http://127.0.0.1:{srv.server_address[1]}")
        self.swap(files, "PAUSE", 0)

    def swap(self, mod, name, value):
        self.addCleanup(setattr, mod, name, getattr(mod, name))
        setattr(mod, name, value)

    def job(self, fn, wait=True):
        job = jobs.Job()
        job.start("x", fn)
        end = time.monotonic() + 20
        while wait and job.state()["running"]:
            self.assertLess(time.monotonic(), end)
            time.sleep(0.02)
        return job


class Download(Base):
    def get(self, file=FILE, **k):
        return self.job(lambda job: files.get(job, "autore/repo", [file], self.dir, **k)).state()["error"]

    def test_only_the_chosen_file(self):
        self.assertIsNone(self.get())
        self.assertEqual((self.dir / "modello.basalt").read_bytes(), BODY)
        self.assertEqual([p.name for p in self.dir.iterdir()], ["modello.basalt"])
        self.assertEqual([a[0] for a in self.hub.asked], ["/autore/repo/resolve/main/sub/modello.basalt"])

    def test_stopped_download_keeps_the_part_and_resumes(self):
        self.hub.slow = 0.05
        job = self.job(lambda job: files.get(job, "autore/repo", [FILE], self.dir), wait=False)
        while files.partial(self.dir, [FILE]) < 10:
            time.sleep(0.02)
        job.cancel()
        while job.state()["running"]:
            time.sleep(0.02)
        self.assertEqual(job.state()["error"], "annullato")
        self.assertFalse((self.dir / "modello.basalt").exists())
        self.assertGreater(files.partial(self.dir, [FILE]), 0)
        self.hub.slow = 0
        self.assertIsNone(self.get())
        self.assertRegex(self.hub.asked[-1][1], r"^bytes=[1-9]\d*-$")
        self.assertEqual((self.dir / "modello.basalt").read_bytes(), BODY)

    def test_dropped_connection_goes_on_by_itself(self):
        self.hub.cut = 2
        self.assertIsNone(self.get())
        self.assertEqual((self.dir / "modello.basalt").read_bytes(), BODY)
        self.assertEqual(len(self.hub.asked), 3)

    def test_wrong_content_never_becomes_a_model(self):
        self.assertIn("SHA-256", self.get({**FILE, "sha256": "0" * 64}))
        self.assertEqual(list(self.dir.iterdir()), [])

    def test_old_version_stays_until_the_new_one_is_whole(self):
        (self.dir / "modello.basalt").write_bytes(b"vecchio")
        self.get({**FILE, "sha256": "0" * 64})
        self.assertEqual((self.dir / "modello.basalt").read_bytes(), b"vecchio")
        self.assertIsNone(self.get())
        self.assertEqual((self.dir / "modello.basalt").read_bytes(), BODY)

    def test_whole_file_already_here_is_not_asked_again(self):
        (self.dir / "modello.basalt").write_bytes(BODY)
        self.assertIsNone(self.get())
        self.assertEqual(self.hub.asked, [])

    def test_five_gib_must_stay_free(self):
        five = 5 * 1024 ** 3
        self.assertIn("5,0 GiB", self.get(free=lambda p: five + len(BODY) - 1))
        self.assertEqual(self.hub.asked, [])
        self.assertIsNone(self.get(free=lambda p: five + len(BODY)))

    def test_refuses_names_that_leave_the_folder_and_files_without_a_checksum(self):
        up = "." * 2
        for change in ({"path": up + "\\fuori.basalt"}, {"path": "C:evil.basalt"}, {"path": up}, {"sha256": None}, {"sha256": "abc"}, {"path": "a/x?.basalt"}):
            self.assertIsNotNone(self.get({**FILE, **change}), change)
        self.assertIsNotNone(self.job(lambda job: files.get(job, up + "/x", [FILE], self.dir)).state()["error"])
        self.assertEqual(self.hub.asked, [])

    def test_part_of_a_replaced_version_is_not_left_behind(self):
        (self.dir / "modello.basalt.deadbeef.part").write_bytes(b"vecchio")
        self.assertIsNone(self.get())
        self.assertEqual([p.name for p in self.dir.iterdir()], ["modello.basalt"])

    def test_page_that_wants_a_login_is_told_at_once(self):
        self.hub.status = 403
        self.assertIn("condizioni", self.get())
        self.assertEqual(len(self.hub.asked), 1)


class FakeEngine:
    PORT = 1

    def __init__(self, model, folder):
        self.model, self.folder, self.done = model, folder, []

    def version(self):
        return "1.0"

    def list_models(self, hw, remote):
        return [dict(self.model)]

    def params(self, m, saved):
        return []

    def folder_for(self, m):
        return self.folder

    def removable(self, m):
        return [Path(m["path"])], "Resta altro."

    def leftover(self, m):
        return files.leftovers(self.folder, m["files"])

    def download(self, job, m):
        self.done.append(m["id"])

    def update(self, job):
        self.done.append("update")


class FromTheApp(Base):
    def app(self, **model):
        m = {"id": "a", "name": "Finto", "version": "finto", "path": None, "gib": 1, "repo": "autore/repo", "files": [FILE], "fit": FIT, **model}
        self.engine = FakeEngine(m, self.dir)
        app = launcher.App(data=self.dir / "data", engines={"basalt": self.engine}, read_hw=lambda: {"vram_gib": 16, "ram_gib": 32, "disks": {}}, old_params=self.dir / "no",
                           codex=self.dir / "c", scan=lambda *a: {"errors": []})
        app.fresh = lambda m: m["files"]
        return app

    def end(self, app):
        while app.job.state()["running"]:
            time.sleep(0.02)
        return app.job.state()["error"]

    def test_download(self):
        app = self.app()
        app.download({"engine": "basalt", "id": "a"})
        self.assertIsNone(self.end(app))
        self.assertEqual(self.engine.done, ["a"])

    def test_the_drafter_is_checked_at_the_end(self):
        for there, words in ((True, "con il suo drafter"), (False, "il drafter manca")):
            app = self.app()
            self.engine.drafter = lambda m, hw, base=None: {"how": "down", "name": "MTP", "bytes": 5}
            self.engine.drafted = lambda m: there
            self.engine.download = lambda job, m: self.engine.model.update(path="x")
            app.download({"engine": "basalt", "id": "a"})
            self.assertIsNone(self.end(app))
            self.assertIn(words, app.job.state()["text"])

    def test_the_drafter_is_checked_also_when_strata_gives_the_model_another_name(self):
        app = self.app()
        self.engine.drafter = lambda m, hw, base=None: {"how": "down", "name": "MTP", "bytes": 5}
        self.engine.drafted = lambda m: False
        self.engine.download = lambda job, m: self.engine.model.update(path="x", version="finto-compact")
        app.download({"engine": "basalt", "id": "a"})
        self.assertIsNone(self.end(app))
        self.assertIn("il drafter manca", app.job.state()["text"])

    def test_no_promise_no_check(self):
        app = self.app()
        self.engine.drafter = lambda m, hw, base=None: {"how": "none"}
        self.engine.drafted = lambda m: False
        self.engine.download = lambda job, m: self.engine.model.update(path="x")
        app.download({"engine": "basalt", "id": "a"})
        self.end(app)
        self.assertEqual(app.job.state()["text"], "Finto è sul PC")

    def test_not_what_does_not_fit_or_has_no_file(self):
        with self.assertRaisesRegex(ValueError, "non entra"):
            self.app(fit={**FIT, "v": "no", "why": "x"}).download({"engine": "basalt", "id": "a"})
        with self.assertRaisesRegex(ValueError, "nessun file"):
            self.app(files=[]).download({"engine": "basalt", "id": "a"})

    def test_file_changed_since_the_last_check_uses_the_new_one(self):
        app = self.app()
        app.fresh = lambda m: [{**FILE, "bytes": 7}]
        seen = []
        self.engine.download = lambda job, m: seen.append(m["files"][0]["bytes"])
        app.download({"engine": "basalt", "id": "a"})
        self.end(app)
        self.assertEqual(seen, [7])

    def test_page_knows_how_much_is_already_here(self):
        files.part_of(self.dir, FILE).write_bytes(BODY[:len(BODY) // 2])
        self.assertEqual(self.app().state({})["engines"]["basalt"]["models"][0]["partial"], 50)

    def test_delete_asks_with_name_and_size(self):
        f = self.dir / "modello.basalt"
        f.write_bytes(BODY)
        app = self.app(path=str(f))
        for a in ({}, {"confirm": True}, {"confirm": "x"}):
            got = app.delete({"engine": "basalt", "id": "a", **a})
            for word in ("modello.basalt", "GiB", "Resta altro."):
                self.assertIn(word, got["confirm"])
        self.assertTrue(f.exists())
        app.delete({"engine": "basalt", "id": "a", "confirm": got["key"]})
        self.assertFalse(f.exists())

    def test_an_engine_not_started_here_blocks_only_the_files_it_has_open(self):
        f = self.dir / "modello.basalt"
        f.write_bytes(BODY)
        app = self.app(path=str(f))
        app._on = lambda n: {"mine": False, "slug": None, "context": None, "id": None}  # l'app di Strata tiene la porta anche senza un modello
        ask = {"engine": "basalt", "id": "a"}
        with self.assertRaisesRegex(ValueError, "acceso"):  # un motore vero, di un altro programma: il file puo' essere in memoria anche se non e' aperto
            app.delete(ask)
        self.engine.idle = lambda: True
        with f.open("rb"), self.assertRaisesRegex(ValueError, "modello.basalt è in uso"):
            app.delete(ask)
        app.delete({**ask, "confirm": app.delete(ask)["key"]})
        self.assertFalse(f.exists())

    def test_the_model_started_here_is_never_deleted(self):
        f = self.dir / "modello.basalt"
        f.write_bytes(BODY)
        app = self.app(path=str(f))
        app._on = lambda n: {"mine": True, "slug": "x", "context": 1, "id": "a"}
        with self.assertRaisesRegex(ValueError, "acceso"):
            app.delete({"engine": "basalt", "id": "a"})

    def test_question_names_the_big_files_and_every_folder(self):
        big, more = self.dir / "uno/pesi.gguf", [self.dir / f"due/{i}.txt" for i in range(9)]
        for f, body in ((big, BODY), *((f, b"x") for f in more)):
            f.parent.mkdir(exist_ok=True)
            f.write_bytes(body)
        app = self.app(path=str(big))
        self.engine.removable = lambda m: ([*more, big], "")
        ask = app.delete({"engine": "basalt", "id": "a"})["confirm"]
        for word in ("pesi.gguf", "altri 7 file", str(big.parent), str(more[0].parent)):
            self.assertIn(word, ask)
        self.assertNotIn("8.txt", ask)

    def test_stopped_download_in_more_parts_is_deleted_whole(self):
        two = {**FILE, "path": "due.gguf"}
        (self.dir / "modello.basalt").write_bytes(BODY)
        files.part_of(self.dir, two).write_bytes(b"x")
        (self.dir / "due.gguf.deadbeef.part").write_bytes(b"x")
        (self.dir / "altro.gguf").write_bytes(b"x")
        app = self.app(files=[FILE, two])
        self.assertTrue(app.state({})["engines"]["basalt"]["models"][0]["rest"])
        got = app.delete({"engine": "basalt", "id": "a"})
        self.assertIn("modello.basalt", got["confirm"])
        app.delete({"engine": "basalt", "id": "a", "confirm": got["key"]})
        self.assertEqual([p.name for p in self.dir.iterdir() if p.is_file()], ["altro.gguf"])
        self.assertFalse(app.state({})["engines"]["basalt"]["models"][0]["rest"])

    def test_what_is_published_now_replaces_the_saved_list(self):
        app = self.app()
        cache, new = self.dir / "data/hf.json", [{**FILE, "sha256": "1" * 64}]
        launcher.write_json(cache, {"rows": [{"repo": "autore/repo", "version": "modello", "engine": "basalt", "gib": 1, "files": [FILE]}], "checked_at": None, "authors": []})
        app.fresh = lambda m: new

        def broken(job, m):
            raise ValueError("rete caduta")
        self.engine.download = broken
        app.download({"engine": "basalt", "id": "a"})
        self.assertEqual(self.end(app), "rete caduta")
        self.assertEqual(json.loads(cache.read_text(encoding="utf-8"))["rows"][0]["files"], new)

    def test_only_the_confirmed_version_is_installed(self):
        app = self.app()
        app.updates = {"basalt": {"latest": "1.1", "for": "1.0"}}
        self.engine.check_update = lambda: {"latest": "1.2"}
        app.update_engine({"engine": "basalt", "confirm": app.update_engine({"engine": "basalt"})["key"]})
        self.assertIn("1.2", self.end(app))
        self.assertEqual(self.engine.done, [])
        self.assertFalse(app.state({})["engines"]["basalt"]["updated"])
        got = app.update_engine({"engine": "basalt"})
        self.assertIn("1.2", got["confirm"])
        app.update_engine({"engine": "basalt", "confirm": got["key"]})
        self.assertIsNone(self.end(app))
        self.assertEqual(self.engine.done, ["update"])
        self.assertTrue(app.state({})["engines"]["basalt"]["updated"])

    def test_engine_update_asks_first(self):
        app = self.app()
        with self.assertRaises(ValueError):
            app.update_engine({"engine": "basalt"})
        app.updates = {"basalt": {"latest": "1.1", "for": "1.0"}}
        got = app.update_engine({"engine": "basalt"})
        self.assertIn("1.1", got["confirm"])
        self.assertEqual(self.engine.done, [])
        app.update_engine({"engine": "basalt", "confirm": got["key"]})
        self.assertIsNone(self.end(app))
        self.assertEqual(self.engine.done, ["update"])


class BasaltUpdate(Base):
    def setUp(self):
        super().setUp()
        self.root = self.dir / "Basalt"
        old = self.root / "basalt-v0.10.0-windows-x64/bin"
        old.mkdir(parents=True)
        (old / "cublas64.dll").write_bytes(b"dll")
        (self.root / "version.txt").write_text("0.10.0")
        (self.root / "basalt_config.json").write_text("{}")
        self.swap(basalt, "ROOT", self.root)
        z = io.BytesIO()
        with zipfile.ZipFile(z, "w") as f:
            f.writestr("basalt-v0.11.0-windows-x64/bin/basalt.exe", "nuovo")
        self.hub.body = z.getvalue()
        self.calls = []

    def update(self, digest=None, code=0, stop_at=None):
        name = "basalt-v0.11.0-windows-x64.zip"
        body = self.hub.body
        rel = {"tag_name": "v0.11.0", "assets": [{"name": name, "size": len(body), "digest": digest or "sha256:" + hashlib.sha256(body).hexdigest(),
                                                  "browser_download_url": files.HOST + "/" + name}]}

        def run(argv, env=None):
            self.calls.append(argv)
            if stop_at in argv:
                self.now.cancel()
            return code, "riga del motore"

        def work(job):
            self.now = job
            basalt.update(job, fetch=lambda url: json.dumps(rel).encode(), run=run)
        return self.job(work).state()["error"]

    def test_new_version_beside_the_old_one(self):
        self.assertIsNone(self.update())
        new = self.root / "basalt-v0.11.0-windows-x64"
        self.assertEqual((new / "bin/basalt.exe").read_text(), "nuovo")
        self.assertEqual((new / "bin/cublas64.dll").read_bytes(), b"dll")
        self.assertEqual(basalt.version(), "0.11.0")
        self.assertTrue(any("check" in c for c in self.calls))
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), ["basalt-v0.10.0-windows-x64", "basalt-v0.11.0-windows-x64", "basalt_config.json", "version.txt"])

    def test_cancel_during_the_last_check_leaves_the_old_one_in_use(self):
        self.assertEqual(self.update(stop_at="doctor"), "annullato")
        self.assertEqual(basalt.version(), "0.10.0")
        self.assertFalse((self.root / "basalt-v0.11.0-windows-x64").exists())

    def test_after_the_pc_went_off_midway_it_starts_again(self):
        new, tmp = self.root / "basalt-v0.11.0-windows-x64", self.root / ".aggiornamento-launcher"
        (new / "bin").mkdir(parents=True)
        (new / "bin/basalt.exe").write_text("a meta'")
        self.assertIn("esiste già", self.update())  # senza il segno del launcher puo' essere una cartella tua
        self.assertTrue(new.exists())
        tmp.mkdir()
        (tmp / "in-corso").write_text(new.name)
        self.assertIsNone(self.update())
        self.assertEqual((new / "bin/basalt.exe").read_text(), "nuovo")

    def test_cancel_stops_the_running_step(self):
        job = self.job(lambda job: basalt._run(job, [sys.executable, "-c", "import time;time.sleep(30)"]), wait=False)
        time.sleep(0.5)
        begin = time.monotonic()
        job.cancel()
        while job.state()["running"]:
            time.sleep(0.05)
            self.assertLess(time.monotonic() - begin, 5)

    def test_anything_wrong_leaves_the_old_one_in_use(self):
        for k in ({"digest": "sha256:" + "0" * 64}, {"digest": "boh"}, {"code": 1}):
            self.assertIsNotNone(self.update(**k), k)
            self.assertEqual(basalt.version(), "0.10.0")
            self.assertEqual(sorted(p.name for p in self.root.iterdir()), ["basalt-v0.10.0-windows-x64", "basalt_config.json", "version.txt"])


class StrataInstall(Base):
    def setUp(self):
        super().setUp()
        self.swap(strata, "MODELS_DIR", self.dir)

    def test_drafter_strata_would_leave_out_is_asked_by_name(self):
        # con i file gia' sul disco Strata rimanda il drafter: senza --mtp on il modello resta senza
        for how, want in (("make", True), ("in", False), ("down", False)):
            m = {**self.model("ukisai", "Swift-Q4_K_M", "gguf"), "drafter": {"how": how, "name": "MTP", "file": "d.strata", "repo": "a/b", "path": "remoto.strata", "bytes": len(BODY), "sha256": SHA}}
            _, seen = self.run_it(m, {"family": "qwen4-35b-a3b", "model": "UD-Q4_K_M"})
            self.assertEqual("--mtp" in seen[0] and seen[0][seen[0].index("--mtp") + 1] == "on", want, how)

    def test_drafter_of_another_authors_file_is_put_beside_it(self):
        d = {"how": "down", "name": "MTP", "file": "d.strata", "repo": "a/b", "path": "x/remoto.strata", "bytes": len(BODY), "sha256": SHA}
        for sha, there in (("0" * 64, False), (SHA, True)):
            s, seen = self.run_it({**self.model("ukisai", "Ultra", "strata"), "drafter": {**d, "sha256": sha}}, {"family": "qwen4-35b-a3b", "model": "Ultra"})
            self.assertEqual((s["error"], len(seen)), (None, 1))  # senza drafter il modello si installa lo stesso
            self.assertEqual((self.dir / "ukisai--repo/d.strata").is_file(), there)
        self.hub.asked.clear()
        self.run_it({**self.model(), "drafter": d}, {"family": "qwen4-35b-a3b", "model": "Compact"})
        self.assertEqual(self.hub.asked, [])  # degli ufficiali se ne occupa Strata

    def model(self, author="strata-engine", version="Qwen4-35B-A3B-Compact-v3", ext="strata"):
        return {"id": "x", "name": "x", "version": version, "author": author, "repo": f"{author}/repo", "path": None,
                "files": [{"path": f"{version}.{ext}", "bytes": len(BODY), "sha256": SHA}]}

    def run_it(self, m, match, code="print(json.dumps({'event':'done','exit_code':0}))"):
        seen = []

        def argv(*a):
            seen.append(list(a))
            return [sys.executable, "-c", "import json,time;" + code]
        return self.job(lambda job: strata.download(job, m, argv=argv, match=lambda m: match)).state(), seen

    def test_official_model_is_installed_by_strata(self):
        s, seen = self.run_it(self.model(), {"family": "qwen4-35b-a3b", "model": "Compact"},
                              "print(json.dumps({'event':'progress','label':'x','done_bytes':1,'total_bytes':2}));print(json.dumps({'event':'done','exit_code':0}))")
        self.assertIsNone(s["error"])
        self.assertEqual(seen, [["install", "--family", "qwen4-35b-a3b", "--model", "Compact", "--yes", "--no-start", "--output", "jsonl"]])
        self.assertEqual(self.hub.asked, [])

    def test_file_of_another_author_is_downloaded_then_registered(self):
        s, seen = self.run_it(self.model("ukisai", "Swift-Qwen4-35B-A3B-Q4_K_M", "gguf"), {"family": "qwen4-35b-a3b", "model": "UD-Q4_K_M"})
        self.assertIsNone(s["error"])
        file = self.dir / "ukisai--repo/Swift-Qwen4-35B-A3B-Q4_K_M.gguf"
        self.assertEqual(file.read_bytes(), BODY)
        self.assertEqual(seen, [["install", "--family", "qwen4-35b-a3b", "--model", "UD-Q4_K_M", "--gguf-dir", str(file),
                                 "--custom-label", "Swift-Qwen4-35B-A3B-Q4_K_M", "--gguf-file", f"shard1={file}", "--yes", "--no-start", "--output", "jsonl"]])

    def test_picture_reader_already_here_is_used(self):
        eyes = self.dir / "qwen4-35b-a3b/mmproj-BF16.gguf"
        eyes.parent.mkdir()
        eyes.write_bytes(b"x")
        _, seen = self.run_it(self.model("ukisai", "Swift-Q4_K_M", "gguf"), {"family": "qwen4-35b-a3b", "model": "UD-Q4_K_M"})
        self.assertIn(f"mmproj={eyes}", seen[0])

    def test_roles_are_only_for_qwen4_gguf(self):
        for ext, family in (("strata", "qwen4-35b-a3b"), ("gguf", "qwen")):
            _, seen = self.run_it(self.model("ukisai", "Swift-Q4_K_M", ext), {"family": family, "model": "X"})
            self.assertNotIn("--gguf-file", seen[0])

    def test_model_strata_cannot_place_is_refused_before_the_download(self):
        s, seen = self.run_it(self.model("ukisai"), None)
        self.assertIn("Strata", s["error"])
        self.assertEqual((seen, self.hub.asked), ([], []))

    def test_error_of_strata_is_shown(self):
        s, _ = self.run_it(self.model(), {"family": "f", "model": "m"},
                           "print(json.dumps({'event':'error','message':'manca spazio','hint':'libera 3 GB'}));raise SystemExit(1)")
        self.assertIn("manca spazio", s["error"])
        self.assertIn("libera 3 GB", s["error"])

    def test_cancel_stops_strata(self):
        job = self.job(lambda job: strata.download(job, self.model(), argv=lambda *a: [sys.executable, "-c", "import time;time.sleep(30)"],
                                                   match=lambda m: {"family": "f", "model": "m"}), wait=False)
        time.sleep(0.5)
        job.cancel()
        begin = time.monotonic()
        while job.state()["running"]:
            time.sleep(0.05)
            self.assertLess(time.monotonic() - begin, 5)
        self.assertEqual(job.state()["error"], "annullato")


class StrataRemove(Base):
    def test_weights_used_by_another_profile_stay(self):
        def args(*weights):
            return [x for k, w in zip(("--native", "--ple-gguf"), weights) for x in (k, str(self.dir / w))]

        for w in ("a.gguf", "b.gguf", "tabella.gguf"):
            (self.dir / w).write_bytes(b"x")
        for name, weights in (("uno", ("a.gguf", "tabella.gguf")), ("due", ("b.gguf", "TABELLA.gguf"))):
            (self.dir / f"strata-{name}.json").write_text(json.dumps({"model_name": name, "args": args(*weights)}), encoding="utf-8")
        m = {"path": str(self.dir / "strata-uno.json"), "profile": {"args": args("a.gguf", "tabella.gguf")}}
        gone, note = strata.removable(m, self.dir)
        self.assertEqual([p.name for p in gone], ["a.gguf"])
        self.assertIn("tabella.gguf", note)


    def test_the_downloaded_original_goes_too_but_not_one_of_yours(self):
        self.swap(strata, "MODELS_DIR", self.dir / "Models")
        mine, yours = self.dir / "Models/a--b/x.gguf", self.dir / "Scaricati/x.gguf"
        for f in (mine, yours, self.dir / "pronto.gguf"):
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(b"x")
        profile = {"model_name": "uno", "args": ["--native", str(self.dir / "pronto.gguf")]}
        m = {"path": str(self.dir / "strata-uno.json"), "profile": {**profile, "custom_source": str(mine)}}
        self.assertEqual({p.name for p in strata.removable(m, self.dir)[0]}, {"pronto.gguf", "x.gguf"})
        m["profile"]["custom_source"] = str(yours)
        gone, note = strata.removable(m, self.dir)
        self.assertEqual([p.name for p in gone], ["pronto.gguf"])
        self.assertIn(str(yours), note)

    def test_the_drafter_beside_goes_only_with_the_last_model_that_uses_it(self):
        self.swap(strata, "MODELS_DIR", self.dir / "Models")
        folder = self.dir / "Models/a--b"
        folder.mkdir(parents=True)
        for n in ("x.gguf", "dflash2.safetensors", "Inkling-2-Mini-DFlash2-mix.safetensors.deadbeef.part"):
            (folder / n).write_bytes(b"x")
        m = {"path": str(self.dir / "strata-uno.json"), "profile": {"args": [], "custom_source": str(folder / "x.gguf")}}
        names = lambda: {p.name for p in strata.removable(m, self.dir)[0]}
        self.assertEqual(names(), {"x.gguf", "dflash2.safetensors", "Inkling-2-Mini-DFlash2-mix.safetensors.deadbeef.part"})
        (folder / "altro.gguf").write_bytes(b"x")
        self.assertEqual(names(), {"x.gguf"})
        (folder / "altro.gguf").unlink()
        (self.dir / "strata-due.json").write_text(json.dumps({"model_name": "due", "args": [], "custom_source": str(folder / "x.gguf")}), encoding="utf-8")
        self.assertEqual(names(), set())

    def test_what_a_stopped_download_left_includes_the_drafter(self):
        self.swap(strata, "MODELS_DIR", self.dir)
        folder = self.dir / "autore--repo"
        folder.mkdir()
        (folder / "dflash2.safetensors").write_bytes(b"x")
        m = {"path": None, "repo": "autore/repo", "files": [{"path": "1.gguf", "bytes": 1, "sha256": SHA}]}
        self.assertEqual(strata.leftover(m, self.dir), [])  # il drafter da solo e' di un altro modello
        (folder / "1.gguf").write_bytes(b"x")
        self.assertEqual({p.name for p in strata.leftover(m, self.dir)}, {"1.gguf", "dflash2.safetensors"})
        (self.dir / "strata-uno.json").write_text(json.dumps({"model_name": "uno", "args": [], "custom_source": str(folder / "2.gguf")}), encoding="utf-8")
        self.assertEqual([p.name for p in strata.leftover(m, self.dir)], ["1.gguf"])

    def test_what_strata_built_for_this_profile_goes_too(self):
        for f in ("packs/uno/dense.bin", "packs/uno/tokenizer/vocab.json", "prepared/uno/trunk.gguf", "prepared/uno/mtp/experts.bin", "packs/due/dense.bin", "comune/w.gguf", "comune/altro.gguf"):
            (self.dir / f).parent.mkdir(parents=True, exist_ok=True)
            (self.dir / f).write_bytes(b"x")

        def args(pack, native):
            return ["--pack", str(self.dir / pack), "--native", str(self.dir / native)]
        m = {"version": "uno", "path": str(self.dir / "strata-uno.json"), "profile": {"args": args("packs/uno", "prepared/uno/trunk.gguf")}}
        names = lambda: {p.name for p in strata.removable(m, self.dir)[0]}
        self.assertEqual(names(), {"dense.bin", "vocab.json", "trunk.gguf", "experts.bin"})
        m["profile"]["args"] = args("packs/due", "comune/w.gguf")  # cartelle con un altro nome: solo il file dei pesi
        self.assertEqual(names(), {"w.gguf"})
        m["profile"]["args"] = args("packs/uno", "comune/w.gguf")
        (self.dir / "strata-due.json").write_text(json.dumps({"model_name": "due", "args": args("packs/uno", "comune/altro.gguf")}), encoding="utf-8")
        self.assertEqual(names(), {"w.gguf"})

    def test_downloaded_parts_used_by_a_profile_stay(self):
        self.swap(strata, "MODELS_DIR", self.dir)
        folder = self.dir / "autore--repo"
        folder.mkdir()
        parts = [{"path": n, "bytes": 1, "sha256": SHA} for n in ("1.gguf", "2.gguf")]
        for f in parts:
            (folder / f["path"]).write_bytes(b"x")
        (self.dir / "strata-uno.json").write_text(json.dumps({"model_name": "uno", "args": ["--ple-gguf", str(folder / "2.gguf")]}), encoding="utf-8")
        self.assertEqual([p.name for p in strata.leftover({"path": None, "repo": "autore/repo", "files": parts}, self.dir)], ["1.gguf"])


@unittest.skipUnless(strata.PYTHON.is_file(), "Strata non installata")
class RealStrata(unittest.TestCase):
    def test_match(self):
        def m(author, version, ext, gib):
            return strata.match({"author": author, "version": version, "repo": f"{author}/{version}",
                                 "files": [{"path": f"{version}.{ext}", "bytes": int(gib * 1024 ** 3), "sha256": SHA}]})
        q = "qwen4-35b-a3b"
        self.assertEqual(m("strata-engine", "Qwen4-35B-A3B-Compact-v3", "strata", 14.2), {"family": q, "model": "Compact"})
        self.assertEqual(m("strata-engine", "Inkling-2-Mini-SQv2-20", "strata", 18), {"family": "inkling-2-mini", "model": "SQ-20"})
        self.assertEqual(m("strata-engine", "NemoChonk-Nano-95B-A7B-Ultra", "strata", 47), {"family": "nemochonk", "model": "Ultra"})
        self.assertEqual(m("strata-engine", "Hy4-Flash-SQ-64", "strata", 57), {"family": "hy4-flash", "model": "SQ-64"})
        self.assertEqual(m("Yanyun233", "Qwen4-35B-A3B-Ultra-Pi-Agent-v3", "strata", 26.1), {"family": q, "model": "Ultra"})
        self.assertEqual(m("ukisai", "Swift-Qwen4-35B-A3B-GSQ-RCO-IQ3_S", "gguf", 15.5), {"family": q, "model": "GSQ-RCO-IQ3_S"})
        got = m("Yanyun233", "Qwen4-35B-A3B-Pi-Agent-v3-IQ3-Mixed", "gguf", 15.2)
        self.assertEqual(got["family"], q)
        self.assertNotIn(got["model"], ("Compact", "Balanced", "Ultra"))  # un GGUF non si carica come .strata
        self.assertIsNone(m("x", "Sconosciuto-7B", "gguf", 5))
        self.assertEqual(m("ukisai", "Swift-Inkling-2-Mini-IQ2_S", "gguf", 8.4), {"family": "inkling-2-mini", "model": "UD-Q2_K_XL"})

    def test_drafter_of_every_kind(self):
        def d(author, version, ext, gib, vram=15.9):
            m = {"author": author, "version": version, "repo": f"{author}/{version}", "files": [{"path": f"{version}.{ext}", "bytes": int(gib * 1024 ** 3), "sha256": SHA}]}
            got = strata.drafter(m, {"gpu": "NVIDIA GeForce RTX 5080", "vram_gib": vram}, Path("nessuna"))
            return got["how"], got.get("name"), got.get("bytes")
        self.assertEqual(d("strata-engine", "Qwen4-35B-A3B-Compact-v3", "strata", 14.2), ("down", "MTP", 375226368))
        self.assertEqual(d("ukisai", "Swift-Qwen4-35B-A3B-GSQ-RCO-IQ3_S", "gguf", 15.5), ("in", "MTP", 0))
        self.assertEqual(d("x", "Qwen4-35B-A3B-UD-Q4_K_M", "gguf", 21)[:2], ("make", "MTP"))
        self.assertEqual(d("strata-engine", "Inkling-2-Mini-SQv2-20", "strata", 18), ("down", "DFlash 2", 551600700))
        self.assertEqual(d("strata-engine", "NemoChonk-Nano-95B-A7B-Ultra", "strata", 47), ("down", "DMTP 5", 1075544064))
        self.assertEqual(d("strata-engine", "NemoChonk-Nano-95B-A7B-Ultra", "strata", 47, 7.9)[0], "none")
        self.assertEqual(d("strata-engine", "Hy4-Flash-SQ-64", "strata", 57)[:2], ("in", "DFly 2"))
        self.assertEqual(d("x", "Sconosciuto-7B", "gguf", 5)[0], "?")

    def test_inkling_of_another_author_is_sized_by_its_weight(self):
        rows = [{"repo": "ukisai/Swift-Inkling-2-GSQ-RCO-GGUF", "author": "ukisai", "engine": "strata", "version": f"Swift-Inkling-2-GSQ-RCO-{q}", "base": "thinkingmachines/Inkling-2-Mini", "gib": g,
                 "files": [{"path": f"{q}.gguf", "bytes": int(g * 1024 ** 3), "sha256": SHA}], "is_new": False, "updated": ""} for q, g in (("IQ3_S", 10.6), ("BF16", 48.6))]
        small, big = (m["fit"] for m in strata.list_models({"vram_gib": 15.9, "ram_gib": 31.8}, rows, install_dir="nessuna"))
        self.assertEqual((small["v"], big["v"], big["source"]), ("ok", "lento", "stima"))
        self.assertGreater(big["ssd"], 5)


if __name__ == "__main__":
    unittest.main()
