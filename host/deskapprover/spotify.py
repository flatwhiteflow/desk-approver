"""Spotify (Mac app) → music face: polls the app over AppleScript, sends now-playing info,
renders the artwork background on the Mac, and runs play/pause/skip/seek/volume from the screen.

Only fixed AppleScript is run; numbers from the board are parsed and clamped, never spliced as text.
"""
import asyncio
import io
import logging
import subprocess
import time
import urllib.request

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

log = logging.getLogger("deskd.spotify")
APP = 'application id "com.spotify.client"'

STATUS = f'''
if {APP} is running then
  tell {APP}
    set s to player state as string
    if s is "stopped" then return "stopped"
    set t to current track
    return s & tab & (id of t) & tab & (name of t) & tab & (artist of t) & tab & (album of t) & tab & ((duration of t) as string) & tab & ((player position) as string) & tab & ((sound volume) as string) & tab & (artwork url of t)
  end tell
else
  return "off"
end if
'''


def _tell(body: str) -> str:
    return f"if {APP} is running then\n  tell {APP} to {body}\nend if"


COMMANDS = {
    "toggle": _tell("playpause"),
    "next": _tell("next track"),
    "prev": _tell("previous track"),
}


def osascript(script: str) -> str:
    try:
        r = subprocess.run(["/usr/bin/osascript", "-e", script], capture_output=True, text=True, timeout=4)
        return r.stdout.strip()
    except (subprocess.TimeoutExpired, OSError):
        return ""


def _num(s: str) -> float:
    try:
        return float(str(s).replace(",", "."))
    except ValueError:
        return 0.0


def parse_status(raw: str) -> dict:
    parts = raw.split("\t")
    if len(parts) < 9 or parts[0] not in ("playing", "paused"):
        return {"state": "none"}
    state, tid, title, artist, album, dur, pos, vol, art = parts[:9]
    return {"state": state, "id": tid, "title": title, "artist": artist, "album": album,
            "dur": int(_num(dur) / 1000), "pos": int(_num(pos)), "vol": int(_num(vol)), "art": art}


# ---------- artwork backgrounds (rendered on the Mac; the board draws text and controls on top) ----------
W = 480


def _rounded(img: Image.Image, radius: int) -> Image.Image:
    mask = Image.new("L", img.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, img.width - 1, img.height - 1), radius, fill=255)
    out = img.convert("RGBA")
    out.putalpha(mask)
    return out


def render_np(cover: Image.Image, style: int) -> Image.Image:
    cover = cover.convert("RGB")
    full = cover.resize((W, W), Image.LANCZOS)
    if style == 0:  # blurred, darkened cover with the sharp cover top-left
        bg = ImageEnhance.Brightness(full.filter(ImageFilter.GaussianBlur(36))).enhance(0.5)
        art = _rounded(cover.resize((176, 176), Image.LANCZOS), 16)
        shadow = Image.new("RGBA", (196, 196), (0, 0, 0, 0))
        ImageDraw.Draw(shadow).rounded_rectangle((10, 14, 186, 190), 18, fill=(0, 0, 0, 110))
        bg = bg.convert("RGBA")
        bg.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(8)), (18, 24))
        bg.alpha_composite(art, (28, 34))
        return bg.convert("RGB")
    # style 1: glass — sharp cover full-bleed, frosted panel at the bottom with a small thumb
    bg = full.convert("RGBA")
    box = (16, 268, 464, 464)
    region = full.crop(box).filter(ImageFilter.GaussianBlur(22))
    region = Image.blend(region, Image.new("RGB", region.size, (255, 255, 255)), 0.16).convert("RGBA")
    region = ImageEnhance.Brightness(region).enhance(0.86)
    mask = Image.new("L", region.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, region.width - 1, region.height - 1), 28, fill=255)
    bg.paste(region, box[:2], mask)
    edge = Image.new("RGBA", region.size, (0, 0, 0, 0))
    ImageDraw.Draw(edge).rounded_rectangle((0, 0, region.width - 1, region.height - 1), 28,
                                           outline=(255, 255, 255, 90), width=1)
    bg.alpha_composite(edge, box[:2])
    bg.alpha_composite(_rounded(cover.resize((60, 60), Image.LANCZOS), 10), (32, 284))
    return bg.convert("RGB")


