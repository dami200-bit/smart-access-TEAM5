/*
  Smart Access - Equipe 05 - Jalon 3
  Noeud Edge : ESP32 (Wokwi) - 3 capteurs, 4 taches FreeRTOS, MQTT, porte (servo + LED)

  Capteurs : PIR (GPIO27, interruption), HC-SR04 (TRIG 5 / ECHO 18), LDR (GPIO34, analogique)
  Sorties  : servo porte (GPIO13), LED verte (GPIO26), LED rouge (GPIO25)
  Biblios  : PubSubClient, ArduinoJson (v7), ESP32Servo
  Jalon 3  : classifieur TinyML des conditions de capture (model_edge.h, genere par le notebook Kaggle)
  Note     : PubSubClient publie en QoS 0 seulement. L'acquittement est applicatif :
             la decision du Fog (fog/decision, QoS 1 cote Fog) + temporisation de 3 s (mode sur).
*/
#include <WiFi.h>
#include <PubSubClient.h>
#include <ArduinoJson.h>
#include <ESP32Servo.h>
#include <time.h>
#include "model_edge.h"   // modele quantifie (foret d'arbres), 2e fichier du projet Wokwi

// ---------- Configuration ----------
#define PFX "m2i2a/equipe05/"                 // prefixe unique de l'equipe
const char* WIFI_SSID = "Wokwi-GUEST";
const char* WIFI_PASS = "";
const char* MQTT_HOST = "broker.emqx.io";      // option A (F.4) ; aucun mot de passe dans le projet public
const int   MQTT_PORT = 1883;
const char* NODE_ID   = "edge05";

#define T_CAPTEURS  PFX "edge/capteurs"
#define T_EVENEMENT PFX "edge/evenement"
#define T_ALERTE    PFX "edge/alerte"
#define T_STATUT    PFX "edge/statut"
#define T_DECISION  PFX "fog/decision"

// ---------- Broches ----------
const int PIN_PIR = 27, PIN_TRIG = 5, PIN_ECHO = 18, PIN_LDR = 34;
const int PIN_SERVO = 13, PIN_LED_V = 26, PIN_LED_R = 25;

// ---------- Parametres (valeurs choisies, a calibrer) ----------
const uint32_t PERIODE_ACQ_MS   = 100;    // 10 Hz
const uint32_t PERIODE_PUBLI_MS = 5000;   // publication periodique des mesures
const uint32_t RECHERCHE_MAX_MS = 2000;   // delai pour obtenir de bonnes conditions apres le PIR
const uint32_t ATTENTE_DECISION_MS = 3000;// mode sur : sans decision, porte fermee
const uint32_t OUVERTURE_MS     = 5000;
const uint32_t ANTIREBOND_MS    = 200;
const float DIST_MIN_OK = 30.0, DIST_MAX_OK = 100.0;  // cm
const float LUX_MIN_OK  = 0.30;                        // luminosite normalisee 0..1
const int   ERREURS_MAX = 10;

// ---------- Types ----------
struct Mesure    { float d; float lux; uint8_t pir; uint32_t ts; };
struct Evenement { uint8_t type; Mesure m; };        // 0 presence, 1 alerte capteur, 2 timeout decision
struct Decision  { bool autorise; char id[24]; };
struct Etat      { Mesure derniere; bool attente; uint32_t tEnvoi; bool capteurDef; };

// ---------- Objets FreeRTOS ----------
QueueHandle_t qMesures, qEvenements, qDecisions;
SemaphoreHandle_t semPresence, semTick, semPubli, mutexEtat;
TimerHandle_t timerAcq, timerPubli;
Etat etat = {};
Servo servo;
WiFiClient net;
PubSubClient mqtt(net);
volatile uint32_t dernierPir = 0;

uint32_t getTs() { time_t t = time(nullptr); return (t > 1700000000) ? (uint32_t)t : millis() / 1000; }

