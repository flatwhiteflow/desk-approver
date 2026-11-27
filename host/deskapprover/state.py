"""Tracks live agent sessions (and a short timeline each) from hook/plugin events."""
import json
import time
from collections import deque

_KIND_STATE = {
    "start": "running",
    "prompt": "running",
    "tool": "running",
    "stop": "done",
    "notify": "waiting",
    "error": "error",
}
PUBLIC = ("id", "tool", "project", "state", "activity")
STEPS, STEP_LEN, PROMPT_LEN, REPLY_LEN = 12, 64, 300, 500
DETAIL_MAX_BYTES = 2900


def _clip(s: str, n: int) -> str:
    return s if len(s) <= n else s[: n - 1] + "…"


class Sessions:
    def __init__(self, stale_after: float = 30 * 60):
        self.stale_after = stale_after
        self._s: dict[str, dict] = {}
        self._ended: dict[str, dict] = {}

    def update(self, event: dict) -> bool:
        sid = str(event.get("session") or "?")
        kind = event.get("kind")
        if kind == "end":
            cur = self._s.pop(sid, None)
            if cur is None:
                return False
            cur["state"] = "ended"
            self._ended[sid] = cur
            while len(self._ended) > 10:
                self._ended.pop(next(iter(self._ended)))
            return True
        if kind == "reply":
            cur = self._s.get(sid)
            if cur and event.get("reply"):
                cur["reply"] = _clip(str(event["reply"]).strip(), REPLY_LEN)
                cur["ts"] = time.time()
            return False
        if kind not in _KIND_STATE:
            return False
        cur = self._s.get(sid)
        if cur is None:
            cur = self._s[sid] = {"id": sid, "tool": "?", "project": "", "state": "", "activity": "",
                                  "steps": deque(maxlen=STEPS), "prompt": "", "reply": "", "ts": 0.0}
        before = tuple(cur[k] for k in PUBLIC)
        cur["tool"] = event.get("tool") or cur["tool"]
        cur["project"] = event.get("project") or cur["project"]
        cur["state"] = _KIND_STATE[kind]
        act = event.get("activity") or ""
        if kind in ("start", "stop"):
            cur["activity"] = act
        elif act:
            cur["activity"] = act
        if kind == "tool" and act:
            cur["steps"].append({"at": time.strftime("%H:%M"), "text": _clip(act.replace(": ", " · ", 1), STEP_LEN)})
        if event.get("prompt"):
            cur["prompt"] = _clip(" ".join(str(event["prompt"]).split()), PROMPT_LEN)
            cur["reply"] = ""
        if event.get("reply"):
            cur["reply"] = _clip(str(event["reply"]).strip(), REPLY_LEN)
        cur["ts"] = time.time()
        return before != tuple(cur[k] for k in PUBLIC)

    def set_state(self, sid: str, state: str) -> bool:
        cur = self._s.get(sid)
        if not cur or cur["state"] == state:
            return False
        cur["state"] = state
        return True

    def snapshot(self) -> list[dict]:
        now = time.time()
        for sid in [k for k, v in self._s.items() if now - v["ts"] >= self.stale_after]:
            del self._s[sid]
        out = [{**{k: v[k] for k in PUBLIC}, "age": int(now - v["ts"])} for v in self._s.values()]
        return sorted(out, key=lambda v: v["age"])

    def detail(self, sid: str) -> dict:
        cur = self._s.get(sid) or self._ended.get(sid)
        if cur is None:
            return {"t": "detail", "id": sid, "tool": "?", "project": "", "state": "gone", "age": 0,
                    "prompt": "", "reply": "", "steps": []}
        d = {"t": "detail", **{k: cur[k] for k in PUBLIC}, "age": int(time.time() - cur["ts"]),
             "prompt": cur["prompt"], "reply": cur["reply"], "steps": list(cur["steps"])}
        while d["steps"] and len(json.dumps(d, ensure_ascii=False).encode()) > DETAIL_MAX_BYTES:
            d["steps"].pop(0)
        return d
