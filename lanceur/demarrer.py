"""Lanceur du tableau de bord (double-clic, sans terminal).

Dossier installé :
    Short track/
        Short track.bat         Windows : double-clic -> python\\pythonw.exe demarrer.py
                                (Mac : app « Short track » sur le Bureau, créée par
                                lanceur/installer_mac.sh, qui lance python/bin/python3 demarrer.py)
        demarrer.py             ce fichier (recopié depuis app\\lanceur\\ après une mise à jour)
        mise_a_jour.json        {"depot": "proprietaire/nom", "branche": "main", "jeton": ""}
        python\\                 Python portable + paquets + Chromium (Playwright)
        app\\                    le code (remplacé à chaque mise à jour)
        data\\                   les données (jamais touchées par les mises à jour)
        journal.txt             ce qui s'est passé au dernier lancement

À chaque ouverture : on regarde sur GitHub si le code a changé, on le télécharge,
on réinstalle les paquets si requirements.txt a changé, puis on lance Streamlit
et on ouvre le navigateur. Sans Internet, on démarre avec la version déjà là.
Les textes visibles sont en anglais.
"""
import hashlib
import io
import json
import os
import shutil
import signal
import socket
import ssl
import subprocess
import sys
import threading
import time
import traceback
import urllib.request
import webbrowser
import zipfile
from pathlib import Path

RACINE = Path(__file__).resolve().parent
WINDOWS = sys.platform == "win32"
PYTHON = RACINE / "python" / ("python.exe" if WINDOWS else "bin/python3")
APP = RACINE / "app"
CONFIG = RACINE / "mise_a_jour.json"
JOURNAL = RACINE / "journal.txt"
ETAT_SERVEUR = RACINE / ".serveur.json"
INSTALLE = RACINE / "python" / ".requirements_installes"
SANS_FENETRE = subprocess.CREATE_NO_WINDOW if WINDOWS else 0
ENV = {**os.environ, "PLAYWRIGHT_BROWSERS_PATH": "0", "PYTHONIOENCODING": "utf-8",
       "STREAMLIT_BROWSER_GATHER_USAGE_STATS": "false"}


def log(*morceaux):
    with JOURNAL.open("a", encoding="utf-8") as f:
        f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + " ".join(map(str, morceaux)) + "\n")


# ---------- mise à jour depuis GitHub ----------

def lire_config() -> dict:
    if CONFIG.exists():
        return json.loads(CONFIG.read_text(encoding="utf-8"))
    return {}


def _contexte_ssl():
    """Certificats de certifi (installé avec requests) : le Python portable du Mac
    ne trouve pas toujours ceux du système."""
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()


def _get(url: str, jeton: str, timeout=15) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "shorttrack-launcher",
                                               "Accept": "application/vnd.github+json"})
    if jeton:
        req.add_header("Authorization", f"Bearer {jeton}")
    with urllib.request.urlopen(req, timeout=timeout, context=_contexte_ssl()) as rep:
        return rep.read()


def version_installee() -> str:
    f = APP / ".version"
    return f.read_text(encoding="utf-8").strip() if f.exists() else ""


def derniere_version() -> dict | None:
    """Dernier commit sur GitHub s'il diffère de la version installée, sinon None."""
    cfg = lire_config()
    depot, branche, jeton = cfg.get("depot"), cfg.get("branche", "main"), cfg.get("jeton", "")
    if not depot:
        return None
    info = json.loads(_get(f"https://api.github.com/repos/{depot}/commits/{branche}", jeton))
    if info["sha"] == version_installee():
        log("Déjà à jour", info["sha"][:7])
        return None
    return info


def mettre_a_jour_code(statut) -> bool:
    """True si une nouvelle version a été installée."""
    statut("Checking for updates...")
    info = derniere_version()
    if info is None:
        return False
    cfg = lire_config()
    depot, jeton, sha = cfg["depot"], cfg.get("jeton", ""), info["sha"]
    statut("Downloading the new version...")
    archive = _get(f"https://api.github.com/repos/{depot}/zipball/{sha}", jeton, timeout=120)
    installer_archive(archive, sha)
    log("Mis à jour vers", sha[:7], info.get("commit", {}).get("message", "").splitlines()[:1])
    return True


