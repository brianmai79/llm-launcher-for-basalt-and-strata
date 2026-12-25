import subprocess
import json
import shutil
import tempfile
import unittest
from unittest import mock
from pathlib import Path

import strata

FIX = Path(__file__).parent / "fixtures"
HW = {"gpu": "RTX 5090 Laptop", "vram_gib": 15.9, "ram_gib": 31.8, "disks": {}}
UKISAI = "qwen4-35b-a3b-ukisai-gsq-rco-iq3_s"


def profile(name):
    return json.loads((FIX / f"strata-{name}.json").read_text(encoding="utf-8"))


def row(repo, version, gib, ext="gguf", n=1):
    files = [{"path": f"{version}.{ext}", "bytes": round(gib * 2 ** 30), "sha256": "a" * 64}]
    return {"repo": repo, "author": repo.split("/")[0], "engine": "strata", "version": version, "gib": gib, "main_gib": gib, "files": files * n,
            "created": "", "updated": "2026-12-22T11:52:27.000Z", "is_new": True}


class IdleTest(unittest.TestCase):
    def test_the_app_without_a_model_is_told_apart_from_a_running_engine(self):
        app = {"ok": True, "backend": {"kind": "unavailable"}, "engine": {"running": False}}
        for got, idle in ((app, True), ({**app, "engine": {"running": True}}, False), ({**app, "backend": {"kind": "strata"}}, False), ({"loaded": True}, False), ({"engine": None, "backend": 1}, False), (None, False)):
            with mock.patch.object(strata.runner, "get", lambda *a: got):
                self.assertEqual(strata.idle(), idle, got)


class NewestTest(unittest.TestCase):
    def test_a_revision_strata_does_not_know_yet_leaves_the_previous_one(self):
        rows = [row("strata-engine/Q-Strata", "Q-Compact-v2", 1, "strata"), {**row("strata-engine/Q-Strata", "Q-Compact-v3", 1, "strata"), "unknown": True}]
        got = strata.list_models(HW, rows, Path(tempfile.gettempdir()) / "niente-profili", fits=lambda hw, items: {i["id"]: {"v": "?", "source": "stima"} for i in items})
        self.assertIn("Q-Compact-v2", [m["version"] for m in got])


class DefaultsTest(unittest.TestCase):
    def rows(self, name, saved=None):
        return {r["key"]: r for r in strata.params({"id": name, "profile": profile(name), "kv_options": ["int8", "q4_0"]}, saved or {})}

    def test_my_changes_are_told_apart_from_the_profile(self):
        r = self.rows(UKISAI)
        self.assertEqual((r["vram-reserve-mib"]["default"], r["vram-reserve-mib"]["value"]), (strata.BY_STRATA, "512"))
        self.assertEqual((r["kv"]["default"], r["kv"]["value"], r["kv"]["recommended"]), ("q4_0", "q4_0", None))
        self.assertEqual((r["prefill"]["default"], r["prefill"]["value"]), ("4096", "4096"))

    def test_context_chosen_in_the_app_is_mine(self):
        r = self.rows(UKISAI)["max-context"]
        self.assertEqual((r["default"], r["value"]), (strata.BY_STRATA, "262144"))

    def test_file_paths_are_not_parameters(self):
        for name in (UKISAI, "nemochonk-compact"):
            for r in self.rows(name).values():
                self.assertNotIn("\\", r["value"], r["key"])

    def test_vision_is_a_switch(self):
        self.assertEqual(self.rows(UKISAI)["vision"]["value"], "on")
        self.assertEqual(self.rows("nemochonk-compact")["vision"]["value"], "on")
        self.assertEqual(self.rows("qwen4-35b-a3b-ud-q4_k_xl")["vision"]["value"], "off")

    def test_saved_value_wins(self):
        r = self.rows(UKISAI, {"kv": "int8"})["kv"]
        self.assertEqual((r["value"], r["default"]), ("int8", "q4_0"))

    def test_choosing_the_default_gives_the_decision_back_to_strata(self):
        self.assertEqual(self.rows(UKISAI, {"max-context": "default"})["max-context"]["value"], strata.BY_STRATA)

    def test_secrets_in_the_profile_are_not_parameters(self):
        p = profile(UKISAI)
        p["args"] = [*p["args"], "--api-key", "sk-segreto", "--hf-token", "hf_segreto", "--password", "segreto"]
        self.assertNotIn("segreto", json.dumps(strata.params({"id": "x", "profile": p}, {})))

    def test_not_installed_has_no_parameters(self):
        self.assertEqual(strata.params({"id": "x", "profile": None}, {}), [])