// ---------- Interruption PIR + timers ----------
void IRAM_ATTR isrPir() {
  uint32_t now = millis();
  if (now - dernierPir > ANTIREBOND_MS) {                // anti-rebond logiciel
    dernierPir = now;
    BaseType_t w = pdFALSE;
    xSemaphoreGiveFromISR(semPresence, &w);
    if (w) portYIELD_FROM_ISR();
  }
}
void cbAcq(TimerHandle_t)   { xSemaphoreGive(semTick); }
void cbPubli(TimerHandle_t) { xSemaphoreGive(semPubli); }

// ---------- Capteurs ----------
float lireDistance() {                                    // cm, NAN si invalide
  digitalWrite(PIN_TRIG, LOW);  delayMicroseconds(2);
  digitalWrite(PIN_TRIG, HIGH); delayMicroseconds(10);
  digitalWrite(PIN_TRIG, LOW);
  unsigned long us = pulseIn(PIN_ECHO, HIGH, 30000);
  if (us == 0) return NAN;
  float d = us * 0.0343f / 2.0f;
  return (d < 2.0f || d > 400.0f) ? NAN : d;
}
float lireLux() { return analogRead(PIN_LDR) / 4095.0f; }  // normalisee 0..1 (a calibrer)

float mediane5(const float* v) {
  float t[5]; memcpy(t, v, sizeof(t));
  for (int i = 0; i < 4; i++) for (int j = 0; j < 4 - i; j++) if (t[j] > t[j+1]) { float x = t[j]; t[j] = t[j+1]; t[j+1] = x; }
  return t[2];
}

// ---------- Tache 1 : acquisition (priorite 3, 100 ms) ----------
void taskAcq(void*) {
  float fenD[5] = {100,100,100,100,100}, fenL[5] = {1,1,1,1,1};
  int idx = 0, erreurs = 0; float derniereD = 100;
  for (;;) {
    xSemaphoreTake(semTick, portMAX_DELAY);
    float d = lireDistance();
    if (isnan(d)) { erreurs++; d = derniereD; } else { erreurs = 0; derniereD = d; }
    fenD[idx] = d; fenL[idx] = lireLux(); idx = (idx + 1) % 5;
    float lux = 0; for (int i = 0; i < 5; i++) lux += fenL[i]; lux /= 5.0f;   // moyenne glissante
    Mesure m = { mediane5(fenD), lux, (uint8_t)digitalRead(PIN_PIR), getTs() };

    xSemaphoreTake(mutexEtat, portMAX_DELAY);
    bool etaitDef = etat.capteurDef;
    etat.derniere = m;
    etat.capteurDef = (erreurs >= ERREURS_MAX);
    bool nouvelleAlerte = etat.capteurDef && !etaitDef;
    xSemaphoreGive(mutexEtat);

    xQueueSend(qMesures, &m, 0);                          // non bloquant
    if (nouvelleAlerte) { Evenement e = {1, m}; xQueueSend(qEvenements, &e, 0); }
  }
}

// ---------- Tache 2 : traitement (priorite 2, sur evenement) ----------
#define UTILISER_MODELE 1      // 1 = classifieur TinyML (model_edge.h) ; 0 = regles a seuils du jalon 2
uint8_t scoreModele(const Mesure& m) {                      // meme quantification que le notebook : d en 1/10 cm, lux en 1/1000
  int dd = (int)lroundf(m.d * 10.0f);   if (dd < 0) dd = 0; if (dd > 32000) dd = 32000;
  int ll = (int)lroundf(m.lux * 1000.0f); if (ll < 0) ll = 0; if (ll > 1000) ll = 1000;
  return model_edge_score((int16_t)dd, (int16_t)ll);
}
bool conditionsOK(const Mesure& m) {
#if UTILISER_MODELE
  return scoreModele(m) >= MODEL_SEUIL;
#else
  return m.d >= DIST_MIN_OK && m.d <= DIST_MAX_OK && m.lux >= LUX_MIN_OK;
#endif
}

