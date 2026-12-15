"""Tableau de bord : streamlit run app.py (interface en anglais)."""
import os
import threading
from pathlib import Path

import pandas as pd
import streamlit as st

import analyse
import calendrier
import competitions
import olympiatoppen
import sporthive
from collecte import parser_programme, recuperer_texte
from config import FICHIER_EXCEL, URL_PROGRAMME
from programme import lire_jours

# Libellés anglais des colonnes affichées dans les tableaux
COLONNES_EN = {
    "serie": "Set", "nb_tours": "Laps", "duree_min": "Duration (min)", "texte_source": "Source text",
    "seance_id": "Session ID", "athlete": "Athlete", "date": "Date", "bloc": "Block",
    "type_bloc": "Block type", "passages": "Passes", "tours": "Laps",
    "tours_rapides": "Fast laps", "meilleur": "Best lap (s)", "moyenne": "Average (s)",
    "attente_mediane_s": "Median rest (s)", "alerte": "Alert",
    "minutes_realisees": "Minutes done", "minutes_prevues": "Minutes planned",
    "tours_realises": "Laps done", "tours_prevus": "Laps planned",
    "taux_realisation": "Completion rate",
}
TYPES_EN = {"relais": "relay", "serie": "set", "series": "sets", "mixte": "mixed"}


def en_anglais(t: pd.DataFrame) -> pd.DataFrame:
    t = t.copy()
    if "type_bloc" in t:
        t["type_bloc"] = t["type_bloc"].map(TYPES_EN).fillna(t["type_bloc"])
    return t.rename(columns=COLONNES_EN)


@st.cache_data
def charger_jours(dossier: str) -> pd.DataFrame:
    """Journal Olympiatoppen téléchargé (un fichier JSON par jour)."""
    return lire_jours(dossier)


def journaux() -> dict:
    """Dossiers data/brut/jours* téléchargés par api.py : libellé -> chemin.
    « jours_fredrik » -> « Fredrik » ; « jours » (dossier historique) -> « Default »."""
    res = {}
    for d in sorted(Path("data/brut").glob("jours*")):
        if d.is_dir() and any(d.glob("*.json")):
            nom = d.name.removeprefix("jours").strip("_")
            res[nom.replace("_", " ").title() if nom else "Default"] = str(d)
    return res


def _mots(nom: str) -> list[str]:
    import unicodedata
    s = unicodedata.normalize("NFKD", nom).encode("ascii", "ignore").decode().lower()
    return [m for m in s.replace("_", " ").replace("-", " ").split() if m]


def associer_journaux(athletes, logs: dict) -> dict:
    """Athlète des tours -> dossier de SON journal Olympiatoppen, d'après le nom :
    « Fredrik » va avec « Fredrik Pedersen » (tous les mots du journal sont dans le nom de
    l'athlète). Pas de correspondance, ou plusieurs possibles : pas de journal."""
    res = {}
    for a in athletes:
        mots = set(_mots(a))
        trouves = [chemin for libelle, chemin in logs.items()
                   if libelle != "Default" and set(_mots(libelle)) <= mots]
        if len(trouves) == 1:
            res[a] = trouves[0]
    return res


st.set_page_config(page_title="Short track: performance tracking", layout="wide")
st.title("Short track: performance tracking")
haut = st.container()  # athlète + calendrier, remplis une fois les données chargées

