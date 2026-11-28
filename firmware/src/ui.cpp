#include "ui.h"
#include <Arduino.h>
#include <lvgl.h>
#include <vector>
#include "assets/fonts.h"
#include "assets/logos.h"
#include "display.h"
#include "face.h"
#include "pres.h"
#include "apps.h"
#include "touch.h"

// ---- palette ----
#define C_BG 0x0B0D10
#define C_SURFACE 0x161A20
#define C_LINE 0x191D23
#define C_TEXT 0xE8EAED
#define C_SOFT 0xC9CDD3
#define C_DIM 0x8A93A0
#define C_GREEN 0x2EA043
#define C_GREEN_INK 0x06210E
#define C_AMBER 0xD29922
#define C_AMBER_INK 0x2B1D03
#define C_RED 0xF27C7C
#define C_RED_EDGE 0x3A2226
#define C_BTN 0x1C2027
#define C_CLAY 0xD97757

static const uint32_t TAP_GUARD_MS = 400;
static const uint32_t DIM_AFTER_MS = 60000;
static const int PAD = 20;

struct Req {
  String id, tool, project, name, summary, detail;
};

static decision_cb_t decide;
static open_cb_t open_cb;
static std::vector<Req> queue;
static uint32_t card_shown_ms = 0, last_activity_ms = 0;
static bool dimmed = false;
static String open_id;

static lv_obj_t *scr_list, *scr_detail, *scr_face, *scr_pres, *scr_apps;
static bool any_waiting = false;
static bool locked = false;  // pulled down to the face: only approval cards interrupt
static uint32_t screen_ms = 0;
static const uint32_t BACK_TO_FACE_MS = 60000;  // back to the face after 1 min idle
static uint8_t bl_level = 100;
static lv_obj_t *list, *empty_box, *pill, *pill_lbl, *conn_dot, *banner;
static lv_obj_t *d_logo, *d_project, *d_state, *d_body, *d_prompt_box, *d_prompt, *d_steps, *d_reply_cap, *d_reply;
static lv_obj_t *card, *c_logo, *c_caption, *c_title, *c_count, *c_preview;

// ---------- helpers ----------
static lv_color_t hex(uint32_t c) { return lv_color_hex(c); }

static void wake() { last_activity_ms = millis(); }

static lv_obj_t *box(lv_obj_t *parent, uint32_t color, lv_opa_t opa = LV_OPA_COVER) {
  lv_obj_t *o = lv_obj_create(parent);
  lv_obj_remove_style_all(o);
  lv_obj_set_style_bg_color(o, hex(color), 0);
  lv_obj_set_style_bg_opa(o, opa, 0);
  lv_obj_remove_flag(o, LV_OBJ_FLAG_SCROLLABLE);
  return o;
}

static lv_obj_t *text(lv_obj_t *parent, const lv_font_t *font, uint32_t color, const char *t = "") {
  lv_obj_t *l = lv_label_create(parent);
  lv_obj_set_style_text_font(l, font, 0);
  lv_obj_set_style_text_color(l, hex(color), 0);
  lv_label_set_text(l, t);
  return l;
}

static const lv_image_dsc_t *logo(const String &tool, bool big) {
  bool oc = tool == "opencode";
  if (big) return oc ? &logo_opencode_40 : &logo_claude_40;
  return oc ? &logo_opencode_28 : &logo_claude_28;
}

static uint32_t state_color(const char *s) {
  if (!strcmp(s, "running")) return C_GREEN;
  if (!strcmp(s, "waiting")) return C_AMBER;
  if (!strcmp(s, "error")) return C_RED;
  return C_DIM;
}

static String ago(long secs) {
  if (secs < 60) return "just now";
  if (secs < 3600) return String(secs / 60) + " min ago";
  return String(secs / 3600) + " h ago";
}

static String sub_line(const char *state, const char *activity, long age) {
  if (!strcmp(state, "done") || !strcmp(state, "ended")) return "Finished \xC2\xB7 " + ago(age);
  if (!strcmp(state, "error")) return *activity ? String("Error \xC2\xB7 ") + activity : String("Error");
  if (*activity) {
    String a(activity);
    int i = a.indexOf(": ");
    if (i > 0 && i < 24) a = a.substring(0, i) + " \xC2\xB7 " + a.substring(i + 2);
    return a;
  }
  return "Working\xE2\x80\xA6";
}

