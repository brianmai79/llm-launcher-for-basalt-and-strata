"""Pezzi comuni alle prove dei due motori: nomi dei drafter, contesti, immagini nuove."""
import base64
import http.client
import json
import random
import struct
import threading
import time
import zlib
from statistics import median

import history

DRAFTERS = {
    "dmtp": ("DMTP", "MTP per la prima parola, DFlash 2 per le altre"),
    "dflash2": ("DFlash 2", "Propone un blocco di parole alla volta"),
    "mtp": ("MTP", "Lo strato di bozza del modello"),
    "on": ("Drafter", "L'unico drafter di questo modello"),
    "profilo": ("Come nel profilo", "Per questo modello il launcher non conosce alternative"),
    "off": ("Senza drafter", "Il termine di paragone"),
}
CONTEXTS = [8192, 32768, 131072, 262144, 524288, 1048576]
SHORTEST = 20000  # la prova legge 16K token e poi scrive
SIZES = [(1280, 960), (1920, 1080)]


def drafter(key, default, current, name=None):
    title, text = DRAFTERS[key]
    return {"id": key, "name": name or title, "text": text, "default": key == default, "current": key == current}


def contexts(top, default, current, gib=lambda n: None, limit=None):
    """gib = memoria della cache con quel contesto, None se non si sa; limit = quanta ne puo' stare sulla scheda."""
    out = []
    for n in sorted({*CONTEXTS, *(x for x in (default, current) if x)}):
        if n > top:
            continue
        size = gib(n)
        no = "più corto del testo di prova, che è di 16K" if n < SHORTEST else f"circa {size:.1f} GiB: non entra".replace(".", ",") if size and limit and size > limit else None
        out.append({"tokens": n, "gib": size and round(size, 1), "no": no, "default": n == default, "current": n == current})
    return out


def number(rows, key):
    v = next((str(r["value"]) for r in rows if r["key"] == key), "")
    return int(v) if v.isdigit() else None


