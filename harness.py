"""I programmi che usano il modello acceso: se ci sono, come si aprono, come si chiudono."""
import os
import subprocess
import time
from pathlib import Path

import opencode
import runner
import terminal
from hw import NO_WINDOW

NAMES = {"codex": "Codex Desktop", "terminal": "Codex nel terminale", "opencode": "OpenCode Desktop", "opencode_terminal": "OpenCode nel terminale", **terminal.TITLES}
APP = "OpenAI.Codex_2p2nqsd0c76g0"  # il nome del pacchetto nello Store: non cambia con le versioni
CLOSE_SECONDS = 10


def installed(name):
    if name == "codex":
        return (Path(os.environ.get("LOCALAPPDATA", "")) / "Packages" / APP).is_dir()
    if name == "opencode":
        return (opencode.DESKTOP / "opencode-desktop.exe").is_file() and bool(opencode.program())
    return bool(_command(name))


def found():
    """I programmi trovati su questo PC, ognuno una volta."""
    return list(dict.fromkeys(title.removesuffix(" Desktop").removesuffix(" nel terminale") for name, title in NAMES.items() if installed(name)))


def _command(name):
    """Il programma da aprire nel terminale, o None."""
    return terminal.program(name) if name in terminal.TITLES else opencode.program(True) if name == "opencode_terminal" else runner.which("codex")


def open(name, args=()):
    """Apre l'harness. Quelli nel terminale restituiscono la loro finestra: {pid, born}."""
    if name == "codex":
        subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{APP}!App"])
    elif name == "opencode":
        subprocess.Popen([str(opencode.DESKTOP / "opencode-desktop.exe")], cwd=Path.home())
    else:
        line = " ".join([f'"{_command(name)}"', *([terminal.line(args)] if args else [])])
        p = subprocess.Popen(f'cmd.exe /s /k "{line}"', cwd=Path.home(), env={**os.environ, "PATH": runner.path_now()}, creationflags=subprocess.CREATE_NEW_CONSOLE)
        return {"pid": p.pid, "born": runner.born(p.pid)}


def since(window):
    """Da quando e' aperto il programma in una finestra aperta da qui; None se e' stato chiuso."""
    if not window or runner.born(window["pid"]) != window["born"]:
        return None
    alive = any(up == window["pid"] and exe.lower() not in ("conhost.exe", "openconsole.exe") for _, up, exe in runner._processes())
    return window["born"] / 1e7 - 11644473600 if alive else None  # Windows conta i decimi di microsecondo dal 1601


def opencode_open():
    """Da quando sono aperti OpenCode Desktop e il piu' vecchio OpenCode nel terminale; None se chiusi."""
    rows = {pid: (up, exe.lower()) for pid, up, exe in runner._processes()}

    def shell(pid, up):  # il servizio che OpenCode lascia acceso ha per padre un altro OpenCode, o nessuno: Windows puo' averne riusato il numero
        return up in rows and up != os.getpid() and not rows[up][1].startswith("opencode") and (runner.born(up) or float("inf")) <= (runner.born(pid) or 0)
    app = [runner.born(pid) for pid, (_, exe) in rows.items() if exe == "opencode-desktop.exe"]
    terminal = [runner.born(pid) for pid, (up, exe) in rows.items() if exe in ("opencode.exe", "opencode-cli.exe") and shell(pid, up)]
    return tuple(min(ts) / 1e7 - 11644473600 if (ts := list(filter(None, t))) else None for t in (app, terminal))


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