static String human_title(const String &n) {
  String l = n;
  l.toLowerCase();
  if (l == "bash" || l == "shell") return "Run shell command";
  if (l == "edit" || l == "write" || l == "multiedit" || l == "notebookedit") return "Edit file";
  if (l == "read") return "Read file";
  if (l == "webfetch") return "Fetch web page";
  if (l == "websearch") return "Search the web";
  if (l == "task" || l == "agent" || l == "subagent") return "Start subagent";
  if (l == "external_directory") return "Access outside folder";
  return n.length() ? n : String("Permission");
}

static void go(lv_obj_t *target) {
  if (lv_screen_active() == target) return;
  if (lv_screen_active() == scr_detail && target != scr_detail) {
    open_id = "";
    open_cb(nullptr);
  }
  screen_ms = millis();
  lv_screen_load(target);
}

static void on_face_tap() {
  locked = false;
  go(scr_list);
}

static void lock_now(lv_event_t *) {
  locked = true;
  go(scr_face);
}

static void on_pull_down(lv_event_t *) {
  lv_dir_t dir = lv_indev_get_gesture_dir(lv_indev_active());
  lv_obj_t *cur = lv_screen_active();
  if (cur == scr_apps && apps_gesture(dir)) return;  // up/down flips app pages
  if (dir == LV_DIR_BOTTOM) lock_now(nullptr);
  // the apps sit side by side: sessions ⇄ Dock (app launcher) ⇄ presenter
  else if (dir == LV_DIR_LEFT && cur == scr_list) go(scr_apps);
  else if (dir == LV_DIR_RIGHT && cur == scr_apps) go(scr_list);
  else if (dir == LV_DIR_LEFT && cur == scr_apps) go(scr_pres);
  else if (dir == LV_DIR_RIGHT && cur == scr_pres) go(scr_apps);
}

static void on_pres_change(bool active) {
  if (active) {  // a slideshow started: bring up the notes (approval cards still overlay it)
    locked = false;
    wake();
    go(scr_pres);
  } else if (lv_screen_active() == scr_pres) {
    go(scr_face);
  }
}

// A small grab handle at the top centre: tap it, or pull down from the top, to lock to the face.
static void add_handle(lv_obj_t *scr) {
  lv_obj_t *hit = box(scr, C_BG, LV_OPA_TRANSP);
  lv_obj_set_size(hit, 120, 28);
  lv_obj_align(hit, LV_ALIGN_TOP_MID, 0, 0);
  lv_obj_add_flag(hit, LV_OBJ_FLAG_CLICKABLE);
  lv_obj_add_event_cb(hit, lock_now, LV_EVENT_CLICKED, nullptr);
  lv_obj_t *bar = box(hit, 0x3A3F47);
  lv_obj_set_size(bar, 44, 5);
  lv_obj_set_style_radius(bar, 3, 0);
  lv_obj_align(bar, LV_ALIGN_TOP_MID, 0, 8);
  lv_obj_remove_flag(bar, LV_OBJ_FLAG_CLICKABLE);
  lv_obj_add_event_cb(scr, on_pull_down, LV_EVENT_GESTURE, nullptr);
}

// ---------- approval card ----------
static void refresh_pill() {
  if (queue.empty()) {
    lv_obj_add_flag(pill, LV_OBJ_FLAG_HIDDEN);
  } else {
    lv_label_set_text_fmt(pill_lbl, "%u waiting", (unsigned)queue.size());
    lv_obj_remove_flag(pill, LV_OBJ_FLAG_HIDDEN);
  }
}

static void show_card() {
  refresh_pill();
  if (queue.empty()) {
    lv_obj_add_flag(card, LV_OBJ_FLAG_HIDDEN);
    return;
  }
  const Req &r = queue.front();
  lv_image_set_src(c_logo, logo(r.tool, true));
  String cap = r.project + " \xC2\xB7 " + (r.tool == "opencode" ? "OpenCode" : "Claude Code");
  lv_label_set_text(c_caption, cap.c_str());
  lv_label_set_text(c_title, human_title(r.name).c_str());
  lv_label_set_text_fmt(c_count, "1 of %u", (unsigned)queue.size());
  lv_label_set_text(c_preview, r.detail.length() ? r.detail.c_str() : r.summary.c_str());
  lv_obj_scroll_to_y(lv_obj_get_parent(c_preview), 0, LV_ANIM_OFF);
  if (lv_obj_has_flag(card, LV_OBJ_FLAG_HIDDEN)) card_shown_ms = millis();
  lv_obj_remove_flag(card, LV_OBJ_FLAG_HIDDEN);
}

