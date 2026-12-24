import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import basalt

FIX = Path(__file__).parent / "fixtures"
HW = {"gpu": "RTX 5090 Laptop", "vram_gib": 15.9, "ram_gib": 31.8, "disks": {}}
DOCS = (FIX / "basalt-configuration.md").read_text(encoding="utf-8")
KNOWN = json.loads((FIX / "basalt-models.json").read_text(encoding="utf-8"))["models"]


def row(repo, version, gib, **more):
    return {"repo": repo, "author": repo.split("/")[0], "engine": "basalt", "version": version, "gib": gib, "main_gib": gib,
            "files": [{"path": version + ".basalt", "bytes": round(gib * 2 ** 30), "sha256": "a" * 64}],
            "created": "", "updated": "2026-12-18T12:15:50.000Z", "is_new": False, **more}


def pack(size):
    """Un finto .basalt: l'intestazione vera dichiara la dimensione dell'intero file al byte 16."""
    return (b"BASALTMF" + (2).to_bytes(4, "little") + (1).to_bytes(4, "little") + size.to_bytes(8, "little")).ljust(size, b"\0")


class FitTest(unittest.TestCase):
    def fit(self, name, gib, hw=HW, **kw):
        return basalt.fit(basalt.definition(name, KNOWN), gib, hw, **kw)

    def test_same_verdicts_as_the_old_launcher(self):
        for name, gib, v in (("Qwen4-35B-A3B", 32, "ok"), ("Gemma-4-12B", 13.4, "limite"), ("Mistral-5-Nano", 55.1, "lento"),
                             ("Muse-Glimmer-1.5-30B", 18, "no"), ("DeepSeek-V4.1-Flash", 242.1, "no"), ("Inkling-2-Mini", 18.3, "ok"),
                             ("Gemma-4-26B-A4B", 17.2, "ok"), ("Qwen3.8-Flash-Next", 65.6, "lento"), ("Qwen3.8-27B", 19.7, "no")):
            self.assertEqual(self.fit(name, gib)["v"], v, name)

    def test_where_the_weights_go(self):
        f = self.fit("Qwen4-35B-A3B", 32)
        self.assertEqual((f["vram"], f["ram"], f["ssd"], f["table"], f["source"]), (12.9, 8.4, 0, 10.7, "stima"))
        f = self.fit("Mistral-5-Nano", 55.1)
        self.assertEqual((f["vram"], f["ram"], f["ssd"]), (12.9, 14.3, 27.9))
        self.assertEqual(self.fit("Muse-Glimmer-1.5-30B", 18)["missing"], 4.5)

    def test_numbers_never_contradict_the_verdict(self):
        for name in ("Gemma-4-12B", "Qwen4-35B-A3B", "Inkling-2-Mini", "Mistral-5-Nano"):
            for tenth in range(5, 1200):
                f = self.fit(name, tenth / 10)
                self.assertTrue(all(f[k] >= 0 for k in ("vram", "ram", "ssd", "table")), (name, tenth / 10, f))
                self.assertEqual(f["missing"] is not None and f["missing"] > 0, f["v"] == "no" and f["ssd"] == 0, (name, tenth / 10, f))

    def test_parts_add_up_to_the_file(self):
        for name, gib in (("Qwen4-35B-A3B", 32), ("Mistral-5-Nano", 55.1), ("Inkling-2-Mini", 18.3), ("Gemma-4-12B", 13.4), ("Hy4-flash", 147.8)):
            f = self.fit(name, gib)
            self.assertAlmostEqual(f["vram"] + f["ram"] + f["ssd"] + f["table"], gib, delta=0.15, msg=name)

    def test_unknown_is_a_question_mark_not_a_guess(self):
        self.assertEqual(self.fit("Modello-Mai-Visto", 20)["v"], "?")
        self.assertEqual(self.fit("Qwen4-35B-A3B", 32, hw={**HW, "vram_gib": None})["v"], "?")
        self.assertIsNone(self.fit("Modello-Mai-Visto", 20)["vram"])

    def test_no_ssd_means_no_streaming(self):
        self.assertEqual(self.fit("Mistral-5-Nano", 55.1, ssd=False)["v"], "no")
        self.assertEqual(self.fit("Qwen4-35B-A3B", 32, ssd=False)["v"], "ok")

    def test_model_new_in_the_repository_is_estimated_and_says_so(self):
        d = basalt.definition("Nuovo-20B", [*KNOWN, {"id": "Nuovo-20B", "name": "Nuovo", "type": "dense", "input": ["text"], "expertsInRam": False}])
        f = basalt.fit(d, 10, HW)
        self.assertEqual(f["v"], "ok")
        self.assertIn("modello nuovo", f["why"])


