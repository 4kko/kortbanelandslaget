"""Télécharge les séances mois par mois depuis l'API du journal Olympiatoppen.

Usage :  python api.py mois <id_athlete> <annee_debut-mois> <annee_fin-mois>
Exemple : python api.py mois <id_athlete> 2026-8 2026-10

Prérequis : avoir lancé connexion.py (crée session.json).
Les réponses brutes sont enregistrées dans data/brut/ pour inspection.
NON TESTÉ sur le vrai site : si une requête échoue (401/403), le message
affiché indique si l'authentification passe par les cookies ou par un jeton.
"""
import json
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "https://dagbok.olympiatoppen.no"


def mois_entre(debut: str, fin: str):
    a, m = map(int, debut.split("-"))
    a2, m2 = map(int, fin.split("-"))
    while (a, m) <= (a2, m2):
        yield a, m
        a, m = (a + 1, 1) if m == 12 else (a, m + 1)


def telecharger(athlete_id: str, debut: str, fin: str, session: str = "session.json"):
    sortie = Path("data/brut")
    sortie.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        navigateur = p.chromium.launch()
        contexte = navigateur.new_context(storage_state=session)
        page = contexte.new_page()

        # Si le site utilise un jeton (Authorization), on le récupère au passage
        # sur les appels que la page fait elle-même. Il n'est jamais affiché.
        en_tetes = {}
        page.on("request", lambda r: en_tetes.update(
            {k: v for k, v in r.headers.items() if k.lower() == "authorization"})
            if "/api/" in r.url else None)
        page.goto(f"{BASE}/trening/{athlete_id}", wait_until="networkidle")

        for annee, mois in mois_entre(debut, fin):
            for nom, url in {
                "seances": f"{BASE}/api/WorkoutSessions/{athlete_id}/{annee}/{mois}",
                "resume": f"{BASE}/api/TrainingSummary/Month/{athlete_id}/{annee}-{mois}",
            }.items():
                rep = contexte.request.get(url, headers=en_tetes)
                if not rep.ok:
                    print(f"{nom} {annee}-{mois} : HTTP {rep.status} "
                          "(session expirée ? relancez connexion.py)")
                    continue
                fichier = sortie / f"{annee}-{mois:02d}_{nom}.json"
                fichier.write_text(json.dumps(rep.json(), ensure_ascii=False, indent=2),
                                   encoding="utf-8")
                print("OK", fichier)
        navigateur.close()


def telecharger_jours(athlete_id: str, debut: str, fin: str, dossier: str = "data/brut/jours",
                      session: str = "session.json"):
    """Détail de chaque jour (texte du programme) : GET /api/WorkoutSessions/<id>?date=AAAA-MM-JJ
    Enregistre <dossier>/<date>.json ; les jours déjà présents sont ignorés (reprise possible).
    Un dossier par athlète (ex. data/brut/jours_fredrik) pour ne pas mélanger les journaux."""
    import pandas as pd
    sortie = Path(dossier)
    sortie.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        navigateur = p.chromium.launch()
        contexte = navigateur.new_context(storage_state=session)
        page = contexte.new_page()
        en_tetes = {}
        page.on("request", lambda r: en_tetes.update(
            {k: v for k, v in r.headers.items() if k.lower() == "authorization"})
            if "/api/" in r.url else None)
        page.goto(f"{BASE}/trening/{athlete_id}", wait_until="networkidle")
        for jour in pd.date_range(debut, fin):
            fichier = sortie / f"{jour:%Y-%m-%d}.json"
            if fichier.exists():  # déjà téléchargé : on reprend là où on s'était arrêté
                continue
            url = f"{BASE}/api/WorkoutSessions/{athlete_id}?date={jour:%Y-%m-%d}"
            rep = contexte.request.get(url, headers=en_tetes)
            time.sleep(0.15)  # on ménage le site
            if not rep.ok:
                print(f"{jour:%Y-%m-%d} : HTTP {rep.status} (session expirée ? relancez connexion.py)")
                continue
            fichier.write_text(json.dumps(rep.json(), ensure_ascii=False, indent=2), encoding="utf-8")
            if jour.day == 1:
                print("OK jusqu'à", f"{jour:%Y-%m-%d}")
        navigateur.close()
        print("Terminé. Fichiers dans", sortie)


if __name__ == "__main__":
    aide = ("Usage :\n  python api.py mois  <id_athlete> <AAAA-M_debut> <AAAA-M_fin>\n"
            "  python api.py jours <id_athlete> <AAAA-MM-JJ_debut> <AAAA-MM-JJ_fin> [dossier]")
    if len(sys.argv) == 5 and sys.argv[1] == "mois":
        telecharger(*sys.argv[2:])
    elif len(sys.argv) in (5, 6) and sys.argv[1] == "jours":
        telecharger_jours(*sys.argv[2:])
    else:
        sys.exit(aide)
