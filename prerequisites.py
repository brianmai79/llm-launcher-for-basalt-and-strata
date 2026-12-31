"""Cosa c'e' e cosa manca su questo PC, per l'ultima pagina dell'installer: prerequisites.py LINGUA FILE.
Una riga per voce, separata da tabulazioni: stato (ok, forse, no), nome, testo, scritta del tasto, indirizzo da aprire ("uv" = installarlo)."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import basalt
import harness
import hw
import launcher
import strata

DRIVERS = "https://www.nvidia.com/drivers/"
BASALT = f"https://github.com/{basalt.REPO}/blob/main/docs/install.md"
STRATA = f"https://github.com/{strata.REPO}/releases/latest"
CODEX = "https://openai.com/codex/"
DRIVER = 580  # R580 e Blackwell (12.0) sono i requisiti scritti da Basalt
CUBLAS = "cublas64_13.dll"


def card():
    """(nome, driver, generazione) della prima scheda NVIDIA, o None."""
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=name,driver_version,compute_cap", "--format=csv,noheader"], capture_output=True, text=True, timeout=20, creationflags=hw.NO_WINDOW)
        name, driver, cap = (p.strip() for p in out.stdout.splitlines()[0].split(","))
        return None if out.returncode else (name, driver, cap)
    except (OSError, subprocess.TimeoutExpired, IndexError, ValueError):
        return None


def find(data, disks):
    """Ogni motore dove lo cercherebbe il launcher."""
    settings = launcher.read_json(data / "settings.json", {})
    homes, auto = settings.get("homes"), settings.get("auto")
    for name, engine in (("basalt", basalt), ("strata", strata)):
        if isinstance(homes, dict) and isinstance(homes.get(name), str):
            engine.move(homes[name])
            if not isinstance(auto, list) or name not in auto:  # scelta a mano: non la cambia neanche il launcher
                continue
        if engine.home()["problem"] and (found := engine.search(disks)):
            engine.move(found)


def engine_dir():
    return basalt.ROOT / f"basalt-v{basalt.version()}-windows-x64"


def has_cublas():
    folders = [engine_dir() / "bin", *map(Path, filter(None, os.environ.get("PATH", "").split(os.pathsep)))]
    return any((f / CUBLAS).is_file() for f in folders)


def rows(lang, card, basalt, strata, cublas, uv, found, venv):
    """found = i nomi degli harness trovati."""
    def say(it, en):
        return it if lang == "it" else en
    get, out = say("Scarica", "Download"), []

    def add(state, name, text, button="", target=""):
        out.append((state, name, text, button, target))

    gpu = say("Scheda NVIDIA", "NVIDIA card")
    if card:
        add("ok", gpu, f"{card[0]}, driver {card[1]}")
    else:
        add("no", gpu, say("Non la trovo, oppure mancano i driver. Il launcher funziona solo con schede NVIDIA.", "Not found, or its drivers are missing. The launcher only works with NVIDIA cards."), say("Driver", "Drivers"), DRIVERS)

    blackwell = not card or card[2] == "12.0"  # senza driver non si sa
    none = not strata and not (basalt and blackwell)
    one = say("Serve almeno un motore tra Basalt e Strata.", "You need at least one engine, Basalt or Strata.")
    if not blackwell:
        add("no" if basalt else "forse", "Basalt", say("Richiede una scheda RTX 50 (Blackwell). Con questa usa Strata.", "Needs an RTX 50 (Blackwell) card. Use Strata with this one."))
    elif not basalt:
        add("no" if none else "forse", "Basalt", one if none else say("Non trovato. Strata basta.", "Not found. Strata is enough."), say("Istruzioni", "Instructions"), BASALT)
    elif card and int(card[1].split(".")[0]) < DRIVER:
        add("no", "Basalt", say(f"Trovato, ma richiede il driver NVIDIA {DRIVER} o successivo.", f"Found, but it needs NVIDIA driver {DRIVER} or later."), say("Driver", "Drivers"), DRIVERS)
    elif not cublas:
        add("no", "Basalt", say(f"Trovato, ma manca cuBLAS di CUDA 13 ({CUBLAS}).", f"Found, but CUDA 13 cuBLAS is missing ({CUBLAS})."), say("Istruzioni", "Instructions"), BASALT)
    elif not venv:
        add("no", "Basalt", say("Trovato, ma va preparato: esegui «uv sync» nella sua cartella.", "Found, but not set up yet: run \"uv sync\" in its folder."), say("Istruzioni", "Instructions"), BASALT)
    else:
        add("ok", "Basalt", say("Trovato.", "Found."))
    if basalt and blackwell:
        if uv:
            add("ok", "uv", say("Trovato. Serve per preparare e aggiornare Basalt.", "Found. Needed to set up and update Basalt."))
        else:
            add("forse" if venv else "no", "uv", say("Manca. Serve per preparare e aggiornare Basalt.", "Missing. Needed to set up and update Basalt."), say("Installa", "Install"), "uv")

    if strata:
        add("ok", "Strata", say("Trovato.", "Found."))
    else:
        add("no" if none else "forse", "Strata", one if none else say("Non trovato. Basalt basta.", "Not found. Basalt is enough."), get, STRATA)
    if found:
        add("ok", "Harness", say("Trovati: ", "Found: ") + ", ".join(found) + ".")
    else:
        add("forse", "Harness", say("Nessuno tra Codex, OpenCode, Pi e Claude Code. Il launcher accende i motori anche senza.", "None of Codex, OpenCode, Pi or Claude Code. The launcher can start engines without them."), get, CODEX)
    return out


def main(lang, file):
    find(launcher.HERE / "data", hw.read()["disks"])
    got = rows(lang, card(), not basalt.lacks(basalt.ROOT), not strata.home()["problem"], has_cublas(), bool(shutil.which("uv")), harness.found(), engine_dir().joinpath(".venv").is_dir())
    Path(file).write_text("".join("\t".join(r) + "\n" for r in got), encoding="utf-8-sig")


if __name__ == "__main__":
    main(*sys.argv[1:3])
