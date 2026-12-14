"""Génère explorateur.html : une page autonome pour explorer les performances.

Usage :
    python explorateur.py chemin/Rundetider.xlsx
    python explorateur.py chemin/Rundetider.xlsx --jours data/brut/jours --sortie explorateur.html

La page s'ouvre par double-clic (aucun serveur, aucun accès Internet) :
  * courbes par semaine et par athlète : nombre de tours et tour le plus rapide ;
  * clic sur un jour : détail de la séance (relais R1 p1..., séries S1...), avec le
    programme prévu si les textes ont été téléchargés (python api.py jours ...).
"""
import argparse
import json
from pathlib import Path

import pandas as pd

import analyse
import config
import programme

MODELE = Path(__file__).with_name("explorateur_modele.html")


def _num(x, nd=2):
    return None if pd.isna(x) else round(float(x), nd)


def preparer(excel: str, jours_dir: str | None) -> dict:
    df = analyse.charger(excel)
    k = analyse.garder_tours_pertinents(df)
    prevus, idx_prog = None, {}
    if jours_dir and Path(jours_dir).is_dir() and any(Path(jours_dir).glob("*.json")):
        prevus = programme.lire_jours(jours_dir)
        k = analyse.reetiqueter(k, programme.sans_relais_prevus(k, prevus))
        idx_prog = programme.index_glace(prevus)
    b = analyse.blocs(k)

    # --- tours détaillés, une entrée par séance -------------------------------------
    kgroupes = dict(tuple(k.groupby("seance_id")))
    tours = {}
    for sid, g in df.sort_values(["seance_id", "tour"]).groupby("seance_id"):
        pos = {t: i for i, t in enumerate(g["tour"])}
        codes, labels, roles = [-1] * len(g), [], []
        kg = kgroupes.get(sid)
        if kg is not None:
            for t, lib, role in zip(kg["tour"], kg["libelle"], kg["role_tour"]):
                i = pos[t]
                if lib not in labels:
                    labels.append(lib)
                codes[i] = labels.index(lib)
                if role != "rapide":
                    roles.append([i, 1 if role == "lancement" else 2])
        tours[int(sid)] = {"t": [round(float(x), 2) for x in g["temps"]],
                           "c": codes, "L": labels, "r": roles}

    # --- séances --------------------------------------------------------------------
    blocs_par_seance = {sid: g for sid, g in b.groupby("seance_id")}
    typ = k.groupby("seance_id")["type_seance"].first()
    tous = df.groupby("seance_id").agg(athlete=("athlete", "first"), date=("date", "first"),
                                       seance=("seance", "first"), lieu=("lieu", "first"),
                                       tous=("temps", "size")).reset_index()
    pert = k.groupby("seance_id")["temps"].agg(["size", "min"])
    seances_par_athlete = {}
    for r in tous.itertuples(index=False):
        sid = int(r.seance_id)
        p = programme.programme_du_jour(idx_prog, r.date, r.seance) if idx_prog else None
        bl = blocs_par_seance.get(sid)
        blocs = [] if bl is None else [
            {"b": x.bloc, "type": x.type_bloc, "passages": None if pd.isna(x.passages) else int(x.passages),
             "tours": int(x.tours), "duree": _num(x.duree_min, 1), "meilleur": _num(x.meilleur),
             "moyenne": _num(x.moyenne)} for x in bl.itertuples(index=False)]
        seances_par_athlete.setdefault(r.athlete, []).append({
            "id": sid, "d": f"{r.date:%Y-%m-%d}", "n": int(r.seance), "lieu": r.lieu,
            "type": typ.get(sid, "aucun tour pertinent"),
            "tours": int(pert["size"].get(sid, 0)), "tousTours": int(r.tous),
            "meilleur": _num(pert["min"].get(sid, float("nan"))),
            "prevu": None if p is None else p["nom"],
            "prog": None if p is None else p["description"],
            "blocs": blocs})

    # --- semaines (lundi), semaines sans séance incluses avec 0 tour ---------------
    def lundi(s):
        return s.dt.to_period("W-SUN").dt.start_time

    athletes = []
    for nom in sorted(df["athlete"].unique()):
        d, kk = df[df["athlete"] == nom], k[k["athlete"] == nom]
        tous_s = d.groupby(lundi(d["date"])).size()
        pert_s = kk.groupby(lundi(kk["date"])).size()
        best_s = kk.groupby(lundi(kk["date"]))["temps"].min()
        semaines = pd.date_range(tous_s.index.min(), tous_s.index.max(), freq="7D")
        athletes.append({
            "nom": nom,
            "semaines": [{"d": f"{w:%Y-%m-%d}", "tours": int(pert_s.get(w, 0)),
                          "tousTours": int(tous_s.get(w, 0)), "meilleur": _num(best_s.get(w, float("nan")))}
                         for w in semaines],
            "seances": sorted(seances_par_athlete.get(nom, []), key=lambda s: (s["d"], s["n"])),
        })
    return {"genere": f"{pd.Timestamp.now():%Y-%m-%d}",
            "fenetre": [config.TEMPS_MIN_PERTINENT, config.TEMPS_MAX_PERTINENT],
            "avecProgramme": prevus is not None, "athletes": athletes, "tours": tours}


def ecrire(donnees: dict, sortie: str):
    js = json.dumps(donnees, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    js = js.replace("</", "<\\/").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    html = MODELE.read_text(encoding="utf-8").replace("__DONNEES__", js)
    Path(sortie).write_text(html, encoding="utf-8")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("excel")
    ap.add_argument("--jours", default="data/brut/jours", help="dossier des programmes (api.py jours)")
    ap.add_argument("--sortie", default="explorateur.html")
    a = ap.parse_args()
    d = preparer(a.excel, a.jours)
    ecrire(d, a.sortie)
    n = sum(len(x["seances"]) for x in d["athletes"])
    print(f"OK -> {a.sortie} ({len(d['athletes'])} athlètes, {n} séances, "
          f"programme prévu : {'oui' if d['avecProgramme'] else 'non'})")
