"""deskd: Unix-socket hub between agent hooks and the desk screen."""
import asyncio
import logging
import os
import sys
import time

from .broker import Broker
from .protocol import decode, encode, truncate
from .state import Sessions

log = logging.getLogger("deskd")
SOCK = os.environ.get("DESK_SOCK", os.path.expanduser("~/.desk-approver.sock"))
MAX_BOARD_SESSIONS = 8


class Hub:
    def __init__(self, send_to_board, window: float = 50.0):
        self.send_to_board = send_to_board
        self.sessions = Sessions()
        self.broker = Broker(send_to_board, window=window)
        self.open_id: str | None = None
        self.daily = None  # DailySync, set in main()
        self.spotify = None  # SpotifyController, set in main()
        self.transfer = None  # shared picture Transfer, set in main()
        self.apps = None  # AppsController, set in main()
        self.slides_writer = None  # Chrome Slides bridge (native-messaging host), if connected
        self.pres: dict = {"t": "pres", "active": False}

    def push_sessions(self):
        lst = [
            {"id": s["id"][:40], "tool": s["tool"], "project": truncate(s["project"], 40),
             "state": s["state"], "activity": truncate(s["activity"], 80), "age": s["age"]}
            for s in self.sessions.snapshot()[:MAX_BOARD_SESSIONS]
        ]
        if self.broker.connected:
            self.send_to_board({"t": "sessions", "list": lst})

    def push_detail(self):
        if self.open_id and self.broker.connected:
            self.send_to_board(self.sessions.detail(self.open_id))

    def on_board(self, msg: dict):
        t = msg.get("t")
        if t == "open":
            self.open_id = str(msg.get("id") or "")
            self.push_detail()
        elif t == "close":
            self.open_id = None
        elif t in ("daily_have", "img_ack", "img_done"):
            target = self.transfer or self.daily  # the shared Transfer's inbox
            if target:
                target.on_board(msg)
        elif t == "app_open":
            if self.apps:
                self.apps.on_board(msg)
        elif t == "pres_cmd":
            if msg.get("cmd") in ("next", "prev") and self.slides_writer:
                self.slides_writer.write(encode({"cmd": msg["cmd"]}))
        elif t in ("np_cmd", "np_style"):
            if self.spotify:
                self.spotify.on_board(msg)
        else:
            self.broker.on_board(msg)

    def send_time(self):
        now = time.time()
        if self.broker.connected:
            self.send_to_board({"t": "time", "local": int(now) + time.localtime(now).tm_gmtoff})

    def set_pres(self, s: dict | None) -> None:
        if s is None:
            pres = {"t": "pres", "active": False}
        else:
            pres = {"t": "pres", "active": bool(s.get("presenting")), "deck": truncate(str(s.get("deck", "")), 80),
                    "idx": int(s.get("index") or 0), "total": int(s.get("total") or 0),
                    "title": truncate(str(s.get("title", "")), 120), "next": truncate(str(s.get("next", "")), 120),
                    "notes": truncate(str(s.get("notes", "")), 1800)}
        if pres != self.pres:
            self.pres = pres
            if self.broker.connected:
                self.send_to_board(pres)

    def board_up(self):
        self.broker.board_connected()
        self.send_time()
        if self.pres.get("active"):
            self.send_to_board(self.pres)
        if self.apps:
            self.apps.board_up()
        if self.spotify:
            self.spotify.board_up()
            self.send_to_board({"t": "np_query"})  # board answers with np_style
        if self.daily:
            try:
                asyncio.get_running_loop().create_task(self.daily.sync_once())
            except RuntimeError:
                pass  # no loop (unit tests without asyncio)
        self.push_sessions()

    def board_down(self):
        self.open_id = None
        self.broker.board_disconnected()

    def status(self) -> dict:
        return {"connected": self.broker.connected, "sessions": self.sessions.snapshot(),
                "pending": self.broker.pending}

    async def handle_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        try:
            line = await asyncio.wait_for(reader.readline(), 5)
            msg = decode(line)
            if not msg:
                return
            t = msg.get("t")
            if t == "event":
                if self.sessions.update(msg):
                    self.push_sessions()
                if self.open_id == str(msg.get("session")):
                    self.push_detail()
            elif t == "status":
                writer.write(encode(self.status()))
                await writer.drain()
            elif t == "req":
                await self._handle_req(msg, reader, writer)
            elif t == "slides_hello":
                await self._handle_slides(reader, writer)
        except (asyncio.TimeoutError, ConnectionError):
            pass
        finally:
            try:
                writer.close()
            except Exception:
                pass

    async def _handle_slides(self, reader, writer):
        """Long-lived connection from the Chrome Slides bridge: state in, next/prev out."""
        self.slides_writer = writer
        log.info("slides bridge connected")
        try:
            while line := await reader.readline():
                m = decode(line)
                if m and m.get("t") == "slides":
                    self.set_pres(m)
        finally:
            if self.slides_writer is writer:
                self.slides_writer = None
                self.set_pres(None)
            log.info("slides bridge disconnected")

    async def _handle_req(self, msg, reader, writer):
        sid = str(msg.get("session") or "?")
        self.sessions.update({"t": "event", "kind": "notify", "session": sid, "tool": msg.get("tool"),
                              "project": msg.get("project"),
                              "activity": f"wants {msg.get('name', '?')}"})
        self.push_sessions()
        req_task = asyncio.create_task(self.broker.request(msg))
        eof_task = asyncio.create_task(reader.read(1))  # client gone → b""
        done, _ = await asyncio.wait({req_task, eof_task}, return_when=asyncio.FIRST_COMPLETED)
        if req_task not in done:
            req_task.cancel()
            log.info("requester left; cancelled")
            try:
                await req_task
            except asyncio.CancelledError:
                pass
            decision = None
        else:
            eof_task.cancel()
            decision = req_task.result()
            writer.write(encode({"decision": decision}))
            await writer.drain()
        if decision in ("allow", "deny") or decision is None:
            self.sessions.set_state(sid, "running")
        self.push_sessions()
        log.info("request %s/%s → %s", msg.get("tool"), msg.get("name"), decision)


