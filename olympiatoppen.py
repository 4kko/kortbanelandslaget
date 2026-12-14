"""Journal Olympiatoppen depuis l'app, sans terminal.

* se_connecter() : ouvre un vrai navigateur sur dagbok.olympiatoppen.no ; l'utilisateur
  s'y connecte lui-même (identifiants saisis dans la page, jamais dans le code) puis ferme
  la fenêtre. La session est enregistrée dans data/olympiatoppen_session.json.
* athlètes suivis : data/olympiatoppen.json  [{"nom": "Fredrik", "id": "<uuid>"}, ...]
  (l'id est celui de l'adresse https://dagbok.olympiatoppen.no/trening/<id>).
* mettre_a_jour() : télécharge le détail de chaque jour dans data/brut/jours_<nom>/,
  comme `python api.py jours ...`, en reprenant là où on s'était arrêté.
"""
import json
import re
import time
import unicodedata
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

BASE = "https://dagbok.olympiatoppen.no"
FICHIER_ATHLETES = Path("data/olympiatoppen.json")
FICHIER_SESSION = Path("data/olympiatoppen_session.json")
DOSSIER_JOURS = Path("data/brut")
DEBUT_DEFAUT = "2024-01-01"     # athlète jamais téléchargé
JOURS_RAFRAICHIS = 21           # les 3 dernières semaines sont re-téléchargées (RPE saisi après coup)
JOURS_A_VENIR = 14              # programme prévu des 2 semaines à venir
DUREE_MAX_CONNEXION_S = 15 * 60
PAUSE_S = 0.15                  # on ménage le site

UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)


class SessionExpiree(Exception):
    """La session Olympiatoppen n'est plus valide : il faut se reconnecter."""


# ---------- athlètes suivis ----------

def _slug(nom: str) -> str:
    s = unicodedata.normalize("NFKD", nom).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "_", s).strip("_") or "athlete"


def dossier(athlete: dict) -> Path:
    return Path(athlete.get("dossier") or DOSSIER_JOURS / f"jours_{_slug(athlete['nom'])}")


def lire_athletes() -> list[dict]:
    if FICHIER_ATHLETES.exists():
        return json.loads(FICHIER_ATHLETES.read_text(encoding="utf-8"))
    return _initialiser()


def ecrire_athletes(athletes: list[dict]):
    FICHIER_ATHLETES.parent.mkdir(parents=True, exist_ok=True)
    FICHIER_ATHLETES.write_text(json.dumps(athletes, ensure_ascii=False, indent=2), encoding="utf-8")


def _initialiser() -> list[dict]:
    """1re fois : on retrouve les athlètes des journaux déjà téléchargés (userId des fichiers)."""
    athletes, vus = [], set()
    for d in sorted(DOSSIER_JOURS.glob("jours_*")):
        for f in sorted(d.glob("*.json"), reverse=True)[:60]:
            m = re.search(r'"userId":\s*"([^"]+)"', f.read_text(encoding="utf-8"))
            if m:
                if m.group(1) not in vus:
                    vus.add(m.group(1))
                    athletes.append({"nom": d.name.removeprefix("jours_").replace("_", " ").title(),
                                     "id": m.group(1), "dossier": d.as_posix()})
                break
    if athletes:
        ecrire_athletes(athletes)
    return athletes


def ajouter_athlete(nom: str, adresse: str) -> bool:
    """nom + adresse de sa page de journal (ou son id). False si déjà enregistré."""
    nom = nom.strip()
    m = UUID.search(adresse or "")
    if not nom or not m:
        raise ValueError("Give a name and the address of the athlete's training log page "
                         "(https://dagbok.olympiatoppen.no/trening/...).")
    ident = m.group(0).lower()
    athletes = lire_athletes()
    if any(a["id"] == ident for a in athletes):
        return False
    athletes.append({"nom": nom, "id": ident})
    ecrire_athletes(athletes)
    return True


def supprimer_athlete(ident: str):
    """Ne supprime que l'inscription : les journaux déjà téléchargés restent."""
    ecrire_athletes([a for a in lire_athletes() if a["id"] != ident])


def url_journal(athlete: dict) -> str:
    return f"{BASE}/trening/{athlete['id']}"


# ---------- connexion ----------