class DefaultsTest(unittest.TestCase):
    def rows(self, model_id, saved=None):
        m = {"id": "x", "model_id": model_id}
        return {r["key"]: r for r in basalt.params(m, saved or {}, docs=DOCS, known=KNOWN)}

    def test_defaults_come_from_the_installed_docs(self):
        r = self.rows("Qwen4-35B-A3B")
        self.assertEqual({k: r[k]["default"] for k in ("max-context", "kv", "max-running", "ram-reserve-mib", "prompt-cache", "vision", "stall-seconds", "ple-io", "spec")},
                         {"max-context": "8192", "kv": "fp16", "max-running": "1", "ram-reserve-mib": "2048", "prompt-cache": "6", "vision": "off",
                          "stall-seconds": "60", "ple-io": "direct", "spec": "8"})
        self.assertIn("docs", r["kv"]["default_source"])

    def test_a_changed_default_in_the_docs_is_followed(self):
        docs = DOCS.replace("| `ram-reserve-mib` | entry or engine | MiB | 2048 |", "| `ram-reserve-mib` | entry or engine | MiB | 3072 |")
        self.assertNotEqual(docs, DOCS)
        r = {x["key"]: x for x in basalt.params({"id": "x", "model_id": "Qwen4-35B-A3B"}, {}, docs=docs, known=KNOWN)}
        self.assertEqual(r["ram-reserve-mib"]["default"], "3072")

    def test_per_model_defaults(self):
        kv = {i: self.rows(i)["kv"]["default"] for i in ("Mistral-5-Nano", "DeepSeek-V4.1-Flash", "Gemma-4-12B", "Muse-Glimmer-1.5-30B", "Qwen3.8-Flash-Next")}
        self.assertEqual(kv, {"Mistral-5-Nano": "fp8", "DeepSeek-V4.1-Flash": "fp8", "Gemma-4-12B": "fp16", "Muse-Glimmer-1.5-30B": "fp16", "Qwen3.8-Flash-Next": "fp16"})
        spec = {i: self.rows(i)["spec"]["default"] for i in ("Mistral-5-Nano", "Qwen3.8-27B", "Hy4-flash", "Inkling-2-Mini", "Gemma-4-12B")}
        self.assertEqual(spec, {"Mistral-5-Nano": "4", "Qwen3.8-27B": "16", "Hy4-flash": "6", "Inkling-2-Mini": "8", "Gemma-4-12B": "0"})
        r = self.rows("Mistral-5-Nano")["max-context"]  # 32768 è nella guida, ma se non glielo si dice il motore parte con 8192
        self.assertEqual((r["default"], r["value"]), ("8192", "131072"))
        self.assertEqual(self.rows("Mistral-5-Nano")["resident-budget-gib"]["value"], "6")

    def test_kv_choices_follow_the_docs_of_the_installed_version(self):
        self.assertEqual(self.rows("Qwen4-35B-A3B")["kv"]["options"], ["fp16", "int8", "nvfp4", "k8v4", "k8v5"])
        self.assertEqual(self.rows("Mistral-5-Nano")["kv"]["options"], ["fp8", "int8"])
        docs = DOCS.replace("Mistral 5 Nano: `fp8`, `int8`", "Mistral 5 Nano: `fp8`, `int8`, `fp4`")
        self.assertNotEqual(docs, DOCS)
        r = {x["key"]: x for x in basalt.params({"id": "x", "model_id": "Mistral-5-Nano"}, {}, docs=docs, known=KNOWN)}
        self.assertEqual(r["kv"]["options"], ["fp8", "int8", "fp4"])
        r = {x["key"]: x for x in basalt.params({"id": "x", "model_id": "Mistral-5-Nano"}, {}, docs="", known=KNOWN)}
        self.assertEqual(r["kv"]["options"], ["fp8", "int8"])

    def test_advice_measured_on_another_version_says_so(self):
        real = basalt.version
        self.addCleanup(setattr, basalt, "version", real)
        basalt.version = lambda: "0.10.0"
        self.assertNotIn("verificato", self.rows("Qwen4-35B-A3B")["kv"]["why"])
        basalt.version = lambda: "0.11.0"
        self.assertIn("verificato con Basalt 0.10.0", self.rows("Qwen4-35B-A3B")["kv"]["why"])

    def test_no_declared_default(self):
        self.assertEqual(self.rows("Qwen4-35B-A3B")["vram-reserve-mib"]["default"], "deciso dal modello")
        self.assertEqual(self.rows("Qwen4-35B-A3B")["reasoning-effort"]["default"], "deciso dal modello")

    def test_missing_docs_do_not_invent_a_default(self):
        r = {x["key"]: x for x in basalt.params({"id": "x", "model_id": "Qwen4-35B-A3B"}, {}, docs="", known=KNOWN)}
        self.assertEqual(r["ram-reserve-mib"]["default"], "non dichiarato")

    def test_only_the_parameters_the_model_accepts(self):
        self.assertIn("ple-io", self.rows("Qwen4-35B-A3B"))
        self.assertIn("drafter", self.rows("Qwen4-35B-A3B"))
        gemma = self.rows("Gemma-4-12B")
        for k in ("ple-io", "drafter", "vision", "media-cache", "stall-seconds", "reasoning-effort"):
            self.assertEqual(k in gemma, k == "reasoning-effort", k)

    def test_only_the_drafters_inside_the_file(self):
        """Senza la parte dmtp Basalt usa DFlash 2 senza dirlo: la pagina non deve chiamarlo DMTP."""
        def look(names, saved=None):
            head = bytearray(pack(65536)); head[12:16] = len(names).to_bytes(4, "little")
            for i, n in enumerate(names):
                head[64 + 128 * i:64 + 128 * i + len(n)] = n.encode()
            with tempfile.TemporaryDirectory() as d:
                (f := Path(d) / "x.basalt").write_bytes(head)
                r = next(x for x in basalt.params({"id": "x", "model_id": "Qwen4-35B-A3B", "path": str(f)}, saved or {}, docs=DOCS, known=KNOWN) if x["key"] == "drafter")
            return r["options"], r["default"], r["value"]
        self.assertEqual(look(["dense", "dflash2", "mtp/dense", "mtp/experts"]), (["dflash2", "mtp"], "dflash2", "dflash2"))
        self.assertEqual(look(["dflash2", "mtp/dense"], {"drafter": "dmtp"})[2], "dflash2")
        self.assertEqual(look(["dflash2", "mtp/dense"], {"drafter": "mtp"})[2], "mtp")
        self.assertEqual(look(["dmtp", "dflash2", "mtp/dense"]), (["dmtp", "dflash2", "mtp"], "dmtp", "dmtp"))
        self.assertEqual(look(["dense"]), (["dmtp", "dflash2", "mtp"], "dmtp", "dmtp"))  # indice che non si capisce: decide la guida

    def test_choosing_the_default_follows_the_engine(self):
        r = self.rows("Qwen4-35B-A3B", {"kv": "default", "vram-reserve-mib": "default"})
        self.assertEqual((r["kv"]["value"], r["vram-reserve-mib"]["value"]), ("fp16", "deciso dal modello"))

    def test_value_is_saved_then_recommended_then_default(self):
        r = self.rows("Qwen4-35B-A3B", {"max-context": "132000"})
        self.assertEqual((r["max-context"]["value"], r["max-context"]["recommended"]), ("132000", "262144"))
        self.assertEqual(r["kv"]["value"], "int8")
        self.assertIn("nvfp4", r["kv"]["why"])
        self.assertEqual((r["drafter"]["value"], r["drafter"]["recommended"]), ("dmtp", None))
        self.assertEqual(r["vision"]["recommended"], "dynamic")


class ListTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

    def models(self, rows, known=KNOWN, remote_known=()):
        return basalt.list_models(HW, rows, models_dir=self.dir, known=known, remote_known=remote_known)

    def test_remote_and_downloaded_file_are_one_model(self):
        r = row("ukisai/Swift-Qwen4-35B-A3B-Basalt", "Swift-Qwen4-35B-A3B-NVFP4", 32)
        r["files"][0]["bytes"] = 5
        (self.dir / "Swift-Qwen4-35B-A3B-NVFP4.basalt").write_bytes(b"12345")
        m, = [m for m in self.models([r]) if m["repo"] == r["repo"]]
        self.assertEqual(m["path"], str(self.dir / "Swift-Qwen4-35B-A3B-NVFP4.basalt"))
        self.assertEqual((m["author"], m["model_id"], m["fit"]["v"]), ("ukisai", "Qwen4-35B-A3B", "ok"))

    def test_half_downloaded_file_is_not_installed(self):
        r = row("jesdga/Qwen4-35B-A3B-Basalt", "Qwen4-35B-A3B-NVFP4", 32)
        for content in (b"12345", pack(200)[:150]):  # non e' un modello; intestazione che promette piu' byte di quelli presenti
            (self.dir / "Qwen4-35B-A3B-NVFP4.basalt").write_bytes(content)
            m, = [m for m in self.models([r]) if m["repo"] == r["repo"]]
            self.assertIsNone(m["path"])
            self.assertIn("incompleto", m["note"])

    def test_file_republished_by_its_author_stays_installed(self):
        r = row("jesdga/Qwen4-35B-A3B-Basalt", "Qwen4-35B-A3B-NVFP4", 32)
        (self.dir / "Qwen4-35B-A3B-NVFP4.basalt").write_bytes(pack(200))
        ms = [m for m in self.models([r]) if m["version"] == "Qwen4-35B-A3B-NVFP4"]
        self.assertEqual([m["path"] for m in ms], [str(self.dir / "Qwen4-35B-A3B-NVFP4.basalt")])
        self.assertTrue(ms[0]["newer"])
        self.assertIn("nuova versione", ms[0]["note"])
        self.assertEqual(ms[0]["local_bytes"], 200)

    def test_drafter_is_read_from_the_header(self):
        def head(*names, magic=b"BASALTMF"):
            table = b"".join(n.encode().ljust(128, b"\0") for n in names)
            return (magic + (2).to_bytes(4, "little") + len(names).to_bytes(4, "little")).ljust(64, b"\0") + table
        m = lambda sha, mid="Qwen4-35B-A3B": {"model_id": mid, "path": None, "repo": "a/b", "files": [{"path": "x.basalt", "sha256": sha}]}
        far = lambda body: mock.patch.object(basalt.files, "head", lambda repo, path: lambda n: body)
        with far(head("model/a", "mtp/x", "dflash2/y")):
            self.assertEqual(basalt.drafter(m("1"), {}), {"how": "in", "name": "MTP, DFlash 2", "bytes": 0})
        with far(b"nessuno la rilegge"):
            self.assertEqual(basalt.drafter(m("1"), {})["how"], "in")
            self.assertEqual(basalt.drafter(m("2"), {})["how"], "?")
        with far(head("model/a")):
            self.assertEqual(basalt.drafter(m("3"), {})["how"], "none")
            self.assertEqual(basalt.drafter(m("4", "Inkling-2-Mini"), {})["name"], "DSpark")  # sta tra i pesi, senza una parte sua
        with mock.patch.object(basalt.files, "head", side_effect=OSError("rete")):
            self.assertEqual(basalt.drafter(m("5"), {})["how"], "?")
        (self.dir / "x.basalt").write_bytes(head("model/a", "dspark/x"))
        here = {**m("6"), "path": str(self.dir / "x.basalt")}
        self.assertTrue(basalt.drafted(here))
        (self.dir / "x.basalt").write_bytes(head("model/a"))
        self.assertFalse(basalt.drafted(here))

    def test_file_of_unknown_origin_is_listed(self):
        (self.dir / "Qwen4-35B-A3B-mio.basalt").write_bytes(b"1")
        m, = [m for m in self.models([]) if m["path"]]
        self.assertEqual((m["version"], m["model_id"], m["author"]), ("Qwen4-35B-A3B-mio", "Qwen4-35B-A3B", "solo sul PC"))

    def test_one_repository_with_different_models(self):
        ms = self.models([row("jesdga/Gemma-4-Basalt", "Gemma-4-12B-it-F8", 13.4), row("jesdga/Gemma-4-Basalt", "Gemma-4-31B-it-NVFP4-F8", 24.3)])
        got = {m["version"]: (m["model_id"], m["fit"]["v"]) for m in ms if m["version"]}
        self.assertEqual(got, {"Gemma-4-12B-it-F8": ("Gemma-4-12B", "limite"), "Gemma-4-31B-it-NVFP4-F8": ("Gemma-4-31B", "no")})

    def test_versions_are_grouped_by_model_not_only_by_repository(self):
        rows = [row("jesdga/Gemma-4-Basalt", "Gemma-4-12B-it-F8", 13.4), row("jesdga/Gemma-4-Basalt", "Gemma-4-31B-it-NVFP4-F8", 24.3),
                row("Yanyun233/Qwen4-35B-A3B-Pi-Agent-v5-Basalt", "Qwen4-35B-A3B-Pi-Agent-v5-Standard-NVFP4", 31.9),
                row("Yanyun233/Qwen4-35B-A3B-Pi-Agent-v5-Basalt", "Qwen4-35B-A3B-Pi-Agent-v5-Uncensored-NVFP4", 31.9)]
        ms = {m["version"]: m for m in self.models(rows) if m["version"]}
        self.assertEqual({m["name"] for m in ms.values()}, {"Gemma 4 12B", "Gemma 4 31B", "Qwen4-35B-A3B-Pi-Agent-v5"})
        self.assertEqual(len({m["group"] for m in ms.values()}), 3)

    def test_catalog_of_the_repository_is_saved_and_used(self):
        new = {"id": "Nuovo-20B", "name": "Nuovo", "type": "dense", "input": ["text"], "expertsInRam": False, "pack": None}
        basalt.fetch_catalog(self.dir, fetch=lambda url: json.dumps({"models": [*KNOWN, new]}).encode())
        self.assertEqual(basalt.catalog(self.dir)[-1], new)
        with self.assertRaises(ValueError):
            basalt.fetch_catalog(self.dir, fetch=lambda url: b"<html>")
        self.assertEqual(basalt.catalog(self.dir)[-1], new)

    def test_supported_model_without_a_followed_file_is_still_listed(self):
        ms = {m["model_id"]: m for m in self.models([])}
        self.assertEqual(set(ms), {k["id"] for k in KNOWN})
        self.assertEqual(ms["GLM-5.3-Flash"]["fit"]["v"], "no")

    def test_model_only_the_newer_basalt_knows(self):
        new = {"id": "Nuovo-20B", "name": "Nuovo", "type": "dense", "input": ["text"], "expertsInRam": False, "pack": None}
        m, = [m for m in self.models([], remote_known=[*KNOWN, new]) if m["model_id"] == "Nuovo-20B"]
        self.assertTrue(m["needs_update"])

    def test_ids_are_unique(self):
        rows = json.loads((FIX / "hf-rows.json").read_text(encoding="utf-8")) if (FIX / "hf-rows.json").exists() else []
        ids = [m["id"] for m in self.models([r for r in rows if r["engine"] == "basalt"])]
        self.assertEqual(len(ids), len(set(ids)))

    def test_latest_release(self):
        got = basalt.check_update(fetch=lambda url: json.dumps({"tag_name": "v0.11.0", "assets": []}).encode())
        self.assertEqual(got["latest"], "0.11.0")

    def test_missing_folder_is_an_empty_folder(self):
        self.assertTrue(basalt.list_models(HW, [], models_dir=self.dir / "assente", known=KNOWN))


