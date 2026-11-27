import asyncio
import base64
import io
import zlib
from pathlib import Path

from PIL import Image, ImageDraw

from deskapprover.daily import DailySync, chunk_messages, render_square, to_jpeg

FIX = Path(__file__).parent / "fixtures" / "sample-frame.webp"
CREAM = (252, 247, 222)


def blank_card(with_caption=True):
    im = Image.new("RGB", (1672, 941), CREAM)
    d = ImageDraw.Draw(im)
    d.rectangle((300, 200, 1300, 700), fill=(200, 60, 40))  # illustration
    if with_caption:
        d.rectangle((40, 830, 700, 860), fill=(20, 20, 20))  # caption text
        d.rectangle((1120, 820, 1630, 890), fill=(20, 20, 20))  # wordmark
    return im


def test_render_real_frame_is_square_and_keeps_layout():
    out, mode = render_square(Image.open(FIX))
    assert out.size == (480, 480) and mode == "template"
    px = out.load()
    assert px[240, 150] != px[5, 5]  # illustration in the upper part
    assert px[5, 470] == px[5, 5]  # cream margins


def test_render_template_places_wordmark_bottom_right():
    out, mode = render_square(blank_card())
    assert mode == "template"
    px = out.load()
    assert sum(px[400, 430]) < 200  # dark wordmark near bottom-right


def test_render_falls_back_when_no_caption_strip():
    out, mode = render_square(blank_card(with_caption=False))
    assert mode == "fit" and out.size == (480, 480)


def test_render_accepts_odd_sizes():
    out, _ = render_square(Image.open(FIX).resize((640, 360)))
    assert out.size == (480, 480)


def test_jpeg_is_baseline_and_small():
    data = to_jpeg(render_square(Image.open(FIX))[0])
    assert data[:2] == b"\xff\xd8" and len(data) < 90_000
    assert b"\xff\xc2" not in data  # not progressive (ROM decoder needs baseline)


def test_chunk_messages_roundtrip():
    data = bytes(range(256)) * 40
    msgs = chunk_messages(data, "2026-11-27", chunk=1000)
    assert msgs[0] == {"t": "img_begin", "slot": "daily", "date": "2026-11-27", "size": len(data),
                       "crc": zlib.crc32(data), "chunks": len(msgs) - 2}
    assert msgs[-1] == {"t": "img_end"}
    body = b"".join(base64.b64decode(m["data"]) for m in msgs[1:-1])
    assert body == data
    assert all(len(m["data"]) <= 1400 for m in msgs[1:-1])


class FakeBoard:
    def __init__(self, sync, have="", drop_first_ack=False):
        self.sync, self.have, self.got = sync, have, []
        self.drop = drop_first_ack

    def send(self, msg):
        self.got.append(msg)
        t = msg["t"]
        loop = asyncio.get_running_loop()
        if t == "daily_query":
            loop.call_soon(self.sync.on_board, {"t": "daily_have", "date": self.have})
        elif t == "img":
            if self.drop:
                self.drop = False
                return
            loop.call_soon(self.sync.on_board, {"t": "img_ack", "seq": msg["seq"]})
        elif t == "img_end":
            loop.call_soon(self.sync.on_board, {"t": "img_done", "ok": True})


def make_sync(date="2026-11-27"):
    async def fetch():
        return date, Image.open(FIX)
    return DailySync(send=lambda m: None, fetch=fetch, ack_timeout=0.2)


async def test_sync_sends_when_board_has_older_picture():
    s = make_sync()
    b = FakeBoard(s, have="2026-11-26")
    s.send = b.send
    assert await s.sync_once() == "sent"
    assert [m["t"] for m in b.got][0:2] == ["daily_query", "img_begin"]
    assert b.got[-1]["t"] == "img_end"


async def test_sync_skips_when_board_is_current():
    s = make_sync()
    b = FakeBoard(s, have="2026-11-27")
    s.send = b.send
    assert await s.sync_once() == "current"
    assert all(m["t"] != "img_begin" for m in b.got)


async def test_sync_retries_lost_ack():
    s = make_sync()
    b = FakeBoard(s, have="", drop_first_ack=True)
    s.send = b.send
    assert await s.sync_once() == "sent"
    seqs = [m["seq"] for m in b.got if m["t"] == "img"]
    assert seqs[0] == seqs[1] == 0  # chunk 0 re-sent


async def test_sync_fetch_failure_is_quiet():
    async def boom():
        raise OSError("offline")
    s = DailySync(send=lambda m: None, fetch=boom)
    assert await s.sync_once() == "error"


async def test_shared_transfer_serialises_slots():
    from deskapprover.transfer import Transfer
    order = []
    t = None

    def send(m):
        order.append((m["t"], m.get("slot")))
        loop = asyncio.get_running_loop()
        if m["t"] == "img":
            loop.call_soon(t.on_board, {"t": "img_ack", "seq": m["seq"]})
        elif m["t"] == "img_end":
            loop.call_soon(t.on_board, {"t": "img_done", "ok": True})

    t = Transfer(send, ack_timeout=0.2)
    a = asyncio.create_task(t.push("daily", "d1", b"x" * 2500))
    b = asyncio.create_task(t.push("np", "trk", b"y" * 2500))
    assert await a and await b
    begins = [i for i, (k, _) in enumerate(order) if k == "img_begin"]
    ends = [i for i, (k, _) in enumerate(order) if k == "img_end"]
    assert ends[0] < begins[1]  # second transfer starts only after the first finished
    assert [order[i][1] for i in begins] == ["daily", "np"]
