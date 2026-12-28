"""Velocita' dal vivo: cosa si prende da /metrics, uguale per Basalt e Strata. Le risposte sono campioni veri di Strata 0.2.44, accorciati."""
import unittest
from unittest import mock

import launcher
import runner

LAST = {"prompt_tokens": 22853, "reused": 0, "prompt_ms": 6653.0, "decode_tok_s": 83.3, "output_tokens": 500}


def pace(live, last=None):
    with mock.patch.object(runner, "get", return_value={"live": live, "requests": [last] if last else []}):
        return runner.pace(1)


class Pace(unittest.TestCase):
    def test_reading(self):
        self.assertEqual(pace({"state": "reading", "prefill_tok_s_mean": 4071.4, "tok_s": None}, LAST), {"state": "read", "read": 4071.4, "write": None})

    def test_reading_before_the_first_number_does_not_show_the_last_request(self):
        self.assertEqual(pace({"state": "reading", "prefill_tok_s_mean": None, "tok_s": None}, LAST), {"state": "read", "read": None, "write": None})

    def test_writing_keeps_the_speed_of_its_own_reading(self):
        self.assertEqual(pace({"state": "generating", "prefill_tok_s_mean": 3457.3, "tok_s": 93.1}, LAST), {"state": "write", "read": 3457.3, "write": 93.1})

    def test_zero_is_not_a_speed(self):
        self.assertEqual(pace({"state": "generating", "prefill_tok_s_mean": 0.0, "tok_s": 0.0}), {"state": "write", "read": None, "write": None})

    def test_idle_shows_the_last_request(self):
        self.assertEqual(pace({"state": "idle"}, LAST), {"state": "idle", "read": 3435.0, "write": 83.3})

    def test_what_was_already_in_memory_was_not_read(self):
        self.assertEqual(pace({"state": "idle"}, {**LAST, "prompt_tokens": 10000, "reused": 9000, "prompt_ms": 500.0})["read"], 2000.0)

    def test_the_reading_speed_of_the_request_before_is_not_shown_again(self):
        # Basalt con piu' richieste insieme non lo azzera: ricompare identico finche' la nuova non ha il suo
        seen, first, second = {}, {**LAST, "id": "r_0001"}, {**LAST, "id": "r_0002"}
        def read(value, last):
            with mock.patch.object(runner, "get", return_value={"live": {"state": "reading", "prefill_tok_s_mean": value}, "requests": [last]}):
                return runner.pace(1, seen=seen)["read"]
        self.assertEqual([read(3400.0, first), read(3400.0, first), read(3400.0, second), read(3400.0, second), read(2100.0, second), read(2100.0, second)], [3400.0, 3400.0, None, None, 2100.0, 2100.0])

    def test_a_refused_request_does_not_hide_the_one_before(self):
        refused = {"prompt_tokens": 9, "reused": None, "prompt_ms": None, "decode_tok_s": None}
        with mock.patch.object(runner, "get", return_value={"live": {"state": "idle"}, "requests": [refused, LAST]}):
            self.assertEqual(runner.pace(1), {"state": "idle", "read": 3435.0, "write": 83.3})

    def test_idle_without_requests(self):
        self.assertEqual(pace({"state": "idle"}), {"state": "idle", "read": None, "write": None})

    def test_a_request_without_times(self):
        self.assertEqual(pace({"state": "idle"}, {"prompt_tokens": None, "reused": None, "prompt_ms": None, "decode_tok_s": None}), {"state": "idle", "read": None, "write": None})

    def test_an_engine_that_says_nothing_or_something_else(self):
        for got in (None, {}, {"error": "no"}, {"live": 3}, {"live": {"state": "idle"}, "requests": "x"}, {"live": {"state": "generating", "tok_s": "veloce", "prefill_tok_s_mean": True}, "requests": [7]}):
            with self.subTest(got=got), mock.patch.object(runner, "get", return_value=got):
                x = runner.pace(1)
                self.assertTrue(x is None or x["read"] is x["write"] is None)


class Api(unittest.TestCase):
    def test_uses_the_port_and_the_key_of_the_engine(self):
        app = launcher.App.__new__(launcher.App)
        app.engines, app.using, app.paces = {"strata": mock.Mock(PORT=5)}, {"strata": "chiave"}, {}
        with mock.patch.object(runner, "pace", return_value={"state": "idle"}) as p:
            self.assertEqual(app.speed({"engine": "strata"}), {"speed": {"state": "idle"}})
        p.assert_called_once_with(5, "chiave", app.paces)
        with self.assertRaises(ValueError):
            app.speed({"engine": "altro"})


if __name__ == "__main__":
    unittest.main()
