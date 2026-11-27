#include "pres.h"
#include <Arduino.h>
#include "assets/fonts.h"
#include "link.h"

#define P_BG 0x0B0D10
#define P_SURFACE 0x161A20
#define P_TEXT 0xE8EAED
#define P_DIM 0x8A93A0
#define P_BTN 0x1C2027
#define P_LIGHT 0xE8EAED
#define P_INK 0x0B0D10

static lv_obj_t *scr, *hdr_slide, *hdr_timer, *sub, *notes_box, *notes, *next_lbl, *b_back, *b_next, *idle;
static bool active = false;
static uint32_t started_ms = 0, last_tick = 0;
static int last_idx = -1;
static void (*listener)(bool) = nullptr;

static lv_color_t hex(uint32_t c) { return lv_color_hex(c); }

static void show(lv_obj_t *o, bool on) {
  if (on) lv_obj_remove_flag(o, LV_OBJ_FLAG_HIDDEN);
  else lv_obj_add_flag(o, LV_OBJ_FLAG_HIDDEN);
}

static lv_obj_t *text(lv_obj_t *parent, const lv_font_t *f, uint32_t color, const char *t = "") {
  lv_obj_t *l = lv_label_create(parent);
  lv_obj_set_style_text_font(l, f, 0);
  lv_obj_set_style_text_color(l, hex(color), 0);
  lv_label_set_text(l, t);
  return l;
}

static void send_cmd(const char *cmd) {
  JsonDocument d;
  d["t"] = "pres_cmd";
  d["cmd"] = cmd;
  link_send(d);
}

static void on_btn(lv_event_t *e) { send_cmd((const char *)lv_event_get_user_data(e)); }

static void on_timer_tap(lv_event_t *) {
  started_ms = millis();
  pres_tick();
}

static lv_obj_t *button(const char *label, const char *cmd, bool primary) {
  lv_obj_t *b = lv_obj_create(scr);
  lv_obj_remove_style_all(b);
  lv_obj_set_size(b, 212, 80);
  lv_obj_set_style_radius(b, 18, 0);
  lv_obj_set_style_bg_color(b, hex(primary ? P_LIGHT : P_BTN), 0);
  lv_obj_set_style_bg_opa(b, LV_OPA_COVER, 0);
  lv_obj_set_style_bg_opa(b, LV_OPA_80, LV_STATE_PRESSED);
  lv_obj_add_flag(b, LV_OBJ_FLAG_CLICKABLE);
  lv_obj_remove_flag(b, LV_OBJ_FLAG_GESTURE_BUBBLE);
  lv_obj_add_event_cb(b, on_btn, LV_EVENT_CLICKED, (void *)cmd);
  lv_obj_t *l = text(b, &geist_md_20, primary ? P_INK : P_TEXT, label);
  lv_obj_center(l);
  return b;
}

