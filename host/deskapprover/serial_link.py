"""USB serial link to the board: reconnecting reader thread + liveness via ping/pong."""
import asyncio
import glob
import logging
import os
import threading
import time

import serial

from .protocol import MAX_LINE, decode, encode

log = logging.getLogger("deskd.serial")
PING_EVERY = 2.0
BAUD = int(os.environ.get("DESK_BAUD", "460800"))
DEAD_AFTER = 5.0


def find_port() -> str | None:
    if os.environ.get("DESK_PORT"):
        return os.environ["DESK_PORT"]
    ports = sorted(glob.glob("/dev/cu.usbserial-*") + glob.glob("/dev/cu.wchusbserial*"))
    return ports[0] if ports else None


class SerialLink:
    """Calls on_message(dict), on_up(), on_down() on the asyncio loop."""

    def __init__(self, loop: asyncio.AbstractEventLoop, on_message, on_up, on_down):
        self.loop, self.on_message, self.on_up, self.on_down = loop, on_message, on_up, on_down
        self._ser: serial.Serial | None = None
        self._wlock = threading.Lock()
        self._last_rx = 0.0
        self._alive = False
        self._stop = threading.Event()
        self.port: str | None = None

    def start(self):
        threading.Thread(target=self._run, daemon=True, name="serial-rx").start()
        threading.Thread(target=self._pinger, daemon=True, name="serial-ping").start()

    def stop(self):
        self._stop.set()

    def send(self, msg: dict) -> None:
        ser = self._ser
        if not ser:
            return
        try:
            with self._wlock:
                ser.write(encode(msg))
        except (serial.SerialException, OSError) as e:
            log.warning("write failed: %s", e)
            self._drop()

    def _set_alive(self, alive: bool):
        if alive != self._alive:
            self._alive = alive
            log.info("board %s", "up" if alive else "down")
            self.loop.call_soon_threadsafe(self.on_up if alive else self.on_down)

    def _drop(self):
        ser, self._ser = self._ser, None
        if ser:
            try:
                ser.close()
            except Exception:
                pass
        self._set_alive(False)

    def _open(self) -> bool:
        port = find_port()
        if not port:
            return False
        try:
            ser = serial.Serial()
            ser.port, ser.baudrate, ser.timeout = port, BAUD, 0.5
            ser.dtr = False  # don't hold the ESP32 in reset / bootloader
            ser.rts = False
            ser.exclusive = True
            ser.open()
        except (serial.SerialException, OSError) as e:
            log.debug("open %s failed: %s", port, e)
            return False
        self._ser, self.port = ser, port
        log.info("opened %s", port)
        return True

    def _run(self):
        buf = b""
        while not self._stop.is_set():
            if not self._ser and not self._open():
                time.sleep(2)
                continue
            try:
                # read(1) returns as soon as a byte arrives; then take whatever else is waiting.
                # (read(512) would sit out the 0.5 s timeout on every short reply.)
                chunk = self._ser.read(1)
                if chunk:
                    chunk += self._ser.read(self._ser.in_waiting)
            except (serial.SerialException, OSError, TypeError, AttributeError) as e:
                log.warning("read failed: %s", e)
                self._drop()
                buf = b""
                continue
            if not chunk:
                continue
            buf += chunk
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                msg = decode(line.strip())
                if msg is None:
                    if line.strip():
                        log.debug("board: %r", line[:200])
                    continue
                self._last_rx = time.monotonic()
                self._set_alive(True)
                if msg.get("t") not in ("pong", "hello"):
                    self.loop.call_soon_threadsafe(self.on_message, msg)
            if len(buf) > MAX_LINE:
                buf = b""

    def _pinger(self):
        while not self._stop.is_set():
            time.sleep(PING_EVERY)
            if self._ser:
                self.send({"t": "ping"})
            if self._alive and time.monotonic() - self._last_rx > DEAD_AFTER:
                self._set_alive(False)
