import json
import tempfile
import threading
import unittest
from pathlib import Path

import basalt
import bench
import history
import strata

FIX = Path(__file__).parent / "fixtures"
HW = {"gpu": "RTX 5090 Laptop", "vram_gib": 15.9, "ram_gib": 31.8, "disks": {}}
DOCS = (FIX / "basalt-configuration.md").read_text(encoding="utf-8")
KNOWN = json.loads((FIX / "basalt-models.json").read_text(encoding="utf-8"))["models"]


def fixture(name):
    return json.loads((FIX / f"{name}.json").read_text(encoding="utf-8"))


def basalt_rows(mid, saved=None):
    return basalt.params({"model_id": mid}, saved or {}, docs=DOCS, known=KNOWN)


def b_choices(mid, saved=None):
    m = {"model_id": mid}
    return basalt.choices(m, basalt_rows(mid, saved), HW, known=KNOWN)


def strata_model(name="qwen4-35b-a3b-ukisai-gsq-rco-iq3_s", **more):
    return {"version": name, "model_id": None, "profile": {**json.loads((FIX / f"strata-{name}.json").read_text(encoding="utf-8")), **more}, "auto_drafter": "mtp"}


ids = lambda c: [d["id"] for d in c["drafters"]]


class BasaltChoices(unittest.TestCase):
    def test_every_model_offers_only_its_drafters_and_none(self):
        self.assertEqual(ids(b_choices("Qwen4-35B-A3B")), ["dmtp", "dflash2", "mtp", "off"])
        for mid, name in (("Mistral-5-Nano", "MTP"), ("DeepSeek-V4.1-Flash", "DSpark"), ("Hy4-flash", "DFly2"), ("Muse-Glimmer-1.5-30B", "DFlash 2"), ("Inkling-2-Mini", "DSpark")):
            c = b_choices(mid)
            self.assertEqual((ids(c), c["drafters"][0]["name"]), (["on", "off"], name), mid)
        self.assertEqual((ids(b_choices("GLM-5.3-Flash")), [d["id"] for d in b_choices("GLM-5.3-Flash")["drafters"] if d["default"]]), (["on", "off"], ["off"]))
        self.assertEqual(b_choices("Gemma-4-12B")["drafters"][0]["name"], "assistant")

    def test_default_and_current_are_marked(self):
        c = b_choices("Qwen4-35B-A3B", {"drafter": "mtp"})
        self.assertEqual([d["id"] for d in c["drafters"] if d["default"]], ["dmtp"])
        self.assertEqual([d["id"] for d in c["drafters"] if d["current"]], ["mtp"])
        self.assertEqual([d["id"] for d in b_choices("Qwen4-35B-A3B", {"spec": "0"})["drafters"] if d["current"]], ["off"])

    def test_no_context_beyond_the_model(self):
        sizes = lambda mid: [c["tokens"] for c in b_choices(mid)["contexts"]]
        self.assertEqual(max(sizes("Qwen3.8-27B")), 262144)
        self.assertEqual(max(sizes("Qwen4-35B-A3B")), 1048576)

    def test_a_context_that_does_not_fit_or_is_shorter_than_the_test_says_why(self):
        c = {x["tokens"]: x for x in b_choices("Qwen4-35B-A3B", {"kv": "int8"})["contexts"]}
        self.assertIsNone(c[262144]["no"])
        self.assertEqual(c[262144]["gib"], 2.9)
        self.assertIn("non entra", c[1048576]["no"])
        self.assertIn("16K", c[8192]["no"])
        half = {x["tokens"]: x for x in b_choices("Qwen4-35B-A3B", {"kv": "nvfp4"})["contexts"]}
        self.assertIsNone(half[1048576]["no"])  # con una cache piu' piccola ci sta

    def test_unknown_memory_is_not_a_no(self):
        c = {x["tokens"]: x for x in b_choices("Mistral-5-Nano")["contexts"]}
        self.assertEqual((c[131072]["gib"], c[131072]["no"]), (None, None))

    def test_own_context_is_in_the_list(self):
        c = b_choices("Qwen4-35B-A3B", {"max-context": "132000"})
        self.assertEqual([x["tokens"] for x in c["contexts"] if x["current"]], [132000])

    def test_vision_only_where_the_model_has_it(self):
        self.assertEqual(b_choices("Qwen4-35B-A3B")["vision"], [False, True])
        self.assertEqual(b_choices("ERNIE-5.5-Flash")["vision"], [False])

    def test_a_choice_becomes_parameters(self):
        def rows(saved, *pick):
            got = basalt_rows("Qwen4-35B-A3B", {**saved, **basalt.pick(basalt_rows("Qwen4-35B-A3B", saved), *pick)})
            return {r["key"]: r["value"] for r in got}
        r = rows({"spec": "0", "kv": "nvfp4"}, "mtp", 32768, True)
        self.assertEqual((r["drafter"], r["spec"], r["max-context"], r["vision"], r["kv"]), ("mtp", "8", "32768", "dynamic", "nvfp4"))
        r = rows({"spec": "6"}, "dmtp", 131072, False)
        self.assertEqual((r["spec"], r["vision"]), ("6", "off"))  # la lunghezza scelta da te resta
        self.assertEqual(rows({}, "off", 131072, False)["spec"], "0")
        self.assertEqual(basalt.pick(basalt_rows("Mistral-5-Nano"), "off", 32768, False), {"max-context": "32768", "vision": "off", "drafter": "off"})