def session_enregistree() -> bool:
    return FICHIER_SESSION.exists()


def se_connecter() -> bool:
    """Ouvre un navigateur visible ; l'utilisateur se connecte puis ferme la fenêtre.
    La session est enregistrée chaque seconde tant que la fenêtre est ouverte."""
    from playwright.sync_api import Error as ErreurPW, TimeoutError as DelaiPW, sync_playwright

    FICHIER_SESSION.parent.mkdir(parents=True, exist_ok=True)
    temporaire = FICHIER_SESSION.with_suffix(".tmp")
    temporaire.unlink(missing_ok=True)
    with sync_playwright() as p:
        navigateur = p.chromium.launch(headless=False)
        contexte = navigateur.new_context(no_viewport=True)
        page = contexte.new_page()
        page.goto(BASE)
        debut = time.monotonic()
        while time.monotonic() - debut < DUREE_MAX_CONNEXION_S:
            try:
                contexte.storage_state(path=str(temporaire))
                page.wait_for_event("close", timeout=1000)
                break                         # fenêtre fermée
            except DelaiPW:
                continue                      # toujours ouverte : on réenregistre
            except ErreurPW:
                break                         # navigateur fermé entre-temps
        try:
            navigateur.close()
        except ErreurPW:
            pass
    if temporaire.exists() and temporaire.stat().st_size > 50:
        temporaire.replace(FICHIER_SESSION)
        return True
    return False


# ---------- téléchargement ----------

def _premier_jour(d: Path) -> pd.Timestamp:
    fichiers = sorted(d.glob("*.json"))
    if not fichiers:
        return pd.Timestamp(DEBUT_DEFAUT)
    dernier = pd.Timestamp(fichiers[-1].stem)
    return min(dernier, pd.Timestamp(date.today())) - pd.Timedelta(days=JOURS_RAFRAICHIS)


def mettre_a_jour(athletes: list[dict] | None = None, log=print, progression=None) -> dict:
    """Télécharge les jours manquants (et rafraîchit les dernières semaines) de chaque athlète.
    Lève SessionExpiree si le site refuse la session."""
    from playwright.sync_api import sync_playwright

    if not session_enregistree():
        raise SessionExpiree("Not logged in to Olympiatoppen.")
    athletes = lire_athletes() if athletes is None else athletes
    fin = pd.Timestamp(date.today() + timedelta(days=JOURS_A_VENIR))
    plans = [(a, pd.date_range(_premier_jour(dossier(a)), fin)) for a in athletes]
    total = sum(len(j) for _, j in plans) or 1
    fait, ecrits = 0, 0
    with sync_playwright() as p:
        navigateur = p.chromium.launch()
        try:
            contexte = navigateur.new_context(storage_state=str(FICHIER_SESSION))
            for athlete, jours in plans:
                sortie = dossier(athlete)
                sortie.mkdir(parents=True, exist_ok=True)
                page = contexte.new_page()
                en_tetes = {}
                # jeton éventuel (Authorization) capté sur les appels de la page elle-même
                page.on("request", lambda r: en_tetes.update(
                    {k: v for k, v in r.headers.items() if k.lower() == "authorization"})
                    if "/api/" in r.url else None)
                page.goto(url_journal(athlete), wait_until="networkidle")
                log(f"{athlete['nom']}: {jours[0]:%d/%m/%Y} → {jours[-1]:%d/%m/%Y}")
                for jour in jours:
                    url = f"{BASE}/api/WorkoutSessions/{athlete['id']}?date={jour:%Y-%m-%d}"
                    rep = contexte.request.get(url, headers=en_tetes)
                    time.sleep(PAUSE_S)
                    if rep.status in (401, 403):
                        raise SessionExpiree("Olympiatoppen session expired.")
                    if rep.ok:
                        (sortie / f"{jour:%Y-%m-%d}.json").write_text(
                            json.dumps(rep.json(), ensure_ascii=False, indent=2), encoding="utf-8")
                        ecrits += 1
                    else:
                        log(f"{jour:%d/%m/%Y}: HTTP {rep.status}")
                    fait += 1
                    if progression:
                        progression(fait / total, f"{athlete['nom']} · {jour:%d/%m/%Y}")
                page.close()
        finally:
            navigateur.close()
    return {"athletes": len(athletes), "jours": ecrits}
