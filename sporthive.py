"""Récupère les temps au tour depuis les pages publiques Sporthive (MYLAPS).

Pages parcourues (comme un visiteur, avec un navigateur Playwright) :
  * https://sporthive.com/practice/<lieu>?page=N      liste des entraînements de la patinoire
  * https://sporthive.com/practice/<id>/activity      détail d'un entraînement : tours, et
                                                      liste de tous les entraînements de la puce
On lit les données JSON que chaque page charge elle-même.

Athlètes enregistrés : data/athletes.json  [{"nom": "Eline Tveter", "puce": "CW-00700"}, ...]
(puce = code de la puce, ex. CW-00700, ou libellé affiché sur Sporthive, ex. « Tinius »).
Tours récupérés : data/sporthive_tours.csv, au format de l'export « Rundetider »
(Løper, Bane, Dato, Økt, Runde, Totaltid, Rundetid) + Heure (début de la séance) + activite_id.

En ligne de commande :  python sporthive.py      (même chose que le bouton de l'app)
"""
import json
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd

LIEU = 2489                                  # Sonja Henie ishall
SITE = "https://sporthive.com"
DATE_DEBUT_DEFAUT = pd.Timestamp("2024-09-01")  # athlète sans entraînement enregistré
FICHIER_ATHLETES = Path("data/athletes.json")
FICHIER_TOURS = Path("data/sporthive_tours.csv")
COLONNES = ["Løper", "Bane", "Dato", "Økt", "Runde", "Totaltid", "Rundetid", "Heure", "activite_id"]
PAUSE_S = 0.5                                # on ménage le site entre deux pages


# ---------- athlètes enregistrés ----------

def lire_athletes() -> list[dict]:
    if FICHIER_ATHLETES.exists():
        return json.loads(FICHIER_ATHLETES.read_text(encoding="utf-8"))
    return []


def ecrire_athletes(athletes: list[dict]):
    FICHIER_ATHLETES.parent.mkdir(parents=True, exist_ok=True)
    FICHIER_ATHLETES.write_text(json.dumps(athletes, ensure_ascii=False, indent=2), encoding="utf-8")


def ajouter_athlete(nom: str, puce: str) -> bool:
    """Ajoute un athlète (False si cette puce est déjà enregistrée)."""
    nom, puce = nom.strip(), puce.strip()
    if not nom or not puce:
        raise ValueError("Name and chip are both required.")
    athletes = lire_athletes()
    if any(a["puce"].lower() == puce.lower() for a in athletes):
        return False
    athletes.append({"nom": nom, "puce": puce})
    ecrire_athletes(athletes)
    return True


def initialiser_depuis(lapers) -> int:
    """Enregistre les athlètes d'un Excel « Rundetider » (« Nom (PUCE) ») absents de la liste."""
    n = 0
    for l in pd.Series(lapers).dropna().unique():
        nom, _, puce = str(l).rpartition(" (")
        if nom and puce.endswith(")"):
            n += ajouter_athlete(nom, puce[:-1])
    return n


# ---------- tours déjà enregistrés ----------

def lire_tours() -> pd.DataFrame:
    if FICHIER_TOURS.exists():
        return pd.read_csv(FICHIER_TOURS, dtype={"Totaltid": str, "Rundetid": str, "Heure": str})
    return pd.DataFrame(columns=COLONNES)


def derniere_date(brut: pd.DataFrame, athlete: dict):
    """Date du dernier entraînement enregistré pour cet athlète (Excel + Sporthive), ou None."""
    if brut is None or brut.empty:
        return None
    cle = athlete["puce"].lower()
    lignes = brut[brut["Løper"].astype(str).str.lower().str.contains(f"({cle})", regex=False)
                  | (brut["Løper"].astype(str).str.lower().str.strip() == athlete["nom"].lower())]
    d = pd.to_datetime(lignes["Dato"], errors="coerce").max()
    return None if pd.isna(d) else d.normalize()


# ---------- lecture des pages ----------

