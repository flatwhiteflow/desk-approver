// Run: node opencode/test-plugin.mjs   (uses a fake deskd on a temp socket)
import assert from "node:assert/strict"
import net from "node:net"

const SOCK = `/tmp/da-oc-${process.pid}.sock`
process.env.DESK_SOCK = SOCK
process.env.DESK_WINDOW = "0.5"
const mod = await import("./desk-approver.js")

const got = []
let reply = "allow"
const srv = net.createServer((c) => {
  let b = ""
  c.on("data", (d) => {
    b += d
    if (!b.includes("\n")) return
    const m = JSON.parse(b.split("\n")[0])
    got.push(m)
    if (m.t === "req" && reply) c.end(JSON.stringify({ decision: reply }) + "\n")
    else c.end()
  })
})
await new Promise((r) => srv.listen(SOCK, r))
const tick = () => new Promise((r) => setTimeout(r, 50))

// ---------- V2 (opencode 2.x): default export { id, setup(ctx) } ----------
assert.equal(typeof mod.default.id, "string")
assert.equal(typeof mod.default.setup, "function")

const hooks = {}
const events = []
let pushEvent
const ctx = {
  location: { directory: "/Users/x/myproj" },
  permission: { hook: async (name, fn) => { hooks[name] = fn } },
  event: {
    subscribe: ({ signal }) => ({
      [Symbol.asyncIterator]() {
        return { next: () => new Promise((res) => { pushEvent = (v) => res({ value: v, done: false }); signal.addEventListener("abort", () => res({ done: true })) }) }
      },
    }),
  },
}
const cleanup = await mod.default.setup(ctx)
assert.equal(typeof hooks.evaluate, "function")

const ev = (effect) => ({ sessionID: "s1", agent: "build", action: "shell", resources: ["git push"], metadata: {}, effect })

for (const [r, expect] of [["allow", "allow"], ["deny", "deny"], ["timeout", "ask"], [null, "ask"]]) {
  reply = r
  const e = ev("ask")
  await hooks.evaluate(e)
  assert.equal(e.effect, expect, `v2 reply ${r}`)
}
const req = got.find((m) => m.t === "req")
assert.deepEqual([req.tool, req.project, req.name, req.summary, req.session], ["opencode", "myproj", "shell", "git push", "s1"])

// already-allowed actions must NOT go to the screen
got.length = 0
const allowed = ev("allow")
await hooks.evaluate(allowed)
assert.equal(allowed.effect, "allow")
assert.equal(got.length, 0)

// events → status
pushEvent({ type: "session.execution.started", data: { sessionID: "s2" }, location: { directory: "/a/other" } })
await tick()
pushEvent({ type: "session.execution.succeeded", data: { sessionID: "s2" } })
await tick()
const kinds = got.filter((m) => m.t === "event").slice(0, 2).map((m) => [m.kind, m.session, m.project])
assert.deepEqual(kinds, [["prompt", "s2", "other"], ["stop", "s2", "myproj"]])
pushEvent({ type: "session.tool.input.started", data: { sessionID: "s2", id: "t1", name: "bash" } })
await tick()
pushEvent({ type: "session.tool.called", data: { sessionID: "s2", id: "t1", input: { command: "npm test" } } })
await tick()
pushEvent({ type: "session.text.ended", data: { sessionID: "s2", text: "All green." } })
await tick()
const evs = got.filter((m) => m.t === "event")
assert.deepEqual([evs.at(-2).kind, evs.at(-2).activity], ["tool", "bash: npm test"])
assert.deepEqual([evs.at(-1).kind, evs.at(-1).reply], ["reply", "All green."])
if (typeof cleanup === "function") cleanup()

// ---------- V1 (opencode 1.x): named export with permission.ask ----------
got.length = 0
const v1 = await mod.DeskApprover({ directory: "/Users/x/myproj" })
const perm = { id: "p1", type: "bash", pattern: ["git push"], sessionID: "s1", messageID: "m", title: "Run git push", metadata: {}, time: { created: 0 } }
for (const [r, expect] of [["allow", "allow"], ["deny", "deny"], [null, "ask"]]) {
  reply = r
  const out = { status: "ask" }
  await v1["permission.ask"](perm, out)
  assert.equal(out.status, expect, `v1 reply ${r}`)
}

srv.close()
// no daemon → fail open fast
const t = Date.now()
const e = ev("ask")
await hooks.evaluate(e)
assert.equal(e.effect, "ask")
assert.ok(Date.now() - t < 300)
console.log("opencode plugin: all assertions passed")
