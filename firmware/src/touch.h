#pragma once
#include <lvgl.h>
bool touch_init();  // probes GT911 at 0x5D / 0x14, registers LVGL pointer input
extern volatile uint32_t touch_last_ms;
