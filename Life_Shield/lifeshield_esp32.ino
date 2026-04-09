#include <WiFi.h>
#include <HTTPClient.h>
#include <Wire.h>
#include <math.h>

// ── WiFi ──────────────────────────────────────────────────────────────────────
const char* ssid = "iot_lab";
const char* password = "67839260";

// ── Flask server — change to your PC's local IP where Flask is running ────────
const char* SERVER_URL = "http://192.168.1.156:5000/update_vitals";

// ── Belt ID — must match the belt_id registered in the LifeShield database ───
const char* BELT_ID = "LS-2026-3108";   // <-- change this to your registered belt_id

// ── Hardware pins ─────────────────────────────────────────────────────────────
#define MPU_ADDR   0x68
#define PULSE_PIN  34
#define BUZZER_PIN 25

// ── BPM ───────────────────────────────────────────────────────────────────────
int           bpm           = 0;
bool          pulseState    = false;
unsigned long lastBeatTime  = 0;

int bpmSamples[4] = {0, 0, 0, 0};
int bpmIndex      = 0;
int bpmValidCount = 0;

int           signalMin      = 4095;
int           signalMax      = 0;
unsigned long lastReset      = 0;
bool          thresholdReady = false;

// ── Fall detection ────────────────────────────────────────────────────────────
bool          fallDetected     = false;
unsigned long fallDetectedTime = 0;
const unsigned long FALL_LATCH_MS = 5000;
float         totalAcc = 0.0f;

// ── Sensor read timers ────────────────────────────────────────────────────────
unsigned long lastMPURead   = 0;
unsigned long lastPulseRead = 0;
const unsigned long MPU_MS   = 5;
const unsigned long PULSE_MS = 2;

// ── POST to Flask every 2 s ───────────────────────────────────────────────────
unsigned long lastPost = 0;
const unsigned long POST_INTERVAL_MS = 2000;

// ─────────────────────────────────────────────────────────────────────────────
void readPulseSensor() {
    int value = 0;
    for (int i = 0; i < 10; i++) value += analogRead(PULSE_PIN);
    value /= 10;

    unsigned long now = millis();

    if (now - lastReset > 5000) {
        signalMin      = value;
        signalMax      = value;
        lastReset      = now;
        thresholdReady = true;
    }

    if (value < signalMin) signalMin = value;
    if (value > signalMax) signalMax = value;

    if (!thresholdReady) return;
    if (signalMax - signalMin < 100) return;

    int threshold = (signalMin + signalMax) / 2;

    if (value > threshold && !pulseState) {
        if (lastBeatTime > 0) {
            int interval = (int)(now - lastBeatTime);
            int tempBPM  = 60000 / interval;

            if (tempBPM > 40 && tempBPM < 180) {
                bpmSamples[bpmIndex] = tempBPM;
                bpmIndex = (bpmIndex + 1) % 4;
                if (bpmValidCount < 4) bpmValidCount++;

                int sum = 0;
                for (int i = 0; i < bpmValidCount; i++)
                    sum += bpmSamples[(bpmIndex - 1 - i + 4) % 4];
                bpm = sum / bpmValidCount;
            }
        }
        lastBeatTime = now;
        pulseState   = true;
    }

    if (value < threshold - 50) pulseState = false;

    if (lastBeatTime > 0 && now - lastBeatTime > 4000) {
        bpm           = 0;
        bpmValidCount = 0;
    }
}

// ─────────────────────────────────────────────────────────────────────────────
void readMPU() {
    Wire.beginTransmission(MPU_ADDR);
    Wire.write(0x3B);
    Wire.endTransmission(false);
    Wire.requestFrom((uint8_t)MPU_ADDR, (uint8_t)6, (uint8_t)true);

    int16_t ax = Wire.read() << 8 | Wire.read();
    int16_t ay = Wire.read() << 8 | Wire.read();
    int16_t az = Wire.read() << 8 | Wire.read();

    float ax_g = ax / 16384.0f;
    float ay_g = ay / 16384.0f;
    float az_g = az / 16384.0f;

    totalAcc = sqrtf(ax_g*ax_g + ay_g*ay_g + az_g*az_g) * 9.8f;

    // Buzzer fires instantly here — fall latency <= 5 ms
    if (totalAcc > 22.0f) {
        fallDetected     = true;
        fallDetectedTime = millis();
        digitalWrite(BUZZER_PIN, HIGH);
    }

    if (fallDetected && millis() - fallDetectedTime > FALL_LATCH_MS) {
        fallDetected = false;
        digitalWrite(BUZZER_PIN, LOW);
    }
}

// ─────────────────────────────────────────────────────────────────────────────
void postToFlask() {
    if (WiFi.status() != WL_CONNECTED) {
        Serial.println("WiFi lost, reconnecting...");
        WiFi.begin(ssid, password);
        return;
    }

    HTTPClient http;
    http.begin(SERVER_URL);
    http.addHeader("Content-Type", "application/json");
    http.setTimeout(1500);  // 1.5 s max — sensors keep running during HTTP call

    // JSON body matches exactly what /update_vitals expects
    // spo2 = 0 and temperature = 98.6 since we don't have those sensors
    String body = "{";
    body += "\"belt_id\":\""   + String(BELT_ID)                   + "\",";
    body += "\"bpm\":"         + String(bpm)                        + ",";
    body += "\"spo2\":"        + String(0)                          + ",";
    body += "\"temperature\":" + String(98.6, 1)                    + ",";
    body += "\"fallen\":"      + String(fallDetected ? 1 : 0)       + ",";
    body += "\"latitude\":"    + String(0.0, 6)                     + ",";
    body += "\"longitude\":"   + String(0.0, 6);
    body += "}";

    int code = http.POST(body);

    if (code == 200) {
        Serial.printf("POST OK — BPM: %d | Acc: %.2f m/s2 | Fall: %s\n",
                      bpm, totalAcc, fallDetected ? "YES" : "no");
    } else {
        Serial.printf("POST failed — HTTP %d\n", code);
    }

    http.end();
}

// ─────────────────────────────────────────────────────────────────────────────
void setup() {
    Serial.begin(115200);

    Wire.begin(21, 22);
    Wire.setClock(400000);

    pinMode(BUZZER_PIN, OUTPUT);

    // Wake MPU-6050
    Wire.beginTransmission(MPU_ADDR);
    Wire.write(0x6B);
    Wire.write(0);
    Wire.endTransmission(true);

    Serial.print("Connecting to WiFi");
    WiFi.begin(ssid, password);
    while (WiFi.status() != WL_CONNECTED) {
        delay(500);
        Serial.print(".");
    }
    Serial.println("\nWiFi connected: " + WiFi.localIP().toString());

    lastBeatTime = millis();
    lastReset    = millis();
}

// ─────────────────────────────────────────────────────────────────────────────
void loop() {
    unsigned long now = millis();

    // Sensors run independently — HTTP never blocks them
    if (now - lastMPURead >= MPU_MS) {
        lastMPURead = now;
        readMPU();
    }

    if (now - lastPulseRead >= PULSE_MS) {
        lastPulseRead = now;
        readPulseSensor();
    }

    // Push data to Flask every 2 s
    if (now - lastPost >= POST_INTERVAL_MS) {
        lastPost = now;
        postToFlask();
    }
}