def _local(us) -> datetime:
    """Horodatage Sporthive « local » (microsecondes) -> heure locale de la patinoire."""
    return datetime(1970, 1, 1) + timedelta(microseconds=int(us))


def _secondes(texte: str) -> float:
    total = 0.0
    for m in str(texte).split(":"):
        total = total * 60 + float(m)
    return total


class Navigateur:
    """Ouvre les pages Sporthive et renvoie les données JSON qu'elles chargent."""

    def __enter__(self):
        from playwright.sync_api import sync_playwright
        self._pw = sync_playwright().start()
        self._nav = self._pw.chromium.launch()
        self.page = self._nav.new_page()
        # images et polices inutiles : pages plus rapides
        self.page.route("**/*.{png,jpg,jpeg,svg,woff,woff2}", lambda r: r.abort())
        return self

    def __exit__(self, *exc):
        self._nav.close()
        self._pw.stop()

    def ouvrir(self, url: str, attendu: str) -> dict:
        """Ouvre `url` ; renvoie {url de donnée: json} une fois chargée la donnée contenant `attendu`."""
        donnees = {}

        def capter(r):
            if "practice-api" in r.url and r.ok:
                try:
                    donnees[r.url] = r.json()
                except Exception:
                    pass
        self.page.on("response", capter)
        try:
            with self.page.expect_response(lambda r: attendu in r.url and "practice-api" in r.url,
                                           timeout=30000):
                self.page.goto(url)
            self.page.wait_for_load_state("networkidle", timeout=15000)
        except Exception:
            pass  # on garde ce qui a été reçu
        finally:
            self.page.remove_listener("response", capter)
        time.sleep(PAUSE_S)
        return donnees

    def liste_lieu(self, n_page: int) -> list[dict]:
        d = self.ouvrir(f"{SITE}/practice/{LIEU}?page={n_page}", f"/locations/{LIEU}/activities")
        return next((v["activities"] for u, v in d.items() if "/activities" in u), [])

    def activite(self, ident: int) -> tuple[dict, dict]:
        """(entête de l'entraînement, séances avec tours)."""
        d = self.ouvrir(f"{SITE}/practice/{ident}/activity", f"/activities/{ident}/sessions")
        tete = d.get(f"https://practice-api.speedhive.com/api/v1/training/activities/{ident}", {})
        seances = d.get(f"https://practice-api.speedhive.com/api/v1/training/activities/{ident}/sessions", {})
        return tete, seances


def _correspond(act: dict, athlete: dict) -> bool:
    p = athlete["puce"].lower()
    return p in {str(act.get("chipCode", "")).lower(), str(act.get("chipLabel", "")).lower()}


def trouver_entrees(nav: Navigateur, athletes: list[dict], depuis: pd.Timestamp, log=print) -> dict:
    """Parcourt la liste de la patinoire (du plus récent au plus ancien) jusqu'à trouver un
    entraînement de chaque athlète ou atteindre `depuis`. Renvoie {puce: id d'entraînement}."""
    trouves, n = {}, 1
    while len(trouves) < len(athletes):
        acts = nav.liste_lieu(n)
        if not acts:
            break
        for a in acts:
            for ath in athletes:
                if ath["puce"] not in trouves and _correspond(a, ath):
                    trouves[ath["puce"]] = a["id"]
        plus_vieux = min(pd.Timestamp(a["startTime"][:10]) for a in acts)
        log(f"Training list page {n} (back to {plus_vieux:%d/%m/%Y}): "
            f"{len(trouves)}/{len(athletes)} athletes found")
        if plus_vieux < depuis:
            break
        n += 1
    return trouves


