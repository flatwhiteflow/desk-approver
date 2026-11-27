#pragma once
#include <lvgl.h>
void display_init();                 // panel + LVGL display + buffers in PSRAM
void display_backlight(uint8_t pct); // 0..100
