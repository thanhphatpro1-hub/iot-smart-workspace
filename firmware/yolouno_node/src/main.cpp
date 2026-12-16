#include <Arduino.h>
#include <Wire.h>
#include <WiFi.h>
#include <WebServer.h>
#include <ArduinoJson.h>
#include <DHT20.h>
#include <Adafruit_NeoPixel.h>

#include "config.h"

// ============================================================================
// Centralized Hardware Pin Configuration (Yolo:UNO ESP32-S3)
// ============================================================================
constexpr uint8_t I2C_SDA_PIN = 11;
constexpr uint8_t I2C_SCL_PIN = 12;
constexpr uint8_t LED_SINGLE_PIN = 48;    // On-board D13 single LED
constexpr uint8_t LED_NEOPIXEL_PIN = 45;  // On-board RGB NeoPixel
constexpr uint8_t NEOPIXEL_COUNT = 1;
constexpr uint8_t NEOPIXEL_BRIGHTNESS = 40;

// Timing & Wi-Fi Constants (Non-blocking millis scheduling)
constexpr uint32_t TELEMETRY_INTERVAL_MS = 2000;
constexpr uint32_t WIFI_RETRY_INTERVAL_MS = 15000;
constexpr uint8_t WIFI_MAX_STA_RETRIES = 3;
constexpr uint32_t DHT_REINIT_INTERVAL_MS = 10000;
constexpr size_t SERIAL_RX_BUF_SIZE = 256;

// Fallback SoftAP Credentials (On-Device Web Server T07 — Default IP 192.168.4.1)
constexpr char SOFTAP_SSID[] = "YoloUNO-T07";
constexpr char SOFTAP_PASS[] = "12345678";

// ============================================================================
// Global Hardware & Protocol State
// ============================================================================
DHT20 dht(&Wire);
Adafruit_NeoPixel rgbLed(NEOPIXEL_COUNT, LED_NEOPIXEL_PIN, NEO_GRB + NEO_KHZ800);
WebServer server(80);

bool dhtReady = false;
bool ledState = false;
uint32_t seqCounter = 0;
float lastTemp = 0.0f;
float lastHum = 0.0f;

uint32_t lastTelemetryMs = 0;
uint32_t lastWifiRetryMs = 0;
uint8_t wifiStaRetryCount = 0;
uint32_t lastDhtReinitMs = 0;

char serialRxBuf[SERIAL_RX_BUF_SIZE];
size_t serialRxLen = 0;

