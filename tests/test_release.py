import hashlib
import http.client
import json
import re
import subprocess
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

import launcher
import release
from tests.test_app import HW, FakeEngine

ROOT = Path(launcher.__file__).parent
BASE = f"https://github.com/{release.REPO}/releases/download/"
BODY = "Download it.\r\n\r\n- The **launcher** has an `icon`.\r\n- See the [guide](https://x.y/z).\r\n\r\nNot signed.\r\n\r\n---\r\n\r\nScaricalo.\r\n\r\n- Il launcher ha un'icona."


def published(tag, body=BODY, name=None, **more):
    v = tag.removeprefix("v")
    name = name or f"LLM-Launcher-{v}-windows-x64-setup.exe"
    asset = {"name": name, "size": 5, "digest": "sha256:" + "a" * 64, "browser_download_url": f"{BASE}{tag}/{name}"}
    return {"tag_name": tag, "draft": False, "prerelease": False, "published_at": "2026-12-24T16:42:20Z", "body": body, "assets": [asset], **more}


def check(*rows):
    return release.check(lambda url: json.dumps(rows).encode())


class CheckTest(unittest.TestCase):
    def test_reads_version_notes_and_installer(self):
        r = check(published("v9.1"))[0]
        self.assertEqual((r["version"], r["date"]), ("9.1", "2026-12-24T16:42:20Z"))
        self.assertEqual(r["en"], ["The launcher has an icon.", "See the guide."])
        self.assertEqual(r["it"], ["Il launcher ha un'icona."])
        self.assertEqual(r["file"], {"url": f"{BASE}v9.1/LLM-Launcher-9.1-windows-x64-setup.exe", "size": 5, "sha256": "a" * 64})

    def test_newest_first_without_drafts_betas_and_other_tags(self):
        rows = check(published("v9.9"), published("v9.10"), published("v10.0", draft=True), published("v10.1", prerelease=True), published("prova"))
        self.assertEqual([r["version"] for r in rows], ["9.10", "9.9"])

    def test_one_language_is_used_for_both(self):
        self.assertEqual(check(published("v9.1", "- Only this."))[0]["it"], ["Only this."])
        self.assertEqual(check(published("v9.1", None))[0]["en"], [])

    def test_only_an_installer_from_this_repository_with_its_hash(self):
        good = published("v9.1")["assets"][0]
        for bad in ({"browser_download_url": "https://example.com/a.exe"}, {"browser_download_url": f"{BASE}../../x/a.exe"}, {"digest": None}, {"digest": "md5:1"}, {"name": "altro.exe"}, {"size": 0}):
            self.assertIsNone(check(published("v9.1", assets=[{**good, **bad}]))[0]["file"], bad)
        self.assertIsNone(check(published("v9.1", assets=[]))[0]["file"])


class WayTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.app = Path(tmp.name) / "app"
        self.app.mkdir()

    def way(self):
        with mock.patch.object(release, "HERE", self.app):
            return release.way()

    def test_installed_from_git_or_neither(self):
        self.assertIsNone(self.way())
        (self.app.parent / "unins000.exe").touch()
        self.assertEqual(self.way(), "installer")
        (self.app / ".git").mkdir()
        self.assertEqual(self.way(), "git")


