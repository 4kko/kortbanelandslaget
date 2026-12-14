"""Chargement, détection des relais/passages, indicateurs et graphes."""
import numpy as np
import pandas as pd

from config import (ATTENTE_MIN_ENTRE_PASSAGES_S, COLONNES, DUREE_MUSCU_MIN,
                    MARGE_GLACE_MIN, MONOTONIE_MAX, VARIATION_HEBDO_MAX,
                    ECART_MAX_TOURS_RELAIS_S, FENETRE_SIMILAIRES_J,
                    FICHIER_EXCEL,
                    MIN_PASSAGES_RELAIS, PART_TOURS_LENTS_EXCLUS, POINTS_PAR_POURCENT,
                    SEUIL_ENTRE_RELAIS_S,
                    TEMPS_MAX_PERTINENT, TEMPS_MIN_PERTINENT, TOLERANCE_SERIES,
                    TOURS_MAX_PAR_PASSAGE_RELAIS, GROUPES_TOURS_PAR_SERIE)
from nettoyage import charger_rundetider

C = COLONNES


def charger(source=FICHIER_EXCEL) -> pd.DataFrame:
    """Lit l'Excel (chemin ou fichier téléversé). Le format « Rundetider »
    (Løper, Bane, Dato, Økt, Runde, Totaltid, Rundetid) est reconnu seul."""
    brut = pd.read_excel(source)
    if {"Løper", "Rundetid", "Runde"} <= set(brut.columns):
        return charger_rundetider(brut)
    return charger_brut(brut)


def charger_tout(brut_excel: pd.DataFrame | None, brut_sporthive: pd.DataFrame | None) -> pd.DataFrame:
    """Excel (déjà lu, ou None) + tours Sporthive, fusionnés sans doublons (fusion.fusionner).
    Un Excel qui n'est pas au format Rundetider est lu seul (fusion impossible)."""
    from fusion import fusionner
    if brut_excel is not None and not {"Løper", "Rundetid", "Runde"} <= set(brut_excel.columns):
        return charger_brut(brut_excel)
    brut = fusionner(brut_excel, brut_sporthive)
    if brut.empty:
        raise FileNotFoundError("no data")
    return charger_rundetider(brut)


def charger_brut(brut: pd.DataFrame) -> pd.DataFrame:
    """Excel au format de config.COLONNES (déjà lu)."""
    manquantes = [v for v in C.values() if v not in brut.columns]
    if manquantes:
        raise ValueError(f"Columns missing from the Excel file: {manquantes}. Fix config.py.")
    df = brut.rename(columns={v: k for k, v in C.items()})
    df["date"] = pd.to_datetime(df["date"])
    df["seance"] = 1
    df["seance_id"] = df.groupby(["athlete", "date", "seance"], sort=False).ngroup()
    return df.sort_values(["seance_id", "tour"]).reset_index(drop=True)


FICHIER_CORRECTIONS = "data/tours_manuels.json"


def cle_tour(athlete, date, seance, tour) -> str:
    """Identifiant stable d'un tour, indépendant du seance_id (qui dépend du chargement)."""
    return f"{athlete}|{pd.Timestamp(date):%Y-%m-%d}|{int(seance)}|{int(tour)}"


def lire_corrections(fichier=FICHIER_CORRECTIONS) -> dict:
    """Corrections manuelles : clé de tour -> True (tour forcé valide) / False (forcé écarté)."""
    import json
    from pathlib import Path
    p = Path(fichier)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def ecrire_corrections(corrections: dict, fichier=FICHIER_CORRECTIONS):
    import json
    from pathlib import Path
    Path(fichier).write_text(json.dumps(corrections, ensure_ascii=False, indent=1),
                             encoding="utf-8")


def _forces(df: pd.DataFrame, corrections: dict | None) -> np.ndarray:
    """Par tour : 1 = forcé valide, 0 = forcé écarté, -1 = automatique."""
    if not corrections:
        return np.full(len(df), -1)
    cles = [cle_tour(a, d, s, t) for a, d, s, t in
            zip(df["athlete"], df["date"], df["seance"], df["tour"])]
    return np.array([-1 if corrections.get(k) is None else int(bool(corrections[k]))
                     for k in cles])


def structurer(temps, mn=TEMPS_MIN_PERTINENT, mx=TEMPS_MAX_PERTINENT,
               attente_min=ATTENTE_MIN_ENTRE_PASSAGES_S, seuil=SEUIL_ENTRE_RELAIS_S, force=None):
    """Pour une séance (suite de temps au tour), retourne pour chaque tour :
    (pertinent, relais, passage, tour_dans_passage, attente_avant_passage).
    force (facultatif) : par tour 1 = valide, 0 = écarté, -1 = selon la fenêtre mn-mx.

    Principe : on additionne les temps des tours hors fenêtre. Les faux tours
    déclenchés par la puce de cheville près de la balise fixe ne changent pas
    cette somme, qui reste la vraie durée d'attente.
      attente < attente_min          : même passage (tour parasite au milieu)
      attente_min <= attente <= seuil : nouveau passage, même relais
      attente > seuil                : pause entre relais, nouveau relais
    """
    n = len(temps)
    pertinent = np.zeros(n, bool)
    relais = np.zeros(n, int); passage = np.zeros(n, int)
    tour_dans = np.zeros(n, int); att_avant = np.full(n, np.nan)
    r, p, t, attente, vu = 1, 0, 0, 0.0, False
    for i, x in enumerate(temps):
        f = -1 if force is None else force[i]
        if f == 1 or (f != 0 and mn <= x <= mx):
            if not vu:
                p, t = 1, 0
                att_avant[i] = attente
            elif attente >= attente_min:
                if attente > seuil:
                    r, p = r + 1, 1
                else:
                    p += 1
                t = 0
                att_avant[i] = attente
            t += 1
            pertinent[i] = True
            relais[i], passage[i], tour_dans[i] = r, p, t
            attente, vu = 0.0, True
        else:
            attente += x
    return pertinent, relais, passage, tour_dans, att_avant


