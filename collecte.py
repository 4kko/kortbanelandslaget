"""Collecte d'un programme d'entraînement depuis dagbok.olympiatoppen.no.

La page est une application JavaScript : on utilise un navigateur piloté
(Playwright) pour obtenir le texte rendu. Si vous repérez l'appel d'API JSON
dans l'onglet Réseau du navigateur, remplacez recuperer_texte() par un simple
requests.get(...) : ce sera plus rapide et plus stable.
"""
import re
import sys

import pandas as pd

from config import URL_PROGRAMME


def recuperer_texte(url: str, session_storage: str | None = None) -> str:
    """Retourne le texte visible de la page (après exécution du JavaScript)."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        navigateur = p.chromium.launch()
        contexte = navigateur.new_context(storage_state=session_storage)
        page = contexte.new_page()
        page.goto(url, wait_until="networkidle")
        texte = page.inner_text("body")
        navigateur.close()
    return texte


# Motifs reconnus : "6 x 5 runder", "6x5", "4 × 3 tours", "3 serier à 8 runder"
MOTIFS = [
    re.compile(r"(\d+)\s*[x×]\s*(\d+)", re.I),
    re.compile(r"(\d+)\s*(?:serier|séries|series|sets)\s*(?:à|a|of|med)?\s*(\d+)", re.I),
]


# Blocs en minutes : "8-8-8-6 min stafett" -> 4 blocs de 8, 8, 8 et 6 minutes
BLOCS_MIN = re.compile(r"(\d+(?:\s*-\s*\d+)+)\s*min", re.I)
# Nombre de départs : "2-3 starter" ou "3 starter"
STARTS = re.compile(r"(\d+)(?:\s*-\s*(\d+))?\s*starter?", re.I)


def parser_programme(texte: str) -> pd.DataFrame:
    """Transforme le texte en lignes, une par série ou par bloc.

    Colonnes : serie, nb_tours (séries en tours), duree_min (blocs en minutes).
    """
    lignes = []
    numero = 0
    for ligne in texte.splitlines():
        m = BLOCS_MIN.search(ligne)
        if m:
            for duree in re.split(r"\s*-\s*", m.group(1).strip()):
                numero += 1
                lignes.append({"serie": numero, "nb_tours": None,
                               "duree_min": int(duree), "texte_source": ligne.strip()})
            continue
        for motif in MOTIFS:
            m = motif.search(ligne)
            if m:
                nb_series, nb_tours = int(m.group(1)), int(m.group(2))
                for _ in range(nb_series):
                    numero += 1
                    lignes.append({"serie": numero, "nb_tours": nb_tours,
                                   "duree_min": None, "texte_source": ligne.strip()})
                break
    return pd.DataFrame(lignes, columns=["serie", "nb_tours", "duree_min", "texte_source"])


def parser_seance(texte: str) -> dict:
    """Informations d'une séance à partir du texte du panneau de détail."""
    lignes = [l.strip() for l in texte.splitlines() if l.strip()]
    info = {"programme": parser_programme(texte), "departs_min": None,
            "departs_max": None, "lieu": None, "duree": None, "titre": None}
    for i, l in enumerate(lignes):
        if re.fullmatch(r"\d{1,2}:\d{2}", l) and info["duree"] is None:
            info["duree"] = l
            if i + 1 < len(lignes):
                info["titre"] = lignes[i + 1]
        m = STARTS.search(l)
        if m and info["departs_min"] is None:
            info["departs_min"] = int(m.group(1))
            info["departs_max"] = int(m.group(2) or m.group(1))
            if i + 1 < len(lignes) and not re.search(r"\d", lignes[i + 1]):
                info["lieu"] = lignes[i + 1]
    return info


if __name__ == "__main__":
    import os
    url = sys.argv[1] if len(sys.argv) > 1 else URL_PROGRAMME
    session = "session.json" if os.path.exists("session.json") else None
    texte = recuperer_texte(url, session)
    print(texte[:2000])
    print(parser_seance(texte))
