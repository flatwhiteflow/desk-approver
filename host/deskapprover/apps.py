"""App launcher tab: a grid of Mac apps on the screen; tap to bring one to the front.

The Mac renders the grid (real icons + names) into a 480x480 picture; the board draws the live
bits on top (running dot, Dock badge) and reports taps by index. Opening uses `open -b`, the same
as clicking the Dock icon, so no special permissions are needed.
"""
import asyncio
import io
import json
import logging
import math
import os
import plistlib
import re
import subprocess
import tempfile
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

log = logging.getLogger("deskd.apps")
CONFIG = Path(os.environ.get("DESK_APPS_CONFIG", "~/.config/desk-approver/apps.json")).expanduser()
DEFAULT_APPS = ["com.tinyspeck.slackmacgap", "com.anthropic.claudefordesktop", "ai.opencode.desktop",
                "app.zen-browser.zen"]
FONT = Path(__file__).resolve().parents[2] / "firmware" / "assets" / "fonts" / "Geist-Medium.ttf"
W, MAX_APPS, ONE_SCREEN = 480, 24, 9  # beyond 9 apps: pages of 9


def load_entries(path: Path = CONFIG) -> list[tuple[str, str | None]] | None:
    """None means "mirror the Dock" (the default, {"source": "dock"}). A custom list is
    {"apps": [bundle ID, or {"id": bundle ID, "icon": "/path/to/icon.icns or .png"}, ...]}."""
    try:
        cfg = json.loads(path.read_text())
        if cfg.get("source") == "dock" or "apps" not in cfg:
            return None
        apps = cfg["apps"]
        if not isinstance(apps, list):
            raise TypeError
        out = []
        for a in apps:
            if isinstance(a, str):
                out.append((a, None))
            elif isinstance(a, dict) and isinstance(a.get("id"), str):
                icon = a.get("icon")
                out.append((a["id"], str(Path(icon).expanduser()) if isinstance(icon, str) else None))
        return out
    except FileNotFoundError:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"source": "dock"}) + "\n")
    except (ValueError, KeyError, TypeError, AttributeError):
        log.warning("apps config unreadable, mirroring the Dock: %s", path)
    return None


def load_config(path: Path = CONFIG) -> list[str] | None:
    entries = load_entries(path)
    return None if entries is None else [bid for bid, _ in entries]


def pinned_from_dock_plist(raw: bytes) -> list[str]:
    try:
        d = plistlib.loads(raw)
    except Exception:
        return []
    out = []
    for tile in d.get("persistent-apps", []) or []:
        bid = (tile.get("tile-data") or {}).get("bundle-identifier")
        if isinstance(bid, str) and bid:
            out.append(bid)
    return out


def dock_order(pinned: list[str], running: list[str]) -> list[str]:
    """Like the Dock: Finder, pinned apps in order, then running apps that aren't pinned.
    Capped at 24; running-only apps are the first to go."""
    out = ["com.apple.finder"]
    for b in pinned:
        if b not in out:
            out.append(b)
    for b in running:
        if b not in out:
            out.append(b)
    return out[:MAX_APPS]


