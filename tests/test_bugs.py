import io
import json
import tempfile
import time
import unittest
import urllib.error
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import bugs
import launcher
from tests.test_app import HW, FakeEngine, model as app_model

NOW = datetime(2026, 12, 22, 12, tzinfo=timezone.utc)
STRATA, BASALT = {"strata": "niko1221/strata"}, {"basalt": "jesdga95/basalt"}
MINE = {"versions": ["0.2.38", "0.1.90"], "gpu": "RTX 5090 Laptop"}


def issue(n, title, body="", **more):
    return {"number": n, "title": title, "body": body, "created_at": "2026-12-20T10:00:00Z", **more}


class Net:
    """Risponde come GitHub e Hugging Face; ricorda cosa e' stato chiesto."""

    def __init__(self, issues=(), talks=(), broken=()):
        self.issues, self.talks, self.broken, self.asked = list(issues), list(talks), broken, []

    def __call__(self, url):
        self.asked.append(url)
        if any(b in url for b in self.broken):
            raise OSError("HTTP Error 403: rate limit exceeded")
        if url.startswith("https://api.github.com/search/issues?"):
            q = parse_qs(urlparse(url).query)
            page = int(q["page"][0])
            return {"total_count": len(self.issues), "items": self.issues[100 * (page - 1):100 * page]}
        if url.startswith("https://huggingface.co/api/models/"):
            page = int(parse_qs(urlparse(url).query)["p"][0])
            return {"count": len(self.talks), "discussions": self.talks if page == 0 else []}
        raise AssertionError(url)


def model(version, repo="ukisai/Swift-Qwen4-35B-A3B-GGUF", engine="strata"):
    return {"engine": engine, "version": version, "repo": repo, "name": version}


class BugsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.file = Path(self.tmp.name) / "bugs.json"

    def about(self, m, *issues, talks=(), engines=STRATA, mine=MINE):
        bugs.scan(self.file, engines, [m["repo"]] if m["repo"] else [], Net(issues, talks), NOW)
        return bugs.about(bugs.load(self.file), m, mine)

    def stops(self, *a, **k):
        return [r["n"] for r in self.about(*a, **k)["stop"]]

    def more(self, *a, **k):
        return [r["n"] for r in self.about(*a, **k)["more"]]

    # ---------- casi veri, letti dai repository il 22 dicembre 2026 ----------

    VOCAB = issue(10965, '[Engine] Glimmer CUDA 0.1.90: every request on the GSQ-RCO IQ3_S GGUF fails with "token outside vocabulary" (IQ2_XS fine on the same build)', "RTX 3090, Windows")

    def test_same_model_and_same_file_type_is_a_stop(self):
        got = self.about(model("Muse-Glimmer-1.5-30B-GSQ-RCO-IQ3_S", "x/Muse-Glimmer-GGUF"), self.VOCAB)
        self.assertEqual([(r["n"], r["url"], r["date"]) for r in got["stop"]], [(10965, "https://github.com/niko1221/strata/issues/10965", "2026-12-20")])
        self.assertIn("token outside vocabulary", got["stop"][0]["title"])

    def test_another_file_type_or_another_model_is_not_touched(self):
        for m in (model("Muse-Glimmer-1.5-30B-Q4_K_M", "x/Muse-Glimmer-GGUF"), model("Swift-Qwen4-35B-A3B-GSQ-RCO-IQ3_S")):
            got = self.about(m, self.VOCAB)
            self.assertEqual((got["stop"], got["more"]), ([], []), m)

    def test_a_dynamic_quant_is_not_the_plain_one(self):
        ud = issue(1, "[Engine] Qwen4-35B-A3B UD-Q4_K_XL does not load")
        self.assertEqual(self.stops(model("Qwen4-35B-A3B-UD-Q4_K_XL"), ud), [1])
        self.assertEqual(self.stops(model("Swift-Qwen4-35B-A3B-Q4_K_XL"), ud), [])

    def test_reports_from_other_hardware_are_left_out(self):
        m = model("Swift-Qwen4-35B-A3B-Q4_K_M")
        for r in (issue(10967, "Doesn't loading Qwen4 35B A3B", "GPU: RX 6800 XT\nOS: Windows 11"), issue(2, "Qwen4-35B-A3B does not load on two cards (layer split)"),
                  issue(3, "[Engine] HIP: Qwen4-35B-A3B fails to load")):
            got = self.about(m, r)
            self.assertEqual((got["stop"], got["more"]), ([], []), r["title"])

    def test_another_nvidia_generation_or_an_older_engine_does_not_stop(self):
        m = model("Qwen4-35B-A3B-UD-Q4_K_XL")
        for r, more in ((issue(4, "[Engine] Windows sm_86 (RTX 3060): Qwen4-35B-A3B UD-Q4_K_XL does not load"), []), (issue(5, "[Engine] 0.1.66: Qwen4-35B-A3B UD-Q4_K_XL does not load"), []),
                        (issue(6, "[Engine] Qwen4-35B-A3B won't load", "RTX 3060"), [6])):
            got = self.about(m, r)
            self.assertEqual(([x["n"] for x in got["stop"]], [x["n"] for x in got["more"]]), ([], more), r["title"])

    def test_a_report_about_gguf_files_does_not_touch_the_others(self):
        r = issue(3902, 'qwen4exp: a GGUF pack whose attention projections are BF16 won\'t load ("native dense: incompatible matrix blk.11.attn_k.weight")', "RTX 5070 Ti, Windows")
        here = {"versions": ["0.10.0"], "gpu": "RTX 5090 Laptop"}
        for version, n in (("Qwen4-35B-A3B-NVFP4", []), ("Qwen4-35B-A3B-UD-Q4_K_XL", [3902])):
            self.assertEqual(self.stops(model(version, "a/Qwen4-35B-A3B-Basalt", "basalt"), r, engines=BASALT, mine=here), n)

    def test_faults_of_the_engine_that_do_not_name_the_model_are_not_listed(self):
        got = self.about(model("Swift-Qwen4-35B-A3B-Q4_K_M"), issue(9, "[Engine] Crashes in Strata since updating", "qwen4-35b-a3b, RTX 5090"), issue(10, "[Engine] shared settings reject reasoning_effort for Qwen4"))
        self.assertEqual((got["stop"], got["more"]), ([], []))

    def test_a_crash_while_working_informs_but_does_not_stop(self):
        r = issue(8817, "[Engine] Random verify GPU crashes with Qwen4 GSQ-RCO IQ3_S on RTX 5090 Laptop (Windows)")
        m = model("Swift-Qwen4-35B-A3B-GSQ-RCO-IQ3_S")
        self.assertEqual((self.stops(m, r), self.more(m, r)), ([], [8817]))

    def test_whole_family_without_a_file_type_stops_only_on_a_card_like_this_one(self):
        m = model("Swift-Qwen4-35B-A3B-Q4_K_M")
        self.assertEqual(self.stops(m, issue(6, "Qwen4-35B-A3B won't load", "RTX 5070 Ti, Windows")), [6])
        self.assertEqual(self.stops(m, issue(7, "Qwen4-35B-A3B won't load", "no details")), [])

    def test_the_file_linked_in_the_report_counts_as_named(self):
        r = issue(10023, "[GUI] Prepare/load fails for Q4_K_M .strata build", "from https://huggingface.co/ukisai/Swift-Qwen4-35B-A3B-GGUF. RTX 5070 Ti, Windows")
        self.assertEqual(self.stops(model("Swift-Qwen4-35B-A3B-Q4_K_M"), r), [10023])
        self.assertEqual(self.stops(model("Swift-Qwen4-35B-A3B-Q8_0"), r), [])

    def test_versions_are_read_as_people_write_them_and_addresses_are_not_versions(self):
        m, body = model("Qwen4-35B-A3B-NVFP4", "a/Qwen4-35B-A3B-Basalt", "basalt"), "basalt v0.10.0, curl http://127.0.0.1:8080, RTX 5090"
        here = {"versions": ["0.10.0"], "gpu": "RTX 5090 Laptop"}
        self.assertEqual(self.stops(m, issue(1, "Qwen4 NVFP4 does not load", body), engines=BASALT, mine=here), [1])
        self.assertEqual(self.stops(m, issue(2, "v0.7.3: Qwen4 NVFP4 does not load"), engines=BASALT, mine=here), [])

    def test_the_most_backward_engine_counts(self):
        r = issue(1, "[Engine] 0.1.85: Qwen4-35B-A3B Q4_K_M does not load")
        self.assertEqual(self.stops(model("Swift-Qwen4-35B-A3B-Q4_K_M"), r, mine={**MINE, "versions": ["0.2.38", "0.1.84", "0.1.89"]}), [1])

    def test_common_ways_to_say_it(self):
        for t in ("Error loading Qwen4 Q4_K_M", "Failed loading Qwen4 Q4_K_M", "Qwen4 Q4_K_M didn't load", "Qwen4 Q4_K_M isn't loading", "Qwen4 Q4_K_M couldn't be loaded", "Loading Qwen4-35B-A3B Q4_K_M fails",
                  "Crashes when loading Qwen4 Q4_K_M", "Unsupported model architecture: Qwen4 Q4_K_M", "Qwen4 Q4_K_M failed to load"):
            self.assertEqual(self.stops(model("Swift-Qwen4-35B-A3B-Q4_K_M"), issue(1, t)), [1], t)

    def test_names_of_the_profiles_of_strata_are_written_with_dashes(self):
        r = issue(1, "Qwen4 GSQ-RCO IQ2_S does not load")
        self.assertEqual(self.stops(model("qwen4-35b-a3b-ukisai-gsq-rco-iq2-s"), r), [1])
        self.assertEqual(self.stops(model("qwen4-35b-a3b-ukisai-gsq-rco-iq3_s"), r), [])

    def test_a_card_written_without_the_space(self):
        self.assertEqual(self.stops(model("Swift-Qwen4-35B-A3B-Q4_K_M"), issue(1, "Qwen4 won't load", "RTX 5070Ti")), [1])

    def test_requests_and_slowness_are_not_failures(self):
        m = model("Swift-Qwen4-35B-A3B-Q4_K_M")
        for t in ("[GUI] add a download-only button for models", "Qwen4-35B-A3B loads slowly", "Allow Qwen4 inference while a model download is in progress"):
            got = self.about(m, issue(8, t))
            self.assertEqual((got["stop"], got["more"]), ([], []), t)

    def test_discussions_of_the_model_page(self):
        talk = lambda n, t: {"num": n, "title": t, "createdAt": "2026-12-15T09:00:00.000Z"}
        m = model("Hy4-Flash-SQ-96", "strata-engine/Hy4-Flash-Strata")
        got = self.about(m, talks=[talk(5, "CRC Error!"), talk(9, "SQ-96 does not load"), talk(8, "SQ-64 does not load"), talk(7, "Thats awesome thank you")])
        self.assertEqual([r["n"] for r in got["stop"]], [9])
        self.assertEqual([(r["n"], r["url"]) for r in got["more"]], [(5, "https://huggingface.co/strata-engine/Hy4-Flash-Strata/discussions/5")])

    # ---------- lettura ----------

    def test_offline_is_never_no_bugs(self):
        m = model("Swift-Qwen4-35B-A3B-Q4_K_M")
        self.assertIsNone(bugs.about(bugs.load(self.file), m, MINE)["at"])
        errors = bugs.scan(self.file, STRATA, [m["repo"]], Net(broken=["api.github"]), NOW)
        self.assertEqual(len(errors), 1)
        self.assertIsNone(bugs.about(bugs.load(self.file), m, MINE)["at"])  # la pagina del modello si', il motore no

    def test_a_failed_check_keeps_what_was_known_with_its_date(self):
        m, r = model("Qwen4-35B-A3B-UD-Q4_K_XL"), issue(1, "Qwen4-35B-A3B UD-Q4_K_XL does not load")
        bugs.scan(self.file, STRATA, [m["repo"]], Net([r]), NOW)
        bugs.scan(self.file, STRATA, [m["repo"]], Net(broken=["api.github", "huggingface"]), NOW.replace(day=29))
        got = bugs.about(bugs.load(self.file), m, MINE)
        self.assertEqual(([x["n"] for x in got["stop"]], got["at"]), ([1], NOW.isoformat()))

    def test_pages_are_followed_and_pull_requests_skipped(self):
        many = [issue(n, "docs: load") for n in range(1, 150)] + [issue(500, "Qwen4-35B-A3B UD-Q4_K_XL does not load"), issue(501, "Qwen4-35B-A3B UD-Q4_K_XL does not load", pull_request={})]
        self.assertEqual(self.stops(model("Qwen4-35B-A3B-UD-Q4_K_XL"), *many), [500])

    def test_strange_answers_do_not_break_the_check(self):
        for bad in ({"items": None}, [], {"items": [{"number": "../../x", "title": 5}], "total_count": 1},
                    {"items": [{**issue(1, "crash"), "created_at": "<img src=x>"}], "total_count": 1}):
            errors = bugs.scan(self.file, STRATA, [], lambda url, bad=bad: bad, NOW)
            self.assertEqual(len(errors), 1, bad)
        self.file.write_text('{"engines": 3}', encoding="utf-8")
        self.assertIsNone(bugs.about(bugs.load(self.file), model("x"), MINE)["at"])

    def test_a_file_saved_by_an_older_launcher_is_read_again_not_trusted(self):
        m = model("Qwen4-35B-A3B-UD-Q4_K_XL")
        bugs.scan(self.file, STRATA, [m["repo"]], Net([issue(1, "Qwen4-35B-A3B UD-Q4_K_XL does not load")]), NOW)
        self.file.write_text(json.dumps({**json.loads(self.file.read_text(encoding="utf-8")), "v": 0}), encoding="utf-8")
        self.assertIsNone(bugs.about(bugs.load(self.file), m, MINE)["at"])

    def test_the_limit_of_github_is_explained(self):
        def net(url):
            raise urllib.error.HTTPError(url, 403, "rate limit exceeded", {}, io.BytesIO())
        self.assertIn("riprova tra un minuto", bugs.scan(self.file, STRATA, [], net, NOW)[0])

    def test_checks_close_together_ask_the_engines_once(self):
        nets = [Net(), Net(), Net()]
        for net, minutes in zip(nets, (0, 1, 5)):  # seguire tre profili di fila vuol dire tre controlli
            self.assertEqual(bugs.scan(self.file, STRATA, ["a/b"], net, NOW + timedelta(minutes=minutes)), [])
        self.assertEqual([any("api.github" in u for u in net.asked) for net in nets], [True, False, True])
        self.assertTrue(all(any("a/b" in u for u in net.asked) for net in nets))

    def test_nothing_personal_is_sent(self):
        net = Net()
        bugs.scan(self.file, BASALT, ["a/b"], net, NOW)
        self.assertTrue(all("/users/" not in u and "author" not in u for u in net.asked))
        self.assertLessEqual(sum("api.github" in u for u in net.asked), 5)  # 10 al minuto per i due motori

    def test_faults_of_the_engine_as_a_whole_are_told_apart(self):
        bugs.scan(self.file, STRATA, [], Net([issue(1, "[Engine] Crashes in Strata since updating"), issue(2, "[Engine] 0.1.66 crashes during model load"), issue(3, "Qwen4-35B-A3B crashes"),
                                              issue(4, "[Engine] sm_86: crashes at startup")]), NOW)
        self.assertEqual([r["n"] for r in bugs.general(bugs.load(self.file), "strata", MINE)], [1])
        for title in ("[Other] Intake workflow: pull_request_target blocked by GitHub's new default policy (all PR runs fail startup_failure)",
                      '[TUI] launch --stop and --status fail with "local file operation failed (OSError)" when the state directory is on NFS'):
            self.assertIsNone(bugs._facts(9, title, "2026-12-08", "", False), title)
        self.assertIsNotNone(bugs._facts(9, "Qwen4 IQ3_S crashes in agentic workflow", "2026-12-08", "", False))
        self.assertEqual(bugs.general(bugs.load(self.file), "basalt", MINE), [])


