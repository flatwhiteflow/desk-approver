"""Newline-delimited JSON framing shared by the socket and serial links."""
import json

MAX_LINE = 4096
DETAIL_MAX = 1500


def encode(msg: dict) -> bytes:
    # json.dumps escapes \n inside strings, so the output is always one line.
    return (json.dumps(msg, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")


def decode(line: bytes) -> dict | None:
    try:
        obj = json.loads(line.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    return obj if isinstance(obj, dict) else None


def truncate(s: str, n: int = DETAIL_MAX) -> str:
    if len(s) <= n:
        return s
    return s[: n - 1] + "…"
