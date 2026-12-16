"""Smart Access - jalon 3 - Rejeu d'evenements de presence pour valider le Fog sur tout le jeu de test
ET mesurer le temps aller-retour "evenement -> decision du Fog" (chaine locale : broker Mosquitto + Fog).

ATTENTION : ces evenements sont SIMULES par ce script (l'ESP32 de Wokwi n'est pas utilise).
Le Fog les traite comme de vraies presences : il decide avec le modele v2 sur les images de test,
journalise dans SQLite et envoie au Cloud. A indiquer comme "rejeu d'evenements simules" dans le dossier.
Arreter la simulation Wokwi pendant le rejeu (sinon ses decisions se melangent aux mesures).

Usage :
    python rejouer_evenements.py --n 300
Le mot de passe MQTT (valeur de fog/.env) est demande au clavier, sans s'afficher.
Sortie : statistiques de latence a l'ecran + fichier latences_rejeu.csv
"""
import argparse, csv, getpass, json, os, statistics, threading, time
import paho.mqtt.client as mqtt

p = argparse.ArgumentParser()
p.add_argument("--n", type=int, default=300, help="nombre d'evenements a rejouer")
p.add_argument("--pause", type=float, default=0.6, help="duree d'un cycle (s) : un evenement toutes les <pause> secondes")
p.add_argument("--host", default="localhost")
p.add_argument("--user", default="fog05")
p.add_argument("--password", default=os.environ.get("MQTT_PASS"))
p.add_argument("--csv", default="latences_rejeu.csv")
a = p.parse_args()
if not a.password:
    a.password = getpass.getpass("Mot de passe MQTT (fog05) : ")

PFX = "m2i2a/equipe05/"
etat = {"t_recu": None, "connecte": False}
recu = threading.Event()

def on_connect(c, u, f, rc, *args):
    etat["connecte"] = (str(rc) in ("Success", "0")) or getattr(rc, "value", 1) == 0
    if etat["connecte"]:
        c.subscribe(PFX + "fog/decision", qos=1)

def on_message(c, u, msg):
    etat["t_recu"] = time.perf_counter()
    recu.set()

try:
    c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="rejeu-test")
except AttributeError:
    c = mqtt.Client(client_id="rejeu-test")
c.username_pw_set(a.user, a.password)
c.on_connect, c.on_message = on_connect, on_message
c.connect(a.host, 1883, 30)
c.loop_start()
t_fin = time.time() + 10
while not etat["connecte"] and time.time() < t_fin:
    time.sleep(0.1)
if not etat["connecte"]:
    c.loop_stop()
    raise SystemExit("Connexion refusee ou impossible : verifiez le mot de passe (fog/.env) et que Mosquitto tourne.")
time.sleep(1)   # laisse l'abonnement s'etablir

lat = []
for i in range(a.n):
    recu.clear()
    t0 = time.perf_counter()
    msg = {"id": "rejeu", "ts": int(time.time()), "evt": "presence", "pir": 1, "d": 70.6, "lux": 0.6, "ok": 1, "p": 255}
    c.publish(PFX + "edge/evenement", json.dumps(msg), qos=1)
    ok = recu.wait(timeout=3)
    lat.append((etat["t_recu"] - t0) * 1000 if ok else None)
    if (i + 1) % 50 == 0:
        print(i + 1, "evenements envoyes", flush=True)
    reste = a.pause - (time.perf_counter() - t0)
    if reste > 0:
        time.sleep(reste)
c.loop_stop()
c.disconnect()

with open(a.csv, "w", newline="") as f:
    w = csv.writer(f); w.writerow(["evenement", "latence_ms"])
    for i, v in enumerate(lat, 1):
        w.writerow([i, "" if v is None else round(v, 1)])
ok = sorted(v for v in lat if v is not None)
print(f"termine : {a.n} evenements rejoues, {len(ok)} decisions recues, {a.n - len(ok)} perdues")
if ok:
    p95 = ok[min(len(ok) - 1, int(0.95 * len(ok)))]
    print(f"latence evenement -> decision (ms) : moyenne {statistics.mean(ok):.1f} | mediane {statistics.median(ok):.1f} | p95 {p95:.1f} | max {ok[-1]:.1f}")
    print("fichier :", a.csv)