class StrataChoices(unittest.TestCase):
    def choices(self, model=None, saved=None):
        m = model or strata_model()
        return strata.choices(m, strata.params(m, saved or {}), HW)

    def test_drafters_of_qwen4(self):
        c = self.choices(strata_model(drafting="off", mtp=False))
        self.assertEqual(ids(c), ["mtp", "dflash2", "off"])
        self.assertEqual([d["id"] for d in c["drafters"] if d["default"]], ["mtp"])
        self.assertEqual([d["id"] for d in c["drafters"] if d["current"]], ["off"])

    def test_off_alone_means_auto_in_a_qwen4_profile(self):
        """Strata scrive drafting=off in ogni profilo Qwen4 e accende lo stesso MTP: spento e' solo mtp=false."""
        for more, now in (({"drafting": "off"}, "auto"), ({"drafting": "off", "mtp": False}, "off"), ({"drafting": "dflash2"}, "dflash2"), ({"drafting": "off", "mtp": True}, "mtp"),
                          ({"drafting": "off", "qwen4_mtp_mode": "on"}, "mtp"), ({"drafting": "mtp"}, "mtp"), ({"drafting": None}, "auto")):
            m = strata_model(**more)
            self.assertEqual({r["key"]: r["default"] for r in strata.params(m, {})}["drafting"], now, more)
        self.assertEqual([d["id"] for d in self.choices(strata_model(drafting="off"))["drafters"] if d["current"]], ["mtp"])

    def test_auto_is_what_strata_would_pick(self):
        self.assertEqual([d["id"] for d in self.choices(strata_model(drafting="auto"))["drafters"] if d["current"]], ["mtp"])

    def test_vision_stays_on_offer_after_choosing_it_off(self):
        self.assertEqual(self.choices(saved={"vision": "off"})["vision"], [False, True])

    def test_a_family_the_launcher_does_not_know_keeps_what_the_profile_says(self):
        m = {"version": "nuova-x", "profile": {"model_name": "nuova-x", "args": [], "drafting": "auto"}}
        self.assertEqual(ids(self.choices(m)), ["profilo"])

    def test_contexts(self):
        c = self.choices()["contexts"]
        self.assertEqual([x["tokens"] for x in c if x["current"]], [262144])
        self.assertIn(131072, [x["tokens"] for x in c if not x["no"]])

    def test_a_choice_becomes_parameters(self):
        m = strata_model()
        r = {x["key"]: x["value"] for x in strata.params(m, strata.pick(strata.params(m, {}), "dflash2", 32768, False))}
        self.assertEqual((r["drafting"], r["max-context"], r["vision"]), ("dflash2", "32768", "off"))
        self.assertNotIn("drafting", strata.pick(strata.params(m, {}), "profilo", 32768, False))


