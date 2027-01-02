import copy
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import files
import hf
import launcher
import recipe
import strata
import strata_fit
from tests import test_support

QUICK = """# Un modello
```bash
strata \\
  --pack pack \\
  --native M.gguf \\
  --native-dense-gguf M.gguf \\
  --ple-gguf <tabella.gguf> \\
  --expert-cache auto \\
  --prefill auto
```
"""
SHA = "a" * 64


def file(path, size=10, lfs=False):
    return {"rfilename": path, "size": size, "blobId": "b" * 40, **({"lfs": {"sha256": SHA}} if lfs else {})}


PACK = {"id": "x/Pronto-Strata", "tags": ["base_model:y/Unito", "base_model:quantized:y/Unito"], "siblings": [
    file("README.md"), file("M.gguf", 1000, True), file("pack/dense.bin", 50, True), file("pack/experts.bin", 90, True), file("pack/index.txt"), file("pack/native_experts.txt"),
    file("pack/tokenizer/chat_template.jinja", 0)]}
PAGES = {"y/Unito": {"id": "y/Unito", "cardData": {"base_model": ["Qwen/Qwen4-35B-A3B", "z/Altro"]}, "siblings": [
             file("tokenizer-compat/tokenizer.json", 99, True), file("tokenizer-compat/tokenizer_config.json"), file("tokenizer-compat/chat_template.jinja"), file("generation_config.json")]},
         "Qwen/Qwen4-35B-A3B": {"id": "Qwen/Qwen4-35B-A3B", "siblings": []}}


def fetch(url):
    if url.endswith("generation_config.json"):
        return {"temperature": 1.0, "top_k": 20, "top_p": 0.95, "eos_token_id": [1], "min_p": 7}
    return PAGES[url.split("/models/")[1].split("?")[0]]


def read(text=QUICK, info=PACK, pages=fetch):
    return recipe.read(info, pages, lambda url: text)


class CommandTest(unittest.TestCase):
    def test_the_command_on_many_lines(self):
        got, other = recipe.command(QUICK)
        self.assertEqual(got["--pack"], "pack")
        self.assertEqual((got["--expert-cache"], got["--prefill"], other), ("auto", "auto", []))

    def test_unknown_or_malformed_entries_are_set_aside(self):
        got, other = recipe.command("```\nstrata.exe --pack p --native m.gguf --kv q4_0 --prefill 1;calc --host 0.0.0.0 --api-key abc --max-context=65536\n```")
        self.assertEqual(got, {"--pack": "p", "--native": "m.gguf", "--kv": "q4_0", "--max-context": "65536"})
        self.assertEqual(other, ["--prefill 1;calc", "--host 0.0.0.0", "--api-key abc"])

    def test_other_programs_are_not_commands(self):
        for text in ("```\nvllm serve --pack p --native m\n```", "strata --pack p --native m", "```\nstrata launch\n```", "```\nstrata --pack 'p\n```"):
            self.assertIsNone(recipe.command(text), text)


