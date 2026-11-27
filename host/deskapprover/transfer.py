"""One channel for sending pictures to the board in acknowledged chunks.

Shared by the daily picture and the music artwork; the lock makes sure only one
transfer is on the serial line at a time (the board receives one at a time).
"""
import asyncio
import base64
import logging
import zlib

log = logging.getLogger("deskd.transfer")


def chunk_messages(data: bytes, key: str, chunk: int = 2800, slot: str = "daily") -> list[dict]:
    parts = [data[i:i + chunk] for i in range(0, len(data), chunk)]
    msgs = [{"t": "img_begin", "slot": slot, "date": key, "size": len(data), "crc": zlib.crc32(data),
             "chunks": len(parts)}]
    msgs += [{"t": "img", "seq": i, "data": base64.b64encode(p).decode()} for i, p in enumerate(parts)]
    msgs.append({"t": "img_end"})
    return msgs


class Transfer:
    def __init__(self, send, ack_timeout: float = 2.0, retries: int = 3):
        self.send = send
        self.ack_timeout = ack_timeout
        self.retries = retries
        self.lock = asyncio.Lock()
        self._inbox: asyncio.Queue | None = None

    def on_board(self, msg: dict) -> None:
        if self._inbox is not None:
            self._inbox.put_nowait(msg)

    async def _wait(self, t: str, timeout: float, pred=lambda m: True):
        loop = asyncio.get_running_loop()
        end = loop.time() + timeout
        while True:
            left = end - loop.time()
            if left <= 0:
                return None
            try:
                m = await asyncio.wait_for(self._inbox.get(), left)
            except asyncio.TimeoutError:
                return None
            if m.get("t") == t and pred(m):
                return m

    async def ask(self, msg: dict, reply: str, timeout: float = 3.0):
        """Send msg and wait for a reply of type `reply` (caller holds the lock)."""
        self._inbox = asyncio.Queue()
        try:
            self.send(msg)
            return await self._wait(reply, timeout)
        finally:
            self._inbox = None

    async def _push_locked(self, slot: str, key: str, data: bytes) -> bool:
        self._inbox = asyncio.Queue()
        try:
            msgs = chunk_messages(data, key, slot=slot)
            self.send(msgs[0])
            for m in msgs[1:-1]:
                for _ in range(self.retries + 1):
                    self.send(m)
                    if await self._wait("img_ack", self.ack_timeout, lambda a, s=m["seq"]: a.get("seq") == s):
                        break
                else:
                    log.warning("%s: no ack for chunk %s", slot, m["seq"])
                    return False
            self.send(msgs[-1])
            done = await self._wait("img_done", 10.0)
            if done:
                log.info("%s: %d bytes in %d chunks, board receive %sms, decode %sms", slot, len(data),
                         len(msgs) - 2, done.get("rx_ms"), done.get("decode_ms"))
            return bool(done and done.get("ok"))
        finally:
            self._inbox = None

    async def push(self, slot: str, key: str, data: bytes) -> bool:
        async with self.lock:
            return await self._push_locked(slot, key, data)
