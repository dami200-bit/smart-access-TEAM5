"""Smart Access - jalon 3 - Mesures automatiques (une seule commande, aucun secret saisi ni affiche).

Usage (depuis une invite de commandes, Docker Desktop demarre, Wokwi ARRETE) :
    cd C:\\smart-access\\outils
    python mesures_j3.py                 # mesure 1 (rejeu de 300 evenements) + mesure 2 (test du tampon)
    python mesures_j3.py --lire          # affiche seulement /api/stats et /api/modele/version (pour les captures)

Le script lit la cle API et le mot de passe MQTT dans ../fog/.env et ne les affiche JAMAIS.
Il ecrit un rapport sans secret : rapport_mesures_j3.txt (a m'envoyer).
Les evenements rejoues sont SIMULES (l'ESP32 n'est pas utilise) : a ecrire ainsi dans le dossier.
"""
import argparse, csv, json, statistics, subprocess, sys, threading, time, urllib.request
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
FOG = RACINE / "fog"
PFX = "m2i2a/equipe05/"
RAPPORT = []


def dire(msg=""):
    print(msg, flush=True)
    RAPPORT.append(msg)


def lire_env(chemin):
    env = {}
    for ligne in chemin.read_text(encoding="utf-8-sig").splitlines():
        ligne = ligne.strip()
        if ligne and not ligne.startswith("#") and "=" in ligne:
            k, v = ligne.split("=", 1)
            env[k.strip()] = v.strip().strip('"').strip("'")
    return env


def docker(*args):
    return subprocess.run(["docker", *args], cwd=str(FOG), capture_output=True, text=True)


def http_get(api, chemin, cle):
    req = urllib.request.Request(api + chemin, headers={"X-API-Key": cle})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read().decode())


def rejouer(n, pause, mdp, host="localhost"):
    import paho.mqtt.client as mqtt
    etat = {"t": None, "ok": False}
    recu = threading.Event()

    def on_connect(c, u, f, rc, *a):
        etat["ok"] = str(rc) in ("Success", "0") or getattr(rc, "value", 1) == 0
        if etat["ok"]:
            c.subscribe(PFX + "fog/decision", qos=1)

    def on_message(c, u, m):
        etat["t"] = time.perf_counter(); recu.set()

    try:
        c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="mesures-j3")
    except AttributeError:
        c = mqtt.Client(client_id="mesures-j3")
    c.username_pw_set("fog05", mdp)
    c.on_connect, c.on_message = on_connect, on_message
    c.connect(host, 1883, 30); c.loop_start()
    fin = time.time() + 10
    while not etat["ok"] and time.time() < fin:
        time.sleep(0.1)
    if not etat["ok"]:
        c.loop_stop()
        raise RuntimeError("connexion MQTT refusee (mot de passe de fog/.env different de celui de Mosquitto ?)")
    time.sleep(1)
    lat = []
    for i in range(n):
        recu.clear(); t0 = time.perf_counter()
        c.publish(PFX + "edge/evenement", json.dumps({"id": "rejeu", "ts": int(time.time()), "evt": "presence", "pir": 1, "d": 70.6, "lux": 0.6, "ok": 1, "p": 255}), qos=1)
        lat.append((etat["t"] - t0) * 1000 if recu.wait(timeout=3) else None)
        if (i + 1) % 100 == 0:
            print("  ", i + 1, "evenements envoyes", flush=True)
        reste = pause - (time.perf_counter() - t0)
        if reste > 0: time.sleep(reste)
    c.loop_stop(); c.disconnect()
    return lat


def resume_latence(lat):
    ok = sorted(v for v in lat if v is not None)
    if not ok:
        return "aucune decision recue"
    p95 = ok[min(len(ok) - 1, int(0.95 * len(ok)))]
    return f"{len(ok)}/{len(lat)} decisions recues | moyenne {statistics.mean(ok):.1f} ms | mediane {statistics.median(ok):.1f} ms | p95 {p95:.1f} ms | max {ok[-1]:.1f} ms"


CODE_DB = """import json,sqlite3
c=sqlite3.connect('/data/fog.db')
r=c.execute('select autorise,verite,traitement_fog_ms from evenements where verite is not null order by id desc limit __N__').fetchall()
inc=[x for x in r if x[1]==0]; aut=[x for x in r if x[1]==1]
print(json.dumps({'n':len(r),'inconnus':len(inc),'autorises':len(aut),'faux_accepts':sum(1 for x in inc if x[0]==1),'faux_rejets':sum(1 for x in aut if x[0]==0),'ms_moy':round(sum(x[2] for x in r)/max(len(r),1),1),'ms_max':round(max([x[2] for x in r] or [0]),1)}))"""


def verifications(env, api):
    r = docker("compose", "ps", "--status", "running", "--services")
    if r.returncode != 0:
        sys.exit("ERREUR : Docker n'est pas pret. Ouvrez Docker Desktop, attendez 'Engine running', puis relancez.")
    actifs = set(r.stdout.split())
    manquants = {"mosquitto", "fog", "cloud-api", "dashboard"} - actifs
    if manquants:
        sys.exit("ERREUR : conteneurs arretes : " + ", ".join(sorted(manquants)) + ". Faites : cd C:\\smart-access\\fog puis docker compose up -d")
    try:
        http_get(api, "/api/stats", env["CLOUD_API_KEY"])
    except Exception as e:
        sys.exit(f"ERREUR : l'API Cloud refuse la cle de fog/.env ou ne repond pas ({e}). Faites : docker compose up -d --force-recreate")


