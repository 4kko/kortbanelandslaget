"""Calendrier (une semaine par ligne) avec, pour chaque jour, un petit graphe en bâtons :
nombre de tours, meilleur tour, charge prévue (Expectation) et RPE."""
from html import escape

import pandas as pd

from competitions import libelle

# bâton : (colonne, libellé court, libellé complet, couleur)
BATONS = [("nb_tours", "Laps", "Laps of the day", "#2ca9a1"),
          ("meilleur", "Best", "Best lap (s)", "#b07aa1"),
          ("attendu", "Exp", "Expectation (planned load)", "#f28e2b"),
          ("rpe", "RPE", "RPE", "#1f6fd1")]
MEILLEUR_AXE = (8.0, 13.0)  # bâton « meilleur tour » : plein à 8 s, vide à 13 s
JOURS_EN = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
# abréviations dans les cases du calendrier (le libellé complet est dans l'infobulle)
ABREV = {"Gender relay": "Relay", "Mixed relay": "Mixed", "Preliminary": "Prel", "Heat": "H",
         "Repechage QF": "Rep QF", "Repechage SF": "Rep SF", "Final A": "FA", "Final B": "FB"}


def donnees_jours(s: pd.DataFrame, journal: pd.DataFrame | None, athlete: str) -> pd.DataFrame:
    """Une ligne par jour : nb_tours (somme des séances), meilleur (min), seances,
    attendu et rpe (max des séances de glace non annulées du journal, compétitions exclues)."""
    d = s[s["athlete"] == athlete].assign(jour=lambda x: pd.to_datetime(x["date"]).dt.normalize())
    res = d.groupby("jour").agg(nb_tours=("nb_tours", "sum"), meilleur=("meilleur", "min"),
                                seances=("nb_tours", "size"))
    if journal is not None and len(journal):
        j = journal[journal["glace"] & ~journal["annulee"]
                    & ~journal["nom"].str.strip().str.lower().eq("konkurranse")]
        j = j.assign(jour=pd.to_datetime(j["date"]).dt.normalize())
        res = res.join(j.groupby("jour")[["attendu", "rpe"]].max(), how="outer")
    for c in ["attendu", "rpe"]:
        if c not in res:
            res[c] = float("nan")
    return res


def _hauteur(col: str, v: float, max_tours: float) -> float:
    """Hauteur relative (0-1) du bâton."""
    if pd.isna(v):
        return 0.0
    if col == "nb_tours":
        return v / max_tours if max_tours else 0.0
    if col == "meilleur":
        bas, haut = MEILLEUR_AXE
        return min(max((haut - v) / (haut - bas), 0.05), 1.0)
    return min(v / 10, 1.0)


def _texte(col: str, v: float) -> str:
    if pd.isna(v):
        return ""
    return f"{v:.2f}" if col == "meilleur" else f"{v:.0f}"


def _batons_jour(ligne, max_tours: float) -> str:
    """Petit graphe en bâtons en HTML/CSS (st.html retire le SVG)."""
    if ligne is None:
        return ""
    cols = []
    for col, court, complet, couleur in BATONS:
        v = ligne.get(col)
        txt = _texte(col, v)
        h = _hauteur(col, v, max_tours) * 78  # place laissée à la valeur au-dessus
        cols.append(f'<div class="col" title="{escape(complet)}: {txt or "–"}">'
                    f'<div class="zone"><div class="val">{txt}</div>'
                    f'<div class="bar" style="height:{h:.0f}%;background:{couleur}"></div></div>'
                    f'<div class="lab">{court}</div></div>')
    return f'<div class="batons">{"".join(cols)}</div>'


def _competition(c: dict | None) -> str:
    """Nom de la compétition et performances du jour (cellule en rouge)."""
    if not c:
        return ""
    lignes = [f'<div class="cnom">🏆 {escape(c["nom"])}</div>']
    for p in c["perfs"]:
        rang = f' <span class="rang">#{p["rang"]}</span>' if p.get("rang") else ""
        course = " ".join(x for x in [ABREV.get(p["distance"], p["distance"]),
                                      ABREV.get(p.get("manche"), p.get("manche"))] if x)
        lignes.append(f'<div class="perf" title="{escape(libelle(p))}">'
                      f'<span>{escape(course)}</span>'
                      f'<b>{escape(p.get("temps") or "–")}{rang}</b></div>')
    return "".join(lignes)


