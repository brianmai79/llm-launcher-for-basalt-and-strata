"""Un lavoro lungo alla volta (download, avvio, prova), con avanzamento leggibile dalla pagina."""
import threading


class Job:
    def __init__(self):
        self._lock = threading.Lock()
        self._s = {"running": False, "name": "", "pct": None, "text": "", "log": [], "error": None, "engine": None, "step": None}
        self.cancelled = False

    def start(self, name, fn, engine=None):
        """Avvia fn(job) in un thread; False se un altro lavoro e' in corso. engine = il motore che accende."""
        with self._lock:
            if self._s["running"]:
                return False
            self._s = {"running": True, "name": name, "pct": None, "text": "", "log": [], "error": None, "engine": engine, "step": None}
            self.cancelled = False
        threading.Thread(target=self._run, args=(fn,), daemon=True).start()
        return True

    def _run(self, fn):
        error = None
        try:
            fn(self)
        except Exception as e:  # l'errore va mostrato nella pagina, non perso nel thread
            error = str(e) or type(e).__name__
        with self._lock:
            self._s["error"] = "annullato" if self.cancelled else error
            self._s["running"] = False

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
        self.cancelled = True

    def state(self):
        with self._lock:
            return {**self._s, "log": list(self._s["log"])}
