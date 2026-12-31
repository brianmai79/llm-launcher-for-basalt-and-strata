import http.client
import json
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import jobs
import launcher
import runner


class ServerTest(unittest.TestCase):
    def setUp(self):
        self.srv = launcher.make_server(0, token="segreto", api={
            "live": lambda q: {"ok": True},
            "echo": lambda q: q,
            "boom": lambda q: 1 / 0,
        })
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()

    def ask(self, method, path, body=None, host=None, token="segreto"):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        head = {"Host": host or f"127.0.0.1:{self.port}"}
        if token:
            head["X-Launcher-Token"] = token
        c.request(method, path, json.dumps(body) if body is not None else None, head)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, data

    def test_listens_only_on_loopback(self):
        self.assertEqual(self.srv.server_address[0], "127.0.0.1")

    def test_foreign_host_is_refused(self):
        self.assertEqual(self.ask("GET", "/", host="evil.example")[0], 403)
        self.assertEqual(self.ask("POST", "/api/echo", {}, host="evil.example")[0], 403)

    def test_api_needs_the_token(self):
        self.assertEqual(self.ask("POST", "/api/echo", {"a": 1}, token=None)[0], 403)
        self.assertEqual(self.ask("GET", "/api/live", token="altro")[0], 403)
        self.assertEqual(self.ask("GET", "/api/live")[0], 200)

    def test_files_outside_web_are_not_served(self):
        for p in ("/../launcher.py", "/%2e%2e/launcher.py", "/launcher.py", "/..%5claunchER.py", "/data/params.json"):
            self.assertEqual(self.ask("GET", p)[0], 404, p)

    def test_the_page_stays_the_one_of_this_version(self):
        """I file cambiati mentre il launcher e' aperto chiederebbero dati che lui non ha."""
        before = self.ask("GET", "/app.js")
        with tempfile.TemporaryDirectory() as d, mock.patch.object(launcher, "WEB", Path(d)):
            Path(d, "app.js").write_text("nuova")
            self.assertEqual(self.ask("GET", "/app.js"), before)

    def test_page_carries_the_token(self):
        status, body = self.ask("GET", "/", token=None)
        self.assertEqual(status, 200)
        self.assertIn(b"segreto", body)

    def test_page_cannot_load_or_send_anything_elsewhere(self):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        c.request("GET", "/")
        policy = c.getresponse().getheader("Content-Security-Policy")
        c.close()
        self.assertIn("default-src 'none'", policy)
        self.assertNotIn("http", policy)

    def test_post_passes_the_body_and_errors_stay_json(self):
        self.assertEqual(json.loads(self.ask("POST", "/api/echo", {"a": 1})[1]), {"a": 1})
        status, body = self.ask("GET", "/api/boom")
        self.assertEqual(status, 500)
        self.assertIn("division", json.loads(body)["error"])

    def test_broken_body_is_a_400(self):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        c.request("POST", "/api/echo", "{rotto", {"X-Launcher-Token": "segreto"})
        self.assertEqual(c.getresponse().status, 400)
        c.close()

    def test_two_servers_never_share_a_port(self):
        with self.assertRaises(OSError):
            launcher.make_server(self.port, token="x", api={}).server_close()

    def test_start_takes_a_free_port_without_knocking_on_the_others(self):
        t = time.monotonic()
        srv, running = launcher.start([0, 0, 0])
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        self.assertLess(time.monotonic() - t, 0.5)
        self.assertIsNone(running)

    def test_a_second_start_while_the_first_is_still_loading_finds_it(self):
        first, _ = launcher.start([0])
        self.addCleanup(first.server_close)
        self.addCleanup(first.shutdown)
        port = first.server_address[1]
        self.assertEqual(launcher.start([port]), (None, port))

    def test_requests_wait_for_the_loading_to_end(self):
        srv, _ = launcher.start([0])
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)

        def ready():
            srv.api = {"state": lambda a: {"ok": 1}}
            srv.ready.set()
        threading.Timer(0.3, ready).start()
        c = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=5)
        c.request("GET", "/api/state", headers={"X-Launcher-Token": srv.token})
        r = c.getresponse()
        self.assertEqual((r.status, json.loads(r.read())), (200, {"ok": 1}))
        c.close()

    def test_waking_from_sleep_is_not_a_closed_window(self):
        self.assertEqual(launcher.after_sleep(now=8000, previous=1000, last_seen=990), 8000)
        self.assertEqual(launcher.after_sleep(now=1005, previous=1000, last_seen=990), 990)

    def test_a_second_start_finds_the_first(self):
        self.assertTrue(launcher.is_running(self.port))
        self.assertFalse(launcher.is_running(1))