class Read(unittest.TestCase):
    """I risultati veri dei due motori, salvati."""

    def test_basalt(self):
        got = basalt.read_bench(fixture("bench-basalt"))
        self.assertEqual(list(got["speeds"]), ["Conversazione", "Strutturato", "Prosa"])
        s = got["speeds"]["Conversazione"]
        self.assertEqual((s["mean"], len(s["runs"])), (170, 3))
        self.assertTrue(s["min"] <= s["mean"] <= s["max"])
        self.assertEqual(got["read"]["mean"], 5801)

    def test_basalt_quality(self):
        got = basalt.read_quality(fixture("bench-basalt-qualita"))
        self.assertEqual((got["top1"], got["ppl"]), (94.2, 1.044))

    def test_strata(self):
        got = strata.read_bench(fixture("bench-strata"))
        self.assertEqual(list(got["speeds"]), ["Testo breve", "Dopo 4K", "Dopo 16K"])
        self.assertEqual((got["speeds"]["Testo breve"]["min"], got["speeds"]["Testo breve"]["max"]), (145, 167))
        self.assertEqual(got["quality"], {"right": 11, "of": 12})
        self.assertGreater(got["read"]["mean"], 0)

    def test_a_run_without_speed_does_not_count(self):
        b = fixture("bench-basalt")
        r = next(r for r in b["results"] if r["test"] == "tg prose")
        r["tok_s"] = r["engine_tok_s"] = None
        with self.assertRaisesRegex(ValueError, "Prosa: 2 giri su 3"):
            basalt.read_bench(b)

    def test_a_missing_run_is_not_a_result(self):
        b, s = fixture("bench-basalt"), fixture("bench-strata")
        b["results"] = [r for r in b["results"] if (r["test"], r["repetition"]) != ("tg prose", 3)]
        with self.assertRaisesRegex(ValueError, "Prosa: 2 giri su 3"):
            basalt.read_bench(b)
        next(r for r in s["requests"] if r["case_id"] == "short")["status"] = "failed"
        with self.assertRaisesRegex(ValueError, "Testo breve: 2 giri su 3"):
            strata.read_bench(s)
        s = fixture("bench-strata")
        s["request_counts"]["sanity"]["failed"] = 3  # il motore non ha risposto: non sono risposte sbagliate
        with self.assertRaisesRegex(ValueError, "domande"):
            strata.read_bench(s)

    def test_quality_that_did_not_run_says_why(self):
        with self.assertRaisesRegex(ValueError, "manca il riferimento"):
            basalt.read_quality({"quality": {"ran": False, "error": "manca il riferimento"}})


class Picture(unittest.TestCase):
    def test_png_is_valid_and_new_every_time(self):
        import struct
        import zlib
        a, b = bench.png(1280, 960, 1), bench.png(1280, 960, 2)
        self.assertNotEqual(a, b)
        self.assertEqual((a[:8], struct.unpack(">II", a[16:24])), (b"\x89PNG\r\n\x1a\n", (1280, 960)))
        size = struct.unpack(">I", a[33:37])[0]
        self.assertEqual(len(zlib.decompress(a[41:41 + size])), 960 * (1280 * 3 + 1))


def row(drafter, context, runs, **more):
    s = history.speed(runs)
    return {"date": "2026-12-22T10:00:00+00:00", "engine": "basalt", "version": "0.10.0", "model": "m", "bytes": 5, "watt": 175, "params": {"kv": "int8"},
            "drafter": drafter, "context": context, "vision": False, "speeds": {"Conversazione": s}, "quality": {"right": 11, "of": 12}, **more}


def compare(rows, vision=False, test="Conversazione"):
    return history.compare(rows, vision, test)


class WattsTest(unittest.TestCase):
    def test_a_limit_that_swings_under_load_is_the_highest_one(self):
        """Dynamic Boost: a 175 W il limite scende a 150 e risale di continuo; due prove uguali devono restare confrontabili."""
        w = bench.Watts(None)
        w.seen = [150, 150, 175, 151, 153, 150, 174, 152]
        self.assertEqual(w.steady(), 175)
        w.seen = [175, 55, 55, 55, 55, 55, 55, 55, 55]  # alimentatore staccato subito: la prova è a 55 W
        self.assertEqual(w.steady(), 55)
        w.seen = [175, 175, 174, 55, 55, 56]
        with self.assertRaises(ValueError):
            w.steady()


