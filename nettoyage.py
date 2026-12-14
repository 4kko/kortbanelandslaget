"""Nettoyage de l'export chronométrage « Rundetider » (Excel à 7 colonnes).

Colonnes attendues : Løper, Bane, Dato, Økt, Runde, Totaltid, Rundetid
Les temps sont du texte : « 14.806 » ou « 4:54.081 » (minutes:secondes).

Problèmes traités :
  * temps en texte -> secondes ;
  * nom de l'athlète et code de la puce séparés ("Eline Tveter (CW-00700)") ;
  * dates impossibles (ex. 1970-03-15) : lignes écartées et signalées ;
  * numéro de tour qui repart à 1 dans une même séance : deux enregistrements
    ont été fusionnés, on les sépare ;
  * cohérence temps cumulé / somme des tours, vérifiée et signalée.
"""
import re

import pandas as pd

DATE_MIN_VALIDE = pd.Timestamp("2020-01-01")


def vers_secondes(v) -> float:
    """'4:54.081' -> 294.081 ; '14.806' -> 14.806 ; accepte aussi les nombres."""
    if isinstance(v, (int, float)):
        return float(v)
    total = 0.0
    for morceau in str(v).strip().replace(",", ".").split(":"):
        total = total * 60 + float(morceau)
    return total


def charger_rundetider(brut: pd.DataFrame) -> pd.DataFrame:
    """Retourne le tableau propre (colonnes normalisées) ; le rapport de qualité
    est dans le dictionnaire df.attrs["rapport"]."""
    attendues = {"Løper", "Bane", "Dato", "Økt", "Runde", "Totaltid", "Rundetid"}
    if not attendues <= set(brut.columns):
        raise ValueError(f"Missing columns: {sorted(attendues - set(brut.columns))}")

    df = pd.DataFrame({
        "athlete": brut["Løper"].str.replace(r"\s*\(.*\)\s*$", "", regex=True).str.strip(),
        "puce": brut["Løper"].str.extract(r"\(([^)]*)\)\s*$")[0],
        "lieu": brut["Bane"],
        "date": pd.to_datetime(brut["Dato"], errors="coerce"),
        "seance": brut["Økt"].astype(int),
        "tour": brut["Runde"].astype(int),
        "temps": brut["Rundetid"].map(vers_secondes),
        "total": brut["Totaltid"].map(vers_secondes),
    })
    rapport = {"lignes_brutes": len(df)}

    # 1. dates impossibles
    invalide = df["date"].isna() | (df["date"] < DATE_MIN_VALIDE)
    rapport["lignes_date_invalide"] = int(invalide.sum())
    rapport["dates_invalides"] = sorted(brut.loc[invalide, "Dato"].astype(str).unique())
    df = df[~invalide].copy()

    # 2. séances : (athlète, date, Økt), coupées quand le numéro de tour repart à 1
    cle = [df["athlete"], df["date"], df["seance"]]
    reprise = (df["tour"].diff() <= 0) | (df.groupby(cle, sort=False).cumcount() == 0)
    nouveau_bloc = df.groupby(cle, sort=False)["tour"].transform(
        lambda s: (s.diff().fillna(1) <= 0).cumsum())
    rapport["seances_recoupees"] = int(
        (nouveau_bloc.groupby(cle, sort=False).max() > 0).sum())
    df["seance_id"] = df.groupby(cle + [nouveau_bloc], sort=False).ngroup()

    # 3. cohérence cumul / total
    ecart = (df.groupby("seance_id")["temps"].cumsum() - df["total"]).abs()
    mauvais = ecart.groupby(df["seance_id"]).max() > 0.5
    rapport["seances_cumul_incoherent"] = int(mauvais.sum())
    df["cumul_incoherent"] = df["seance_id"].map(mauvais)

    rapport["seances"] = int(df["seance_id"].nunique())
    rapport["athletes"] = sorted(df["athlete"].unique())
    df = df.drop(columns=["total"]).reset_index(drop=True)
    df.attrs["rapport"] = rapport
    return df