void taskTraitement(void*) {
  bool recherche = false; uint32_t t0 = 0;
  for (;;) {
    Mesure m;
    if (xQueueReceive(qMesures, &m, portMAX_DELAY) != pdTRUE) continue;
    xSemaphoreTake(mutexEtat, portMAX_DELAY);
    bool attente = etat.attente, def = etat.capteurDef;
    xSemaphoreGive(mutexEtat);

    if (xSemaphoreTake(semPresence, 0) == pdTRUE && !attente && !def) { recherche = true; t0 = millis(); }
    if (!recherche) continue;
    if (conditionsOK(m)) {                                 // conditions de capture correctes
      Evenement e = {0, m};
      xQueueSend(qEvenements, &e, 0);
      recherche = false;
    } else if (millis() - t0 > RECHERCHE_MAX_MS) {         // conditions insuffisantes : rien envoye au Fog
      Serial.printf("[TRAIT] conditions insuffisantes d=%.1f lux=%.2f\n", m.d, m.lux);
      recherche = false;
    }
  }
}

// ---------- Reception MQTT (appelee dans taskCom) ----------
void onMessage(char* topic, byte* payload, unsigned int len) {
  JsonDocument doc;
  if (deserializeJson(doc, payload, len)) return;
  Decision d; d.autorise = doc["autorise"] | false;
  strlcpy(d.id, doc["id"] | "inconnu", sizeof(d.id));
  xQueueSend(qDecisions, &d, 0);
}

void publier(const char* topic, JsonDocument& doc, bool retained = false) {
  char buf[256]; size_t n = serializeJson(doc, buf, sizeof(buf));
  mqtt.publish(topic, (const uint8_t*)buf, n, retained);
  Serial.printf("[MQTT] %s %s\n", topic, buf);
}

// ---------- Tache 3 : communication (priorite 1) ----------
void connecterMqtt() {
  if (WiFi.status() != WL_CONNECTED) {
    Serial.println("[WIFI] En attente de connexion...");
    return;
  }

  String cid = String(NODE_ID) + "-" + String((uint32_t)esp_random(), HEX);

  if (mqtt.connect(cid.c_str(), nullptr, nullptr, T_STATUT, 1, true,
                   "{\"id\":\"edge05\",\"etat\":\"hors_ligne\"}")) {
    mqtt.publish(T_STATUT, "{\"id\":\"edge05\",\"etat\":\"en_ligne\"}", true);
    mqtt.subscribe(T_DECISION, 1);
    Serial.println("[MQTT] connecte");
  }
}

void taskCom(void*) {
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  mqtt.setServer(MQTT_HOST, MQTT_PORT);
  mqtt.setBufferSize(512);
  mqtt.setCallback(onMessage);
  configTime(0, 0, "pool.ntp.org");
  uint32_t dernierEssai = 0;
  for (;;) {
    if (!mqtt.connected()) {
      if (millis() - dernierEssai > 2000) { dernierEssai = millis(); connecterMqtt(); }
    } else {
      mqtt.loop();
      Evenement e;
      if (xQueueReceive(qEvenements, &e, pdMS_TO_TICKS(20)) == pdTRUE) {
        JsonDocument doc; doc["id"] = NODE_ID; doc["ts"] = e.m.ts;
        if (e.type == 0) {
          doc["evt"] = "presence"; doc["pir"] = 1; doc["d"] = round(e.m.d * 10) / 10.0; doc["lux"] = round(e.m.lux * 100) / 100.0; doc["ok"] = 1; doc["p"] = scoreModele(e.m);
          publier(T_EVENEMENT, doc);
          xSemaphoreTake(mutexEtat, portMAX_DELAY); etat.attente = true; etat.tEnvoi = millis(); xSemaphoreGive(mutexEtat);
        } else {
          doc["alerte"] = (e.type == 1) ? "capteur_distance_defaillant" : "timeout_decision";
          publier(T_ALERTE, doc);
        }
      }
      if (xSemaphoreTake(semPubli, 0) == pdTRUE) {          // publication periodique
        xSemaphoreTake(mutexEtat, portMAX_DELAY); Mesure m = etat.derniere; xSemaphoreGive(mutexEtat);
        JsonDocument doc; doc["id"] = NODE_ID; doc["pir"] = m.pir; doc["d"] = round(m.d * 10) / 10.0; doc["lux"] = round(m.lux * 100) / 100.0; doc["ts"] = m.ts;
        publier(T_CAPTEURS, doc);
      }
    }
    vTaskDelay(pdMS_TO_TICKS(5));
  }
}

