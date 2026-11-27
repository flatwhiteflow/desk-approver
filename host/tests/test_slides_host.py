import io
import json
import struct

from hooks.slides_host import read_message, write_message


def test_native_framing_roundtrip():
    buf = io.BytesIO()
    write_message(buf, {"cmd": "next", "é": 1})
    raw = buf.getvalue()
    assert struct.unpack("=I", raw[:4])[0] == len(raw) - 4
    buf.seek(0)
    assert read_message(buf) == {"cmd": "next", "é": 1}


def test_read_message_eof_returns_none():
    assert read_message(io.BytesIO(b"")) is None
    assert read_message(io.BytesIO(b"\x05\x00")) is None


def test_oversized_message_rejected():
    raw = struct.pack("=I", 2_000_000) + b"{}"
    assert read_message(io.BytesIO(raw)) is None