class Engine(FakeEngine):
    REPO = "niko1221/strata"

    def removable(self, m):
        return [], ""


class InTheLauncher(unittest.TestCase):
    """L'avviso arriva prima di scaricare, avviare o provare; mai da solo un divieto."""

    BAD = issue(7, "Qwen4-35B-A3B UD-Q4_K_XL does not load", "RTX 5090")

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        files = [{"path": "Qwen4-35B-A3B-UD-Q4_K_XL.gguf", "bytes": 5, "sha256": None}]
        self.model = {**app_model("a/Qwen4-GGUF/x", path=None), "version": "Qwen4-35B-A3B-UD-Q4_K_XL", "repo": "a/Qwen4-GGUF", "files": files, "local_bytes": 5}
        self.net = Net([self.BAD])

    def app(self, **more):
        app = launcher.App(data=self.dir / "data", engines={"strata": Engine([{**self.model, **more}])}, read_hw=lambda: HW, old_params=self.dir / "no", codex=self.dir / "c", opencode=self.dir / "opencode",
                           scan=lambda *a: {"errors": []})
        app.fresh = lambda m: m["files"]
        app.read_bugs = lambda cache, engines, repos: bugs.scan(cache, engines, repos, self.net, NOW)
        self.addCleanup(lambda: self.wait(app))
        return app

    def wait(self, app):
        for _ in range(500):
            if not app.job.state()["running"]:
                return
            time.sleep(0.01)
        self.fail("lavoro mai finito")

    def checked(self, **more):
        app = self.app(**more)
        app.start_scan({})
        self.wait(app)
        return app

    def shown(self, app):
        return app.state({})["engines"]["strata"]["models"][0]["reports"]

    def test_the_periodic_check_reads_the_reports_and_the_page_shows_them(self):
        app = self.app()
        self.assertIsNone(self.shown(app)["at"])
        app = self.checked()
        self.assertEqual(([r["n"] for r in self.shown(app)["stop"]], self.shown(app)["works"]), ([7], False))
        self.assertTrue(any("a/Qwen4-GGUF/discussions" in u for u in self.net.asked))

    def test_download_asks_first_and_goes_on_if_you_say_so(self):
        app, a = self.checked(), {"engine": "strata", "id": "a/Qwen4-GGUF/x"}
        got = app.download(a)
        self.assertIn("does not load", got["confirm"])
        self.assertFalse(app.job.state()["running"])
        self.assertIn("started", app.download({**a, "confirm": got["key"]}))

    def test_start_puts_the_two_questions_in_one(self):
        app, a = self.checked(path="x"), {"engine": "strata", "id": "a/Qwen4-GGUF/x"}
        app.read_hw = lambda: {**HW, "vram_used_gib": 12}
        got = app.start_engine(a)
        self.assertIn("does not load", got["confirm"])
        self.assertIn("12", got["confirm"])
        self.assertIn("confirm", app.start_engine({**a, "confirm": "scheda"}))  # un si' alla sola scheda piena non vale per la segnalazione
        self.assertIn("started", app.start_engine({**a, "confirm": got["key"]}))

    def test_a_model_that_already_ran_here_with_this_version_does_not_ask(self):
        app = self.checked(path="x")
        app._ran("strata", app._model({"engine": "strata", "id": "a/Qwen4-GGUF/x"}))
        app = self.checked(path="x")  # anche riaprendo il launcher
        self.assertTrue(self.shown(app)["works"])
        self.assertIn("started", app.start_engine({"engine": "strata", "id": "a/Qwen4-GGUF/x"}))

    def test_a_new_version_of_the_file_asks_even_if_the_old_one_ran(self):
        app, a = self.checked(path="x", newer=True), {"engine": "strata", "id": "a/Qwen4-GGUF/x"}
        app._ran("strata", app._model(a))
        self.assertIn("confirm", app.download(a))

    def test_a_new_engine_asks_again(self):
        app = self.checked(path="x")
        app._ran("strata", app._model({"engine": "strata", "id": "a/Qwen4-GGUF/x"}))
        app.mine = {"strata": {**app.mine["strata"], "versions": ["1.0", "0.1.90"]}}
        self.assertFalse(self.shown(app)["works"])

    def test_never_checked_is_due_even_if_the_profiles_were_read_yesterday(self):
        app = self.app()
        app.checked_at = datetime.now(timezone.utc).isoformat()
        app.watch()
        self.wait(app)
        self.assertTrue((self.dir / "data/bugs.json").is_file())


if __name__ == "__main__":
    unittest.main()