// ---------- Tache 4 : porte (priorite 2) ----------
void taskPorte(void*) {
  bool ouverte = false; uint32_t tOuv = 0;
  for (;;) {
    Decision d;
    if (xQueueReceive(qDecisions, &d, pdMS_TO_TICKS(100)) == pdTRUE) {
      xSemaphoreTake(mutexEtat, portMAX_DELAY); bool attendait = etat.attente; etat.attente = false; xSemaphoreGive(mutexEtat);
      if (attendait && d.autorise) {
        servo.write(90); digitalWrite(PIN_LED_V, HIGH); digitalWrite(PIN_LED_R, LOW); ouverte = true; tOuv = millis();
        Serial.printf("[PORTE] OUVERTE pour %s\n", d.id);
      } else {
        digitalWrite(PIN_LED_R, HIGH); digitalWrite(PIN_LED_V, LOW); servo.write(0);
        Serial.println("[PORTE] refus : porte fermee");
      }
    }
    if (ouverte && millis() - tOuv > OUVERTURE_MS) {        // refermeture automatique
      servo.write(0); digitalWrite(PIN_LED_V, LOW); ouverte = false; Serial.println("[PORTE] refermee");
    }
    xSemaphoreTake(mutexEtat, portMAX_DELAY);
    bool timeout = etat.attente && (millis() - etat.tEnvoi > ATTENTE_DECISION_MS);
    if (timeout) etat.attente = false;
    xSemaphoreGive(mutexEtat);
    if (timeout) {                                          // mode sur : pas de decision => porte fermee
      servo.write(0); digitalWrite(PIN_LED_R, HIGH); digitalWrite(PIN_LED_V, LOW);
      Evenement e = {2, {0, 0, 0, getTs()}}; xQueueSend(qEvenements, &e, 0);
      Serial.println("[PORTE] timeout decision : mode sur");
    }
  }
}

void setup() {
  Serial.begin(115200);
  pinMode(PIN_PIR, INPUT); pinMode(PIN_TRIG, OUTPUT); pinMode(PIN_ECHO, INPUT);
  pinMode(PIN_LED_V, OUTPUT); pinMode(PIN_LED_R, OUTPUT);
  servo.setPeriodHertz(50); servo.attach(PIN_SERVO, 500, 2400); servo.write(0);
  analogReadResolution(12);

  mutexEtat   = xSemaphoreCreateMutex();
  semPresence = xSemaphoreCreateBinary();
  semTick     = xSemaphoreCreateBinary();
  semPubli    = xSemaphoreCreateBinary();
  qMesures    = xQueueCreate(8, sizeof(Mesure));
  qEvenements = xQueueCreate(4, sizeof(Evenement));
  qDecisions  = xQueueCreate(4, sizeof(Decision));
  timerAcq    = xTimerCreate("acq",   pdMS_TO_TICKS(PERIODE_ACQ_MS),   pdTRUE, nullptr, cbAcq);
  timerPubli  = xTimerCreate("publi", pdMS_TO_TICKS(PERIODE_PUBLI_MS), pdTRUE, nullptr, cbPubli);

  attachInterrupt(digitalPinToInterrupt(PIN_PIR), isrPir, RISING);
  xTaskCreatePinnedToCore(taskAcq,        "acq",   4096, nullptr, 3, nullptr, 1);
  xTaskCreatePinnedToCore(taskTraitement, "trait", 4096, nullptr, 2, nullptr, 1);
  xTaskCreatePinnedToCore(taskPorte,      "porte", 4096, nullptr, 2, nullptr, 1);
  xTaskCreatePinnedToCore(taskCom,        "com",   8192, nullptr, 1, nullptr, 0);
  xTimerStart(timerAcq, 0); xTimerStart(timerPubli, 0);
  Serial.println("[BOOT] Smart Access Edge pret");
}

void loop() { vTaskDelete(nullptr); }
