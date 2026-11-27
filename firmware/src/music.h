#pragma once
#include <ArduinoJson.h>
#include <lvgl.h>

// Spotify "Now Playing" face. Background (artwork) comes from the Mac; text and controls are live here.
lv_obj_t *music_build(lv_obj_t *parent, void (*on_tap)());
bool music_handle(const char *type, JsonObjectConst msg);  // "np", "np_query"
void music_tick();                                         // progress bar; call while the face is visible