def garder_tours_pertinents(df: pd.DataFrame, sans_relais=frozenset(),
                            corrections: dict | None = None) -> pd.DataFrame:
    """Garde les tours rapides et les étiquette en relais (R1, R2...) et séries (S1, S2...).

    Hiérarchie : séance > bloc (séparé du suivant par plus de SEUIL_ENTRE_RELAIS_S
    de récupération) > passage (quelques tours rapides, puis attente) > tour.
      * relais : bloc d'au moins MIN_PASSAGES_RELAIS passages courts (<= 4 tours)
                 -> bloc "R1", passages p1, p2, p3...
      * série  : tout le reste ; chaque passage est une série "S1", "S2"...
                 (ex. vitesse : tour de lancement, 2 tours très rapides, tour tranquille)
    sans_relais : identifiants de séances où le programme ne prévoit aucun relais ;
    tout y est classé en séries (voir programme.sans_relais_prevus).
    Colonnes ajoutées : bloc, type_bloc, libelle ("R1 p3" ou "S2"), passage,
    tour_dans_passage, role_tour, attente_avant_s, debut_s, fin_s, type_seance.
    corrections : corrections manuelles (lire_corrections) qui forcent un tour valide ou
    écarté, prioritaires sur tous les filtres automatiques.
    df.attrs["tours_ecartes"] compte les tours retirés.
    """
    df = df.sort_values(["seance_id", "tour"]).reset_index(drop=True).copy()
    df["fin_s"] = df.groupby("seance_id")["temps"].cumsum()
    df["debut_s"] = df["fin_s"] - df["temps"]
    df["force"] = _forces(df, corrections)
    cols = {k: np.zeros(len(df), dtype=float if k == "attente_avant_s" else int)
            for k in ["pertinent", "relais", "passage", "tour_dans_passage", "attente_avant_s"]}
    for _, idx in df.groupby("seance_id").indices.items():
        res = structurer(df["temps"].to_numpy()[idx], force=df["force"].to_numpy()[idx])
        for nom, valeur in zip(cols, res):
            cols[nom][idx] = valeur
    pert = cols.pop("pertinent").astype(bool)
    for nom, valeur in cols.items():
        df[nom] = valeur
    garde = df[pert].reset_index(drop=True).rename(columns={"relais": "num_bloc"})
    garde["tours_passage"] = garde.groupby(["seance_id", "num_bloc", "passage"])["temps"].transform("size")
    garde["passage_brut"] = garde["passage"]
    garde = _etiqueter(garde, frozenset(sans_relais))
    avant = len(garde)
    garde = filtrer_ecarts_relais(garde)
    garde.attrs["tours_ecartes"] = int((~pert).sum()) + avant - len(garde)
    garde.attrs.update({k: v for k, v in df.attrs.items()})
    return garde


def filtrer_ecarts_relais(garde: pd.DataFrame, ecart_max=ECART_MAX_TOURS_RELAIS_S) -> pd.DataFrame:
    """Dans un relais, deux tours consécutifs (dans l'ordre du relais, passages
    enchaînés) ne peuvent pas différer de plus de ecart_max secondes. On compare
    chaque tour au dernier tour gardé : s'il est plus lent de plus de ecart_max,
    il est écarté ; s'il est plus rapide de plus de ecart_max, c'est le tour
    précédent qui était aberrant et il est écarté à sa place."""
    a_retirer = []
    relais = garde[garde["type_bloc"] == "relais"]
    for _, g in relais.groupby(["seance_id", "bloc"], sort=False):
        g = g.sort_values("tour")
        gardes = []  # (index, temps) des tours gardés
        force = g["force"] if "force" in g else pd.Series(-1, index=g.index)
        for ix, t in zip(g.index, g["temps"]):
            # un tour forcé valide à la main (force == 1) n'est jamais écarté
            if gardes and abs(t - gardes[-1][1]) > ecart_max:
                if t > gardes[-1][1]:
                    if force[ix] != 1:
                        a_retirer.append(ix)
                        continue
                elif force[gardes[-1][0]] != 1:
                    a_retirer.append(gardes.pop()[0])
            gardes.append((ix, t))
    if not a_retirer:
        return garde
    attrs = garde.attrs
    garde = garde.drop(index=a_retirer).reset_index(drop=True)
    garde["tours_passage"] = garde.groupby(
        ["seance_id", "num_bloc", "passage_brut"])["temps"].transform("size")
    garde.attrs = attrs
    return garde


def _etiqueter(garde: pd.DataFrame, sans_relais=frozenset()) -> pd.DataFrame:
    """Décide pour chaque bloc s'il s'agit d'un relais ou de séries, et nomme les lignes."""
    n = len(garde)
    bloc = np.empty(n, object); type_bloc = np.empty(n, object)
    libelle = np.empty(n, object); role = np.full(n, "rapide", object)
    passage = garde["passage"].to_numpy().astype(float).copy()
    temps = garde["temps"].to_numpy()
    for sid, g in garde.groupby("seance_id", sort=False):
        r = s = 0
        for _, gb in g.groupby("num_bloc", sort=True):
            tours = gb.groupby("passage").size()
            relais = (sid not in sans_relais and len(tours) >= MIN_PASSAGES_RELAIS
                      and (tours <= TOURS_MAX_PAR_PASSAGE_RELAIS).mean() >= 0.75)
            if relais:
                r += 1
                for p, gp in gb.groupby("passage"):
                    ix = gp.index.to_numpy()
                    bloc[ix], type_bloc[ix] = f"R{r}", "relais"
                    libelle[ix] = f"R{r} p{p}"
            else:
                for _, gp in gb.groupby("passage"):
                    s += 1
                    ix = gp.index.to_numpy()
                    bloc[ix], type_bloc[ix], libelle[ix] = f"S{s}", "serie", f"S{s}"
                    passage[ix] = np.nan
                    t = temps[ix]
                    # tour tranquille final = nettement plus lent que le coeur de la série ;
                    # tour de lancement au début, seulement si la série compte 4 tours ou plus
                    # (le vrai tour de lancement d'une série de vitesse est souvent juste
                    # au-dessus de 12,5 s et donc déjà écarté).
                    if len(t) >= 3:
                        coeur = t[1:-1] if len(t) >= 4 else t[:-1]
                        if t[-1] - np.median(coeur) > 0.5:
                            role[ix[-1]] = "retour"
                    if len(t) >= 4 and t[0] - np.median(t[1:-1]) > 0.5:
                        role[ix[0]] = "lancement"
    garde["bloc"], garde["type_bloc"], garde["libelle"] = bloc, type_bloc, libelle
    garde["role_tour"] = role
    garde["passage"] = pd.array(passage, dtype="Float64").astype("Int64")
    types = garde.groupby("seance_id")["type_bloc"].agg(lambda x: set(x))
    garde["type_seance"] = garde["seance_id"].map(
        types.map(lambda t: "mixte" if len(t) > 1 else ("relais" if "relais" in t else "series")))
    return garde


