"""Aplatit les JSON de séances téléchargés par api.py en un tableau Excel.

Usage :  python lire_json.py [dossier]      (défaut : data/brut)
Sortie :  seances.xlsx dans le dossier parent (data/seances.xlsx)
"""
import json
import re
import sys
from pathlib import Path

import pandas as pd

TYPES = {
    "skoyterkortbane.png": "short track (glace)",
    "skoyterimitasjon.png": "imitation",
    "sykkellandevei.png": "vélo",
    "lopskigang.png": "course",
    "hypertrofi.png": "musculation",
    "maksstyrke.png": "musculation",
    "eksplosivstyrke.png": "musculation",
}

IMBRIQUE = re.compile(r"(\d+)\s*x\s*\(\s*(\d+)\s*x\s*(\d+)\s*\)", re.I)  # 3x(10x2)
SIMPLE = re.compile(r"(\d+)\s*x\s*(\d+)", re.I)                          # 4x10, 5x2r


def motif_du_nom(nom: str) -> dict:
    """Extrait le motif chiffré du nom : '4x10 relay' -> n=4, valeur=10.

    L'unité (minutes ? tours ?) n'est pas dans le nom : à confirmer avec le texte
    détaillé de la séance.
    """
    m = IMBRIQUE.search(nom)
    if m:
        return {"n_series": int(m[1]), "valeur": int(m[2]), "valeur2": int(m[3])}
    m = SIMPLE.search(nom)
    if m:
        return {"n_series": int(m[1]), "valeur": int(m[2]), "valeur2": None}
    return {"n_series": None, "valeur": None, "valeur2": None}


def lire_fichier(chemin: Path) -> list[dict]:
    data = json.loads(chemin.read_text(encoding="utf-8"))
    lignes = []
    for jour, liste in data.items():
        for s in liste:
            if s["isSkipped"]:
                statut = "sauté"
            elif s["isDone"]:
                statut = "fait"
            else:
                statut = "prévu"
            lignes.append({
                "date": pd.to_datetime(jour),
                "ordre": s["order"],
                "id_seance": s["id"],
                "nom": s["name"],
                "type": TYPES.get(s["activityIcon"], s["activityIcon"]),
                "statut": statut,
                "duree_prevue_min": s["plannedDuration"],
                "duree_realisee_min": s["duration"],
                "zone_prevue": s["plannedMaxIZone"],
                "zone_realisee": s["maxIZone"],
                "realisation_pct": s["completionPercent"],
                **motif_du_nom(s["name"]),
            })
    return lignes


def lire_dossier(dossier: str = "data/brut") -> pd.DataFrame:
    fichiers = sorted(Path(dossier).glob("*_seances.json"))
    if not fichiers:
        raise SystemExit(f"Aucun *_seances.json dans {dossier}. Lancez d'abord api.py.")
    lignes = [l for f in fichiers for l in lire_fichier(f)]
    df = pd.DataFrame(lignes)
    # Les semaines à cheval sur deux mois apparaissent deux fois : on garde la
    # version du fichier le plus récent.
    df = df.drop_duplicates("id_seance", keep="last")
    return df.sort_values(["date", "ordre"]).reset_index(drop=True)


if __name__ == "__main__":
    dossier = sys.argv[1] if len(sys.argv) > 1 else "data/brut"
    df = lire_dossier(dossier)
    sortie = Path(dossier).parent / "seances.xlsx"
    df.to_excel(sortie, index=False)
    print(f"{len(df)} séances, dont {(df.statut == 'fait').sum()} faites -> {sortie}")
    print(df[df.statut == "fait"][["date", "nom", "duree_prevue_min", "duree_realisee_min"]]
          .to_string(index=False))
