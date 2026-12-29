"""I drafter di Strata: ogni famiglia li accende e li spegne con voci sue del profilo, le stesse che scrive la sua app."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import runner
import strata

# famiglia -> (profilo appena installato, il file del drafter come Strata lo scrive)
NEW = {
    "nemochonk": {"model_name": "nemochonk-gsq-rco-iq2_xs", "arch": "nemochonk", "drafting": "off", "nemochonk_dmtp5": "FILE", "args": ["--model", "MODEL"]},
    "ling": {"model_name": "ling-3.2-air-sq-96", "arch": "ling32", "drafting": "off", "ling32_mtp": "FILE", "args": ["--model", "MODEL"]},
    "glimmer": {"model_name": "glimmer-gsq-rco-iq3_s", "arch": "muse-glimmer", "drafting": "off", "glimmer_draft": "FILE", "args": ["--model", "MODEL", "--draft", "FILE"]},
    "deepseek": {"model_name": "deepseek-v4.1-flash-gsq-rco-iq1_s", "arch": "deepseek41", "drafting": "auto", "dsv41_dspark": "FILE", "args": ["--model", "MODEL"]},
    "inkling": {"model_name": "inkling-2-mini-sq-20", "arch": "inkling2_loop", "drafting": "auto", "args": ["--model", "MODEL"]},
    "hy4": {"model_name": "hy4-flash-sq-64", "arch": "hy4flash", "drafting": "auto", "args": ["--model", "MODEL"]},
    "hy4gguf": {"model_name": "hy4-flash-q4_k_m_mtp_q8_0", "arch": "hy4-flash", "drafting": "off", "args": ["--model", "MODEL", "--mtp", "--draft-tokens", "3", "--ctx", "32768"]},
    "ornith": {"model_name": "ornith-1.5-35b-a3b-q4_k_m", "arch": "qwen35moe", "args": ["--model", "MODEL", "--mtp", "2"]},
}
NAMES = {"nemochonk": "DMTP 5", "ling": "MTP", "glimmer": "DFlash 2", "deepseek": "DSpark 3", "inkling": "DFlash 2", "hy4": "DFly 2", "hy4gguf": "MTP", "ornith": "MTP"}


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def model(self, kind, there=True, **more):
        for name in ("m.strata", "dflash2.safetensors") if there else ("m.strata",):
            (self.dir / name).write_bytes(b"x")
        put = lambda v: {"FILE": str(self.dir / "dflash2.safetensors"), "MODEL": str(self.dir / "m.strata")}.get(v, v) if isinstance(v, str) else v
        j = {**{k: [put(a) for a in v] if k == "args" else put(v) for k, v in NEW[kind].items()}, **more}
        j = {k: v for k, v in j.items() if v is not None}
        path = self.dir / f"strata-{j['model_name']}.json"
        path.write_text(json.dumps(j), encoding="utf-8")
        m = next(m for m in strata.list_models({}, [], install_dir=self.dir, fits=lambda hw, items: {i["id"]: {"v": "?"} for i in items}) if m["version"] == j["model_name"])
        return m, j

    def row(self, m, saved=None):
        return next((r for r in strata.params(m, saved or {}) if r["key"] == "drafting"), None)

    def run_with(self, m, value):
        strata.command(m, strata.params(m, {"drafting": value}), self.dir)
        return json.loads((self.dir / "strata-run.json").read_text(encoding="utf-8"))


class OneDrafter(Base):
    def test_a_fresh_profile_shows_the_drafter_it_starts(self):
        """Quasi tutte le famiglie scrivono drafting=off anche con il drafter acceso."""
        for kind, now in (("nemochonk", "on"), ("ling", "auto"), ("glimmer", "on"), ("deepseek", "on"), ("inkling", "auto"), ("hy4", "on"), ("hy4gguf", "on"), ("ornith", "on")):
            with self.subTest(kind):
                row = self.row(self.model(kind)[0])
                self.assertEqual((row["value"], row["options"]), (now, ["auto", "on", "off"] if now == "auto" else ["on", "off"]))

    def test_the_test_bench_offers_it_by_name_and_without(self):
        for kind, name in NAMES.items():
            with self.subTest(kind):
                m, _ = self.model(kind)
                got = strata.choices(m, strata.params(m, {}), {})["drafters"]
                self.assertEqual([(d["id"], d["name"]) for d in got], [("on", name), ("off", "Senza drafter")])

    def test_without_its_file_only_off(self):
        for kind in ("nemochonk", "ling", "glimmer", "deepseek", "inkling"):
            with self.subTest(kind):
                m, _ = self.model(kind, there=False)
                self.assertEqual((self.row(m)["value"], self.row(m)["options"]), ("off", ["off"]))
                self.assertIn(f"Il profilo non ha il suo drafter ({NAMES[kind]})", self.row(m)["why"])
                self.assertEqual([(d["id"], d["current"], d["default"]) for d in strata.choices(m, strata.params(m, {}), {})["drafters"]], [("off", True, True)])

    def test_a_choice_saved_before_that_the_model_does_not_have_is_dropped(self):
        self.assertEqual(self.row(self.model("nemochonk")[0], {"drafting": "dflash2"})["value"], "on")

    def test_off_is_written_as_the_app_writes_it(self):
        keys = lambda j, *names: tuple(j.get(k, "assente") for k in names)
        for kind, names, want in (("nemochonk", ("mtp", "nemochonk_dmtp5"), (False, "assente")), ("ling", ("mtp", "ling32_mtp"), (False, "assente")), ("glimmer", ("mtp", "glimmer_draft"), (False, "assente")),
                                  ("deepseek", ("mtp", "drafting", "dsv41_dspark"), (False, "off", "assente")), ("inkling", ("drafting", "mtp"), ("off", "assente")),
                                  ("hy4", ("drafting", "mtp"), ("off", "assente")), ("ornith", ("mtp",), (False,))):
            with self.subTest(kind):
                m, _ = self.model(kind)
                got = self.run_with(m, "off")
                self.assertEqual(keys(got, *names), want)
                self.assertNotIn("--draft", got["args"])

    def test_off_in_the_app_stays_off_here(self):
        """Avviato con serve, il motore di NemoChonk e Ling guarda se il profilo nomina il file, non mtp=false."""
        for kind, key in (("nemochonk", "nemochonk_dmtp5"), ("ling", "ling32_mtp"), ("glimmer", "glimmer_draft")):
            with self.subTest(kind):
                m, _ = self.model(kind, mtp=False)
                strata.command(m, strata.params(m, {}), self.dir)
                got = json.loads((self.dir / "strata-run.json").read_text(encoding="utf-8"))
                self.assertNotIn(key, got)
                self.assertNotIn("--draft", got["args"])

    def test_on_again_after_off(self):
        for kind, off, names, want in (("nemochonk", {"mtp": False}, ("mtp",), (True,)), ("ling", {"mtp": False}, ("mtp", "ling32_mtp_mode"), (True, "on")), ("inkling", {"drafting": "off"}, ("drafting",), ("dflash2",)),
                                       ("hy4", {"drafting": "off"}, ("drafting",), ("auto",)), ("ornith", {"mtp": False}, ("mtp",), (None,)), ("deepseek", {"drafting": "off"}, ("mtp", "drafting"), (True, "auto"))):
            with self.subTest(kind):
                m, _ = self.model(kind, **off)
                self.assertEqual(self.row(m)["value"], "off")
                got = self.run_with(m, "on")
                self.assertEqual(tuple(got.get(k) for k in names), want)

    def test_off_takes_the_drafter_of_the_hy4_gguf_out_of_the_command(self):
        """Per il GGUF di Hy4 il motore guarda solo gli argomenti, non la voce drafting."""
        got = self.run_with(self.model("hy4gguf")[0], "off")["args"]
        self.assertEqual(got[2:], ["--ctx", "32768"])
        m, _ = self.model("hy4gguf", args=["--model", "MODEL"])
        self.assertEqual(self.row(m)["options"], ["off"])

    def test_qwen36_turned_off_in_the_app_can_be_turned_on(self):
        m, _ = self.model("ornith", drafting="off", mtp=False)
        self.assertEqual(self.row(m)["value"], "off")
        got = self.run_with(m, "on")
        self.assertEqual((got.get("drafting"), got.get("mtp")), (None, None))

    def test_on_removes_the_off_that_setup_left_in_the_command(self):
        for kind, flag in (("inkling", "--draft"), ("deepseek", "--dspark")):
            with self.subTest(kind):
                m, j = self.model(kind, args=["--model", str(self.dir / "m.strata"), flag, "off"])
                self.assertEqual(self.row(m)["value"], "off")
                self.assertNotIn(flag, self.run_with(m, "on")["args"])

    def test_inkling_on_auto_says_when_it_starts_without(self):
        """Senza la misura di Strata (drafting_probe) auto vale spento."""
        m, _ = self.model("inkling")
        self.assertIn("parte senza drafter", self.row(m)["why"])
        self.assertEqual([d["id"] for d in strata.choices(m, strata.params(m, {}), {})["drafters"] if d["current"]], ["off"])
        m, _ = self.model("inkling", drafting_probe={"decision": "on"})
        self.assertEqual(self.row(m)["why"], "")

    def test_back_to_auto(self):
        m, _ = self.model("ling", mtp=True, ling32_mtp_mode="on")
        self.assertEqual(self.row(m)["value"], "on")
        got = self.run_with(m, "auto")
        self.assertEqual((got.get("mtp"), got.get("ling32_mtp_mode")), (None, None))

    def test_untouched_nothing_changes(self):
        for kind in NEW:
            with self.subTest(kind):
                m, j = self.model(kind)
                strata.command(m, strata.params(m, {}), self.dir)
                self.assertEqual(json.loads((self.dir / "strata-run.json").read_text(encoding="utf-8")), j)

    def test_the_file_is_found_after_the_download(self):
        for kind in NEW:
            self.assertTrue(strata.drafted(self.model(kind)[0]), kind)
        for kind in ("nemochonk", "ling", "glimmer", "deepseek", "inkling"):
            (self.dir / "dflash2.safetensors").unlink(missing_ok=True)
            self.assertFalse(strata.drafted(self.model(kind, there=False)[0]), kind)


class MoreDrafters(unittest.TestCase):
    """Qwen4 e Flash-Next: piu' drafter, ognuno con i suoi file."""
    def offered(self, name, ready, **more):
        m = {"version": name, "path": None, "auto_drafter": "mtp", "ready": ready, "profile": {"model_name": name, "args": [], "drafting": "off", **more}}
        rows = strata.params(m, {})
        c = strata.choices(m, rows, {})["drafters"]
        return next(r["options"] for r in rows if r["key"] == "drafting"), [d["id"] for d in c], [d["id"] for d in c if d["current"]]

    def test_only_what_strata_has_on_disk(self):
        q = "qwen4-35b-a3b-x"
        self.assertEqual(self.offered(q, {"mtp": True, "dflash2": True}), (["auto", "mtp", "dflash2", "off"], ["mtp", "dflash2", "off"], ["mtp"]))
        self.assertEqual(self.offered(q, {"mtp": True, "dflash2": False}), (["auto", "mtp", "off"], ["mtp", "off"], ["mtp"]))
        self.assertEqual(self.offered(q, {"mtp": False, "dflash2": False}), (["auto", "off"], ["off"], ["off"]))

    def test_flash_next(self):
        self.assertEqual(self.offered("qwen3.8-flash-next-iq3_s", {"mtp": False, "dflash2": True}, drafting="auto"), (["auto", "dflash2", "off"], ["dflash2", "off"], []))
        self.assertEqual(self.offered("qwen3.8-flash-next-iq3_s", {"mtp": True, "dflash2": True}, mtp=False)[2], ["off"])


    def test_flash_next_without_the_key(self):
        """Il profilo normale di Flash-Next non ha la voce drafting: vale auto."""
        self.assertEqual(self.offered("qwen3.8-flash-next-iq3_s", {"mtp": True, "dflash2": True}, drafting=None)[0], ["auto", "mtp", "dflash2", "off"])

    def test_flash_next_a_named_drafter_wins_over_the_old_mtp_switch(self):
        self.assertEqual(self.offered("qwen3.8-flash-next-iq3_s", {"mtp": True, "dflash2": True}, mtp=False, drafting="dflash2")[2], ["dflash2"])

    def test_flash_next_downloaded_with_the_shared_drafter(self):
        """DFlash 2 sta nella cartella dati, il profilo non lo nomina."""
        self.assertTrue(strata.drafted({"path": "manca.json", "ready": {"mtp": False, "dflash2": True}}))