def _cells(k: int, cols: int, top: int) -> list[dict]:
    """Lay out k apps on one 480x480 page starting at y=top, centring a partial last row."""
    cell = W // cols
    lift = 14 if cols == 2 else 10
    icon = 128 if cols == 2 else 88
    rows = max(1, math.ceil(k / cols))
    oy = top + (W - rows * cell) // 2
    out = []
    for i in range(k):
        row = i // cols
        in_row = min(cols, k - row * cols)
        x = (W - in_row * cell) // 2 + (i % cols) * cell + cell // 2
        y = oy + row * cell + cell // 2
        icy = y - lift
        label_y = icy + icon // 2 + 10
        out.append({"x": x, "y": y, "icy": icy, "label_y": label_y,
                    "dot_y": label_y + (28 if cols == 2 else 22),
                    "bx": x + icon // 2 - 6, "by": icy - icon // 2 + 6})
    return out


def grid(n: int) -> dict:
    """Cell geometry shared by the Mac render and the board overlay (sent to the board).
    Up to 9 apps fit one screen; beyond that, pages of 9 are stacked and the board flips pages."""
    n = min(n, MAX_APPS)
    cols = 2 if n <= 4 else 3
    pages = max(1, math.ceil(n / ONE_SCREEN))
    cells = []
    for p in range(pages):
        k = min(ONE_SCREEN, n - p * ONE_SCREEN) if n else 0
        cells += _cells(k, cols, p * W)
    return {"cols": cols, "cell": W // cols, "icon": 128 if cols == 2 else 88, "pages": pages,
            "height": pages * W, "cells": cells}


def render_grid(icons: list[tuple[str, Image.Image]]) -> Image.Image:
    g = grid(len(icons))
    out = Image.new("RGB", (W, g["height"]), (11, 13, 16))
    draw = ImageDraw.Draw(out)
    try:
        font = ImageFont.truetype(str(FONT), 18 if g["cols"] == 2 else 14)
    except OSError:
        font = ImageFont.load_default()
    for (name, icon), c in zip(icons, g["cells"]):
        s = g["icon"]
        ic = icon.convert("RGBA").resize((s, s), Image.LANCZOS)
        out.paste(ic, (c["x"] - s // 2, c["icy"] - s // 2), ic)
        label = name if draw.textlength(name, font=font) <= g["cell"] - 16 else name[: max(1, len(name) - 3)] + "…"
        draw.text((c["x"], c["label_y"]), label, font=font, fill=(232, 234, 237), anchor="mt")
    return out


def to_jpeg(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=88, progressive=False, optimize=True, subsampling="4:2:0")
    return buf.getvalue()


def parse_badge(text: str) -> str:
    m = re.search(r'"label"="([^"]*)"', text or "")
    return m.group(1) if m else ""


ICON_JXA = '''
ObjC.import("AppKit");
function run(argv) {
  var img = $.NSWorkspace.sharedWorkspace.iconForFile(argv[0]);
  var size = $.NSMakeSize(512, 512);
  var rep = $.NSBitmapImageRep.alloc.initWithBitmapDataPlanesPixelsWidePixelsHighBitsPerSampleSamplesPerPixelHasAlphaIsPlanarColorSpaceNameBytesPerRowBitsPerPixel(
    null, 512, 512, 8, 4, true, false, $.NSDeviceRGBColorSpace, 0, 0);
  $.NSGraphicsContext.saveGraphicsState;
  $.NSGraphicsContext.setCurrentContext($.NSGraphicsContext.graphicsContextWithBitmapImageRep(rep));
  img.drawInRectFromRectOperationFraction($.NSMakeRect(0, 0, 512, 512), $.NSZeroRect, $.NSCompositingOperationSourceOver, 1);
  $.NSGraphicsContext.restoreGraphicsState;
  rep.representationUsingTypeProperties($.NSBitmapImageFileTypePNG, $()).writeToFileAtomically(argv[1], true);
}
'''

RUNNING_JXA = '''
ObjC.import("AppKit");
var r = $.NSWorkspace.sharedWorkspace.runningApplications, out = [];
for (var i = 0; i < r.count; i++) {
  var a = r.objectAtIndex(i), b = a.bundleIdentifier;
  // activationPolicy 0 = "regular": the apps that appear in the Dock
  if (b && !b.isNil()) out.push(b.js + " " + a.activationPolicy);
}
out.join("\\n");
'''


def _run(args: list[str], timeout: float = 5) -> str:
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=timeout).stdout
    except (subprocess.TimeoutExpired, OSError):
        return ""


class Mac:
    """The real Mac side; swapped for a fake in tests."""

    def __init__(self):
        self._found: dict[str, tuple[float, tuple[str, str] | None]] = {}

    def find(self, bid: str) -> tuple[str, str] | None:
        hit = self._found.get(bid)
        if hit and time.monotonic() - hit[0] < 60:
            return hit[1]
        paths = [p for p in _run(["mdfind", f"kMDItemCFBundleIdentifier == '{bid}'"]).splitlines()
                 if p.endswith(".app")]
        res = None
        if paths:
            path = sorted(paths, key=lambda p: (not p.startswith("/Applications"), len(p)))[0]
            name = Path(path).stem
            try:
                with open(Path(path) / "Contents" / "Info.plist", "rb") as f:
                    info = plistlib.load(f)
                name = info.get("CFBundleDisplayName") or info.get("CFBundleName") or name
            except (OSError, plistlib.InvalidFileException):
                pass
            res = (name, path)
        self._found[bid] = (time.monotonic(), res)
        return res

    def icon(self, path: str, override: str | None = None) -> Image.Image:
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "icon.png")
            if override and os.path.exists(override):
                _run(["sips", "-s", "format", "png", override, "--out", out], timeout=10)
            if not os.path.exists(out):
                _run(["osascript", "-l", "JavaScript", "-e", ICON_JXA, path, out], timeout=10)
            im = Image.open(out)
            im.load()
            return im

    def _running(self) -> list[tuple[str, int]]:
        out = []
        for line in _run(["osascript", "-l", "JavaScript", "-e", RUNNING_JXA]).splitlines():
            parts = line.rsplit(" ", 1)
            if len(parts) == 2 and parts[1].isdigit():
                out.append((parts[0], int(parts[1])))
        return out

    def dock(self) -> list[str]:
        raw = subprocess.run(["defaults", "export", "com.apple.dock", "-"], capture_output=True, timeout=5).stdout
        regular = [b for b, policy in self._running() if policy == 0]
        return dock_order(pinned_from_dock_plist(raw), regular)

    def status(self, bids: list[str]) -> dict:
        running = {b for b, _ in self._running()}
        out = {}
        for b in bids:
            badge = ""
            if b in running:
                asn = _run(["lsappinfo", "find", f"bundleid={b}"]).strip().split("-\"")[0]
                if asn:
                    badge = parse_badge(_run(["lsappinfo", "info", "-only", "StatusLabel", asn]))
            out[b] = {"running": b in running, "badge": badge[:4]}
        return out

    def open(self, bid: str) -> None:
        _run(["open", "-b", bid])


class AppsController:
    def __init__(self, send, push, mac=None, config: Path = CONFIG):
        self.send = send
        self.push = push
        self.mac = mac or Mac()
        self.config = config
        self.apps: list[str] = []
        self._key = None
        self._last = None
        self._last_at = 0.0
        self._task: asyncio.Task | None = None

    def board_up(self) -> None:
        self._key = None
        self._last = None

    def on_board(self, msg: dict) -> None:
        if msg.get("t") != "app_open":
            return
        i = msg.get("i")
        if isinstance(i, int) and 0 <= i < len(self.apps):
            asyncio.get_running_loop().run_in_executor(None, self.mac.open, self.apps[i])

    async def poll(self) -> None:
        entries = load_entries(self.config)
        if entries is None:
            entries = [(b, None) for b in await asyncio.to_thread(self.mac.dock)]
        found = []
        for bid, icon in entries:
            hit = await asyncio.to_thread(self.mac.find, bid)
            if hit:
                found.append((bid, *hit, icon))
            if len(found) == MAX_APPS:
                break
        self.apps = [f[0] for f in found]
        def mtime(p):  # a pasted custom icon (Finder → Get Info) changes the bundle folder
            return os.path.getmtime(p) if p and os.path.exists(p) else 0

        key = tuple((f[0], f[3], mtime(f[2]), mtime(f[3])) for f in found)
        if key != self._key:
            self._key = key
            if self._task and not self._task.done():
                self._task.cancel()
            self._task = asyncio.get_running_loop().create_task(self._push_grid(found, key))
        st = await asyncio.to_thread(self.mac.status, self.apps)
        g = grid(len(self.apps))
        msg = {"t": "apps", "n": len(self.apps), "items": [st[b] for b in self.apps],
               "icon": g["icon"], "cell": g["cell"], "height": g["height"], "pages": g["pages"], "geo": g["cells"]}
        now = time.monotonic()
        if msg != self._last or now - self._last_at > 10:
            self.send(msg)
            self._last, self._last_at = msg, now

    async def _push_grid(self, found, key) -> None:
        try:
            icons = []
            for _, name, path, override in found:
                icons.append((name, await asyncio.to_thread(self.mac.icon, path, override)))
            data = await asyncio.to_thread(lambda: to_jpeg(render_grid(icons)))
            ok = await self.push("apps", str(abs(hash(key))), data)
            log.info("app grid (%d apps, %d bytes) → %s", len(icons), len(data), "shown" if ok else "failed")
            if not ok:
                self._key = None
        except asyncio.CancelledError:
            raise
        except Exception as e:
            log.info("app grid failed: %s", e)
            self._key = None
