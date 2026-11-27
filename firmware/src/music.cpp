#include "music.h"
#include <Arduino.h>
#include <Preferences.h>
#include "assets/fonts.h"
#include "daily.h"
#include "link.h"

// style 0: blurred cover background, sharp cover top-left (Mac-rendered)
// style 1: glass — sharp cover full-bleed, frosted panel at the bottom (Mac-rendered)
static uint8_t style = 0;
static Preferences prefs;
static void (*tap_cb)();

static lv_obj_t *box, *bg, *title, *artist, *source, *prog, *t_pos, *t_left, *b_prev, *b_play, *b_next, *play_lbl;
static lv_obj_t *vol, *vol_lo, *vol_hi;

static String state = "none";
static int dur = 0, pos_base = 0, volume = 50;
static uint32_t pos_at = 0;
static bool dragging_prog = false, dragging_vol = false;
static uint32_t last_tick = 0;

static lv_color_t hex(uint32_t c) { return lv_color_hex(c); }

static void send_cmd(const char *cmd, int value = -1) {
  JsonDocument d;
  d["t"] = "np_cmd";
  d["cmd"] = cmd;
  if (value >= 0) d["value"] = value;
  link_send(d);
}

static void send_style() {
  JsonDocument d;
  d["t"] = "np_style";
  d["style"] = style;
  link_send(d);
}

static int cur_pos() {
  int p = pos_base;
  if (state == "playing") p += (millis() - pos_at) / 1000;
  return dur > 0 ? min(p, dur) : p;
}

static void fmt(char *buf, int s, bool minus) { snprintf(buf, 12, "%s%d:%02d", minus ? "-" : "", s / 60, s % 60); }

static void show(lv_obj_t *o, bool on) {
  if (on) lv_obj_remove_flag(o, LV_OBJ_FLAG_HIDDEN);
  else lv_obj_add_flag(o, LV_OBJ_FLAG_HIDDEN);
}

// ---------- layout per style ----------
static void layout() {
  bool none = state == "none";
  if (style == 0) {
    lv_obj_set_style_text_font(title, &geist_md_24, 0);
    lv_obj_set_size(title, 236, 62);
    lv_obj_set_pos(title, 224, 52);
    lv_obj_set_pos(artist, 224, 118);
    lv_obj_set_width(artist, 236);
    lv_obj_set_pos(source, 224, 150);
    lv_obj_set_size(prog, 424, 6);
    lv_obj_set_pos(prog, 28, 246);
    lv_obj_set_pos(t_pos, 28, 262);
    lv_obj_align(t_left, LV_ALIGN_TOP_RIGHT, -28, 262);
    lv_obj_align(b_play, LV_ALIGN_TOP_MID, 0, 292);
    lv_obj_align(b_prev, LV_ALIGN_TOP_MID, -112, 300);
    lv_obj_align(b_next, LV_ALIGN_TOP_MID, 112, 300);
    lv_obj_set_size(vol, 330, 6);
    lv_obj_align(vol, LV_ALIGN_TOP_MID, 0, 418);
    lv_obj_align(vol_lo, LV_ALIGN_TOP_LEFT, 44, 410);
    lv_obj_align(vol_hi, LV_ALIGN_TOP_RIGHT, -40, 410);
    show(source, !none);
    show(vol, !none);
    show(vol_lo, !none);
    show(vol_hi, !none);
  } else {
    lv_obj_set_style_text_font(title, &geist_md_20, 0);
    lv_obj_set_size(title, 336, 26);
    lv_obj_set_pos(title, 108, 290);
    lv_obj_set_pos(artist, 108, 318);
    lv_obj_set_width(artist, 336);
    lv_obj_set_size(prog, 416, 5);
    lv_obj_set_pos(prog, 32, 362);
    lv_obj_set_pos(t_pos, 32, 372);
    lv_obj_align(t_left, LV_ALIGN_TOP_RIGHT, -32, 372);
    lv_obj_align(b_play, LV_ALIGN_TOP_MID, 0, 386);
    lv_obj_align(b_prev, LV_ALIGN_TOP_MID, -100, 392);
    lv_obj_align(b_next, LV_ALIGN_TOP_MID, 100, 392);
    show(source, false);
    show(vol, false);
    show(vol_lo, false);
    show(vol_hi, false);
  }
  show(prog, !none);
  show(t_pos, !none);
  show(t_left, !none);
}

static void refresh_bg() {
  const lv_image_dsc_t *img = np_image();
  if (img && state != "none") {
    lv_image_set_src(bg, nullptr);
    lv_image_set_src(bg, img);
    show(bg, true);
  } else {
    show(bg, false);
  }
}