def mesure1(env, api, n):
    dire(f"== MESURE 1 : rejeu de {n} evenements simules ==")
    av = http_get(api, "/api/stats", env["CLOUD_API_KEY"])
    lat = rejouer(n, 0.6, env["MQTT_PASS"])
    dire("Latence evenement -> decision (chaine locale, Mosquitto + Fog) : " + resume_latence(lat))
    with open(Path(__file__).parent / "latences_rejeu.csv", "w", newline="") as f:
        w = csv.writer(f); w.writerow(["evenement", "latence_ms"])
        for i, v in enumerate(lat, 1): w.writerow([i, "" if v is None else round(v, 1)])
    time.sleep(20)  # le Fog transmet au Cloud toutes les 5 s
    ap = http_get(api, "/api/stats", env["CLOUD_API_KEY"])
    d = {k: ap[k] - av[k] for k in ("evenements", "avec_verite", "faux_accepts", "faux_rejets")}
    dire(f"Cloud : evenements {av['evenements']} -> {ap['evenements']} (+{d['evenements']}), faux accepts +{d['faux_accepts']}, faux rejets +{d['faux_rejets']}")
    if d["evenements"] == n:
        dire("  OK : +%d exactement, aucun doublon." % n)
    elif d["evenements"] == 2 * n:
        dire("  ATTENTION : +%d (le double) : chaque evenement est traite deux fois. mosquitto.conf n'est pas a jour (pont 'both')." % d["evenements"])
    else:
        dire(f"  A verifier : +{d['evenements']} au lieu de {n} (des evenements sont peut-etre encore en attente d'envoi au Cloud).")
    r = docker("exec", "sa-fog", "python", "-c", CODE_DB.replace("__N__", str(n)))
    try:
        j = json.loads(r.stdout.strip().splitlines()[-1])
        dire(f"Base du Fog, {j['n']} derniers evenements : {j['inconnus']} inconnus, {j['autorises']} autorises, "
             f"faux accepts {j['faux_accepts']}, faux rejets {j['faux_rejets']}, temps de decision moyen {j['ms_moy']} ms (max {j['ms_max']} ms)")
    except Exception:
        dire("Base du Fog : lecture impossible (docker exec a echoue).")


def mesure2(env, api):
    dire(""); dire("== MESURE 2 : test du tampon (coupure du Cloud) ==")
    av = http_get(api, "/api/stats", env["CLOUD_API_KEY"])["evenements"]
    dire(f"Evenements avant : {av}")
    docker("compose", "stop", "cloud-api")
    time.sleep(3)
    lat = rejouer(3, 1.0, env["MQTT_PASS"])
    dire("3 evenements rejoues pendant la coupure du Cloud ; " + resume_latence(lat))
    time.sleep(12)
    logs = docker("compose", "logs", "--tail", "40", "fog").stdout
    n_tampon = sum(1 for l in logs.splitlines() if "conserves dans le tampon" in l)
    dire(f"Journal du Fog : {n_tampon} message(s) 'cloud indisponible, evenements conserves dans le tampon'")
    docker("compose", "start", "cloud-api")
    t0 = time.time(); apres = None
    while time.time() - t0 < 240:
        time.sleep(5)
        try:
            apres = http_get(api, "/api/stats", env["CLOUD_API_KEY"])["evenements"]
            if apres >= av + 3: break
        except Exception:
            pass
    delai = time.time() - t0
    if apres is None:
        dire("Le Cloud n'a pas repondu apres le redemarrage (240 s).")
    else:
        dire(f"Evenements apres : {apres} (+{apres - av}) ; delai de rattrapage apres le redemarrage : {delai:.0f} s")
        dire("  OK : aucun evenement perdu." if apres - av == 3 else ("  ATTENTION : +%d au lieu de 3 (doublons du pont ?)" % (apres - av) if apres - av > 3 else "  ECHEC : des evenements manquent."))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--n", type=int, default=300)
    p.add_argument("--api", default="http://localhost:8000")
    p.add_argument("--lire", action="store_true", help="affiche seulement /api/stats et /api/modele/version")
    a = p.parse_args()
    env = lire_env(FOG / ".env")
    for k in ("CLOUD_API_KEY", "MQTT_PASS"):
        if not env.get(k): sys.exit(f"ERREUR : {k} absent de fog/.env")
    if a.lire:
        for ch in ("/api/stats", "/api/modele/version"):
            print("GET", ch); print(json.dumps(http_get(a.api, ch, env["CLOUD_API_KEY"]), indent=2, ensure_ascii=False)); print()
        sys.exit(0)
    dire("Smart Access - mesures du jalon 3 - " + time.strftime("%Y-%m-%d %H:%M:%S"))
    verifications(env, a.api)
    mesure1(env, a.api, a.n)
    mesure2(env, a.api)
    dire(""); dire("Rapport sans secret ecrit dans rapport_mesures_j3.txt")
    (Path(__file__).parent / "rapport_mesures_j3.txt").write_text("\n".join(RAPPORT), encoding="utf-8")
