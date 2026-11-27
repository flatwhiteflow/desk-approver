#pragma once
#include <lvgl.h>

// Idle faces: analog clock and month calendar. Lives on its own screen.
lv_obj_t *face_init(void (*on_tap)());  // returns the face screen
void face_set_time(int64_t local_epoch);  // seconds of local wall time
void face_set_activity(bool running, bool waiting);  // corner dot: amber if waiting, green if running
void face_tick();                        // call often; animates only when the face screen is active
bool face_is_night();
