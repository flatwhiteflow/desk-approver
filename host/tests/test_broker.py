import asyncio

import pytest

from deskapprover.broker import Broker


def make(window=5.0):
    sent = []
    b = Broker(sent.append, window=window)
    b.board_connected()
    return b, sent


def req(name="Bash"):
    return {"t": "req", "tool": "claude", "session": "s1", "project": "p",
            "name": name, "summary": "ls", "detail": "ls -la"}


def reqs(sent):
    return [m for m in sent if m["t"] == "req"]


async def test_decision_routed_by_id():
    b, sent = make()
    t1 = asyncio.create_task(b.request(req("A")))
    t2 = asyncio.create_task(b.request(req("B")))
    await asyncio.sleep(0)
    r = reqs(sent)
    assert [m["name"] for m in r] == ["A", "B"]
    b.on_board({"t": "decision", "id": r[1]["id"], "allow": False})
    b.on_board({"t": "decision", "id": r[0]["id"], "allow": True})
    assert await t1 == "allow"
    assert await t2 == "deny"


async def test_timeout_sends_cancel():
    b, sent = make(window=0.05)
    assert await b.request(req()) == "timeout"
    rid = reqs(sent)[0]["id"]
    assert {"t": "cancel", "id": rid} in sent


async def test_client_cancel_sends_cancel():
    b, sent = make()
    t = asyncio.create_task(b.request(req()))
    await asyncio.sleep(0)
    t.cancel()
    with pytest.raises(asyncio.CancelledError):
        await t
    rid = reqs(sent)[0]["id"]
    assert {"t": "cancel", "id": rid} in sent


async def test_board_disconnect_times_out_pending():
    b, sent = make()
    t = asyncio.create_task(b.request(req()))
    await asyncio.sleep(0)
    b.board_disconnected()
    assert await asyncio.wait_for(t, 0.5) == "timeout"


async def test_request_while_disconnected_times_out_immediately():
    sent = []
    b = Broker(sent.append, window=5.0)
    assert await asyncio.wait_for(b.request(req()), 0.5) == "timeout"
    assert reqs(sent) == []


async def test_reconnect_resends_pending():
    b, sent = make()
    t = asyncio.create_task(b.request(req()))
    await asyncio.sleep(0)
    sent.clear()
    b.board_connected()
    assert len(reqs(sent)) == 1
    b.on_board({"t": "decision", "id": reqs(sent)[0]["id"], "allow": True})
    assert await t == "allow"


async def test_detail_truncated_and_stale_decision_ignored():
    b, sent = make()
    r = req()
    r["detail"] = "y" * 5000
    t = asyncio.create_task(b.request(r))
    await asyncio.sleep(0)
    assert len(reqs(sent)[0]["detail"]) == 1500
    b.on_board({"t": "decision", "id": "nope", "allow": True})
    b.on_board({"t": "decision", "id": reqs(sent)[0]["id"], "allow": True})
    assert await t == "allow"