with st.sidebar:
    st.header("Data")
    fichier = st.file_uploader("Training Excel file (optional)", type="xlsx",
                               help="Replaces the saved Excel file: it is kept for next time.")
    if fichier and st.session_state.get("excel_enregistre") != fichier.file_id:
        try:
            pd.read_excel(fichier)  # on n'enregistre qu'un fichier lisible
            Path(FICHIER_EXCEL).parent.mkdir(parents=True, exist_ok=True)
            Path(FICHIER_EXCEL).write_bytes(fichier.getvalue())
            st.session_state["excel_enregistre"] = fichier.file_id
            st.cache_data.clear()
            st.success(f"{fichier.name} saved.")
        except Exception as e:
            st.error(f"Could not read the Excel file ({e})")
    brut_excel = None
    try:
        if Path(FICHIER_EXCEL).exists():
            brut_excel = pd.read_excel(FICHIER_EXCEL)
    except Exception as e:
        st.error(f"Could not read the Excel file ({e})")
    if brut_excel is not None and "Løper" in brut_excel and not sporthive.lire_athletes():
        sporthive.initialiser_depuis(brut_excel["Løper"])  # 1re fois : athlètes de l'Excel

    st.subheader("Sporthive")
    athletes = sporthive.lire_athletes()
    st.caption(f"Laps from sporthive.com/practice/{sporthive.LIEU}, for the registered athletes "
               "(from their last recorded training, or from 01/09/2024 if none, until today).")
    if st.button("Fetch from Sporthive", disabled=not athletes, width="stretch"):
        barre = st.progress(0.0, "Starting...")
        with st.status("Fetching from Sporthive...", expanded=True) as etat:
            try:
                res = sporthive.mettre_a_jour(
                    brut_excel, log=st.write,
                    progression=lambda x, txt: barre.progress(min(x, 1.0), txt))
                etat.update(label=f"Done: {res['entrainements']} training(s), "
                                  f"{res['nouveaux_tours']} new laps", state="complete")
            except Exception as e:
                etat.update(label=f"Fetching failed: {e}", state="error")
    with st.expander(f"Registered athletes ({len(athletes)})"):
        for a in athletes:
            st.write(f"{a['nom']} · {a['puce']}")
    with st.form("ajout_athlete", clear_on_submit=True):
        st.markdown("**Add athlete**")
        nom = st.text_input("Name")
        puce = st.text_input("Chip", placeholder="CW-00700, or the name shown on Sporthive")
        if st.form_submit_button("Add athlete", width="stretch"):
            try:
                if sporthive.ajouter_athlete(nom, puce):
                    st.success(f"{nom} added.")
                    st.rerun()
                else:
                    st.warning(f"Chip {puce} is already registered.")
            except ValueError as e:
                st.warning(str(e))

    st.subheader("Training plan")
    suivis = olympiatoppen.lire_athletes()
    url = st.text_input("Training plan URL",
                        URL_PROGRAMME or (olympiatoppen.url_journal(suivis[0]) if suivis else ""))
    if st.button("Fetch training plan"):
        try:
            session = (str(olympiatoppen.FICHIER_SESSION)
                       if olympiatoppen.session_enregistree() else None)
            texte = recuperer_texte(url, session)
            st.session_state["texte"] = texte
            st.session_state["programme"] = parser_programme(texte)
        except Exception as e:  # page protégée, Playwright absent, etc.
            st.error(f"Fetching failed: {e}")
    texte_manuel = st.text_area("... or paste the training plan text",
                                st.session_state.get("texte", ""), height=150)
    if texte_manuel:
        st.session_state["programme"] = parser_programme(texte_manuel)

programme = st.session_state.get("programme", pd.DataFrame(columns=["serie", "nb_tours"]))
if programme.empty:
    st.info("No training plan recognised: charts work, but without splitting into sets.")
else:
    st.subheader("Training plan")
    st.dataframe(en_anglais(programme), hide_index=True)