def installer_archive(archive: bytes, version: str):
    """Remplace app\\ par le contenu de l'archive GitHub (un dossier racine unique)."""
    nouveau, ancien = RACINE / "app_nouveau", RACINE / "app_ancien"
    for d in (nouveau, ancien):
        shutil.rmtree(d, ignore_errors=True)
    with zipfile.ZipFile(io.BytesIO(archive)) as z:
        z.extractall(nouveau)
    contenu = [d for d in nouveau.iterdir()]
    source = contenu[0] if len(contenu) == 1 and contenu[0].is_dir() else nouveau
    if not (source / "app.py").exists():
        shutil.rmtree(nouveau, ignore_errors=True)
        raise RuntimeError("the downloaded version has no app.py")
    (source / ".version").write_text(version, encoding="utf-8")
    if APP.exists():
        APP.rename(ancien)
    try:
        shutil.move(str(source), str(APP))
    except Exception:
        if ancien.exists() and not APP.exists():
            ancien.rename(APP)          # on remet l'ancienne version
        raise
    shutil.rmtree(nouveau, ignore_errors=True)
    shutil.rmtree(ancien, ignore_errors=True)


def empreinte(f: Path) -> str:
    return hashlib.sha256(f.read_bytes()).hexdigest() if f.exists() else ""


def installer_paquets(statut):
    """pip install -r app\\requirements.txt si ce fichier a changé depuis la dernière fois."""
    req = APP / "requirements.txt"
    if not req.exists() or empreinte(req) == (INSTALLE.read_text().strip() if INSTALLE.exists() else ""):
        return
    statut("Installing updates (this can take a few minutes)...")
    for args in ([str(PYTHON), "-m", "pip", "install", "--disable-pip-version-check",
                  "-r", str(req)],
                 [str(PYTHON), "-m", "playwright", "install", "chromium"]):
        res = subprocess.run(args, cwd=RACINE, env=ENV, capture_output=True, text=True,
                             creationflags=SANS_FENETRE)
        log(" ".join(args[2:5]), "->", res.returncode, (res.stdout + res.stderr)[-1500:])
        if res.returncode:
            raise RuntimeError("could not install the updates (see journal.txt)")
    INSTALLE.write_text(empreinte(req))


def mettre_a_jour_lanceur():
    """La nouvelle version de ce fichier servira au prochain lancement."""
    neuf = APP / "lanceur" / "demarrer.py"
    if neuf.exists() and empreinte(neuf) != empreinte(Path(__file__)):
        shutil.copy2(neuf, RACINE / "demarrer.py")
        log("Lanceur mis à jour")


# ---------- serveur Streamlit ----------

def repond(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://localhost:{port}/_stcore/health", timeout=2) as r:
            return r.status == 200
    except Exception:
        return False


def port_libre(debut=8501) -> int:
    for port in range(debut, debut + 50):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)):
                return port
    raise RuntimeError("no free port")


def serveur_deja_lance() -> int | None:
    if ETAT_SERVEUR.exists():
        try:
            port = json.loads(ETAT_SERVEUR.read_text())["port"]
            if repond(port):
                return port
        except Exception:
            pass
    return None


def arreter_serveur():
    """Arrête l'app déjà ouverte (pour la relancer avec la nouvelle version)."""
    try:
        pid = json.loads(ETAT_SERVEUR.read_text())["pid"]
        os.kill(pid, signal.SIGTERM)
    except Exception as e:
        log("Arrêt de l'ancienne app impossible :", repr(e))
    for _ in range(20):
        if serveur_deja_lance() is None:
            break
        time.sleep(0.5)
    ETAT_SERVEUR.unlink(missing_ok=True)


def lancer_serveur() -> tuple[subprocess.Popen, int]:
    port = port_libre()
    sortie = (RACINE / "journal_serveur.txt").open("w", encoding="utf-8")
    proc = subprocess.Popen(
        [str(PYTHON), "-m", "streamlit", "run", str(APP / "app.py"),
         "--server.port", str(port), "--server.headless", "true",
         "--server.address", "localhost", "--server.fileWatcherType", "none",
         "--client.toolbarMode", "minimal", "--browser.gatherUsageStats", "false"],
        cwd=RACINE, env=ENV, stdout=sortie, stderr=subprocess.STDOUT, creationflags=SANS_FENETRE)
    ETAT_SERVEUR.write_text(json.dumps({"port": port, "pid": proc.pid}))
    for _ in range(240):                 # jusqu'à 2 min (1er lancement lent)
        if repond(port):
            return proc, port
        if proc.poll() is not None:
            raise RuntimeError("the dashboard stopped at startup (see journal_serveur.txt)")
        time.sleep(0.5)
    raise RuntimeError("the dashboard did not start in time")


# ---------- raccourci sur le Bureau ----------