class CartellaTest(unittest.TestCase):
    """Basalt puo' stare dove vuole l'utente."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(basalt.move, basalt.ROOT)
        self.root = Path(self.tmp.name) / "Mio Basalt"
        (self.root / "models").mkdir(parents=True)

    def install(self, version="0.10.0"):
        exe = self.root / f"basalt-v{version}-windows-x64" / "bin" / "basalt.exe"
        exe.parent.mkdir(parents=True)
        exe.write_bytes(b"")
        (self.root / "version.txt").write_text(version, encoding="utf-8")

    def test_dopo_lo_spostamento_tutto_si_cerca_li(self):
        self.install()
        (self.root / "models/a.basalt").write_bytes(b"")
        basalt.move(self.root)
        self.assertEqual(basalt.version(), "0.10.0")
        self.assertIn(self.root / "models/a.basalt", basalt.watched())
        self.assertEqual(basalt.home(), {"path": str(self.root), "problem": None})

    def test_dice_cosa_manca(self):
        self.assertIn("basalt-v", basalt.lacks(self.root))
        (self.root / "version.txt").write_text("0.10.0", encoding="utf-8")
        self.assertIn("basalt.exe", basalt.lacks(self.root))
        (self.root / "version.txt").write_text("../../altro", encoding="utf-8")
        self.assertIn("version.txt", basalt.lacks(self.root))

    def test_va_bene_anche_la_cartella_della_versione_o_il_programma(self):
        self.install()
        version = self.root / "basalt-v0.10.0-windows-x64"
        for given in (self.root, version, version / "bin", version / "bin/basalt.exe"):
            self.assertEqual(basalt.settle(given), self.root, given)
        for other in ("models", "basalt-v0.10.0-windows-x64/docs", "scritta/male"):
            self.assertEqual(basalt.settle(self.root / other), self.root / other)
        newer = self.root / "basalt-v0.11.0-windows-x64/bin"
        newer.mkdir(parents=True)
        (newer / "basalt.exe").touch()
        with self.assertRaisesRegex(ValueError, "0.10.0"):  # version.txt dice l'altra
            basalt.settle(newer)
        self.assertEqual(basalt.settle(self.root.parent / "altro"), self.root.parent / "altro")  # non e' Basalt: lo dice lacks

    def test_una_cartella_rinominata_lo_dice(self):
        self.install()
        (self.root / "basalt-v0.10.0-windows-x64").rename(self.root / "motore")
        self.assertIn("rinominata", basalt.lacks(basalt.settle(self.root / "motore")))


class RicercaTest(unittest.TestCase):
    """Basalt si trova da solo, ovunque sia stato estratto."""
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.disk = Path(tmp.name)
        for p in (mock.patch.object(basalt, "USUAL", self.disk / "manca"), mock.patch.object(basalt.Path, "home", return_value=self.disk / "utente")):
            p.start()
            self.addCleanup(p.stop)

    def engine(self, where, v="0.10.0", ready=False):
        folder = self.disk / where / f"basalt-v{v}-windows-x64"
        (folder / "bin").mkdir(parents=True)
        (folder / "bin/basalt.exe").touch()
        if ready:
            (folder / ".venv").mkdir()
        return self.disk / where

    def search(self, **disk):
        return basalt.search({str(self.disk): {"removable": False, **disk}})

    def test_niente(self):
        self.assertIsNone(self.search())

    def test_nelle_cartelle_del_disco_e_in_quelle_dell_utente(self):
        where = self.engine("Programmi/IA/Motore")
        self.assertEqual(self.search(), where)
        self.assertIsNone(self.search(removable=True))  # una chiavetta puo' sparire
        self.assertEqual(basalt.search({}), None)
        home = self.engine("utente/Downloads/basalt-v0.10.0-windows-x64")  # «Estrai tutto» di Windows
        self.assertEqual(basalt.search({}), home)

    def test_tra_piu_copie_vince_quella_pronta_poi_la_piu_nuova(self):
        self.engine("a", "0.9.0")
        new = self.engine("b", "0.11.0")
        self.assertEqual(self.search(), new)
        ready = self.engine("c", "0.10.0", ready=True)
        self.assertEqual(self.search(), ready)

    def test_la_cartella_solita_viene_prima(self):
        self.engine("a", "0.11.0", ready=True)
        usual = self.engine("solita", "0.9.0")
        with mock.patch.object(basalt, "USUAL", usual):
            self.assertEqual(self.search(), usual)


if __name__ == "__main__":
    unittest.main()
