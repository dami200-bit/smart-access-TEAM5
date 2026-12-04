"""Smart Access - Equipe 05 - Jalon 2
Fog minimal (bouchon) : recoit edge/evenement, publie fog/decision.
La vraie reconnaissance faciale remplacera decider() au jalon 3.
Usage local  : python fog_sim.py --mode alterne
Usage Docker : variables MQTT_HOST, MQTT_USER, MQTT_PASS (voir docker-compose.yml)
"""
import argparse, json, os, time, uuid, hashlib
import paho.mqtt.client as mqtt

PFX = "m2i2a/equipe05/"
p = argparse.ArgumentParser()
p.add_argument("--host", default=os.environ.get("MQTT_HOST", "broker.emqx.io"))
p.add_argument("--port", type=int, default=int(os.environ.get("MQTT_PORT", "1883")))
p.add_argument("--user", default=os.environ.get("MQTT_USER"))
p.add_argument("--password", default=os.environ.get("MQTT_PASS"))
p.add_argument("--mode", default=os.environ.get("FOG_MODE", "alterne"), choices=["alterne", "autorise", "refuse"])
a = p.parse_args()
compteur = {"n": 0}

def decider():
    compteur["n"] += 1
    ok = a.mode == "autorise" or (a.mode == "alterne" and compteur["n"] % 2 == 1)
    ident = "u-" + hashlib.sha1(str(compteur["n"]).encode()).hexdigest()[:6]   # identifiant pseudonymise
    return ok, ident

def on_connect(c, u, f, rc, *args):
    print("connecte au broker", a.host, "rc=", rc, flush=True)
    c.subscribe(PFX + "edge/#", qos=1)

def on_message(c, u, msg):
    print(msg.topic, msg.payload.decode(), flush=True)
    if msg.topic.endswith("edge/evenement"):
        t0 = time.time()
        ok, ident = decider()
        c.publish(PFX + "fog/decision", json.dumps({"autorise": ok, "id": ident, "ts": int(time.time())}), qos=1)
        print("decision:", ok, ident, "(%.0f ms)" % ((time.time() - t0) * 1000), flush=True)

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
