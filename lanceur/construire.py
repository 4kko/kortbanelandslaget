"""Construit le dossier à donner au maître de stage : dist/Short track (+ .zip).

    python lanceur/construire.py --depot proprietaire/nom [--jeton XXX] [--avec-donnees] [--zip]

* Python portable (python-build-standalone, même version mineure que celui qui lance ce script),
  paquets de requirements.txt et Chromium pour Playwright, le tout DANS le dossier.
* app\\ = les fichiers suivis par git (le même contenu que GitHub).
* --avec-donnees : copie data\\ (sauf la session Olympiatoppen, personnelle).
* --depot / --jeton : où le lanceur cherche les mises à jour (jeton seulement si dépôt privé ;
  jeton « fine-grained », lecture seule du contenu de ce seul dépôt).
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import urllib.request
from pathlib import Path

PROJET = Path(__file__).resolve().parent.parent
CACHE = PROJET / "build"
JAMAIS_COPIES = {"olympiatoppen_session.json", "olympiatoppen_session.tmp"}


def telecharger_python() -> Path:
    """Archive « install_only » de python-build-standalone pour Windows x64 (gardée en cache)."""
    CACHE.mkdir(exist_ok=True)
    v = f"{sys.version_info.major}\\.{sys.version_info.minor}"
    motif = re.compile(rf"cpython-{v}\.\d+\+\d+-x86_64-pc-windows-msvc-install_only\.tar\.gz$")
    deja = sorted(f for f in CACHE.glob("cpython-*.tar.gz") if motif.search(f.name))
    if deja:
        return deja[-1]
    req = urllib.request.Request(
        "https://api.github.com/repos/astral-sh/python-build-standalone/releases/latest",
        headers={"User-Agent": "shorttrack-build"})
    publication = json.load(urllib.request.urlopen(req, timeout=30))
    fichier = next(a for a in publication["assets"] if motif.search(a["name"]))
    cible = CACHE / fichier["name"]
    print("Téléchargement", fichier["name"], f"({fichier['size'] / 1e6:.0f} Mo)")
    urllib.request.urlretrieve(fichier["browser_download_url"], cible)
    return cible


def lancer(*args, **kw):
    print(">", " ".join(map(str, args)))
    subprocess.run(list(map(str, args)), check=True, **kw)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--depot", default="", help="proprietaire/nom du dépôt GitHub")
    ap.add_argument("--branche", default="main")
    ap.add_argument("--jeton", default="", help="jeton GitHub en lecture seule (dépôt privé)")
    ap.add_argument("--avec-donnees", action="store_true")
    ap.add_argument("--zip", action="store_true")
    ap.add_argument("--sortie", default=str(PROJET / "dist" / "Short track"))
    a = ap.parse_args()

    dest = Path(a.sortie)
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)

    # 1. Python portable + paquets + Chromium
    with tarfile.open(telecharger_python()) as t:
        t.extractall(dest, filter="data")          # crée dest/python/
    python = dest / "python" / "python.exe"
    env = {**os.environ, "PLAYWRIGHT_BROWSERS_PATH": "0"}
    lancer(python, "-m", "pip", "install", "--disable-pip-version-check", "--no-warn-script-location",
           "-r", PROJET / "requirements.txt")
    lancer(python, "-m", "playwright", "install", "chromium", env=env)

    # 2. Code (fichiers suivis par git, dans leur état actuel)
    fichiers = subprocess.run(["git", "ls-files"], cwd=PROJET, check=True, capture_output=True,
                              text=True).stdout.split()
    for f in fichiers:
        (dest / "app" / f).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(PROJET / f, dest / "app" / f)
    sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=PROJET, capture_output=True,
                         text=True).stdout.strip()
    (dest / "app" / ".version").write_text(sha, encoding="utf-8")
    import hashlib
    (dest / "python" / ".requirements_installes").write_text(
        hashlib.sha256((dest / "app" / "requirements.txt").read_bytes()).hexdigest())

    # 3. Lanceur
    shutil.copy2(PROJET / "lanceur" / "demarrer.py", dest / "demarrer.py")
    (dest / "Short track.bat").write_text(
        '@start "" "%~dp0python\\pythonw.exe" "%~dp0demarrer.py"\r\n', encoding="ascii")
    (dest / "mise_a_jour.json").write_text(json.dumps(
        {"depot": a.depot, "branche": a.branche, "jeton": a.jeton}, indent=2), encoding="utf-8")
    shutil.copy2(PROJET / "lanceur" / "LISEZ-MOI.txt", dest / "READ ME.txt")

    # 4. Données
    (dest / "data").mkdir(exist_ok=True)
    if a.avec_donnees and (PROJET / "data").exists():
        shutil.copytree(PROJET / "data", dest / "data", dirs_exist_ok=True,
                        ignore=lambda _d, noms: [n for n in noms if n in JAMAIS_COPIES])

    if a.zip:
        print("Compression...")
        print(shutil.make_archive(str(dest), "zip", dest.parent, dest.name))
    print("Prêt :", dest)


if __name__ == "__main__":
    main()
