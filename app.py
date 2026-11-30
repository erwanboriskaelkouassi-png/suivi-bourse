from io import StringIO

import numpy as np
import pandas as pd
import requests
import streamlit as st
import yfinance as yf

st.set_page_config(page_title="Suivi des cours", layout="wide")
st.title("Suivi des cours de bourse")

# --- 0. Listes d'actions prêtes à l'emploi ---
# Sélection de grandes valeurs (ce ne sont pas les indices complets)
FRANCE = {
    "AIR.PA": "Airbus",
    "AI.PA": "Air Liquide",
    "BNP.PA": "BNP Paribas",
    "CS.PA": "AXA",
    "DG.PA": "Vinci",
    "EL.PA": "EssilorLuxottica",
    "GLE.PA": "Société Générale",
    "KER.PA": "Kering",
    "MC.PA": "LVMH",
    "OR.PA": "L'Oréal",
    "RMS.PA": "Hermès",
    "SAF.PA": "Safran",
    "SAN.PA": "Sanofi",
    "SU.PA": "Schneider Electric",
    "TTE.PA": "TotalEnergies",
    "ORA.PA": "Orange",
    "RNO.PA": "Renault",
    "CAP.PA": "Capgemini",
    "DSY.PA": "Dassault Systèmes",
    "ACA.PA": "Crédit Agricole",
}
ALLEMAGNE = {
    "SAP.DE": "SAP",
    "SIE.DE": "Siemens",
    "ALV.DE": "Allianz",
    "DTE.DE": "Deutsche Telekom",
    "MBG.DE": "Mercedes-Benz",
    "BMW.DE": "BMW",
    "VOW3.DE": "Volkswagen",
    "BAS.DE": "BASF",
    "ADS.DE": "Adidas",
    "IFX.DE": "Infineon",
    "DBK.DE": "Deutsche Bank",
    "MUV2.DE": "Munich Re",
    "BAYN.DE": "Bayer",
    "RWE.DE": "RWE",
}


@st.cache_data(ttl=86400)  # la liste du S&P 500 est rechargée une fois par jour
def charger_sp500():
    """Récupère la liste du S&P 500 sur Wikipédia (ticker -> nom)."""
    try:
        url = "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies"
        page = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=15)
        tableau = pd.read_html(StringIO(page.text))[0]
        # Yahoo écrit BRK-B là où Wikipédia écrit BRK.B
        tableau["Symbol"] = tableau["Symbol"].str.replace(".", "-", regex=False)
        return dict(zip(tableau["Symbol"], tableau["Security"]))
    except Exception:
        return {}


def chercher(nom):
    """Cherche des actions par nom sur Yahoo Finance (ticker -> (nom, bourse))."""
    try:
        resultats = yf.Search(nom, max_results=10).quotes
    except Exception:
        return {}
    trouves = {}
    for r in resultats:
        if r.get("quoteType") == "EQUITY":
            nom_complet = r.get("longname") or r.get("shortname") or r["symbol"]
            trouves[r["symbol"]] = (nom_complet, r.get("exchDisp", ""))
    return trouves


def ajouter(trouves):
    """Ajoute l'action choisie dans les résultats à la sélection."""
    ticker = st.session_state.resultat
    if ticker not in st.session_state.selection:
        st.session_state.selection = st.session_state.selection + [ticker]
    st.session_state.etiquettes[ticker] = trouves[ticker][0]


if "selection" not in st.session_state:
    st.session_state.selection = ["AAPL", "MSFT", "MC.PA"]
if "etiquettes" not in st.session_state:
    st.session_state.etiquettes = {}

catalogue = {
    **charger_sp500(),
    **FRANCE,
    **ALLEMAGNE,
    **st.session_state.etiquettes,
}
for t in st.session_state.selection:
    catalogue.setdefault(t, t)

# --- 1. Ce que choisit l'utilisateur ---
st.sidebar.header("Choisir des actions")

requete = st.sidebar.text_input("Rechercher une entreprise (ex : Airbus, Nvidia)")
if requete:
    trouves = chercher(requete)
    if trouves:
        st.sidebar.selectbox(
            "Résultats",
            list(trouves),
            format_func=lambda t: f"{trouves[t][0]} ({t}, {trouves[t][1]})",
            key="resultat",
        )
        st.sidebar.button(
            "Ajouter à ma sélection", on_click=ajouter, args=(trouves,)
        )
    else:
        st.sidebar.warning("Aucun résultat. Essaie un autre nom.")

st.sidebar.multiselect(
    "Mes actions",
    options=sorted(catalogue),
    format_func=lambda t: f"{catalogue[t]} ({t})" if catalogue[t] != t else t,
    key="selection",
)
periode = st.sidebar.selectbox("Période", ["1mo", "3mo", "6mo", "1y", "5y"], index=2)
tickers = st.session_state.selection