class FitTest(unittest.TestCase):
    """Chiede i numeri alle funzioni della Strata installata su questo PC."""
    @classmethod
    def setUpClass(cls):
        if not strata.PYTHON.exists():
            raise unittest.SkipTest("Strata non installata")

    def ask(self, **item):
        return strata.fits(HW, [{"id": "x", "bytes": 0, "ctx": None, "kv": None, **item}])["x"]

    def test_known_build(self):
        f = self.ask(name="GSQ-RCO-IQ3_S", family="qwen4", ctx=131072)
        self.assertEqual((f["v"], f["need_vram"], f["need_ram"], f["source"]), ("ok", 20.3, 30.6, "motore"))
        self.assertEqual(self.ask(name="GSQ-RCO-IQ3_S", family="qwen4", ctx=262144)["v"], "lento")

    def test_the_repository_of_a_known_build(self):
        self.assertEqual(self.ask(name="qwen4-35b-a3b-ukisai-gsq-rco-iq3_s", family="qwen4")["repo"], "ukisai/Swift-Qwen4-35B-A3B-GSQ-RCO-GGUF")
        self.assertEqual(self.ask(name="qwen4-35b-a3b-ad-uncensored-q4_k_m", family="qwen4")["repo"], "AtomicChat/Qwen4-35B-A3B-Uncensored-GGUF")

    def test_unknown_name_without_a_size_is_a_question_mark(self):
        f = self.ask(name="Mai-Vista-Q9", family="qwen4", ctx=131072)
        self.assertEqual((f["v"], f["vram"]), ("?", None))
        self.assertEqual(self.ask(name="Mai-Vista", family=None)["v"], "?")

    def test_file_of_another_author_is_estimated_from_its_size(self):
        small = self.ask(name="Qwen4-35B-A3B-v5-Standard-Mixed-IQ3_S", family="qwen4", bytes=round(15.6 * 2 ** 30), ctx=131072, kv="int8")
        big = self.ask(name="Qwen4-35B-A3B-v5-Standard-Mixed-Q6_K", family="qwen4", bytes=round(26.2 * 2 ** 30), ctx=131072, kv="int8")
        self.assertEqual((small["v"], small["source"]), ("ok", "stima"))
        self.assertGreater(big["need_vram"], small["need_vram"] + 10)

    def test_a_bigger_ngram_table_needs_more_ram(self):
        q5 = {"name": "Swift-Qwen4-35B-A3B-Q5_K_M", "family": "qwen4", "bytes": round(25.2 * 2 ** 30), "ctx": 131072}
        own = self.ask(**q5, ple=round(14.3 * 2 ** 30))
        self.assertAlmostEqual(own["need_ram"] - self.ask(**q5)["need_ram"], 14.3 - 10.7, delta=0.2)
        self.assertEqual(own["v"], "lento")

    def test_strata_packs(self):
        self.assertEqual(self.ask(name="Qwen4-35B-A3B-Compact-v3", family="qwen4", bytes=15262613504, strata=True)["v"], "ok")
        ultra = self.ask(name="Qwen4-35B-A3B-Ultra-Pi-Agent-v3", family="qwen4", bytes=28078309376, strata=True)
        self.assertEqual(ultra["v"], "lento")
        self.assertGreater(ultra["ssd"], 0)

    def test_other_families(self):
        self.assertEqual(self.ask(name="NemoChonk-Nano-95B-A7B-Compact", family="nemochonk")["source"], "motore")
        self.assertIn(self.ask(name="Inkling-2-Mini-SQv2-20", family="inkling", bytes=round(18 * 2 ** 30))["v"], ("ok", "lento"))
        self.assertEqual(self.ask(name="Hy4-Flash-SQ-64", family="hy4", bytes=round(57.8 * 2 ** 30))["v"], "lento")

    def test_a_card_is_never_shown_fuller_than_it_is(self):
        for item in ({"name": "UD-Q8_K_XL", "family": "qwen4", "ctx": 262144}, {"name": "NemoChonk-Nano-95B-A7B-Ultra", "family": "nemochonk"}):
            f = self.ask(**item)
            self.assertLessEqual(f["vram"], HW["vram_gib"])
            self.assertLessEqual(f["ram"], HW["ram_gib"])

    def test_broken_helper_becomes_a_reason_not_a_crash(self):
        f = strata.fits(HW, [{"id": "x", "name": "a", "family": "qwen4", "bytes": 0, "ctx": None, "kv": None}], python=Path("C:/non/esiste.exe"))["x"]
        self.assertEqual(f["v"], "?")
        self.assertIn("Strata", f["why"])

    def test_nothing_is_written_in_the_strata_folder(self):
        before = sorted(p for p in strata.CONTROL.rglob("*.pyc"))
        self.ask(name="GSQ-RCO-IQ3_S", family="qwen4")
        self.assertEqual(before, sorted(p for p in strata.CONTROL.rglob("*.pyc")))


class ListTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        # copie dei profili con i pesi in una cartella finta: i test non dipendono dai file di questo PC
        self.weights = self.dir / "pesi"
        self.weights.mkdir()
        for p in FIX.glob("strata-*.json"):
            j = json.loads(p.read_text(encoding="utf-8"))
            for i, a in enumerate(j["args"]):
                if j["args"][i - 1] in ("--model", "--native", "--ple-gguf") and "\\" in str(a):
                    f = self.weights / Path(a).name
                    f.write_bytes(b"peso")
                    j["args"][i] = str(f)
            (self.dir / p.name).write_text(json.dumps(j), encoding="utf-8")
        self.asked = []

    def fake_fits(self, hw, items):
        self.asked = items
        return {i["id"]: {"v": "ok", "why": "", "source": "motore"} for i in items}

    def models(self, rows=()):
        return strata.list_models(HW, list(rows), install_dir=self.dir, fits=self.fake_fits)

    def test_an_installed_model_says_where_it_comes_from(self):
        plain, self.fake = self.models()[0], self.fake_fits
        self.fake_fits = lambda hw, items: {k: {**v, "repo": "tizio/q"} for k, v in self.fake(hw, items).items()}
        got = next(m for m in self.models() if m["id"] in [i["id"] for i in self.asked])
        self.assertEqual((got["repo"], got["author"], "repo" in got["fit"]), ("tizio/q", "tizio", False))
        self.assertEqual((plain["repo"], plain["author"]), (None, "installato"))

    def test_one_strange_profile_does_not_hide_the_others(self):
        normal = len(self.models())
        good = profile("nemochonk-compact")
        for i, bad in enumerate(([1, 2], None, {**good, "model_name": 7}, {**good, "nemochonk_plan": {"ssd_gib": None}}, {**good, "nemochonk_plan": {}},
                                 {**good, "nemochonk_plan": "x"})):
            (self.dir / f"strata-strano{i}.json").write_text(json.dumps(bad), encoding="utf-8")
        self.assertEqual(len(self.models()), normal + 3)  # i tre con un piano rotto restano, con la memoria ricalcolata

    def test_the_second_part_of_a_qwen4_gguf_is_its_table(self):
        r = row("ukisai/Swift-Qwen4-35B-A3B-GGUF", "Swift-Qwen4-35B-A3B-Q5_K_M", 25)
        r["files"] = [{**r["files"][0], "bytes": b} for b in (100, 40)]
        self.models([r])
        asked = next(i for i in self.asked if "Q5_K_M" in i["id"])
        self.assertEqual((asked["bytes"], asked["ple"]), (100, 40))

    def test_installed_profiles(self):
        ms = {m["version"]: m for m in self.models()}
        self.assertEqual(len(ms), 4)
        self.assertTrue(all(m["path"] for m in ms.values()))
        self.assertEqual(ms[UKISAI]["name"], "Qwen4-35B-A3B UkisAI GSQ-RCO-IQ3_S")

    def test_components_with_an_update(self):
        report = {"engine": {"status": "current", "installed": {"version": "0.1.84"}, "offered": {"version": "0.1.84"}},
                  "shape_engines": [{"title": "NemoChonk", "status": "current", "installed": "1", "offered": "1"},
                                    {"title": "Qwen4-35B-A3B", "status": "available", "installed": "0.1.84", "offered": "0.1.89"}],
                  "control": {"status": "available", "installed": "0.1.87", "offered": "0.1.90"}, "app": {"status": "unknown-installed"}}
        got = strata.check_update(run=lambda *a: json.dumps(report))
        self.assertEqual(got, {"parts": ["motore Qwen4-35B-A3B 0.1.84 → 0.1.89", "Strata Control 0.1.87 → 0.1.90"]})
        with self.assertRaises(ValueError):
            strata.check_update(run=lambda *a: "")

    def test_custom_build_is_the_same_row_as_the_file_it_came_from(self):
        folder = self.weights / "profili"
        folder.mkdir()
        w = self.weights / "preparato.gguf"
        w.write_bytes(b"x")
        (folder / "strata-mio.json").write_text(json.dumps({"model_name": "qwen4-35b-a3b-custom-mio", "display_name": "Mio-Q4", "custom_source": "C:/m/Mio-Q4.gguf",
                                                            "args": ["--native", str(w)]}), encoding="utf-8")
        remote = [{"repo": "tizio/Mio", "author": "tizio", "engine": "strata", "version": "Mio-Q4", "gib": 1, "main_gib": 1, "is_new": False, "updated": "",
                   "files": [{"path": "Mio-Q4.gguf", "bytes": 9, "sha256": None}]}]
        rows = strata.list_models(HW, remote, folder, fits=lambda hw, items: {i["id"]: {"v": "?", "source": "stima"} for i in items})
        self.assertEqual([(m["author"], bool(m["path"])) for m in rows], [("tizio", True)])

    def test_only_the_version_strata_installs_is_listed(self):
        def r(v, author="strata-engine"):
            return {"repo": f"{author}/Q", "author": author, "engine": "strata", "version": v, "gib": 1, "main_gib": 1, "is_new": False, "updated": "",
                    "files": [{"path": v + ".strata", "bytes": 9, "sha256": None}]}
        remote = [r("Q-Compact"), r("Q-Compact-v3"), r("Q-SQ-20"), r("Q-SQv2-20"), r("Q-SQ-15"), r("Altro", "tizio"), r("Altro-v3", "tizio")]
        rows = strata.list_models(HW, remote, self.weights / "vuota", fits=lambda hw, items: {i["id"]: {"v": "?", "source": "stima"} for i in items})
        self.assertEqual([m["version"] for m in rows], ["Q-Compact-v3", "Q-SQv2-20", "Q-SQ-15", "Altro", "Altro-v3"])

    def test_profile_without_its_weights_is_not_installed(self):
        gone = next(self.weights.glob("trunk40-UkisAI*"))
        gone.unlink()
        m = next(m for m in self.models() if m["version"] == UKISAI)
        self.assertIsNone(m["path"])
        self.assertIn(gone.name, m["note"])
        self.assertTrue(all(x["path"] for x in self.models() if x["version"] != UKISAI))

    def test_plan_already_written_by_strata_wins(self):
        m = next(m for m in self.models() if m["version"] == "nemochonk-compact")
        f = m["fit"]
        self.assertEqual((f["v"], f["vram"], f["ram"], f["ssd"], f["source"]), ("lento", 14.1, 20.8, 5.1, "motore"))
        self.assertNotIn(m["id"], [i["id"] for i in self.asked])

    def test_fit_uses_the_context_and_cache_of_the_profile(self):
        self.models()
        i = next(i for i in self.asked if "ukisai" in i["id"])
        self.assertEqual((i["ctx"], i["kv"], i["family"]), (262144, "q4_0", "qwen4"))

    def test_remote_versions_are_added(self):
        ms = self.models([row("Yanyun233/Qwen4-35B-A3B-Pi-Agent-v5-Mixed-GGUF", "Qwen4-35B-A3B-v5-Standard-Mixed-IQ3_S", 15.6)])
        m = next(m for m in ms if m["repo"])
        self.assertEqual((m["path"], m["author"], m["is_new"], m["group"]), (None, "Yanyun233", True, m["repo"]))

    def test_split_file_weighs_all_its_parts(self):
        r = row("ukisai/Swift-1.5-Qwen3.8-Flash-Next-GGUF", "Swift-1.5-Qwen3.8-Flash-Next-Q2_K_L", 0.7) | {"gib": 99.9}
        r["files"] = [{**r["files"][0], "bytes": b} for b in (1, 10, 100)]
        self.models([r])
        self.assertEqual(next(i["bytes"] for i in self.asked if "Flash" in i["id"]), 111)

    def test_installed_file_and_its_repository_are_one_model(self):
        r = row("strata-engine/NemoChonk-Nano-95B-A7B-Preview-Strata", "NemoChonk-Nano-95B-A7B-Compact", 35.5, "strata")
        ms = [m for m in self.models([r]) if "nemochonk" in m["id"].lower()]
        self.assertEqual(len(ms), 1)
        self.assertEqual((ms[0]["author"], ms[0]["repo"]), ("strata-engine", r["repo"]))
        self.assertTrue(ms[0]["path"])

    def test_versions_of_a_repository_share_the_name(self):
        ms = self.models([row("strata-engine/Hy4-Flash-Strata", "Hy4-Flash-SQ-64", 57.8), row("strata-engine/Hy4-Flash-Strata", "Hy4-Flash-SQ-96", 83.4)])
        self.assertEqual({m["name"] for m in ms if m["repo"]}, {"Hy4-Flash"})

    def test_custom_build_shows_its_name(self):
        p = profile(UKISAI) | {"custom": True, "display_name": "Pi Agent v5", "model_name": "qwen4custom-pi"}
        (self.dir / "strata-qwen4custom-pi.json").write_text(json.dumps(p), encoding="utf-8")
        self.assertIn("Pi Agent v5", [m["name"] for m in self.models()])

    def test_unreadable_profile_does_not_hide_the_others(self):
        (self.dir / "strata-rotto.json").write_text("{", encoding="utf-8")
        self.assertEqual(len(self.models()), 4)

    def test_no_secret_leaves_the_module(self):
        p = profile(UKISAI) | {"api_key": "sk-segreto", "mcp_servers": {"x": {"env": {"TOKEN": "sk-segreto"}}}}
        (self.dir / f"strata-{UKISAI}.json").write_text(json.dumps(p), encoding="utf-8")
        self.assertNotIn("sk-segreto", json.dumps(self.models()))

    def test_what_the_other_modules_need_survives_the_reading(self):
        """Dalla lista vera, non da un profilo scritto a mano: chiave, originale e visione si trovano ancora."""
        p = profile(UKISAI) | {"api_key": "sk-segreto", "custom_source": "C:/m/Mio.gguf", "vision": {"on": True}}
        weights = self.dir / "pesi.gguf"
        weights.write_bytes(b"x")
        p["args"] = [str(weights) if strata._is_path(a) else a for a in p["args"] if a != "--vision"]
        (self.dir / f"strata-{UKISAI}.json").write_text(json.dumps(p), encoding="utf-8")
        m = next(m for m in self.models() if m["version"] == p["model_name"])
        with mock.patch.dict("os.environ", {"STRATA_API_KEY": ""}):
            self.assertEqual(strata.api_key(m), ("sk-segreto", "profilo"))
        self.assertEqual((m["profile"]["custom_source"], m["profile"]["vision"]), ("C:/m/Mio.gguf", True))
        self.assertEqual(strata.choices(m, [], HW)["vision"], [False, True])

    def test_with_loop_strata_keeps_the_drafter_off(self):
        m = {"version": "qwen4-35b-a3b-gsq", "auto_drafter": "dflash2", "profile": {"args": ["--loop-adapter", "a", "--loop-passes", "2"]}}
        got = strata.choices(m, [{"key": "drafting", "value": "auto"}, {"key": "max-context", "value": "131072"}], HW)["drafters"]
        self.assertEqual([(d["id"], d["current"]) for d in got], [("off", True)])

    def test_ids_are_unique(self):
        rows = [r for r in json.loads((FIX / "hf-rows.json").read_text(encoding="utf-8")) if r["engine"] == "strata"]
        ids = [m["id"] for m in self.models(rows)]
        self.assertEqual(len(ids), len(set(ids)))


