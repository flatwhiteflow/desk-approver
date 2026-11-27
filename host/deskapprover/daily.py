"""Daily "Two of a Kind" picture: re-lay the 16:9 card for the 480x480 screen and ship it to the board.

Layout (approved prototype): illustration across the top, the original caption under it,
the original wordmark anchored bottom-right, all on the card's own cream. If a frame doesn't
match the template, fall back to the whole picture fitted onto cream — never cropped.
"""
import asyncio
import os
import io
import json
import logging
import urllib.request

import numpy as np
from PIL import Image

from .transfer import Transfer, chunk_messages  # noqa: F401  (re-exported for tests)

log = logging.getLogger("deskd.daily")
# A daily-frame style manifest: {"photos": [{"url": ..., "date": "YYYY-MM-DD"}]}. Off unless configured.
MANIFEST = os.environ.get("DESK_DAILY_MANIFEST", "")
SRC = (1672, 941)
PANEL = (30, 24, 1642, 792)
CAPTION = (30, 798, 1000, 925)
MARK = (1050, 798, 1655, 925)
W, M = 480, 14


def _cream(a: np.ndarray) -> np.ndarray:
    return np.median(a[920:935, 600:1000].reshape(-1, 3), axis=0)


def _trim(img: Image.Image, cream: np.ndarray, pad: int = 2):
    a = np.abs(np.asarray(img).astype(int) - cream).sum(axis=2) > 90
    ys, xs = np.where(a)
    if len(xs) < 30:
        return None
    return img.crop((max(xs.min() - pad, 0), max(ys.min() - pad, 0), xs.max() + pad + 1, ys.max() + pad + 1))


def render_square(src: Image.Image) -> tuple[Image.Image, str]:
    im = src.convert("RGB").resize(SRC, Image.LANCZOS)
    cream = _cream(np.asarray(im))
    bg = tuple(int(c) for c in cream)
    out = Image.new("RGB", (W, W), bg)
    cap = _trim(im.crop(CAPTION), cream)
    mark = _trim(im.crop(MARK), cream)
    if cap is None or mark is None:
        ph = round(SRC[1] * W / SRC[0])
        out.paste(im.resize((W, ph), Image.LANCZOS), (0, (W - ph) // 2))
        return out, "fit"
    panel = im.crop(PANEL)
    pw = W - 2 * M
    ph = round(panel.height * pw / panel.width)
    py = 40
    out.paste(panel.resize((pw, ph), Image.LANCZOS), (M, py))
    cs = min((W - 2 * M - 8) / cap.width, 0.56)
    out.paste(cap.resize((round(cap.width * cs), round(cap.height * cs)), Image.LANCZOS), (M + 6, py + ph + 30))
    ms = min(0.52, (W - 2 * M - 12) / mark.width)
    markr = mark.resize((round(mark.width * ms), round(mark.height * ms)), Image.LANCZOS)
    out.paste(markr, (W - M - 6 - markr.width, W - 34 - markr.height))
    return out, "template"


def to_jpeg(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=88, progressive=False, optimize=True, subsampling="4:2:0")
    return buf.getvalue()


class WebSource:
    """Fetches the manifest; downloads the picture only when the date changes."""

    def __init__(self, manifest: str = MANIFEST):
        self.manifest = manifest
        self._date, self._img = None, None

    def _get(self, url: str) -> bytes:
        req = urllib.request.Request(url, headers={"User-Agent": "desk-approver"})
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.read()

    async def __call__(self):
        m = json.loads(await asyncio.to_thread(self._get, self.manifest))
        photo = m["photos"][0]
        date = photo.get("date") or m.get("updated")
        if date != self._date:
            raw = await asyncio.to_thread(self._get, photo["url"])
            self._img = Image.open(io.BytesIO(raw))
            self._img.load()
            self._date = date
        return self._date, self._img


class DailySync:
    def __init__(self, send, fetch=None, ack_timeout: float = 2.0, retries: int = 3, transfer: Transfer | None = None):
        self.send = send
        self.fetch = fetch or WebSource()
        self.transfer = transfer or Transfer(lambda m: self.send(m), ack_timeout, retries)

    def on_board(self, msg: dict) -> None:
        self.transfer.on_board(msg)

    async def sync_once(self) -> str:
        try:
            date, img = await self.fetch()
        except Exception as e:  # offline, site down, bad image: try again next hour
            log.info("daily fetch failed: %s", e)
            return "error"
        async with self.transfer.lock:
            have = await self.transfer.ask({"t": "daily_query"}, "daily_have")
            if have is not None and have.get("date") == date:
                return "current"
            square, mode = await asyncio.to_thread(render_square, img)
            data = await asyncio.to_thread(to_jpeg, square)
            ok = await self.transfer._push_locked("daily", date, data)
        log.info("daily %s (%s, %d bytes) → %s", date, mode, len(data), "stored" if ok else "failed")
        return "sent" if ok else "error"