def html_calendrier(jours: pd.DataFrame, fin: pd.Timestamp, nb_semaines: int,
                    competitions: dict | None = None) -> str:
    """Calendrier des nb_semaines semaines (lundi-dimanche) se terminant par celle de `fin`.
    competitions : date -> {"nom", "perfs"} (competitions.jours) ; ces jours sont en rouge."""
    competitions = competitions or {}
    fin = pd.Timestamp(fin).normalize()
    lundi_fin = fin - pd.Timedelta(days=fin.weekday())
    debut = lundi_fin - pd.Timedelta(weeks=nb_semaines - 1)
    periode = jours[(jours.index >= debut) & (jours.index < lundi_fin + pd.Timedelta(days=7))]
    max_tours = periode["nb_tours"].max() if len(periode) else 0
    max_tours = 0 if pd.isna(max_tours) else max_tours

    css = """<style>
.cal{width:100%;border-collapse:separate;border-spacing:4px;table-layout:fixed;font-size:12px}
.cal th{font-weight:600;opacity:.7;text-align:left;padding:0 6px}
.cal td{vertical-align:top;background:rgba(128,128,128,.10);border-radius:8px;padding:5px 6px}
.cal td.sem{background:rgba(128,128,128,.16);width:150px}
.cal td.vide{opacity:.45}
.cal td.comp{background:rgba(220,45,45,.38)}
.cal .cnom{font-weight:600;font-size:11px;margin:2px 0;overflow:hidden;text-overflow:ellipsis;
  white-space:nowrap}
.cal .perf{display:flex;justify-content:space-between;font-size:11px;gap:4px}
.cal .rang{opacity:.75;font-weight:400}
.cal .num{font-size:15px;font-weight:600}
.cal .mois{opacity:.6;margin-left:4px}
.cal .sn{font-size:18px;font-weight:700}
.cal .res{display:flex;justify-content:space-between;opacity:.85}
.cal .batons{display:flex;gap:3px;margin-top:4px}
.cal .col{flex:1;min-width:0;text-align:center}
.cal .zone{height:58px;display:flex;flex-direction:column;justify-content:flex-end;
  border-bottom:1px solid rgba(128,128,128,.4)}
.cal .bar{border-radius:2px 2px 0 0;min-height:0}
.cal .val{font-size:10px;line-height:12px;white-space:nowrap;overflow:hidden}
.cal .lab{font-size:9px;opacity:.6;margin-top:1px}
.cal-leg{display:flex;gap:14px;font-size:12px;margin:2px 0 4px 4px;flex-wrap:wrap}
.cal-leg span::before{content:"";display:inline-block;width:10px;height:10px;border-radius:2px;
  margin-right:5px;background:var(--c);vertical-align:-1px}
</style>"""
    leg = "".join(f'<span style="--c:{c}">{escape(n)}</span>' for _, _, n, c in BATONS)
    leg += ('<span style="--c:transparent;opacity:.7">Bar heights: laps vs the busiest day shown; '
            'best lap full at 8 s, empty at 13 s; Expectation and RPE out of 10</span>')
    lignes = ["<tr><th></th>" + "".join(f"<th>{j}</th>" for j in JOURS_EN) + "</tr>"]
    for k in range(nb_semaines):
        lundi = debut + pd.Timedelta(weeks=k)
        sem = periode[(periode.index >= lundi) & (periode.index < lundi + pd.Timedelta(days=7))]
        tours = sem["nb_tours"].sum()
        best, rpe = sem["meilleur"].min(), sem["rpe"].mean()
        best_txt = "–" if pd.isna(best) else f"{best:.2f}"
        rpe_txt = "–" if pd.isna(rpe) else f"{rpe:.1f}"
        resume = (f'<div class="sn">{lundi.isocalendar().week}</div>'
                  f'<div class="res"><span>Laps</span><b>{tours:.0f}</b></div>'
                  f'<div class="res"><span>Ice sessions</span><b>{sem["seances"].sum():.0f}</b></div>'
                  f'<div class="res"><span>Best lap</span><b>{best_txt}</b></div>'
                  f'<div class="res"><span>Avg RPE</span><b>{rpe_txt}</b></div>')
        cellules = [f'<td class="sem">{resume}</td>']
        for i in range(7):
            jour = lundi + pd.Timedelta(days=i)
            ligne = periode.loc[jour] if jour in periode.index else None
            mois = f'<span class="mois">{jour:%b}</span>' if jour.day == 1 or (k == 0 and i == 0) else ""
            comp = competitions.get(jour)
            classe = ' class="comp"' if comp else ("" if ligne is not None else ' class="vide"')
            cellules.append(f'<td{classe}><span class="num">{jour.day}</span>{mois}'
                            f'{_competition(comp)}{_batons_jour(ligne, max_tours)}</td>')
        lignes.append("<tr>" + "".join(cellules) + "</tr>")
    return f'{css}<div class="cal-leg">{leg}</div><table class="cal">{"".join(lignes)}</table>'