static void update_progress() {
  if (state == "none") return;
  int p = cur_pos();
  if (!dragging_prog) {
    lv_slider_set_range(prog, 0, dur > 0 ? dur : 1);
    lv_slider_set_value(prog, p, LV_ANIM_OFF);
  }
  char a[12], b[12];
  int shown = dragging_prog ? (int)lv_slider_get_value(prog) : p;
  fmt(a, shown, false);
  fmt(b, max(0, dur - shown), true);
  lv_label_set_text(t_pos, a);
  lv_label_set_text(t_left, b);
}

// ---------- events ----------
static void on_btn(lv_event_t *e) {
  const char *cmd = (const char *)lv_event_get_user_data(e);
  if (!strcmp(cmd, "toggle")) {  // flip the icon right away; the Mac confirms within a second
    state = state == "playing" ? "paused" : "playing";
    pos_base = cur_pos();
    pos_at = millis();
    lv_label_set_text(play_lbl, state == "playing" ? LV_SYMBOL_PAUSE : LV_SYMBOL_PLAY);
  }
  send_cmd(cmd);
}

static void on_slider(lv_event_t *e) {
  lv_obj_t *s = (lv_obj_t *)lv_event_get_target(e);
  lv_event_code_t code = lv_event_get_code(e);
  bool is_prog = s == prog;
  if (code == LV_EVENT_PRESSED) {
    (is_prog ? dragging_prog : dragging_vol) = true;
  } else if (code == LV_EVENT_VALUE_CHANGED && is_prog) {
    update_progress();
  } else if (code == LV_EVENT_RELEASED || code == LV_EVENT_PRESS_LOST) {
    int v = (int)lv_slider_get_value(s);
    if (is_prog) {
      dragging_prog = false;
      pos_base = v;
      pos_at = millis();
      send_cmd("seek", v);
    } else {
      dragging_vol = false;
      volume = v;
      send_cmd("vol", v);
    }
  }
}

static void on_long(lv_event_t *) {
  style ^= 1;
  prefs.putUChar("np", style);
  layout();
  send_style();  // the Mac re-renders the artwork for this style
}

static void on_short(lv_event_t *) {
  if (tap_cb) tap_cb();
}

// ---------- build ----------
static lv_obj_t *label(const lv_font_t *f, lv_opa_t opa) {
  lv_obj_t *l = lv_label_create(box);
  lv_obj_set_style_text_font(l, f, 0);
  lv_obj_set_style_text_color(l, hex(0xFFFFFF), 0);
  lv_obj_set_style_text_opa(l, opa, 0);
  lv_obj_remove_flag(l, LV_OBJ_FLAG_CLICKABLE);
  return l;
}

static lv_obj_t *button(const char *sym, const lv_font_t *f, const char *cmd, int w, lv_obj_t **lbl_out = nullptr) {
  lv_obj_t *b = lv_obj_create(box);
  lv_obj_remove_style_all(b);
  lv_obj_set_size(b, w, w);
  lv_obj_set_style_radius(b, LV_RADIUS_CIRCLE, 0);
  lv_obj_set_style_bg_color(b, hex(0xFFFFFF), LV_STATE_PRESSED);
  lv_obj_set_style_bg_opa(b, 40, LV_STATE_PRESSED);
  lv_obj_add_flag(b, LV_OBJ_FLAG_CLICKABLE);
  lv_obj_remove_flag(b, LV_OBJ_FLAG_GESTURE_BUBBLE);
  lv_obj_add_event_cb(b, on_btn, LV_EVENT_CLICKED, (void *)cmd);
  lv_obj_t *l = lv_label_create(b);
  lv_obj_set_style_text_font(l, f, 0);
  lv_obj_set_style_text_color(l, hex(0xFFFFFF), 0);
  lv_label_set_text(l, sym);
  lv_obj_center(l);
  if (lbl_out) *lbl_out = l;
  return b;
}

