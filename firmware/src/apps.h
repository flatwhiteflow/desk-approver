#pragma once
#include <ArduinoJson.h>
#include <lvgl.h>

// App launcher: grid picture from the Mac, with live running dots, Dock badges and tap-to-open.
lv_obj_t *apps_build();
bool apps_handle(const char *type, JsonObjectConst msg);  // "apps"
bool apps_gesture(lv_dir_t dir);  // up/down flips pages; returns false when not handled (e.g. pull-down on page 1)
