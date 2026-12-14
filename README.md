# Suivi des performances short track

**Installation chez le maître de stage (Mac, sans terminal) : voir `INSTALLATION_MAC.md`.**

1. `pip install -r requirements.txt` puis `playwright install chromium`
2. Adaptez les noms de colonnes dans `config.py`
3. Test avec des données fictives : `python generer_exemple.py`
4. Tableau de bord : `streamlit run app.py`

- `collecte.py` : récupère le texte de la page Olympiatoppen et en extrait les séries (ex. « 6 x 5 » = 6 séries de 5 tours)
- `analyse.py` : lit l'Excel, rattache chaque tour à sa série, calcule temps moyen, meilleur tour, régularité, fatigue, taux de réalisation
- `app.py` : graphes d'évolution par athlète et détail tour par tour d'une séance

## Traiter votre export « Rundetider »
`python traiter.py chemin/Rundetider.xlsx` écrit `data/resultat.xlsx` (tours pertinents avec relais/passage, séances, contrôle, qualité).

## Comparer au programme prévu
`python api.py jours <id_athlete> 2026-08-01 2026-10-31` télécharge le texte de chaque séance (data/brut/jours/).
Ensuite `python traiter.py Rundetider.xlsx` ajoute la feuille `controle_programme` (relais prévus vs détectés).


## Explorateur de la saison (explorateur.html)

    python explorateur.py chemin/Rundetider.xlsx --jours data/brut/jours --sortie explorateur.html

Puis double-clic sur explorateur.html (aucun serveur, aucun accès Internet).
- Choix de l'athlète et de la saison ; courbes par semaine : nombre de tours et tour le plus rapide
  (superposées, ou deux graphiques alignés).
- Clic sur un point de séance (bande sous la courbe) ou sur la courbe : détail de la séance
  (R1 p1..., S1..., tours écartés, programme prévu, tableau des blocs). Flèches pour naviguer de séance en séance.
- Sans --jours (ou dossier absent) : la page marche, mais sans programme prévu.