def reetiqueter(garde: pd.DataFrame, sans_relais) -> pd.DataFrame:
    """Refait l'étiquetage R/S en forçant « série » dans les séances sans relais prévu."""
    g = garde.copy()
    g["passage"] = g["passage_brut"]
    return _etiqueter(g, frozenset(sans_relais))


def blocs(df: pd.DataFrame) -> pd.DataFrame:
    """Une ligne par relais ou par série : type, passages, tours, durée, meilleur temps."""
    rapides = df[df["role_tour"] == "rapide"]
    g = df.groupby(["seance_id", "athlete", "date", "bloc", "type_bloc"], sort=False)
    c = g.agg(passages=("passage", "max"), tours=("temps", "size"),
              debut_s=("debut_s", "min"), fin_s=("fin_s", "max")).reset_index()
    c["duree_min"] = (c.pop("fin_s") - c.pop("debut_s")) / 60
    perf = rapides.groupby(["seance_id", "bloc"])["temps"].agg(
        tours_rapides="size", meilleur="min", moyenne="mean").reset_index()
    c = c.merge(perf, on=["seance_id", "bloc"], how="left")
    att = df[(df["attente_avant_s"] > 0) & (df["passage"] > 1)].groupby(
        ["seance_id", "bloc"])["attente_avant_s"].median().rename("attente_mediane_s")
    c = c.merge(att.reset_index(), on=["seance_id", "bloc"], how="left")
    return c


def controle_passages(df: pd.DataFrame) -> pd.DataFrame:
    """Contrôle des relais : passages par relais, durée."""
    b = blocs(df)
    return b[b["type_bloc"] == "relais"].reset_index(drop=True)


def affecter_series(df: pd.DataFrame, programme: pd.DataFrame) -> pd.DataFrame:
    """Ajoute la colonne 'serie' d'après le programme (tours ou minutes)."""
    df = df.sort_values(["seance_id", "tour"]).copy()
    if programme["duree_min"].notna().any():
        bornes = programme["duree_min"].cumsum().mul(60).tolist()
        cumul = df.groupby("seance_id")["temps"].cumsum()
        df["serie"] = cumul.apply(
            lambda t: next((i for i, b in enumerate(bornes, 1) if t <= b), None))
        return df
    bornes = programme["nb_tours"].cumsum().tolist()
    df["serie"] = df["tour"].apply(
        lambda n: next((i for i, b in enumerate(bornes, 1) if n <= b), None))
    return df


def seances(df: pd.DataFrame, jours: pd.DataFrame | None = None) -> pd.DataFrame:
    """Une ligne par séance. Les indicateurs de performance excluent les tours de
    lancement et les tours tranquilles des séries (role_tour != "rapide").
    jours : journal Olympiatoppen (programme.lire_jours), facultatif ; donne le titre
    de chaque séance, utilisé pour trouver les séances similaires (fatigue stat)."""
    rapides = df[df["role_tour"] == "rapide"] if "role_tour" in df else df
    g = rapides.groupby("seance_id")
    res = g.agg(athlete=("athlete", "first"), date=("date", "first"), lieu=("lieu", "first"),
                seance=("seance", "first"), nb_tours=("temps", "count"),
                moyenne=("temps", "mean"), meilleur=("temps", "min"))
    if "type_bloc" in df:
        b = df.drop_duplicates(["seance_id", "bloc"])
        res["nb_relais"] = b[b.type_bloc == "relais"].groupby("seance_id").size()
        res["nb_series"] = b[b.type_bloc == "serie"].groupby("seance_id").size()
        res[["nb_relais", "nb_series"]] = res[["nb_relais", "nb_series"]].fillna(0).astype(int)
        res["type_seance"] = df.groupby("seance_id")["type_seance"].first()
    res["moyenne_90"] = g["temps"].apply(moyenne_sans_lents)
    if "libelle" in df:
        res["tours_par_serie"] = tours_par_serie(df)
        res["groupe_tours_serie"] = res["tours_par_serie"].map(groupe_tours_serie)
    if {"debut_s", "fin_s"} <= set(df.columns):
        # durée Foster : du début du 1er tour valide à la fin du dernier, + échauffement/retour
        g_val = df.groupby("seance_id")
        res["duree_min"] = (g_val["fin_s"].max() - g_val["debut_s"].min()) / 60 + MARGE_GLACE_MIN
    res = res.reset_index().sort_values(["athlete", "date", "seance"])
    res["titre"] = titres_seances(res, jours)
    res["rouge"] = rouges_seances(res, jours)
    return ajouter_fatigue_stat(res)


def titres_seances(s: pd.DataFrame, jours: pd.DataFrame | None) -> list:
    """Titre Olympiatoppen de chaque séance (k-ième séance de glace du jour), ou None."""
    if jours is None or jours.empty:
        return [None] * len(s)
    from programme import index_glace
    idx = {(pd.Timestamp(d).normalize(), r): p["nom"] for (d, r), p in index_glace(jours).items()}
    return [idx.get((pd.Timestamp(d).normalize(), int(n))) or None
            for d, n in zip(s["date"], s["seance"])]


