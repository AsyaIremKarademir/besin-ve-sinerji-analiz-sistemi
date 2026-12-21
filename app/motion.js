const TARGETS = [
  ".bs-label .energy strong",
  ".bs-label .range strong",
  ".bs-card .head strong",
  ".bs-gauge .say strong",
  ".bs-week-stats strong",
  ".bs-score td",
  ".bs-ring .dial b",
  ".bs-log .slot h4 em",
].join(", ")
const NUMBER = /\d{1,3}(?:\.\d{3})*(?:,\d+)?/g
const seen = new Map()
const formats = new Map()

function format(value, digits) {
  if (!formats.has(digits)) {
    formats.set(digits, new Intl.NumberFormat("tr-TR", { minimumFractionDigits: digits, maximumFractionDigits: digits }))
  }
  return formats.get(digits).format(value)
}

function parse(text) {
  return Number(text.replace(/\./g, "").replace(",", "."))
}

function keyOf(el) {
  const holder = el.closest("[class*='st-key-']")
  const scope = holder ? [...holder.classList].find((c) => c.startsWith("st-key-")) : location.pathname
  const all = [...document.querySelectorAll(TARGETS)]
  return `${scope}|${all.indexOf(el)}`
}

function count(node, still) {
  const original = node.nodeValue
  const parts = [...original.matchAll(NUMBER)]
  if (!parts.length) return
  const values = parts.map((m) => parse(m[0]))
  const digits = parts.map((m) => (m[0].split(",")[1] || "").length)
  if (still || values.every((v) => v === 0)) return
  const start = performance.now()
  const duration = 900
  const step = (now) => {
    const k = Math.min(1, (now - start) / duration)
    const ease = 1 - (1 - k) ** 3
    if (k >= 1) {
      node.nodeValue = original
      return
    }
    let i = 0
    node.nodeValue = original.replace(NUMBER, () => {
      const text = format(values[i] * ease, digits[i])
      i += 1
      return text
    })
    requestAnimationFrame(step)
  }
  requestAnimationFrame(step)
}

function animate(el, still) {
  if (el.dataset.counted) return
  el.dataset.counted = "1"
  const text = el.textContent
  const key = keyOf(el)
  if (seen.get(key) === text) return
  seen.set(key, text)
  for (const node of el.childNodes) {
    if (node.nodeType === Node.TEXT_NODE) count(node, still)
  }
}

export default function () {
  if (window.bsMotion) return
  try {
    CSS.registerProperty({ name: "--fill", syntax: "<number>", inherits: false, initialValue: "0" })
  } catch {}
  const still = window.matchMedia("(prefers-reduced-motion: reduce)")
  let queued = 0
  const scan = () => {
    queued = 0
    document.querySelectorAll(TARGETS).forEach((el) => animate(el, still.matches))
  }
  window.bsMotion = new MutationObserver(() => {
    if (!queued) queued = requestAnimationFrame(scan)
  })
  window.bsMotion.observe(document.body, { childList: true, subtree: true })
  scan()
}