def lignes_activite(tete: dict, seances: dict, nom: str) -> list[dict]:
    """Tours d'un entraînement au format Rundetider (Økt = n° de séance dans l'entraînement)."""
    puce = tete.get("chipCode") or seances.get("stats", {}).get("chip", {}).get("code", "")
    lieu = (tete.get("location") or {}).get("name", "")
    res = []
    for s in seances.get("sessions", []):
        debut = s.get("dateTimeStart", "")
        for t in s.get("laps", []):
            res.append({
                "Løper": f"{nom} ({puce})", "Bane": lieu, "Dato": debut[:10], "Økt": int(s["id"]),
                "Runde": int(t["nr"]), "Totaltid": t.get("sessionDuration"), "Rundetid": t.get("duration"),
                "Heure": debut[11:19], "activite_id": tete.get("id"),
            })
    return res


def mettre_a_jour(brut_existant: pd.DataFrame | None = None, log=print, progression=None) -> dict:
    """Bouton « Fetch from Sporthive » : pour chaque athlète enregistré, récupère les
    entraînements depuis son dernier entraînement enregistré (Excel + Sporthive) jusqu'à
    aujourd'hui ; sans entraînement enregistré, depuis DATE_DEBUT_DEFAUT.
    Les nouveaux tours sont fusionnés dans data/sporthive_tours.csv (doublons retirés)."""
    from fusion import fusionner
    athletes = lire_athletes()
    if not athletes:
        return {"nouveaux_tours": 0, "entrainements": 0, "message": "No athlete registered."}
    deja = lire_tours()
    tout = pd.concat([x for x in [brut_existant, deja] if x is not None and not x.empty]) \
        if (brut_existant is not None and not brut_existant.empty) or not deja.empty else None
    depuis = {a["puce"]: derniere_date(tout, a) or DATE_DEBUT_DEFAUT for a in athletes}
    connus = set(deja["activite_id"].dropna().astype("int64")) if len(deja) else set()
    aujourdhui = pd.Timestamp(date.today())
    nouvelles, bilan = [], {}
    with Navigateur() as nav:
        entrees = {a["puce"]: a["derniere_activite"] for a in athletes if a.get("derniere_activite")}
        manquants = [a for a in athletes if a["puce"] not in entrees]
        if manquants:
            entrees.update(trouver_entrees(nav, manquants, min(depuis[a["puce"]] for a in manquants), log))
        for i, ath in enumerate(athletes):
            ident = entrees.get(ath["puce"])
            if not ident:
                log(f"{ath['nom']}: no training found on Sporthive for chip {ath['puce']}.")
                bilan[ath["nom"]] = 0
                continue
            tete, seances = nav.activite(ident)
            liste = (tete.get("practiceSessionsDto") or {}).get("locations", [])
            a_lire = [x["id"] for x in liste
                      if depuis[ath["puce"]] <= pd.Timestamp(_local(x["starttimelocal"]).date()) <= aujourdhui
                      and x["id"] not in connus]
            log(f"{ath['nom']}: {len(a_lire)} training(s) since {depuis[ath['puce']]:%d/%m/%Y}")
            if liste:
                ath["derniere_activite"] = liste[0]["id"]  # entrée directe la prochaine fois
            for k, ident_act in enumerate(a_lire, 1):
                t, s = (tete, seances) if ident_act == ident else nav.activite(ident_act)
                nouvelles += lignes_activite(t, s, ath["nom"])
                if progression:
                    progression((i + k / max(len(a_lire), 1)) / len(athletes),
                                f"{ath['nom']}: training {k}/{len(a_lire)}")
            bilan[ath["nom"]] = len(a_lire)
            if progression:
                progression((i + 1) / len(athletes), f"{ath['nom']}: done")
    ecrire_athletes(athletes)
    neuf = pd.DataFrame(nouvelles, columns=COLONNES)
    avant = len(deja)
    fusion = fusionner(deja, neuf)
    FICHIER_TOURS.parent.mkdir(parents=True, exist_ok=True)
    fusion.to_csv(FICHIER_TOURS, index=False)
    return {"nouveaux_tours": len(fusion) - avant, "entrainements": sum(bilan.values()),
            "par_athlete": bilan}


if __name__ == "__main__":
    print(mettre_a_jour())
