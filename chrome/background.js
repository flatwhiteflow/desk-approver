// Bridges Slides tabs and the desk helper via Chrome native messaging (no network involved).
const HOST = "com.desk_approver.slides"
let port = null
let retry = 1000
let activeTab = null      // the tab that is presenting (or last reported)
let lastState = null

function connect() {
  try {
    port = chrome.runtime.connectNative(HOST)
  } catch {
    port = null
  }
  if (!port) return schedule()
  port.onMessage.addListener((msg) => {
    if (msg && (msg.cmd === "next" || msg.cmd === "prev") && activeTab != null) {
      chrome.tabs.sendMessage(activeTab, { type: "cmd", cmd: msg.cmd }).catch(() => {})
    }
  })
  port.onDisconnect.addListener(() => {
    port = null
    schedule()
  })
  retry = 1000
  if (lastState) port.postMessage(lastState)
}

function schedule() {
  setTimeout(connect, retry)
  retry = Math.min(retry * 2, 30000)
}

chrome.runtime.onMessage.addListener((msg, sender) => {
  if (msg?.type !== "slides" || !sender.tab) return
  const s = msg.state
  // Follow the tab that is presenting; otherwise the most recent Slides tab.
  if (s.presenting || activeTab == null || activeTab === sender.tab.id || !lastState?.presenting) {
    activeTab = sender.tab.id
    lastState = { t: "slides", ...s }
    if (port) port.postMessage(lastState)
  }
})

chrome.tabs.onRemoved.addListener((tabId) => {
  if (tabId === activeTab) {
    activeTab = null
    lastState = { t: "slides", presenting: false, deck: "", index: 0, total: 0, title: "", next: "", notes: "" }
    if (port) port.postMessage(lastState)
  }
})

connect()
