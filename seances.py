"""Transforme les JSON téléchargés (data/brut/*_seances.json) en tableau de séances.

Usage : python seances.py        -> écrit data/seances.xlsx

Chaque fichier mensuel contient aussi les jours des semaines voisines
(ex. 2026-08 va du 27/07 au 06/09) : on supprime les doublons via l'id.
"""
import json
import re
from pathlib import Path

import pandas as pd

DOSSIER = Path("data/brut")


def lire_fichiers(dossier: Path = DOSSIER) -> pd.DataFrame:
    lignes = []
    for f in sorted(dossier.glob("*_seances.json")):
        for jour, seances in json.loads(f.read_text(encoding="utf-8")).items():
            for s in seances:
                lignes.append({
                    "date": jour,
                    "id": s["id"],
                    "nom": s["name"],
                    "planifiee": s["isPlanned"],
                    "realisee": s["isDone"],
                    "annulee": s["isSkipped"],
                    "duree_prevue_min": s["plannedDuration"],
                    "duree_reelle_min": s["duration"],
                    "taux_realisation_pct": s["completionPercent"],
                    "zone_prevue": s["plannedMaxIZone"],
                    "zone_reelle": s["maxIZone"],
                    "type": s["activityIcon"].replace(".png", ""),
                })
    df = pd.DataFrame(lignes).drop_duplicates("id")
    df["date"] = pd.to_datetime(df["date"])
    # Règle : les séances planifiées comptent comme réalisées ; seules les
    # séances annulées ("skipped") sont retirées.
    df = df[~df["annulee"]].copy()
    df["duree_retenue_min"] = df["duree_reelle_min"].fillna(df["duree_prevue_min"])
    df = df.drop(columns=["planifiee", "realisee", "annulee"])
    df["sur_glace"] = df["type"].eq("skoyterkortbane")
    structure = df["nom"].apply(structure_du_nom).apply(pd.Series)
    df = pd.concat([df, structure], axis=1)
    return df.sort_values(["date", "nom"]).reset_index(drop=True)


def structure_du_nom(nom: str) -> dict:
    """Décode ce que le NOM de la séance dit du programme.

    '5x2r', '4x15r'    -> 5 séries de 2 tours ; 4 séries de 15 tours
    '3x(10x2) stafett' -> 3 blocs de (10 séries x 2 tours) = 60 tours (hypothèse)
    '4x10 relay'       -> 4 relais de 10 minutes
    Le détail fiable (ex. '8-8-8-6 min') est dans le texte de la séance.
    """
    vide = {"structure": None, "nb_series": None, "tours_par_serie": None,
            "tours_prevus": None, "relais_min": None}
    m = re.search(r"(\d+)\s*x\s*\(\s*(\d+)\s*x\s*(\d+)\s*\)", nom, re.I)
    if m:
        blocs, series, tours = map(int, m.groups())
        return {**vide, "structure": f"{blocs} x ({series} x {tours} tours)",
                "nb_series": blocs * series, "tours_par_serie": tours,
                "tours_prevus": blocs * series * tours}
    m = re.search(r"(\d+)\s*x\s*(\d+)\s*r\b", nom, re.I)
    if m:
        series, tours = map(int, m.groups())
        return {**vide, "structure": f"{series} x {tours} tours", "nb_series": series,
                "tours_par_serie": tours, "tours_prevus": series * tours}
    # "stafett" = relais norvégien (1-2 tours rapides + pause)
    m = re.search(r"(\d+)\s*x\s*(\d+)\s*(?:relay|stafett)", nom, re.I)
    if m:
        n, minutes = map(int, m.groups())
        return {**vide, "structure": f"{n} relais de {minutes} min", "nb_series": n,
                "relais_min": minutes}
    return vide


if __name__ == "__main__":
    df = lire_fichiers()
    Path("data").mkdir(exist_ok=True)
    df.to_excel("data/seances.xlsx", index=False)
    print(f"{len(df)} séances retenues (annulées exclues), "
          f"du {df.date.min():%d/%m/%Y} au {df.date.max():%d/%m/%Y}")
    print(df[df.structure.notna()][["date", "nom", "structure", "tours_prevus"]].to_string(index=False))
