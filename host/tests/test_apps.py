import asyncio
import json
from pathlib import Path

from PIL import Image

from deskapprover.apps import (AppsController, DEFAULT_APPS, grid, load_config, parse_badge,
                               render_grid)


def test_grid_geometry():
    g2 = grid(4)
    assert g2["cols"] == 2 and g2["icon"] == 128 and len(g2["cells"]) == 4
    assert (g2["cells"][3]["x"], g2["cells"][3]["y"]) == (360, 360)
    g3 = grid(7)
    assert g3["cols"] == 3 and g3["icon"] == 88 and len(g3["cells"]) == 7
    g12 = grid(12)  # more than 9: pages of 9, stacked; the board flips between them
    assert g12["cols"] == 3 and len(g12["cells"]) == 12 and g12["height"] == 960 and g12["pages"] == 2
    assert g12["cells"][9]["y"] == 480 + 240  # page 2: one centred row of three
    assert g12["cells"][9]["x"] == 80
    assert grid(9)["height"] == 480 and len(grid(40)["cells"]) == 24  # capped at 24


def test_parse_badge():
    assert parse_badge('"StatusLabel"={ "label"="3" }') == "3"
    assert parse_badge('"StatusLabel"={ "label"="•" }') == "•"
    assert parse_badge('[ NULL ]  ASN:0x0-0x3d63d6: (in front)') == ""
    assert parse_badge("") == ""


def test_config_default_is_dock(tmp_path):
    from deskapprover.apps import load_entries
    p = tmp_path / "apps.json"
    assert load_entries(p) is None  # missing → mirror the Dock, and write that default
    assert json.loads(p.read_text()) == {"source": "dock"}
    p.write_text(json.dumps({"apps": ["a.b.c"]}))
    assert load_config(p) == ["a.b.c"]
    p.write_text("not json")
    assert load_entries(p) is None


def test_dock_order_pinned_then_running_capped():
    from deskapprover.apps import dock_order
    pinned = ["app.zen-browser.zen", "com.openai.codex", "ai.opencode.desktop"]
    running = ["com.anthropic.claudefordesktop", "app.zen-browser.zen", "com.apple.finder"]
    assert dock_order(pinned, running) == ["com.apple.finder", "app.zen-browser.zen", "com.openai.codex",
                                           "ai.opencode.desktop", "com.anthropic.claudefordesktop"]
    many = [f"p.{i}" for i in range(22)]
    out = dock_order(many, ["r.1", "r.2", "r.3"])
    assert len(out) == 24 and out[-1] == "r.1"  # pinned win, running-only dropped first


def test_parse_dock_plist():
    import plistlib
    from deskapprover.apps import pinned_from_dock_plist
    raw = plistlib.dumps({"persistent-apps": [
        {"tile-data": {"bundle-identifier": "app.zen-browser.zen"}},
        {"tile-data": {"file-label": "no id"}},
        {"tile-data": {"bundle-identifier": "com.openai.codex"}}]})
    assert pinned_from_dock_plist(raw) == ["app.zen-browser.zen", "com.openai.codex"]
    assert pinned_from_dock_plist(b"garbage") == []


async def test_dock_mode_uses_mac_dock(tmp_path):
    c, sent, pushed, mac = make(tmp_path)
    c.config.write_text(json.dumps({"source": "dock"}))
    mac.dock_ids = ["com.anthropic.claudefordesktop", "ai.opencode.desktop"]
    await c.poll()
    assert c.apps == ["com.anthropic.claudefordesktop", "ai.opencode.desktop"]


def test_render_tall_grid():
    icons = [(f"A{i}", Image.new("RGBA", (64, 64), (i * 10, 0, 0, 255))) for i in range(12)]
    assert render_grid(icons).size == (480, 960)