class ReplaceTest(unittest.TestCase):
    """Un launcher di una versione precedente, rimasto in sottofondo, lascia il posto a quello appena aperto."""
    OLD = """import sys; sys.path.insert(0, sys.argv[1])
import launcher, runner, subprocess, time
launcher.VERSION = sys.argv[2] or launcher.VERSION
srv, _ = launcher.start([0])
srv.busy = lambda: sys.argv[3] == "occupato"
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], creationflags=runner.NO_WINDOW)
print(srv.server_address[1], child.pid, flush=True)
time.sleep(60)"""

    def old(self, version, busy="libero"):
        p = subprocess.Popen([sys.executable, "-c", self.OLD, str(launcher.HERE), version, busy], stdout=subprocess.PIPE, text=True)
        port, child = map(int, p.stdout.readline().split())
        self.addCleanup(p.stdout.close)
        self.addCleanup(p.wait)
        self.addCleanup(p.kill)
        self.addCleanup(runner.kill, child)
        return p, port, child

    def test_an_older_one_is_replaced_and_its_engine_stays_on(self):
        p, port, child = self.old("vecchia")
        srv, running = launcher.start([port])
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        self.assertEqual((running, srv.server_address[1]), (None, port))
        self.assertIsNotNone(p.wait(5))
        self.assertIsNotNone(runner.born(child))

    def test_the_same_version_or_a_busy_one_stays(self):
        for version, busy in (("", "libero"), ("vecchia", "occupato")):
            p, port, _ = self.old(version, busy)
            self.assertEqual(launcher.start([port]), (None, port))
            self.assertIsNone(p.poll())


class IdleTest(unittest.TestCase):
    def test_closes_only_when_nobody_looks_and_nothing_runs(self):
        self.assertFalse(launcher.should_exit(now=100, last_seen=50, busy=False))
        self.assertTrue(launcher.should_exit(now=400, last_seen=50, busy=False))
        self.assertFalse(launcher.should_exit(now=400, last_seen=50, busy=True))


