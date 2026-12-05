# Prototype du jalon 2 – scénarios de test et résultats

Simulation Wokwi + Fog Docker (`sa-mosquitto`, `sa-fog`). Résultats observés, sans mesure de performance.

| Scénario | Action | Résultat observé |
| --- | --- | --- |
| T1 – accès autorisé | Distance 60–90 cm, lumière suffisante, présence PIR, décision « autorisé » | Conforme : `[PORTE] OUVERTE`, servo et LED verte, refermeture après environ 5 s |
| T2 – accès refusé | Même situation, décision « refusé » | Conforme : `[PORTE] refus : porte fermee`, LED rouge |
| T3 – conditions insuffisantes | Distance 252 cm, présence PIR | Conforme : `[TRAIT] conditions insuffisantes`, aucun événement envoyé |
| T4 – Fog arrêté | `docker compose stop fog`, présence PIR | Conforme : `timeout decision : mode sur` après 3 s, alerte `timeout_decision`, LED rouge |
| T5 – capteur défaillant | Fil ECHO supprimé, présence PIR | Conforme : alerte `capteur_distance_defaillant`, aucune ouverture ; fonctionnement normal après rebranchement |

## Limites
- Broker public parfois instable (reconnexion automatique de l'Edge ; pont Mosquitto intermittent).
- PubSubClient publie en QoS 0 (acquittement applicatif).
- En cas de panne du capteur de distance, la valeur `d` publiée reste figée.
- Le « 0 ms » du Fog ne mesure que le calcul du bouchon, pas la latence de bout en bout.
- Seuils (30–100 cm, 0,30) non calibrés sur du matériel réel.
