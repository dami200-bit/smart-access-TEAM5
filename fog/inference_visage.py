"""Inference visage (numpy seul) - Smart Access, jalon 3.  Fichier genere par le notebook."""
import numpy as np

def charger(chemin):
    z = np.load(chemin, allow_pickle=False)
    def deq(nom):
        a = z[nom]
        if a.dtype == np.int8:
            return a.astype(np.float32) * float(z[nom + "_echelle"])
        return a.astype(np.float32)
    return {"mean": deq("mean"), "comps": deq("comps"), "scale": deq("scale"),
            "W1": deq("W1"), "b1": deq("b1"), "W2": deq("W2"), "b2": deq("b2"),
            "tau": float(z["tau"]), "n_aut": int(z["n_aut"]), "h": int(z["h"]), "w": int(z["w"])}

def probas(m, imgs):
    x = np.asarray(imgs, np.float32).reshape(len(imgs), -1)
    if x.max() > 1.5:
        x = x / 255.0
    z = (x - m["mean"]) @ m["comps"].T * m["scale"]
    h = np.maximum(z @ m["W1"] + m["b1"], 0)
    lo = h @ m["W2"] + m["b2"]
    lo = lo - lo.max(1, keepdims=True)
    e = np.exp(lo)
    return e / e.sum(1, keepdims=True)

def predire(m, imgs):
    """Retourne (autorise[bool], identite[int], score[float]) pour chaque image."""
    p = probas(m, imgs)[:, :m["n_aut"]]
    s = p.max(1)
    return s >= m["tau"], p.argmax(1), s
