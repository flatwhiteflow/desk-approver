"""Routes permission requests to the board and decisions back to the requester."""
import asyncio
import itertools
from typing import Callable

from .protocol import truncate

_REQ_FIELDS = ("tool", "session", "project", "name", "summary", "detail")


class Broker:
    def __init__(self, send_to_board: Callable[[dict], None], window: float = 50.0):
        self._send = send_to_board
        self.window = window
        self.connected = False
        self._pending: dict[str, tuple[dict, asyncio.Future]] = {}
        self._ids = itertools.count(1)

    @property
    def pending(self) -> list[dict]:
        return [m for m, _ in self._pending.values()]

    async def request(self, req: dict) -> str:
        if not self.connected:
            return "timeout"
        rid = f"r{next(self._ids)}"
        msg = {"t": "req", "id": rid}
        for k in _REQ_FIELDS:
            msg[k] = str(req.get(k, ""))
        msg["detail"] = truncate(msg["detail"])
        msg["summary"] = truncate(msg["summary"], 200)
        fut = asyncio.get_running_loop().create_future()
        self._pending[rid] = (msg, fut)
        self._send(msg)
        try:
            return await asyncio.wait_for(asyncio.shield(fut), self.window)
        except asyncio.TimeoutError:
            return "timeout"
        finally:
            self._pending.pop(rid, None)
            if not (fut.done() and fut.result() in ("allow", "deny")):
                if self.connected:
                    self._send({"t": "cancel", "id": rid})
            if not fut.done():
                fut.cancel()

    def on_board(self, msg: dict) -> None:
        if msg.get("t") != "decision":
            return
        entry = self._pending.get(str(msg.get("id")))
        if entry and not entry[1].done():
            entry[1].set_result("allow" if msg.get("allow") is True else "deny")

    def board_connected(self) -> None:
        self.connected = True
        for msg, _ in self._pending.values():
            self._send(msg)

    def board_disconnected(self) -> None:
        self.connected = False
        for _, fut in self._pending.values():
            if not fut.done():
                fut.set_result("timeout")
