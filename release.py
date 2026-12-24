"""La versione del launcher: quale e' questa, quali sono uscite su GitHub, come si passa alla nuova."""
import json
import os
import re
import shutil
import subprocess
import urllib.request
from pathlib import Path

import files

NUMBER = "1.10"  # il tag della release e' v + questo numero
HERE = Path(__file__).resolve().parent
REPO = "brianmai79/llm-launcher-for-basalt-and-strata"
SOURCE = f"https://github.com/{REPO}.git"
PAGE = f"https://github.com/{REPO}/releases"
URL = f"https://api.github.com/repos/{REPO}/releases?per_page=30"
TAG = re.compile(r"v(\d+(?:\.\d+){1,3})", re.ASCII)


def _get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "engine-launcher"}), timeout=20) as r:
        return r.read()


def order(version):
    return [int(x) for x in version.split(".")]


def _points(text):
    """I punti elenco delle note, senza segni di Markdown: nella pagina diventano testo."""
    found = re.findall(r"^[-*] (.+?)\s*$", text, re.M)
    return [re.sub(r"\*\*|`", "", re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", x)) for x in found]


def _file(rel, version):
    name = f"LLM-Launcher-{version}-windows-x64-setup.exe"
    url = f"{PAGE}/download/v{version}/{name}"
    for a in rel.get("assets") or []:
        sha = re.fullmatch(r"sha256:([0-9a-f]{64})", a.get("digest") or "")
        if a.get("name") == name and a.get("browser_download_url") == url and sha and isinstance(a.get("size"), int) and a["size"] > 0:
            return {"url": url, "size": a["size"], "sha256": sha[1]}


def check(fetch=None):
    """Le versioni pubblicate, dalla piu' nuova. Le note sono in inglese e, dopo una riga, in italiano."""
    out = []
    for rel in json.loads((fetch or _get)(URL)):
        tag = TAG.fullmatch(rel.get("tag_name") or "")
        if not tag or rel.get("draft") or rel.get("prerelease"):
            continue
        en, _, it = (rel.get("body") or "").replace("\r\n", "\n").partition("\n---\n")
        out.append({"version": tag[1], "date": rel.get("published_at"), "en": _points(en), "it": _points(it) or _points(en), "file": _file(rel, tag[1])})
    return sorted(out, key=lambda r: order(r["version"]), reverse=True)


def way():
    """Come si aggiorna questa copia: con Git, con l'installer, o None se e' una cartella copiata."""
    if (HERE / ".git").exists():
        return "git" if shutil.which("git") else None
    return "installer" if HERE.name == "app" and (HERE.parent / "unins000.exe").is_file() else None


def _git(*args):
    p = subprocess.run([shutil.which("git"), *args], cwd=HERE, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300,
                       env={**os.environ, "GIT_TERMINAL_PROMPT": "0"}, creationflags=subprocess.CREATE_NO_WINDOW)
    return p.returncode, (p.stdout if p.returncode == 0 else p.stderr).strip()


def from_git(version):
    """Porta la cartella alla versione. Se ci sono modifiche tue si ferma prima di toccare un file."""
    def git(*args):
        code, said = _git(*args)
        if code:
            raise ValueError(f"Git non è riuscito: {said}")
        return said
    if changed := git("status", "--porcelain", "--untracked-files=no"):
        names = ", ".join(line.split(maxsplit=1)[1] for line in changed.splitlines()[:5])
        raise ValueError(f"hai modificato dei file del launcher e l'aggiornamento li cambierebbe: {names}")
    tag = f"refs/tags/v{version}"
    git("fetch", "--quiet", "--no-tags", SOURCE, f"{tag}:{tag}")
    if not git("branch", "--show-current"):  # copia presa da un tag
        git("checkout", "--quiet", "--detach", tag)
    elif _git("merge-base", "--is-ancestor", "HEAD", tag)[0]:
        raise ValueError("il ramo di questa cartella ha commit che la versione nuova non ha: aggiornalo tu con Git")
    else:
        git("merge", "--quiet", "--ff-only", tag)


def tidy(folder):
    """L'installer gia' usato. Subito dopo l'aggiornamento puo' essere ancora in uso: sparisce all'apertura seguente."""
    shutil.rmtree(folder, ignore_errors=True)


def download(job, rel, folder):
    """Il comando che installa la versione, dopo averne controllato l'impronta; None se annullato."""
    f = rel["file"]
    setup = Path(folder) / f["url"].rsplit("/", 1)[1]
    setup.parent.mkdir(parents=True, exist_ok=True)
    part = setup.with_name(setup.name + ".part")
    if not files.fetch(job, f["url"], f["size"], f["sha256"], part, f"la versione {rel['version']}"):
        return None
    os.replace(part, setup)
    return [str(setup), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", f"/DIR={HERE.parent}", "/riapri=1"]


def run(argv):
    """Chi parte qui chiude questo launcher: se ritorna, non ci e' riuscito."""
    return subprocess.Popen(argv, creationflags=subprocess.CREATE_NO_WINDOW).wait()
