#pragma once
#include <ArduinoJson.h>
#include <lvgl.h>

// App launcher: grid picture from the Mac, with live running dots, Dock badges and tap-to-open.
lv_obj_t *apps_build();
bool apps_handle(const char *type, JsonObjectConst msg);  // "apps"
