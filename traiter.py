"""Traite l'Excel sans le tableau de bord et écrit data/resultat.xlsx.

Usage : python traiter.py chemin/vers/Rundetider.xlsx

Feuilles écrites :
  tours_pertinents : tours rapides avec relais / passage / tour_dans_passage
  seances          : une ligne par séance (indicateurs de performance)
  blocs            : une ligne par relais (R1...) ou série (S1...), durée, passages
  controle_programme : prévu (texte Olympiatoppen) vs détecté, si data/brut/jours existe
  qualite          : ce que le nettoyage a corrigé ou écarté
"""
import sys
from pathlib import Path

import pandas as pd

import analyse
from programme import controle, lire_jours, sans_relais_prevus


def main(chemin: str):
    df = analyse.charger(chemin)
    rapport = df.attrs.get("rapport", {})
    k = analyse.garder_tours_pertinents(df)
    jours = Path("data/brut/jours")
    prevus = None
    if any(jours.glob("*.json")):  # le programme prévu tranche : pas de relais prévu = séries
        prevus = lire_jours(str(jours))
        k = analyse.reetiqueter(k, sans_relais_prevus(k, prevus))
    Path("data").mkdir(exist_ok=True)
    qualite = {**rapport, "tours_pertinents": len(k), "tours_ecartes": k.attrs["tours_ecartes"]}
    qualite["athletes"] = ", ".join(qualite.get("athletes", []))
    qualite["dates_invalides"] = ", ".join(qualite.get("dates_invalides", []))
    with pd.ExcelWriter("data/resultat.xlsx") as w:
        k.to_excel(w, "tours_pertinents", index=False)
        analyse.seances(k, prevus).to_excel(w, "seances", index=False)
        b = analyse.blocs(k).merge(df.drop_duplicates("seance_id")[["seance_id", "seance"]],
                                   on="seance_id")
        b.to_excel(w, "blocs", index=False)
        if any(Path("data/brut/jours").glob("*.json")):  # programmes téléchargés par api.py jours
            c = controle(b, prevus)
            for col in ("durees_prevues_min", "durees_detectees_min"):
                if col in c:
                    c[col] = c[col].astype(str)
            c.to_excel(w, "controle_programme", index=False)
        pd.Series(qualite, name="valeur").to_frame().to_excel(w, "qualite")
    print("OK -> data/resultat.xlsx")
    for cle, v in qualite.items():
        print(f"  {cle}: {v}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
