#include <Arduino.h>
#include <lvgl.h>
#include "daily.h"
#include "display.h"
#include "link.h"
#include "touch.h"
#include "ui.h"

void setup() {
  Serial.setRxBufferSize(8192);
  Serial.begin(460800);
  display_init();
  touch_init();
  daily_init();
  ui_init(link_send_decision, link_send_open);
  link_init();
}

void loop() {
  link_poll();
  lv_timer_handler();
  ui_tick();
  delay(5);
}
