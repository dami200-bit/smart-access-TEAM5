"""Test du mecanisme de versions du Fog avec un Cloud SIMULE (aucun reseau, aucun MQTT).
1) chargement d'un modele v1 jouet (donnees aleatoires)  2) passage au vrai modele v2
3) manifeste falsifie : le Fog doit le rejeter et garder le modele precedent."""
import copy, hashlib, io, json, os, sys, tempfile
import numpy as np

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.append(os.path.join(ICI, "..", "fog"))
REELS = os.environ.get("MODELES_REELS", os.path.join(ICI, "..", "cloud", "models"))
import fog_sim as fog

def npz(**champs):
    b = io.BytesIO(); np.savez(b, **champs); return b.getvalue()

def fiche(nom, contenu):
    return {"nom": nom, "octets": len(contenu), "sha256": hashlib.sha256(contenu).hexdigest()}

# modele v1 jouet : sert seulement a tester le changement de version, pas la reconnaissance
rng = np.random.default_rng(42)
v1 = {
    "visage_v1.npz": npz(mean=np.zeros(12), comps=rng.normal(size=(4, 12)), scale=np.ones(4),
                         W1=rng.normal(size=(4, 5)), b1=np.zeros(5), W2=rng.normal(size=(5, 6)),
                         b2=np.zeros(6), tau=0.5, n_aut=5, h=2, w=2),
    "fog_test_set.npz": npz(images=rng.random((3, 2, 2, 3)), autorise=np.array([1, 0, 0])),
}
man_v1 = {"version": "v1", "fichiers": [fiche(n, c) for n, c in v1.items()], "visage": {"type": "pca_mlp"}}

with open(os.path.join(REELS, "manifest.json"), encoding="utf-8") as f:
    man_v2 = json.load(f)
v2 = {}
for fi in man_v2["fichiers"]:
    with open(os.path.join(REELS, fi["nom"]), "rb") as f:
        v2[fi["nom"]] = f.read()

cloud = {}

class Reponse:
    def __init__(self, contenu=b"", donnees=None):
        self.content, self.donnees = contenu, donnees
    def json(self): return self.donnees
    def raise_for_status(self): pass

def faux_get(url, **_):
    if url.endswith("/api/modele/version"):
        return Reponse(donnees=cloud["man"])
    return Reponse(cloud["fichiers"][url.rsplit("/", 1)[1]])

fog.requests.get = faux_get
fog.a.cloud, fog.a.seuil = "http://cloud-simule", None
fog.a.models = tempfile.mkdtemp()
echecs = 0

def verifier(nom, ok):
    global echecs
    echecs += not ok
    print("OK   " if ok else "ECHEC", nom, flush=True)

aut = fog.decider()
verifier("sans modele charge : acces refuse", aut[0] is False and aut[1] == "modele_absent")

cloud.update(man=man_v1, fichiers=v1)
verifier("chargement v1", fog.mettre_a_jour_modele() and fog.MODELE["version"].startswith("v1:"))

cloud.update(man=man_v2, fichiers=v2)
verifier("passage automatique v1 -> v2", fog.mettre_a_jour_modele() and fog.MODELE["version"].startswith("v2:"))

avant = fog.MODELE["version"]
faux = copy.deepcopy(man_v2); faux["version"] = "v3"
next(x for x in faux["fichiers"] if x["nom"].endswith("cls.npz"))["sha256"] = "0" * 64
cloud["man"] = faux
try:
    fog.mettre_a_jour_modele(); rejete = False
except ValueError as e:
    rejete = True; print("     erreur attendue :", e)
verifier("manifeste falsifie rejete", rejete)
verifier("modele precedent conserve", fog.MODELE["version"] == avant)

print("RESULTAT :", "tous les tests passent" if not echecs else f"{echecs} echec(s)")
sys.exit(1 if echecs else 0)
