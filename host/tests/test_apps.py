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
    assert grid(12)["cols"] == 3 and len(grid(12)["cells"]) == 9  # capped at 9


def test_parse_badge():
    assert parse_badge('"StatusLabel"={ "label"="3" }') == "3"
    assert parse_badge('"StatusLabel"={ "label"="•" }') == "•"
    assert parse_badge('[ NULL ]  ASN:0x0-0x3d63d6: (in front)') == ""
    assert parse_badge("") == ""


def test_config_default_created(tmp_path):
    p = tmp_path / "apps.json"
    assert load_config(p) == DEFAULT_APPS
    assert json.loads(p.read_text())["apps"] == DEFAULT_APPS
    p.write_text(json.dumps({"apps": ["a.b.c"]}))
    assert load_config(p) == ["a.b.c"]
    p.write_text("not json")
    assert load_config(p) == DEFAULT_APPS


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

    def find(self, bid):
        return None if bid == "com.tinyspeck.slackmacgap" else (bid.split(".")[-1].title(), f"/Applications/{bid}.app")

    def icon(self, path, override=None):
        self.icon_calls.append((path, override))
        return Image.new("RGBA", (256, 256), (200, 200, 200, 255))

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
