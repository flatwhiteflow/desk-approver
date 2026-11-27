#include "touch.h"
#include <Wire.h>
#include "board.h"

static uint8_t addr = 0;
static int16_t lx = 0, ly = 0;
static bool pressed = false;
volatile uint32_t touch_last_ms = 0;

static bool rd(uint16_t reg, uint8_t *buf, uint8_t n) {
  Wire.beginTransmission(addr);
  Wire.write(reg >> 8);
  Wire.write(reg & 0xFF);
  if (Wire.endTransmission(false) != 0) return false;
  if (Wire.requestFrom(addr, n) != n) return false;
  for (uint8_t i = 0; i < n; i++) buf[i] = Wire.read();
  return true;
}

static void wr(uint16_t reg, uint8_t v) {
  Wire.beginTransmission(addr);
  Wire.write(reg >> 8);
  Wire.write(reg & 0xFF);
  Wire.write(v);
  Wire.endTransmission();
}

static void read_cb(lv_indev_t *, lv_indev_data_t *data) {
  uint8_t st;
  if (addr && rd(0x814E, &st, 1) && (st & 0x80)) {
    uint8_t n = st & 0x0F;
    if (n > 0) {
      uint8_t p[4];
      if (rd(0x8150, p, 4)) {
        lx = p[0] | (p[1] << 8);
        ly = p[2] | (p[3] << 8);
        pressed = true;
        touch_last_ms = millis();
      }
    } else {
      pressed = false;
    }
    wr(0x814E, 0);
  }
  data->point.x = lx;
  data->point.y = ly;
  data->state = pressed ? LV_INDEV_STATE_PRESSED : LV_INDEV_STATE_RELEASED;
}

bool touch_init() {
  Wire.begin(PIN_TOUCH_SDA, PIN_TOUCH_SCL, 400000);
  for (uint8_t a : {0x5D, 0x14}) {
    Wire.beginTransmission(a);
    if (Wire.endTransmission() == 0) { addr = a; break; }
  }
  lv_indev_t *in = lv_indev_create();
  lv_indev_set_type(in, LV_INDEV_TYPE_POINTER);
  lv_indev_set_read_cb(in, read_cb);
  return addr != 0;
}
