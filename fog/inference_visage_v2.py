"""Inference visage v2 (reseau ONNX d'embeddings + classifieur) - Smart Access, jalon 3.
Le reseau (ArcFace / MobileFaceNet) transforme un visage RGB 112x112 en vecteur de 512 nombres ;
le classifieur (regression logistique a 6 classes : 5 autorises + inconnu) est applique avec numpy."""
import numpy as np
import onnxruntime as ort


def charger(chemin_onnx, chemin_cls):
    sess = ort.InferenceSession(chemin_onnx, providers=["CPUExecutionProvider"])
    z = np.load(chemin_cls, allow_pickle=False)
    return {"sess": sess, "entree": sess.get_inputs()[0].name, "W": z["W"].astype(np.float32), "b": z["b"].astype(np.float32),
            "tau": float(z["tau"]), "n_aut": int(z["n_aut"]), "taille": int(z["taille"])}


def embeddings(m, imgs):
    """imgs : uint8 (N, H, W, 3) en RGB, deja recadres en taille x taille."""
    sortie = []
    for im in imgs:
        x = ((np.asarray(im, np.float32) - 127.5) / 127.5).transpose(2, 0, 1)[None]
        e = m["sess"].run(None, {m["entree"]: x})[0].reshape(-1)
        sortie.append(e / (np.linalg.norm(e) + 1e-12))
    return np.array(sortie, np.float32)


def probas(m, imgs):
    lo = embeddings(m, imgs) @ m["W"].T + m["b"]
    lo = lo - lo.max(1, keepdims=True)
    e = np.exp(lo)
    return e / e.sum(1, keepdims=True)


def predire(m, imgs):
    """Retourne (autorise[bool], identite[int], score[float]) pour chaque image."""
    p = probas(m, imgs)[:, :m["n_aut"]]
    s = p.max(1)
    return s >= m["tau"], p.argmax(1), s