class ClosedWindow(unittest.TestCase):
    """La finestra chiusa si riconosce dal suo saluto; una ridotta a icona o congelata dal browser no."""
    def setUp(self):
        self.srv = launcher.make_server(0, token="t", api={"live": lambda a: {}})
        self.srv.ready.set()
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        self.app = mock.Mock(**{"job.state.return_value": {"running": False, "step": None}, "lit.return_value": True})

    def ask(self, path, page, method="GET", token="t"):
        c = http.client.HTTPConnection("127.0.0.1", self.srv.server_address[1], timeout=5)
        c.request(method, path, headers={"X-Launcher-Token": token, "X-Launcher-Page": page})
        status = c.getresponse().status
        c.close()
        return status

    def closed(self, later, window=lambda: True):
        return launcher.closed(time.monotonic() + later, self.srv, self.app, window)

    def test_a_goodbye_closes_after_a_moment_and_a_reload_does_not(self):
        self.ask("/api/live", "a")
        self.assertEqual(self.ask("/api/bye", "a", "POST"), 200)
        self.assertFalse(self.closed(5))
        self.assertTrue(self.closed(12))
        self.ask("/api/live", "nuova")
        self.assertFalse(self.closed(12))

    def test_a_second_window_keeps_it_open(self):
        self.ask("/api/live", "a")
        self.ask("/api/live", "b")
        self.ask("/api/bye", "a", "POST")
        self.assertFalse(self.closed(60))
        self.ask("/api/bye", "b", "POST")
        self.assertTrue(self.closed(12))

    def test_a_frozen_second_window_still_counts(self):
        self.ask("/api/live", "a")
        self.srv.pages["a"] -= 9999
        self.ask("/api/live", "b")
        self.ask("/api/bye", "b", "POST")
        self.assertFalse(self.closed(60))
        self.assertFalse(self.closed(5, lambda: False))
        self.assertTrue(self.closed(60, lambda: False))

    def test_opening_it_again_at_the_last_moment_gives_time_to_the_page(self):
        self.ask("/api/bye", "a", "POST")
        self.srv.last_seen -= 9
        self.assertTrue(self.closed(2))
        self.ask("/ping", "")
        self.assertFalse(self.closed(5))

    def test_a_goodbye_needs_the_token(self):
        self.ask("/api/live", "a")
        self.assertEqual(self.ask("/api/bye", "a", "POST", "altro"), 403)
        self.assertFalse(self.closed(12))

    def test_a_silent_window_never_stops_a_running_model(self):
        self.ask("/api/live", "a")
        self.assertFalse(self.closed(9999))  # ridotta a icona e congelata
        self.assertTrue(self.closed(9999, lambda: False))  # il browser si e' chiuso senza salutare
        self.app.lit.return_value = False
        self.assertTrue(self.closed(9999))

    def test_a_job_ends_first_but_a_start_is_cancelled(self):
        self.ask("/api/bye", "a", "POST")
        self.app.job.state.return_value = {"running": True, "step": None}
        self.assertFalse(self.closed(12))
        self.app.job.cancel.assert_not_called()
        self.app.job.state.return_value = {"running": True, "step": "model"}
        self.assertFalse(self.closed(12))
        self.app.job.cancel.assert_called_once()


class JobTest(unittest.TestCase):
    def wait(self, job):
        for _ in range(200):
            if not job.state()["running"]:
                return job.state()
            time.sleep(0.01)
        self.fail("lavoro mai finito")

    def test_one_job_at_a_time(self):
        job, gate = jobs.Job(), threading.Event()
        self.assertTrue(job.start("primo", lambda j: gate.wait(5)))
        self.assertFalse(job.start("secondo", lambda j: None))
        self.assertEqual(job.state()["name"], "primo")
        gate.set()
        self.wait(job)
        self.assertTrue(job.start("terzo", lambda j: None))
        self.wait(job)

    def test_error_is_reported_and_frees_the_slot(self):
        job = jobs.Job()

        def fail(j):
            raise ValueError("disco pieno")
        job.start("x", fail)
        self.assertEqual(self.wait(job)["error"], "disco pieno")
        self.assertTrue(job.start("y", lambda j: None))
        self.assertIsNone(self.wait(job)["error"])

    def test_state_is_readable_from_a_second_page(self):
        job, gate = jobs.Job(), threading.Event()

        def work(j):
            j.update(40, "quasi a meta'")
            j.log("riga")
            gate.wait(5)
        job.start("x", work)
        for _ in range(200):
            if job.state()["log"]:
                break
            time.sleep(0.01)
        a, b = job.state(), job.state()
        self.assertEqual((a["pct"], a["text"], a["log"]), (40, "quasi a meta'", ["riga"]))
        self.assertEqual(a["log"], b["log"])
        gate.set()
        self.wait(job)

    def test_cancel_is_seen_by_the_work(self):
        job = jobs.Job()

        def work(j):
            while not j.cancelled:
                time.sleep(0.005)
        job.start("x", work)
        job.cancel()
        self.assertEqual(self.wait(job)["error"], "annullato")


if __name__ == "__main__":
    unittest.main()