class ReadTest(unittest.TestCase):
    def test_files_tokenizer_and_sampling_from_the_source_model(self):
        r = read()
        self.assertEqual([(f["dir"], f["name"]) for f in r["files"]], [("", "M.gguf"), ("pack", "dense.bin"), ("pack", "experts.bin"), ("pack", "index.txt"), ("pack", "native_experts.txt")])
        self.assertEqual(r["tokenizer"]["repo"], "y/Unito")
        self.assertEqual(r["sampling"], {"repo": "y/Unito", "values": {"temperature": 1.0, "top_k": 20, "top_p": 0.95}})
        self.assertEqual((r["args"], r["table"], r["ignored"]), ({"--expert-cache": "auto", "--prefill": "auto"}, None, []))

    def test_a_path_outside_becomes_the_file_of_the_repository(self):
        r = read(QUICK.replace("--pack pack", "--pack ../../Windows/pack").replace("--native M.gguf", r"--native C:\\altro\\M.gguf"))
        self.assertEqual((r["native"], r["files"][1]["path"]), ("M.gguf", "pack/dense.bin"))

    def test_a_strange_file_name_is_refused(self):
        with mock.patch.object(recipe, "plain", lambda n: n != "experts.bin"):
            self.assertIn("nome", read()["missing"])
        self.assertFalse(files.plain("layer 0.bin") or files.plain(".."))

    def test_a_hostile_page_does_not_stop_the_launcher(self):
        import time
        t = time.perf_counter()
        for text in ("```\n" + " " * 190_000 + "x\n```", "```" * 60_000, "```\nstrata " + "a \\\n" * 40_000 + "```"):
            self.assertIsNone(recipe.command(text))
        self.assertLess(time.perf_counter() - t, 3)

    def test_what_is_missing_is_said(self):
        self.assertIn("comando", read("niente")["missing"])
        self.assertIn("non ci sono", read(QUICK.replace("--native M.gguf", "--native N.gguf"))["missing"])
        self.assertIn("Qwen4", read(info={**PACK, "tags": []})["missing"])
        bare = copy.deepcopy(PAGES)
        bare["y/Unito"]["siblings"][2]["size"] = 0
        self.assertIn("tokenizer", read(pages=lambda u: fetch(u) if u.endswith(".json") else bare[u.split("/models/")[1].split("?")[0]])["missing"])

    def test_a_big_file_without_a_fingerprint_is_refused(self):
        info = {**PACK, "siblings": [{k: v for k, v in s.items() if k != "lfs"} | ({"size": 10 ** 9} if s["rfilename"] == "M.gguf" else {}) for s in PACK["siblings"]]}
        self.assertIn("impronta", read(info=info)["missing"])

    def test_a_circle_of_base_models_ends(self):
        pages = {"y/Unito": {**PAGES["y/Unito"], "cardData": {"base_model": "x/Pronto-Strata"}}}
        self.assertIn("missing", read(pages=lambda u: fetch(u) if u.endswith(".json") else pages["y/Unito"]))



class Job:
    cancelled = False

    def __init__(self):
        self.said = []

    def update(self, _pct, text):
        self.said.append(text)



