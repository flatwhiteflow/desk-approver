// Runs in Google Slides tabs. Reads the current slide and its speaker notes from the editor
// (which stays in sync while presenting) and moves the slideshow when the desk screen asks.
// Only reads this tab; sends nothing anywhere except to this extension's background worker.
(() => {
  const NOTES_MAX = 1800

  function words(el) {
    // Slides draws each word as its own SVG <text>; join them back with spaces.
    return [...el.querySelectorAll("text")].map((t) => t.textContent).join(" ").replace(/\s+/g, " ").trim()
  }

  function slideMap() {
    // Filmstrip thumbnails have ids like "filmstrip-slide-<index>-<pageId>[-suffix]".
    const byIndex = new Map()
    for (const el of document.querySelectorAll('[id^="filmstrip-slide-"]')) {
      const m = el.id.match(/^filmstrip-slide-(\d+)-(.+)$/)
      if (m && !byIndex.has(+m[1])) byIndex.set(+m[1], { pageId: m[2], el })
    }
    return byIndex
  }

  function slideTitle(entry) {
    // entry.el is the slide's whole filmstrip group; its first paragraph is the title (or first text).
    if (!entry) return ""
    const texts = [...entry.el.querySelectorAll('[id$="-paragraph-0"]')].map(words).filter(Boolean)
    return (texts[0] || "").slice(0, 120)
  }

  function state() {
    const pageId = (location.hash.match(/slide=id\.([^&]+)/) || [])[1] || ""
    const slides = slideMap()
    let index = -1
    for (const [i, v] of slides) if (v.pageId === pageId) index = i
    const notes = [...document.querySelectorAll('#speakernotes [id*="-paragraph-"]')]
      .filter((p) => /-paragraph-\d+$/.test(p.id))
      .map(words)
      .join("\n")
      .slice(0, NOTES_MAX)
    const presenting = !!document.querySelector("iframe.punch-present-iframe")
    return {
      presenting,
      deck: document.title.replace(/\s+-\s+[^-]+$/, "").slice(0, 80),
      index: index + 1,
      total: slides.size,
      title: slideTitle(slides.get(index)),
      next: slideTitle(slides.get(index + 1)),
      notes,
    }
  }

  let last = ""
  let lastSent = 0
  setInterval(() => {
    let s
    try { s = state() } catch { return }
    const key = JSON.stringify(s)
    const now = Date.now()
    if (key !== last || now - lastSent > 5000) {  // on change, plus a heartbeat
      last = key
      lastSent = now
      chrome.runtime.sendMessage({ type: "slides", state: s }).catch(() => {})
    }
  }, 400)

  function press(key, keyCode) {
    const frame = document.querySelector("iframe.punch-present-iframe")
    const doc = frame && frame.contentDocument
    if (!doc) return false
    const target = doc.activeElement || doc.body
    for (const type of ["keydown", "keyup"]) {
      target.dispatchEvent(new KeyboardEvent(type, { key, code: key, keyCode, which: keyCode, bubbles: true, cancelable: true }))
    }
    return true
  }

  chrome.runtime.onMessage.addListener((msg) => {
    if (msg?.type !== "cmd") return
    if (msg.cmd === "next") press("ArrowRight", 39)
    else if (msg.cmd === "prev") press("ArrowLeft", 37)
  })
})()
