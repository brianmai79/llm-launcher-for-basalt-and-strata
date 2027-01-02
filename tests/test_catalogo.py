"""L'elenco dei modelli di Strata: e' quello della sua app, riga per riga, e si legge anche senza Strata."""
import hashlib
import io
import json
import subprocess
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import jobs
import launcher
import strata
import support
from tests import test_app

GIB = 1024 ** 3
HW = {"gpu": "RTX 5090 Laptop", "vram_gib": 15.9, "ram_gib": 31.8, "disks": {}}
FIT = {"v": "ok", "vram": 14.0, "ram": 10.0, "ssd": 0, "table": 0, "missing": None, "why": "Niente letto dall'SSD.", "source": "motore"}


def entry(model, repo="ISTA-DASLab/Muse-Glimmer-1.5-30B-GSQ-RCO-GGUF", family="glimmer", title="Muse Glimmer 1.5 30B", gib=10, v="ok", ext="gguf", parts=1):
    names = [f"Muse-{model}{f'-{i + 1}' if parts > 1 else ''}.{ext}" for i in range(parts)]
    return {"family": family, "title": title, "model": model, "tag": f"{family}-{model}".lower(), "download": round((gib + 3) * GIB), "images": True, "fit": {**FIT, "v": v},
            "files": [{"path": f"sub/{n}", "name": n, "dir": family, "bytes": round(gib * GIB / parts), "repo": repo} for n in names]}


def published(repo, path, version, sha="a" * 64, updated="2026-12-20T10:00:00.000Z"):
    return {"repo": repo, "author": repo.split("/")[0], "engine": "strata", "version": version, "gib": 10, "main_gib": 10, "files": [{"path": path, "bytes": 10 * GIB, "sha256": sha}], "created": "", "updated": updated, "is_new": True}


