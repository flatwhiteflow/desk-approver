#!/usr/bin/env python3
"""Chrome native-messaging host for the Slides presenter extension. Stdlib only.

Chrome starts this process when the extension connects, and talks to it over stdin/stdout
(4-byte length + JSON). It relays slide state to deskd over the local Unix socket and passes
deskd's next/prev commands back to the extension. No network sockets are involved.
"""
import json
import os
import socket
import struct
import sys
import threading
import time

SOCK = os.environ.get("DESK_SOCK", os.path.expanduser("~/.desk-approver.sock"))
MAX = 1024 * 1024


def read_message(stream):
    head = stream.read(4)
    if len(head) < 4:
        return None
    (n,) = struct.unpack("=I", head)
    if n > MAX:
        return None
    body = stream.read(n)
    if len(body) < n:
        return None
    try:
        return json.loads(body.decode("utf-8"))
    except ValueError:
        return None


def write_message(stream, msg) -> None:
    data = json.dumps(msg, ensure_ascii=False).encode("utf-8")
    stream.write(struct.pack("=I", len(data)) + data)
    stream.flush()


class Bridge:
    def __init__(self):
        self.lock = threading.Lock()
        self.sock: socket.socket | None = None
        self.latest: dict | None = None
        self.out_lock = threading.Lock()

    def to_deskd(self, msg: dict) -> None:
        self.latest = msg
        with self.lock:
            if self.sock:
                try:
                    self.sock.sendall((json.dumps(msg, ensure_ascii=False) + "\n").encode())
                except OSError:
                    self.sock = None

    def deskd_loop(self) -> None:
        while True:
            try:
                s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                s.connect(SOCK)
                s.sendall(b'{"t":"slides_hello"}\n')
                with self.lock:
                    self.sock = s
                if self.latest:
                    self.to_deskd(self.latest)
                f = s.makefile("rb")
                for line in f:
                    try:
                        msg = json.loads(line)
                    except ValueError:
                        continue
                    if msg.get("cmd") in ("next", "prev"):
                        with self.out_lock:
                            write_message(sys.stdout.buffer, {"cmd": msg["cmd"]})
            except OSError as e:
                log(f"deskd not reachable: {e}")
            with self.lock:
                self.sock = None
            time.sleep(2)  # deskd not running yet, or restarted


LOG = os.path.expanduser("~/Library/Logs/desk-slides-host.log")


def log(msg: str) -> None:
    try:
        with open(LOG, "a") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")
    except OSError:
        pass


def main() -> None:
    log(f"started by browser (args: {sys.argv[1:]})")
    b = Bridge()
    threading.Thread(target=b.deskd_loop, daemon=True).start()
    while True:
        msg = read_message(sys.stdin.buffer)
        if msg is None:
            log("browser closed the connection")
            return  # Chrome closed the port
        if msg.get("t") == "slides":
            b.to_deskd(msg)


if __name__ == "__main__":
    main()
