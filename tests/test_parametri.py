"""I parametri di un avvio, come li sceglie l'app di Strata: cio' che si vede e' cio' che il motore riceve."""
import json
import subprocess
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

import launcher
import strata
import strata_fit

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
        self.assertEqual(self.run_with(m, {})["nemochonk_vision_device"], "cpu")  # come dice il profilo
        self.assertNotIn("vision-mode", self.rows(m))

    def test_strata_says_where_the_reader_goes(self):
        """Da 0.2.47 NemoChonk lo tiene sulla scheda anche sotto i 24 GB: la regola si chiede alla versione installata."""
        new, old = {"vision": {"where": "gpu"}}, {"vision": {"where": "cpu"}}
        was_gpu = {"nemochonk_vision_device": "gpu", "ui_vision_device": "gpu"}
        off = {"nemochonk_vision": None, "nemochonk_vision_device": None, "args": ["--model", "M", "--ctx", "131072"]}
        (self.dir / strata.EYES["nemochonk"][1]).write_bytes(b"x")
        for extras, want in ((new, "gpu"), (old, "cpu"), ({}, "cpu")):
            for more in (was_gpu, off):
                with self.subTest(extras=extras, more=more):
                    self.assertEqual(self.run_with(self.model(NEMO, extras, **more), {"vision": "on"})["nemochonk_vision_device"], want)
        self.assertEqual(self.run_with(self.model(NEMO, new), {"vision": "on"})["nemochonk_vision_device"], "cpu")  # quello che il profilo dice gia'
        self.assertIn("solo mentre legge", self.rows(self.model(NEMO, new))["vision"]["note"])
        self.assertIn("della scheda se gira lì", self.rows(self.model(NEMO, old))["vision"]["note"])
        self.assertEqual(strata._item(self.model(NEMO), json.loads(json.dumps(NEMO)))["device"], "cpu")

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