# Journal Olympiatoppen : téléchargé depuis le panneau latéral, puis choisi
with st.sidebar:
    st.subheader("Olympiatoppen training log")
    if olympiatoppen.session_enregistree():
        st.caption("Logged in. If updating fails, log in again.")
    else:
        st.caption("Log in once: a browser window opens, log in to Olympiatoppen with your "
                   "own account, then **close that window**.")
    o1, o2 = st.columns(2)
    if o1.button("Log in", width="stretch",
                 help="Opens Olympiatoppen in a new window. Close it once logged in."):
        with st.spinner("Log in in the window that just opened, then close it..."):
            try:
                ok = olympiatoppen.se_connecter()
            except Exception as e:
                ok = False
                st.error(f"Could not open the browser ({e})")
        if ok:
            st.success("Logged in.")
        else:
            st.warning("Login not saved: try again.")
    if o2.button("Update logs", width="stretch",
                 disabled=not (suivis and olympiatoppen.session_enregistree()),
                 help="Downloads the new days of every athlete below."):
        barre = st.progress(0.0, "Starting...")
        with st.status("Updating the training logs...", expanded=True) as etat:
            try:
                res = olympiatoppen.mettre_a_jour(
                    log=st.write, progression=lambda x, txt: barre.progress(min(x, 1.0), txt))
                charger_jours.clear()
                etat.update(label=f"Done: {res['jours']} day(s) for {res['athletes']} athlete(s)",
                            state="complete")
            except olympiatoppen.SessionExpiree:
                etat.update(label="Session expired: click **Log in** again.", state="error")
            except Exception as e:
                etat.update(label=f"Updating failed: {e}", state="error")
    with st.expander(f"Followed athletes ({len(suivis)})"):
        for a in suivis:
            l1, l2 = st.columns([3, 1], vertical_alignment="center")
            l1.write(a["nom"])
            if l2.button("✕", key=f"del_ot_{a['id']}", help="Stop following (keeps downloaded days)"):
                olympiatoppen.supprimer_athlete(a["id"])
                st.rerun()
    with st.form("ajout_olympiatoppen", clear_on_submit=True):
        st.markdown("**Follow an athlete**")
        nom_ot = st.text_input("Name", key="nom_ot")
        adresse = st.text_input("Training log address",
                                placeholder="https://dagbok.olympiatoppen.no/trening/...")
        if st.form_submit_button("Follow", width="stretch"):
            try:
                if olympiatoppen.ajouter_athlete(nom_ot, adresse):
                    st.rerun()
                else:
                    st.warning("This athlete is already followed.")
            except ValueError as e:
                st.warning(str(e))

logs = journaux()

# Installé avec le lanceur (dossier « Short track » : app/ + demarrer.py) : bouton pour arrêter
# l'app, plus facile à trouver que la petite fenêtre du lanceur.
if (Path(__file__).resolve().parent.parent / "demarrer.py").exists():
    with st.sidebar:
        st.divider()
        if st.button("⏻ Quit app", width="stretch",
                     help="Stops the dashboard. Open it again with the Short track icon."):
            st.success("The dashboard is stopped. You can close this tab.")
            threading.Timer(1.0, lambda: os._exit(0)).start()  # laisse le message s'afficher
            st.stop()

try:
    df = analyse.charger_tout(brut_excel, sporthive.lire_tours())
except FileNotFoundError:
    st.warning("No lap data yet: upload a training Excel file or click **Fetch from Sporthive** "
               "in the **Data** panel on the left.")
    st.stop()
except Exception as e:
    st.warning(f"Could not read the Excel file ({e})")
    st.stop()

if not programme.empty:  # sur les données complètes (pauses incluses)
    df = analyse.affecter_series(df, programme)

rapport = df.attrs.get("rapport", {})
df_brut = df  # tous les tours, y compris ceux écartés (pour l'édition manuelle)
corrections = analyse.lire_corrections()
# tours rapides 8-12,5 s uniquement, corrections manuelles prioritaires
df = analyse.garder_tours_pertinents(df, corrections=corrections)
st.caption(f"{len(df)} relevant laps kept, {df.attrs['tours_ecartes']} discarded "
           f"(rests, spurious chip laps, outside 8-12.5 s, relay laps more than 1 s "
           f"off the previous lap).")
if rapport.get("lignes_date_invalide"):
    st.warning(f"{rapport['lignes_date_invalide']} rows discarded: invalid date "
               f"({', '.join(rapport['dates_invalides'])}). Please fix them in the Excel file.")

# Chaque athlète avec SON journal (titres Olympiatoppen -> séances similaires)
associes = associer_journaux(sorted(df["athlete"].unique()), logs)


def jours_de(a: str) -> pd.DataFrame | None:
    return charger_jours(associes[a]) if a in associes else None


s = pd.concat([analyse.seances(df[df["athlete"] == a], jours_de(a))
               for a in sorted(df["athlete"].unique())])
with st.sidebar:
    if associes:
        st.caption("Training logs: " + " · ".join(
            f"{a} ← {Path(c).name.removeprefix('jours_').replace('_', ' ').title()}"
            for a, c in associes.items()))
    else:
        st.caption("No training log matches an athlete yet: follow them, then **Update logs**.")
