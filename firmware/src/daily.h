#pragma once
#include <ArduinoJson.h>
#include <lvgl.h>

// Today's "Two of a Kind" picture: received over serial as a JPEG, kept in flash, decoded to PSRAM.
void daily_init();
bool daily_handle(const char *type, JsonObjectConst msg);  // true if the message was a daily one
const lv_image_dsc_t *daily_image();                       // nullptr until a picture exists
void daily_set_listener(void (*on_new_image)());
const lv_image_dsc_t *np_image();                          // music artwork background (memory only)
void np_set_listener(void (*on_new_image)());
const lv_image_dsc_t *apps_image();                        // app launcher grid (memory only)
void apps_set_listener(void (*on_new_image)());