class CartellaTest(unittest.TestCase):
    """L'installer di Strata lascia scegliere la cartella."""
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(strata.move, strata.HOME)
        self.root = Path(tmp.name) / "Mia Strata"
        for f in ("control/bin/strata.cmd", "control/python/python.exe", "control/strata.py", "strata-desktop.exe"):
            (self.root / f).parent.mkdir(parents=True, exist_ok=True)
            (self.root / f).touch()

    def test_dopo_lo_spostamento_tutto_si_cerca_li(self):
        strata.move(self.root)
        self.assertEqual(strata.home(), {"path": str(self.root), "problem": None})
        self.assertEqual((strata.CMD, strata.PYTHON), (self.root / "control/bin/strata.cmd", self.root / "control/python/python.exe"))

    def test_va_bene_anche_una_cartella_dentro(self):
        for given in (self.root, self.root / "strata-desktop.exe", self.root / "control", self.root / "control/bin"):
            self.assertEqual(strata.settle(given), self.root, given)
        for other in (self.root.parent, self.root / "altro/ancora"):
            self.assertIn("non c'è Strata", strata.lacks(strata.settle(other)))

    def test_si_trova_dal_registro_di_windows(self):
        with mock.patch.object(strata, "USUAL", self.root / "manca"):
            with mock.patch.object(strata, "_registered", return_value=[Path("Z:/sparita"), self.root]):
                self.assertEqual(strata.search({}), self.root)
            with mock.patch.object(strata, "_registered", return_value=[]):
                self.assertIsNone(strata.search({}))

    def test_il_registro_mette_le_virgolette(self):
        import winreg
        key = mock.MagicMock()
        with mock.patch.object(winreg, "OpenKey", return_value=key), mock.patch.object(winreg, "QueryValueEx", return_value=(f'"{self.root}"', 1)):
            self.assertEqual(set(strata._registered()), {self.root})
        with mock.patch.object(winreg, "OpenKey", side_effect=FileNotFoundError):
            self.assertEqual(strata._registered(), [])


