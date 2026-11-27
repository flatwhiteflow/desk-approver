// Desk Approver plugin for opencode. Default export = V2 API (opencode 2.x); named export = V1 hooks (1.x).
// Forwards session status to deskd and asks the desk screen to approve permissions.
// Fails open: any error/timeout leaves the permission as "ask" so opencode prompts normally.
import net from "node:net"
import os from "node:os"
import path from "node:path"

const SOCK = process.env.DESK_SOCK || path.join(os.homedir(), ".desk-approver.sock")
const WINDOW_MS = Number(process.env.DESK_WINDOW || 52) * 1000

function talk(msg, waitMs) {
  return new Promise((resolve) => {
    let buf = ""
    let done = false
    const finish = (v) => {
      if (done) return
      done = true
      clearTimeout(timer)
      sock.destroy()
      resolve(v)
    }
    const sock = net.createConnection(SOCK)
    const timer = setTimeout(() => finish(null), waitMs || 300)
    sock.on("error", () => finish(null))
    sock.on("connect", () => {
      sock.write(JSON.stringify(msg) + "\n")
      if (!waitMs) finish(null)
    })
    sock.on("data", (d) => {
      buf += d
      if (buf.includes("\n")) {
        try { finish(JSON.parse(buf.split("\n")[0])) } catch { finish(null) }
      }
    })
    sock.on("close", () => finish(null))
  })
}

function summarize(args) {
  if (!args || typeof args !== "object") return String(args ?? "")
  for (const k of ["command", "filePath", "file_path", "path", "url", "pattern", "query", "description"]) {
    if (typeof args[k] === "string" && args[k]) return args[k]
  }
  return JSON.stringify(args).slice(0, 80)
}

export const DeskApprover = async ({ directory }) => {
  const project = path.basename(directory || process.cwd())
  const event = (session, kind, activity = "") =>
    talk({ t: "event", tool: "opencode", session, project, kind, activity: String(activity).slice(0, 200) })

  return {
    event: async ({ event: e }) => {
      const p = e.properties || {}
      switch (e.type) {
        case "session.created": return event(p.info?.id, "start")
        case "session.deleted": return event(p.info?.id, "end")
        case "session.idle": return event(p.sessionID, "stop")
        case "session.error": return event(p.sessionID, "error", p.error?.name || "error")
        case "session.status":
          if (p.status?.type === "busy") return event(p.sessionID, "prompt")
          if (p.status?.type === "idle") return event(p.sessionID, "stop")
      }
    },

    "tool.execute.before": async (input, output) => {
      await event(input.sessionID, "tool", `${input.tool}: ${summarize(output.args)}`)
    },

    "permission.ask": async (input, output) => {
      const pattern = Array.isArray(input.pattern) ? input.pattern.join(" ") : input.pattern
      const res = await talk({
        t: "req", tool: "opencode", session: input.sessionID, project,
        name: input.type, summary: pattern || input.title || "",
        detail: [input.title, pattern, JSON.stringify(input.metadata ?? {}, null, 1)].filter(Boolean).join("\n"),
      }, WINDOW_MS)
      if (res?.decision === "allow" || res?.decision === "deny") output.status = res.decision
    },
  }
}

// ---------- V2 (opencode 2.x) ----------
const V2_KINDS = {
  "session.execution.started": "prompt",
  "session.execution.succeeded": "stop",
  "session.execution.interrupted": "stop",
  "session.execution.failed": "error",
  "session.deleted": "end",
}

async function setup(ctx) {
  const baseDir = ctx.location?.directory || ctx.directory || process.cwd()
  const projectOf = (dir) => path.basename(dir || baseDir)

  await ctx.permission?.hook?.("evaluate", async (e) => {
    if (e.effect !== "ask") return // only things opencode would actually ask about
    const resources = Array.isArray(e.resources) ? e.resources.map(String) : []
    const res = await talk({
      t: "req", tool: "opencode", session: e.sessionID, project: projectOf(),
      name: e.action || "permission", summary: resources.join(" ").slice(0, 200),
      detail: [resources.join("\n"), e.metadata && Object.keys(e.metadata).length ? JSON.stringify(e.metadata, null, 1) : ""]
        .filter(Boolean).join("\n"),
    }, WINDOW_MS)
    if (res?.decision === "allow" || res?.decision === "deny") {
      e.effect = res.decision
      if (res.decision === "deny") e.message = "Denied from the desk screen."
    }
  })

  if (typeof ctx.event?.subscribe !== "function") return undefined
  const ac = new AbortController()
  const toolNames = new Map() // tool call id → tool name
  ;(async () => {
    for await (const ev of ctx.event.subscribe({ signal: ac.signal })) {
      const d = ev?.data || {}
      if (!d.sessionID) continue
      const dir = ev.location?.directory || d.location?.directory
      const base = { t: "event", tool: "opencode", session: d.sessionID, project: projectOf(dir) }
      if (ev.type === "session.tool.input.started") {
        toolNames.set(d.id, d.name)
        if (toolNames.size > 200) toolNames.delete(toolNames.keys().next().value)
      } else if (ev.type === "session.tool.called") {
        const name = toolNames.get(d.id) || "tool"
        await talk({ ...base, kind: "tool", activity: `${name}: ${summarize(d.input)}`.slice(0, 200) })
      } else if (ev.type === "session.text.ended" && d.text) {
        await talk({ ...base, kind: "reply", activity: "", reply: String(d.text).slice(0, 1500) })
      } else if (V2_KINDS[ev.type]) {
        await talk({ ...base, kind: V2_KINDS[ev.type], activity: "" })
      }
    }
  })().catch(() => {})
  return () => ac.abort()
}

export default { id: "desk-approver", setup }
