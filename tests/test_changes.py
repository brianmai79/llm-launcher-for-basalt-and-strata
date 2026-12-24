import tempfile
import unittest
from pathlib import Path

import changes

OLD = {"Basalt": {"versione": "0.10.0"}, "Basalt, default": {"kv": "fp16", "spec": "8 " * 40}, "File": {"a": 1, "b": 2}}


class CompareTest(unittest.TestCase):
    def test_says_what_is_new_changed_or_gone(self):
        new = {"Basalt": {"versione": "0.11.0"}, "Basalt, default": {"kv": "int8", "spec": "9 " * 40}, "File": {"a": 1, "c": 3}}
        self.assertEqual(changes.compare(OLD, new), ["Basalt, versione: 0.10.0 → 0.11.0", "Basalt, default, kv: fp16 → int8", "Basalt, default, spec: aggiornato",
                                                     "File, b: non c'è più", "File, c: nuovo"])

    def test_nothing_changed_nothing_said(self):
        self.assertEqual(changes.compare(OLD, OLD), [])

    def test_an_area_that_cannot_be_read_is_not_a_list_of_losses(self):
        self.assertEqual(changes.compare(OLD, {**OLD, "File": {}}), [])
        self.assertEqual(changes.compare(OLD, {**OLD, "Basalt": {"versione": None}}), [])

    def test_a_new_area_is_not_news(self):
        self.assertEqual(changes.compare(OLD, {**OLD, "Codex": {"modello": "x"}}), [])


class RecordTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.file = Path(self.tmp.name) / "changes.json"

    def test_first_time_is_only_a_starting_point(self):
        self.assertEqual(changes.record(self.file, OLD, "2026-12-22"), [])

    def test_events_are_kept_newest_first(self):
        changes.record(self.file, OLD, "2026-12-22")
        changes.record(self.file, {**OLD, "Basalt": {"versione": "0.11.0"}}, "2026-12-23")
        got = changes.record(self.file, {**OLD, "Basalt": {"versione": "0.12.0"}}, "2026-12-24")
        self.assertEqual([(e["date"], e["text"]) for e in got], [("2026-12-24", "Basalt, versione: 0.11.0 → 0.12.0"), ("2026-12-23", "Basalt, versione: 0.10.0 → 0.11.0")])

    def test_unreadable_area_keeps_its_last_known_value(self):
        changes.record(self.file, OLD, "1")
        changes.record(self.file, {**OLD, "Basalt": {"versione": None}, "File": {}}, "2")
        self.assertEqual([e["text"] for e in changes.record(self.file, {**OLD, "Basalt": {"versione": "0.11.0"}}, "3")], ["Basalt, versione: 0.10.0 → 0.11.0"])

    def test_damaged_file_starts_again(self):
        self.file.write_text("{", encoding="utf-8")
        self.assertEqual(changes.record(self.file, OLD, "1"), [])


if __name__ == "__main__":
    unittest.main()
