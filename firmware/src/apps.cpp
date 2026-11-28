#include "apps.h"
#include <Arduino.h>
#include "assets/fonts.h"
#include "daily.h"
#include "link.h"

static const int MAX_APPS = 24;
static lv_obj_t *scr, *pane, *bg, *empty, *dots[3];
static int pages = 1, page = 0;
static lv_obj_t *hit[MAX_APPS], *dot[MAX_APPS], *badge[MAX_APPS], *badge_lbl[MAX_APPS];

static lv_color_t hex(uint32_t c) { return lv_color_hex(c); }

static void show(lv_obj_t *o, bool on) {
  if (on) lv_obj_remove_flag(o, LV_OBJ_FLAG_HIDDEN);
  else lv_obj_add_flag(o, LV_OBJ_FLAG_HIDDEN);
}

static void on_tap(lv_event_t *e) {
  JsonDocument d;
  d["t"] = "app_open";
  d["i"] = (int)(intptr_t)lv_event_get_user_data(e);
  link_send(d);
}

static void refresh_bg() {
  const lv_image_dsc_t *img = apps_image();
  if (!img) return;
  lv_image_set_src(bg, nullptr);
  lv_image_set_src(bg, img);
}

lv_obj_t *apps_build() {
  scr = lv_obj_create(nullptr);
  lv_obj_set_style_bg_color(scr, hex(0x0B0D10), 0);
  lv_obj_remove_flag(scr, LV_OBJ_FLAG_SCROLLABLE);
  // Pages of 9 apps are stacked in one tall picture; the pane moves up by 480 px per page.
  // Flipping (one redraw) instead of free scrolling, which is too slow to draw smoothly here.
  pane = lv_obj_create(scr);
  lv_obj_remove_style_all(pane);
  lv_obj_set_size(pane, 480, 3 * 480);
  lv_obj_set_pos(pane, 0, 0);
  lv_obj_remove_flag(pane, LV_OBJ_FLAG_SCROLLABLE);
  lv_obj_remove_flag(pane, LV_OBJ_FLAG_CLICKABLE);
  bg = lv_image_create(pane);
  lv_obj_set_pos(bg, 0, 0);
  lv_obj_remove_flag(bg, LV_OBJ_FLAG_CLICKABLE);

  for (int i = 0; i < MAX_APPS; i++) {
    hit[i] = lv_obj_create(pane);
    lv_obj_remove_style_all(hit[i]);
    lv_obj_set_style_radius(hit[i], 28, 0);
    lv_obj_set_style_bg_color(hit[i], hex(0xFFFFFF), LV_STATE_PRESSED);
    lv_obj_set_style_bg_opa(hit[i], 28, LV_STATE_PRESSED);
    lv_obj_add_flag(hit[i], LV_OBJ_FLAG_CLICKABLE);
    lv_obj_add_event_cb(hit[i], on_tap, LV_EVENT_CLICKED, (void *)(intptr_t)i);

    dot[i] = lv_obj_create(pane);
    lv_obj_remove_style_all(dot[i]);
    lv_obj_set_size(dot[i], 6, 6);
    lv_obj_set_style_radius(dot[i], LV_RADIUS_CIRCLE, 0);
    lv_obj_set_style_bg_color(dot[i], hex(0xC9CDD3), 0);
    lv_obj_set_style_bg_opa(dot[i], LV_OPA_COVER, 0);
    lv_obj_remove_flag(dot[i], LV_OBJ_FLAG_CLICKABLE);

    badge[i] = lv_obj_create(pane);
    lv_obj_remove_style_all(badge[i]);
    lv_obj_set_style_radius(badge[i], 14, 0);
    lv_obj_set_style_bg_color(badge[i], hex(0xFF3B30), 0);
    lv_obj_set_style_bg_opa(badge[i], LV_OPA_COVER, 0);
    lv_obj_set_style_pad_hor(badge[i], 8, 0);
    lv_obj_set_height(badge[i], 28);
    lv_obj_set_width(badge[i], LV_SIZE_CONTENT);
    lv_obj_set_style_min_width(badge[i], 28, 0);
    lv_obj_remove_flag(badge[i], LV_OBJ_FLAG_CLICKABLE);
    badge_lbl[i] = lv_label_create(badge[i]);
    lv_obj_set_style_text_font(badge_lbl[i], &geist_md_16, 0);
    lv_obj_set_style_text_color(badge_lbl[i], hex(0xFFFFFF), 0);
    lv_obj_center(badge_lbl[i]);

    show(hit[i], false);
    show(dot[i], false);
    show(badge[i], false);
  }

  empty = lv_label_create(scr);
  lv_obj_set_style_text_font(empty, &geist_14, 0);
  lv_obj_set_style_text_color(empty, hex(0x8A93A0), 0);
  lv_obj_set_style_text_align(empty, LV_TEXT_ALIGN_CENTER, 0);
  lv_label_set_text(empty, "No apps yet.\nList them in ~/.config/desk-approver/apps.json");
  lv_obj_center(empty);

  for (int p = 0; p < 3; p++) {
    dots[p] = lv_obj_create(scr);
    lv_obj_remove_style_all(dots[p]);
    lv_obj_set_size(dots[p], 6, 6);
    lv_obj_set_style_radius(dots[p], LV_RADIUS_CIRCLE, 0);
    lv_obj_set_style_bg_opa(dots[p], LV_OPA_COVER, 0);
    lv_obj_remove_flag(dots[p], LV_OBJ_FLAG_CLICKABLE);
    show(dots[p], false);
  }

  apps_set_listener(refresh_bg);
  return scr;
}