def to_jpeg(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=85, progressive=False, optimize=True, subsampling="4:2:0")
    return buf.getvalue()


def fetch_art_url(url: str) -> Image.Image:
    req = urllib.request.Request(url, headers={"User-Agent": "desk-approver"})
    with urllib.request.urlopen(req, timeout=15) as r:
        im = Image.open(io.BytesIO(r.read()))
        im.load()
        return im


class SpotifyController:
    def __init__(self, send, push, run=osascript, fetch_art=None):
        self.send = send
        self.push = push  # async (slot, key, jpeg) -> bool
        self.run = run
        self.fetch_art = fetch_art or (lambda url: asyncio.to_thread(fetch_art_url, url))
        self.style = 0
        self.cur: dict = {"state": "none"}
        self._last_sent: dict | None = None
        self._last_sent_at = 0.0
        self._art_key: str | None = None
        self._art_task: asyncio.Task | None = None

    # ----- board → Mac -----
    def on_board(self, msg: dict) -> None:
        t = msg.get("t")
        if t == "np_style":
            self.style = 1 if msg.get("style") == 1 else 0
            log.info("style %s requested by the screen", self.style)
            self._art_key = None
            self._maybe_push_art()
        elif t == "np_cmd":
            script = self._command(msg)
            if script:
                asyncio.get_running_loop().create_task(self._do(script))

    def _command(self, msg: dict) -> str | None:
        cmd = msg.get("cmd")
        if cmd in COMMANDS:
            return COMMANDS[cmd]
        try:
            v = int(float(msg.get("value")))
        except (TypeError, ValueError):
            return None
        if cmd == "vol":
            return _tell(f"set sound volume to {max(0, min(100, v))}")
        if cmd == "seek":
            return _tell(f"set player position to {max(0, min(24 * 3600, v))}")
        return None

    async def _do(self, script: str) -> None:
        await asyncio.to_thread(self.run, script)
        await self.poll(force=True)
        for _ in range(12):  # Spotify updates the current track a beat after "next": re-check quickly
            await asyncio.sleep(0.25)
            await self.poll()

    # ----- Mac → board -----
    def board_up(self) -> None:
        self._last_sent = None
        self._art_key = None

    async def poll(self, force: bool = False) -> None:
        raw = await asyncio.to_thread(self.run, STATUS)
        self.cur = parse_status(raw)
        msg = {"t": "np", **{k: self.cur.get(k, "") for k in ("state", "title", "artist", "album")},
               "pos": self.cur.get("pos", 0), "dur": self.cur.get("dur", 0), "vol": self.cur.get("vol", 0)}
        key = {k: v for k, v in msg.items() if k != "pos"}
        prev = {k: v for k, v in (self._last_sent or {}).items() if k != "pos"}
        now = time.monotonic()
        if force or key != prev or now - self._last_sent_at > 5:
            self.send(msg)
            self._last_sent, self._last_sent_at = msg, now
        self._maybe_push_art()

    def _maybe_push_art(self) -> None:
        if self.cur.get("state") == "none" or not self.cur.get("art"):
            return
        key = f"{self.cur['id']}#{self.style}"
        if key == self._art_key:
            return
        self._art_key = key
        if self._art_task and not self._art_task.done():
            self._art_task.cancel()
        self._art_task = asyncio.get_running_loop().create_task(
            self._push_art(self.cur["art"], key, self.style, time.monotonic()))

    async def _push_art(self, url: str, key: str, style: int, t0: float = 0.0) -> None:
        try:
            cover = await self.fetch_art(url)
            data = await asyncio.to_thread(lambda: to_jpeg(render_np(cover, style)))
            ok = await self.push("np", key, data)
            log.info("artwork %s → %s (%d bytes, %.1fs after the track changed)", key,
                     "shown" if ok else "failed", len(data), time.monotonic() - t0)
            if not ok:
                self._art_key = None
        except asyncio.CancelledError:
            raise
        except Exception as e:
            log.info("artwork failed: %s", e)
            self._art_key = None