static lv_obj_t *slider() {
  lv_obj_t *s = lv_slider_create(box);
  lv_obj_set_style_bg_color(s, hex(0xFFFFFF), LV_PART_MAIN);
  lv_obj_set_style_bg_opa(s, 56, LV_PART_MAIN);
  lv_obj_set_style_bg_color(s, hex(0xFFFFFF), LV_PART_INDICATOR);
  lv_obj_set_style_bg_opa(s, 230, LV_PART_INDICATOR);
  lv_obj_set_style_bg_opa(s, LV_OPA_TRANSP, LV_PART_KNOB);
  lv_obj_set_style_pad_all(s, 0, LV_PART_KNOB);
  lv_obj_set_style_bg_color(s, hex(0xFFFFFF), LV_PART_KNOB | LV_STATE_PRESSED);
  lv_obj_set_style_bg_opa(s, LV_OPA_COVER, LV_PART_KNOB | LV_STATE_PRESSED);
  lv_obj_set_style_pad_all(s, 5, LV_PART_KNOB | LV_STATE_PRESSED);
  lv_obj_set_ext_click_area(s, 18);
  lv_obj_remove_flag(s, LV_OBJ_FLAG_GESTURE_BUBBLE);
  lv_obj_add_event_cb(s, on_slider, LV_EVENT_ALL, nullptr);
  return s;
}

lv_obj_t *music_build(lv_obj_t *parent, void (*on_tap)()) {
  tap_cb = on_tap;
  prefs.begin("desk", false);
  style = prefs.getUChar("np", 0) & 1;

  box = lv_obj_create(parent);
  lv_obj_remove_style_all(box);
  lv_obj_set_size(box, 480, 480);
  lv_obj_set_style_bg_color(box, hex(0x121418), 0);
  lv_obj_set_style_bg_opa(box, LV_OPA_COVER, 0);
  lv_obj_remove_flag(box, LV_OBJ_FLAG_SCROLLABLE);
  lv_obj_add_flag(box, LV_OBJ_FLAG_CLICKABLE);
  lv_obj_add_event_cb(box, on_long, LV_EVENT_LONG_PRESSED, nullptr);
  lv_obj_add_event_cb(box, on_short, LV_EVENT_SHORT_CLICKED, nullptr);

  bg = lv_image_create(box);
  lv_obj_set_pos(bg, 0, 0);
  lv_obj_remove_flag(bg, LV_OBJ_FLAG_CLICKABLE);

  title = label(&geist_md_24, LV_OPA_COVER);
  lv_label_set_long_mode(title, LV_LABEL_LONG_MODE_DOTS);
  artist = label(&geist_16, 170);
  lv_label_set_long_mode(artist, LV_LABEL_LONG_MODE_DOTS);
  source = label(&geist_14, 115);
  lv_label_set_text(source, "Spotify on this Mac");
  t_pos = label(&geist_mono_14, 140);
  t_left = label(&geist_mono_14, 140);
  prog = slider();
  b_play = button(LV_SYMBOL_PLAY, &lv_font_montserrat_40, "toggle", 96, &play_lbl);
  b_prev = button(LV_SYMBOL_PREV, &lv_font_montserrat_28, "prev", 80);
  b_next = button(LV_SYMBOL_NEXT, &lv_font_montserrat_28, "next", 80);
  vol = slider();
  lv_slider_set_range(vol, 0, 100);
  vol_lo = label(&lv_font_montserrat_14, 150);
  lv_label_set_text(vol_lo, LV_SYMBOL_VOLUME_MID);
  vol_hi = label(&lv_font_montserrat_14, 150);
  lv_label_set_text(vol_hi, LV_SYMBOL_VOLUME_MAX);

  lv_label_set_text(title, "Nothing playing");
  lv_label_set_text(artist, "Open Spotify on your Mac");
  np_set_listener(refresh_bg);
  layout();
  refresh_bg();
  return box;
}

bool music_handle(const char *t, JsonObjectConst m) {
  if (!strcmp(t, "np_query")) {
    send_style();
    return true;
  }
  if (strcmp(t, "np")) return false;
  String prev = state;
  state = m["state"] | "none";
  if (state == "none") {
    lv_label_set_text(title, "Nothing playing");
    lv_label_set_text(artist, "Open Spotify on your Mac");
  } else {
    lv_label_set_text(title, m["title"] | "");
    lv_label_set_text(artist, m["artist"] | "");
    dur = m["dur"] | 0;
    pos_base = m["pos"] | 0;
    pos_at = millis();
    volume = m["vol"] | volume;
    if (!dragging_vol) lv_slider_set_value(vol, volume, LV_ANIM_OFF);
  }
  lv_label_set_text(play_lbl, state == "playing" ? LV_SYMBOL_PAUSE : LV_SYMBOL_PLAY);
  if ((prev == "none") != (state == "none")) {
    layout();
    refresh_bg();
  }
  update_progress();
  return true;
}

void music_tick() {
  if (millis() - last_tick < 500) return;
  last_tick = millis();
  update_progress();
}