static void show_page() {
  lv_obj_set_y(pane, -page * 480);
  int top = 240 - (pages * 14) / 2;
  for (int p = 0; p < 3; p++) {
    show(dots[p], pages > 1 && p < pages);
    lv_obj_set_pos(dots[p], 466, top + p * 14);
    lv_obj_set_style_bg_color(dots[p], hex(p == page ? 0xE8EAED : 0x4A515C), 0);
  }
}

bool apps_gesture(lv_dir_t dir) {
  if (dir == LV_DIR_TOP && page + 1 < pages) {
    page++;
  } else if (dir == LV_DIR_BOTTOM && page > 0) {
    page--;
  } else {
    return dir == LV_DIR_TOP;  // swipe up on the last page: nothing to do, but don't pass it on
  }
  show_page();
  return true;
}

bool apps_handle(const char *t, JsonObjectConst m) {
  if (strcmp(t, "apps")) return false;
  int n = min((int)(m["n"] | 0), MAX_APPS);
  int new_pages = max(1, min(3, (int)(m["pages"] | 1)));
  if (new_pages != pages) {
    pages = new_pages;
    if (page >= pages) page = pages - 1;
  }
  show_page();
  int cell = m["cell"] | 240;
  JsonArrayConst geo = m["geo"];
  JsonArrayConst items = m["items"];
  show(empty, n == 0);
  show(bg, n > 0);

  for (int i = 0; i < MAX_APPS; i++) {
    bool on = i < n;
    show(hit[i], on);
    if (!on) {
      show(dot[i], false);
      show(badge[i], false);
      continue;
    }
    JsonObjectConst g = geo[i];
    JsonObjectConst it = items[i];
    int x = g["x"] | 0, y = g["y"] | 0;
    lv_obj_set_size(hit[i], cell - 12, cell - 12);
    lv_obj_set_pos(hit[i], x - (cell - 12) / 2, y - (cell - 12) / 2);
    lv_obj_set_pos(dot[i], x - 3, (int)(g["dot_y"] | 0) - 3);
    show(dot[i], it["running"] | false);
    const char *b = it["badge"] | "";
    if (*b) {
      lv_label_set_text(badge_lbl[i], b);
      lv_obj_update_layout(badge[i]);
      lv_obj_set_pos(badge[i], (int)(g["bx"] | 0) - lv_obj_get_width(badge[i]) / 2,
                     (int)(g["by"] | 0) - 14);
    }
    show(badge[i], *b != 0);
  }
  return true;
}
