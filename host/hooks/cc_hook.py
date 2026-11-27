#!/usr/bin/env python3
"""Claude Code hook → deskd. Stdlib only. Always fails open: on any problem, print nothing, exit 0."""
import json
import os
import socket
import sys

SOCK = os.environ.get("DESK_SOCK", os.path.expanduser("~/.desk-approver.sock"))
WINDOW = float(os.environ.get("DESK_WINDOW", "52"))

# Tools whose "permission" is really a question or plan review: leave them to the app.
SKIP_TOOLS = {"AskUserQuestion", "ExitPlanMode"}

KINDS = {
    "SessionStart": "start",
    "SessionEnd": "end",
    "UserPromptSubmit": "prompt",
    "PreToolUse": "tool",
    "Stop": "stop",
    "StopFailure": "error",
    "Notification": "notify",
}


def summarize(tool: str, ti: dict) -> str:
    for key in ("command", "file_path", "notebook_path", "url", "pattern", "query", "prompt", "description"):
        v = ti.get(key)
        if isinstance(v, str) and v:
            return v
    return json.dumps(ti, ensure_ascii=False)[:80]


def _lines(prefix: str, text: str, n: int = 12) -> str:
    return "\n".join(prefix + ln for ln in str(text).splitlines()[:n])


def describe(tool: str, ti: dict) -> str:
    """Human-readable preview for the approval card."""
    if tool == "Bash" and ti.get("command"):
        out = "$ " + ti["command"]
        return out + ("\n\n" + ti["description"] if ti.get("description") else "")
    if tool in ("Edit", "MultiEdit") and ti.get("file_path"):
        edits = ti.get("edits") or [ti]
        parts = [ti["file_path"]]
        for e in edits[:3]:
            parts.append(_lines("- ", e.get("old_string", "")) + "\n" + _lines("+ ", e.get("new_string", "")))
        return "\n\n".join(parts)
    if tool == "Write" and ti.get("file_path"):
        return ti["file_path"] + "\n\n" + _lines("", ti.get("content", ""), 16)
    return json.dumps(ti, ensure_ascii=False, indent=1)


def connect(timeout: float) -> socket.socket:
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(timeout)
    s.connect(SOCK)
    return s


def send_event(ev: dict) -> None:
    s = connect(0.2)
    s.sendall((json.dumps(ev, ensure_ascii=False) + "\n").encode())
    s.close()


def ask(req: dict) -> str | None:
    s = connect(0.2)
    s.sendall((json.dumps(req, ensure_ascii=False) + "\n").encode())
    s.settimeout(WINDOW)
    buf = b""
    while not buf.endswith(b"\n"):
        chunk = s.recv(4096)
        if not chunk:
            break
        buf += chunk
    s.close()
    return json.loads(buf).get("decision") if buf else None


def main() -> None:
    data = json.load(sys.stdin)
    event = data.get("hook_event_name") or (sys.argv[1] if len(sys.argv) > 1 else "")
    sid = str(data.get("session_id") or "?")
    project = os.path.basename((data.get("cwd") or "").rstrip("/")) or "?"
    tool = data.get("tool_name") or ""
    ti = data.get("tool_input") if isinstance(data.get("tool_input"), dict) else {}

    if event == "PermissionRequest":
        if tool in SKIP_TOOLS:
            return
        decision = ask({"t": "req", "tool": "claude", "session": sid, "project": project, "name": tool,
                        "summary": summarize(tool, ti), "detail": describe(tool, ti)})
        if decision not in ("allow", "deny"):
            return
        d = {"behavior": decision}
        if decision == "deny":
            d["message"] = "Denied from the desk screen."
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PermissionRequest", "decision": d}}))
        return

    kind = KINDS.get(event)
    if not kind:
        return
    if event == "PreToolUse":
        activity = f"{tool}: {summarize(tool, ti)}"
    elif event == "UserPromptSubmit":
        activity = (data.get("prompt") or "")[:80]
    elif event == "Notification":
        activity = data.get("message") or ""
    else:
        activity = ""
    ev = {"t": "event", "tool": "claude", "session": sid, "project": project, "kind": kind,
          "activity": activity[:200]}
    if event == "UserPromptSubmit" and data.get("prompt"):
        ev["prompt"] = str(data["prompt"])[:1000]
    if event == "Stop" and data.get("last_assistant_message"):
        ev["reply"] = str(data["last_assistant_message"])[:1500]
    send_event(ev)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