class Reader(Base):
    """Il lettore di immagini che manca al profilo: si scarica accanto al modello e si accende con le voci che scrive Strata."""
    MUSE = {"model_name": "glimmer-gsq-rco-iq3_s", "arch": "muse-glimmer", "drafting": "off", "nemochonk_vision": None, "nemochonk_vision_device": None, "args": ["--model", "MODEL", "--ctx", "131072", "--parallel", "1", "--kv", "auto"]}
    EYES = {"vision": {"name": "Lettore di immagini", "file": "mmproj-Muse-Glimmer-1.5-30B-Q8_0.gguf", "repo": "a/b", "path": "p", "bytes": 2055298080, "sha256": "0" * 64}}

    def muse(self, **more):
        weights = self.dir / "muse.gguf"
        weights.write_bytes(b"x")
        return self.model(NEMO, self.EYES, **{**self.MUSE, "args": [str(weights) if a == "MODEL" else a for a in self.MUSE["args"]], **more})

    def test_a_missing_one_can_be_downloaded(self):
        m = self.muse()
        r = self.rows(m)["vision"]
        self.assertEqual((r["value"], r["options"], r["get"]), ("off", ["off"], {"what": "vision", "name": "Lettore di immagini", "bytes": 2055298080}))
        self.assertNotIn("app di Strata", r["note"])
        self.assertEqual(strata.choices(m, strata.params(m, {}), HW)["vision"], [False])

    def test_without_a_source_the_app_of_strata_adds_it(self):
        m = self.muse()
        m["extras"] = {}
        r = self.rows(m)["vision"]
        self.assertEqual((r.get("get"), "app di Strata" in r["note"]), (None, True))

    def test_one_beside_the_model_can_be_turned_on(self):
        file = self.dir / self.EYES["vision"]["file"]
        file.write_bytes(b"x")
        m = self.muse()
        r = self.rows(m)["vision"]
        self.assertEqual((r["value"], r["options"], r.get("get"), r["note"]), ("off", ["off", "on", "cpu", "gpu"], None, ""))
        self.assertEqual(strata.choices(m, strata.params(m, {}), HW)["vision"], [False, True])
        for value, where in (("on", "cpu"), ("cpu", "cpu"), ("gpu", "gpu")):
            with self.subTest(value):
                got = self.run_with(m, {"vision": value})
                self.assertEqual((got["glimmer_mmproj"], got["glimmer_vision_device"], got["ui_vision_enabled"]), (str(file), where, True))
                self.assertEqual(got["args"][-4:], ["--mmproj", str(file), "--vision-mode", where])
        got = self.run_with(m, {})
        self.assertEqual((got.get("glimmer_mmproj"), "--mmproj" in got["args"]), (None, False))

    def test_the_one_of_nemochonk_too(self):
        file = self.dir / "NemoChonk-Nano-95B-A7B-Vision.strata"
        file.write_bytes(b"x")
        m = self.model(NEMO, nemochonk_vision=None, nemochonk_vision_device=None, args=strata._drop(NEMO["args"], "--vision", "--vision-mode"))
        got = self.run_with(m, {"vision": "on"})
        self.assertEqual((got["nemochonk_vision"], got["nemochonk_vision_device"], got["args"][-4:]), (str(file), "cpu", ["--vision", str(file), "--vision-mode", "cpu"]))

    def test_the_launcher_recognises_the_files_it_puts_there(self):
        for name in ("mmproj-Muse-Glimmer-1.5-30B-Q8_0.gguf", "NemoChonk-Nano-95B-A7B-Vision.strata", "mmproj-DeepSeek-V4.1-Flash-1214-Q8_0.gguf"):
            self.assertTrue(strata.BESIDE.fullmatch(name) and strata.BESIDE.fullmatch(name + ".part"), name)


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

    def test_a_revision_and_a_fingerprint_read_from_the_page(self):
        """Il file di Glimmer sta a una versione precisa del repository; di quello di DeepSeek Strata dichiara solo la dimensione."""
        pin = {**self.PIN["drafting"], "repo": "a/b", "path": "d.gguf", "bytes": 5}
        for more, page, url in (({"revision": "abc"}, None, "/a/b/resolve/abc/d.gguf"), ({"sha256": None}, {"size": 5, "lfs": {"sha256": "f" * 64}}, "/a/b/resolve/main/d.gguf"), ({"sha256": None}, {"size": 6, "lfs": {"sha256": "f" * 64}}, None), ({"sha256": None}, {"size": 5}, None)):
            with self.subTest(more, page=page):
                m, fetch = self.model(NEMO, {"drafting": {**pin, **more}}), mock.Mock(return_value=False)
                with mock.patch.object(strata.hf, "_fetch", return_value={"siblings": [{"rfilename": "d.gguf", **(page or {})}]}) as ask:
                    if url:
                        strata.fetch_extra(mock.Mock(cancelled=False), m, "drafting", fetch)
                        self.assertTrue(fetch.call_args.args[1].endswith(url))
                        self.assertEqual(fetch.call_args.args[3], "f" * 64 if page else "0" * 64)
                    else:
                        with self.assertRaisesRegex(ValueError, "impronta"):
                            strata.fetch_extra(mock.Mock(cancelled=False), m, "drafting", fetch)
                        fetch.assert_not_called()
                self.assertEqual(ask.called, bool(page))

    def test_the_layer_of_qwen4_is_prepared_by_strata(self):
        made = self.dir / "mtp-rt-blk40"
        pin = {"drafting": {"name": "MTP", "file": "mtp-rt-blk40", "make": ["b", "shard.gguf"], "bytes": 0, "room": 10, "folder": str(self.dir)}}
        m = self.model(QWEN, pin, qwen4_mtp=None)
        m["ready"] = {"mtp": False, "dflash2": False}
        r = self.rows(m)["drafting"]
        self.assertEqual((r["options"], r["get"], "MTP" in r["why"]), (["auto", "off"], {"what": "drafting", "name": "MTP", "bytes": 0}, True))

        def follow(job, argv, read):
            read("tensori: 1.50 / 3.00 GB (50%)")
            self.assertEqual(argv[-5:], ["make", str(self.dir), "b", "shard.gguf", str(self.dir)])
            made.mkdir()
            (made / "dense.bin").write_bytes(b"x")
            (made / ".strata-prepared.json").write_text("{}", encoding="utf-8")
            return 0

        def stopped(job, argv, read):
            made.mkdir()
            (made / "dense.bin").write_bytes(b"x")
        with mock.patch.object(strata, "_follow", stopped):
            self.assertFalse(strata.fetch_extra(mock.Mock(cancelled=True), m, "drafting"))
        self.assertFalse(made.exists())  # lasciato a meta' sembrerebbe pronto
        job = mock.Mock(cancelled=False)
        with mock.patch.object(strata, "_follow", follow):
            self.assertTrue(strata.fetch_extra(job, m, "drafting"))
        self.assertIn(50, [c.args[0] for c in job.update.call_args_list])
        with mock.patch.object(strata, "_follow", side_effect=lambda job, argv, read: read("[!]  manca lo spazio") or 1), self.assertRaisesRegex(ValueError, "manca lo spazio"):
            strata.fetch_extra(job, m, "drafting")
        with mock.patch.object(strata, "_follow", return_value=None):
            self.assertFalse(strata.fetch_extra(job, m, "drafting"))
        m["ready"], m["extras"]["drafting"]["at"] = {"mtp": True, "dflash2": False}, str(made)
        self.assertEqual(self.rows(m)["drafting"]["options"], ["auto", "mtp", "off"])
        got = self.run_with(m, {"drafting": "mtp"})
        self.assertEqual((got["qwen4_mtp"], got["qwen4_mtp_mode"]), (str(made), "on"))
        self.assertEqual(self.run_with(m, {})["qwen4_mtp"], str(made))  # con «auto» Strata lo usa solo se il profilo lo nomina
        self.assertNotIn("qwen4_mtp", self.run_with(m, {"drafting": "off"}))
        self.assertNotIn("qwen4_mtp", json.loads(Path(m["path"]).read_text(encoding="utf-8")))

    def borrowed(self):
        """Un modello il cui profilo nomina il drafter nato da un'altra versione."""
        shared, mine = self.dir / "mtp-rt-blk40", self.dir / "drafter-b"
        shared.mkdir()
        m = self.model(QWEN, {"drafting": {"name": "MTP", "file": "mtp-rt-blk40", "make": ["b", "shard.gguf"], "bytes": 0, "room": 10, "size": 520697856, "folder": str(mine), "mine": True}}, qwen4_mtp=str(shared))
        m["ready"] = {"mtp": True, "dflash2": True}
        return m, shared, mine / "mtp-rt-blk40"

    def test_the_tokenizer_of_an_unofficial_qwen4_gets_its_name_right(self):
        folder = self.dir / "tok"
        folder.mkdir()
        file = folder / "tokenizer.json"
        for own, pre, want in (({"repo": "a/b"}, "qwen35", "qwen4"), ({"repo": "a/b"}, "altro", "altro"), (None, "qwen35", "qwen35")):
            with self.subTest(own=own, pre=pre):
                file.write_text(json.dumps({"pre": pre, "n_merges": 3}), encoding="utf-8")
                m = self.model(QWEN, tokenizer=str(folder), **({"launcher": own} if own else {}))
                strata.prepare(mock.Mock(), m, [])
                self.assertEqual(json.loads(file.read_text(encoding="utf-8")), {"pre": want, "n_merges": 3})

    def test_a_drafter_of_another_version_is_replaced_by_its_own_before_a_start(self):
        m, shared, own = self.borrowed()
        self.assertIn("0,5 GB", self.rows(m)["drafting"]["note"])
        m["profile"]["qwen4_loop"] = str(self.dir / "loop.safetensors")
        self.assertNotIn("0,5 GB", self.rows(m, {"loop": "on"})["drafting"]["note"])  # con Loop il drafter e' spento
        del m["profile"]["qwen4_loop"]
        calls = []

        def follow(job, argv, read):
            calls.append(own.exists())
            own.mkdir(parents=True)
            for n in ("dense.bin", ".strata-prepared.json"):
                (own / n).write_text("{}", encoding="utf-8")
            return 0
        job = mock.Mock(cancelled=False)
        with mock.patch.object(strata, "_follow", follow):
            for off in ({"drafting": "off"}, {"drafting": "dflash2"}):
                strata.prepare(job, m, strata.params(m, off))
            self.assertEqual(calls, [])  # non gli serve
            own.mkdir(parents=True)
            (own / "dense.bin").write_text("a meta'", encoding="utf-8")
            for saved in ({}, {"drafting": "mtp"}):
                strata.prepare(job, m, strata.params(m, saved))
                self.assertEqual(self.run_with(m, saved)["qwen4_mtp"], str(own))
        self.assertEqual(calls, [False])  # una volta sola, e il resto di un'interruzione se n'e' andato
        self.assertNotIn("0,5 GB", self.rows(m)["drafting"]["note"])
        self.assertEqual((list(shared.iterdir()), json.loads(Path(m["path"]).read_text(encoding="utf-8"))["qwen4_mtp"]), ([], str(shared)))  # quelli di Strata restano com'erano

    def test_without_its_own_drafter_the_model_starts_with_the_shared_one(self):
        m, shared, own = self.borrowed()
        job = mock.Mock(cancelled=False)
        with mock.patch.object(strata, "_follow", return_value=1):
            strata.prepare(job, m, strata.params(m, {}))
        self.assertEqual(self.run_with(m, {})["qwen4_mtp"], str(shared))
        self.assertIn("altra versione", job.log.call_args.args[0])

    def test_its_own_drafter_goes_away_with_the_model(self):
        m, _, own = self.borrowed()
        own.mkdir(parents=True)
        (own / "dense.bin").write_bytes(b"x")
        install = self.dir / "profili"
        install.mkdir()
        for mine in (True, False):  # anche se intanto Strata ha rifatto quello in comune per questa versione
            m["extras"]["drafting"]["mine"] = mine
            self.assertIn(own / "dense.bin", strata.removable(m, install)[0])
        (install / "strata-altro.json").write_text(json.dumps({"model_name": "altro", "args": ["--native", str(self.dir / "m.gguf")]}), encoding="utf-8")
        self.assertNotIn(own / "dense.bin", strata.removable(m, install)[0])

    def test_strata_builds_the_layer_the_way_its_installer_does(self):
        for inside in (True, False):
            setup = types.ModuleType("setup")
            setup.qwen4_gguf_file_mtp_rt, setup.qwen4_gguf_mtp_rt = mock.Mock(return_value=self.dir), mock.Mock(return_value=None)
            with self.subTest(inside), mock.patch.dict(sys.modules, {"setup": setup}), mock.patch.dict("os.environ"):
                self.assertEqual(strata_fit.make(str(self.dir), "b", "s.gguf" if inside else "", str(self.dir)), 0 if inside else 1)
                self.assertEqual((setup.qwen4_gguf_file_mtp_rt.called, setup.qwen4_gguf_mtp_rt.called), (inside, not inside))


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
        self.assertEqual(got["list"], ["--native", "x.gguf", "--spec", "3", "--hf-token", "***", "--api-key=***", "--api-key=***"])
        self.assertNotIn(b"sk-segreto", run.call_args.kwargs["input"])