def test_render_grid_size_and_icons():
    icons = [("Claude", Image.new("RGBA", (256, 256), (217, 119, 87, 255))),
             ("Zen", Image.new("RGBA", (256, 256), (30, 30, 30, 255)))]
    img = render_grid(icons)
    assert img.size == (480, 480)
    cell = grid(2)["cells"][0]
    assert img.getpixel((cell["x"], cell["y"] - 14))[:3] == (217, 119, 87)


class FakeMac:
    def __init__(self):
        self.opened = []
        self.running = {"com.anthropic.claudefordesktop"}
        self.badges = {"com.anthropic.claudefordesktop": "2"}
        self.icon_calls = []
        self.dock_ids = []

    def find(self, bid):
        return None if bid == "com.tinyspeck.slackmacgap" else (bid.split(".")[-1].title(), f"/Applications/{bid}.app")

    def icon(self, path, override=None):
        self.icon_calls.append((path, override))
        return Image.new("RGBA", (256, 256), (200, 200, 200, 255))

    def dock(self):
        return self.dock_ids

    def status(self, bids):
        return {b: {"running": b in self.running, "badge": self.badges.get(b, "")} for b in bids}

    def open(self, bid):
        self.opened.append(bid)


def make(tmp_path):
    sent, pushed, mac = [], [], FakeMac()

    async def push(slot, key, data):
        pushed.append((slot, key))
        return True

    cfg = tmp_path / "apps.json"
    cfg.write_text(json.dumps({"apps": ["com.anthropic.claudefordesktop", "com.tinyspeck.slackmacgap",
                                         "ai.opencode.desktop"]}))
    c = AppsController(sent.append, push, mac=mac, config=cfg)
    return c, sent, pushed, mac


async def test_poll_skips_missing_apps_and_reports_status(tmp_path):
    c, sent, pushed, mac = make(tmp_path)
    await c.poll()
    await asyncio.sleep(0.05)
    msg = [m for m in sent if m["t"] == "apps"][-1]
    assert msg["n"] == 2  # Slack not installed → skipped
    assert msg["items"][0] == {"running": True, "badge": "2"}
    assert msg["items"][1] == {"running": False, "badge": ""}
    assert len(pushed) == 1 and pushed[0][0] == "apps"


async def test_grid_pushed_again_only_when_apps_change(tmp_path):
    c, sent, pushed, mac = make(tmp_path)
    await c.poll()
    await asyncio.sleep(0.05)
    await c.poll()
    await asyncio.sleep(0.05)
    assert len(pushed) == 1
    c.config.write_text(json.dumps({"apps": ["ai.opencode.desktop"]}))
    await c.poll()
    await asyncio.sleep(0.05)
    assert len(pushed) == 2


async def test_tap_opens_by_index_only(tmp_path):
    c, sent, pushed, mac = make(tmp_path)
    await c.poll()
    c.on_board({"t": "app_open", "i": 1})
    c.on_board({"t": "app_open", "i": 9})
    c.on_board({"t": "app_open", "i": "rm -rf /"})
    await asyncio.sleep(0.05)
    assert mac.opened == ["ai.opencode.desktop"]


def test_entries_accept_custom_icons(tmp_path):
    from deskapprover.apps import load_entries
    p = tmp_path / "apps.json"
    p.write_text(json.dumps({"apps": ["a.b", {"id": "c.d", "icon": "~/x.icns"}, {"icon": "no-id"}, 5]}))
    assert load_entries(p) == [("a.b", None), ("c.d", str(Path("~/x.icns").expanduser()))]
    assert load_config(p) == ["a.b", "c.d"]


async def test_custom_icon_used_for_grid(tmp_path):
    c, sent, pushed, mac = make(tmp_path)
    c.config.write_text(json.dumps({"apps": [{"id": "app.zen-browser.zen", "icon": "/tmp/zen.icns"}]}))
    await c.poll()
    await asyncio.sleep(0.05)
    assert mac.icon_calls == [("/Applications/app.zen-browser.zen.app", "/tmp/zen.icns")]