// ============================================================================
// Self-Contained Light Engineering HTML Page for On-Device Web Server (T07)
// ============================================================================
static const char INDEX_HTML[] PROGMEM = R"rawliteral(<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>YoloUNO-Node-01 Monitor</title>
<style>
  :root {
    --primary: #0F4C81;
    --bg: #FFFFFF;
    --surface: #F4F6F9;
    --border: #E5E7EB;
    --text: #1F2937;
    --muted: #6B7280;
    --ok: #15803D;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    background: var(--surface);
    color: var(--text);
    padding: 20px;
  }
  .wrap { max-width: 720px; margin: 0 auto; }
  .header {
    background: var(--bg);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 16px 20px;
    margin-bottom: 16px;
    display: flex;
    justify-content: space-between;
    align-items: center;
    flex-wrap: wrap;
    gap: 8px;
  }
  h1 { font-size: 1.2rem; margin: 0; color: #111827; }
  .sub { font-size: 0.84rem; color: var(--muted); margin-top: 2px; }
  .badge {
    font-size: 0.78rem;
    font-weight: 600;
    padding: 4px 10px;
    border-radius: 6px;
    border: 1px solid var(--border);
    background: var(--surface);
    color: var(--primary);
  }
  .grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
    gap: 12px;
    margin-bottom: 16px;
  }
  .card {
    background: var(--bg);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 14px 16px;
  }
  .label {
    font-size: 0.74rem;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    color: var(--muted);
    font-weight: 600;
    margin-bottom: 6px;
  }
  .val { font-size: 1.35rem; font-weight: 700; color: #111827; }
  .mono {
    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    font-size: 0.95rem;
    color: var(--primary);
  }
  .panel {
    background: var(--bg);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 16px 20px;
  }
  .panel-title { font-size: 0.96rem; font-weight: 650; margin: 0 0 12px 0; }
  .actions { display: flex; gap: 10px; flex-wrap: wrap; }
  button {
    cursor: pointer;
    border-radius: 6px;
    padding: 9px 16px;
    font-size: 0.9rem;
    font-weight: 600;
    border: 1px solid var(--border);
  }
  .btn-on { background: var(--primary); color: #FFFFFF; border-color: var(--primary); }
  .btn-off { background: var(--bg); color: var(--text); }
  .meta { margin-top: 12px; font-size: 0.8rem; color: var(--muted); }
</style>
</head>
<body>
<div class="wrap">
  <div class="header">
    <div>
      <h1>YoloUNO-Node-01 Edge Monitor</h1>
      <div class="sub">ESP32-S3 Direct Node Web Interface (DHT20 &amp; LED Actuator)</div>
    </div>
    <div class="badge" id="statusBadge">Connecting...</div>
  </div>

  <div class="grid">
    <div class="card">
      <div class="label">Temperature</div>
      <div class="val" id="tempVal">-- &deg;C</div>
    </div>
    <div class="card">
      <div class="label">Humidity</div>
      <div class="val" id="humVal">-- %</div>
    </div>
    <div class="card">
      <div class="label">LED State</div>
      <div class="val" id="ledVal">--</div>
    </div>
    <div class="card">
      <div class="label">Node IP</div>
      <div class="val mono" id="ipVal">0.0.0.0</div>
    </div>
  </div>

  <div class="panel">
    <div class="panel-title">Actuator Control</div>
    <div class="actions">
      <button class="btn-on" onclick="setLed(1)">Turn LED ON</button>
      <button class="btn-off" onclick="setLed(0)">Turn LED OFF</button>
    </div>
    <div class="meta">
      Sequence: <span id="seqVal">0</span> &middot;
      Uptime: <span id="uptimeVal">0</span> s
    </div>
  </div>
</div>

<script>
async function refreshStatus() {
  try {
    const res = await fetch('/api/status', { cache: 'no-store' });
    if (!res.ok) throw new Error('HTTP ' + res.status);
    const d = await res.json();
    document.getElementById('tempVal').textContent = Number(d.temp).toFixed(2) + ' \u00B0C';
    document.getElementById('humVal').textContent = Number(d.hum).toFixed(2) + ' %';
    document.getElementById('ledVal').textContent = d.led ? 'ON' : 'OFF';
    document.getElementById('ipVal').textContent = d.ip || '0.0.0.0';
    document.getElementById('seqVal').textContent = d.seq;
    document.getElementById('uptimeVal').textContent = Math.floor((d.ts_ms || 0) / 1000);
    document.getElementById('statusBadge').textContent = 'Live';
  } catch (err) {
    document.getElementById('statusBadge').textContent = 'Offline';
  }
}

async function setLed(val) {
  try {
    await fetch('/api/led?state=' + val, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ value: val })
    });
    await refreshStatus();
  } catch (err) {
    document.getElementById('statusBadge').textContent = 'Error';
  }
}

refreshStatus();
setInterval(refreshStatus, 2000);
</script>
</body>
</html>
)rawliteral";

// ============================================================================
// Helper Functions
// ============================================================================
float round2(float value) {
    return roundf(value * 100.0f) / 100.0f;
}

String getNodeIpString() {
    if (WiFi.status() == WL_CONNECTED) {
        return WiFi.localIP().toString();
    }
    return WiFi.softAPIP().toString();
}