def rouges_seances(s: pd.DataFrame, jours: pd.DataFrame | None) -> list:
    """True si la séance de glace correspondante est en rouge dans le journal Olympiatoppen,
    False sinon ; None pour toutes les séances si aucun journal (couleur inconnue).
    Les compétitions (« Konkurranse ») ne comptent jamais comme rouges."""
    if jours is None or jours.empty or "couleur" not in jours:
        return [None] * len(s)
    from programme import index_glace
    idx = {(pd.Timestamp(d).normalize(), r):
           p["couleur"] == "red" and str(p["nom"]).strip().lower() != "konkurranse"
           for (d, r), p in index_glace(jours).items()}
    return [idx.get((pd.Timestamp(d).normalize(), int(n)), False)
            for d, n in zip(s["date"], s["seance"])]


def tours_par_serie(df: pd.DataFrame) -> pd.Series:
    """Par séance : nombre médian de tours par série (tours retenus de chaque série S1, S2...).
    Séance sans série (relais seulement) : nombre médian de tours par passage de relais."""
    par_unite = df.groupby(["seance_id", "type_bloc", "libelle"]).size().reset_index(name="n")
    series = par_unite[par_unite["type_bloc"] == "serie"].groupby("seance_id")["n"].median()
    relais = par_unite[par_unite["type_bloc"] == "relais"].groupby("seance_id")["n"].median()
    return series.combine_first(relais)


def groupe_tours_serie(n) -> str | None:
    """5 -> « 4-5 » d'après GROUPES_TOURS_PAR_SERIE (médiane arrondie à l'entier le plus proche)."""
    if pd.isna(n):
        return None
    n = int(np.floor(n + 0.5))
    for mn, mx in GROUPES_TOURS_PAR_SERIE:
        if n >= mn and (mx is None or n <= mx):
            return f"{mn}-{mx}" if mx else f"{mn}+"
    return None


def moyenne_sans_lents(t: pd.Series, part=PART_TOURS_LENTS_EXCLUS) -> float:
    """Temps moyen sans les `part` (10 %) tours les plus lents de la séance."""
    t = np.sort(t.to_numpy())
    garde = max(1, int(np.ceil(len(t) * (1 - part))))
    return float(t[:garde].mean())


def _titre_norm(t) -> str | None:
    return " ".join(str(t).lower().split()) if isinstance(t, str) and t.strip() else None


CRITERES = ["laps per set", "sets ±2", "title"]  # par ordre de priorité


def niveau_similarite(a, b) -> tuple:
    """Critères de ressemblance entre deux séances, par ordre de PRIORITÉ :
      1. même groupe de nombre de tours par série (GROUPES_TOURS_PAR_SERIE : 1-3, 4-5, 6-9, 10+) ;
      2. nombre de séries à ±TOLERANCE_SERIES (2) près ;
      3. même titre Olympiatoppen (les deux en ont un).
    Renvoie un tuple de booléens, comparable : (True, False, False) > (False, True, True),
    car le 1er critère l'emporte sur tous les suivants."""
    ga, gb = a.get("groupe_tours_serie"), b.get("groupe_tours_serie")
    ta, tb = _titre_norm(a.get("titre")), _titre_norm(b.get("titre"))
    return (ga is not None and ga == gb,
            abs(a.get("nb_series", 0) - b.get("nb_series", 0)) <= TOLERANCE_SERIES,
            bool(ta and tb and ta == tb))


def ajouter_fatigue_stat(s: pd.DataFrame) -> pd.DataFrame:
    """Fatigue stat = note de performance /10 de chaque séance.

    Référence : parmi les séances du même athlète des FENETRE_SIMILAIRES_J jours précédents
    qui remplissent AU MOINS UN critère de niveau_similarite, on garde celles du MEILLEUR
    niveau (classement par priorité : tours par série, puis nb de séries ±2, puis titre),
    et on prend la médiane de leur moyenne_90 (temps moyen sans les 10 % de tours les plus lents).
      ecart_pct = (référence - moyenne_90) / référence x 100   (> 0 : plus rapide)
      note      = 5 + ecart_pct x POINTS_PAR_POURCENT, bornée entre 1 et 10
    5/10 = performance équivalente, 10/10 = progression folle, 1/10 = catastrophe.
    Aucune séance ne remplit un critère dans la fenêtre : pas de note (NaN).
    Quand la couleur du journal est connue (colonne rouge), seules les séances en ROUGE
    sont notées et servent de référence ; les autres n'ont pas de note.
    Colonnes ajoutées : nb_similaires, criteres, reference_90, ecart_pct, fatigue_stat.
    """
    s = s.sort_values(["athlete", "date", "seance"]).reset_index(drop=True)
    fenetre = pd.Timedelta(days=FENETRE_SIMILAIRES_J)
    nb, crit, ref, ecart, note = [], [], [], [], []
    filtre_rouge = "rouge" in s and s["rouge"].notna().any()

    def vide(n=0, c=None):
        nb.append(n); crit.append(c); ref.append(np.nan); ecart.append(np.nan); note.append(np.nan)

    for _, g in s.groupby("athlete", sort=False):
        lignes = g.to_dict("records")
        for i, x in enumerate(lignes):
            if (filtre_rouge and x["rouge"] != True) or pd.isna(x["moyenne_90"]):
                vide()
                continue
            cand = [(niveau_similarite(x, y), y["moyenne_90"]) for y in lignes[:i]
                    if (not filtre_rouge or y["rouge"] == True)
                    and x["date"] - fenetre <= y["date"] < x["date"] and pd.notna(y["moyenne_90"])]
            cand = [(n, m) for n, m in cand if any(n)]
            if not cand:
                vide()
                continue
            meilleur = max(n for n, _ in cand)
            sim = [m for n, m in cand if n == meilleur]
            r = float(np.median(sim))
            e = (r - x["moyenne_90"]) / r * 100
            nb.append(len(sim)); ref.append(r); ecart.append(e)
            crit.append(" + ".join(c for c, ok in zip(CRITERES, meilleur) if ok))
            note.append(round(float(np.clip(5 + e * POINTS_PAR_POURCENT, 1, 10)), 1))
    idx = [i for _, g in s.groupby("athlete", sort=False) for i in g.index]
    for nom, val in [("nb_similaires", nb), ("criteres", crit), ("reference_90", ref),
                     ("ecart_pct", ecart), ("fatigue_stat", note)]:
        s.loc[idx, nom] = pd.Series(val, index=idx)
    s["nb_similaires"] = s["nb_similaires"].astype(int)
    return s


