import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import basalt
import launcher
import prerequisites
import strata
from tests.test_server import ReplaceTest


class CloseTest(unittest.TestCase):
    """--close: l'installer chiude il launcher installato prima di cambiarne i file."""
    old = ReplaceTest.old
    OLD = ReplaceTest.OLD

    def test_closes_its_own_version_and_leaves_the_engine_on(self):
        p, port, child = self.old("")
        self.assertEqual(launcher.close([port]), 0)
        self.assertIsNotNone(p.wait(5))
        self.assertIsNotNone(launcher.runner.born(child))

    def test_a_busy_one_stays_open(self):
        p, port, _ = self.old("", "occupato")
        self.assertEqual(launcher.close([port]), 2)
        self.assertIsNone(p.poll())

    def test_files_changed_since_it_was_opened(self):
        p, port, _ = self.old("un'altra versione")
        self.assertEqual(launcher.close([port]), 0)
        self.assertIsNotNone(p.wait(5))

    def test_another_copy_is_not_touched(self):
        p, port, _ = self.old("")
        self.enterContext(mock.patch.object(launcher, "PLACE", "un'altra cartella"))
        self.assertEqual(launcher.close([port]), 0)
        self.assertIsNone(p.poll())

    def test_one_that_cannot_be_closed(self):
        """Aperto come amministratore: i suoi file restano in uso e l'installer non deve cominciare."""
        p, port, _ = self.old("")
        with mock.patch.object(launcher.os, "kill", side_effect=PermissionError):
            self.assertEqual(launcher.close([port]), 2)
        self.assertIsNone(p.poll())

    def test_opening_does_not_replace_a_copy_in_another_folder(self):
        p, port, _ = self.old("un'altra versione")
        self.enterContext(mock.patch.object(launcher, "PLACE", "un'altra cartella"))
        srv, running = launcher.start([port, 0])
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        self.assertNotEqual(srv.server_address[1], port)
        self.assertIsNone(p.poll())

    def test_nothing_open(self):
        self.assertEqual(launcher.close([1]), 0)


class BasaltFolderTest(unittest.TestCase):
    """L'archivio di Basalt estratto a mano non ha version.txt, che scrive solo l'aggiornamento del launcher."""

    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)

    def engine(self, v):
        exe = self.root / f"basalt-v{v}-windows-x64/bin/basalt.exe"
        exe.parent.mkdir(parents=True)
        exe.touch()

    def test_the_newest_folder_is_used(self):
        self.engine("0.9.0")
        self.engine("0.11.0")
        (self.root / "basalt-v0.12.0-windows-x64").mkdir()  # senza programma dentro
        self.assertIsNone(basalt.lacks(self.root))
        with mock.patch.object(basalt, "ROOT", self.root):
            self.assertEqual(basalt.version(), "0.11.0")

    def test_a_folder_without_its_python_environment_comes_last(self):
        self.engine("0.9.0")
        self.engine("0.11.0")
        (self.root / "basalt-v0.9.0-windows-x64/.venv").mkdir()
        with mock.patch.object(basalt, "ROOT", self.root):
            self.assertEqual(basalt.version(), "0.9.0")

    def test_version_txt_wins(self):
        self.engine("0.9.0")
        self.engine("0.11.0")
        (self.root / "version.txt").write_text("0.9.0")
        with mock.patch.object(basalt, "ROOT", self.root):
            self.assertEqual(basalt.version(), "0.9.0")

    def test_an_update_waits_for_the_checks(self):
        """Senza version.txt la cartella appena scaricata sarebbe gia' quella in uso. Se non si aggiorna, version.txt non resta."""
        seen = []
        self.engine("0.9.0")
        rel = {"tag_name": "v0.11.0", "assets": [{"name": "basalt-v0.11.0-windows-x64.zip", "digest": "sha256:" + "0" * 64, "browser_download_url": "x", "size": 1}]}
        with mock.patch.object(basalt, "ROOT", self.root), mock.patch.object(basalt.files, "fetch", side_effect=lambda *a: seen.append((self.root / "version.txt").read_text())):
            basalt.update(mock.Mock(), fetch=lambda url: json.dumps(rel))
        self.assertEqual(seen, ["0.9.0"])
        self.assertFalse((self.root / "version.txt").exists())

    def test_empty_folder(self):
        self.assertIn("non c'è Basalt", basalt.lacks(self.root))


