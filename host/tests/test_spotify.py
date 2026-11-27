import asyncio

from PIL import Image

from deskapprover.spotify import COMMANDS, SpotifyController, parse_status, render_np

TAB = "\t"


def status(state="playing", tid="spotify:track:1", name="Midnight City", artist="M83", album="Hurry Up",
           dur="243000", pos="99,5", vol="62", art="https://i.scdn.co/image/abc"):
    return TAB.join([state, tid, name, artist, album, dur, pos, vol, art])


def test_parse_status_handles_comma_decimals():
    s = parse_status(status())
    assert s == {"state": "playing", "id": "spotify:track:1", "title": "Midnight City", "artist": "M83",
                 "album": "Hurry Up", "dur": 243, "pos": 99, "vol": 62, "art": "https://i.scdn.co/image/abc"}


def test_parse_status_off_and_stopped():
    assert parse_status("off")["state"] == "none"
    assert parse_status("stopped")["state"] == "none"
    assert parse_status("")["state"] == "none"


def test_commands_are_fixed_scripts():
    assert "playpause" in COMMANDS["toggle"]
    assert "next track" in COMMANDS["next"]
    assert "previous track" in COMMANDS["prev"]


def test_render_both_styles():
    cover = Image.new("RGB", (640, 640), (200, 80, 120))
    for style in (0, 1):
        out = render_np(cover, style)
        assert out.size == (480, 480)
    blur = render_np(cover, 0).load()
    assert sum(blur[5, 5]) < sum((200, 80, 120))  # darkened background


class Harness:
    def __init__(self, statuses):
        self.sent, self.ran, self.pushed = [], [], []
        self.statuses = list(statuses)

    def run(self, script):
        self.ran.append(script)
        return self.statuses[0] if len(self.statuses) == 1 else self.statuses.pop(0)

    async def push(self, slot, key, data):
        self.pushed.append((slot, key))
        return True

    async def art(self, url):
        return Image.new("RGB", (64, 64), (10, 200, 30))


def make(h, style=0):
    c = SpotifyController(h.sent.append, push=h.push, run=h.run, fetch_art=h.art)
    c.style = style
    return c


async def test_poll_sends_np_and_pushes_art_once_per_track():
    h = Harness([status()])
    c = make(h)
    await c.poll()
    await c.poll()
    await asyncio.sleep(0.05)
    nps = [m for m in h.sent if m["t"] == "np"]
    assert nps[0]["title"] == "Midnight City" and nps[0]["state"] == "playing"
    assert h.pushed == [("np", "spotify:track:1#0")]


async def test_track_change_pushes_new_art():
    h = Harness([status(), status(tid="spotify:track:2", name="Wait")])
    c = make(h)
    await c.poll()
    await asyncio.sleep(0.05)
    await c.poll()
    await asyncio.sleep(0.05)
    assert [k for _, k in h.pushed] == ["spotify:track:1#0", "spotify:track:2#0"]


async def test_style_change_repushes_art():
    h = Harness([status()])
    c = make(h)
    await c.poll()
    await asyncio.sleep(0.05)
    c.on_board({"t": "np_style", "style": 1})
    await asyncio.sleep(0.05)
    assert h.pushed[-1] == ("np", "spotify:track:1#1")


async def test_command_runs_script_and_refreshes():
    h = Harness([status()])
    c = make(h)
    c.on_board({"t": "np_cmd", "cmd": "next"})
    await asyncio.sleep(0.05)
    assert any("next track" in s for s in h.ran)


async def test_seek_and_volume_are_clamped_numbers():
    h = Harness([status()])
    c = make(h)
    c.on_board({"t": "np_cmd", "cmd": "vol", "value": 250})
    c.on_board({"t": "np_cmd", "cmd": "seek", "value": "1; do shell script \"x\""})
    await asyncio.sleep(0.05)
    assert any("set sound volume to 100" in s for s in h.ran)
    assert not any("do shell script" in s for s in h.ran)


async def test_spotify_off_sends_none():
    h = Harness(["off"])
    c = make(h)
    await c.poll()
    assert [m for m in h.sent if m["t"] == "np"][-1]["state"] == "none"
    assert h.pushed == []