void applyLedState(bool on) {
    ledState = on;
    digitalWrite(LED_SINGLE_PIN, on ? HIGH : LOW);
    if (on) {
        // Cool engineering blue-white glow on NeoPixel synchronized with GPIO48
        rgbLed.setPixelColor(0, rgbLed.Color(30, 144, 255));
    } else {
        rgbLed.setPixelColor(0, rgbLed.Color(0, 0, 0));
    }
    rgbLed.show();
}

void buildStatusJson(JsonDocument &doc) {
    doc["seq"] = seqCounter;
    doc["temp"] = round2(lastTemp);
    doc["hum"] = round2(lastHum);
    doc["led"] = ledState ? 1 : 0;
    doc["ip"] = getNodeIpString();
    doc["ts_ms"] = millis();
}

void sendTelemetryJsonLine() {
    ++seqCounter;
    JsonDocument doc;
    buildStatusJson(doc);
    serializeJson(doc, Serial);
    Serial.println();
}

void sendAckJsonLine(long reqId) {
    JsonDocument doc;
    doc["ack_id"] = reqId;
    doc["led"] = ledState ? 1 : 0;
    serializeJson(doc, Serial);
    Serial.println();
}

// ============================================================================
// Sensor & Wi-Fi Maintenance (Non-Blocking)
// ============================================================================
void readDht20NonBlocking() {
    uint32_t now = millis();
    if (!dhtReady) {
        if (now - lastDhtReinitMs >= DHT_REINIT_INTERVAL_MS) {
            lastDhtReinitMs = now;
            dhtReady = dht.begin();
        }
        if (!dhtReady) {
            return;
        }
    }

    int status = dht.read();
    if (status == DHT20_OK) {
        float t = dht.getTemperature();
        float h = dht.getHumidity();
        if (!isnan(t) && !isnan(h)) {
            lastTemp = t;
            lastHum = h;
        }
    } else {
        // Sensor disconnected or transient bus error: stay responsive and re-probe later
        dhtReady = false;
        lastDhtReinitMs = now;
    }
}

void maintainWiFiNonBlocking() {
    if (WiFi.status() == WL_CONNECTED) {
        wifiStaRetryCount = 0;
        return;
    }
    if (wifiStaRetryCount >= WIFI_MAX_STA_RETRIES) {
        return;
    }
    uint32_t now = millis();
    if (now - lastWifiRetryMs >= WIFI_RETRY_INTERVAL_MS) {
        lastWifiRetryMs = now;
        ++wifiStaRetryCount;
        WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
    }
}

// ============================================================================
// Serial Command Handling (PC -> Yolo:UNO JSON Contract)
// ============================================================================
void handleSerialCommandLine(const char *line) {
    JsonDocument doc;
    DeserializationError err = deserializeJson(doc, line);
    if (err) {
        return;
    }

    const char *cmd = doc["cmd"] | "";
    if (strcmp(cmd, "setLed") != 0) {
        return;
    }
    if (!doc["req_id"].is<long>() && !doc["req_id"].is<int>()) {
        return;
    }

    bool targetLed = false;
    if (doc["value"].is<bool>()) {
        targetLed = doc["value"].as<bool>();
    } else if (doc["value"].is<int>() || doc["value"].is<long>()) {
        targetLed = (doc["value"].as<long>() != 0);
    } else {
        return;
    }

    long reqId = doc["req_id"].as<long>();
    applyLedState(targetLed);
    sendAckJsonLine(reqId);
}

void pollSerialCommands() {
    while (Serial.available() > 0) {
        char ch = static_cast<char>(Serial.read());
        if (ch == '\r') {
            continue;
        }
        if (ch == '\n') {
            if (serialRxLen > 0) {
                serialRxBuf[serialRxLen] = '\0';
                handleSerialCommandLine(serialRxBuf);
                serialRxLen = 0;
            }
            continue;
        }
        if (serialRxLen < SERIAL_RX_BUF_SIZE - 1) {
            serialRxBuf[serialRxLen++] = ch;
        } else {
            // Reset oversized line safely without blocking
            serialRxLen = 0;
        }
    }
}