static void on_decision(lv_event_t *e) {
  if (queue.empty() || millis() - card_shown_ms < TAP_GUARD_MS) return;
  bool allow = (bool)(uintptr_t)lv_event_get_user_data(e);
  String id = queue.front().id;
  queue.erase(queue.begin());
  decide(id.c_str(), allow);
  card_shown_ms = millis();
  show_card();
}

static lv_obj_t *button(lv_obj_t *parent, const char *label, bool allow) {
  lv_obj_t *b = box(parent, allow ? C_GREEN : C_BTN);
  lv_obj_set_size(b, 212, 76);
  lv_obj_set_style_radius(b, 18, 0);
  if (!allow) {
    lv_obj_set_style_border_width(b, 1, 0);
    lv_obj_set_style_border_color(b, hex(C_RED_EDGE), 0);
  }
  lv_obj_set_style_bg_opa(b, LV_OPA_80, LV_STATE_PRESSED);
  lv_obj_add_flag(b, LV_OBJ_FLAG_CLICKABLE);
  lv_obj_add_event_cb(b, on_decision, LV_EVENT_CLICKED, (void *)(uintptr_t)allow);
  lv_obj_t *l = text(b, &geist_md_20, allow ? C_GREEN_INK : C_RED, label);
  lv_obj_center(l);
  return b;
}

static void build_card() {
  card = box(lv_layer_top(), C_BG);
  lv_obj_set_size(card, 480, 480);
  lv_obj_add_flag(card, LV_OBJ_FLAG_CLICKABLE);  // swallow taps meant for screens below

  c_logo = lv_image_create(card);
  lv_obj_set_pos(c_logo, PAD, PAD + 2);

  c_caption = text(card, &geist_14, C_DIM);
  lv_label_set_long_mode(c_caption, LV_LABEL_LONG_MODE_DOTS);
  lv_obj_set_width(c_caption, 300);
  lv_obj_set_pos(c_caption, PAD + 54, PAD);

  c_title = text(card, &geist_md_24, C_TEXT);
  lv_label_set_long_mode(c_title, LV_LABEL_LONG_MODE_DOTS);
  lv_obj_set_width(c_title, 330);
  lv_obj_set_pos(c_title, PAD + 54, PAD + 18);

  c_count = text(card, &geist_14, C_DIM);
  lv_obj_align(c_count, LV_ALIGN_TOP_RIGHT, -PAD, PAD);

  lv_obj_t *pv = box(card, C_SURFACE);
  lv_obj_set_style_radius(pv, 14, 0);
  lv_obj_set_style_pad_all(pv, 14, 0);
  lv_obj_add_flag(pv, LV_OBJ_FLAG_SCROLLABLE);
  lv_obj_set_scrollbar_mode(pv, LV_SCROLLBAR_MODE_AUTO);
  lv_obj_set_size(pv, 480 - 2 * PAD, 272);
  lv_obj_set_pos(pv, PAD, 84);
  c_preview = text(pv, &geist_mono_14, C_TEXT);
  lv_label_set_long_mode(c_preview, LV_LABEL_LONG_MODE_WRAP);
  lv_obj_set_width(c_preview, 480 - 2 * PAD - 28);
  lv_obj_set_style_text_line_space(c_preview, 4, 0);

  lv_obj_align(button(card, "Deny", false), LV_ALIGN_BOTTOM_LEFT, PAD, -PAD);
  lv_obj_align(button(card, "Allow", true), LV_ALIGN_BOTTOM_RIGHT, -PAD, -PAD);
  lv_obj_add_flag(card, LV_OBJ_FLAG_HIDDEN);
}

// ---------- detail screen ----------
static void on_back(lv_event_t *) {
  go(scr_list);
}

