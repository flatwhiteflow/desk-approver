#!/usr/bin/env python3
"""deskctl: poke deskd by hand.

  deskctl.py status
  deskctl.py test-request [--name Bash] [--detail "rm -rf build"] [--project demo]
  deskctl.py test-event --kind start|tool|stop|notify|end [--session s] [--activity ...]
"""
import argparse
import json
import os
import socket
import sys

SOCK = os.environ.get("DESK_SOCK", os.path.expanduser("~/.desk-approver.sock"))


def call(msg: dict, wait: bool, timeout: float = 60) -> dict | None:
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(timeout)
    s.connect(SOCK)
    s.sendall((json.dumps(msg) + "\n").encode())
    if not wait:
        s.close()
        return None
    buf = b""
    while not buf.endswith(b"\n"):
        chunk = s.recv(65536)
        if not chunk:
            break
        buf += chunk
    s.close()
    return json.loads(buf) if buf else None


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    r = sub.add_parser("test-request")
    r.add_argument("--name", default="Bash")
    r.add_argument("--detail", default="git push --force origin main")
    r.add_argument("--project", default="demo")
    r.add_argument("--session", default="test-session")
    r.add_argument("--tool", default="claude")
    e = sub.add_parser("test-event")
    e.add_argument("--kind", required=True)
    e.add_argument("--session", default="test-session")
    e.add_argument("--project", default="demo")
    e.add_argument("--activity", default="")
    e.add_argument("--tool", default="claude")
    a = p.parse_args()
    try:
        if a.cmd == "status":
            print(json.dumps(call({"t": "status"}, True, 5), indent=2))
        elif a.cmd == "test-request":
            res = call({"t": "req", "tool": a.tool, "session": a.session, "project": a.project,
                        "name": a.name, "summary": a.detail[:200], "detail": a.detail}, True)
            print((res or {}).get("decision", "no answer"))
        elif a.cmd == "test-event":
            call({"t": "event", "tool": a.tool, "session": a.session, "project": a.project,
                  "kind": a.kind, "activity": a.activity}, False)
    except (FileNotFoundError, ConnectionRefusedError):
        sys.exit("deskd is not running (no socket at %s)" % SOCK)


if __name__ == "__main__":
    main()
