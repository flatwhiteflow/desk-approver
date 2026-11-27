#pragma once
#include <ArduinoJson.h>

typedef void (*decision_cb_t)(const char *id, bool allow);
typedef void (*open_cb_t)(const char *session_id);  // nullptr id = closed

void ui_init(decision_cb_t on_decision, open_cb_t on_open);
void ui_set_sessions(JsonArrayConst list);
void ui_set_detail(JsonObjectConst detail);
void ui_push_request(JsonObjectConst req);
void ui_cancel(const char *id);
void ui_set_connected(bool connected);
void ui_tick();
void ui_set_time(int64_t local_epoch);  // backlight dimming; call from loop()