def comparer_au_programme(df: pd.DataFrame, programme: pd.DataFrame) -> pd.DataFrame:
    """Tours (ou minutes) prévus vs réalisés par séance."""
    base = df.groupby("seance_id").agg(athlete=("athlete", "first"), date=("date", "first"))
    if programme["duree_min"].notna().any():
        prevu = float(programme["duree_min"].sum())
        base["minutes_realisees"] = df.groupby("seance_id")["temps"].sum() / 60
        base["minutes_prevues"] = prevu
        base["taux_realisation"] = (base["minutes_realisees"] / prevu).clip(upper=1)
    else:
        prevu = int(programme["nb_tours"].sum())
        base["tours_realises"] = df.groupby("seance_id")["tour"].max()
        base["tours_prevus"] = prevu
        base["taux_realisation"] = (base["tours_realises"] / prevu).clip(upper=1)
    return base.reset_index()


# ---------------------------------------------------------------------------
# Exploration : courbes de la saison et détail d'une séance
# ---------------------------------------------------------------------------
def tours_comptes(k: pd.DataFrame, mode: str = "pertinents") -> pd.DataFrame:
    """'pertinents' : tous les tours gardés (8 à 12,5 s) ;
    'rapides' : sans les tours de lancement et les tours tranquilles des séries."""
    return k if mode == "pertinents" else k[k["role_tour"] == "rapide"]


def saison_de(dates: pd.Series) -> pd.Series:
    """Saison du 1er août au 31 juillet : 2025-08-15 -> '2025-26'."""
    an = np.where(dates.dt.month >= 8, dates.dt.year, dates.dt.year - 1)
    return pd.Series([f"{a}-{(a + 1) % 100:02d}" for a in an], index=dates.index)


def courbe_hebdo(k: pd.DataFrame, athlete: str, mode: str = "pertinents") -> pd.DataFrame:
    """Par semaine (du lundi) : nb_tours, meilleur tour, nb de séances. Les semaines
    sans entraînement valent 0 tour et pas de meilleur tour (la courbe s'interrompt)."""
    d = tours_comptes(k, mode)
    d = d[d["athlete"] == athlete].copy()
    if d.empty:
        return pd.DataFrame(columns=["semaine", "nb_tours", "meilleur", "seances"])
    d["semaine"] = d["date"].dt.to_period("W-SUN").dt.start_time
    h = d.groupby("semaine").agg(nb_tours=("temps", "size"), meilleur=("temps", "min"),
                                 seances=("seance_id", "nunique"))
    h = h.reindex(pd.date_range(h.index.min(), h.index.max(), freq="7D"))
    h[["nb_tours", "seances"]] = h[["nb_tours", "seances"]].fillna(0).astype(int)
    h.index.name = "semaine"
    return h.reset_index()


def points_jours(k: pd.DataFrame, athlete: str, mode: str = "pertinents") -> pd.DataFrame:
    """Une ligne par jour d'entraînement : tours, meilleur tour, séances."""
    d = tours_comptes(k, mode)
    d = d[d["athlete"] == athlete]
    return (d.groupby("date").agg(nb_tours=("temps", "size"), meilleur=("temps", "min"),
                                  seances=("seance_id", "nunique")).reset_index())


def donnees_seance(brut: pd.DataFrame, k: pd.DataFrame, seance_id: int) -> pd.DataFrame:
    """Tous les tours d'une séance (écartés compris) avec leur étiquette R/S."""
    tout = brut[brut["seance_id"] == seance_id].sort_values("tour")[["tour", "temps"]]
    cols = ["tour", "bloc", "type_bloc", "libelle", "passage", "role_tour"]
    m = tout.merge(k[k["seance_id"] == seance_id][cols], on="tour", how="left")
    m["pertinent"] = m["bloc"].notna()
    return m


# Indicateurs proposés dans le tableau de bord (libellés anglais affichés)
INDICATEURS = {"nb_tours": "Number of laps", "moyenne": "Average time",
               "meilleur": "Best lap"}
LABELS_EN = {"date": "Date", "lieu": "Venue", "nb_tours": "Laps", "tour": "Lap",
             "temps": "Time (s)", "bloc": "Block", "serie": "Set", "libelle": "Set / pass",
             "role": "Lap type", **INDICATEURS}
ROLES_EN = {"rapide": "fast", "lancement": "build-up", "retour": "cool-down"}


def graphe_evolution(s: pd.DataFrame, athlete: str, indicateur: str = "moyenne",
                     jours: pd.DataFrame | None = None):
    """Indicateur par séance de glace ; avec le journal Olympiatoppen, chaque séance de
    musculation (non annulée) est ajoutée en point rouge sur une bande en bas du graphe."""
    import plotly.express as px
    d = s[s["athlete"] == athlete]
    nom = INDICATEURS.get(indicateur, indicateur)
    if indicateur == "nb_tours":
        fig = px.bar(d, x="date", y="nb_tours", hover_data=["lieu"], labels=LABELS_EN,
                     title=f"{athlete}: {nom.lower()} per session")
        fig.update_layout(yaxis_title="laps", xaxis_title=None)
    else:
        fig = px.line(d, x="date", y=indicateur, markers=True, hover_data=["lieu", "nb_tours"],
                      labels=LABELS_EN, title=f"{athlete}: {nom.lower()} per session")
        fig.update_layout(yaxis_title="seconds", xaxis_title=None)
    if jours is not None and "muscu" in jours and len(d):
        m = jours[jours["muscu"] & ~jours["annulee"]].assign(date=lambda x: pd.to_datetime(x["date"]))
        m = m[(m["date"] >= d["date"].min() - pd.Timedelta(days=3))
              & (m["date"] <= min(d["date"].max() + pd.Timedelta(days=3), pd.Timestamp.today()))]
        if len(m):
            info = m[["nom", "duree_prevue_min", "rpe"]].astype(object).fillna("–")
            # axe secondaire invisible 0-1 : les points restent en bas quel que soit l'indicateur
            fig.add_scatter(x=m["date"], y=[0.03] * len(m), yaxis="y2", mode="markers",
                            name=f"Gym session ({len(m)})", marker=dict(color="red", size=6),
                            customdata=info,
                            hovertemplate="%{x|%d/%m/%Y}<br>Gym: %{customdata[0]}"
                                          "<br>Planned %{customdata[1]} min · RPE %{customdata[2]}"
                                          "<extra></extra>")
            fig.update_layout(yaxis2=dict(overlaying="y", range=[0, 1], visible=False),
                              showlegend=True, legend=dict(orientation="h", y=1.02, x=1,
                                                           xanchor="right", yanchor="bottom"))
    return fig


