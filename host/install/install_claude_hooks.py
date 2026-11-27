#!/usr/bin/env python3
"""Add (or with --uninstall, remove) Desk Approver hooks in ~/.claude/settings.json.

Idempotent; writes a timestamped backup first. Re-run after moving the repo.
"""
import json
import shlex
import shutil
import sys
import time
from pathlib import Path

SETTINGS = Path.home() / ".claude" / "settings.json"
HOOK = (Path(__file__).resolve().parent.parent / "hooks" / "cc_hook.py")
MARK = "cc_hook.py"  # identifies our entries
STATUS_EVENTS = ["SessionStart", "SessionEnd", "UserPromptSubmit", "PreToolUse", "Stop", "StopFailure",
                 "Notification"]


def strip_ours(hooks: dict) -> None:
    for event in list(hooks):
        groups = []
        for g in hooks[event]:
            g = dict(g)
            g["hooks"] = [h for h in g.get("hooks", []) if MARK not in h.get("command", "")]
            if g["hooks"]:
                groups.append(g)
        if groups:
            hooks[event] = groups
        else:
            del hooks[event]


def main():
    uninstall = "--uninstall" in sys.argv
    settings = json.loads(SETTINGS.read_text()) if SETTINGS.exists() else {}
    if SETTINGS.exists():
        backup = SETTINGS.with_name(f"settings.json.bak-{int(time.time())}")
        shutil.copy2(SETTINGS, backup)
        print(f"backup: {backup}")
    hooks = settings.setdefault("hooks", {})
    strip_ours(hooks)
    if not uninstall:
        cmd = f"{shlex.quote(sys.executable)} {shlex.quote(str(HOOK))}"
        for ev in STATUS_EVENTS:
            hooks.setdefault(ev, []).append({"hooks": [{"type": "command", "command": cmd, "async": True}]})
        hooks.setdefault("PermissionRequest", []).append(
            {"matcher": "*", "hooks": [{"type": "command", "command": cmd, "timeout": 55}]})
    if not hooks:
        del settings["hooks"]
    SETTINGS.parent.mkdir(parents=True, exist_ok=True)
    SETTINGS.write_text(json.dumps(settings, indent=2) + "\n")
    print("removed Desk Approver hooks" if uninstall else f"installed Desk Approver hooks → {HOOK}")


if __name__ == "__main__":
    main()