@st.dialog("Competition", width="large")
def dialogue_competition(comp: dict, athlete: str, jour_defaut):
    """Ajout ou modification d'une compétition et des performances de l'athlète affiché."""
    nom = st.text_input("Name", comp.get("nom", ""), placeholder="e.g. World Cup Montreal")
    c1, c2 = st.columns(2)
    debut = c1.date_input("First day", pd.Timestamp(comp.get("debut") or jour_defaut))
    fin_c = c2.date_input("Last day", max(pd.Timestamp(comp.get("fin") or debut).date(), debut),
                          min_value=debut)
    st.markdown(f"**Performances of {athlete}**")
    st.caption("One row per race (several rounds per distance: heat, QF, SF, final...). "
               "Time as 42.315 or 1:28.345. Relays: team time.")
    perfs = competitions.trier((comp.get("performances") or {}).get(athlete, []))
    table = pd.DataFrame({
        "Day": pd.to_datetime(pd.Series([p.get("jour") or comp.get("debut") for p in perfs],
                                        dtype="object")),
        "Distance": pd.Series([p.get("distance") for p in perfs], dtype="object"),
        "Round": pd.Series([p.get("manche") for p in perfs], dtype="object"),
        "Time": pd.Series([p.get("temps", "") for p in perfs], dtype="object"),
        "Rank": pd.Series([p.get("rang") for p in perfs], dtype="Int64")})
    edite = st.data_editor(
        table, num_rows="dynamic", hide_index=True, width="stretch",
        key=f"perfs_{comp.get('id', 'new')}_{athlete}",
        column_config={
            "Day": st.column_config.DateColumn(min_value=debut, max_value=fin_c, default=debut),
            "Distance": st.column_config.SelectboxColumn(options=competitions.DISTANCES,
                                                         required=True),
            "Round": st.column_config.SelectboxColumn(options=competitions.MANCHES),
            "Time": st.column_config.TextColumn(help="42.315 or 1:28.345"),
            "Rank": st.column_config.NumberColumn(min_value=1, step=1, format="%d")})
    edite = edite[edite["Distance"].notna()]
    illisibles = [t for t in edite["Time"] if t and competitions.secondes(t) is None]
    if illisibles:
        st.warning(f"Unreadable time(s): {', '.join(map(str, illisibles))}")
    if st.button("Save", type="primary", disabled=not nom.strip() or bool(illisibles)):
        nouvelles = competitions.trier([
            {"jour": f"{pd.Timestamp(j if pd.notna(j) else debut):%Y-%m-%d}",
             "distance": d, "manche": m if isinstance(m, str) and m else None,
             "temps": (t or "").strip(), "rang": None if pd.isna(r) else int(r)}
            for j, d, m, t, r in zip(edite["Day"], edite["Distance"], edite["Round"],
                                     edite["Time"], edite["Rank"])])
        competitions.enregistrer({**comp, "nom": nom.strip(), "debut": f"{debut:%Y-%m-%d}",
                                  "fin": f"{fin_c:%Y-%m-%d}",
                                  "performances": {**(comp.get("performances") or {}),
                                                   athlete: nouvelles}})
        st.rerun()


with haut:
    athlete = st.selectbox("Athlete", sorted(df["athlete"].unique()))
    jours = jours_de(athlete)  # None : pas de journal Olympiatoppen pour cet athlète
    if jours is None:
        st.info(f"No Olympiatoppen training log for {athlete}: RPE, expectation and training "
                "load are not shown. Follow this athlete in the left panel (**Follow an "
                "athlete**), then click **Update logs**.")
    st.subheader("Calendar")
    par_jour = calendrier.donnees_jours(s, jours, athlete)
    dernier = par_jour[par_jour["nb_tours"].notna()].index.max()
    comps = competitions.lire()
    c1, c2, c3, _ = st.columns([1, 1, 1, 2], vertical_alignment="bottom")
    nb_semaines = c1.number_input("Weeks shown", 1, 52, 4)
    fin = c2.date_input("Up to", dernier if pd.notna(dernier) else pd.Timestamp.today())
    if c3.button("🏆 Add competition", width="stretch"):
        dialogue_competition({}, athlete, fin)
    st.html(calendrier.html_calendrier(par_jour, fin, int(nb_semaines),
                                       competitions.jours(comps, athlete)))
    with st.expander(f"Competitions ({len(comps)})"):
        if not comps:
            st.caption("No competition yet: use **Add competition**.")
        for c in reversed(comps):  # plus récentes en premier
            perfs = competitions.trier((c.get("performances") or {}).get(athlete, []))
            dates = c["debut"] if c.get("fin", c["debut"]) == c["debut"] else f"{c['debut']} → {c['fin']}"
            resultats = " · ".join(competitions.libelle(p) for p in perfs)
            l1, l2, l3 = st.columns([6, 1, 1], vertical_alignment="center")
            l1.markdown(f"**{c['nom']}** · {dates}  \n{resultats or f'No performance for {athlete}'}")
            if l2.button("Edit", key=f"edit_comp_{c['id']}", width="stretch"):
                dialogue_competition(c, athlete, fin)
            if l3.button("Delete", key=f"del_comp_{c['id']}", width="stretch"):
                competitions.supprimer(c["id"])
                st.rerun()
