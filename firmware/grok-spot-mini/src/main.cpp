#include <Arduino.h>
#include <HTTPClient.h>
#include <TFT_eSPI.h>
#include <WiFi.h>
#include <ArduinoJson.h>
#if __has_include("config.h")
#include "config.h"
#else
#include "config.h.example"
#endif

TFT_eSPI tft;
static bool lastWink = false;

static void chirp() {
  pinMode(PIEZO_PIN, OUTPUT);
  for (int i = 0; i < 2; i++) {
    tone(PIEZO_PIN, 880 + i * 220, 80);
    delay(100);
  }
  noTone(PIEZO_PIN);
}

static void drawIdle(const char *line1, const char *line2, bool wink, float ring) {
  tft.fillScreen(TFT_BLACK);
  uint16_t ringColor = wink ? TFT_MAGENTA : TFT_CYAN;
  int radius = 110;
  tft.drawCircle(120, 120, radius, ringColor);
  int inner = radius - 12;
  if (ring > 0.02f) {
    tft.drawCircle(120, 120, inner, wink ? TFT_MAGENTA : TFT_GOLD);
  }
  tft.setTextDatum(MC_DATUM);
  tft.setTextColor(TFT_CYAN, TFT_BLACK);
  tft.drawString("GROK MINI", 120, 70, 2);
  tft.setTextColor(wink ? TFT_MAGENTA : TFT_WHITE, TFT_BLACK);
  tft.drawString(wink ? ";)" : line1, 120, 120, 2);
  tft.setTextColor(TFT_SILVER, TFT_BLACK);
  tft.drawString(line2, 120, 160, 1);
}

void setup() {
  Serial.begin(115200);
  tft.init();
  tft.setRotation(0);
  drawIdle("Wi-Fi...", GROK_SPOT_HOST, false, 0);
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  uint32_t start = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - start < 20000) {
    delay(250);
  }
}

void loop() {
  if (WiFi.status() != WL_CONNECTED) {
    drawIdle("No Wi-Fi", "retry", false, 0);
    delay(2000);
    WiFi.reconnect();
    return;
  }

  HTTPClient http;
  String url = String("http://") + GROK_SPOT_HOST + ":" + String(GROK_SPOT_PORT) + GROK_SPOT_STATUS_PATH;
  http.setTimeout(2500);
  http.begin(url);
  int code = http.GET();
  if (code != 200) {
    drawIdle("Spot offline", url.c_str(), false, 0);
    http.end();
    delay(POLL_MS);
    return;
  }
  String body = http.getString();
  http.end();

  JsonDocument doc;
  DeserializationError err = deserializeJson(doc, body);
  if (err) {
    delay(POLL_MS);
    return;
  }
  bool wink = doc["wink"] | false;
  const char *caption = doc["caption"] | "Grok Spot";
  const char *mode = doc["mode"] | "idle";
  float ring = 0.0f;
  if (doc["usage"].is<JsonObject>()) {
    ring = doc["usage"]["fraction_used"] | 0.0f;
  }
  drawIdle(mode, caption, wink, ring);
  if (wink && !lastWink) {
    chirp();
  }
  lastWink = wink;
  delay(POLL_MS);
}
