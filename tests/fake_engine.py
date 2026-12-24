"""Un finto motore: python fake_engine.py PORTA MODO. Apre subito la porta, come fa Basalt."""
import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

port, mode, born = int(sys.argv[1]), sys.argv[2], time.monotonic()
print("caricamento api_key=sk-segreto", flush=True)


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path == "/health":
            ready = mode == "ok" and time.monotonic() - born > 0.6
            body = {"loaded": ready, "load": {"percent": 40, "gib": 12.5}}
        elif self.headers.get("Authorization") not in (None, "Bearer " + os.environ.get("STRATA_API_KEY", "")) or os.environ.get("STRATA_API_KEY") and not self.headers.get("Authorization"):
            body = {"error": {"message": "missing or wrong API key"}, "loaded": False}
        else:
            body = {"data": [{"id": "finto", "context_length": 1000, "architecture": {"input_modalities": ["text", "video"]}}]}
        self.answer(body)

    def do_POST(self):
        asked = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if not asked.get("stream") or mode == "mute":
            return self.answer({"choices": []})
        self.send_response(200)
        self.end_headers()
        for i, part in enumerate(({"role": "assistant"}, {"reasoning_content": "penso"}, *[{"content": "a"}] * (40 if mode == "slow" else 1), {"content": "b"})):
            time.sleep(0.2 if mode == "slow" else 0.01 if i > 1 else 0)
            self.wfile.write(f"data: {json.dumps({'choices': [{'delta': part}]})}\n\n".encode())
            self.wfile.flush()
        self.wfile.write(b'data: {"choices": [], "usage": {"completion_tokens": 40}}\n\ndata: [DONE]\n\n')

    def answer(self, body):
        out = json.dumps(body).encode()
        self.send_response(200 if body.get("loaded", True) else 503)
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)


srv = ThreadingHTTPServer(("127.0.0.1", port), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
if mode == "dies":
    time.sleep(0.3)
    print("error: memoria finita", file=sys.stderr, flush=True)
    sys.exit(3)
time.sleep(60)
