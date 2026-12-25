"""I modelli che Strata supporta ufficialmente: tabelle lette dalle sue release, confronto con i file dei repository seguiti."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import launcher
import strata
import support
from tests import test_app

A, B, C = "a" * 64, "b" * 64, "c" * 64
OLD = [{"tag": "v1", "date": "2026-01-01T00:00:00Z", "add": [A, B, "u/Uno", "uno-Q4.gguf"], "drop": []}, {"tag": "v2", "date": "2026-02-01T00:00:00Z", "add": [C], "drop": [B]}]


def row(repo, version, sha, path=None, engine="strata"):
    return {"repo": repo, "author": repo.split("/")[0], "engine": engine, "version": version, "gib": 1, "is_new": False, "updated": None, "files": [{"path": path or f"{version}.gguf", "bytes": 1, "sha256": sha}]}


class SupportTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.cache = self.dir / "strata-support.json"
        (self.dir / "base.json").write_text(json.dumps(OLD), encoding="utf-8")
        self.enterContext(mock.patch.object(support, "SHIPPED", self.dir / "base.json"))

    def web(self, tables, tag="v3", date="2026-03-01T00:00:00Z", more=()):
        self.asked = []

        def fetch(url):
            self.asked.append(url)
            if "/releases" in url:
                return json.dumps([{"tag_name": t, "published_at": d, "draft": False, "prerelease": False} for t, d in [(tag, date), *more, ("v2", OLD[1]["date"]), ("v1", OLD[0]["date"])]])
            if "/git/trees/" in url:
                return json.dumps({"truncated": False, "tree": [{"path": p} for p in ("terminal/setup.py", "terminal/tests/setup.py", "engine/main.cpp")]})
            return tables
        return fetch

    def test_same_file_or_same_name_in_a_named_repository(self):
        have = support.now(OLD)
        self.assertTrue(support.has(have, "x/Altro", row("x/Altro", "v", A)["files"]))
        self.assertTrue(support.has(have, "u/Uno", row("u/Uno", "uno-Q4", "f" * 64)["files"]))  # ricaricato dall'autore
        self.assertFalse(support.has(have, "x/Copia", row("x/Copia", "uno-Q4", "f" * 64)["files"]))
        self.assertFalse(support.has(have, "x/Altro", row("x/Altro", "v", B)["files"]))  # tolto nella v2
        self.assertFalse(support.has(have, "x/Altro", row("x/Altro", "v", A)["files"] + row("x/Altro", "w", "f" * 64)["files"]))
        self.assertFalse(support.has(have, "x/Altro", []))

    def test_history_says_since_when_and_what_went_away(self):
        since, news = support.history(OLD, [row("x/R", "primo", A), row("x/R", "tolto", B), row("x/R", "dopo", C), row("x/R", "mai", "f" * 64)])
        self.assertEqual(since, {"x/R/primo": "v1", "x/R/dopo": "v2"})
        self.assertEqual([(n["tag"], n["add"], n["drop"]) for n in news], [("v2", ["x/R/dopo"], ["x/R/tolto"]), ("v1", ["x/R/primo", "x/R/tolto"], [])])

    def test_a_new_release_is_read_once_and_kept(self):
        text = f'F = {{"file": "nuovo.gguf", "sha": "{B}", "old": "{A}"}} # https://huggingface.co/u/Nuovo/resolve/main'
        got = support.update(self.cache, self.web(text))
        self.assertEqual((got[-1]["tag"], got[-1]["add"], got[-1]["drop"]), ("v3", sorted([B, "nuovo.gguf", "u/Nuovo"]), sorted([C, "u/Uno", "uno-Q4.gguf"])))
        self.assertEqual([u for u in self.asked if "raw." in u], ["https://raw.githubusercontent.com/Niko1221/Strata/v3/terminal/setup.py"])
        self.assertEqual(support.load(self.cache), got)
        support.update(self.cache, self.web(text))
        self.assertEqual(len(self.asked), 1)  # solo l'elenco delle release

    def test_moved_tables_do_not_empty_the_list(self):
        with self.assertRaisesRegex(ValueError, "v3"):
            support.update(self.cache, self.web("niente"))
        self.assertEqual(support.load(self.cache), OLD)

    def test_a_broken_cache_leaves_the_shipped_history(self):
        for text in ("null", "[1]", "{", '[{"tag": 1}]'):
            self.cache.write_text(text, encoding="utf-8")
            self.assertEqual(support.load(self.cache), OLD, text)

    def test_a_newer_launcher_wins_over_an_old_cache(self):
        self.cache.write_text(json.dumps([{"tag": "v1.5", "date": "2026-01-15T00:00:00Z", "add": ["vecchio.gguf"], "drop": [A]}]), encoding="utf-8")  # quello allegato salta le release senza cambiamenti
        self.assertEqual(support.load(self.cache), OLD)

    def test_the_shipped_history_is_usable(self):
        with mock.patch.object(support, "SHIPPED", Path(support.__file__).with_name("strata_data.json")):
            got = support.load(self.cache)
        self.assertGreater(sum(bool(support.SHA.fullmatch(x)) for x in support.now(got)), 250)
        self.assertEqual([r["date"] for r in got], sorted(r["date"] for r in got))


if __name__ == "__main__":
    unittest.main()