if not tickers:
    st.info("Choisis au moins une action dans le menu de gauche.")
    st.stop()


# --- 2. Téléchargement des données ---
@st.cache_data(ttl=300)  # on garde les données 5 minutes pour ne pas surcharger l'API
def charger_cours(tickers, periode):
    donnees = yf.download(tickers, period=periode, auto_adjust=True, progress=False)
    return donnees["Close"]


cours = charger_cours(tickers, periode)
if isinstance(cours, pd.Series):  # cas d'un seul ticker sur certaines versions
    cours = cours.to_frame(tickers[0])
cours = cours.dropna(how="all")

if cours.empty:
    st.error("Aucune donnée trouvée pour cette sélection.")
    st.stop()

# --- 3. Calculs statistiques ---
rendements = cours.pct_change().dropna(how="all")  # variation quotidienne en %
resume = pd.DataFrame(
    {
        "Dernier cours": cours.iloc[-1],
        "Variation du jour (%)": rendements.iloc[-1] * 100,
        # 252 = nombre de jours de bourse par an
        "Volatilité annualisée (%)": rendements.std() * (252**0.5) * 100,
    }
)
resume.insert(0, "Entreprise", [catalogue.get(t, t) for t in resume.index])

# --- 4. Affichage ---
st.subheader("Résumé")
st.dataframe(resume.round(2), use_container_width=True)

st.subheader("Comparaison (base 100 au début de la période)")
st.line_chart(cours.div(cours.bfill().iloc[0]).mul(100))

st.subheader("Détail d'une action")
choix = st.selectbox(
    "Action",
    list(cours.columns),
    format_func=lambda t: f"{catalogue.get(t, t)} ({t})",
)
jours = st.slider("Moyenne mobile (jours)", 5, 100, 20)
detail = pd.DataFrame(
    {
        "Cours": cours[choix],
        f"Moyenne mobile {jours}j": cours[choix].rolling(jours).mean(),
    }
)
st.line_chart(detail)

# --- 5. Corrélation entre les actions ---
st.subheader("Corrélation des rendements")
if cours.shape[1] >= 2:
    st.dataframe(rendements.corr().round(2), use_container_width=True)
    st.caption("1 = les deux actions évoluent ensemble, 0 = aucun lien, -1 = sens opposés.")
else:
    st.info("Choisis au moins deux actions pour voir leur corrélation.")

# --- 6. Bêta par rapport à un indice (régression linéaire) ---
st.subheader("Bêta par rapport à un indice")
INDICES = {
    "S&P 500": "^GSPC",
    "CAC 40": "^FCHI",
    "DAX": "^GDAXI",
    "NASDAQ 100": "^NDX",
}
nom_indice = st.selectbox("Indice de référence", list(INDICES))


@st.cache_data(ttl=300)
def charger_indice(symbole, periode):
    donnees = yf.download(symbole, period=periode, auto_adjust=True, progress=False)
    prix = donnees["Close"]
    if isinstance(prix, pd.DataFrame):  # selon la version de yfinance
        prix = prix.iloc[:, 0]
    return prix


rendements_indice = charger_indice(INDICES[nom_indice], periode).pct_change()

lignes = []
paires_par_action = {}
for t in rendements.columns:
    # on aligne les dates de l'action et de l'indice
    paires = pd.concat(
        [rendements[t], rendements_indice], axis=1, keys=["action", "indice"]
    ).dropna()
    if len(paires) < 10:
        continue
    # régression : rendement action = alpha + bêta x rendement indice
    beta, alpha = np.polyfit(paires["indice"], paires["action"], 1)
    r2 = paires["indice"].corr(paires["action"]) ** 2
    paires_par_action[t] = paires
    lignes.append(
        {
            "Entreprise": catalogue.get(t, t),
            "Bêta": beta,
            "Alpha annualisé (%)": alpha * 252 * 100,
            "R²": r2,
        }
    )

if lignes:
    tableau_beta = pd.DataFrame(lignes, index=[t for t in paires_par_action])
    st.dataframe(tableau_beta.round(2), use_container_width=True)
    st.caption(
        "Bêta > 1 : l'action amplifie les mouvements de l'indice ; "
        "bêta < 1 : elle les amortit. R² : part de ses variations expliquée par l'indice."
    )
    if choix in paires_par_action:
        st.write(f"Rendements quotidiens de {catalogue.get(choix, choix)} contre {nom_indice}")
        st.scatter_chart(paires_par_action[choix], x="indice", y="action")
else:
    st.info("Pas assez de données communes avec cet indice pour calculer le bêta.")

st.caption("Données Yahoo Finance via yfinance, souvent différées de quelques minutes.")