class Compare(unittest.TestCase):
    def test_rows_added_later_do_not_hide_older_tests(self):
        """Una voce che allora non c'era vale come nel profilo."""
        old = row("mtp", 32768, [178, 181, 184], params={"kv": "int8", "vision-mode": "cpu"})
        new = lambda loop: row("off", 32768, [97, 98, 99], params={"kv": "int8", "loop": loop}, profile={"kv": "int8", "loop": "off"})
        self.assertEqual([len(compare([old, new(x)])["cells"]) for x in ("off", "on")], [2, 1])

    def test_clear_winner(self):
        c = compare([row("dmtp", 32768, [183, 186, 189]), row("off", 32768, [97, 98, 99]), row("off", 131072, [91, 92, 93])])
        self.assertEqual((c["drafters"], c["contexts"]), (["dmtp", "off"], [32768, 131072]))
        self.assertEqual((c["best"]["drafter"], c["best"]["context"], c["tie"]), ("dmtp", 32768, []))
        self.assertEqual(c["cells"]["off|131072"]["mean"], 92)
        self.assertNotIn("dmtp|131072", c["cells"])

    def test_overlapping_ranges_give_no_advice(self):
        c = compare([row("dmtp", 32768, [180, 186, 192]), row("mtp", 32768, [178, 181, 184]), row("off", 32768, [97, 98, 99])])
        self.assertEqual((c["best"], c["even"]), (None, []))
        self.assertEqual([(t["drafter"], t["context"]) for t in c["tie"]], [("dmtp", 32768), ("mtp", 32768)])

    def test_the_same_drafter_even_on_two_contexts_wins_with_the_larger_one(self):
        two = [row("dmtp", 32768, [155, 158, 162]), row("dmtp", 131072, [154, 156, 159])]
        c = compare([*two, row("off", 32768, [90, 91, 91])])
        self.assertEqual((c["best"]["drafter"], c["best"]["context"], c["even"], c["tie"]), ("dmtp", 131072, [32768], []))
        c = compare([row("dmtp", 32768, [229, 235, 246]), row("dmtp", 131072, [215, 222, 230]), row("mtp", 131072, [224, 226, 228])])
        self.assertEqual((c["best"]["context"], c["even"]), (32768, [131072]))  # a 128K un altro drafter va altrettanto forte
        self.assertEqual((compare(two)["best"], len(compare(two)["tie"])), (None, 2))  # senza un altro drafter non c'e' un vincitore

    def test_one_combination_is_not_a_comparison(self):
        c = compare([row("dmtp", 32768, [180, 186, 192])])
        self.assertEqual((c["best"], c["tie"]), (None, []))

    def test_only_same_conditions_are_compared(self):
        old = [row("off", 32768, [900, 901, 902], date="2026-12-20T10:00:00+00:00", **x) for x in
               ({"version": "0.9"}, {"engine_version": "0.1.89"}, {"watt": 65}, {"params": {"kv": "fp16"}}, {"bytes": 6}, {"vision": True})]
        now = [row("dmtp", 32768, [180, 186, 192]), row("off", 131072, [97, 98, 99], watt=165)]
        for x in old:
            c = compare([x, *now])
            self.assertEqual(sorted(c["cells"]), ["dmtp|32768", "off|131072"])

    def test_a_file_being_read_is_written_all_the_same(self):
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "history.json"
            history.add(file, row("off", 32768, [1, 2, 3]))
            reader = open(file, encoding="utf-8")
            threading.Timer(0.4, reader.close).start()
            history.add(file, row("dmtp", 32768, [4, 5, 6]))
            self.assertEqual(len(history.load(file)), 2)

    def test_the_latest_run_of_a_combination_counts(self):
        c = compare([row("off", 32768, [50, 51, 52], date="2026-12-23T10:00:00+00:00"), row("off", 32768, [97, 98, 99])])
        self.assertEqual(c["cells"]["off|32768"]["mean"], 51)

    def test_faster_but_wrong_is_not_advised(self):
        rows = [row("dmtp", 32768, [183, 186, 189], quality={"right": 9, "of": 12}), row("off", 32768, [97, 98, 99]), row("off", 131072, [91, 92, 93])]
        self.assertEqual(compare(rows)["best"]["drafter"], "off")
        rows[0]["quality"]["right"] = 10  # una sola di scarto e' rumore
        self.assertEqual(compare(rows)["best"]["drafter"], "dmtp")

    def test_rows_before_the_choices_existed_are_left_out(self):
        self.assertEqual(compare([{k: v for k, v in row("off", 32768, [1, 2, 3]).items() if k != "drafter"}]), None)

    def test_history_file(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "history.json"
            self.assertEqual(history.load(f), [])
            history.add(f, row("off", 32768, [1, 2, 3]))
            history.add(f, row("dmtp", 32768, [1, 2, 3]))
            self.assertEqual([r["drafter"] for r in history.load(f)], ["off", "dmtp"])
            f.write_text("{rotto", encoding="utf-8")
            history.add(f, row("off", 32768, [1, 2, 3]))
            self.assertEqual(len(history.load(f)), 1)
            self.assertTrue((Path(d) / "history-rovinato.json").is_file())  # una prova costa minuti: non si butta


if __name__ == "__main__":
    unittest.main()
