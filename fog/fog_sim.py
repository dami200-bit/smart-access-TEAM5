"""Smart Access - Equipe 05 - Jalon 3 - Service Fog
- recoit les messages MQTT de l'Edge (edge/capteurs, edge/evenement, edge/alerte)
- DECIDE avec le modele de reconnaissance faciale telecharge depuis l'API du Cloud (6.4), verifie par sha256
- journalise dans SQLite (E6) et transmet les evenements au Cloud par REST (E5), avec tampon en cas de coupure
- recharge automatiquement le modele quand le Cloud publie une nouvelle version (versionnement)
Securite : si aucun modele n'est charge, le Fog REFUSE l'acces (porte fermee).
"""
import argparse, hashlib, json, os, sqlite3, threading, time, uuid
import numpy as np
import paho.mqtt.client as mqtt
import requests
import inference_visage as iv
try:
    import inference_visage_v2 as iv2      # necessite onnxruntime
except Exception:
    iv2 = None

PFX = "m2i2a/equipe05/"
p = argparse.ArgumentParser()
p.add_argument("--host", default=os.environ.get("MQTT_HOST", "broker.emqx.io"))
p.add_argument("--port", type=int, default=int(os.environ.get("MQTT_PORT", "1883")))
p.add_argument("--user", default=os.environ.get("MQTT_USER"))
p.add_argument("--password", default=os.environ.get("MQTT_PASS"))
p.add_argument("--db", default=os.environ.get("FOG_DB", "fog.db"))
p.add_argument("--cloud", default=os.environ.get("CLOUD_URL", ""))
p.add_argument("--api-key", default=os.environ.get("CLOUD_API_KEY", ""))
p.add_argument("--models", default=os.environ.get("FOG_MODELS_DIR", "modeles"))
p.add_argument("--seuil", type=float, default=(float(os.environ["FOG_SEUIL"]) if os.environ.get("FOG_SEUIL") else None),
               help="seuil de decision (remplace celui du modele ; compromis FAR/FRR)")
a = p.parse_args()

MODELE = {"m": None, "version": None, "images": None, "verite": None, "i": 0, "module": None}
verrou_modele = threading.Lock()


# ---------------- Base de donnees SQLite (E6) ----------------
def db():
    c = sqlite3.connect(a.db, timeout=10)
    c.row_factory = sqlite3.Row
    return c

