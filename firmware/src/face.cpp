#include "face.h"
#include <Arduino.h>
#include <Preferences.h>
#include <math.h>
#include <time.h>
#include "assets/fonts.h"
#include "daily.h"
#include "music.h"

// ---- clock palette (Braun-inspired, no brand marks) ----
#define K_BG 0x0B0D10
#define K_DIAL 0x111316
#define K_TICK 0xCFD3D8
#define K_NUM 0xE8EAED
#define K_HAND 0xF4F4F2
#define K_SEC 0xF5B800
#define K_SEC_DARK 0xC99400
// ---- calendar palette ----
#define C_PAPER 0xF2F1EC
#define C_RED 0xD9442E
#define C_NUMERAL 0xE8553F
#define C_BLUE 0x1F4FD1
#define C_GREEN 0x2EA043

static const int CX = 240, CY = 240, R = 226;

static lv_obj_t *scr, *clock_box, *cal_box, *dog_box, *dog_img, *dog_empty, *dot, *wait_lbl;
static lv_obj_t *h_hour, *h_min, *h_sec, *hub, *hub_in;
static lv_point_precise_t p_hour[2], p_min[2], p_sec[2];
static lv_obj_t *cal_month, *cal_time, *cal_numeral, *cal_grid;
static void (*tap_cb)();
static Preferences prefs;
static uint8_t which = 0;  // 0 clock, 1 calendar, 2 daily picture, 3 music
static const uint8_t FACES = 4;
static lv_obj_t *music_box;
static bool synced = false;
static int64_t base_local = 0;
static uint32_t base_ms = 0;
static uint32_t last_frame = 0, gesture_ms = 0;
static int last_min = -1, last_mday = -1;

static lv_color_t hex(uint32_t c) { return lv_color_hex(c); }

static double now_local() { return (double)base_local + (millis() - base_ms) / 1000.0; }

static void now_tm(struct tm *out) {
  time_t t = (time_t)now_local();
  gmtime_r(&t, out);
}

bool face_is_night() {
  if (!synced) return false;
  struct tm tm;
  now_tm(&tm);
  return tm.tm_hour >= 22 || tm.tm_hour < 7;
}

// ---------- clock ----------
static void draw_dial(lv_obj_t *canvas) {
  lv_canvas_fill_bg(canvas, hex(K_BG), LV_OPA_COVER);
  lv_layer_t layer;
  lv_canvas_init_layer(canvas, &layer);

  lv_draw_rect_dsc_t rd;
  lv_draw_rect_dsc_init(&rd);
  rd.bg_color = hex(K_DIAL);
  rd.radius = LV_RADIUS_CIRCLE;
  lv_area_t a = {CX - R, CY - R, CX + R, CY + R};
  lv_draw_rect(&layer, &rd, &a);

  lv_draw_line_dsc_t ld;
  lv_draw_line_dsc_init(&ld);
  ld.color = hex(K_TICK);
  for (int i = 0; i < 60; i++) {
    bool hour = i % 5 == 0;
    double ang = i * M_PI / 30;
    int outer = R - 12, inner = hour ? R - 30 : R - 22;
    ld.width = hour ? 3 : 2;
    ld.p1.x = CX + outer * sin(ang);
    ld.p1.y = CY - outer * cos(ang);
    ld.p2.x = CX + inner * sin(ang);
    ld.p2.y = CY - inner * cos(ang);
    lv_draw_line(&layer, &ld);
  }

  lv_draw_label_dsc_t td;
  lv_draw_label_dsc_init(&td);
  td.color = hex(K_NUM);
  td.font = &geist_md_24;
  td.align = LV_TEXT_ALIGN_CENTER;
  static char nums[12][3];
  for (int h = 1; h <= 12; h++) {
    double ang = h * M_PI / 6;
    int x = CX + (R - 58) * sin(ang), y = CY - (R - 58) * cos(ang);
    snprintf(nums[h - 1], 3, "%d", h);
    td.text = nums[h - 1];
    lv_area_t la = {x - 20, y - 13, x + 20, y + 13};
    lv_draw_label(&layer, &td, &la);
  }
  lv_canvas_finish_layer(canvas, &layer);
}