def graphe_charge(jours: pd.DataFrame, colonne: str, titre: str):
    """Une valeur 1-10 par séance Olympiatoppen au cours du temps : 'attendu' (difficulté
    prévue par le coach) ou 'rpe' (charge ressentie par l'athlète)."""
    import plotly.express as px
    d = jours[jours[colonne].notna()].sort_values(["date", "ordre"])
    d = d.assign(type=np.where(d["glace"], "ice", "other"))
    fig = px.scatter(d, x="date", y=colonne, hover_data={"nom": True, "type": True},
                  labels={"date": "Date", colonne: titre, "nom": "Session", "type": "Type"},
                  title=f"{titre} per session ({len(d)} sessions)")
    fig.update_layout(yaxis_title="1-10", yaxis_range=[0, 10.5], xaxis_title=None)
    return fig


def graphe_fatigue_stat(s: pd.DataFrame, athlete: str):
    import plotly.express as px
    d = s[(s["athlete"] == athlete) & s["fatigue_stat"].notna()]
    d = d.assign(titre=d["titre"].fillna("–"))
    fig = px.line(d, x="date", y="fatigue_stat", markers=True,
                  hover_data={"titre": True, "nb_tours": True, "nb_series": True,
                              "nb_relais": True, "tours_par_serie": ":.0f", "moyenne_90": ":.2f", "reference_90": ":.2f",
                              "ecart_pct": ":+.2f", "nb_similaires": True, "criteres": True},
                  labels={"date": "Date", "fatigue_stat": "Fatigue stat (performance /10)",
                          "titre": "Session", "nb_tours": "Laps", "nb_series": "Sets",
                          "nb_relais": "Relays", "tours_par_serie": "Laps per set (median)",
                          "moyenne_90": "Average without slowest 10% (s)",
                          "reference_90": "Similar sessions, last 3 months (s)",
                          "ecart_pct": "Faster than reference (%)",
                          "nb_similaires": "Similar sessions",
                          "criteres": "Matched on"},
                  title=f"{athlete}: fatigue stat per session "
                        f"(5 = same as similar sessions of the last 3 months)")
    fig.add_hline(y=5, line_dash="dot", line_color="grey")
    fig.update_layout(yaxis_title="1-10", yaxis_range=[0, 10.5], xaxis_title=None)
    return fig


# types de séance du journal (charge de Foster) : clé -> (libellé, couleur)
TYPES_CHARGE = {"ice": ("Ice", "#7cc4f4"), "gym": ("Gym", "red"), "bike": ("Bike", "#2ca02c"),
                "run": ("Run", "#e377c2"), "other": ("Other", "#9e9e9e")}
ICONES_TYPE = {"sykkellandevei.png": "bike", "lopskigang.png": "run"}


def charge_foster(s: pd.DataFrame, jours: pd.DataFrame, athlete: str) -> pd.DataFrame:
    """Charge de séance de Foster = RPE x durée (min) pour TOUTES les séances non annulées du
    journal qui ont un RPE. Durée :
      * musculation : DUREE_MUSCU_MIN ;
      * glace chronométrée (k-ième séance de glace du jour) : 1er -> dernier tour valide
        + MARGE_GLACE_MIN ;
      * autres séances (vélo, course, glace non chronométrée...) : durée réalisée du
        journal, sinon durée prévue."""
    chrono = {(pd.Timestamp(r.date).normalize(), int(r.seance)): r.duree_min
              for r in s[s["athlete"] == athlete].itertuples() if pd.notna(getattr(r, "duree_min", None))}
    j = jours[~jours["annulee"] & jours["rpe"].notna()].sort_values(["date", "ordre"])
    glace = jours[jours["glace"] & ~jours["annulee"]].sort_values(["date", "ordre"])
    rang = glace.groupby("date").cumcount() + 1  # même numérotation que programme.index_glace
    lignes = []
    for i, r in j.iterrows():
        jour = pd.Timestamp(r["date"]).normalize()
        journal = r["duree_min"] if pd.notna(r["duree_min"]) and r["duree_min"] > 0 else r["duree_prevue_min"]
        if r["muscu"]:
            typ, duree, source = "gym", float(DUREE_MUSCU_MIN), f"{DUREE_MUSCU_MIN} min (gym)"
        elif r["glace"] and (jour, int(rang.get(i, 0))) in chrono:
            typ, duree, source = "ice", chrono[(jour, int(rang[i]))], f"laps + {MARGE_GLACE_MIN} min"
        else:
            typ = "ice" if r["glace"] else ICONES_TYPE.get(r["icone"], "other")
            duree, source = journal, "training log"
        if pd.notna(duree) and duree > 0:
            lignes.append({"date": pd.Timestamp(r["date"]), "type": typ, "nom": r["nom"],
                           "rpe": r["rpe"], "duree_min": float(duree), "source": source})
    c = pd.DataFrame(lignes, columns=["date", "type", "nom", "rpe", "duree_min", "source"])
    c["charge"] = c["rpe"] * c["duree_min"]
    return c.sort_values("date").reset_index(drop=True)