def png(w, h, seed):
    """Un'immagine sempre nuova: i motori tengono in memoria quelle gia' viste."""
    rnd = random.Random(seed)
    bands = [b"\0" + b"".join(rnd.randbytes(3) * 40 for _ in range(w // 40 + 1))[:w * 3] for _ in range(h // 40 + 1)]
    chunk = lambda kind, data: struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(b"".join(bands[y // 40] for y in range(h)), 1)) + chunk(b"IEND", b"")


def _look(port, key, w, h):
    url = "data:image/png;base64," + base64.b64encode(png(w, h, time.time_ns())).decode()
    body = json.dumps({"model": "local", "max_tokens": 1, "messages": [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": url}}, {"type": "text", "text": "Che cosa vedi?"}]}]})
    c, begin = http.client.HTTPConnection("127.0.0.1", port, timeout=300), time.monotonic()
    try:
        c.request("POST", "/v1/chat/completions", body, {"Content-Type": "application/json", **({"Authorization": f"Bearer {key}"} if key else {})})
        r = c.getresponse()
        text = r.read()
    finally:
        c.close()
    if r.status != 200:
        raise ValueError(f"il motore non ha letto l'immagine ({r.status}): {text[:200].decode('utf-8', 'replace')}")
    return time.monotonic() - begin


def images(job, port, key):
    """Secondi per leggere un'immagine, {misura: tre giri}. Il primo giro a vuoto carica il lettore."""
    _look(port, key, 640, 480)
    out = {}
    for w, h in SIZES:
        runs = []
        for i in range(history.RUNS):
            if job.cancelled:
                return None
            job.phase("Immagini", f"{w}x{h}, giro {i + 1} su {history.RUNS}")
            runs.append(_look(port, key, w, h))
        out[f"{w}x{h}"] = {"mean": round(sum(runs) / len(runs), 2), "min": round(min(runs), 2), "max": round(max(runs), 2)}
    return out


# gli stessi per ogni modello dei due motori: gli strumenti di Basalt e Strata usano testi diversi e i loro numeri non si confrontano
TEXTS = {"Conversazione": "Spiegami in modo semplice perché il cielo è blu e perché al tramonto diventa rosso.",
         "Codice": "Scrivi in Python una classe Conto con deposito, prelievo, saldo e storico dei movimenti, con i test.",
         "Prosa": "Scrivi l'inizio di un racconto ambientato in un faro abbandonato, con descrizioni ricche."}


def _write(job, port, key, text):
    """Token al secondo mentre scrive fino a 300 token, dal primo all'ultimo: la lettura della domanda non conta. None se annullata."""
    body = json.dumps({"model": "local", "messages": [{"role": "user", "content": text}], "max_tokens": 300, "temperature": 0, "stream": True, "stream_options": {"include_usage": True}})
    c, first, last, n = http.client.HTTPConnection("127.0.0.1", port, timeout=300), None, None, 0
    try:
        c.request("POST", "/v1/chat/completions", body, {"Content-Type": "application/json", **({"Authorization": f"Bearer {key}"} if key else {})})
        r = c.getresponse()
        if r.status != 200:
            raise ValueError(f"il motore non ha scritto il testo ({r.status}): {r.read()[:200].decode('utf-8', 'replace')}")
        for line in r:
            if job.cancelled:
                return None
            if not line.startswith(b"data: {"):
                continue
            got = json.loads(line[6:])
            n = (got.get("usage") or {}).get("completion_tokens") or n
            delta = (got.get("choices") or [{}])[0].get("delta") or {}
            if any(delta.get(k) for k in ("content", "reasoning_content", "reasoning")):
                last = time.perf_counter()
                first = first or last
    finally:
        c.close()
    if n < 2 or not first or last <= first:
        raise ValueError("il motore non ha scritto abbastanza testo da misurare")
    return (n - 1) / (last - first)


def common(job, port, key):
    """Le velocita' sui testi comuni, {testo: tre giri}; None se annullata. Il primo giro a vuoto scalda il motore."""
    out = {}
    for name, text in [(None, "Ciao"), *TEXTS.items()]:
        runs = []
        for i in range(history.RUNS if name else 1):
            if job.cancelled:
                return None
            job.phase("Testi del confronto", f"{name}, giro {i + 1} su {history.RUNS}" if name else "")
            try:
                runs.append(_write(job, port, key, text))
            except ValueError:
                if name:  # al saluto puo' rispondere con una parola sola
                    raise
        if name:
            out[name] = history.speed(runs)
    return out


EVERY = 3  # secondi


class Watts:
    """Il limite della scheda mentre lavora: a riposo un portatile lo cambia da solo, e quel numero non dice niente della prova."""

    def __init__(self, read):
        self.read, self.seen, self.done = read, [], None

    def _look(self):
        if (now := self.read()) and now[0] >= 50 and now[1]:
            self.seen.append(now[1])

    def _loop(self):
        self._look()
        while not self.done.wait(EVERY):
            self._look()

    def __enter__(self):
        self.done = threading.Event()
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()

    def __exit__(self, *_):
        self.done.set()
        self.thread.join()
        self._look()

    def steady(self):
        """I watt della prova; errore se a meta' sono cambiati, None se non si sono letti."""
        if not self.seen:
            return None
        third = max(1, len(self.seen) // 3)
        first, last = round(median(self.seen[:third])), round(median(self.seen[-third:]))
        if abs(first - last) > max(first, last) / 5:
            raise ValueError(f"il limite della scheda è passato da {first} a {last} W durante la prova: i numeri non valgono. Riprova con l'alimentatore collegato.")
        # Dynamic Boost abbassa e rialza il limite di continuo: vale il piu' alto, ma non un valore isolato di un altro regime
        return round(max(w for w in self.seen if w <= median(self.seen) * 1.2))