static lv_obj_t *hand(lv_obj_t *parent, lv_point_precise_t *pts, uint32_t color, int width) {
  lv_obj_t *l = lv_line_create(parent);
  lv_obj_set_style_line_color(l, hex(color), 0);
  lv_obj_set_style_line_width(l, width, 0);
  lv_obj_set_style_line_rounded(l, true, 0);
  lv_line_set_points(l, pts, 2);
  lv_obj_remove_flag(l, LV_OBJ_FLAG_CLICKABLE);
  return l;
}

// Keep each line object no bigger than the hand itself so LVGL only redraws that area.
static void set_hand(lv_obj_t *l, lv_point_precise_t *pts, double ang, int len, int tail) {
  int w = lv_obj_get_style_line_width(l, 0);
  int x0 = CX - tail * sin(ang), y0 = CY + tail * cos(ang);
  int x1 = CX + len * sin(ang), y1 = CY - len * cos(ang);
  int minx = min(x0, x1) - w, miny = min(y0, y1) - w;
  int maxx = max(x0, x1) + w, maxy = max(y0, y1) + w;
  lv_obj_set_pos(l, minx, miny);
  lv_obj_set_size(l, maxx - minx + 1, maxy - miny + 1);
  pts[0].x = x0 - minx;
  pts[0].y = y0 - miny;
  pts[1].x = x1 - minx;
  pts[1].y = y1 - miny;
  lv_line_set_points(l, pts, 2);
}

static lv_obj_t *circle(lv_obj_t *parent, int d, uint32_t color) {
  lv_obj_t *o = lv_obj_create(parent);
  lv_obj_remove_style_all(o);
  lv_obj_set_size(o, d, d);
  lv_obj_set_style_radius(o, LV_RADIUS_CIRCLE, 0);
  lv_obj_set_style_bg_color(o, hex(color), 0);
  lv_obj_set_style_bg_opa(o, LV_OPA_COVER, 0);
  lv_obj_set_pos(o, CX - d / 2, CY - d / 2);
  lv_obj_remove_flag(o, LV_OBJ_FLAG_CLICKABLE);
  return o;
}

static void build_clock() {
  clock_box = lv_obj_create(scr);
  lv_obj_remove_style_all(clock_box);
  lv_obj_set_size(clock_box, 480, 480);
  lv_obj_remove_flag(clock_box, LV_OBJ_FLAG_CLICKABLE);

  lv_obj_t *canvas = lv_canvas_create(clock_box);
  lv_draw_buf_t *buf = lv_draw_buf_create(480, 480, LV_COLOR_FORMAT_RGB565, 0);
  lv_canvas_set_draw_buf(canvas, buf);
  lv_obj_remove_flag(canvas, LV_OBJ_FLAG_CLICKABLE);
  draw_dial(canvas);

  h_hour = hand(clock_box, p_hour, K_HAND, 15);
  h_min = hand(clock_box, p_min, K_HAND, 10);
  h_sec = hand(clock_box, p_sec, K_SEC, 3);
  hub = circle(clock_box, 24, K_SEC);
  hub_in = circle(clock_box, 8, K_SEC_DARK);

  wait_lbl = lv_label_create(clock_box);
  lv_obj_set_style_text_font(wait_lbl, &geist_14, 0);
  lv_obj_set_style_text_color(wait_lbl, hex(0x8A93A0), 0);
  lv_label_set_text(wait_lbl, "Waiting for Mac");
  lv_obj_align(wait_lbl, LV_ALIGN_CENTER, 0, 70);
}