static void detail_header(const String &tool, const char *project, const char *state, long age) {
  lv_image_set_src(d_logo, logo(tool, false));
  lv_label_set_text(d_project, project);
  String s = String(state) + (age > 0 ? " \xC2\xB7 " + ago(age) : "");
  if (!strcmp(state, "gone")) s = "no longer tracked";
  lv_label_set_text(d_state, s.c_str());
  lv_obj_set_style_text_color(d_state, hex(state_color(state)), 0);
}

static void build_detail() {
  scr_detail = lv_obj_create(nullptr);
  lv_obj_set_style_bg_color(scr_detail, hex(C_BG), 0);
  lv_obj_remove_flag(scr_detail, LV_OBJ_FLAG_SCROLLABLE);

  lv_obj_t *hdr = box(scr_detail, C_BG, LV_OPA_TRANSP);
  lv_obj_set_size(hdr, 480, 72);
  lv_obj_add_flag(hdr, LV_OBJ_FLAG_CLICKABLE);
  lv_obj_add_event_cb(hdr, on_back, LV_EVENT_CLICKED, nullptr);
  lv_obj_t *back = text(hdr, &lv_font_montserrat_20, C_DIM, LV_SYMBOL_LEFT);
  lv_obj_align(back, LV_ALIGN_LEFT_MID, PAD, 0);
  d_logo = lv_image_create(hdr);
  lv_obj_align(d_logo, LV_ALIGN_LEFT_MID, PAD + 30, 0);
  d_project = text(hdr, &geist_md_20, C_TEXT);
  lv_label_set_long_mode(d_project, LV_LABEL_LONG_MODE_DOTS);
  lv_obj_set_width(d_project, 360);
  lv_obj_set_pos(d_project, PAD + 70, 14);
  d_state = text(hdr, &geist_14, C_DIM);
  lv_obj_set_pos(d_state, PAD + 70, 40);

  d_body = lv_obj_create(scr_detail);
  lv_obj_remove_style_all(d_body);
  lv_obj_set_size(d_body, 480, 408);
  lv_obj_set_pos(d_body, 0, 72);
  lv_obj_set_style_pad_hor(d_body, PAD, 0);
  lv_obj_set_style_pad_bottom(d_body, PAD, 0);
  lv_obj_set_style_pad_row(d_body, 14, 0);
  lv_obj_set_flex_flow(d_body, LV_FLEX_FLOW_COLUMN);
  lv_obj_add_flag(d_body, LV_OBJ_FLAG_SCROLLABLE);
  lv_obj_set_scroll_dir(d_body, LV_DIR_VER);

  d_prompt_box = box(d_body, C_SURFACE);
  lv_obj_set_style_radius(d_prompt_box, 12, 0);
  lv_obj_set_style_pad_all(d_prompt_box, 12, 0);
  lv_obj_set_style_pad_row(d_prompt_box, 4, 0);
  lv_obj_set_flex_flow(d_prompt_box, LV_FLEX_FLOW_COLUMN);
  lv_obj_set_size(d_prompt_box, 440, LV_SIZE_CONTENT);
  text(d_prompt_box, &geist_14, C_DIM, "You asked");
  d_prompt = text(d_prompt_box, &geist_16, C_TEXT);
  lv_label_set_long_mode(d_prompt, LV_LABEL_LONG_MODE_WRAP);
  lv_obj_set_width(d_prompt, 416);

  d_steps = lv_obj_create(d_body);
  lv_obj_remove_style_all(d_steps);
  lv_obj_set_size(d_steps, 440, LV_SIZE_CONTENT);
  lv_obj_set_flex_flow(d_steps, LV_FLEX_FLOW_COLUMN);
  lv_obj_set_style_pad_row(d_steps, 8, 0);

  d_reply_cap = text(d_body, &geist_14, C_DIM, "Latest reply");
  d_reply = text(d_body, &geist_16, C_SOFT);
  lv_label_set_long_mode(d_reply, LV_LABEL_LONG_MODE_WRAP);
  lv_obj_set_width(d_reply, 440);
  lv_obj_set_style_border_side(d_reply, LV_BORDER_SIDE_LEFT, 0);
  lv_obj_set_style_border_width(d_reply, 2, 0);
  lv_obj_set_style_border_color(d_reply, hex(C_CLAY), 0);
  lv_obj_set_style_pad_left(d_reply, 12, 0);
  lv_obj_set_style_text_line_space(d_reply, 4, 0);
}