def graphe_charge_foster(c: pd.DataFrame, athlete: str, debut=None, fin=None):
    """Barres empilées par jour : charge de Foster (UA) de chaque séance, couleur par type."""
    import plotly.graph_objects as go
    if debut is not None:
        c = c[(c["date"] >= debut) & (c["date"] <= fin)]
    fig = go.Figure()
    for typ, (nom, couleur) in TYPES_CHARGE.items():
        x = c[c["type"] == typ]
        if x.empty:
            continue
        fig.add_bar(x=x["date"], y=x["charge"], name=f"{nom} ({len(x)})", marker_color=couleur,
                    customdata=x[["nom", "rpe", "duree_min", "source"]],
                    hovertemplate="%{x|%d/%m/%Y}<br>%{customdata[0]}<br>RPE %{customdata[1]:.0f}"
                                  " × %{customdata[2]:.0f} min (%{customdata[3]})"
                                  " = <b>%{y:.0f} AU</b><extra></extra>")
    fig.update_layout(title=f"{athlete}: session load (Foster sRPE = RPE × duration)",
                      barmode="stack", yaxis_title="load (AU)", xaxis_title=None,
                      hovermode="closest")
    return fig


def charge_hebdo(c: pd.DataFrame, debut=None, fin=None) -> pd.DataFrame:
    """Par semaine (lundi-dimanche) : charge de Foster par type (TYPES_CHARGE) et totale (UA), variation
    vs la semaine précédente, couloir ±VARIATION_HEBDO_MAX, monotonie (moyenne / écart-type
    des 7 charges quotidiennes, jours sans séance = 0) et strain (total x monotonie)."""
    if debut is not None:
        c = c[(c["date"] >= debut) & (c["date"] <= fin)]
    if c.empty:
        return pd.DataFrame()
    jour = c.assign(jour=c["date"].dt.normalize()).pivot_table(
        index="jour", columns="type", values="charge", aggfunc="sum").reindex(columns=list(TYPES_CHARGE))
    lundi = jour.index.min() - pd.Timedelta(days=jour.index.min().weekday())
    dimanche = jour.index.max() + pd.Timedelta(days=6 - jour.index.max().weekday())
    jour = jour.reindex(pd.date_range(lundi, dimanche, freq="D")).fillna(0)
    jour["total"] = jour[list(TYPES_CHARGE)].sum(axis=1)
    semaine = jour.index - pd.to_timedelta(jour.index.weekday, unit="D")
    g = jour.groupby(semaine)
    sem = g[list(TYPES_CHARGE) + ["total"]].sum()
    ecart = g["total"].std()  # écart-type des 7 jours (échantillon, comme Foster)
    sem["monotonie"] = (g["total"].mean() / ecart).where((ecart > 0) & (sem["total"] > 0))
    sem["strain"] = sem["total"] * sem["monotonie"]
    prec = sem["total"].shift(1).where(lambda x: x > 0)
    sem["bas"] = prec * (1 - VARIATION_HEBDO_MAX)
    sem["haut"] = prec * (1 + VARIATION_HEBDO_MAX)
    sem["variation_pct"] = (sem["total"] / prec - 1) * 100
    return sem


def graphe_courbe_ua(sem: pd.DataFrame, athlete: str):
    """Courbe de la charge hebdomadaire (UA) : total, glace et muscu, avec le couloir
    ±VARIATION_HEBDO_MAX autour de la semaine précédente ; les semaines hors couloir
    sont marquées (triangle orange = hausse, jaune = baisse)."""
    import plotly.graph_objects as go
    fig = go.Figure()
    if sem.empty:
        return fig
    pct = round(VARIATION_HEBDO_MAX * 100)
    fig.add_scatter(x=sem.index, y=sem["haut"], mode="lines", line=dict(width=0, color="grey"),
                    showlegend=False, hoverinfo="skip", connectgaps=False)
    fig.add_scatter(x=sem.index, y=sem["bas"], mode="lines", line=dict(width=0, color="grey"),
                    fill="tonexty", fillcolor="rgba(176,124,244,0.18)",
                    name=f"Previous week ±{pct}%", customdata=sem[["haut"]],
                    hovertemplate=f"Previous week ±{pct}%: %{{y:.0f}} – %{{customdata[0]:.0f}} AU"
                                  "<extra></extra>")
    series = [("total", "Total", "#b07cf4", 3)] + [(k, n, col, 1.5) for k, (n, col) in TYPES_CHARGE.items()
                                                   if sem[k].sum() > 0]
    for col, nom, couleur, largeur in series:
        extra = "<br>vs previous week: %{customdata[0]:+.0f}%" if col == "total" else ""
        fig.add_scatter(x=sem.index, y=sem[col], mode="lines+markers", name=nom,
                        line=dict(color=couleur, width=largeur), marker_size=4,
                        customdata=sem[["variation_pct"]],
                        hovertemplate=f"{nom}: <b>%{{y:.0f}} AU</b>{extra}<extra></extra>")
    for masque, nom, couleur, symbole in [
            (sem["total"] > sem["haut"], f"> +{pct}%", "#ff9f1c", "triangle-up"),
            (sem["total"] < sem["bas"], f"< -{pct}%", "#f5d33b", "triangle-down")]:
        x = sem[masque]
        fig.add_scatter(x=x.index, y=x["total"], mode="markers", name=f"{nom} ({len(x)})",
                        marker=dict(color=couleur, symbol=symbole, size=12,
                                    line=dict(color="black", width=1)), hoverinfo="skip")
    fig.update_layout(title=f"{athlete}: weekly load (AU)", yaxis_title="load (AU)",
                      xaxis_title=None, hovermode="x unified")
    return fig