def creer_raccourci():
    """Raccourci « Short track » sur le Bureau (1er lancement, ou dossier déplacé)."""
    marque = RACINE / ".raccourci"
    if not WINDOWS or (marque.exists() and marque.read_text() == str(RACINE)):
        return
    pythonw = RACINE / "python" / "pythonw.exe"
    script = (
        "$b=[Environment]::GetFolderPath('Desktop');"
        "$s=(New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $b 'Short track.lnk'));"
        f"$s.TargetPath='{pythonw}';$s.Arguments='\"{RACINE / 'demarrer.py'}\"';"
        f"$s.WorkingDirectory='{RACINE}';$s.IconLocation='{pythonw},0';"
        "$s.Description='Short track performance dashboard';$s.Save()")
    res = subprocess.run(["powershell", "-NoProfile", "-Command", script],
                         capture_output=True, text=True, creationflags=SANS_FENETRE)
    log("Raccourci Bureau ->", res.returncode, res.stderr[-300:])
    if res.returncode == 0:
        marque.write_text(str(RACINE))


# ---------- fenêtre ----------

def main():
    port = serveur_deja_lance()
    if port:
        # Déjà ouverte (onglet fermé sans « Quit app ») : s'il y a une nouvelle version,
        # on l'arrête pour la relancer à jour ; sinon on remontre juste la page.
        try:
            nouvelle = derniere_version() is not None
        except Exception as e:
            log("Mise à jour impossible :", repr(e))
            nouvelle = False
        if not nouvelle:
            webbrowser.open(f"http://localhost:{port}")
            return
        log("Nouvelle version : arrêt de l'app ouverte")
        arreter_serveur()

    import tkinter as tk
    if JOURNAL.exists() and JOURNAL.stat().st_size > 200_000:   # on garde la fin seulement
        JOURNAL.write_text(JOURNAL.read_text(encoding="utf-8")[-50_000:], encoding="utf-8")
    log("----- Lancement -----")
    fen = tk.Tk()
    fen.title("Short track")
    fen.geometry("420x170")
    fen.resizable(False, False)
    texte = tk.StringVar(value="Starting...")
    tk.Label(fen, text="Short track: performance tracking", font=("Segoe UI", 12, "bold")).pack(pady=(16, 4))
    tk.Label(fen, textvariable=texte, font=("Segoe UI", 10), wraplength=390).pack(pady=4)
    boutons = tk.Frame(fen)
    boutons.pack(pady=10)
    ouvrir = tk.Button(boutons, text="Open dashboard", width=16, state="disabled")
    ouvrir.pack(side="left", padx=6)
    tk.Button(boutons, text="Quit", width=10, command=lambda: quitter()).pack(side="left", padx=6)
    etat = {"proc": None, "port": None}

    def statut(t):
        fen.after(0, texte.set, t)

    def quitter():
        if etat["proc"] and etat["proc"].poll() is None:
            etat["proc"].terminate()
        ETAT_SERVEUR.unlink(missing_ok=True)
        fen.destroy()

    def surveiller():
        """App arrêtée depuis le tableau de bord (bouton Quit app) : on ferme aussi la fenêtre."""
        if etat["proc"] and etat["proc"].poll() is not None:
            ETAT_SERVEUR.unlink(missing_ok=True)
            fen.destroy()
        else:
            fen.after(2000, surveiller)

    def travail():
        try:
            try:
                mettre_a_jour_code(statut)
            except Exception as e:     # pas d'Internet, GitHub indisponible... on continue
                log("Mise à jour impossible :", repr(e))
            installer_paquets(statut)
            mettre_a_jour_lanceur()
            try:
                creer_raccourci()
            except Exception as e:
                log("Raccourci impossible :", repr(e))
            statut("Opening the dashboard...")
            etat["proc"], etat["port"] = lancer_serveur()
            url = f"http://localhost:{etat['port']}"
            webbrowser.open(url)
            version = version_installee()[:7]
            statut("The dashboard is open in your web browser.\n"
                   "Keep this window open while you use it; click Quit when you are done."
                   + (f"\n(version {version})" if version else ""))
            fen.after(0, lambda: ouvrir.configure(state="normal",
                                                  command=lambda: webbrowser.open(url)))
            fen.after(2000, surveiller)
        except Exception as e:
            log(traceback.format_exc())
            statut(f"Problem: {e}.\nPlease send the file journal.txt from the Short track folder.")

    fen.protocol("WM_DELETE_WINDOW", quitter)
    fen.lift()                            # Mac : la fenêtre passe devant
    fen.attributes("-topmost", True)
    fen.after(500, lambda: fen.attributes("-topmost", False))
    threading.Thread(target=travail, daemon=True).start()
    fen.mainloop()


if __name__ == "__main__":
    main()
