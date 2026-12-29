"""Un lavoro lungo alla volta (download, avvio, prova), con avanzamento leggibile dalla pagina."""
import copy
import threading
import time


class Job:
    def __init__(self):
        self._lock = threading.Lock()
        self._s = {"running": False, "name": "", "pct": None, "text": "", "log": [], "error": None, "engine": None, "step": None, "harness": None, "plan": None}
        self._stop, self._skip, self._part = False, None, None

    @property
    def cancelled(self):
        """Vale anche per il solo modello saltato: chi lavora si ferma, la prova passa al prossimo."""
        return self._stop or (self._skip is not None and self._skip == self._part)

    @property
    def stopped(self):
        return self._stop

    def start(self, name, fn, engine=None, harness=None):
        """Avvia fn(job) in un thread; False se un altro lavoro e' in corso. engine = il motore che accende, harness = il programma che aprira'."""
        with self._lock:
            if self._s["running"]:
                return False
            self._s = {"running": True, "name": name, "pct": None, "text": "", "log": [], "error": None, "engine": engine, "step": None, "harness": harness, "plan": None}
            self._stop, self._skip, self._part = False, None, None
        threading.Thread(target=self._run, args=(fn,), daemon=True).start()
        return True

    def _run(self, fn):
        error = None
        try:
            fn(self)
        except Exception as e:  # l'errore va mostrato nella pagina, non perso nel thread
            error = str(e) or type(e).__name__
        with self._lock:
            self._s["error"] = "annullato" if self._stop else error
            self._s["running"] = False
            for r in (self._s["plan"] or {}).get("runs", []):  # cio' che non e' finito non e' stato provato
                for c in r["combos"]:
                    c["state"] = {"wait": "skip", "run": "skip"}.get(c["state"], c["state"])

    def update(self, pct, text=""):
        with self._lock:
            self._s["pct"], self._s["text"] = pct, text

    def at(self, step):
        """A che punto e' la catena di avvio: engine, model, config, harness."""
        with self._lock:
            self._s["step"] = step

    def log(self, line):
        with self._lock:
            self._s["log"] = (self._s["log"] + [str(line)])[-500:]

    def cancel(self):
        self._stop = True

    # ---------- una prova con piu' modelli ----------

    def plan(self, runs):
        with self._lock:
            self._s["plan"] = {"started": time.time(), "begun": None, "runs": runs, "phases": []}

    def part(self, i):
        """Tocca al modello i. Da qui un «salta» premuto per quello di prima non vale piu'."""
        with self._lock:
            self._part, self._s["engine"] = i, self._s["plan"]["runs"][i]["engine"]

    def combo(self, i, phases=None, **now):
        """Lo stato di una combinazione del modello in corso; con `phases` comincia adesso."""
        with self._lock:
            plan = self._s["plan"]
            plan["runs"][self._part]["combos"][i].update(now)
            if phases:
                plan["begun"], plan["phases"] = time.time(), [{"name": p, "state": "wait", "text": ""} for p in phases]

    def phase(self, name, text=""):
        """Comincia o va avanti una fase: quelle prima sono finite."""
        with self._lock:
            phases = (self._s["plan"] or {}).get("phases") or []
            at = next((i for i, p in enumerate(phases) if p["name"] == name), None)
            if at is None:
                return
            for p in phases[:at]:
                p["state"] = "ok"
            phases[at].update(state="run", text=text)

    def skip(self, i):
        self._skip = i

    def state(self):
        with self._lock:
            return copy.deepcopy(self._s)