indicateur = st.radio("Indicator", list(analyse.INDICATEURS), horizontal=True,
                      format_func=analyse.INDICATEURS.get)

d = s[s["athlete"] == athlete]
c1, c2, c3 = st.columns(3)
c1.metric("Total laps", f"{int(d['nb_tours'].sum()):,}")
c2.metric("Sessions", len(d))
c3.metric("Average laps per session", f"{d['nb_tours'].mean():.0f}" if len(d) else "–")

st.plotly_chart(analyse.graphe_evolution(s, athlete, indicateur, jours),
                width="stretch")

st.subheader("Training load")
st.caption("Foster session-RPE load = RPE (0-10, from the training log) × duration (min), in "
           "arbitrary units (AU). Ice: time from the start of the first valid lap to the end of "
           "the last one, + 20 min (timed sessions). Gym: 90 min per session. All other "
           "sessions (bike, run, untimed ice...): duration done from the training log, or the "
           "planned one. Every session with an RPE in the training log counts; sessions on the "
           "same day are stacked. "
           "Curve: load summed per week (Monday to Sunday).")
if jours is not None:
    charge = analyse.charge_foster(s, jours, athlete)
    debut = d["date"].min() - pd.Timedelta(days=3) if len(d) else None
    fin_c = min(d["date"].max() + pd.Timedelta(days=3), pd.Timestamp.today()) if len(d) else None
    st.plotly_chart(analyse.graphe_charge_foster(charge, athlete, debut, fin_c), width="stretch")
    hebdo = analyse.charge_hebdo(charge, debut, fin_c)
    st.plotly_chart(analyse.graphe_courbe_ua(hebdo, athlete), width="stretch")
    st.caption("Shaded band: previous week's total load ±15%. Orange ▲ / yellow ▼: weekly load "
               "more than 15% above / below the previous week. Monotony = mean ÷ standard "
               "deviation of the 7 daily loads (days without a session = 0); above 2 = risk. "
               "Strain = weekly load × monotony.")
    st.plotly_chart(analyse.graphe_monotonie_strain(hebdo, athlete), width="stretch")
    with st.expander("RPE vs Expectation"):
        seules_rouges = st.toggle("Red sessions only (competitions excluded)", True)
        j = jours
        if seules_rouges:
            j = j[(j["couleur"] == "red") & ~j["nom"].str.strip().str.lower().eq("konkurranse")]
        st.caption("RPE: load felt by the athlete. Expectation: difficulty planned by the coach. "
                   "Green when RPE = Expectation.")
        st.plotly_chart(analyse.graphe_rpe_attendu(j, athlete, debut, fin_c), width="stretch")
else:
    st.caption(f"Not shown: no Olympiatoppen training log for {athlete}.")

choix = d.set_index("seance_id")
sid = st.selectbox("Session detail", choix.index,
                   format_func=lambda i: f"{choix.loc[i, 'date']:%d/%m/%Y} · session {choix.loc[i, 'seance']} "
                                         f"· {choix.loc[i, 'lieu']} "
                                         f"· {TYPES_EN.get(choix.loc[i, 'type_seance'], choix.loc[i, 'type_seance'])} "
                                         f"· {choix.loc[i, 'nb_tours']} laps")
def _fin_edition(sid, sauver=None):
    """Quitte le mode édition ; sauver = {clé: valide ou None (= automatique)} à enregistrer."""
    if sauver is not None:
        for k, v in sauver.items():
            if v is None:
                corrections.pop(k, None)
            else:
                corrections[k] = v
        analyse.ecrire_corrections(corrections)
    st.session_state["edition"] = False
    st.session_state.pop(f"brouillon_{sid}", None)
    st.rerun()  # page entière : indicateurs et fatigue stat recalculés