static void update_clock() {
  bool show = synced;
  lv_obj_t *hands[] = {h_hour, h_min, h_sec, hub, hub_in};
  for (lv_obj_t *o : hands) {
    if (show) lv_obj_remove_flag(o, LV_OBJ_FLAG_HIDDEN);
    else lv_obj_add_flag(o, LV_OBJ_FLAG_HIDDEN);
  }
  if (show) lv_obj_add_flag(wait_lbl, LV_OBJ_FLAG_HIDDEN);
  else lv_obj_remove_flag(wait_lbl, LV_OBJ_FLAG_HIDDEN);
  if (!show) return;
  double t = now_local();
  double day = fmod(t, 86400.0);
  double sec = fmod(t, 60.0);
  double min = fmod(day / 60.0, 60.0);
  double hr = fmod(day / 3600.0, 12.0);
  set_hand(h_hour, p_hour, hr * M_PI / 6, 118, 0);
  set_hand(h_min, p_min, min * M_PI / 30, 182, 0);
  set_hand(h_sec, p_sec, sec * M_PI / 30, 196, 40);
}

// ---------- calendar ----------
static const char *MONTHS[] = {"January", "February", "March", "April", "May", "June", "July",
                               "August", "September", "October", "November", "December"};

static void build_calendar() {
  cal_box = lv_obj_create(scr);
  lv_obj_remove_style_all(cal_box);
  lv_obj_set_size(cal_box, 480, 480);
  lv_obj_set_style_bg_color(cal_box, hex(C_PAPER), 0);
  lv_obj_set_style_bg_opa(cal_box, LV_OPA_COVER, 0);
  lv_obj_remove_flag(cal_box, LV_OBJ_FLAG_CLICKABLE);
  lv_obj_remove_flag(cal_box, LV_OBJ_FLAG_SCROLLABLE);

  cal_numeral = lv_label_create(cal_box);
  lv_obj_set_style_text_font(cal_numeral, &geist_num_220, 0);
  lv_obj_set_style_text_color(cal_numeral, hex(C_NUMERAL), 0);
  lv_obj_set_style_text_opa(cal_numeral, 215, 0);
  lv_obj_align(cal_numeral, LV_ALIGN_CENTER, 0, 30);

  cal_month = lv_label_create(cal_box);
  lv_obj_set_style_text_font(cal_month, &geist_md_24, 0);
  lv_obj_set_style_text_color(cal_month, hex(C_RED), 0);
  lv_obj_set_pos(cal_month, 24, 20);

  cal_time = lv_label_create(cal_box);
  lv_obj_set_style_text_font(cal_time, &geist_md_24, 0);
  lv_obj_set_style_text_color(cal_time, hex(C_RED), 0);
  lv_obj_align(cal_time, LV_ALIGN_TOP_RIGHT, -24, 20);

  cal_grid = lv_obj_create(cal_box);
  lv_obj_remove_style_all(cal_grid);
  lv_obj_set_size(cal_grid, 448, 400);
  lv_obj_set_pos(cal_grid, 16, 66);
  lv_obj_remove_flag(cal_grid, LV_OBJ_FLAG_CLICKABLE);
}

static lv_obj_t *cell(int col, int row, const char *txt, const lv_font_t *font, uint32_t color, lv_opa_t opa) {
  lv_obj_t *l = lv_label_create(cal_grid);
  lv_obj_set_style_text_font(l, font, 0);
  lv_obj_set_style_text_color(l, hex(color), 0);
  lv_obj_set_style_text_opa(l, opa, 0);
  lv_obj_set_style_text_align(l, LV_TEXT_ALIGN_CENTER, 0);
  lv_obj_set_width(l, 64);
  lv_label_set_text(l, txt);
  lv_obj_set_pos(l, col * 64, row * 56 + (row ? 6 : 0));
  return l;
}

static int days_in(int year, int mon) {  // mon 0..11
  static const int d[] = {31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31};
  bool leap = (year % 4 == 0 && year % 100 != 0) || year % 400 == 0;
  return d[mon] + (mon == 1 && leap);
}

