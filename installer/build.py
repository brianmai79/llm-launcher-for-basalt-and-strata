"""Crea l'installer per Windows in installer/dist: py -3.15 installer/build.py 1.9
Serve Inno Setup 6. Scarica Python da python.org la prima volta e ne controlla l'impronta."""
import hashlib
import os
import re
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
BUILD, DIST = HERE / "build", HERE / "dist"
PYTHON = "https://www.python.org/ftp/python/3.15.3/python-3.15.3-amd64.zip"
SHA256 = "dbc2e800084e725942726e67cc8d9e65574b3c8287f3f09bb89429a8ac284307"  # da windows-3.15.3.json, nella stessa cartella di python.org
UNUSED = ("Doc/", "include/", "libs/", "Tools/", "Scripts/", "Lib/site-packages/", "Lib/test/", "Lib/idlelib/", "Lib/turtledemo/", "Lib/ensurepip/", "Lib/venv/", "Lib/pydoc_data/")
APP = re.compile(r"[a-z_]+\.(py|json|ps1)|web/[^/]+")  # tutto cio' che il launcher legge


def python_zip():
    path = BUILD / PYTHON.rsplit("/", 1)[1]
    if not path.is_file():
        with urllib.request.urlopen(PYTHON, timeout=60) as r:
            path.write_bytes(r.read())
    if hashlib.sha256(path.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{path} non è il pacchetto atteso: cancellalo e riprova")
    return path


def iscc():
    bases = (os.environ.get("LOCALAPPDATA", "") + "/Programs", os.environ.get("ProgramFiles(x86)", ""), os.environ.get("ProgramFiles", ""))
    found = next((p for b in bases if (p := Path(b) / "Inno Setup 6/ISCC.exe").is_file()), None)
    if not found:
        raise SystemExit("manca Inno Setup 6: winget install --id JRSoftware.InnoSetup --exact")
    return found


def main(version):
    if not re.fullmatch(r"\d+(\.\d+){1,3}", version):
        raise SystemExit("versione non valida, per esempio 1.9")
    compiler, source = iscc(), BUILD / "source"
    BUILD.mkdir(exist_ok=True)
    shutil.rmtree(source, ignore_errors=True)
    with zipfile.ZipFile(python_zip()) as z:
        z.extractall(source / "python", [n for n in z.namelist() if not n.startswith(UNUSED)])
    tracked = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.splitlines()
    for name in filter(APP.fullmatch, tracked):  # solo file di Git: niente data, che contiene impostazioni e chiave
        (source / "app" / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / name, source / "app" / name)
    subprocess.run([str(compiler), "/Qp", f"/DVersion={version}", f"/DSource={source}", f"/DOutput={DIST}", str(HERE / "installer.iss")], check=True)
    out = DIST / f"LLM-Launcher-{version}-windows-x64-setup.exe"
    print(f"{out}\n{out.stat().st_size / 1e6:.1f} MB\nSHA-256 {hashlib.sha256(out.read_bytes()).hexdigest()}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    main(sys.argv[1])
