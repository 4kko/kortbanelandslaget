"""Configuration : adaptez ici les noms de colonnes de VOTRE fichier Excel."""

# Excel des tours : déposé avec le bouton d'import de l'app (gardé d'une ouverture à l'autre)
FICHIER_EXCEL = "data/training.xlsx"

# nom logique (utilisé dans le code)  ->  nom réel de la colonne dans l'Excel
COLONNES = {
    "athlete": "Athlète",           # nom ou numéro
    "date": "Date",
    "lieu": "Lieu",                 # lieu de la prise de données
    "tour": "N° tour séance",       # numéro du tour dans la séance
    "temps": "Temps au tour (s)",   # temps au tour en secondes
}

# Relais à la norvégienne (équipe de 4) : un relais dure plusieurs minutes (ex. 8-8-8-6).
# L'athlète fait un "passage" = 1 ou 2 tours rapides, puis attend 25 s à 1 min
# que les 3 autres passent : 7 à 10 passages par relais.
# Seuls les tours rapides dans cette fenêtre sont pertinents.
TEMPS_MIN_PERTINENT = 8.0
TEMPS_MAX_PERTINENT = 12.5
# Si l'attente entre deux passages dépasse ce seuil (secondes), c'est une pause
# entre deux relais. À ajuster selon la récupération réelle entre vos relais.
SEUIL_ENTRE_RELAIS_S = 150.0
# Une attente plus courte que ça n'en est pas une : un tour parasite au milieu
# d'un passage (la puce de cheville repasse devant la balise fixe).
ATTENTE_MIN_ENTRE_PASSAGES_S = 20.0
# Au-delà de ce nombre de bons tours d'affilée, ce n'est plus un passage de relais
# mais une série de tours.
TOURS_MAX_PAR_PASSAGE_RELAIS = 4
# Un relais compte au moins 3 passages ; sinon ce sont des séries (S1, S2...).
MIN_PASSAGES_RELAIS = 3
# Dans un relais, deux tours consécutifs ne peuvent pas différer de plus que ça
# (secondes) : le tour aberrant (le plus lent des deux) est écarté.
ECART_MAX_TOURS_RELAIS_S = 1.0

# --- Fatigue stat = note de performance /10 par séance ---
# On compare la séance aux séances SIMILAIRES des 3 mois précédents (même titre dans le
# journal Olympiatoppen quand il est connu, nombre de tours et de séries proches) :
# 5/10 = performance équivalente, 10/10 = progression folle, 1/10 = catastrophe.
PART_TOURS_LENTS_EXCLUS = 0.10     # on retire les 10 % de tours les plus lents (lancement...)
FENETRE_SIMILAIRES_J = 90          # séances de référence : les 90 jours précédents
# nb de tours par série similaire : même groupe (médiane des tours par série de la séance)
GROUPES_TOURS_PAR_SERIE = [(1, 3), (4, 5), (6, 9), (10, None)]   # None = pas de maximum
TOLERANCE_SERIES = 2               # nb de séries similaire : ±2
POINTS_PAR_POURCENT = 1.5          # +1 % plus rapide que la référence = +1,5 point
                                   # (≈ +3,3 % -> 10/10 ; ≈ -2,7 % -> 1/10)

# URL de la séance dans le journal Olympiatoppen
# (vide : l'app propose la page du 1er athlète enregistré dans data/olympiatoppen.json)
URL_PROGRAMME = ""

# --- Charge d'entraînement (Foster) = RPE (0-10) x durée (min), en unités arbitraires ---
DUREE_MUSCU_MIN = 90        # durée comptée pour chaque séance de musculation
MARGE_GLACE_MIN = 20        # ajoutée à l'écart entre le 1er et le dernier tour valide
VARIATION_HEBDO_MAX = 0.15    # couloir ±15 % autour de la charge de la semaine précédente
MONOTONIE_MAX = 2.0           # monotonie au-delà = risque (Foster 1998)