// ============================================================================
// On-Device Web Server Routes (Port 80 — Technology T07)
// ============================================================================
void sendLedActionResponse(bool ok) {
    JsonDocument doc;
    doc["ok"] = ok;
    doc["led"] = ledState ? 1 : 0;
    doc["ts_ms"] = millis();
    String out;
    serializeJson(doc, out);
    server.send(ok ? 200 : 400, "application/json", out);
}

void handleRoot() {
    server.send_P(200, "text/html", INDEX_HTML);
}

void handleApiStatus() {
    JsonDocument doc;
    buildStatusJson(doc);
    String out;
    serializeJson(doc, out);
    server.send(200, "application/json", out);
}

void handleApiLedPost() {
    bool parsed = false;
    bool targetLed = ledState;

    if (server.hasArg("state")) {
        String s = server.arg("state");
        s.trim();
        s.toLowerCase();
        if (s == "1" || s == "true" || s == "on") {
            targetLed = true;
            parsed = true;
        } else if (s == "0" || s == "false" || s == "off") {
            targetLed = false;
            parsed = true;
        }
    }

    if (!parsed && server.hasArg("plain")) {
        String body = server.arg("plain");
        JsonDocument doc;
        if (!deserializeJson(doc, body)) {
            JsonVariant v = doc["value"].isNull() ? doc["state"] : doc["value"];
            if (v.is<bool>()) {
                targetLed = v.as<bool>();
                parsed = true;
            } else if (v.is<int>() || v.is<long>()) {
                targetLed = (v.as<long>() != 0);
                parsed = true;
            }
        }
    }

    if (!parsed) {
        sendLedActionResponse(false);
        return;
    }

    applyLedState(targetLed);
    sendLedActionResponse(true);
}

void handleLedOn() {
    applyLedState(true);
    sendLedActionResponse(true);
}

void handleLedOff() {
    applyLedState(false);
    sendLedActionResponse(true);
}

void setupWebServer() {
    server.on("/", HTTP_GET, handleRoot);
    server.on("/api/status", HTTP_GET, handleApiStatus);
    server.on("/api/led", HTTP_POST, handleApiLedPost);
    server.on("/led/on", HTTP_GET, handleLedOn);
    server.on("/led/off", HTTP_GET, handleLedOff);
    server.begin();
}

// ============================================================================
// Arduino Entry Points
// ============================================================================
void setup() {
    Serial.begin(115200);
    unsigned long waitStart = millis();
    while (!Serial && (millis() - waitStart < 1500)) {
        delay(10);
    }

    pinMode(LED_SINGLE_PIN, OUTPUT);
    rgbLed.begin();
    rgbLed.setBrightness(NEOPIXEL_BRIGHTNESS);
    applyLedState(false);

    Wire.begin(I2C_SDA_PIN, I2C_SCL_PIN);
    dhtReady = dht.begin();
    lastDhtReinitMs = millis();

    WiFi.mode(WIFI_AP_STA);
    WiFi.softAP(SOFTAP_SSID, SOFTAP_PASS);
    WiFi.setSleep(false);
    WiFi.setAutoReconnect(true);
    WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
    WiFi.setTxPower(WIFI_POWER_8_5dBm);
    lastWifiRetryMs = millis();

    setupWebServer();
    lastTelemetryMs = millis();
}

void loop() {
    server.handleClient();
    pollSerialCommands();
    maintainWiFiNonBlocking();

    uint32_t now = millis();
    if (now - lastTelemetryMs >= TELEMETRY_INTERVAL_MS) {
        lastTelemetryMs = now;
        readDht20NonBlocking();
        sendTelemetryJsonLine();
    }

    delay(2);
}
