"""Smart Access - Equipe 05 - Jalon 3 - API REST du Cloud (E5)
POST /api/evenements        : le Fog envoie les evenements (cle API obligatoire)
GET  /api/evenements        : consultation
GET  /api/stats             : compteurs
GET  /api/modele/version    : manifeste des modeles disponibles (versionnement)
GET  /api/modele/{nom}      : telechargement d'un fichier de modele
GET  /health                : etat du service (sans cle)
"""
import json, os, re, sqlite3, time
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse

API_KEY = os.environ.get("CLOUD_API_KEY", "")
DB_PATH = os.environ.get("CLOUD_DB", "/data/cloud.db")
MODELS_DIR = os.environ.get("MODELS_DIR", "/models")

app = FastAPI(title="Smart Access - Cloud API")
db = sqlite3.connect(DB_PATH, check_same_thread=False)
db.row_factory = sqlite3.Row
db.execute("CREATE TABLE IF NOT EXISTS evenements(id INTEGER PRIMARY KEY, recu_a REAL, payload TEXT)")
db.commit()


def verifier_cle(x_api_key: str = Header(default="")):
    if not API_KEY or x_api_key != API_KEY:
        raise HTTPException(status_code=401, detail="cle API invalide")


@app.get("/health")
def health():
    return {"ok": True, "heure": int(time.time())}


@app.post("/api/evenements", dependencies=[Depends(verifier_cle)])
def recevoir(m: dict):
    db.execute("INSERT INTO evenements(recu_a, payload) VALUES (?, ?)", (time.time(), json.dumps(m)))
    db.commit()
    return {"ok": True}


@app.get("/api/evenements", dependencies=[Depends(verifier_cle)])
def lister(limit: int = 50):
    lignes = db.execute("SELECT id, recu_a, payload FROM evenements ORDER BY id DESC LIMIT ?", (min(limit, 500),)).fetchall()
    return [{"id": l["id"], "recu_a": l["recu_a"], **json.loads(l["payload"])} for l in lignes]


@app.get("/api/stats", dependencies=[Depends(verifier_cle)])
def stats():
    def n(cond):
        return db.execute(f"SELECT COUNT(*) FROM evenements WHERE {cond}").fetchone()[0]
    total = n("1=1")
    autorises = n("json_extract(payload,'$.autorise')=1")
    inconnus = n("json_extract(payload,'$.verite')=0")        # evenements dont la verite terrain est 'personne non autorisee'
    vrais_aut = n("json_extract(payload,'$.verite')=1")
    fa = n("json_extract(payload,'$.verite')=0 AND json_extract(payload,'$.autorise')=1")
    fr = n("json_extract(payload,'$.verite')=1 AND json_extract(payload,'$.autorise')=0")
    return {"evenements": total, "autorises": autorises, "refuses": total - autorises,
            "avec_verite": inconnus + vrais_aut, "faux_accepts": fa, "faux_rejets": fr,
            "FAR_direct": round(fa / inconnus, 4) if inconnus else None,
            "FRR_direct": round(fr / vrais_aut, 4) if vrais_aut else None}


@app.get("/api/modele/version", dependencies=[Depends(verifier_cle)])
def version():
    chemin = os.path.join(MODELS_DIR, "manifest.json")
    if not os.path.exists(chemin):
        return {"version": "aucun", "fichiers": []}
    with open(chemin, encoding="utf-8") as f:
        return json.load(f)


@app.get("/api/modele/{nom}", dependencies=[Depends(verifier_cle)])
def telecharger(nom: str):
    if not re.fullmatch(r"[A-Za-z0-9._-]+", nom):
        raise HTTPException(status_code=400, detail="nom invalide")
    chemin = os.path.join(MODELS_DIR, nom)
    if not os.path.isfile(chemin):
        raise HTTPException(status_code=404, detail="modele introuvable")
    return FileResponse(chemin)