def graphe_monotonie_strain(sem: pd.DataFrame, athlete: str):
    """Monotonie (seuil MONOTONIE_MAX) et strain hebdomadaires, axe des dates partagé."""
    from plotly.subplots import make_subplots
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.08,
                        subplot_titles=("Monotony (mean / SD of daily load)",
                                        "Strain (weekly load × monotony)"))
    if sem.empty:
        return fig
    fig.add_scatter(x=sem.index, y=sem["monotonie"], mode="lines+markers", name="Monotony",
                    line_color="#2ca02c", marker_size=5, row=1, col=1,
                    hovertemplate="Monotony: <b>%{y:.2f}</b><extra></extra>")
    fig.add_hline(y=MONOTONIE_MAX, line_dash="dash", line_color="#ff9f1c", row=1, col=1,
                  annotation_text=f"{MONOTONIE_MAX:g} (risk)", annotation_position="top left")
    fig.add_bar(x=sem.index, y=sem["strain"], name="Strain", marker_color="#b07cf4", row=2, col=1,
                hovertemplate="Strain: <b>%{y:.0f}</b><extra></extra>")
    fig.update_layout(title=f"{athlete}: monotony and strain per week", hovermode="x unified",
                      height=550, showlegend=False)
    fig.update_yaxes(title_text="monotony", rangemode="tozero", row=1, col=1)
    fig.update_yaxes(title_text="strain (AU)", row=2, col=1)
    return fig


def graphe_rpe_attendu(jours: pd.DataFrame, athlete: str, debut=None, fin=None):
    """RPE (ressenti de l'athlète) et Expectation (difficulté prévue par le coach) des séances
    du journal sur l'axe 0-10, séances de glace et autres séparées ; un seul point vert
    quand RPE = Expectation."""
    import plotly.graph_objects as go
    j = jours.assign(date=lambda x: pd.to_datetime(x["date"]))
    if debut is not None:
        j = j[(j["date"] >= debut) & (j["date"] <= fin)]
    fig = go.Figure()
    egal = j["rpe"].notna() & j["attendu"].notna() & (j["rpe"] == j["attendu"])
    for colonne, nom_val, couleur, masque in [("rpe", "RPE", "#1f6fd1", ~egal),
                                              ("attendu", "Expectation", "#f28e2b", ~egal),
                                              ("rpe", "RPE = Expectation", "#2ca02c", egal)]:
        jc = j[masque & j[colonne].notna()]
        for glace, suffixe, symbole in [(True, "ice", "diamond"), (False, "other", "circle-open")]:
            x = jc[jc["glace"] == glace]
            fig.add_scatter(x=x["date"], y=x[colonne], mode="markers",
                            name=f"{nom_val} ({suffixe})", marker_color=couleur,
                            marker_symbol=symbole, marker_size=9 if glace else 7,
                            customdata=x[["nom"]],
                            hovertemplate=f"%{{x|%d/%m/%Y}}<br>{nom_val} %{{y:.0f}}"
                                          "<br>%{customdata[0]}<extra></extra>")
    fig.update_layout(title=f"{athlete}: RPE and Expectation", yaxis_title="0-10",
                      yaxis_range=[0, 10.5], xaxis_title=None, hovermode="closest")
    return fig


def graphe_tours(df: pd.DataFrame, seance_id: int, ecartes: pd.DataFrame | None = None,
                 axe=(8.0, 13.0), titre_seance: pd.DataFrame | None = None):
    """Temps au tour de la séance. ecartes (facultatif, mode édition) : tours non comptés,
    affichés en transparence. En mode édition l'axe reste fixé à `axe` (secondes) : les tours
    hors de cet intervalle sont dessinés sur le bord (temps réel dans l'infobulle) pour rester
    cliquables. titre_seance : lignes de la séance d'où tirer le titre si aucun tour n'est compté."""
    import plotly.graph_objects as go
    d = df[df["seance_id"] == seance_id].sort_values("tour")
    edition = ecartes is not None
    bas, haut = axe[0] + 0.05, axe[1] - 0.05  # sur le bord, mais visibles
    if edition:
        d = d.assign(temps_reel=d["temps"].round(2), temps=d["temps"].clip(bas, haut))
    if len(d):
        fig = _graphe_tours_valides(d)
    else:  # tous les tours décochés en mode édition
        r = titre_seance.iloc[0]
        fig = go.Figure().update_layout(
            title=f"{r['athlete']}: lap times, {r['date']:%d/%m/%Y} (session {r['seance']}, 0 laps)",
            yaxis_title="seconds", xaxis_title="Lap number in session")
    if edition and len(ecartes):
        e = ecartes.sort_values("tour")
        fig.add_scatter(x=e["tour"], y=e["temps"].clip(bas, haut), mode="markers",
                        name="Discarded", marker=dict(color="#b0b4ba", size=8, opacity=0.35),
                        customdata=e[["temps"]],
                        hovertemplate="Lap %{x}<br>%{customdata[0]:.2f} s (discarded)"
                                      "<extra></extra>")
    if edition:
        fig.update_yaxes(range=list(axe))
    return fig


def _graphe_tours_valides(d: pd.DataFrame):
    import plotly.express as px
    titre = (f"{d['athlete'].iloc[0]}: lap times, "
             f"{d['date'].iloc[0]:%d/%m/%Y} (session {d['seance'].iloc[0]}, {len(d)} laps)")
    if "libelle" in d:
        # Une ligne par série (S1, S2...) et, pour les relais, par passage (R1 p1, R1 p2...) :
        # la couleur suit le bloc, le trait ne relie que les tours d'un même libellé.
        d = d.assign(role=d["role_tour"].map(ROLES_EN).fillna(d["role_tour"]))
        survol = {"libelle": True, "role": True}
        if "temps_reel" in d:  # mode édition : temps éventuellement ramené sur le bord de l'axe
            survol.update({"temps": False, "temps_reel": True})
        fig = px.line(d, x="tour", y="temps", color="bloc", line_group="libelle", markers=True,
                      hover_data=survol, labels={**LABELS_EN, "temps_reel": "Time (s)"},
                      title=titre)
    else:
        couleur = "serie" if "serie" in d else None
        fig = px.scatter(d, x="tour", y="temps", color=couleur, labels=LABELS_EN, title=titre)
    fig.update_layout(yaxis_title="seconds", xaxis_title="Lap number in session")
    return fig
