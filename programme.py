"""Lecture du programme prévu (texte Olympiatoppen) et comparaison avec ce qui est
détecté dans l'Excel de chronométrage.

Les fichiers viennent de : python api.py jours <id> <début> <fin>
(un fichier par jour dans data/brut/jours/, réponse de /api/WorkoutSessions/<id>?date=...).
"""
import json
import re
import zipfile
from pathlib import Path

import pandas as pd

TOLERANCE_DUREE_MIN = 1.5   # écart accepté entre durée prévue et durée détectée d'un relais


ID_RESSENTI = 1   # sessionMetrics id 1 = « Opplevd belastning » (charge ressentie, 1-10)
# icônes Olympiatoppen des séances de musculation
ICONES_MUSCU = {"hypertrofi.png", "maksstyrke.png", "eksplosivstyrke.png", "utholdendestyrke.png"}


def _valeur(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _construire(fichiers_json) -> pd.DataFrame:
    lignes = []
    for contenu in fichiers_json:
        for s in contenu.get("workoutSessions", []):
            # difficulté prévue par le coach (plannedExertion) et ressenti de l'athlète (RPE)
            prevue = (s.get("plannedExertion") or {}).get("value")
            rpe = next((m.get("value") for m in s.get("sessionMetrics") or []
                        if m.get("id") == ID_RESSENTI), None)
            lignes.append({
                "attendu": _valeur(prevue), "rpe": _valeur(rpe),
                "faite": bool(s.get("isDone")),
                "date": pd.to_datetime(s["date"]), "id_seance": s.get("id"), "nom": s.get("name") or "",
                "ordre": s.get("order") if s.get("order") is not None else 0,
                "description": (s.get("description") or "").strip(),
                "duree_prevue_min": s.get("plannedDuration"), "duree_min": s.get("duration"),
                "icone": s.get("activityIcon") or "", "zone_prevue": s.get("plannedMaxIZone"),
                "glace": (s.get("activityIcon") or "").startswith("skoyterkortbane"),
                "muscu": (s.get("activityIcon") or "") in ICONES_MUSCU,
                "annulee": bool(s.get("isSkipped")),
                "couleur": s.get("color"),  # couleur choisie dans le journal (« red » = séance clé)
            })
    return pd.DataFrame(lignes, columns=["date", "id_seance", "nom", "ordre", "description",
                                         "duree_prevue_min", "duree_min", "icone", "zone_prevue", "glace", "muscu",
                                         "annulee",
                                         "attendu", "rpe", "faite", "couleur"])


def lire_jours(dossier: str = "data/brut/jours") -> pd.DataFrame:
    """Une ligne par séance prévue : date, nom, texte, durée, type d'activité."""
    return _construire(json.loads(f.read_text(encoding="utf-8"))
                       for f in sorted(Path(dossier).glob("*.json")))


def lire_jours_zip(fichier) -> pd.DataFrame:
    """Même chose depuis une archive .zip de fichiers jour (chemin ou fichier ouvert)."""
    with zipfile.ZipFile(fichier) as z:
        noms = sorted(n for n in z.namelist() if n.endswith(".json"))
        return _construire(json.loads(z.read(n).decode("utf-8")) for n in noms)


def parser_description(texte: str) -> list[dict]:
    """Texte libre -> éléments prévus. Chaque élément :
    {type: relais|stigning|sirkling|serie|start, n, duree_min, tours, texte}.

    Reconnu (exemples réels) :
      '4x6 min stafett'        4 relais de 6 min
      '8-8-8-6 min stafett'    4 relais de 8, 8, 8 et 6 min
      '3x Stigning i mellom'   3 accélérations entre les relais
      '3x4r sirkling til slutt' 3 x 4 tours de sirkling à la fin   (r = tours)
      '5x2r'                   5 séries de 2 tours
      '2-3 starter'            2 à 3 départs
    Les lignes non reconnues sont gardées avec type 'autre' (rien n'est inventé).
    """
    elements = []
    for brut in texte.replace("×", "x").splitlines():
        ligne = brut.strip()
        bas = ligne.lower()
        if not ligne:
            continue
        relais = bool(re.search(r"stafett|relay", bas))
        m = re.search(r"(\d+(?:\s*-\s*\d+)+)\s*min", bas)
        if m and relais:
            for d in re.split(r"\s*-\s*", m.group(1)):
                elements.append({"type": "relais", "n": 1, "duree_min": float(d),
                                 "tours": None, "texte": ligne})
            continue
        m = re.search(r"(\d+)\s*x\s*(\d+)\s*min", bas)
        if m and relais:
            elements.append({"type": "relais", "n": int(m.group(1)),
                             "duree_min": float(m.group(2)), "tours": None, "texte": ligne})
            continue
        if "stigning" in bas:
            m = re.match(r"\s*(\d+)\s*x", bas)
            elements.append({"type": "stigning", "n": int(m.group(1)) if m else 1,
                             "duree_min": None, "tours": None, "texte": ligne})
            continue
        m = re.search(r"(\d+)\s*x\s*(\d+)\s*r\b", bas)
        if m:
            elements.append({"type": "sirkling" if "sirkling" in bas else "serie",
                             "n": int(m.group(1)), "duree_min": None,
                             "tours": int(m.group(2)), "texte": ligne})
            continue
        m = re.search(r"(\d+)(?:\s*-\s*(\d+))?\s*starter?\b", bas)
        if m:
            elements.append({"type": "start", "n": int(m.group(2) or m.group(1)),
                             "duree_min": None, "tours": None, "texte": ligne})
            continue
        elements.append({"type": "autre", "n": None, "duree_min": None,
                         "tours": None, "texte": ligne})
    return elements


def elements_du_jour(nom: str, description: str) -> list[dict]:
    """Éléments prévus d'après le NOM et la description (le nom porte parfois le programme :
    « 3x10 min stafett » avec la description « Med junior »). Doublons exacts retirés."""
    vus, res = set(), []
    for e in parser_description(nom or "") + parser_description(description or ""):
        cle = (e["type"], e["n"], e["duree_min"], e["tours"])
        if e["type"] != "autre" and cle in vus:
            continue
        vus.add(cle)
        res.append(e)
    return res


def index_glace(jours: pd.DataFrame) -> dict:
    """(date, n° de séance de glace du jour) -> ligne Olympiatoppen."""
    g = jours[jours["glace"] & ~jours["annulee"]].sort_values(["date", "ordre"])
    g = g.assign(rang=g.groupby("date").cumcount() + 1)
    return {(r["date"], r["rang"]): r for _, r in g.iterrows()}


def programme_du_jour(idx: dict, date, seance: int):
    """Programme prévu pour la séance n° `seance` du jour (None si introuvable)."""
    p = idx.get((pd.Timestamp(date), int(seance)))
    if p is None:
        return None
    return {"nom": p["nom"], "description": p["description"],
            "duree_prevue_min": p["duree_prevue_min"],
            "elements": elements_du_jour(p["nom"], p["description"])}


def sans_relais_prevus(k: pd.DataFrame, jours: pd.DataFrame) -> set:
    """Identifiants des séances de l'Excel dont le programme est connu et ne prévoit
    aucun relais : l'étiquetage les classe alors en séries seulement."""
    idx = index_glace(jours)
    res = set()
    for sid, date, seance in k.drop_duplicates("seance_id")[["seance_id", "date", "seance"]].itertuples(index=False):
        p = idx.get((date, seance))
        if p is not None and not any(e["type"] == "relais" for e in elements_du_jour(p["nom"], p["description"])):
            res.add(sid)
    return res


def controle(blocs: pd.DataFrame, jours: pd.DataFrame) -> pd.DataFrame:
    """Compare, pour chaque séance de l'Excel, le prévu et le détecté.

    blocs : résultat de analyse.blocs() (colonnes seance_id, athlete, date, bloc,
            type_bloc, duree_min...). La séance Excel n°k d'un jour est rapprochée de
            la k-ième séance de glace du jour dans Olympiatoppen (tri par 'ordre').
    """
    glace = jours[jours["glace"] & ~jours["annulee"]].sort_values(["date", "ordre"])
    glace = glace.assign(rang=glace.groupby("date").cumcount() + 1)
    if "seance" not in blocs:
        blocs = blocs.assign(seance=1)
    lignes = []
    for (sid, ath, date, seance), g in blocs.groupby(["seance_id", "athlete", "date", "seance"]):
        p = glace[(glace["date"] == date) & (glace["rang"] == seance)]
        ligne = {"seance_id": sid, "athlete": ath, "date": date, "seance": seance}
        if p.empty:
            lignes.append({**ligne, "statut": "programme introuvable"})
            continue
        p = p.iloc[0]
        el = elements_du_jour(p["nom"], p["description"])
        rel_prevus = [e["duree_min"] for e in el if e["type"] == "relais" for _ in range(e["n"])]
        autres = sum(e["n"] for e in el if e["type"] in ("stigning", "sirkling", "serie", "start"))
        rel_det = g[g["type_bloc"] == "relais"]["duree_min"].tolist()
        ser_det = int((g["type_bloc"] == "serie").sum())
        ok_nb = len(rel_prevus) == len(rel_det)
        ecarts = ([abs(a - b) for a, b in zip(rel_prevus, rel_det)] if ok_nb else [])
        ok_duree = ok_nb and all(e <= TOLERANCE_DUREE_MIN for e in ecarts)
        lignes.append({
            **ligne, "nom_prevu": p["nom"], "programme": p["description"],
            "relais_prevus": len(rel_prevus), "relais_detectes": len(rel_det),
            "durees_prevues_min": rel_prevus, "durees_detectees_min": [round(x, 1) for x in rel_det],
            "series_prevues": autres, "series_detectees": ser_det,
            "statut": ("ok" if ok_duree else "nombre de relais différent" if not ok_nb
                       else "durée d'un relais hors tolérance"),
        })
    return pd.DataFrame(lignes)