static void open_session(const char *id, const String &tool, const char *project, const char *state, long age) {
  open_id = id;
  detail_header(tool, project, state, age);
  lv_label_set_text(d_prompt, "");
  lv_obj_add_flag(d_prompt_box, LV_OBJ_FLAG_HIDDEN);
  lv_obj_clean(d_steps);
  lv_obj_add_flag(d_reply_cap, LV_OBJ_FLAG_HIDDEN);
  lv_obj_add_flag(d_reply, LV_OBJ_FLAG_HIDDEN);
  lv_obj_scroll_to_y(d_body, 0, LV_ANIM_OFF);
  screen_ms = millis();
  lv_screen_load(scr_detail);
  open_cb(id);
}

void ui_set_detail(JsonObjectConst d) {
  if (open_id != (d["id"] | "")) return;
  detail_header(String(d["tool"] | ""), d["project"] | "", d["state"] | "", d["age"] | 0L);

  const char *prompt = d["prompt"] | "";
  lv_label_set_text(d_prompt, prompt);
  if (*prompt) lv_obj_remove_flag(d_prompt_box, LV_OBJ_FLAG_HIDDEN);
  else lv_obj_add_flag(d_prompt_box, LV_OBJ_FLAG_HIDDEN);

  lv_obj_clean(d_steps);
  JsonArrayConst steps = d["steps"];
  if (steps.size() == 0) {
    text(d_steps, &geist_14, C_DIM, "No steps yet");
  }
  for (JsonObjectConst s : steps) {
    lv_obj_t *row = lv_obj_create(d_steps);
    lv_obj_remove_style_all(row);
    lv_obj_set_size(row, 440, LV_SIZE_CONTENT);
    lv_obj_t *at = text(row, &geist_mono_14, C_DIM, s["at"] | "");
    lv_obj_set_pos(at, 0, 1);
    lv_obj_t *t = text(row, &geist_14, C_TEXT, s["text"] | "");
    lv_label_set_long_mode(t, LV_LABEL_LONG_MODE_DOTS);
    lv_obj_set_width(t, 386);
    lv_obj_set_pos(t, 54, 0);
  }

  const char *reply = d["reply"] | "";
  lv_label_set_text(d_reply, reply);
  if (*reply) {
    lv_obj_remove_flag(d_reply_cap, LV_OBJ_FLAG_HIDDEN);
    lv_obj_remove_flag(d_reply, LV_OBJ_FLAG_HIDDEN);
  } else {
    lv_obj_add_flag(d_reply_cap, LV_OBJ_FLAG_HIDDEN);
    lv_obj_add_flag(d_reply, LV_OBJ_FLAG_HIDDEN);
  }
}

// ---------- sessions list ----------
struct RowData {
  char id[48];
  char tool[12];
  char project[48];
  char state[12];
  long age;
};

static void on_row(lv_event_t *e) {
  lv_obj_t *row = (lv_obj_t *)lv_event_get_current_target(e);
  RowData *r = (RowData *)lv_obj_get_user_data(row);
  if (r) open_session(r->id, String(r->tool), r->project, r->state, r->age);
}

static void on_row_delete(lv_event_t *e) {
  lv_obj_t *row = (lv_obj_t *)lv_event_get_current_target(e);
  free(lv_obj_get_user_data(row));
}

