# Résultats du jalon 3 (WP6, E7) – mesurés sur le jeu de test

Source des chiffres : `ia/resultats/*.json` (exécutions Kaggle du 08/12/2026, graine 42). Aucun chiffre n'est estimé.

## 1. Classifieur Edge des conditions de capture (TinyML)
Données **générées par simulation** (6000 échantillons, hypothèses H1–H3 décrites dans le notebook) : les étiquettes viennent d'un modèle de simulation, pas de mesures réelles.

| Modèle | Précision | F1 | Taille |
| --- | --- | --- | --- |
| Référence : règles à seuils (jalon 2) | 88,8 % | 0,835 | – |
| Avancé : forêt aléatoire 100 arbres (Cloud) | 97,8 % | 0,967 | 1,08 Mo |
| Compressé : 4 arbres, profondeur 8, quantifié (Edge) | 97,5 % | 0,962 | 3304 octets |

Le code C exporté (`edge/model_edge.h`) donne exactement les mêmes scores que le modèle Python quantifié sur 1200 échantillons (vérification avec gcc).

## 2. Reconnaissance faciale pour le Fog
Jeu de données : LFW (3023 images, 62 personnes). 5 personnes autorisées (George W Bush, Colin Powell, Tony Blair, Donald Rumsfeld, Gerhard Schroeder) ; les autres sont des inconnus. Les personnes inconnues sont **disjointes** entre entraînement, validation et test. Test : 228 images autorisées, 635 images d'inconnus.

| Modèle | Reconnaissance correcte | FRR | FAR | AUC |
| --- | --- | --- | --- | --- |
| v1 – pixels, ACP + réseau de neurones | 51,8 % | 47,8 % | 4,9 % | 0,904 |
| v2 – référence : prototypes d'embeddings | 99,6 % | 0,4 % | 4,4 % | 0,999 |
| **v2 – avancé : régression logistique (retenu)** | **100,0 %** | **0,0 %** | **1,7 %** | **1,000** |

Compromis FAR / FRR (seuils réglés sur la **validation**, mesurés sur le **test**) :

| Réglage | Seuil | FAR | FRR | Reconnaissance |
| --- | --- | --- | --- | --- |
| FAR ≤ 1 % (validation) – **recommandé pour l'accès** | 0,2747 | 0,47 % | 0,00 % | 100,0 % |
| FAR ≤ 2 % (validation) – seuil du modèle | 0,1915 | 1,73 % | 0,00 % | 100,0 % |
| FAR ≤ 5 % (validation) | 0,1059 | 4,88 % | 0,00 % | 100,0 % |

### Compression (tâche 6.3)
| Version du réseau | Taille | Reconnaissance | FAR | Retenue |
| --- | --- | --- | --- | --- |
| float32 | 13,6 Mo | 100,0 % | 1,73 % | oui |
| int8 (quantification statique) | 3,56 Mo | 100,0 % | 5,83 % | non : FAR trop élevé |

La quantification int8 réduit la taille de 74 % sans perte de reconnaissance, mais elle augmente le FAR ; la règle de sélection (perte ≤ 2 points de reconnaissance et ≤ 1 point de FAR) l'a écartée.

## 3. Limites à citer
- Données Edge simulées (hypothèses H1–H3) ; aucune mesure sur du matériel réel.
- 5 personnes autorisées, toutes des personnalités publiques de LFW ; les images de test sont d'autres photos des **mêmes** personnes. Le réseau pré-entraîné (InsightFace) a pu voir ces personnes pendant son propre entraînement : les chiffres sont plausibles mais optimistes par rapport à un déploiement réel avec peu de photos d'inscription.
- 635 images d'inconnus seulement : un FAR de 0,47 % correspond à très peu de faux accepts (intervalle de confiance large).
- Pas de détection du vivant (photo, vidéo) : un faux accès par photo n'est pas couvert.
- Le Fog rejoue des images de test ; aucune caméra n'est branchée.
- Modèles pré-entraînés InsightFace : **recherche non commerciale** uniquement.