FLASH = {"model_name": "qwen3.8-flash-next-ud-q4", "drafting": "auto", "vision": {"exe": "C:/x/strata-vision.exe", "max_tokens": 300}, "env": {"STRATA_SPEC_COST": "1", "STRATA_ROUTE_TAIL_SKIP": "7"},
         "args": ["--native", "M", "--kv", "int8", "--vision", "--max-context", "262144", "--mtp", "C:/x/mtp", "--spec", "4", "--resident-experts", "--expert-cache", "auto"]}
GLIMMER = {"model_name": "glimmer-gsq-rco-iq3_s", "arch": "muse-glimmer", "drafting": "off", "parallel": 8, "args": ["--model", "M", "--ctx", "131072", "--parallel", "1", "--kv", "auto"]}


class EveryParameter(Base):
    """Le voci di Strata che il profilo non nomina: quelle della sua app, del suo terminale e del motore."""

    def test_each_family_shows_only_its_own(self):
        keys = {n: set(self.rows(self.model(b))) for n, b in (("nemo", NEMO), ("qwen", QWEN), ("flash", FLASH), ("glimmer", GLIMMER))}
        everyone = {"fit_max_tokens", "engine_silence_s", "idle_unload_s", "aliases", "api_monitor", "anthropic_thinking", "sampling.seed"}
        for name, mine in keys.items():
            self.assertLessEqual(everyone, mine, name)
        self.assertLessEqual({"kv-resident", "kv-grow", "vram-gib", "ram-gib", "prefix-cache"}, keys["nemo"])
        self.assertFalse({"prompt-cache", "spec-min-p", "sampling.presence_penalty", "slot_cache_mib"} & keys["nemo"])
        self.assertLessEqual({"kv-swa", "slot_cache_mib", "draft-k", "prefill-chunk"}, keys["glimmer"])
        self.assertLessEqual({"prompt-cache-spread", "vram_elastic", "ram-keep-gib", "spec-min-p", "draft-conf", "vision.max_tokens", "deterministic"}, keys["flash"] & keys["qwen"])
        self.assertLessEqual({"effort_position", "STRATA_KVA"}, keys["flash"])
        self.assertFalse({"effort_position", "STRATA_KVA", "STRATA_ROUTE_PRIOR"} & keys["qwen"])
        self.assertNotIn("STRATA_ROUTE_PRIOR", keys["flash"])  # solo per le schede fino a 13 GB
        self.assertIn("STRATA_ROUTE_PRIOR", self.rows({**self.model(FLASH), "hw": {"vram_gib": 12, "ram_gib": 32}}))

    def test_what_the_profile_says_is_the_default(self):
        r = self.rows(self.model(FLASH))
        self.assertEqual([r[k]["value"] for k in ("resident-experts", "vision.max_tokens", "STRATA_ROUTE_TAIL_SKIP", "prompt-cache", "prompt-cache-spread", "fit_max_tokens", "expert-profile")], ["on", "300", "7", "6", "off", "on", strata.BY_STRATA])
        self.assertTrue(all(x["group"] and x["help"] and x["help"] != "Voce del profilo Strata." for x in r.values() if not x.get("main") and x["key"] != "extra-args"), [k for k, x in r.items() if not x.get("group")])
        self.assertEqual(len(r), len(strata.params(self.model(FLASH), {})))  # nessuna voce due volte

    def test_each_goes_where_strata_reads_it(self):
        was = self.run_with(self.model(FLASH), {})
        got = self.run_with(self.model(FLASH), {"prompt-cache": "12", "prompt-cache-spread": "on", "resident-experts": "off", "fit_max_tokens": "off", "aliases": "uno, due", "engine_silence_s": "900", "vision.max_tokens": "1024",
                                                "STRATA_KVA": "on", "STRATA_ROUTE_TAIL_SKIP": "off", "spec-min-p": "0.7", "sampling.seed": "42", "sampling.presence_penalty": "0.5", "ram-keep-gib": "4"})
        flags = strata._flags(got["args"])
        self.assertEqual([flags.get(k) for k in ("prompt-cache", "prompt-cache-spread", "resident-experts", "spec-min-p", "ram-keep-gib")], ["12", True, None, "0.7", "4"])
        self.assertEqual(strata._flags(got["user_args"]), {"prompt-cache": "12", "prompt-cache-spread": True, "spec-min-p": "0.7", "ram-keep-gib": "4"})
        self.assertEqual((got["fit_max_tokens"], got["aliases"], got["engine_silence_s"], got["vision"]["max_tokens"], got["env"], got["sampling"]),
                         (False, ["uno", "due"], 900, 1024, {"STRATA_SPEC_COST": "1", "STRATA_KVA": "1"}, {"seed": 42, "presence_penalty": 0.5}))
        self.assertEqual(was["args"], [str(self.dir / "m.gguf") if a == "M" else a for a in FLASH["args"]])  # niente di scelto, niente di cambiato
        self.assertNotIn("user_args", was)
        self.assertEqual(strata._flags(self.run_with(self.model(NEMO), {"kv-grow": "off"})["args"]).get("no-kv-grow"), True)

    def test_requests_together_on_glimmer(self):
        """L'argomento del motore vince sulla voce del profilo: va cambiato lui."""
        m = self.model(GLIMMER)
        self.assertEqual((self.rows(m)["parallel"]["value"], self.rows(m)["parallel"]["max"]), ("1", 64))
        got = self.run_with(m, {"parallel": "4"})
        self.assertEqual((strata._flags(got["args"])["parallel"], got["parallel"]), ("4", 4))
        self.assertEqual(self.run_with(m, {})["parallel"], 8)
        got = self.run_with(self.model({**GLIMMER, "user_args": ["--parallel", "1"]}), {"parallel": "4"})  # user_args vince su args
        self.assertEqual(strata._flags(got["user_args"])["parallel"], "4")

    def test_requests_together_stay_visible_where_only_the_profile_has_them(self):
        r = self.rows(self.model(NEMO, args=[*NEMO["args"], "--parallel", "2"]))["parallel"]
        self.assertEqual(r["value"], "2")

    def test_settings_of_something_that_is_off_wait(self):
        r = self.rows(self.model(QWEN, vision=QWEN["vision"]), {"vision": "off"})
        self.assertIn("Loop", r["loop-cd-omega"]["blocked"])
        self.assertIn("Visione", r["vision.max_tokens"]["blocked"])
        r = self.rows(self.model(QWEN, args=[*QWEN["args"], *LOOP]), {"loop-cd-omega": "0.5"})
        self.assertNotIn("blocked", r["loop-cd-omega"])
        self.assertEqual(r["loop-cd-omega"]["value"], "0.5")

    def test_off_is_written_where_strata_would_turn_it_on(self):
        got = self.run_with(self.model({**NEMO, "model_name": "hy4-flash-iq3", "arch": "hy4flash"}), {"session-cache-dir": "off"})
        self.assertEqual((strata._flags(got["args"])["session-cache-dir"], strata._flags(got["user_args"])["session-cache-dir"]), ("off", "off"))
        self.assertNotIn("mtp-q4", strata._flags(self.run_with(self.model(FLASH, args=[*FLASH["args"], "--mtp-q4", "head"]), {"mtp-q4": "off"})["args"]))

    def test_without_drafter_its_settings_wait(self):
        r = self.rows(self.model(FLASH), {"drafting": "off", "spec-min-p": "0.7"})
        self.assertIn("Drafter", r["spec-min-p"]["blocked"])
        self.assertNotIn("blocked", r["lookup-max-t"])
        by = lambda drafter: {k for k, x in self.rows(self.model(FLASH), {"drafting": drafter}).items() if "Vale solo con" in x.get("blocked", "")}
        self.assertEqual(by("mtp"), {"draft-conf"})  # Strata toglie quelle dell'altro drafter
        self.assertEqual(by("dflash2"), {"spec-min-p", "spec-long-ctx", "mtp-q4", "mtp-hnorm", "batch-mtp"})
        self.assertEqual(by("auto"), set())
        self.assertIn("blocked", self.rows({**self.model(FLASH), "auto_drafter": "mtp"})["draft-conf"])
        self.assertNotIn("spec-min-p", strata._flags(self.run_with(self.model(FLASH), {"drafting": "off", "spec-min-p": "0.7"})["args"]))

    def test_only_what_changed_is_printed(self):
        lines = strata.command(self.model(FLASH), strata.params(self.model(FLASH), {"prompt-cache": "12"}), self.dir)["lines"]
        self.assertIn("prompt-cache = 12", lines)
        self.assertFalse([x for x in lines if x.startswith(("fit_max_tokens", "rope-", "prompt-cache-every"))])

    def test_wrong_values_are_refused(self):
        r = self.rows(self.model(FLASH))
        (self.dir / "c.bin").write_bytes(b"x")
        for key, value in (("prompt-cache", "molti"), ("prompt-cache", "-1"), ("spec-min-p", "2"), ("ram-keep-gib", "x"), ("expert-profile", "C:/non/c/e.bin"), ("expert-profile-save", str(self.dir / "c.bin")),
                           ("expert-profile-save", str(self.dir / "nuovo.exe")), ("pool-cores", "0;1"), ("aliases", "a" * 90), ("aliases", "a,a"), ("prefill", "tanto"), ("lookup-sizes", "4")):
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                strata.check_value(r[key], value)
        for key, value in (("prompt-cache", "0"), ("spec-min-p", "0.5"), ("expert-profile", str(self.dir / "c.bin")), ("expert-profile-save", str(self.dir / "nuovo.bin")), ("pool-cores", "2,4,6-10:2"),
                           ("aliases", "uno, due"), ("prefill", "auto:32768"), ("prefill", "4096"), ("expert-cache", "auto"), ("lookup-sizes", "4,6")):
            with self.subTest(key=key, value=value):
                strata.check_value(r[key], value)


