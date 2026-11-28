// Pictures from the Mac, received as JPEG in acknowledged chunks.
//  slot "daily": today's Two of a Kind picture, kept in flash so it survives power cuts.
//  slot "np":    music artwork background, kept in memory only.
#include "daily.h"
#include <Arduino.h>
#include <LittleFS.h>
#include <mbedtls/base64.h>
#include "esp32s3/rom/tjpgd.h"
#include "link.h"

static const char *JPG = "/daily.jpg", *DATE = "/daily.date";
static const int SIDE = 480;
static const uint32_t MAX_JPEG = 200000;

struct Slot {
  int max_h = SIDE;            // tallest picture this slot accepts (480 wide, always)
  uint16_t *pixels = nullptr;  // RGB565 in PSRAM
  lv_image_dsc_t dsc;
  bool have = false;
  void (*listener)() = nullptr;
};
static Slot daily_slot, np_slot, apps_slot;
static const int APPS_MAX_H = 20 * 2 + 8 * 160;  // 24 apps, 3 per row
static bool fs_ok = false;
static String date;

// receive state
static uint8_t *rx = nullptr;
static bool receiving = false;
static Slot *rx_slot = nullptr;
static uint32_t want_size = 0, want_crc = 0, crc = 0, got = 0;
static int next_seq = 0;
static String rx_key;
static uint32_t rx_start_ms = 0;

static uint32_t crc32_update(uint32_t c, const uint8_t *p, size_t n) {  // zlib-compatible
  c = ~c;
  while (n--) {
    c ^= *p++;
    for (int k = 0; k < 8; k++) c = (c >> 1) ^ (0xEDB88320u & (0u - (c & 1)));
  }
  return ~c;
}

// ---------- JPEG decode (ESP32-S3 ROM TJpgDec, RGB888 out) ----------
struct Src {
  const uint8_t *data;
  size_t len, pos;
  uint16_t *out;
  int h;
};

static UINT jd_in(JDEC *jd, BYTE *buf, UINT n) {
  Src *s = (Src *)jd->device;
  if (n > s->len - s->pos) n = s->len - s->pos;
  if (buf) memcpy(buf, s->data + s->pos, n);
  s->pos += n;
  return n;
}

static UINT jd_out(JDEC *jd, void *bitmap, JRECT *r) {
  Src *s = (Src *)jd->device;
  const uint8_t *rgb = (const uint8_t *)bitmap;
  for (int y = r->top; y <= r->bottom; y++) {
    for (int x = r->left; x <= r->right; x++) {
      uint8_t R = *rgb++, G = *rgb++, B = *rgb++;
      if (x < SIDE && y < s->h) s->out[y * SIDE + x] = ((R & 0xF8) << 8) | ((G & 0xFC) << 3) | (B >> 3);
    }
  }
  return 1;
}

static bool decode_into(Slot &slot, const uint8_t *jpg, size_t n) {
  if (!slot.pixels) slot.pixels = (uint16_t *)heap_caps_calloc(SIDE * slot.max_h, 2, MALLOC_CAP_SPIRAM);
  if (!slot.pixels) return false;
  static uint8_t work[4096];
  JDEC jd;
  Src s{jpg, n, 0, slot.pixels, slot.max_h};
  if (jd_prepare(&jd, jd_in, work, sizeof(work), &s) != JDR_OK || jd.width != SIDE || jd.height < 1 ||
      (int)jd.height > slot.max_h)
    return false;
  s.h = jd.height;
  if (jd_decomp(&jd, jd_out, 0) != JDR_OK) return false;
  memset(&slot.dsc, 0, sizeof(slot.dsc));
  slot.dsc.header.magic = LV_IMAGE_HEADER_MAGIC;
  slot.dsc.header.cf = LV_COLOR_FORMAT_RGB565;
  slot.dsc.header.w = SIDE;
  slot.dsc.header.h = jd.height;
  slot.dsc.header.stride = SIDE * 2;
  slot.dsc.data_size = SIDE * jd.height * 2;
  slot.dsc.data = (const uint8_t *)slot.pixels;
  slot.have = true;
  if (slot.listener) slot.listener();
  return true;
}