static void rebuild_calendar(const struct tm &tm) {
  lv_obj_clean(cal_grid);
  int year = tm.tm_year + 1900;
  lv_label_set_text_fmt(cal_month, "%s %d", MONTHS[tm.tm_mon], year);
  lv_label_set_text_fmt(cal_numeral, "%d", tm.tm_mday);
  static const char *WD[] = {"S", "M", "T", "W", "T", "F", "S"};
  for (int c = 0; c < 7; c++) cell(c, 0, WD[c], &geist_md_16, C_BLUE, LV_OPA_COVER);

  int first_wd = (tm.tm_wday - (tm.tm_mday - 1) % 7 + 7) % 7;
  int dim = days_in(year, tm.tm_mon);
  int prev_dim = days_in(tm.tm_mon == 0 ? year - 1 : year, (tm.tm_mon + 11) % 12);
  static char buf[42][3];
  for (int i = 0; i < 42; i++) {
    int day = i - first_wd + 1;
    bool cur = day >= 1 && day <= dim;
    int shown = cur ? day : (day < 1 ? prev_dim + day : day - dim);
    if (!cur && i >= 35 && first_wd + dim <= 35) continue;  // drop an all-next-month 6th row
    snprintf(buf[i], 3, "%d", shown);
    int col = i % 7, row = i / 7 + 1;
    if (cur && day == tm.tm_mday) {
      lv_obj_t *c = lv_obj_create(cal_grid);
      lv_obj_remove_style_all(c);
      lv_obj_set_size(c, 42, 42);
      lv_obj_set_style_radius(c, LV_RADIUS_CIRCLE, 0);
      lv_obj_set_style_bg_color(c, hex(C_BLUE), 0);
      lv_obj_set_style_bg_opa(c, LV_OPA_COVER, 0);
      lv_obj_set_pos(c, col * 64 + 11, row * 56 + 6 - 9);
      lv_obj_remove_flag(c, LV_OBJ_FLAG_CLICKABLE);
      cell(col, row, buf[i], &geist_md_20, 0xFFFFFF, LV_OPA_COVER);
    } else {
      cell(col, row, buf[i], &geist_md_20, C_BLUE, cur ? LV_OPA_COVER : LV_OPA_40);
    }
  }
}

static void update_calendar(bool force) {
  if (!synced) {
    lv_label_set_text(cal_time, "--:--");
    return;
  }
  struct tm tm;
  now_tm(&tm);
  if (tm.tm_min != last_min || force) {
    lv_label_set_text_fmt(cal_time, "%d:%02d", tm.tm_hour, tm.tm_min);
    last_min = tm.tm_min;
  }
  if (tm.tm_mday != last_mday || force) {
    rebuild_calendar(tm);
    last_mday = tm.tm_mday;
  }
}

// ---------- daily picture ----------
#define D_CREAM 0xFCF7DE

static void refresh_dogs() {
  const lv_image_dsc_t *img = daily_image();
  if (img) {
    lv_image_set_src(dog_img, nullptr);  // same descriptor, new pixels: force a fresh draw
    lv_image_set_src(dog_img, img);
    lv_obj_invalidate(dog_img);
    lv_obj_remove_flag(dog_img, LV_OBJ_FLAG_HIDDEN);
    lv_obj_add_flag(dog_empty, LV_OBJ_FLAG_HIDDEN);
  } else {
    lv_obj_add_flag(dog_img, LV_OBJ_FLAG_HIDDEN);
    lv_obj_remove_flag(dog_empty, LV_OBJ_FLAG_HIDDEN);
  }
}

static void build_dogs() {
  dog_box = lv_obj_create(scr);
  lv_obj_remove_style_all(dog_box);
  lv_obj_set_size(dog_box, 480, 480);
  lv_obj_set_style_bg_color(dog_box, hex(D_CREAM), 0);
  lv_obj_set_style_bg_opa(dog_box, LV_OPA_COVER, 0);
  lv_obj_remove_flag(dog_box, LV_OBJ_FLAG_CLICKABLE);
  dog_img = lv_image_create(dog_box);
  lv_obj_set_pos(dog_img, 0, 0);
  lv_obj_remove_flag(dog_img, LV_OBJ_FLAG_CLICKABLE);
  dog_empty = lv_label_create(dog_box);
  lv_obj_set_style_text_font(dog_empty, &geist_16, 0);
  lv_obj_set_style_text_color(dog_empty, hex(0x8C8370), 0);
  lv_label_set_text(dog_empty, "Today's picture arrives from your Mac");
  lv_obj_center(dog_empty);
  daily_set_listener(refresh_dogs);
  refresh_dogs();
}

