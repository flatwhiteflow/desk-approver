import json
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

HOOK = Path(__file__).parent.parent / "hooks" / "cc_hook.py"


class FakeDeskd:
    def __init__(self, reply=None, delay=0.0):
        self.path = f"/tmp/da-hook-{os.getpid()}.sock"
        if os.path.exists(self.path):
            os.unlink(self.path)
        self.got = []
        self.reply, self.delay = reply, delay
        self.srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.srv.bind(self.path)
        self.srv.listen(4)
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        while True:
            try:
                c, _ = self.srv.accept()
            except OSError:
                return
            f = c.makefile("rb")
            self.got.append(json.loads(f.readline()))
            if self.got[-1]["t"] == "req" and self.reply is not None:
                time.sleep(self.delay)
                c.sendall((json.dumps({"decision": self.reply}) + "\n").encode())
            c.close()

    def close(self):
        self.srv.close()
        os.unlink(self.path)


def run_hook(payload, sock, extra_env=None):
    env = {**os.environ, "DESK_SOCK": sock, **(extra_env or {})}
    t = time.monotonic()
    p = subprocess.run([sys.executable, str(HOOK)], input=json.dumps(payload), text=True,
                       capture_output=True, env=env, timeout=10)
    return p, time.monotonic() - t


def perm(tool="Bash", tool_input=None):
    return {"hook_event_name": "PermissionRequest", "session_id": "abc", "cwd": "/Users/x/myproj",
            "tool_name": tool, "tool_input": tool_input or {"command": "ls -la"}}


def test_no_daemon_fast_silent():
    for payload in (perm(), {"hook_event_name": "PreToolUse", "session_id": "a", "cwd": "/x",
                             "tool_name": "Bash", "tool_input": {"command": "ls"}}):
        p, dt = run_hook(payload, "/tmp/definitely-missing.sock")
        assert p.returncode == 0 and p.stdout == ""
        assert dt < 0.5  # interpreter startup included; the hook itself must not wait


@pytest.mark.parametrize("reply,behavior", [("allow", "allow"), ("deny", "deny")])
def test_permission_decision_output(reply, behavior):
    d = FakeDeskd(reply=reply)
    try:
        p, _ = run_hook(perm(), d.path)
    finally:
        d.close()
    out = json.loads(p.stdout)
    assert out["hookSpecificOutput"]["hookEventName"] == "PermissionRequest"
    assert out["hookSpecificOutput"]["decision"]["behavior"] == behavior
    req = d.got[0]
    assert req["t"] == "req" and req["tool"] == "claude" and req["project"] == "myproj"
    assert req["name"] == "Bash" and req["summary"] == "ls -la" and req["session"] == "abc"
    if behavior == "deny":
        assert out["hookSpecificOutput"]["decision"]["message"]


def test_permission_timeout_silent():
    d = FakeDeskd(reply="timeout")
    try:
        p, _ = run_hook(perm(), d.path)
    finally:
        d.close()
    assert p.returncode == 0 and p.stdout == ""


def test_permission_no_answer_within_window_silent():
    d = FakeDeskd(reply="allow", delay=3)
    try:
        p, dt = run_hook(perm(), d.path, {"DESK_WINDOW": "0.5"})
    finally:
        d.close()
    assert p.stdout == "" and dt < 2.5


def test_status_event_sent():
    d = FakeDeskd()
    try:
        run_hook({"hook_event_name": "PreToolUse", "session_id": "abc", "cwd": "/a/b/proj",
                  "tool_name": "Bash", "tool_input": {"command": "ls"}}, d.path)
        time.sleep(0.05)
    finally:
        d.close()
    assert d.got[0] == {"t": "event", "tool": "claude", "session": "abc", "project": "proj",
                        "kind": "tool", "activity": "Bash: ls"}


def test_summary_for_edit():
    d = FakeDeskd(reply="allow")
    try:
        run_hook(perm("Edit", {"file_path": "/a/b/c.py", "old_string": "x", "new_string": "y"}), d.path)
    finally:
        d.close()
    assert d.got[0]["summary"] == "/a/b/c.py"
    assert "- x" in d.got[0]["detail"]


def test_garbage_stdin_is_silent():
    p = subprocess.run([sys.executable, str(HOOK)], input="not json", text=True,
                       capture_output=True, env={**os.environ, "DESK_SOCK": "/tmp/x.sock"})
    assert p.returncode == 0 and p.stdout == ""


@pytest.mark.parametrize("tool", ["AskUserQuestion", "ExitPlanMode"])
def test_interactive_tools_not_sent_to_screen(tool):
    d = FakeDeskd(reply="deny")
    try:
        p, _ = run_hook(perm(tool, {"questions": []}), d.path)
    finally:
        d.close()
    assert p.stdout == "" and d.got == []


def test_prompt_field_sent():
    d = FakeDeskd()
    try:
        run_hook({"hook_event_name": "UserPromptSubmit", "session_id": "a", "cwd": "/p/q",
                  "prompt": "fix the auth tests"}, d.path)
        time.sleep(0.05)
    finally:
        d.close()
    assert d.got[0]["kind"] == "prompt" and d.got[0]["prompt"] == "fix the auth tests"


def test_stop_sends_reply():
    d = FakeDeskd()
    try:
        run_hook({"hook_event_name": "Stop", "session_id": "a", "cwd": "/p/q",
                  "last_assistant_message": "All 42 tests pass."}, d.path)
        time.sleep(0.05)
    finally:
        d.close()
    assert d.got[0]["kind"] == "stop" and d.got[0]["reply"] == "All 42 tests pass."


@pytest.mark.parametrize("tool,ti,expect", [
    ("Bash", {"command": "git push", "description": "Push"}, "$ git push\n\nPush"),
    ("Edit", {"file_path": "/a/b.py", "old_string": "x = 1", "new_string": "x = 2"}, "/a/b.py\n\n- x = 1\n+ x = 2"),
    ("Write", {"file_path": "/a/c.txt", "content": "hello\nworld"}, "/a/c.txt\n\nhello\nworld"),
])
def test_readable_detail(tool, ti, expect):
    d = FakeDeskd(reply="allow")
    try:
        run_hook(perm(tool, ti), d.path)
    finally:
        d.close()
    assert d.got[0]["detail"] == expect
