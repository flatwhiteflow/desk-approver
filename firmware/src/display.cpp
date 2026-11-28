#include "display.h"
#include <Arduino_GFX_Library.h>
#include "board.h"

static Arduino_DataBus *bus = new Arduino_SWSPI(GFX_NOT_DEFINED, PIN_LCD_CS, PIN_LCD_SCK, PIN_LCD_SDA, GFX_NOT_DEFINED);
static Arduino_ESP32RGBPanel *rgb = new Arduino_ESP32RGBPanel(
    PIN_DE, PIN_VSYNC, PIN_HSYNC, PIN_PCLK,
    11, 12, 13, 14, 0,
    8, 20, 3, 46, 9, 10,
    4, 5, 6, 7, 15,
    1, 10, 8, 50,
    1, 10, 8, 20,
    0, 12000000, false, 0, 0, 0);
static Arduino_RGB_Display *gfx = new Arduino_RGB_Display(
    SCREEN_W, SCREEN_H, rgb, 0, true, bus, GFX_NOT_DEFINED,
    st7701_type9_init_operations, sizeof(st7701_type9_init_operations));

static void flush_cb(lv_display_t *d, const lv_area_t *a, uint8_t *px) {
  gfx->draw16bitRGBBitmap(a->x1, a->y1, (uint16_t *)px, lv_area_get_width(a), lv_area_get_height(a));
  lv_display_flush_ready(d);
}

void display_backlight(uint8_t pct) {
  ledcWrite(PIN_BL, (uint32_t)pct * 255 / 100);
}

void display_init() {
  if (!gfx->begin()) Serial.println("{\"t\":\"log\",\"msg\":\"gfx begin failed\"}");
  gfx->fillScreen(RGB565_BLACK);
  ledcAttach(PIN_BL, 5000, 8);
  display_backlight(100);

  lv_init();
  lv_tick_set_cb([]() -> uint32_t { return millis(); });
  lv_display_t *disp = lv_display_create(SCREEN_W, SCREEN_H);
  const size_t lines = 40;
  size_t bytes = SCREEN_W * lines * sizeof(uint16_t);
  // Draw buffers in fast internal RAM (much quicker to render into than PSRAM); fall back if short.
  void *b1 = heap_caps_malloc(bytes, MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
  void *b2 = heap_caps_malloc(bytes, MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
  if (!b1 || !b2) {
    free(b1);
    free(b2);
    b1 = heap_caps_malloc(bytes, MALLOC_CAP_SPIRAM);
    b2 = heap_caps_malloc(bytes, MALLOC_CAP_SPIRAM);
  }
  lv_display_set_buffers(disp, b1, b2, bytes, LV_DISPLAY_RENDER_MODE_PARTIAL);
  lv_display_set_flush_cb(disp, flush_cb);
}