class GitTest(unittest.TestCase):
    """Un repository finto al posto di GitHub: la 9.0 qui, la 9.1 pubblicata."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.far, self.here = Path(tmp.name) / "far", Path(tmp.name) / "here"
        self.far.mkdir()
        self.git(self.far, "init", "-q", "-b", "main")
        self.commit("9.0")
        self.git(self.far, "clone", "-q", str(self.far), str(self.here))
        self.commit("9.1")
        for p in (mock.patch.object(release, "HERE", self.here), mock.patch.object(release, "SOURCE", str(self.far))):
            p.start()
            self.addCleanup(p.stop)

    def git(self, where, *a):
        return subprocess.run(["git", "-c", "user.name=x", "-c", "user.email=x@example.com", *a], cwd=where, check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, v):
        (self.far / "a.txt").write_text(v)
        self.git(self.far, "add", ".")
        self.git(self.far, "commit", "-qm", v)
        self.git(self.far, "tag", "v" + v)

    def now(self):
        return (self.here / "a.txt").read_text()

    def test_a_branch_moves_forward_and_stays_a_branch(self):
        release.from_git("9.1")
        self.assertEqual((self.now(), self.git(self.here, "branch", "--show-current")), ("9.1", "main"))

    def test_a_copy_on_a_tag_moves_to_the_new_tag(self):
        self.git(self.here, "checkout", "-q", "v9.0")
        release.from_git("9.1")
        self.assertEqual(self.now(), "9.1")

    def test_changed_files_stop_it_and_stay(self):
        (self.here / "a.txt").write_text("mio")
        with self.assertRaisesRegex(ValueError, "a.txt"):
            release.from_git("9.1")
        self.assertEqual(self.now(), "mio")

    def test_untracked_files_do_not_stop_it(self):
        (self.here / "note.md").write_text("mio")
        release.from_git("9.1")
        self.assertEqual((self.now(), (self.here / "note.md").read_text()), ("9.1", "mio"))

    def test_own_commits_stop_it(self):
        (self.here / "b.txt").write_text("mio")
        self.git(self.here, "add", ".")
        self.git(self.here, "commit", "-qm", "mio")
        with self.assertRaisesRegex(ValueError, "commit"):
            release.from_git("9.1")
        self.assertEqual(self.now(), "9.0")

    def test_own_commits_on_a_tag_stop_it_too(self):
        self.git(self.here, "checkout", "-q", "v9.0")
        (self.here / "a.txt").write_text("mio")
        self.git(self.here, "commit", "-qam", "mio")
        with self.assertRaisesRegex(ValueError, "commit"):
            release.from_git("9.1")
        self.assertEqual(self.now(), "mio")


class AppReleaseTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name) / "data"
        self.rows = check(published("v9.1"), published("v9.0"), published("v" + release.NUMBER))
        p = mock.patch.object(release, "check", lambda: self.rows)
        p.start()
        self.addCleanup(p.stop)

    def app(self):
        return launcher.App(data=self.data, engines={"basalt": FakeEngine([])}, read_hw=lambda: HW, old_params=self.data / "no.json", codex=self.data / "config.toml", opencode=self.data / "opencode",
                            scan=lambda *a: {"errors": []})

    def finish(self, app):
        for _ in range(500):
            if not app.job.state()["running"]:
                return app.job.state()
            time.sleep(0.01)
        self.fail("lavoro mai finito")

    def test_the_search_finds_the_new_version_and_remembers_it(self):
        app = self.app()
        self.assertIsNone(app.state({})["release"]["next"])
        app.start_scan({})
        self.assertIsNone(self.finish(app)["error"])
        for a in (app, self.app()):
            r = a.state({})["release"]
            self.assertEqual((r["number"], r["next"], [x["version"] for x in r["list"]]), (release.NUMBER, "9.1", ["9.1", "9.0", release.NUMBER]))

    def test_without_network_the_search_says_so_and_keeps_the_list(self):
        app = self.app()
        app.start_scan({})
        self.finish(app)
        with mock.patch.object(release, "check", side_effect=OSError("rete")):
            app.start_scan({})
            self.finish(app)
        self.assertEqual(app.state({})["release"]["next"], "9.1")
        self.assertIn("versioni del launcher", " ".join(app.errors))

    def test_notes_of_this_version_are_read_once_when_missing(self):
        app = self.app()
        app.checked_at = datetime.now(timezone.utc).isoformat()
        app.hidden = []
        with mock.patch.object(release, "check", return_value=[]) as asked:
            app.watch()
            app.watch()
        self.assertEqual(asked.call_count, 1)

    def test_manual_only_never_asks_by_itself(self):
        app = self.app()
        app.settings["check_days"] = 0
        with mock.patch.object(release, "check") as asked:
            app.watch()
        asked.assert_not_called()

    def test_news_are_shown_once_after_an_update(self):
        self.assertEqual(self.app().state({})["release"]["seen"], release.NUMBER)  # prima installazione: niente
        settings = json.loads((self.data / "settings.json").read_text(encoding="utf-8"))
        (self.data / "settings.json").write_text(json.dumps({**settings, "seen": "1.8"}), encoding="utf-8")
        app = self.app()
        self.assertEqual(app.state({})["release"]["seen"], "1.8")
        app.seen({})
        self.assertEqual(self.app().state({})["release"]["seen"], release.NUMBER)

    def test_who_comes_from_a_version_without_this_sees_the_news(self):
        self.data.mkdir()
        (self.data / "hf.json").write_text("{}")
        self.assertEqual(self.app().state({})["release"]["seen"], "1.9")

    def test_an_unreadable_settings_file_is_kept_aside(self):
        self.data.mkdir()
        (self.data / "settings.json").write_text('{"follow": ["x"],}')
        self.app()
        self.assertEqual((self.data / "settings-rovinato.json").read_text(), '{"follow": ["x"],}')

    def test_settings_that_cannot_be_read_now_are_not_rewritten(self):
        self.data.mkdir()
        (self.data / "settings.json").write_text('{"follow": ["x"]}')
        with mock.patch.object(Path, "read_text", side_effect=PermissionError):
            self.app()
        self.assertEqual((self.data / "settings.json").read_text(), '{"follow": ["x"]}')

    def test_a_cut_reply_does_not_stop_the_search(self):
        app = self.app()
        before = app.revision
        with mock.patch.object(release, "check", side_effect=http.client.IncompleteRead(b"x")):
            app.start_scan({})
            self.assertIsNone(self.finish(app)["error"])
            app.checked_at, app.hidden = datetime.now(timezone.utc).isoformat(), []
            app.watch()
        self.assertGreater(app.revision, before)
        self.assertIn("versioni del launcher", " ".join(app.errors))

    def test_a_strange_list_is_forgotten(self):
        self.data.mkdir()
        for bad in ([1], [{"version": "9.1"}], {"a": 1}, [{**self.rows[0], "version": None}], [{k: v for k, v in self.rows[0].items() if k != "file"}]):
            (self.data / "releases.json").write_text(json.dumps(bad))
            self.assertEqual(self.app().state({})["release"]["list"], [], bad)

    def test_a_withdrawn_version_is_not_installed(self):
        app = self.ready("git")
        with mock.patch.object(release, "check", return_value=[]), mock.patch.object(release, "from_git") as moved:
            app.upgrade({})
            self.assertIn("nessuna versione nuova", self.finish(app)["error"])
        moved.assert_not_called()

    def test_the_used_installer_does_not_stay(self):
        (self.data / "aggiornamento").mkdir(parents=True)
        (self.data / "aggiornamento/x.exe").touch()
        self.app()
        self.assertFalse((self.data / "aggiornamento").exists())

    def ready(self, way="installer"):
        app = self.app()
        app.releases, app.port = self.rows, 47905
        p = mock.patch.object(release, "way", lambda: way)
        p.start()
        self.addCleanup(p.stop)
        return app

    def test_the_installer_is_checked_then_run_and_the_launcher_lets_itself_be_closed(self):
        app, seen = self.ready(), []
        app.releases[0]["file"].update(size=5, sha256=hashlib.sha256(b"setup").hexdigest())

        def fetch(job, url, size, sha256, part, name):
            seen.append((url, size, sha256, app.busy()))
            part.write_bytes(b"setup")
            return True

        def run(argv):
            seen.append((Path(argv[0]).read_bytes(), argv[1:], app.busy()))
            return 7
        with mock.patch.object(release.files, "fetch", fetch), mock.patch.object(release, "run", run):
            app.upgrade({})
            s = self.finish(app)
        f = app.releases[0]["file"]
        self.assertEqual(seen[0], (f["url"], 5, f["sha256"], True))
        self.assertEqual((seen[1][0], seen[1][2]), (b"setup", False))
        self.assertIn("/riapri=47905", seen[1][1])
        self.assertIn(f"/DIR={release.HERE.parent}", seen[1][1])
        self.assertIn("7", s["error"])  # se si torna qui l'installer non ce l'ha fatta
        self.assertFalse(app.busy())

    def test_a_cancelled_download_installs_nothing(self):
        app = self.ready()

        def fetch(job, *a):
            job.cancel()
            return False
        with mock.patch.object(release.files, "fetch", fetch), mock.patch.object(release, "run") as run:
            app.upgrade({})
            self.assertEqual(self.finish(app)["error"], "annullato")
        run.assert_not_called()

    def test_from_git_it_moves_then_reopens(self):
        app = self.ready("git")
        with mock.patch.object(release, "from_git") as moved, mock.patch.object(release, "run", return_value=0) as run:
            app.upgrade({})
            self.finish(app)
        moved.assert_called_once_with("9.1")
        self.assertEqual(run.call_args[0][0][1:], [str(release.HERE / "launcher.py"), "--no-window", "--port=47905"])

    def test_refused_when_there_is_nothing_or_no_way(self):
        with self.assertRaises(ValueError):
            self.app().upgrade({})
        with self.assertRaises(ValueError):
            self.ready(None).upgrade({})
        app = self.ready()
        app.releases[0]["file"] = None
        self.assertIsNone(app.state({})["release"]["way"])
        with self.assertRaises(ValueError):
            app.upgrade({})

    def test_refused_while_a_folder_window_is_open(self):
        app = self.ready("git")
        with app.browsing, self.assertRaisesRegex(ValueError, "finestra"):
            app.upgrade({})


class PortTest(unittest.TestCase):
    def test_reopens_on_the_port_of_the_open_page(self):
        ports = launcher.PORTS
        for argv, first in ((["--port=47905"], 47905), (["--port=80"], ports[0]), (["--port=x"], ports[0]), ([], ports[0])):
            self.assertEqual(launcher.wanted_ports(argv)[0], first)
            self.assertLessEqual(set(ports), set(launcher.wanted_ports(argv)))


class NumberTest(unittest.TestCase):
    def test_the_readmes_name_this_version(self):
        for name in ("README.md", "README.it.md"):
            self.assertIn(f"--branch v{release.NUMBER} ", (ROOT / name).read_text(encoding="utf-8"))

    def test_the_number_can_be_a_tag(self):
        self.assertRegex(release.NUMBER, r"^\d+(\.\d+){1,3}$")

    def test_the_installer_reopens_only_when_the_launcher_asks(self):
        text = (ROOT / "installer/installer.iss").read_text(encoding="utf-8")
        line = next(x for x in text.splitlines() if "Check: Reopen" in x)
        self.assertIn("--no-window --port={param:riapri|0}", line)
        self.assertNotIn("postinstall", line)
        self.assertTrue(re.search(r"\{param:riapri\|0\}", text))