def init_db():
    with db() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS mesures(
            id INTEGER PRIMARY KEY, ts_edge INTEGER, d REAL, lux REAL, pir INTEGER, recu_a REAL)""")
        c.execute("""CREATE TABLE IF NOT EXISTS evenements(
            id INTEGER PRIMARY KEY, ts_edge INTEGER, d REAL, lux REAL, autorise INTEGER, ident TEXT,
            traitement_fog_ms REAL, recu_a REAL, envoye_cloud INTEGER DEFAULT 0)""")
        c.execute("""CREATE TABLE IF NOT EXISTS alertes(
            id INTEGER PRIMARY KEY, ts_edge INTEGER, type TEXT, recu_a REAL)""")
        # migration : colonnes ajoutees au jalon 3 (base creee au jalon 2 conservee)
        colonnes = {r["name"] for r in c.execute("PRAGMA table_info(evenements)")}
        for nom, typ in (("score", "REAL"), ("verite", "INTEGER"), ("modele", "TEXT"), ("score_edge", "REAL")):
            if nom not in colonnes:
                c.execute(f"ALTER TABLE evenements ADD COLUMN {nom} {typ}")


# ---------------- Modele : telechargement verifie depuis le Cloud (6.4) ----------------
def sha256_fichier(chemin):
    h = hashlib.sha256()
    with open(chemin, "rb") as f:
        h.update(f.read())
    return h.hexdigest()

def telecharger(nom, attendu, h):
    os.makedirs(a.models, exist_ok=True)
    chemin = os.path.join(a.models, nom)
    if not (os.path.exists(chemin) and sha256_fichier(chemin) == attendu):
        r = requests.get(f"{a.cloud}/api/modele/{nom}", headers=h, timeout=120)
        r.raise_for_status()
        with open(chemin + ".tmp", "wb") as f:
            f.write(r.content)
        if sha256_fichier(chemin + ".tmp") != attendu:
            os.remove(chemin + ".tmp")
            raise ValueError(f"empreinte sha256 invalide pour {nom}")
        os.replace(chemin + ".tmp", chemin)
    return chemin

def mettre_a_jour_modele():
    """Retourne True si un modele (nouveau) a ete charge. Gere deux types de modeles : v1 (ACP+MLP, numpy) et v2 (reseau ONNX d'embeddings)."""
    h = {"X-API-Key": a.api_key}
    man = requests.get(f"{a.cloud}/api/modele/version", headers=h, timeout=10).json()
    fichiers = {f["nom"]: f for f in man.get("fichiers", [])}
    if "fog_test_set.npz" not in fichiers:
        return False
    typ = (man.get("visage") or {}).get("type", "pca_mlp")
    if typ == "arcface_onnx":
        n_onnx = next((n for n in fichiers if n.startswith("visage_v2_embed") and n.endswith(".onnx")), None)
        n_cls = next((n for n in fichiers if n.startswith("visage_v2_cls") and n.endswith(".npz")), None)
        if n_onnx is None or n_cls is None or iv2 is None:
            raise RuntimeError("modele v2 incomplet ou onnxruntime absent")
        version = f'{man.get("version")}:{fichiers[n_onnx]["sha256"][:8]}'
        if MODELE["version"] == version:
            return False
        mod = iv2.charger(telecharger(n_onnx, fichiers[n_onnx]["sha256"], h), telecharger(n_cls, fichiers[n_cls]["sha256"], h))
        module = iv2
    else:
        nom_modele = next((n for n in fichiers if n.startswith("visage_") and n.endswith(".npz")), None)
        if nom_modele is None:
            return False
        version = f'{man.get("version")}:{fichiers[nom_modele]["sha256"][:8]}'
        if MODELE["version"] == version:
            return False
        mod = iv.charger(telecharger(nom_modele, fichiers[nom_modele]["sha256"], h))
        module = iv
    ts = np.load(telecharger("fog_test_set.npz", fichiers["fog_test_set.npz"]["sha256"], h))
    if a.seuil is not None:
        mod["tau"] = a.seuil
    with verrou_modele:
        MODELE.update({"m": mod, "version": version, "images": ts["images"], "verite": ts["autorise"], "i": 0, "module": module})
    print("modele charge :", version, "| type :", typ, "| images de test :", len(ts["images"]), "| seuil :", round(mod["tau"], 4), flush=True)
    return True

def suivre_modele():
    if not a.cloud:
        return
    while True:
        try:
            mettre_a_jour_modele()
            pause = 60
        except Exception as e:
            print("modele non mis a jour :", e, flush=True)
            pause = 10 if MODELE["m"] is None else 60
        time.sleep(pause)


# ---------------- Decision ----------------
def decider():
    """Retourne (autorise, ident, score, verite, version). Sans modele : refus."""
    with verrou_modele:
        if MODELE["m"] is None:
            return False, "modele_absent", 0.0, None, None
        i = MODELE["i"] % len(MODELE["images"]); MODELE["i"] += 1
        img, verite, mod, version, module = MODELE["images"][i:i + 1], int(MODELE["verite"][i]), MODELE["m"], MODELE["version"], MODELE["module"]
    aut, ident, score = module.predire(mod, img)
    pseudo = "u-" + hashlib.sha1(f"{version}:{i}:{int(ident[0])}".encode()).hexdigest()[:6]   # identifiant pseudonymise
    return bool(aut[0]), pseudo, float(score[0]), verite, version


# ---------------- Transmission au Cloud avec tampon ----------------
def forwarder():
    if not a.cloud:
        return
    pause = 5
    while True:
        try:
            with db() as c:
                lignes = c.execute("SELECT * FROM evenements WHERE envoye_cloud=0 ORDER BY id LIMIT 50").fetchall()
            for l in lignes:
                corps = {k: l[k] for k in ("ts_edge", "d", "lux", "autorise", "ident", "traitement_fog_ms", "score", "verite", "modele", "score_edge")}
                r = requests.post(a.cloud + "/api/evenements", json=corps, headers={"X-API-Key": a.api_key}, timeout=5)
                r.raise_for_status()
                with db() as c:
                    c.execute("UPDATE evenements SET envoye_cloud=1 WHERE id=?", (l["id"],))
            pause = 5
        except Exception as e:
            print("cloud indisponible, evenements conserves dans le tampon :", e, flush=True)
            pause = min(pause * 2, 60)
        time.sleep(pause)


# ---------------- MQTT ----------------
def on_connect(c, u, f, rc, *args):
    print("connecte au broker", a.host, "rc=", rc, flush=True)
    c.subscribe(PFX + "edge/#", qos=1)

def on_message(c, u, msg):
    print(msg.topic, msg.payload.decode(), flush=True)
    try:
        m = json.loads(msg.payload.decode())
    except ValueError:
        return
    now = time.time()
    if msg.topic.endswith("edge/capteurs"):
        with db() as cx:
            cx.execute("INSERT INTO mesures(ts_edge,d,lux,pir,recu_a) VALUES (?,?,?,?,?)",
                       (m.get("ts"), m.get("d"), m.get("lux"), m.get("pir"), now))
    elif msg.topic.endswith("edge/evenement"):
        t0 = time.time()
        ok, ident, score, verite, version = decider()
        c.publish(PFX + "fog/decision", json.dumps({"autorise": ok, "id": ident, "ts": int(time.time())}), qos=1)
        ms = (time.time() - t0) * 1000
        with db() as cx:
            cx.execute("""INSERT INTO evenements(ts_edge,d,lux,autorise,ident,traitement_fog_ms,recu_a,score,verite,modele,score_edge)
                          VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                       (m.get("ts"), m.get("d"), m.get("lux"), int(ok), ident, ms, now, score, verite, version, m.get("p")))
        print("decision:", ok, ident, "score=%.3f" % score, "verite=", verite, "(%.1f ms)" % ms, flush=True)
    elif msg.topic.endswith("edge/alerte"):
        with db() as cx:
            cx.execute("INSERT INTO alertes(ts_edge,type,recu_a) VALUES (?,?,?)", (m.get("ts"), m.get("alerte"), now))


if __name__ == "__main__":
    init_db()
    threading.Thread(target=suivre_modele, daemon=True).start()
    threading.Thread(target=forwarder, daemon=True).start()
    try:
        c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="fog05-" + uuid.uuid4().hex[:6])
    except AttributeError:
        c = mqtt.Client(client_id="fog05-" + uuid.uuid4().hex[:6])
    if a.user:
        c.username_pw_set(a.user, a.password)
    c.on_connect, c.on_message = on_connect, on_message
    c.reconnect_delay_set(min_delay=1, max_delay=10)
    c.connect_async(a.host, a.port, 60)
    c.loop_forever()
