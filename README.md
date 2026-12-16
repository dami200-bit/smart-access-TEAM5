# Smart Access – TEAM 5 (Id_projet 16) – M2 I2A

Système de contrôle d'accès par reconnaissance faciale, architecture **Edge – Fog – Cloud**, simulé : ESP32 sous Wokwi, services Docker, entraînement des modèles sur Kaggle.

## Architecture
| Couche | Réalisation |
| --- | --- |
| **Edge** | ESP32 (Wokwi) : 3 capteurs (PIR, HC-SR04, LDR), 4 tâches FreeRTOS, classifieur TinyML des conditions de capture (`edge/model_edge.h`), MQTT, porte (servo + LED) |
| **Fog** | Docker : Mosquitto (authentification + ACL, pont vers le broker public), service de décision (réseau ONNX d'embeddings + classifieur), SQLite |
| **Cloud** | Docker : API REST FastAPI (clé API) qui distribue les versions de modèles ; entraînement sur Kaggle (`ia/`) ; tableau de bord Streamlit |

Flux : PIR → l'Edge vérifie distance et lumière avec son modèle → événement MQTT → le Fog décide avec le modèle de visage téléchargé depuis le Cloud (vérifié par sha256) → décision MQTT → l'Edge ouvre ou refuse la porte (mode sûr sans décision sous 3 s) → événements journalisés (SQLite) et transmis au Cloud (REST, avec tampon).

## Résultats (jalon 3)
| Modèle de visage | Reconnaissance | FRR | FAR |
| --- | --- | --- | --- |
| v1 – pixels, ACP + MLP | 51,8 % | 47,8 % | 4,9 % |
| **v2 – embeddings ArcFace + régression logistique** | **100,0 %** | **0,0 %** | **1,7 %** (0,47 % avec le seuil 0,2747) |

Détails, compression et **limites** : [`docs/J3-resultats.md`](docs/J3-resultats.md).

## Lancer le projet
1. `fog/.env` (non versionné) : copier `fog/.env.example` et choisir `MQTT_PASS` et `CLOUD_API_KEY`.
2. Mot de passe Mosquitto (même valeur que `MQTT_PASS`) :
   `docker run --rm -v "%cd%\mosquitto\config:/mosquitto/config" eclipse-mosquitto:2 mosquitto_passwd -c -b /mosquitto/config/passwd fog05 <MOT_DE_PASSE>` (depuis `fog/`)
3. Modèles : déposer dans `cloud/models/` les fichiers générés par `ia/02_Visage_v2_embeddings_Kaggle.ipynb` (`visage_v2_embed.onnx`, `visage_v2_cls.npz`, `fog_test_set.npz`) avec le `manifest.json` fourni.
4. `cd fog` puis `docker compose up -d --build`
5. Wokwi : projet `edge/` (fichiers `sketch.ino`, `diagram.json`, `libraries.txt` et **`model_edge.h`**), lancer ▶, puis « Simulate motion » sur le PIR.
6. Tableau de bord : http://localhost:8501 – API : http://localhost:8000/docs

## Contenu du dépôt
- `edge/` firmware, circuit Wokwi, modèle TinyML
- `fog/` conteneurs Fog, Mosquitto
- `cloud/` API REST et dossier des modèles
- `dashboard/` tableau de bord Streamlit
- `ia/` notebooks Kaggle et résultats (`ia/resultats/*.json`)
- `docs/` documents par tâche et résultats

Licences : le réseau pré-entraîné InsightFace (`w600k_mbf`) est réservé à la recherche non commerciale ; jeu de données LFW.
