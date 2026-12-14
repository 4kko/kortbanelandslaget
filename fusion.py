"""Fusion de plusieurs sources de tours au format « Rundetider »
(Excel téléversé, tours récupérés sur Sporthive...).

Doublon = même athlète, même date, et même tour : même temps cumulé dans la séance et même
temps au tour (à la milliseconde). Ce critère reconnaît la même séance même si sa
numérotation (Økt) diffère d'une source à l'autre, ou si une source n'a pas l'heure.
Quand deux sources ont la même séance, on garde la ligne qui a l'heure de début (Sporthive),
sinon la première source donnée.
Les séances d'une journée sont ensuite renumérotées (Økt = 1, 2...) dans l'ordre des heures
de début quand elles sont connues.
"""
import re

import pandas as pd

from nettoyage import vers_secondes

COLONNES = ["Løper", "Bane", "Dato", "Økt", "Runde", "Totaltid", "Rundetid", "Heure", "activite_id"]


def cle_athlete(loper) -> str:
    """« Eline Tveter (CW-00700) » -> « cw-00700 » (la puce) ; sinon le nom en minuscules."""
    m = re.search(r"\(([^)]*)\)\s*$", str(loper))
    return (m.group(1) if m else str(loper)).strip().lower()


def _ms(v):
    try:
        return int(round(vers_secondes(v) * 1000))
    except (TypeError, ValueError):
        return None


def fusionner(*sources: pd.DataFrame) -> pd.DataFrame:
    """Une seule table sans doublons, au format Rundetider (+ Heure, activite_id)."""
    morceaux = []
    for i, s in enumerate(x for x in sources if x is not None and len(x)):
        s = s.copy()
        for c in COLONNES:
            if c not in s:
                s[c] = None
        s["_source"] = i
        morceaux.append(s[COLONNES + ["_source"]])
    if not morceaux:
        return pd.DataFrame(columns=COLONNES)
    t = pd.concat(morceaux, ignore_index=True)
    t["_ordre"] = range(len(t))  # ordre d'origine : un n° de tour qui repart à 1 sépare deux enregistrements
    t["Dato"] = pd.to_datetime(t["Dato"], errors="coerce").dt.strftime("%Y-%m-%d").fillna(t["Dato"].astype(str))
    t["_ath"] = t["Løper"].map(cle_athlete)
    t["_tot"] = t["Totaltid"].map(_ms)
    t["_tour"] = t["Rundetid"].map(_ms)
    t["_sans_heure"] = t["Heure"].isna() | (t["Heure"].astype(str).str.strip() == "")
    # doublons : on garde en priorité la ligne avec heure, puis la première source
    t = t.sort_values(["_sans_heure", "_source"], kind="stable")
    t = t.drop_duplicates(["_ath", "Dato", "_tot", "_tour"], keep="first")

    # renumérotation des séances de la journée (une séance = source + Økt + entraînement)
    t["_act"] = t["activite_id"].astype(str)
    g = t.groupby(["_ath", "Dato", "_source", "_act", "Økt"], dropna=False).agg(
        _heure=("Heure", "first"), _premier=("Runde", "min")).reset_index()
    g["_heure"] = g["_heure"].fillna("99:99:99")  # sans heure : après, dans l'ordre d'origine
    g = g.sort_values(["_ath", "Dato", "_heure", "_source", "Økt"])
    g["_okt"] = g.groupby(["_ath", "Dato"]).cumcount() + 1
    t = t.merge(g[["_ath", "Dato", "_source", "_act", "Økt", "_okt"]],
                on=["_ath", "Dato", "_source", "_act", "Økt"], how="left")
    t["Økt"] = t["_okt"].astype(int)
    t = t.sort_values(["_ath", "Dato", "Økt", "_ordre"])
    return t[COLONNES].reset_index(drop=True)
