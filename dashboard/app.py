"""Smart Access - Equipe 16 (TEAM 5) - Jalon 3 - Tableau de bord Streamlit (E6)
Lit la base SQLite du Fog (volume partage, lecture seule) et l'API du Cloud (versions de modeles)."""
import os, sqlite3
import pandas as pd
import requests
import streamlit as st

DB = os.environ.get("FOG_DB", "/data/fog.db")
CLOUD = os.environ.get("CLOUD_URL", "")
KEY = os.environ.get("CLOUD_API_KEY", "")

st.set_page_config(page_title="Smart Access", layout="wide")
st.title("Smart Access - tableau de bord")


def sql(req):
    try:
        c = sqlite3.connect(f"file:{DB}?mode=ro", uri=True, timeout=5)
        return pd.read_sql_query(req, c)
    except Exception as e:
        st.warning(f"Base du Fog non disponible : {e}")
        return pd.DataFrame()


def un(req):
    df = sql(req)
    v = df.iloc[0, 0] if len(df) else None
    return 0 if v is None or v != v else float(v)


@st.fragment(run_every=5)
def contenu():
    total = int(un("SELECT COUNT(*) FROM evenements"))
    aut = int(un("SELECT COUNT(*) FROM evenements WHERE autorise = 1"))
    alertes = int(un("SELECT COUNT(*) FROM alertes"))
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Evenements (total)", total)
    c2.metric("Autorises", aut)
    c3.metric("Refuses", total - aut)
    c4.metric("Alertes", alertes)

    # qualite du modele de reconnaissance en direct : toute la base, evenements dont la verite terrain est connue (images de test)
    inc = int(un("SELECT COUNT(*) FROM evenements WHERE verite = 0"))
    vaut = int(un("SELECT COUNT(*) FROM evenements WHERE verite = 1"))
    fa = int(un("SELECT COUNT(*) FROM evenements WHERE verite = 0 AND autorise = 1"))
    fr = int(un("SELECT COUNT(*) FROM evenements WHERE verite = 1 AND autorise = 0"))
    modele = sql("SELECT modele FROM evenements WHERE modele IS NOT NULL ORDER BY id DESC LIMIT 1")
    m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric("Modele de visage actif", str(modele.iloc[0, 0]) if len(modele) else "-")
    m2.metric("FAR en direct (faux accepts)", f"{fa / inc:.1%}" if inc else "-", help=f"{fa} faux accepts sur {inc} inconnus")
    m3.metric("FRR en direct (faux rejets)", f"{fr / vaut:.1%}" if vaut else "-", help=f"{fr} faux rejets sur {vaut} autorises")
    m4.metric("Temps de decision du Fog (ms)", f"{un('SELECT AVG(traitement_fog_ms) FROM evenements WHERE verite IS NOT NULL'):.1f}" if inc + vaut else "-")
    m5.metric("Score moyen de l'Edge (0-255)", f"{un('SELECT AVG(score_edge) FROM evenements WHERE score_edge IS NOT NULL'):.0f}" if un("SELECT COUNT(score_edge) FROM evenements") else "-")

    g1, g2 = st.columns(2)
    with g1:
        st.subheader("Mesures de l'Edge (200 dernieres)")
        me = sql("SELECT * FROM mesures ORDER BY id DESC LIMIT 200")
        if len(me):
            m = me.sort_values("id").set_index("id")
            st.caption("Distance (cm)")
            st.line_chart(m[["d"]])
            st.caption("Luminosite normalisee (0 a 1)")
            st.line_chart(m[["lux"]])
    with g2:
        st.subheader("Decisions (total)")
        if total:
            st.bar_chart(pd.Series({"autorise": aut, "refuse": total - aut}))

    st.subheader("Derniers evenements")
    ev = sql("SELECT * FROM evenements ORDER BY id DESC LIMIT 50")
    voulues = ["id", "ts_edge", "d", "lux", "autorise", "ident", "score", "verite", "modele", "score_edge", "traitement_fog_ms", "envoye_cloud"]
    st.dataframe(ev[[c for c in voulues if c in ev.columns]], use_container_width=True)
    st.subheader("Alertes")
    st.dataframe(sql("SELECT * FROM alertes ORDER BY id DESC LIMIT 50"), use_container_width=True)

    st.subheader("Modele deploye (livre par le Cloud)")
    if CLOUD:
        try:
            v = requests.get(CLOUD + "/api/modele/version", headers={"X-API-Key": KEY}, timeout=3).json()
            vis = v.get("visage", {})
            r1, r2, r3, r4 = st.columns(4)
            r1.metric("Version", str(v.get("version")))
            r2.metric("Type", str(vis.get("type", "-")))
            r3.metric("Quantification", str(vis.get("quantification", "-")))
            r4.metric("Seuil du modele", str(vis.get("seuil_decision", "-")))
            st.caption(f"Reseau : {vis.get('reseau', '-')} | date : {v.get('date', '-')}")
            fich = pd.DataFrame([{"fichier": f["nom"], "taille (Ko)": round(f["octets"] / 1024, 1), "sha256": f["sha256"][:16]} for f in v.get("fichiers", [])])
            st.dataframe(fich, use_container_width=True)
            st.success("API Cloud en ligne")
        except Exception as e:
            st.error(f"API Cloud injoignable : {e}")


contenu()
