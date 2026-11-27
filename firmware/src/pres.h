#pragma once
#include <ArduinoJson.h>
#include <lvgl.h>

// Presenter app: Google Slides speaker notes + next/back, fed by the Chrome extension via deskd.
lv_obj_t *pres_build();                                   // returns the presenter screen
bool pres_handle(const char *type, JsonObjectConst msg);  // "pres"
void pres_set_listener(void (*on_active_change)(bool active));
bool pres_active();
void pres_tick();
