# \# Smart Access – Équipe 5 (M2 I2A) – Jalon 2

# 

# Système intelligent de contrôle d'accès par reconnaissance faciale, basé sur une architecture \*\*Edge – Fog – Cloud\*\*.

# 

# \- \*\*Edge :\*\* ESP32 et capteurs, simulés avec Wokwi.

# \- \*\*Fog :\*\* traitement des événements avec Docker et MQTT.

# \- \*\*Cloud :\*\* partie prévue pour le jalon 3.

# 

# \## 1. Structure du projet

# 

# \- `edge/` : firmware ESP32 (`sketch.ino`), circuit Wokwi (`diagram.json`) et bibliothèques (`libraries.txt`).

# \- `fog/` : configuration Docker (`docker-compose.yml`, `Dockerfile`), programme de traitement (`fog\_sim.py`) et configuration du broker Mosquitto (`mosquitto/config/`).

# \- `cloud/` et `ia/` : composants prévus pour le jalon 3.

# 

# \## 2. Lancer le service Fog

# 

# Ouvrir un terminal Windows et accéder au dossier Fog :

# 

# ```cmd

# cd C:\\smart-access\\fog

# ```

# 

# \### Étape 1 : Créer le mot de passe MQTT

# 

# Exécuter la commande suivante en remplaçant `MOT\_DE\_PASSE` par un mot de passe personnel :

# 

# ```cmd

# docker run --rm -v "%cd%\\mosquitto\\config:/mosquitto/config" eclipse-mosquitto:2 mosquitto\_passwd -c -b /mosquitto/config/passwd fog05 MOT\_DE\_PASSE

# ```

# 

# \### Étape 2 : Configurer les variables d'environnement

# 

# Copier le fichier `.env.example` vers `.env`, puis renseigner le même mot de passe MQTT dans le fichier `.env`.

# 

# \### Étape 3 : Démarrer les services

# 

# ```cmd

# docker compose up -d --build

# ```

# 

# \### Étape 4 : Consulter les journaux du Fog

# 

# ```cmd

# docker compose logs -f fog

# ```

# 

# \## 3. Lancer la simulation Edge

# 

# Projet Wokwi :  

# https://wokwi.com/projects/482487556645116929

# 

# 1\. Ouvrir le projet Wokwi.

# 2\. Lancer la simulation.

# 3\. Cliquer sur le capteur PIR.

# 4\. Sélectionner « Simulate motion » pour simuler une détection de mouvement.

# 

# \## 4. Sécurité

# 

# Les fichiers contenant des informations sensibles ne doivent jamais être publiés sur GitHub.

# 

# Les fichiers `.env`, `mosquitto/config/passwd` et le dossier `mosquitto/data/` sont exclus du suivi Git grâce au fichier `.gitignore`.

# 

# Le fichier `.env.example` est fourni comme modèle de configuration, sans mot de passe personnel.