class PrerequisitesTest(unittest.TestCase):
    CARD = ("NVIDIA GeForce RTX 5080", "591.44", "12.0")

    def rows(self, card=CARD, basalt=True, strata=True, cublas=True, uv=True, found=("Codex", "Pi"), venv=True, lang="it"):
        return {r[1]: r for r in prerequisites.rows(lang, card, basalt, strata, cublas, uv, found, venv)}

    def test_all_there(self):
        got = self.rows()
        self.assertEqual({r[0] for r in got.values()}, {"ok"})
        self.assertEqual(got["Harness"][2], "Trovati: Codex, Pi.")
        self.assertEqual(self.rows(found=())["Harness"][0], "forse")
        self.assertIn("RTX 5080", got["Scheda NVIDIA"][2])

    def test_no_card(self):
        self.assertEqual(self.rows(card=None)["Scheda NVIDIA"][0], "no")

    def test_basalt_needs_blackwell_a_new_driver_and_cublas(self):
        for args, word in (({"card": ("RTX 4090", "591.44", "8.9")}, "RTX 50"), ({"card": ("RTX 5080", "572.10", "12.0")}, "580"), ({"cublas": False}, "cuBLAS"), ({"venv": False}, "uv sync")):
            row = self.rows(**args)["Basalt"]
            self.assertEqual(row[0], "no", word)
            self.assertIn(word, row[2])

    def test_one_engine_is_enough_none_is_not(self):
        self.assertEqual(self.rows(basalt=False)["Basalt"][0], "forse")
        self.assertEqual(self.rows(strata=False)["Strata"][0], "forse")
        got = self.rows(basalt=False, strata=False)
        self.assertEqual((got["Basalt"][0], got["Strata"][0]), ("no", "no"))
        self.assertTrue(got["Strata"][4].startswith("https://"))

    def test_basalt_is_not_suggested_for_a_card_it_cannot_use(self):
        got = self.rows(card=("RTX 4090", "591.44", "8.9"), basalt=False, strata=False)
        self.assertEqual((got["Basalt"][0], got["Basalt"][4]), ("forse", ""))
        self.assertEqual(got["Strata"][0], "no")
        self.assertEqual(self.rows(card=("RTX 4090", "591.44", "8.9"), strata=False)["Strata"][0], "no")  # Basalt c'e' ma qui non parte

    def test_uv_only_with_basalt(self):
        self.assertEqual(self.rows(uv=False)["uv"][4], "uv")
        self.assertEqual(self.rows(uv=False)["uv"][0], "forse")
        self.assertEqual(self.rows(uv=False, venv=False)["uv"][0], "no")
        self.assertNotIn("uv", self.rows(uv=False, basalt=False))

    def test_the_file_for_the_installer(self):
        with tempfile.TemporaryDirectory() as t:
            out = Path(t) / "esito.txt"
            r = subprocess.run([sys.executable, str(launcher.HERE / "prerequisites.py"), "en", str(out)], capture_output=True, timeout=60)
            self.assertEqual((r.returncode, r.stderr), (0, b""))
            raw = out.read_bytes()
            self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))  # senza, Inno Setup legge le lettere accentate come ANSI
            lines = raw.decode("utf-8-sig").splitlines()
            self.assertGreaterEqual(len(lines), 4)
            for line in lines:
                self.assertEqual(line.count("\t"), 4, line)

    def test_engines_are_looked_for_where_the_page_says_then_everywhere(self):
        self.addCleanup(basalt.move, basalt.ROOT)
        self.addCleanup(strata.move, strata.HOME)
        with tempfile.TemporaryDirectory() as t:
            chosen, found = Path(t) / "scelta", Path(t) / "trovata"
            for d in (chosen, found):
                (d / "basalt-v0.11.0-windows-x64/bin").mkdir(parents=True)
                (d / "basalt-v0.11.0-windows-x64/bin/basalt.exe").touch()
            (Path(t) / "settings.json").write_text(json.dumps({"homes": {"basalt": str(chosen)}}))
            with mock.patch.object(basalt, "search", return_value=found), mock.patch.object(strata, "search", return_value=None):
                prerequisites.find(Path(t), {})
                self.assertEqual(basalt.ROOT, chosen)
                gone = {"homes": {"basalt": str(Path(t) / "sparita")}}
                (Path(t) / "settings.json").write_text(json.dumps(gone))
                prerequisites.find(Path(t), {})
                self.assertEqual(basalt.ROOT, Path(t) / "sparita")  # scelta a mano: neanche il launcher la cambia
                (Path(t) / "settings.json").write_text(json.dumps({**gone, "auto": ["basalt"]}))
                prerequisites.find(Path(t), {})
                self.assertEqual(basalt.ROOT, found)


if __name__ == "__main__":
    unittest.main()
