#pragma once
#include <ArduinoJson.h>
void link_init();
void link_poll();                      // read serial, dispatch to ui_*
void link_send(JsonDocument &doc);     // one JSON line
void link_send_decision(const char *id, bool allow);
void link_send_open(const char *session_id);  // nullptr → close