@st.fragment  # cliquer sur le graphe ou cocher une case ne relance que ce bloc (rapide)
def detail_seance(sid):
    if not st.session_state.get("edition"):
        st.plotly_chart(analyse.graphe_tours(df, sid), width="stretch", key=f"tours_{sid}_vue")
        if st.button("✏️ Edit laps of this session"):
            st.session_state["edition"] = True
            st.rerun(scope="fragment")
        return

    # Mode édition : brouillon {tour: valide} modifié par clic sur le graphe ou dans le tableau,
    # enregistré seulement avec « Save ».
    tous = df_brut[df_brut["seance_id"] == sid].sort_values("tour")
    cles = dict(zip(tous["tour"], (analyse.cle_tour(a, d, s, t) for a, d, s, t in
                    zip(tous["athlete"], tous["date"], tous["seance"], tous["tour"]))))
    auto = set(analyse.garder_tours_pertinents(tous)["tour"])          # sans corrections
    nom_b, nom_v = f"brouillon_{sid}", f"version_{sid}"
    if nom_b not in st.session_state:
        actuel = set(df.loc[df["seance_id"] == sid, "tour"])           # avec corrections
        st.session_state[nom_b] = {t: t in actuel for t in tous["tour"]}
    brouillon = st.session_state[nom_b]
    version = st.session_state.setdefault(nom_v, 0)

    # tours comptés d'après le brouillon (chaque tour forcé à sa valeur)
    k = analyse.garder_tours_pertinents(tous, corrections={cles[t]: v for t, v in brouillon.items()})
    ecartes = tous[~tous["tour"].isin(k["tour"])]
    st.caption("**Click a lap on the chart** to count it or not (faded = not counted), "
               "or use the **Valid** column below, then **Save**. "
               "Manual choices override the automatic filters (8-12.5 s window, relay gaps).")
    # la clé change à chaque modification : graphe redessiné, sélection effacée
    evt = st.plotly_chart(analyse.graphe_tours(k, sid, ecartes, titre_seance=tous), width="stretch",
                          key=f"tours_{sid}_edition_{version}", on_select="rerun",
                          selection_mode="points")
    tours_cliques = {int(p["x"]) for p in (evt.selection.points if evt else []) if "x" in p}
    if tours_cliques:
        for t in tours_cliques & set(brouillon):
            brouillon[t] = not brouillon[t]
        st.session_state[nom_v] = version + 1
        st.rerun(scope="fragment")

    table = pd.DataFrame({
        "Lap": tous["tour"].to_numpy(), "Time (s)": tous["temps"].round(2).to_numpy(),
        "Automatic": ["valid" if t in auto else "discarded" for t in tous["tour"]],
        "Manual": ["yes" if brouillon[t] != (t in auto) else "" for t in tous["tour"]],
        "Valid": [brouillon[t] for t in tous["tour"]]})
    edite = st.data_editor(table, hide_index=True, width="stretch", key=f"edit_{sid}_{version}",
                           disabled=["Lap", "Time (s)", "Automatic", "Manual"])
    changes = {int(t): bool(v) for t, v in zip(edite["Lap"], edite["Valid"]) if bool(v) != brouillon[t]}
    if changes:
        brouillon.update(changes)
        st.session_state[nom_v] = version + 1
        st.rerun(scope="fragment")

    b1, b2, b3 = st.columns(3)
    if b1.button("Save", type="primary", width="stretch"):
        # seuls les choix différents de l'automatique sont enregistrés
        _fin_edition(sid, {cles[t]: (None if v == (t in auto) else v) for t, v in brouillon.items()})
    if b2.button("Reset to automatic", width="stretch"):
        _fin_edition(sid, {cles[t]: None for t in brouillon})
    if b3.button("Cancel", width="stretch"):
        _fin_edition(sid)


detail_seance(sid)

if not programme.empty:
    st.subheader("Planned vs done")
    st.dataframe(en_anglais(analyse.comparer_au_programme(df[df["athlete"] == athlete], programme)),
                 hide_index=True)