async def serve(hub: Hub, path: str = SOCK):
    if os.path.exists(path):
        os.unlink(path)
    old = os.umask(0o177)
    try:
        server = await asyncio.start_unix_server(hub.handle_client, path=path)
    finally:
        os.umask(old)
    os.chmod(path, 0o600)
    log.info("listening on %s", path)
    return server


async def main():
    from .serial_link import SerialLink

    loop = asyncio.get_running_loop()
    link_box = {}
    hub = Hub(lambda m: link_box["link"].send(m))
    link = SerialLink(loop, hub.on_board, hub.board_up, hub.board_down)
    link_box["link"] = link
    from .daily import DailySync
    from .spotify import SpotifyController
    from .transfer import Transfer
    transfer = hub.transfer = Transfer(hub.send_to_board)
    from .daily import MANIFEST
    if MANIFEST:
        hub.daily = DailySync(hub.send_to_board, transfer=transfer)
    hub.spotify = SpotifyController(hub.send_to_board, push=transfer.push)
    from .apps import AppsController
    hub.apps = AppsController(hub.send_to_board, push=transfer.push)
    link.start()
    server = await serve(hub)

    async def tidy():  # drop stale sessions from the screen periodically
        while True:
            await asyncio.sleep(60)
            hub.send_time()
            hub.push_sessions()

    async def daily_loop():  # new picture each day; check hourly
        while True:
            await asyncio.sleep(3600)
            if hub.broker.connected and hub.daily:
                await hub.daily.sync_once()

    async def music_loop():  # Spotify now-playing, once a second while the board is connected
        while True:
            await asyncio.sleep(1)
            if hub.broker.connected:
                try:
                    await hub.spotify.poll()
                except Exception as e:
                    log.info("spotify poll failed: %s", e)

    asyncio.create_task(tidy())
    asyncio.create_task(daily_loop())
    async def apps_loop():  # app launcher: running dots and Dock badges, every 2 s
        while True:
            await asyncio.sleep(2)
            if hub.broker.connected:
                try:
                    await hub.apps.poll()
                except Exception as e:
                    log.info("apps poll failed: %s", e)

    asyncio.create_task(music_loop())
    asyncio.create_task(apps_loop())
    async with server:
        await server.serve_forever()


def run():
    logging.basicConfig(level=os.environ.get("DESK_LOG", "INFO"),
                        format="%(asctime)s %(name)s %(levelname)s %(message)s", stream=sys.stderr)
    asyncio.run(main())


if __name__ == "__main__":
    run()
