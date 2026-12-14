"""Compétitions saisies à la main (data/competitions.json) et performances des athlètes.

Une compétition : {"id", "nom", "debut": "AAAA-MM-JJ", "fin": "AAAA-MM-JJ",
                   "performances": {athlete: [{"distance", "temps", "rang"}]}}
Une performance : {"jour", "distance", "manche" (Heat, QF, Final A...), "temps", "rang"}.
temps : texte saisi (« 42.315 » ou « 1:28.345 ») ; secondes() le convertit."""
import json
import uuid
from pathlib import Path

import pandas as pd

FICHIER = "data/competitions.json"
DISTANCES = ["500m", "1000m", "1500m", "Gender relay", "Mixed relay"]
# manches, dans l'ordre de la compétition (sert aussi au tri)
MANCHES = ["Preliminary", "Heat", "Repechage QF", "QF", "Repechage SF", "SF",
           "Final B", "Final A"]


def trier(perfs: list[dict]) -> list[dict]:
    """Par jour, distance (ordre DISTANCES) puis manche (ordre MANCHES)."""
    def cle(p):
        d, m = p.get("distance"), p.get("manche")
        return (p.get("jour") or "", DISTANCES.index(d) if d in DISTANCES else 99,
                MANCHES.index(m) if m in MANCHES else -1)
    return sorted(perfs, key=cle)


def libelle(p: dict) -> str:
    """« 500m QF 42.315 (#2) »."""
    txt = " ".join(x for x in [p.get("distance"), p.get("manche"), p.get("temps") or "–"] if x)
    return txt + (f" (#{p['rang']})" if p.get("rang") else "")


def lire(fichier=FICHIER) -> list[dict]:
    p = Path(fichier)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else []


def ecrire(comps: list[dict], fichier=FICHIER):
    comps = sorted(comps, key=lambda c: c["debut"])
    Path(fichier).write_text(json.dumps(comps, ensure_ascii=False, indent=1), encoding="utf-8")


def enregistrer(comp: dict, fichier=FICHIER):
    """Ajoute la compétition, ou remplace celle de même id."""
    comp = {**comp, "id": comp.get("id") or uuid.uuid4().hex[:8]}
    ecrire([c for c in lire(fichier) if c["id"] != comp["id"]] + [comp], fichier)


def supprimer(id_comp: str, fichier=FICHIER):
    ecrire([c for c in lire(fichier) if c["id"] != id_comp], fichier)


def secondes(temps) -> float | None:
    """« 42.315 » -> 42.315 ; « 1:28.345 » -> 88.345 ; illisible -> None."""
    try:
        t = str(temps).strip().replace(",", ".")
        if not t:
            return None
        if ":" in t:
            m, s = t.split(":", 1)
            return int(m) * 60 + float(s)
        return float(t)
    except (ValueError, TypeError):
        return None


def jours(comps: list[dict], athlete: str) -> dict:
    """Date (Timestamp) -> {"nom", "perfs"} pour chaque jour couvert par une compétition ;
    perfs = performances de l'athlète courues ce jour-là (« jour » absent = premier jour)."""
    res = {}
    for c in comps:
        debut, fin = pd.Timestamp(c["debut"]), pd.Timestamp(c.get("fin") or c["debut"])
        perfs = (c.get("performances") or {}).get(athlete, [])
        for jour in pd.date_range(debut, max(debut, fin)):
            res[jour] = {"nom": c["nom"],
                         "perfs": trier([p for p in perfs
                                         if pd.Timestamp(p.get("jour") or debut) == jour])}
    return res
