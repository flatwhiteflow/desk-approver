from deskapprover.state import Sessions


def ev(kind, session="s1", activity="", tool="claude", project="proj"):
    return {"t": "event", "tool": tool, "session": session, "project": project,
            "kind": kind, "activity": activity}


def test_sessions_start_tool_stop():
    s = Sessions()
    assert s.update(ev("start"))
    assert s.snapshot()[0]["state"] == "running"
    s.update(ev("tool", activity="Bash: ls"))
    snap = s.snapshot()[0]
    assert snap["state"] == "running" and snap["activity"] == "Bash: ls"
    s.update(ev("stop"))
    assert s.snapshot()[0]["state"] == "done"


def test_sessions_end_removes():
    s = Sessions()
    s.update(ev("start"))
    assert s.update(ev("end"))
    assert s.snapshot() == []


def test_notify_sets_waiting():
    s = Sessions()
    s.update(ev("prompt"))
    s.update(ev("notify", activity="needs input"))
    assert s.snapshot()[0]["state"] == "waiting"


def test_error_state_and_unknown_session_created():
    s = Sessions()
    s.update(ev("error", session="new"))
    assert s.snapshot()[0]["id"] == "new"
    assert s.snapshot()[0]["state"] == "error"


def test_stale_sessions_dropped():
    s = Sessions(stale_after=0.0)
    s.update(ev("start"))
    assert s.snapshot() == []


def test_unchanged_update_returns_false():
    s = Sessions()
    s.update(ev("tool", activity="Bash: ls"))
    assert s.update(ev("tool", activity="Bash: ls")) is False


def test_timeline_keeps_last_12_steps():
    s = Sessions()
    for i in range(20):
        s.update(ev("tool", activity=f"Bash: step {i}"))
    steps = s.detail("s1")["steps"]
    assert len(steps) == 12
    assert steps[-1]["text"] == "Bash · step 19"
    assert len(steps[0]["at"]) == 5  # HH:MM


def test_prompt_and_reply_stored_truncated():
    s = Sessions()
    s.update({**ev("prompt"), "prompt": "p" * 1000})
    s.update({**ev("stop"), "reply": "r" * 2000})
    d = s.detail("s1")
    assert len(d["prompt"]) == 300 and len(d["reply"]) == 500
    assert d["state"] == "done"


def test_detail_unknown_is_gone():
    assert Sessions().detail("nope")["state"] == "gone"


def test_detail_after_end_is_ended():
    s = Sessions()
    s.update(ev("start"))
    s.update(ev("end"))
    assert s.detail("s1")["state"] == "ended"


def test_detail_size_bound():
    import json
    s = Sessions()
    s.update({**ev("prompt"), "prompt": "é\n" * 3000})
    for i in range(30):
        s.update(ev("tool", activity="Bash: " + "x" * 500))
    s.update({**ev("stop"), "reply": "ü\n" * 3000})
    assert len(json.dumps(s.detail("s1"), ensure_ascii=False).encode()) < 3000


def test_snapshot_has_age():
    s = Sessions()
    s.update(ev("start"))
    assert s.snapshot()[0]["age"] == 0


def test_reply_kind_keeps_state():
    s = Sessions()
    s.update(ev("tool", activity="Bash: ls"))
    s.update({**ev("reply"), "reply": "Done so far."})
    d = s.detail("s1")
    assert d["state"] == "running" and d["reply"] == "Done so far."