static String read_text(const char *path) {
  File f = LittleFS.open(path, "r");
  if (!f) return "";
  String d = f.readString();
  f.close();
  d.trim();
  return d;
}

void daily_init() {
  apps_slot.max_h = APPS_MAX_H;
  rx = (uint8_t *)heap_caps_malloc(MAX_JPEG, MALLOC_CAP_SPIRAM);
  fs_ok = LittleFS.begin(true);
  if (!fs_ok) return;
  date = read_text(DATE);
  File f = LittleFS.open(JPG, "r");
  if (!f || !rx) {
    date = "";
    return;
  }
  size_t n = f.read(rx, MAX_JPEG);
  f.close();
  if (!decode_into(daily_slot, rx, n)) date = "";
}

const lv_image_dsc_t *daily_image() { return daily_slot.have ? &daily_slot.dsc : nullptr; }
void daily_set_listener(void (*cb)()) { daily_slot.listener = cb; }
const lv_image_dsc_t *np_image() { return np_slot.have ? &np_slot.dsc : nullptr; }
void np_set_listener(void (*cb)()) { np_slot.listener = cb; }
const lv_image_dsc_t *apps_image() { return apps_slot.have ? &apps_slot.dsc : nullptr; }
void apps_set_listener(void (*cb)()) { apps_slot.listener = cb; }

static void save_daily(const uint8_t *data, size_t n) {
  if (!fs_ok) return;
  File f = LittleFS.open("/daily.tmp", "w");
  if (!f) return;
  bool ok = f.write(data, n) == n;
  f.close();
  if (!ok) return;
  LittleFS.remove(JPG);
  LittleFS.rename("/daily.tmp", JPG);
  File d = LittleFS.open(DATE, "w");
  if (d) {
    d.print(date);
    d.close();
  }
}

bool daily_handle(const char *t, JsonObjectConst m) {
  if (!strcmp(t, "daily_query")) {
    JsonDocument d;
    d["t"] = "daily_have";
    d["date"] = date;
    link_send(d);
    return true;
  }
  if (!strcmp(t, "img_begin")) {
    const char *slot = m["slot"] | "daily";
    rx_slot = !strcmp(slot, "np") ? &np_slot : !strcmp(slot, "apps") ? &apps_slot : &daily_slot;
    want_size = m["size"] | 0;
    want_crc = m["crc"] | 0u;
    rx_key = m["date"] | "";
    crc = got = 0;
    next_seq = 0;
    rx_start_ms = millis();
    receiving = rx && want_size > 0 && want_size <= MAX_JPEG;
    return true;
  }
  if (!strcmp(t, "img")) {
    int seq = m["seq"] | -1;
    if (receiving && seq == next_seq) {
      const char *b64 = m["data"] | "";
      size_t olen = 0;
      if (mbedtls_base64_decode(rx + got, MAX_JPEG - got, &olen, (const uint8_t *)b64, strlen(b64)) == 0) {
        crc = crc32_update(crc, rx + got, olen);
        got += olen;
        next_seq++;
      }
    }
    if (seq >= 0 && seq < next_seq) {  // ack new and duplicate chunks
      JsonDocument d;
      d["t"] = "img_ack";
      d["seq"] = seq;
      link_send(d);
    }
    return true;
  }
  if (!strcmp(t, "img_end")) {
    uint32_t t_end = millis();
    bool ok = receiving && got == want_size && crc == want_crc && decode_into(*rx_slot, rx, got);
    uint32_t t_dec = millis() - t_end;
    if (ok && rx_slot == &daily_slot) {
      date = rx_key;
      save_daily(rx, got);
    }
    receiving = false;
    JsonDocument d;
    d["t"] = "img_done";
    d["ok"] = ok;
    d["rx_ms"] = t_end - rx_start_ms;
    d["decode_ms"] = t_dec;
    link_send(d);
    return true;
  }
  return false;
}