lv_obj_t *pres_build() {
  scr = lv_obj_create(nullptr);
  lv_obj_set_style_bg_color(scr, hex(P_BG), 0);
  lv_obj_remove_flag(scr, LV_OBJ_FLAG_SCROLLABLE);

  hdr_slide = text(scr, &geist_md_20, P_TEXT);
  lv_obj_set_pos(hdr_slide, 20, 18);
  hdr_timer = text(scr, &geist_md_20, P_DIM, "0:00");
  lv_obj_align(hdr_timer, LV_ALIGN_TOP_RIGHT, -20, 18);
  lv_obj_add_flag(hdr_timer, LV_OBJ_FLAG_CLICKABLE);
  lv_obj_set_ext_click_area(hdr_timer, 14);
  lv_obj_add_event_cb(hdr_timer, on_timer_tap, LV_EVENT_CLICKED, nullptr);

  sub = text(scr, &geist_14, P_DIM);
  lv_label_set_long_mode(sub, LV_LABEL_LONG_MODE_DOTS);
  lv_obj_set_width(sub, 440);
  lv_obj_set_pos(sub, 20, 48);

  notes_box = lv_obj_create(scr);
  lv_obj_remove_style_all(notes_box);
  lv_obj_set_style_bg_color(notes_box, hex(P_SURFACE), 0);
  lv_obj_set_style_bg_opa(notes_box, LV_OPA_COVER, 0);
  lv_obj_set_style_radius(notes_box, 14, 0);
  lv_obj_set_style_pad_all(notes_box, 16, 0);
  lv_obj_set_size(notes_box, 440, 262);
  lv_obj_set_pos(notes_box, 20, 76);
  lv_obj_add_flag(notes_box, LV_OBJ_FLAG_SCROLLABLE);
  lv_obj_set_scroll_dir(notes_box, LV_DIR_VER);
  notes = text(notes_box, &geist_md_20, P_TEXT);
  lv_label_set_long_mode(notes, LV_LABEL_LONG_MODE_WRAP);
  lv_obj_set_width(notes, 408);
  lv_obj_set_style_text_line_space(notes, 6, 0);

  next_lbl = text(scr, &geist_14, P_DIM);
  lv_label_set_long_mode(next_lbl, LV_LABEL_LONG_MODE_DOTS);
  lv_obj_set_width(next_lbl, 440);
  lv_obj_set_pos(next_lbl, 20, 348);

  b_back = button("Back", "prev", false);
  lv_obj_align(b_back, LV_ALIGN_BOTTOM_LEFT, 20, -16);
  b_next = button("Next", "next", true);
  lv_obj_align(b_next, LV_ALIGN_BOTTOM_RIGHT, -20, -16);

  idle = lv_obj_create(scr);
  lv_obj_remove_style_all(idle);
  lv_obj_set_size(idle, 420, LV_SIZE_CONTENT);
  lv_obj_set_flex_flow(idle, LV_FLEX_FLOW_COLUMN);
  lv_obj_set_flex_align(idle, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
  lv_obj_set_style_pad_row(idle, 8, 0);
  lv_obj_center(idle);
  lv_obj_remove_flag(idle, LV_OBJ_FLAG_CLICKABLE);
  text(idle, &geist_md_20, P_TEXT, "Presenter");
  lv_obj_t *hint = text(idle, &geist_14, P_DIM,
                        "Start a slideshow in Google Slides.\nYour notes and the slide controls appear here.");
  lv_obj_set_style_text_align(hint, LV_TEXT_ALIGN_CENTER, 0);

  lv_obj_t *parts[] = {hdr_slide, hdr_timer, sub, notes_box, next_lbl, b_back, b_next};
  for (lv_obj_t *o : parts) show(o, false);
  return scr;
}

void pres_set_listener(void (*cb)(bool)) { listener = cb; }
bool pres_active() { return active; }

bool pres_handle(const char *t, JsonObjectConst m) {
  if (strcmp(t, "pres")) return false;
  bool now = m["active"] | false;
  if (now) {
    int idx = m["idx"] | 0;
    lv_label_set_text_fmt(hdr_slide, "Slide %d of %d", idx, (int)(m["total"] | 0));
    const char *deck = m["deck"] | "";
    const char *title = m["title"] | "";
    String s = String(deck) + (*title ? String(" \xC2\xB7 ") + title : String(""));
    lv_label_set_text(sub, s.c_str());
    const char *n = m["notes"] | "";
    lv_label_set_text(notes, *n ? n : "No speaker notes on this slide.");
    lv_obj_set_style_text_color(notes, hex(*n ? P_TEXT : P_DIM), 0);
    const char *nx = m["next"] | "";
    String ns = *nx ? String("Next \xC2\xB7 ") + nx : String(idx >= (int)(m["total"] | 0) ? "Last slide" : "");
    lv_label_set_text(next_lbl, ns.c_str());
    if (idx != last_idx) lv_obj_scroll_to_y(notes_box, 0, LV_ANIM_OFF);
    last_idx = idx;
  }
  if (now != active) {
    active = now;
    if (active) started_ms = millis();
    lv_obj_t *parts[] = {hdr_slide, hdr_timer, sub, notes_box, next_lbl, b_back, b_next};
    for (lv_obj_t *o : parts) show(o, active);
    show(idle, !active);
    last_idx = active ? last_idx : -1;
    if (listener) listener(active);
  }
  return true;
}

void pres_tick() {
  if (!active || millis() - last_tick < 1000) return;
  last_tick = millis();
  uint32_t s = (millis() - started_ms) / 1000;
  if (s >= 3600) lv_label_set_text_fmt(hdr_timer, "%lu:%02lu:%02lu", s / 3600, (s / 60) % 60, s % 60);
  else lv_label_set_text_fmt(hdr_timer, "%lu:%02lu", s / 60, s % 60);
}
