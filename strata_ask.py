"""Le 12 domande della prova di Strata a un motore qualsiasi, corrette con le sue stesse regole.

Gira con il Python di Strata: strata_ask.py CARTELLA_CONTROL PORTA. Una riga JSON per domanda."""
import json
import sys

sys.path.insert(0, sys.argv[1])
from strata_cli import bench_standard as standard  # noqa: E402

target = standard.Target(f"http://127.0.0.1:{int(sys.argv[2])}", None)
for spec in standard.load_corpus().specs:
    if spec["phase"] != "sanity":
        continue
    raw = standard.stream_chat(target, spec, None, timeout_s=600)
    status = "failed" if raw["error"] else "truncated" if raw["finish_reason"] == "length" else "completed"
    verdict = standard.evaluate(spec, status, "".join(raw["content"]), list(raw["tool_calls"].values()))
    print(json.dumps({"id": spec["id"], "passed": verdict["passed"], "reason": (raw["error"] or {}).get("message") or verdict["reason"], "failed": status == "failed"}), flush=True)
