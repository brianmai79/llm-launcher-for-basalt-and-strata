"""I programmi che usano il modello acceso: se ci sono, come si aprono, come si chiudono."""
import os
import shutil
import subprocess
import time
from pathlib import Path

import runner
from hw import NO_WINDOW

NAMES = {"codex": "Codex Desktop", "terminal": "Codex nel terminale"}
APP = "OpenAI.Codex_2p2nqsd0c76g0"  # il nome del pacchetto nello Store: non cambia con le versioni
CLOSE_SECONDS = 10


def installed(name):
    if name == "codex":
        return (Path(os.environ.get("LOCALAPPDATA", "")) / "Packages" / APP).is_dir()
    return bool(shutil.which("codex"))


def open(name):
    if name == "codex":
        subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{APP}!App"])
    else:
        subprocess.Popen(f'cmd.exe /s /k ""{shutil.which("codex")}""', cwd=Path.home(), creationflags=subprocess.CREATE_NEW_CONSOLE)


def close():
    """Chiude Codex Desktop: prima glielo chiede, poi lo ferma con tutto cio' che ha acceso. I Codex nel terminale non si toccano."""
    if any(runner.descends(os.getpid(), pid) for pid in runner.tops("codex.exe", "ChatGPT.exe")):
        raise RuntimeError("Il launcher è stato aperto da Codex Desktop e si chiuderebbe con lui: chiudi e riapri Codex tu.")
    alive = {pid: runner.born(pid) for pid in runner.tops("codex.exe", "ChatGPT.exe")}

    def wait():
        end = time.monotonic() + CLOSE_SECONDS
        while (left := [pid for pid, at in alive.items() if at and runner.born(pid) == at]) and time.monotonic() < end:
            time.sleep(0.2)
        return left
    for pid in alive:
        subprocess.run(["taskkill", "/PID", str(pid)], capture_output=True, creationflags=NO_WINDOW)
    for pid in wait():
        runner.kill(pid)
    if wait():
        raise RuntimeError("Codex Desktop non si è chiuso: chiudilo tu e premi di nuovo Avvia.")
