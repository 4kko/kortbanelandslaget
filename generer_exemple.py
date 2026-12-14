"""Génère un Excel fictif pour tester : python generer_exemple.py

Format relais : 1 ou 2 tours rapides (~10 s) puis un tour de pause (30-40 s).
"""
import numpy as np
import pandas as pd

from config import COLONNES as C, FICHIER_EXCEL

rng = np.random.default_rng(1)
lignes = []
for athlete, base in [("Athlète 1", 9.6), ("Athlète 2", 9.9), ("Athlète 3", 10.2)]:
    for k, date in enumerate(pd.date_range("2026-09-01", periods=8, freq="7D")):
        progres = -0.04 * k
        tour = 0
        for duree in (8, 8, 8, 6):                       # 4 relais : 8-8-8-6 min
            for _ in range(int(rng.integers(7, 11))):    # 7 à 10 passages
                for _ in range(int(rng.integers(1, 3))):  # 1 ou 2 tours rapides
                    tour += 1
                    lignes.append({C["athlete"]: athlete, C["date"]: date, C["lieu"]: "Hamar",
                                   C["tour"]: tour,
                                   C["temps"]: round(base + progres + rng.normal(0, 0.15), 2)})
                tour += 1                                 # attente 25 s à 1 min
                lignes.append({C["athlete"]: athlete, C["date"]: date, C["lieu"]: "Hamar",
                               C["tour"]: tour, C["temps"]: round(rng.uniform(25, 60), 2)})
            tour += 1                                     # pause entre relais (~3 min)
            lignes.append({C["athlete"]: athlete, C["date"]: date, C["lieu"]: "Hamar",
                           C["tour"]: tour, C["temps"]: round(rng.uniform(150, 200), 2)})
pd.DataFrame(lignes).to_excel(FICHIER_EXCEL, index=False)
print(f"{len(lignes)} lignes écrites dans {FICHIER_EXCEL}")