class Running(unittest.TestCase):
    """Cosa dice il motore acceso: per alcune famiglie la parola drafting resta off anche quando il drafter lavora."""
    def check(self, asked, **engine):
        job = mock.Mock()
        with mock.patch.object(runner, "get", return_value={"engine": engine}):
            strata.check_running(job, {"drafter": asked})
        return job.log.called

    def test_the_family_section_wins(self):
        self.assertFalse(self.check("on", drafting="off", nemochonk={"drafting": {"on": True}}))
        self.assertFalse(self.check("on", drafting="off", ling32={"mtp": {"on": True}}))
        self.assertFalse(self.check("off", drafting="off", nemochonk={"drafting": {"on": False}}))
        with self.assertRaisesRegex(ValueError, "senza drafter"):
            self.check("on", drafting="off", nemochonk={"drafting": {"on": False}})
        with self.assertRaisesRegex(ValueError, "ha acceso il drafter"):
            self.check("off", drafting="off", ling32={"mtp": {"on": True}})

    def test_the_only_drafter_by_any_name(self):
        for word in ("dflash2", "dspark", "dfly", "mtp"):
            self.assertFalse(self.check("on", drafting=word))
        with self.assertRaisesRegex(ValueError, "senza drafter. poca memoria"):
            self.check("on", drafting="off", drafting_note="poca memoria")

    def test_muse_says_it_in_plain_words(self):
        """Il motore di Muse scrive dflash2 o off, senza una nota: off con il drafter chiesto e' una prova sbagliata."""
        self.assertFalse(self.check("on", arch="muse-glimmer", drafting="dflash2", drafting_note=""))
        self.assertFalse(self.check("off", arch="muse-glimmer", drafting="off", drafting_note=""))
        with self.assertRaisesRegex(ValueError, "senza drafter"):
            self.check("on", arch="muse-glimmer", drafting="off", drafting_note="")

    def test_a_bare_off_does_not_say_enough(self):
        self.assertTrue(self.check("on", drafting="off", drafting_note=""))


if __name__ == "__main__":
    unittest.main()