static void build_list() {
  scr_list = lv_screen_active();
  lv_obj_set_style_bg_color(scr_list, hex(C_BG), 0);
  lv_obj_remove_flag(scr_list, LV_OBJ_FLAG_SCROLLABLE);

  lv_obj_t *title = text(scr_list, &geist_md_24, C_TEXT, "Sessions");
  lv_obj_set_pos(title, PAD, PAD);

  conn_dot = box(scr_list, C_DIM);
  lv_obj_set_size(conn_dot, 10, 10);
  lv_obj_set_style_radius(conn_dot, LV_RADIUS_CIRCLE, 0);
  lv_obj_align(conn_dot, LV_ALIGN_TOP_RIGHT, -PAD, PAD + 10);

  pill = box(scr_list, C_AMBER);
  lv_obj_set_style_radius(pill, 12, 0);
  lv_obj_set_style_pad_hor(pill, 10, 0);
  lv_obj_set_style_pad_ver(pill, 3, 0);
  lv_obj_set_size(pill, LV_SIZE_CONTENT, LV_SIZE_CONTENT);
  lv_obj_align(pill, LV_ALIGN_TOP_RIGHT, -PAD - 22, PAD + 3);
  pill_lbl = text(pill, &geist_md_16, C_AMBER_INK, "");
  lv_obj_add_flag(pill, LV_OBJ_FLAG_HIDDEN);

  list = lv_obj_create(scr_list);
  lv_obj_remove_style_all(list);
  lv_obj_set_size(list, 480, 480 - 70);
  lv_obj_set_pos(list, 0, 70);
  lv_obj_set_flex_flow(list, LV_FLEX_FLOW_COLUMN);
  lv_obj_add_flag(list, LV_OBJ_FLAG_SCROLLABLE);
  lv_obj_set_scroll_dir(list, LV_DIR_VER);

  empty_box = box(scr_list, C_BG, LV_OPA_TRANSP);
  lv_obj_set_size(empty_box, 400, LV_SIZE_CONTENT);
  lv_obj_set_flex_flow(empty_box, LV_FLEX_FLOW_COLUMN);
  lv_obj_set_flex_align(empty_box, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
  lv_obj_set_style_pad_row(empty_box, 6, 0);
  lv_obj_center(empty_box);
  text(empty_box, &geist_md_20, C_TEXT, "No active sessions");
  lv_obj_t *hint = text(empty_box, &geist_14, C_DIM, "Start Claude Code or OpenCode and it'll show up here.");
  lv_obj_set_style_text_align(hint, LV_TEXT_ALIGN_CENTER, 0);

  banner = box(scr_list, C_BTN);
  lv_obj_set_size(banner, 480, 36);
  lv_obj_align(banner, LV_ALIGN_BOTTOM_MID, 0, 0);
  lv_obj_t *bl = text(banner, &geist_14, C_RED, "Mac helper not connected");
  lv_obj_center(bl);
}

void ui_set_sessions(JsonArrayConst arr) {
  bool waiting = false, running = false;
  for (JsonObjectConst s : arr) {
    const char *st = s["state"] | "";
    waiting |= !strcmp(st, "waiting");
    running |= !strcmp(st, "running");
  }
  any_waiting = waiting;
  face_set_activity(running, waiting);
  if (waiting && !locked && lv_screen_active() == scr_face) {
    wake();
    go(scr_list);
  }
  int32_t scroll = lv_obj_get_scroll_y(list);
  lv_obj_clean(list);
  size_t n = 0;
  for (JsonObjectConst s : arr) {
    n++;
    const char *state = s["state"] | "";
    String tool = s["tool"] | "";
    long age = s["age"] | 0L;

    lv_obj_t *row = box(list, C_BG);
    lv_obj_set_size(row, 480, 68);
    lv_obj_set_style_border_side(row, LV_BORDER_SIDE_BOTTOM, 0);
    lv_obj_set_style_border_width(row, 1, 0);
    lv_obj_set_style_border_color(row, hex(C_LINE), 0);
    lv_obj_set_style_bg_color(row, hex(C_SURFACE), LV_STATE_PRESSED);
    lv_obj_add_flag(row, LV_OBJ_FLAG_CLICKABLE);
    lv_obj_add_flag(row, LV_OBJ_FLAG_SCROLL_ON_FOCUS);

    RowData *rd = (RowData *)calloc(1, sizeof(RowData));
    strlcpy(rd->id, s["id"] | "", sizeof(rd->id));
    strlcpy(rd->tool, tool.c_str(), sizeof(rd->tool));
    strlcpy(rd->project, s["project"] | "?", sizeof(rd->project));
    strlcpy(rd->state, state, sizeof(rd->state));
    rd->age = age;
    lv_obj_set_user_data(row, rd);
    lv_obj_add_event_cb(row, on_row, LV_EVENT_CLICKED, nullptr);
    lv_obj_add_event_cb(row, on_row_delete, LV_EVENT_DELETE, nullptr);

    lv_obj_t *img = lv_image_create(row);
    lv_image_set_src(img, logo(tool, false));
    lv_obj_align(img, LV_ALIGN_LEFT_MID, PAD, 0);

    lv_obj_t *proj = text(row, &geist_md_16, C_TEXT, rd->project);
    lv_label_set_long_mode(proj, LV_LABEL_LONG_MODE_DOTS);
    lv_obj_set_width(proj, 270);
    lv_obj_set_pos(proj, PAD + 42, 13);

    String sub = sub_line(state, s["activity"] | "", age);
    lv_obj_t *sl = text(row, &geist_14, C_DIM, sub.c_str());
    lv_label_set_long_mode(sl, LV_LABEL_LONG_MODE_DOTS);
    lv_obj_set_width(sl, 300);
    lv_obj_set_pos(sl, PAD + 42, 37);

    lv_obj_t *st = text(row, &geist_14, state_color(state), state);
    lv_obj_align(st, LV_ALIGN_RIGHT_MID, -PAD - 22, 0);
    lv_obj_t *chev = text(row, &lv_font_montserrat_14, C_DIM, LV_SYMBOL_RIGHT);
    lv_obj_align(chev, LV_ALIGN_RIGHT_MID, -PAD, 0);
  }
  lv_obj_scroll_to_y(list, scroll, LV_ANIM_OFF);
  if (n) lv_obj_add_flag(empty_box, LV_OBJ_FLAG_HIDDEN);
  else lv_obj_remove_flag(empty_box, LV_OBJ_FLAG_HIDDEN);
}

// ---------- requests / connection ----------
void ui_push_request(JsonObjectConst r) {
  String id = r["id"] | "";
  for (auto &q : queue)
    if (q.id == id) return;  // re-sent after reconnect
  if (queue.size() >= 16) return;
  queue.push_back({id, r["tool"] | "", r["project"] | "", r["name"] | "", r["summary"] | "", r["detail"] | ""});
  wake();
  show_card();
}

void ui_cancel(const char *id) {
  for (size_t i = 0; i < queue.size(); i++) {
    if (queue[i].id == id) {
      if (i == 0) card_shown_ms = millis();
      queue.erase(queue.begin() + i);
      show_card();
      return;
    }
  }
}

void ui_set_connected(bool c) {
  lv_obj_set_style_bg_color(conn_dot, hex(c ? C_GREEN : C_DIM), 0);
  if (c) {
    lv_obj_add_flag(banner, LV_OBJ_FLAG_HIDDEN);
    if (open_id.length()) open_cb(open_id.c_str());  // re-request detail after reconnect
  } else {
    lv_obj_remove_flag(banner, LV_OBJ_FLAG_HIDDEN);
    queue.clear();  // helper times out pending requests on disconnect
    show_card();
  }
}

static void set_backlight(uint8_t pct) {
  if (pct != bl_level) {
    display_backlight(pct);
    bl_level = pct;
  }
}

void ui_tick() {
  uint32_t now = millis();
  if (touch_last_ms > last_activity_ms) wake();
  face_tick();
  bool on_face = lv_screen_active() == scr_face;
  // List/detail fall back to the face once nothing needs you and you've stopped touching it.
  bool presenting_here = lv_screen_active() == scr_pres && pres_active();
  pres_tick();
  if (!on_face && !presenting_here && queue.empty() && (!any_waiting || locked) && now - max(screen_ms, (uint32_t)touch_last_ms) > BACK_TO_FACE_MS) {
    go(scr_face);
    on_face = true;
  }
  if (!queue.empty()) set_backlight(100);
  else if (on_face) set_backlight(face_is_night() ? 25 : 100);
  else if (presenting_here) set_backlight(100);  // never dim mid-talk
  else if (now - last_activity_ms > DIM_AFTER_MS) set_backlight(8);
  else set_backlight(100);
  dimmed = bl_level < 100;
}

void ui_set_time(int64_t local_epoch) { face_set_time(local_epoch); }

void ui_init(decision_cb_t on_dec, open_cb_t on_open) {
  decide = on_dec;
  open_cb = on_open;
  build_list();
  build_detail();
  build_card();
  add_handle(scr_list);
  add_handle(scr_detail);
  scr_pres = pres_build();
  add_handle(scr_pres);
  scr_apps = apps_build();
  add_handle(scr_apps);
  pres_set_listener(on_pres_change);
  scr_face = face_init(on_face_tap);
  screen_ms = millis();
  lv_screen_load(scr_face);
  ui_set_connected(false);
  last_activity_ms = millis();
}