class Temp(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.enterContext(mock.patch.multiple(strata, MODELS_DIR=self.dir / "Models", INSTALL_DIR=self.dir / "install", FOLDERS=[], LOCAL=self.dir / "local"))

    def put(self, path, size=1):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x" * size)
        return path

    def rows(self, catalogue, remote=()):
        fits = lambda hw, items: {i["id"]: {**FIT, "v": "?", "vram": None} for i in items}
        return strata.list_models(HW, list(remote), fits=fits, catalogue=catalogue)


class ListTest(Temp):
    def test_every_model_of_the_catalogue_is_a_row_in_its_order(self):
        got = self.rows([entry("IQ3_S"), entry("Q9", v="lento"), entry("BF16", repo=None)])
        self.assertEqual([m["id"] for m in got], ["ISTA-DASLab/Muse-Glimmer-1.5-30B-GSQ-RCO-GGUF/IQ3_S", "ISTA-DASLab/Muse-Glimmer-1.5-30B-GSQ-RCO-GGUF/Q9", "glimmer/BF16"])
        self.assertEqual((got[0]["author"], got[0]["gib"], got[0]["fit"]["v"], got[1]["fit"]["v"], got[0]["pick"]), ("ISTA-DASLab", 13, "ok", "lento", {"family": "glimmer", "model": "IQ3_S"}))

    def test_dates_and_the_old_name_come_from_hugging_face(self):
        r = published("ISTA-DASLab/Muse-Glimmer-1.5-30B-GSQ-RCO-GGUF", "sub/Muse-IQ3_S.gguf", "Muse-IQ3_S")
        m, = self.rows([entry("IQ3_S")], [r])
        self.assertEqual((m["updated"], m["is_new"], m["files"][0]["sha256"], m["was"]), (r["updated"], True, "a" * 64, f"{r['repo']}/Muse-IQ3_S"))

    def test_a_file_outside_the_catalogue_is_listed_only_to_delete_a_half_download(self):
        r = published("tizio/Q", "Q-IQ3.gguf", "Q-IQ3")
        self.assertEqual(self.rows([], [r]), [])
        self.put(self.dir / "Models/tizio--Q" / f"Q-IQ3.gguf.{'a' * 8}.part")
        m, = self.rows([], [r])
        self.assertTrue(m["unofficial"])

    def test_an_installed_profile_takes_the_place_of_its_row(self):
        w = self.put(self.dir / "Models/glimmer/Muse-IQ3_S.gguf")
        for name, more in (("glimmer-iq3_s", {}), ("glimmer-custom-mio", {"custom_source": str(w), "base_family": "glimmer"})):
            self.put(self.dir / f"install/strata-{name}.json").write_text(json.dumps({"model_name": name, "args": ["--native", str(w)], **more}), encoding="utf-8")
        got = {m["id"]: m for m in self.rows([entry("IQ3_S"), entry("Q9")])}
        self.assertEqual(set(got), {"installato/glimmer-iq3_s", "installato/glimmer-custom-mio", "ISTA-DASLab/Muse-Glimmer-1.5-30B-GSQ-RCO-GGUF/Q9"})
        mine = got["installato/glimmer-iq3_s"]
        self.assertEqual((mine["name"], mine["author"], mine["pick"]["model"], mine["fit"]["v"]), ("Muse Glimmer 1.5 30B IQ3_S", "ISTA-DASLab", "IQ3_S", "ok"))  # il conto del launcher non lo sa: vale quello del catalogo
        self.assertNotIn("pick", got["installato/glimmer-custom-mio"])


class FilesTest(Temp):
    def row(self, **k):
        return self.rows([entry("IQ3_S", gib=1 / GIB * 1000, **k)])[0]

    def test_what_strata_left_is_found_and_counted(self):
        m, base = self.row(parts=2), self.dir / "Models"
        self.assertEqual((strata.leftover(m), strata.to_get(m, base)[0]), ([], m["download"]))
        self.put(base / "glimmer/Muse-IQ3_S-2.gguf", 500)
        self.assertEqual(strata.leftover(m), [])  # da sola puo' essere la tabella di un altro modello
        first = [self.put(base / f"glimmer/Muse-IQ3_S-1.gguf{x}") for x in (".part", ".part.chunks")]
        self.put(base / "glimmer/Muse-IQ3_S-1.gguf.altro")
        self.assertEqual({p.name for p in strata.leftover(m)}, {*(p.name for p in first), "Muse-IQ3_S-2.gguf"})
        self.assertEqual(strata.to_get(m, base), (m["download"] - 500, m["download"]))

    def test_a_file_an_installed_model_uses_is_not_a_leftover(self):
        m, w = self.row(), self.put(self.dir / "Models/glimmer/Muse-IQ3_S.gguf", 1000)
        self.assertEqual(strata.leftover(m), [w])
        self.put(self.dir / "install/strata-x.json").write_text(json.dumps({"model_name": "x", "args": ["--native", str(w)]}), encoding="utf-8")
        self.assertEqual(strata.leftover(m), [])

    def test_the_other_parts_of_an_installed_model_are_not_leftovers(self):
        m = self.row(parts=3)  # il profilo nomina solo la prima parte
        m["files"] = [{**f, "sha256": "a" * 64} for f in m["files"]]
        for d in ("glimmer", m["repo"].replace("/", "--")):
            w = [self.put(self.dir / f"Models/{d}/{Path(f['path']).name}", f["bytes"]) for f in m["files"]]
            self.assertTrue(strata.leftover(m))
            self.put(self.dir / f"install/strata-{d[:4]}.json").write_text(json.dumps({"model_name": d[:4], "args": ["--native", str(w[0])]}), encoding="utf-8")
            self.assertEqual(strata.leftover(m), [])

    def test_a_model_without_a_part_can_still_be_deleted(self):
        names = [f"Muse-0000{i}-of-00002.gguf" for i in (1, 2)]
        c = entry("IQ3_S", gib=1 / GIB * 1000, parts=2)
        c["files"] = [{**f, "name": n, "path": n} for f, n in zip(c["files"], names)]
        w = self.put(self.dir / "Models/glimmer" / names[0], c["files"][0]["bytes"])
        self.put(self.dir / "install/strata-glimmer-iq3_s.json").write_text(json.dumps({"model_name": "glimmer-iq3_s", "args": ["--native", str(w)]}), encoding="utf-8")
        m, = self.rows([c])
        self.assertEqual((m["path"], strata.leftover(m)), (None, [w]))
        self.put(self.dir / "install/strata-altro.json").write_text(json.dumps({"model_name": "altro", "args": ["--native", str(w)]}), encoding="utf-8")
        self.assertEqual(strata.leftover(m), [])  # serve a un altro

    def test_a_stopped_install_resumes_in_its_folder(self):
        m, other = self.row(), self.dir / "altra"
        with mock.patch.object(strata, "FOLDERS", [self.dir / "prima", other]):
            self.assertEqual(strata.base_for(m), self.dir / "prima")
            self.put(other / "glimmer/Muse-IQ3_S.gguf.part")
            self.assertEqual((strata.base_for(m), strata.folder_for(m)), (other, other / "glimmer"))

    def test_strata_installs_exactly_the_model_of_the_catalogue(self):
        m, seen = self.row(), []
        with mock.patch.object(strata, "install", lambda job, argv: seen.append(argv)), mock.patch.object(strata, "lacks", lambda p: None):
            strata.download(None, m, argv=lambda *a: list(a))
            strata.download(None, m, base=self.dir / "altra", argv=lambda *a: list(a))
            with self.assertRaisesRegex(ValueError, "catalogo"):
                strata.download(None, {**m, "pick": None})
        common = ["install", "--family", "glimmer", "--model", "IQ3_S"], ["--yes", "--no-start", "--output", "jsonl"]
        self.assertEqual(seen, [[*common[0], *common[1]], [*common[0], "--models-dir", str(self.dir / "altra"), *common[1]]])

    def test_without_strata_nothing_is_downloaded(self):
        with mock.patch.object(strata, "HOME", self.dir / "niente"), self.assertRaisesRegex(ValueError, "serve Strata"):
            strata.download(None, self.row(), argv=lambda *a: self.fail("ha scaricato"))


class ReadTest(Temp):
    """Quando si chiede l'elenco e quando vale quello gia' letto."""
    def setUp(self):
        super().setUp()
        self.control = self.dir / strata.PART
        self.enterContext(mock.patch.object(strata, "HOME", self.dir / "niente"))
        self.enterContext(mock.patch.dict(strata._probe, {"key": None, "running": False, "error": None}))
        self.calls, self.answer = [], (0, {"version": "0.2.42", "models": [entry("IQ3_S")]}, "")
        self.enterContext(mock.patch.object(strata.subprocess, "run", self.run_it))

    def run_it(self, argv, **k):
        self.calls.append((argv, json.loads(k["input"])))
        code, body, err = self.answer
        return subprocess.CompletedProcess(argv, code, json.dumps(body).encode(), err.encode())

    def read(self, hw=HW, later=lambda: None):
        return strata.read_catalog(hw, self.dir, later)

    def test_without_strata_and_its_part_there_is_no_list(self):
        got = self.read()
        self.assertEqual((got["version"], got["models"], got["installed"], got["error"], self.calls), (None, [], False, None, []))

    def test_read_once_until_something_changes(self):
        self.put(self.control / "python/python.exe")
        got = [self.read() for _ in range(2)][1]
        self.assertEqual((got["version"], len(got["models"]), len(self.calls)), ("0.2.42", 1, 1))
        self.assertEqual(self.calls[0][1], {"vram": 15.9, "ram": 31.8, "gpu": "RTX 5090 Laptop"})
        self.assertNotIn(str(self.dir / "local"), " ".join(self.calls[0][0]))  # mai la cartella vera di Strata
        self.read({**HW, "vram_gib": 24})
        self.put(self.control / "VERSION")
        self.read({**HW, "vram_gib": 24})
        self.assertEqual(len(self.calls), 3)

    def test_an_error_keeps_the_last_list_and_says_why(self):
        self.put(self.control / "python/python.exe")
        self.read()
        for bad, why in (((1, {}, "Traceback\nKeyError: 'x'"), "KeyError"), ((0, {"boh": 1}, ""), "models"), ((0, {"version": "1", "models": []}, ""), "vuoto")):
            self.answer = bad
            strata.ask_again()
            got = self.read({**HW, "ram_gib": 64})
            self.assertEqual((got["version"], len(got["models"])), ("0.2.42", 1))
            self.assertIn(why, got["error"])

    def test_without_an_nvidia_card_strata_looks_for_it_in_the_background(self):
        self.put(self.control / "python/python.exe")
        done, hw = [], {**HW, "vram_gib": None, "gpu": None}
        first = self.read(hw, lambda: done.append(1))
        self.assertTrue(first["waiting"])
        end = time.monotonic() + 5
        while not done and time.monotonic() < end:
            time.sleep(0.01)
        got = self.read(hw, lambda: done.append(1))
        self.assertEqual((got["waiting"], got["version"], len(self.calls), done), (False, "0.2.42", 1, [1]))

    def test_a_failed_search_is_not_repeated_forever(self):
        self.put(self.control / "python/python.exe")
        self.answer, done, hw = (1, {}, "guasto"), [], {**HW, "vram_gib": None}
        self.read(hw, lambda: done.append(1))
        end = time.monotonic() + 5
        while not done and time.monotonic() < end:
            time.sleep(0.01)
        self.assertEqual((self.read(hw)["error"], self.read(hw)["waiting"], len(self.calls)), ("guasto", False, 1))


    def test_a_failed_read_is_repeated_only_on_request(self):
        self.put(self.control / "python/python.exe")
        self.answer = (1, {}, "guasto")
        self.assertEqual([self.read()["error"] for _ in range(3)], ["guasto"] * 3)
        self.assertEqual(len(self.calls), 1)
        self.answer = (0, {"version": "0.2.42", "models": [entry("IQ3_S")]}, "")
        strata.ask_again()
        self.assertEqual((self.read()["error"], len(self.calls)), (None, 2))


class PartTest(Temp):
    """Il componente ufficiale, per i PC senza Strata."""
    URL = "https://github.com/Niko1221/Strata/releases/download/v0.2.43/strata-control-0.1.95-windows-x86_64.zip"

    def get(self, names=("python/python.exe", "tools/strata_mcp.py"), **asset):
        z = io.BytesIO()
        with zipfile.ZipFile(z, "w") as f:
            for n in names:
                f.writestr(n, "nuovo")
        body = z.getvalue()
        a = {"name": self.URL.rsplit("/", 1)[1], "size": len(body), "digest": f"sha256:{hashlib.sha256(body).hexdigest()}", "browser_download_url": self.URL, **asset}

        def fetch(job, url, size, sha, part, name):
            self.assertEqual((url, sha), (self.URL, hashlib.sha256(body).hexdigest()))
            part.write_bytes(body)
            return True
        with mock.patch.object(strata.hub, "fetch", fetch):
            strata.fetch_catalog_part(jobs.Job(), self.dir, lambda url: json.dumps({"tag_name": "v0.2.43", "assets": [{"name": "altro.zip"}, a]}))

    def test_it_replaces_the_one_before(self):
        old = self.put(self.dir / strata.PART / "vecchio.txt")
        self.get()
        self.assertEqual(((self.dir / strata.PART / "python/python.exe").read_text(), old.exists()), ("nuovo", False))
        self.assertEqual([p.name for p in self.dir.glob("strata-control*")], [strata.PART])

    def test_a_component_in_use_stays_whole(self):
        keep = [self.put(self.dir / strata.PART / f) for f in ("python/python.exe", "tools/strata_mcp.py")]
        with keep[1].open("rb"), self.assertRaisesRegex(ValueError, "in uso"):
            self.get()
        self.assertEqual([f.read_bytes() for f in keep], [b"x", b"x"])
        self.assertEqual([p.name for p in self.dir.glob("strata-control*")], [strata.PART])

    def test_what_is_not_strata_s_own_is_refused_and_the_old_one_stays(self):
        old = self.put(self.dir / strata.PART / "python/python.exe")
        for why, bad in (("SHA-256", {"digest": None}), ("SHA-256", {"digest": "md5:1"}), ("repository", {"browser_download_url": "https://github.com/altri/Strata/releases/download/x.zip"}),
                         ("per Windows", {"name": "strata-control-0.1.95-linux-x86_64.zip"}), ("manca", {"names": ("python/python.exe",)})):
            with self.assertRaisesRegex(ValueError, why):
                self.get(**bad)
            self.assertEqual(old.read_bytes(), b"x", why)
            self.assertEqual([p.name for p in self.dir.glob("strata-control*")], [strata.PART])


class AppTest(Temp):
    """Il launcher con il catalogo: cosa resta in elenco, da quando, e le scelte fatte con i nomi di prima."""
    REPO = "u/Uno"

    def app(self, catalogue, rows=(), settings=None, version="0.2.42", **state):
        test = self

        class Strata(test_app.FakeEngine):
            MODELS_DIR = Path("C:/solita")
            to_get, base_for, folder_for = staticmethod(strata.to_get), staticmethod(strata.base_for), staticmethod(strata.folder_for)

            def read_catalog(self, hw, folder, later):
                return {"at": "2026-12-25T10:00:00+00:00", "version": version, "models": catalogue, "installed": True, "error": None, "waiting": False, **state}

            def list_models(self, hw, remote, catalogue=()):
                return test.rows(catalogue, remote)

            def home(self):
                return {"path": "x", "problem": None if state.get("installed", True) else "manca"}

            def fetch_catalog_part(self, job, folder):
                test.fetched = folder
        data = self.dir / "data"
        data.mkdir(exist_ok=True)
        launcher.write_json(data / "hf.json", {"rows": list(rows), "checked_at": "2026-12-22T12:00:00+00:00", "authors": ["u"], "seen": {}, "hidden": [{"repo": self.REPO, "author": "u", "base": "", "kind": "altro"}, {"repo": "x/No", "author": "x", "base": "", "kind": "GGUF"}]})
        launcher.write_json(data / "settings.json", settings or {})
        (self.dir / "base.json").write_text(json.dumps([{"tag": "v0.2.41", "date": "2026-01-01T00:00:00Z", "add": [self.REPO, "Muse-A.gguf", "Muse-via.gguf"], "drop": []},
                                                        {"tag": "v0.2.42", "date": "2026-02-01T00:00:00Z", "add": ["Muse-B.gguf"], "drop": ["Muse-via.gguf"]}]), encoding="utf-8")
        with mock.patch.object(support, "SHIPPED", self.dir / "base.json"):
            return launcher.App(data=data, engines={"basalt": test_app.FakeEngine([]), "strata": Strata([])}, read_hw=lambda: test_app.HW, old_params=self.dir / "no", codex=self.dir / "config.toml", opencode=self.dir / "opencode", scan=lambda *a: {"errors": []})

    def test_the_catalogue_decides_not_the_profiles_you_follow(self):
        rows = [published(self.REPO, "sub/Muse-B.gguf", "Muse-B"), published(self.REPO, "sub/Muse-via.gguf", "Muse-via"), published(self.REPO, "Muse-mai.gguf", "Muse-mai")]
        s = self.app([entry("A", self.REPO), entry("B", self.REPO), entry("C", "mai/Seguito")], rows, {"mute": ["u"], "follow": []}).state({})
        got = {m["id"]: m["since"] for m in s["engines"]["strata"]["models"]}
        self.assertEqual(got, {"u/Uno/A": "v0.2.41", "u/Uno/B": "v0.2.42", "mai/Seguito/C": None})
        sup = s["support"]
        self.assertEqual((sup["version"], sup["total"], sup["newer"]), ("0.2.42", 3, None))
        self.assertEqual([(n["tag"], n["add"], n["drop"]) for n in sup["news"]], [("v0.2.42", ["u/Uno/B"], ["u/Uno/Muse-via"]), ("v0.2.41", ["u/Uno/A"], [])])
        self.assertEqual([h["repo"] for h in self.app([entry("A", self.REPO)], rows).hidden], ["x/No"])

    def test_files_outside_the_catalogue_are_named(self):
        s = self.app([entry("B", self.REPO)], [published(self.REPO, "sub/Muse-B.gguf", "Muse-B"), published(self.REPO, "Muse-mai.gguf", "Muse-mai")]).state({})
        self.assertEqual(s["support"]["left"], {self.REPO: ["Muse-mai"]})
        self.assertEqual(self.app([], [published(self.REPO, "Muse-mai.gguf", "Muse-mai")], version=None).state({})["support"]["left"], {})  # senza catalogo non si sa

    def test_a_file_outside_the_catalogue_with_its_own_command_can_be_downloaded(self):
        f = {"path": "M.gguf", "dir": "", "name": "M.gguf", "bytes": 10 * GIB, "sha256": "a" * 64}
        told = {"args": {"--prefill": "auto"}, "native": "M.gguf", "table": None, "files": [f], "tokenizer": {"repo": "y/Z", "files": []}, "sampling": None, "ignored": []}
        rows = [{**published("x/Pronto", "M.gguf", "M"), "recipe": told}, {**published("x/Muto", "N.gguf", "N"), "recipe": {"missing": "La pagina non dice con quale comando avviarlo."}}]
        s = self.app([entry("A", self.REPO)], rows).state({})  # del modello A Hugging Face non ha date
        self.assertIsNone(s["engines"]["strata"]["error"])
        got = {m["id"]: (m["downloadable"], m["unofficial"]) for m in s["engines"]["strata"]["models"]}
        self.assertEqual(got, {"u/Uno/A": (True, False), "x/Pronto/M": (True, True)})
        self.assertEqual((s["support"]["left"], s["support"]["why"]), ({"x/Muto": ["N"]}, {"x/Muto/N": "La pagina non dice con quale comando avviarlo."}))

    def test_a_choice_made_with_the_old_name_is_kept(self):
        app = self.app([entry("B", self.REPO)], [published(self.REPO, "sub/Muse-B.gguf", "Muse-B")], {"chosen": ["u/Uno/Muse-B", "altro/x/y"]})
        self.assertEqual(app.state({})["settings"]["chosen"], ["u/Uno/B", "altro/x/y"])

    def test_a_newer_strata_is_announced(self):
        self.assertEqual(self.app([entry("A", self.REPO)], version="0.2.41").state({})["support"]["newer"], "v0.2.42")
        self.assertIsNone(self.app([], version=None).state({})["support"]["newer"])

    def test_the_catalogue_is_not_downloaded_where_strata_is(self):
        with self.assertRaisesRegex(ValueError, "installata"):
            self.app([]).catalogue({})
        app = self.app([], version=None, installed=False)
        app.catalogue({})
        while app.job.state()["running"]:
            time.sleep(0.01)
        self.assertEqual((app.job.state()["error"], self.fetched), (None, self.dir / "data"))

    def test_place_and_download_work_without_the_author_s_sha(self):
        app = self.app([entry("A", self.REPO)])
        app.fresh = lambda m: self.fail("ha riletto la pagina dell'autore")
        e, got = app.engines["strata"], []
        e.download = lambda job, m: got.append(m["pick"])
        app.read_hw = lambda: {**test_app.HW, "disks": {"C:": {"free_gib": 500, "total_gib": 900, "label": "", "removable": False}}}
        at = app.place({"engine": "strata", "id": "u/Uno/A", "folder": "C:\\x"})
        self.assertEqual((at["problem"], at["drives"][0]["download"], at["target"]), (None, 13, "C:\\x\\glimmer"))
        app.download({"engine": "strata", "id": "u/Uno/A"})
        while app.job.state()["running"]:
            time.sleep(0.01)
        self.assertEqual((app.job.state()["error"], got), (None, [{"family": "glimmer", "model": "A"}]))


THEIRS = """import importlib.util, json, sys
from pathlib import Path
sys.path[:0] = [sys.argv[1], sys.argv[1] + '/tools', sys.argv[3]]
import strata_fit
control = strata_fit.newest(sys.argv[1])
sys.path.insert(1, control + '/tools')
said, sys.stdout = sys.stdout, sys.stderr
spec = importlib.util.spec_from_file_location('strata_mcp', control + '/tools/strata_mcp.py')
m = sys.modules['strata_mcp'] = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
hw = {'ram_gb': 31.8, 'gpus': [{'index': 0, 'name': 'RTX 5090 Laptop', 'vram_gb': 15.9, 'usable': True, 'vendor': 'nvidia'}], 'engine_vendor': 'nvidia'}
said.write(json.dumps([[s['id'], s['on_this_pc'], s['download_gb']] for f in m.Strata(Path(sys.argv[2]), Path(control)).model_table(hw) if f.get('available') is not False for s in f['sizes'] if s.get('offered') is not False]))
"""


@unittest.skipUnless(strata.PYTHON.is_file(), "Strata non installata")
class SameAsStrata(unittest.TestCase):
    def test_the_list_is_the_one_of_the_app_row_by_row(self):
        with tempfile.TemporaryDirectory() as tmp:
            empty = Path(tmp) / "vuota"
            empty.mkdir()
            r = subprocess.run([str(strata.PYTHON), "-B", "-X", "utf8", "-c", THEIRS, str(strata.CONTROL), str(empty), str(strata.HERE)], env={**strata.env(), "STRATA_CONTROL_INSTALL": "1"}, capture_output=True, text=True, timeout=120)
            self.assertTrue(r.stdout, r.stderr[-800:])
            theirs = json.loads(r.stdout)
            got = strata.read_catalog(HW, tmp, None)
            self.assertIsNone(got["error"])
            word = {"fits": "ok", "may run slower": "lento"}
            self.assertEqual([(m["tag"], m["fit"]["v"], m["download"]) for m in got["models"]], [(i, word.get(v, "?"), round(gb * 1e9)) for i, v, gb in theirs])
            self.assertGreater(len(theirs), 50)
            rows = strata.list_models(HW, [], install_dir=tmp, catalogue=got["models"])
            self.assertEqual([m["tag"] for m in rows], [i for i, _, _ in theirs])
            self.assertEqual(len({m["id"] for m in rows}), len(rows))
            self.assertTrue(all(m["repo"] and m["files"] and all(f["bytes"] for f in m["files"]) for m in rows))
            self.assertEqual(list(empty.iterdir()), [])  # a Strata non si scrive niente


if __name__ == "__main__":
    unittest.main()
