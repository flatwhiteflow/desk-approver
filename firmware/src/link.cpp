#include "link.h"
#include <Arduino.h>
#include "daily.h"
#include "music.h"
#include "pres.h"
#include "apps.h"
#include "ui.h"

static const size_t MAX_LINE = 4096;
static char *buf;
static size_t len = 0;
static bool overflow = false;
static uint32_t last_rx = 0;
static bool connected = false;

void link_send(JsonDocument &doc) {
  serializeJson(doc, Serial);
  Serial.write('\n');
}

void link_send_decision(const char *id, bool allow) {
  JsonDocument d;
  d["t"] = "decision";
  d["id"] = id;
  d["allow"] = allow;
  link_send(d);
}

void link_send_open(const char *session_id) {
  JsonDocument d;
  if (session_id) {
    d["t"] = "open";
    d["id"] = session_id;
  } else {
    d["t"] = "close";
  }
  link_send(d);
}

void link_init() {
  buf = (char *)heap_caps_malloc(MAX_LINE + 1, MALLOC_CAP_SPIRAM);
  JsonDocument d;
  d["t"] = "hello";
  d["ver"] = "0.1";
  link_send(d);
}

static void dispatch(const char *line) {
  JsonDocument doc;
  if (deserializeJson(doc, line)) return;
  const char *t = doc["t"] | "";
  last_rx = millis();
  if (!connected) { connected = true; ui_set_connected(true); }
  if (daily_handle(t, doc.as<JsonObjectConst>())) return;
  if (music_handle(t, doc.as<JsonObjectConst>())) return;
  if (pres_handle(t, doc.as<JsonObjectConst>())) return;
  if (apps_handle(t, doc.as<JsonObjectConst>())) return;
  if (!strcmp(t, "ping")) {
    JsonDocument p;
    p["t"] = "pong";
    link_send(p);
  } else if (!strcmp(t, "sessions")) {
    ui_set_sessions(doc["list"].as<JsonArrayConst>());
  } else if (!strcmp(t, "req")) {
    ui_push_request(doc.as<JsonObjectConst>());
  } else if (!strcmp(t, "time")) {
    ui_set_time(doc["local"] | (int64_t)0);
  } else if (!strcmp(t, "detail")) {
    ui_set_detail(doc.as<JsonObjectConst>());
  } else if (!strcmp(t, "cancel")) {
    ui_cancel(doc["id"] | "");
  }
}

void link_poll() {
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n') {
      if (!overflow && len) { buf[len] = 0; dispatch(buf); }
      len = 0;
      overflow = false;
    } else if (c != '\r') {
      if (len < MAX_LINE) buf[len++] = c; else overflow = true;
    }
  }
  if (connected && millis() - last_rx > 5000) {
    connected = false;
    ui_set_connected(false);
  }
}
