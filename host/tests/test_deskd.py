import asyncio
import json
import os

import pytest

from deskapprover.deskd import Hub, serve


@pytest.fixture
async def hub():
    sent = []
    h = Hub(sent.append, window=5)
    h.board_up()
    path = f"/tmp/da-test-{os.getpid()}.sock"
    server = await serve(h, path)
    h.sent, h.path = sent, path
    yield h
    server.close()
    if os.path.exists(path):
        os.unlink(path)


async def send(path, msg):
    r, w = await asyncio.open_unix_connection(path)
    w.write((json.dumps(msg) + "\n").encode())
    await w.drain()
    return r, w


def req():
    return {"t": "req", "tool": "claude", "session": "s1", "project": "p", "name": "Bash",
            "summary": "ls", "detail": "ls"}


async def test_socket_is_private(hub):
    assert oct(os.stat(hub.path).st_mode & 0o777) == "0o600"


async def test_request_allowed_via_socket(hub):
    r, w = await send(hub.path, req())
    await asyncio.sleep(0.05)
    rid = [m for m in hub.sent if m["t"] == "req"][0]["id"]
    hub.broker.on_board({"t": "decision", "id": rid, "allow": True})
    assert json.loads(await r.readline()) == {"decision": "allow"}


async def test_requester_disconnect_sends_cancel(hub):
    r, w = await send(hub.path, req())
    await asyncio.sleep(0.05)
    rid = [m for m in hub.sent if m["t"] == "req"][0]["id"]
    w.close()
    await asyncio.sleep(0.1)
    assert {"t": "cancel", "id": rid} in hub.sent
    assert hub.broker.pending == []


async def test_event_pushes_sessions(hub):
    _, w = await send(hub.path, {"t": "event", "tool": "claude", "session": "s9", "project": "x",
                                 "kind": "start", "activity": ""})
    w.close()
    await asyncio.sleep(0.05)
    lists = [m for m in hub.sent if m["t"] == "sessions"]
    assert lists and lists[-1]["list"][0]["id"] == "s9"


async def test_open_sends_detail_and_updates_live(hub):
    _, w = await send(hub.path, {"t": "event", "tool": "claude", "session": "s5", "project": "x",
                                 "kind": "prompt", "activity": "", "prompt": "fix it"})
    w.close()
    await asyncio.sleep(0.05)
    hub.on_board({"t": "open", "id": "s5"})
    d = [m for m in hub.sent if m["t"] == "detail"][-1]
    assert d["id"] == "s5" and d["prompt"] == "fix it"
    _, w = await send(hub.path, {"t": "event", "tool": "claude", "session": "s5", "project": "x",
                                 "kind": "tool", "activity": "Bash: ls"})
    w.close()
    await asyncio.sleep(0.05)
    assert [m for m in hub.sent if m["t"] == "detail"][-1]["steps"][-1]["text"] == "Bash · ls"
    hub.on_board({"t": "close"})
    n = len([m for m in hub.sent if m["t"] == "detail"])
    _, w = await send(hub.path, {"t": "event", "tool": "claude", "session": "s5", "project": "x",
                                 "kind": "tool", "activity": "Bash: pwd"})
    w.close()
    await asyncio.sleep(0.05)
    assert len([m for m in hub.sent if m["t"] == "detail"]) == n


async def test_board_down_clears_open(hub):
    hub.on_board({"t": "open", "id": "s5"})
    hub.board_down()
    assert hub.open_id is None


def test_board_up_sends_local_time():
    import time as _t
    sent = []
    h = Hub(sent.append)
    h.board_up()
    tm = [m for m in sent if m["t"] == "time"]
    assert tm, "time message sent on board up"
    expected = int(_t.time()) + _t.localtime().tm_gmtoff
    assert abs(tm[0]["local"] - expected) <= 2


async def test_daily_messages_routed_and_sync_on_board_up():
    sent, got = [], []

    class FakeDaily:
        def on_board(self, m):
            got.append(m)

        async def sync_once(self):
            got.append("synced")
            return "current"

    h = Hub(sent.append)
    h.daily = FakeDaily()
    h.board_up()
    await asyncio.sleep(0.01)
    h.on_board({"t": "img_ack", "seq": 3})
    assert got == ["synced", {"t": "img_ack", "seq": 3}]


def test_transfer_acks_routed_without_daily():
    got = []

    class FakeTransfer:
        def on_board(self, m):
            got.append(m)

    h = Hub(lambda m: None)
    h.transfer = FakeTransfer()
    h.on_board({"t": "img_ack", "seq": 1})
    assert got == [{"t": "img_ack", "seq": 1}]


async def test_slides_bridge_roundtrip(hub):
    r, w = await send(hub.path, {"t": "slides_hello"})
    state = {"t": "slides", "presenting": True, "deck": "Talk", "index": 2, "total": 9,
             "title": "Why", "next": "How", "notes": "Say hello.\nThen the demo."}
    w.write((json.dumps(state) + "\n").encode())
    await w.drain()
    await asyncio.sleep(0.05)
    pres = [m for m in hub.sent if m["t"] == "pres"][-1]
    assert pres == {"t": "pres", "active": True, "deck": "Talk", "idx": 2, "total": 9, "title": "Why",
                    "next": "How", "notes": "Say hello.\nThen the demo."}
    hub.on_board({"t": "pres_cmd", "cmd": "next"})
    assert json.loads(await asyncio.wait_for(r.readline(), 1)) == {"cmd": "next"}
    hub.on_board({"t": "pres_cmd", "cmd": "rm -rf"})  # anything else is dropped
    w.close()
    await asyncio.sleep(0.05)
    assert [m for m in hub.sent if m["t"] == "pres"][-1]["active"] is False


def test_pres_command_without_bridge_is_ignored():
    h = Hub(lambda m: None)
    h.on_board({"t": "pres_cmd", "cmd": "next"})  # no crash