class InstallTest(unittest.TestCase):
    """Dal repository al modello pronto, senza rete e senza Strata: file finti in una cartella temporanea."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.base, self.own, self.theirs = self.dir / "modelli", self.dir / "profili", self.dir / "installati"
        (self.dir / "Strata/components/shapes/q4_lite/engine/0.1.94-win").mkdir(parents=True)
        (self.dir / "Strata/components/shapes/q4_lite/engine/0.1.94-win/strata-vision.exe").write_bytes(b"x")
        self.theirs.mkdir()
        self.table = self.dir / "altro/tabella.gguf"
        self.table.parent.mkdir()
        self.table.write_bytes(b"tabella")
        self.official = {"model_name": "qwen4-35b-a3b-x", "args": ["--native", str(self.dir / "altro/a.gguf"), "--ple-gguf", str(self.table)]}
        (self.dir / "altro/a.gguf").write_bytes(b"a")
        for name, value in (("LOCAL", self.dir), ("OWN", self.own), ("INSTALL_DIR", self.theirs), ("FOLDERS", [self.base]), ("MODELS_DIR", self.base), ("lacks", lambda _: None)):
            self.enterContext(mock.patch.object(strata, name, value))
        self.enterContext(mock.patch.object(files, "room", lambda *a, **k: None))
        self.job = Job()
        self.job.log = lambda _: None

    def write(self, name, j):
        (self.theirs / f"strata-{name}.json").write_text(json.dumps(j), encoding="utf-8")

    def row(self, told=None):
        r = test_support.row("x/Pronto-Strata", "M", SHA, "M.gguf")
        return {**r, "recipe": told or read()}

    def list(self, *rows):
        return strata.list_models({"vram_gib": 16, "ram_gib": 32}, list(rows), fits=lambda hw, items: {i["id"]: {"v": "ok", "vram": 1, "ram": 1, "ssd": 0, "table": 0, "missing": None, "why": "", "source": "stima"} for i in items})

    def run_strata(self, argv, **_):
        out = b"{}"
        if "prepare" in argv:
            to = Path(argv[-1]) / "tokenizer"
            to.mkdir(parents=True)
            (to.parent / strata.EXPERTS).write_text("x")
            for n in ("vocab.json", "merges.txt", "chat_template.jinja"):
                (to / n).write_text("x")
        if "companions" in argv:
            out = json.dumps({k: {"repo": "u/Q", "path": n, "name": n, "bytes": 5, "sha256": SHA} for k, n in (("table", "t.gguf"), ("vision", "v.gguf"))}).encode()
        return subprocess.CompletedProcess(argv, 0, out, b"")

    def install(self, m):
        self.asked = []

        def get(job, repo, fs, folder):
            folder.mkdir(parents=True, exist_ok=True)
            for f in fs:
                self.asked.append((repo, f["name"]))
                (folder / f["name"]).write_bytes(b"0" * f["bytes"])
            return True
        with mock.patch.object(strata.subprocess, "run", self.run_strata):
            strata._install_told(self.job, m, self.base, get, lambda repo, f, folder: get(None, repo, [f], folder))

    def test_offered_installed_changed_and_deleted(self):
        self.write("ufficiale", self.official)
        (m,) = [m for m in self.list(self.row()) if m.get("recipe")]
        self.assertEqual((m["unofficial"], m["path"], [f["name"] for f in m["files"]]), (True, None, ["M.gguf", "dense.bin", "experts.bin"]))
        self.install(m)
        self.assertNotIn(("u/Q", "t.gguf"), self.asked)  # la tabella c'era gia'
        self.assertIn(("y/Unito", "chat_template.jinja"), self.asked)
        (m,) = [m for m in self.list(self.row()) if m.get("recipe")]
        self.assertTrue(m["path"])
        self.assertEqual((m["repo"], m["unofficial"], m["name"]), ("x/Pronto-Strata", True, "Pronto"))
        rows = {r["key"]: r for r in strata.params(m, {"max-context": "32768", "vision": "cpu", "kv": "q4_0"})}
        self.assertEqual((rows["drafting"]["options"], rows["effort"]["value"], rows["sampling.top_k"]["value"]), (["off"], "high", "20"))
        self.assertEqual((rows["expert-cache"]["default_source"], rows["max-context"]["default_source"]), ("comando dell'autore", "scelto dal launcher"))
        j = strata._applied(m, list(rows.values()))
        flags = strata._flags(j["args"])
        self.assertEqual((flags["max-context"], flags["kv"], flags["ple-gguf"], flags["prefill"]), ("32768", "q4_0", str(self.table), "auto"))
        self.assertTrue(Path(flags["expert-profile"]).is_file())
        self.assertEqual(flags["spec"], "2")  # il motore non parte senza
        self.assertEqual(rows["sampling.top_k"]["default_source"], "modello da cui nasce")
        self.assertTrue(j["ui_vision_enabled"] and flags["vision"])
        off = strata._applied(m, strata.params(m, {}))
        self.assertNotIn("--vision", off["args"])
        gone, note = strata.removable(m)
        self.assertIn(Path(m["path"]), gone)
        self.assertNotIn(self.table, gone)
        self.assertEqual({p.name for p in gone} >= {"M.gguf", "experts.bin", "index.txt", "vocab.json", "tokenizer.json"}, True)
        for p in gone:
            p.unlink()
        self.assertEqual([p for p in (self.base / "x--Pronto-Strata").rglob("*") if p.is_file()], [])
        (m,) = [m for m in self.list(self.row()) if m.get("recipe")]
        self.assertIsNone(m["path"])

    def test_the_drafter_of_the_base_model_can_be_chosen(self):
        self.write("ufficiale", self.official)
        (m,) = [m for m in self.list(self.row()) if m.get("recipe")]
        self.install(m)
        (m,) = [m for m in self.list(self.row()) if m.get("recipe")]
        look = lambda saved=None: next(r for r in strata.params(m, saved or {}) if r["key"] == "drafting")
        m["ready"] = None
        self.assertEqual((look()["options"], "Manca il file" in look()["note"]), (["off"], False))
        m["ready"] = {"mtp": True, "dflash2": False}
        self.assertEqual((look()["options"], "Manca il file" in look()["note"]), (["off"], True))
        m["ready"] = {"mtp": True, "dflash2": True}
        self.assertEqual((look()["options"], look()["value"], "Qwen4-35B-A3B" in look()["note"]), (["dflash2", "off"], "off", True))  # MTP e' dell'altro modello
        got = strata.choices(m, strata.params(m, {}), {})["drafters"]
        self.assertEqual(([d["id"] for d in got], [d["id"] for d in got if d["default"]], [d["id"] for d in got if d["current"]]), (["dflash2", "off"], ["off"], ["off"]))
        j = strata._applied(m, strata.params(m, {"drafting": "dflash2"}))
        self.assertEqual((j["drafting"], "mtp" in j, "dflash2" in j), ("dflash2", False, False))
        m["ready"]["at"] = "D:/altrove/dflash2/x.pack"
        self.assertEqual(strata._applied(m, strata.params(m, {"drafting": "dflash2"}))["dflash2"], {"pack": "D:/altrove/dflash2/x.pack", "tap": "block-input"})
        self.assertNotIn("dflash2", strata._applied(m, strata.params(m, {})))

    def test_the_file_is_looked_for_among_the_data_of_the_other_qwen4(self):
        drafting = SimpleNamespace(data_dir_of=lambda args: args[0], installed_qwen4_engine_exe=lambda name, backend: "motore", qwen4_pack_ready=lambda d, exe: d == "pieno",
                                   qwen4_pack_path=lambda d, exe, **_: f"{d}/x.pack")
        family = SimpleNamespace(mtp_files_missing=lambda *a, **k: None)
        modules = {"strata_control": SimpleNamespace(drafting=drafting, qwen4_family=family), "strata_control.drafting": drafting, "strata_control.qwen4_family": family}
        look = lambda mine, *near: strata_fit.ready({"name": "x", "args": [mine], "near": [[n] for n in near], "vram": 16}, True)["ready"]
        with mock.patch.dict(sys.modules, modules), mock.patch.object(strata_fit, "layer", lambda i: None):
            self.assertEqual(look("vuoto", "altro", "pieno"), {"mtp": False, "dflash2": True, "at": "pieno/x.pack"})
            self.assertEqual(look("pieno", "pieno"), {"mtp": False, "dflash2": True})
            self.assertEqual(look("vuoto", "altro"), {"mtp": False, "dflash2": False})

    def test_strata_is_told_where_the_other_qwen4_are(self):
        self.write("ufficiale", self.official)
        asked = []
        strata.list_models({}, [self.row()], self.dir, lambda hw, items: asked.extend(items) or strata.fits({}, items))
        (mine,) = [i for i in asked if i["own"]]
        self.assertEqual(mine["near"], [i["args"] for i in asked if not i["own"]])

    def test_the_table_and_the_reader_are_downloaded_when_missing(self):
        (m,) = self.list(self.row())
        self.install(m)
        self.assertEqual([n for r, n in self.asked if r == "u/Q"], ["t.gguf", "v.gguf"])
        (m,) = self.list(self.row())
        self.assertIn(self.base / "x--Pronto-Strata/t.gguf", strata.removable(m)[0])

    def test_a_table_used_by_another_model_stays(self):
        (m,) = self.list(self.row())
        self.install(m)
        self.write("ufficiale", {**self.official, "args": ["--native", str(self.dir / "altro/a.gguf"), "--ple-gguf", str(self.base / "x--Pronto-Strata/t.gguf")]})
        m = next(m for m in self.list(self.row()) if m.get("recipe"))
        gone, note = strata.removable(m)
        self.assertNotIn("t.gguf", [p.name for p in gone])
        self.assertIn("t.gguf", note)

    def test_a_download_left_half_way(self):
        (m,) = self.list(self.row())
        part = files.part_of(self.base / "x--Pronto-Strata/pack", m["files"][2])
        part.parent.mkdir(parents=True)
        part.write_bytes(b"0" * 40)
        self.assertEqual(strata.leftover(m), [part])
        self.assertEqual(strata.to_get(m, self.base), (1100, 1140))

    def test_a_leftover_never_lists_files_of_another_model(self):
        folder = self.base / "x--Pronto-Strata"
        (folder / "pack").mkdir(parents=True)
        (folder / "M.gguf").write_bytes(b"0" * 1000)
        (m,) = [m for m in self.list(self.row()) if m.get("recipe")]
        self.assertEqual(strata.leftover(m), [folder / "M.gguf"])
        size = m["files"][1]["bytes"]
        (folder / "pack/dense.bin").write_bytes(b"0" * size)
        self.write("mio", {"model_name": "mio", "args": ["--native", str(folder / "M.gguf"), "--pack", str(folder / "pack")]})
        self.assertEqual(strata.leftover(m), [])

    def test_a_table_from_a_first_failed_attempt_is_deleted_too(self):
        (m,) = self.list(self.row())
        whole, self.run_strata = self.run_strata, lambda argv, **k: subprocess.CompletedProcess(argv, 1, b"", b"x") if "prepare" in argv else whole(argv, **k)
        with self.assertRaises(ValueError):
            self.install(m)
        folder = self.base / "x--Pronto-Strata"
        self.assertTrue({folder / "t.gguf", folder / "v.gguf"} <= set(strata.leftover(m)))
        self.run_strata = whole
        self.install(m)
        (m,) = self.list(self.row())
        self.assertTrue({folder / "t.gguf", folder / "v.gguf"} <= set(strata.removable(m)[0]))

    def test_the_id_is_never_that_of_an_official_model(self):
        (m,) = self.list(self.row())
        self.install(m)
        self.write("m", {**self.official, "model_name": "m"})
        ids = [m["id"] for m in self.list(self.row())]
        self.assertEqual(len(ids), len(set(ids)), ids)

    def test_without_the_engine_nothing_is_downloaded(self):
        (m,) = self.list(self.row())
        with mock.patch.object(strata, "LOCAL", self.dir / "vuota"), self.assertRaisesRegex(ValueError, "motore di Strata"):
            self.install(m)
        self.assertEqual(self.asked, [])

    def test_a_tokenizer_that_fails_leaves_no_model(self):
        (m,) = self.list(self.row())
        self.run_strata, whole = lambda argv, **k: subprocess.CompletedProcess(argv, 1, b"", b"KeyError: x") if "prepare" in argv else whole(argv, **k), self.run_strata
        with self.assertRaisesRegex(ValueError, "KeyError"):
            self.install(m)
        self.assertIsNone(self.list(self.row())[0]["path"])


class ScanTest(unittest.TestCase):
    def test_a_source_that_does_not_answer_keeps_the_versions(self):
        def fetch(url):
            if "models/x/Pronto-Strata?" in url:
                return {**copy.deepcopy(PACK), "tags": ["base_model:y/Qwen4-35B-A3B-Unito"], "createdAt": "2026-12-20T10:00:00.000Z", "lastModified": "2026-12-20T10:00:00.000Z"}
            if "models/y/" in url:
                raise OSError("401")
            return []
        with tempfile.TemporaryDirectory() as d:
            got = hf.scan("", Path(d) / "hf.json", follow=["x/Pronto-Strata"], fetch=fetch, text=lambda _: QUICK)
            rows = [r for r in hf.load(Path(d) / "hf.json")["rows"] if r["repo"] == "x/Pronto-Strata"]
        self.assertEqual([list(r["recipe"]) for r in rows], [["missing"]], got)


class SmallTest(unittest.TestCase):
    def test_the_fingerprint_of_git(self):
        body = b"ciao"
        f = {"path": "pack/index.txt", "bytes": 4, "blob": hashlib.sha1(b"blob 4\0" + body).hexdigest()}
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(files, "head", lambda *_: lambda n: body):
                self.assertEqual(files.small("x/y", f, d).read_bytes(), body)
            with mock.patch.object(files, "head", lambda *_: lambda n: b"altr"):
                self.assertEqual(files.small("x/y", f, d).read_bytes(), body)  # quello buono resta
                with self.assertRaisesRegex(ValueError, "impronta"):
                    files.small("x/y", {**f, "path": "nuovo.txt"}, d)
            with self.assertRaisesRegex(ValueError, "non accettato"):
                files.small("x/y", {**f, "path": "pack/.."}, d)


if __name__ == "__main__":
    unittest.main()