// ---------- face switching ----------
static void show_which() {
  lv_obj_t *boxes[] = {clock_box, cal_box, dog_box, music_box};
  for (uint8_t i = 0; i < FACES; i++) {
    if (i == which) lv_obj_remove_flag(boxes[i], LV_OBJ_FLAG_HIDDEN);
    else lv_obj_add_flag(boxes[i], LV_OBJ_FLAG_HIDDEN);
  }
  if (which == 0) update_clock();
  else if (which == 1) update_calendar(true);
}

static void on_gesture(lv_event_t *) {
  lv_dir_t dir = lv_indev_get_gesture_dir(lv_indev_active());
  if (dir != LV_DIR_LEFT && dir != LV_DIR_RIGHT) return;
  gesture_ms = millis();
  which = dir == LV_DIR_LEFT ? (which + 1) % FACES : (which + FACES - 1) % FACES;
  prefs.putUChar("face", which);
  show_which();
}

static void on_click(lv_event_t *) {
  if (millis() - gesture_ms < 400) return;  // the release of a swipe
  if (tap_cb) tap_cb();
}

lv_obj_t *face_init(void (*on_tap)()) {
  tap_cb = on_tap;
  prefs.begin("desk", false);
  which = prefs.getUChar("face", 0) % FACES;

  scr = lv_obj_create(nullptr);
  lv_obj_set_style_bg_color(scr, hex(K_BG), 0);
  lv_obj_remove_flag(scr, LV_OBJ_FLAG_SCROLLABLE);
  lv_obj_add_event_cb(scr, on_gesture, LV_EVENT_GESTURE, nullptr);
  lv_obj_add_event_cb(scr, on_click, LV_EVENT_CLICKED, nullptr);

  build_clock();
  build_calendar();
  build_dogs();
  music_box = music_build(scr, on_tap);

  dot = lv_obj_create(scr);
  lv_obj_remove_style_all(dot);
  lv_obj_set_size(dot, 10, 10);
  lv_obj_set_style_radius(dot, LV_RADIUS_CIRCLE, 0);
  lv_obj_set_style_bg_color(dot, hex(C_GREEN), 0);
  lv_obj_set_style_bg_opa(dot, LV_OPA_COVER, 0);
  lv_obj_align(dot, LV_ALIGN_TOP_RIGHT, -14, 14);
  lv_obj_remove_flag(dot, LV_OBJ_FLAG_CLICKABLE);
  lv_obj_add_flag(dot, LV_OBJ_FLAG_HIDDEN);

  show_which();
  return scr;
}

void face_set_time(int64_t local_epoch) {
  base_local = local_epoch;
  base_ms = millis();
  bool first = !synced;
  synced = true;
  if (first) {
    last_min = last_mday = -1;
    show_which();
  }
}

void face_set_activity(bool running, bool waiting) {
  if (running || waiting) {
    lv_obj_set_style_bg_color(dot, hex(waiting ? 0xD29922 : C_GREEN), 0);
    lv_obj_remove_flag(dot, LV_OBJ_FLAG_HIDDEN);
  } else {
    lv_obj_add_flag(dot, LV_OBJ_FLAG_HIDDEN);
  }
}

void face_tick() {
  if (lv_screen_active() != scr) return;
  uint32_t now = millis();
  if (which == 0) {
    if (now - last_frame >= 50) {  // ~20 fps sweep
      last_frame = now;
      update_clock();
    }
  } else if (which == 3) {
    music_tick();
  } else if (which == 1 && now - last_frame >= 1000) {
    last_frame = now;
    update_calendar(false);
  }
}
