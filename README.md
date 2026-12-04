# Smart Access – Équipe 5 (M2 I2A) – Jalon 2

Système de contrôle d'accès par reconnaissance faciale : Edge (ESP32 sous Wokwi) – Fog (Docker) – Cloud.

## Contenu
- `edge/` : firmware ESP32 (`sketch.ino`), circuit Wokwi (`diagram.json`), `libraries.txt`
- `fog/` : `docker-compose.yml`, `Dockerfile`, `fog_sim.py`, configuration Mosquitto (`mosquitto/config/`)
- `cloud/`, `ia/` : prévus pour le jalon 3

## Lancer le Fog
1. Créer le mot de passe MQTT :
   `docker run --rm -v "%cd%\mosquitto\config:/mosquitto/config" eclipse-mosquitto:2 mosquitto_passwd -c -b /mosquitto/config/passwd fog05 <MOT_DE_PASSE>`
2. Copier `.env.example` en `.env` et y mettre le même mot de passe.
3. `docker compose up -d --build` puis `docker compose logs -f fog`

## Edge
Ouvrir le projet Wokwi (lien dans le dossier du jalon 2), lancer la simulation, cliquer sur le PIR puis « Simulate motion ».

Les mots de passe ne sont jamais versionnés (`.env` et `passwd` sont dans `.gitignore`).