class RealArguments(unittest.TestCase):
    """Hy4, Ling e Inkling aggiungono visione e drafter solo se il programma del motore dice che li sa usare."""
    def start(self, cfg, engine):
        def component(c):
            if not engine:
                raise SystemExit(5)  # come Strata quando il motore non e' installato
            return {**c, "exe": engine}
        server = types.ModuleType("serve.server")
        server.with_component_engine = component
        server.engine_args = lambda c, exe: ["--ctx", "8192", *(["--vision", exe] if exe else [])]
        package = types.ModuleType("serve")
        package.server = server
        with mock.patch.dict(sys.modules, {"serve": package, "serve.server": server}):
            return strata_fit.start(cfg)

    def test_the_engine_is_asked_when_it_is_installed(self):
        for arch in ("ling32", "hy4flash", "inkling2_loop"):
            with self.subTest(arch):
                self.assertEqual(self.start({"arch": arch}, __file__), {"args": ["--ctx", "8192", "--vision", __file__], "bare": False})
                self.assertEqual(self.start({"arch": arch}, None), {"args": ["--ctx", "8192"], "bare": True})
        self.assertEqual(self.start({"arch": "nemochonk"}, __file__), {"args": ["--ctx", "8192"], "bare": False})


class Panel(Base):
    """Le azioni della pagina, con la vera strata.py e senza Strata."""
    def app(self, m):
        hw = lambda: {**HW, "driver": "1", "vram_used_gib": 1.0, "ram_used_gib": 9.0, "watt": 175}
        with mock.patch.object(strata, "list_models", return_value=[m]), mock.patch.object(strata, "read_catalog", return_value={"models": [], "at": None, "version": None, "installed": True, "error": None, "waiting": False}):  # il catalogo vero vuole 15 secondi e qui non serve
            app = launcher.App(data=self.dir / "data", engines={"strata": strata}, read_hw=hw, scan=lambda *a: {"errors": []}, old_params=self.dir / "no", codex=self.dir / "codex/config.toml", opencode=self.dir / "opencode", sync=lambda *a: [])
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

    def test_the_question_about_memory_names_every_choice(self):
        m = self.model(QWEN, user_args=None)
        ask = lambda m, saved: strata._item(m, strata._applied(m, strata.params(m, saved)))
        self.assertEqual([(q["device"], q["reserve"]) for q in (ask(m, {"vision": "gpu"}), ask(m, {"computer": "work"}))], [("gpu", 512), ("on", 1536)])
        self.assertEqual(ask(self.model(QWEN, vision={**QWEN["vision"], "gpu": True}), {})["device"], "gpu")
        for arch, family in (("ling32", "ling"), ("muse-glimmer", "glimmer"), ("deepseek41", "deepseek")):
            self.assertEqual(ask(self.model(NEMO, model_name=family, arch=arch), {})["family"], family)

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

    def test_whether_it_fits_is_judged_with_the_values_you_chose(self):
        m = self.model(NEMO)
        app = self.app(m)
        big = lambda model, rows, hw: {"v": "no" if {r["key"]: r["value"] for r in rows}["ctx"] == "524288" else "ok", "vram": 1.0, "ram": 1.0, "why": "servono 90 GiB"}
        ask = {**self.at, "drafters": ["off"], "contexts": [524288], "visions": [False]}
        with mock.patch.object(strata, "fit_with", big), mock.patch.object(app, "_clear", return_value=([], {"confirm": "x"})):
            app.start_engine(self.at)
            app.bench({**ask, "contexts": [32768]})
            for call in (lambda: app.start_engine({**self.at, **(app.save({**self.at, "values": {"ctx": "524288"}}) and {})}), lambda: app.bench(ask)):
                with self.assertRaisesRegex(ValueError, "non entra.*90 GiB"):
                    call()
            m["fit"] = {"v": "no", "why": "grande"}  # con i valori del profilo non entrerebbe: quelli scelti contano di piu'
            app.save({**self.at, "values": {"ctx": "8192"}})
            app.start_engine(self.at)
        with mock.patch.object(strata, "fit_with", return_value=None), self.assertRaisesRegex(ValueError, "grande"):
            app.answers = {}
            app.start_engine(self.at)

    def test_a_combination_already_loaded_here_fits_even_if_measured_before_the_new_rows(self):
        m = self.model(NEMO)
        app = self.app(m)
        sig = app._sig("strata", m)
        now = {r["key"]: r["value"] for r in strata.params(m, strata.pick(strata.params(m, {}), "off", 131072, False))}
        app.measured = {app._key("strata", m): {"sig": {**sig, "valori": {k: now[k] for k in ("ctx", "vision", "drafting")}}, "vram": 13.0, "ram": 17.0}}
        with mock.patch.object(strata, "fit_with", return_value={"v": "no", "why": "grande"}):
            self.assertEqual(app._fit_picked("strata", m, "off", 131072, False)["v"], "ok")
            self.assertEqual(app._fit_picked("strata", m, "off", 262144, False)["v"], "no")

    def test_the_settings_of_loop_are_saved(self):
        """Compaiono solo con Loop acceso: si salvano, e i due pulsanti che riportano tutto indietro funzionano."""
        (self.dir / "Qwen4-35B-A3B-Loop.safetensors").write_bytes(b"x")
        pin = {"loop": {"name": "Loop", "file": "Qwen4-35B-A3B-Loop.safetensors", "repo": "a/b", "path": "p", "bytes": 1, "sha256": "0" * 64}}
        app = self.app(self.model(QWEN, pin))
        rows = app.save({**self.at, "values": {"loop": "on"}})["params"]
        got = {r["key"]: r["value"] for r in app.save({**self.at, "values": {"loop-cd-omega": "0.5"}})["params"]}
        self.assertEqual(got["loop-cd-omega"], "0.5")
        app.save({**self.at, "values": {r["key"]: "default" for r in rows}})
        app.save({**self.at, "values": {r["key"]: r["profile"] for r in rows if r["profile"] != r["default"]}})

    def test_a_model_that_was_loaded_here_fits(self):
        m = self.model(NEMO)
        app = self.app(m)
        m["fit"] = {"v": "no", "why": "grande"}
        app.measured = {app._key("strata", m): {"sig": app._sig("strata", m), "vram": 13.0, "ram": 17.0}}
        self.assertEqual(app._fit("strata", m)["v"], "ok")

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
            got = strata.started({"path": str(Path(d) / "p.json")}, [])["list"]
        self.assertEqual((strata._flags(got)["ctx"], "--vision" in got), ("8192", False))

    def test_every_choice_moves_the_memory(self):
        base = {"family": "nemochonk", "name": "nemochonk-gsq-rco-iq2_xs", "bytes": 0, "ctx": 131072, "kv": None, "gpu": "NVIDIA GeForce RTX 5080 Laptop GPU", "device": "cpu"}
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

    def test_the_drafter_of_every_family_can_be_added(self):
        with tempfile.TemporaryDirectory() as d:
            for n in ("trunk40.gguf", "Qwen4-35B-A3B-GSQ-RCO-IQ3_S-00001-of-00002.gguf"):
                (Path(d) / n).write_bytes(b"x")
            args = ["--native", str(Path(d) / "trunk40.gguf")]
            ask = lambda family, name, **more: strata.fits(HW, [{"id": "x", "family": family, "name": name, "bytes": 0, "ctx": 32768, "kv": None, "args": args, **more}])["x"]
            got = {f: ask(f, n)["extras"]["drafting"] for f, n in (("ling", "ling-3.2-air"), ("glimmer", "muse-glimmer-1.5-30b-gsq-rco-iq2_xs"), ("deepseek", "deepseek-v4.1-flash-1214-gsq-rco-iq1_s"))}
            self.assertEqual({k: x["file"] for k, x in got.items()}, {k: strata.BESIDES[k][1] for k in got})
            self.assertTrue(all(x["bytes"] > 9e8 and "/" in x["repo"] for x in got.values()))
            self.assertEqual([k for k, x in got.items() if not x["sha256"]], ["deepseek"])
            self.assertNotEqual(got["glimmer"]["revision"], "main")
            eyes = {f: ask(f, n)["extras"]["vision"] for f, n in (("glimmer", "muse-glimmer-1.5-30b-gsq-rco-iq2_xs"), ("nemochonk", "nemochonk-gsq-rco-iq2_xs"), ("deepseek", "deepseek-v4.1-flash-1214-gsq-rco-iq1_s"))}
            self.assertEqual({f: (x["file"], x["bytes"], len(x["sha256"])) for f, x in eyes.items()}, {"glimmer": (strata.EYES["glimmer"][1], 2055298080, 64), "nemochonk": (strata.EYES["nemochonk"][1], 1742110720, 64), "deepseek": ("mmproj-DeepSeek-V4.1-Flash-1214-Q8_0.gguf", 518043616, 64)})
            self.assertEqual(eyes["glimmer"]["revision"], got["glimmer"]["revision"])
            self.assertLessEqual({x["where"] for x in eyes.values()}, {"cpu", "gpu"})
            x = ask("qwen4", "qwen4-35b-a3b-gsq-rco-iq3_s")["extras"]["drafting"]
            self.assertEqual((x["file"], x["bytes"], x["folder"], Path(x["make"][1]).parent), ("mtp-rt-blk40", 0, d, Path(d)))
            (Path(d) / "mtp-rt-blk40").mkdir()
            (Path(d) / "mtp-rt-blk40/dense.bin").write_bytes(b"x")
            self.assertFalse(ask("qwen4", "qwen4-35b-a3b-gsq-rco-iq3_s")["ready"]["mtp"])  # interrotto a meta'
            (Path(d) / "mtp-rt-blk40/.strata-prepared.json").write_text("{}", encoding="utf-8")
            q = ask("qwen4", "qwen4-35b-a3b-gsq-rco-iq3_s")
            self.assertEqual((q["ready"]["mtp"], q["extras"]["drafting"]["at"]), (True, str(Path(d) / "mtp-rt-blk40")))
            self.assertNotIn("drafting", ask("qwen4", "qwen4-mio")["extras"])
            shared, shard = Path(d) / "mtp-rt-blk40", Path(x["make"][1])
            (shared / ".strata-drafter-source.json").write_text('{"source": "blk40-of:un-altro"}', encoding="utf-8")
            named = lambda: ask("qwen4", "qwen4-35b-a3b-gsq-rco-iq3_s", mtp=str(shared))["extras"]["drafting"]
            self.assertEqual((named()["folder"], named().get("mine")), (d, None))  # il file del modello non e' quello che Strata conosce: non si tocca niente
            pinned = self.sha()
            shard.with_name(shard.name + ".done").write_text(f"sha256 {pinned}", encoding="utf-8")
            y = named()
            self.assertEqual((y["folder"], y["mine"], "at" in y), (str(Path(d) / "drafter-GSQ-RCO-IQ3_S"), True, False))
            own = Path(y["folder"]) / "mtp-rt-blk40"
            own.mkdir(parents=True)
            for n, t in (("dense.bin", "x"), (".strata-prepared.json", "{}"), (".strata-drafter-source.json", json.dumps({"source": f"blk40-of:{pinned}"}))):
                (own / n).write_text(t, encoding="utf-8")
            self.assertEqual(named()["at"], str(own))
            (shared / ".strata-drafter-source.json").write_text(json.dumps({"source": f"blk40-of:{pinned}"}), encoding="utf-8")
            self.assertEqual((named()["at"], named().get("mine")), (str(shared), None))  # quello del profilo e' gia' il suo

    @staticmethod
    def sha():
        code = "import sys; sys.path.insert(0, sys.argv[1]); from strata_control import qwen4_family as f; print(f.GGUF_QUANTS['GSQ-RCO-IQ3_S']['shard1'][2])"
        return subprocess.run([str(strata.PYTHON), "-B", "-c", code, str(strata.CONTROL)], capture_output=True, text=True, env=strata.env()).stdout.strip()

    def test_qwen4_counts_the_reader_on_the_card_and_the_room_left_to_others(self):
        qwen = {"family": "qwen4", "name": "qwen4-35b-a3b-gsq-rco-iq3_s", "bytes": 0, "ctx": 131072, "kv": "int8", "vision": True, "reserve": 512}
        asked = {"cpu": {**qwen, "device": "cpu"}, "gpu": {**qwen, "device": "gpu"}, "work": {**qwen, "work": True, "reserve": 2304}, "mine": {**qwen, "work": True}}
        got = strata.fits(HW, [{"id": k, **v} for k, v in asked.items()])
        self.assertEqual(round(got["gpu"]["need_vram"] - got["cpu"]["need_vram"], 1), 1.2)
        self.assertEqual(round(got["cpu"]["vram"] - got["work"]["vram"], 1), 1.0)  # 1280 MiB li lascia gia' il motore
        self.assertEqual(round(got["work"]["ram"] - got["cpu"]["ram"], 1), 1.0)
        self.assertEqual(got["mine"]["vram"], got["cpu"]["vram"])  # il numero scritto da te vince
        self.assertLess(strata.fits(HW, [{"id": "x", **qwen, "reserve": 4096}])["x"]["vram"], got["cpu"]["vram"])  # anche senza «Lascia spazio»

    def test_a_refusal_says_the_right_reason(self):
        m = {"family": "glimmer", "name": "muse-glimmer-1.5-30b-gsq-rco-iq2_xs", "bytes": 0, "ctx": 1048576, "kv": "fp16", "vision": True}
        got = strata.fits({**HW, "vram_gib": 8, "ram_gib": 12}, [{"id": "x", **m}])["x"]
        self.assertEqual((got["v"], "non bastano" in got["why"]), ("no", True))

    def test_ling_glimmer_and_deepseek_follow_the_choices(self):
        base = {"bytes": 0, "ctx": 131072, "kv": None, "vision": True, "device": "cpu", "drafter": False}
        for family, name in (("ling", "ling-3.2-air"), ("glimmer", "muse-glimmer-1.5-30b-gsq-rco-iq2_xs"), ("deepseek", "deepseek-v4.1-flash-1214-gsq-rco-iq1_s")):
            m = {**base, "family": family, "name": name}
            got = strata.fits(HW, [{"id": k, **m, **v} for k, v in {"a": {}, "novis": {"vision": False}, "bozze": {"drafter": True}, "gpu": {"device": "gpu"}, "ctx": {"ctx": 524288}}.items()])
            total = {k: v["vram"] + v["ram"] for k, v in got.items()}
            with self.subTest(family):
                self.assertNotIn("?", [v["v"] for v in got.values()])
                self.assertGreater(got["bozze"]["vram"] + got["bozze"]["ssd"], got["a"]["vram"] + got["a"]["ssd"])
                self.assertNotEqual({k: got["gpu"][k] for k in ("vram", "ram", "ssd")}, {k: got["a"][k] for k in ("vram", "ram", "ssd")})
                self.assertTrue(got["novis"]["ssd"] < got["a"]["ssd"] or total["novis"] < total["a"])
                if family == "glimmer":
                    self.assertGreater(got["ctx"]["vram"], got["a"]["vram"])
                    self.assertEqual(got["a"]["source"], "stima")


if __name__ == "__main__":
    unittest.main()