@unittest.skipUnless(strata.PYTHON.is_file(), "Strata non installata")
class NewestControl(unittest.TestCase):
    def test_sums_are_done_with_the_control_that_strata_update_installed(self):
        """strata update mette la versione nuova in un'altra cartella: quella dell'app resta vecchia."""
        with tempfile.TemporaryDirectory() as tmp:
            new = Path(tmp) / "control/999.0.0"
            for f in ("python/python.exe", "strata.py", "strata_control/__init__.py", "strata_cli/__init__.py"):
                (new / f).parent.mkdir(parents=True, exist_ok=True)
                (new / f).write_text("")
            (new / "VERSION").write_text("999.0.0")
            ask = "import sys; sys.argv = ['x']; sys.path.insert(0, sys.argv.pop() and %r); import strata_fit; print(strata_fit.newest(%r)); import strata_control; print(strata_control.__file__)" % (str(strata.HERE), str(strata.CONTROL))
            run = lambda: subprocess.run([str(strata.PYTHON), "-B", "-c", ask], env={**strata.env(), "STRATA_COMPONENTS_DIR": tmp}, capture_output=True, text=True).stdout
            self.assertNotIn("999.0.0", run() or "999.0.0")  # nessun puntatore: resta quella dell'app
            (Path(tmp) / "control/active.json").write_text(json.dumps({"version": "999.0.0", "folder": "999.0.0"}))
            self.assertEqual(run().count("999.0.0"), 2)
        self.assertIn(strata.LOCAL / "Strata/components/control/active.json", strata.watched())


if __name__ == "__main__":
    unittest.main()
