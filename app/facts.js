const SVG = "http://www.w3.org/2000/svg"
const state = { at: null, paused: false }
const NET = { nodes: null, frame: 0, last: 0 }
const VIOLET = [139, 92, 246]
const CYAN = [103, 232, 249]

function netNodes() {
  const count = 110
  const golden = Math.PI * (3 - Math.sqrt(5))
  return Array.from({ length: count }, (_, i) => {
    const shell = i % 5 === 0 ? 0.45 + Math.random() * 0.4 : 0.92 + Math.random() * 0.12
    const y = 1 - (i / (count - 1)) * 2
    const ring = Math.sqrt(1 - y * y)
    const angle = golden * i
    return {
      x: Math.cos(angle) * ring * shell,
      y: y * shell,
      z: Math.sin(angle) * ring * shell,
      hub: Math.random() < 0.08,
      phase: Math.random() * Math.PI * 2,
    }
  })
}

function hexColor(text) {
  const hex = text.trim().replace("#", "")
  if (hex.length !== 6) return CYAN
  return [0, 2, 4].map((i) => parseInt(hex.slice(i, i + 2), 16))
}

function mix(a, b, k) {
  return a.map((v, i) => Math.round(v + (b[i] - v) * k))
}

function rgba(c, a) {
  return `rgba(${c[0]}, ${c[1]}, ${c[2]}, ${a})`
}

function paintNet(canvas, t) {
  const w = canvas.clientWidth
  const h = canvas.clientHeight
  if (!w || !h) return
  const ratio = Math.min(window.devicePixelRatio || 1, 1.5)
  if (canvas.width !== Math.round(w * ratio)) {
    canvas.width = Math.round(w * ratio)
    canvas.height = Math.round(h * ratio)
  }
  if (!canvas.tone) canvas.tone = hexColor(getComputedStyle(canvas).getPropertyValue("--shade"))
  const ctx = canvas.getContext("2d")
  ctx.setTransform(ratio, 0, 0, ratio, 0, 0)
  ctx.clearRect(0, 0, w, h)
  const radius = Math.min(w, h) * 0.45
  const cx = w / 2
  const cy = h / 2
  const yaw = t * 0.25
  const pitch = 0.35 + Math.sin(t * 0.2) * 0.12
  const cyw = Math.cos(yaw)
  const syw = Math.sin(yaw)
  const cp = Math.cos(pitch)
  const sp = Math.sin(pitch)
  const points = NET.nodes.map((n) => {
    const breathe = 1 + Math.sin(t * 0.9 + n.phase) * 0.025
    const x = n.x * breathe
    const y = n.y * breathe
    const z = n.z * breathe
    const rx = x * cyw - z * syw
    const rz = x * syw + z * cyw
    const ry = y * cp - rz * sp
    const fz = y * sp + rz * cp
    const scale = 2.6 / (2.6 + fz)
    return { x, y, z, sx: cx + rx * radius * scale, sy: cy + ry * radius * scale, depth: 0.35 + (1 - (fz + 1) / 2) * 0.65 }
  })
  const near = mix(canvas.tone, CYAN, 0.55)
  const far = mix(canvas.tone, VIOLET, 0.5)

  const halo = ctx.createRadialGradient(cx, cy, radius * 0.1, cx, cy, radius * 1.35)
  halo.addColorStop(0, rgba(canvas.tone, 0.38))
  halo.addColorStop(1, rgba(canvas.tone, 0))
  ctx.fillStyle = halo
  ctx.fillRect(0, 0, w, h)

  ctx.globalCompositeOperation = "lighter"
  ctx.lineWidth = 1
  for (let i = 0; i < points.length; i += 1) {
    const a = points[i]
    for (let j = i + 1; j < points.length; j += 1) {
      const b = points[j]
      const dx = a.x - b.x
      const dy = a.y - b.y
      const dz = a.z - b.z
      const d = Math.sqrt(dx * dx + dy * dy + dz * dz)
      if (d > 0.42) continue
      const k = (a.depth + b.depth) / 2
      ctx.strokeStyle = rgba(mix(far, near, k), Math.min(1, (1 - d / 0.42) * k * 1.1))
      ctx.beginPath()
      ctx.moveTo(a.sx, a.sy)
      ctx.lineTo(b.sx, b.sy)
      ctx.stroke()
    }
  }
  NET.nodes.forEach((n, i) => {
    const p = points[i]
    const color = mix(far, near, p.depth)
    const r = (n.hub ? 3 : 1.8) * (0.6 + p.depth * 0.6)
    if (n.hub) {
      const glow = ctx.createRadialGradient(p.sx, p.sy, 0, p.sx, p.sy, r * 6)
      glow.addColorStop(0, rgba(color, 0.55 * p.depth))
      glow.addColorStop(1, rgba(color, 0))
      ctx.fillStyle = glow
      ctx.beginPath()
      ctx.arc(p.sx, p.sy, r * 6, 0, Math.PI * 2)
      ctx.fill()
    }
    ctx.fillStyle = n.hub ? `rgba(240, 253, 255, ${p.depth})` : rgba(color, 0.9 * p.depth)
    ctx.beginPath()
    ctx.arc(p.sx, p.sy, r, 0, Math.PI * 2)
    ctx.fill()
  })
  ctx.globalCompositeOperation = "source-over"
}

function runNet(root, still) {
  if (!NET.nodes) NET.nodes = netNodes()
  const draw = (t) => root.querySelectorAll("canvas.net").forEach((c) => paintNet(c, t))
  const loop = (now) => {
    NET.frame = requestAnimationFrame(loop)
    if (now - NET.last < 1000 / 40) return
    NET.last = now
    draw(now / 1000)
  }
  cancelAnimationFrame(NET.frame)
  if (still.matches || document.hidden) {
    requestAnimationFrame(() => draw(0))
    return
  }
  NET.frame = requestAnimationFrame(loop)
}

function node(tag, className, text) {
  const el = document.createElement(tag)
  if (className) el.className = className
  if (text) el.textContent = text
  return el
}

function picture(name, className) {
  const svg = document.createElementNS(SVG, "svg")
  svg.setAttribute("class", className)
  svg.setAttribute("viewBox", "0 0 200 200")
  const use = document.createElementNS(SVG, "use")
  use.setAttribute("href", `#${name}`)
  svg.append(use)
  return svg
}

function comparison(rows) {
  const list = node("dl", "compare")
  for (const [index, row] of rows.entries()) {
    const track = node("dd", index ? "track" : "track lead")
    const bar = node("i")
    bar.style.width = `${row.share}%`
    track.append(bar)
    list.append(node("dt", "", row.food), track, node("dd", "amount", row.amount))
  }
  return list
}

function slide(fact, label) {
  const el = node("article", `slide ${fact.tone}`)
  el.setAttribute("aria-roledescription", "slide")
  el.setAttribute("aria-label", label)

  const copy = node("div", "copy")
  if (fact.figure) {
    const figure = node("p", "figure")
    const value = node("b", "", fact.figure.value)
    value.append(node("small", "", fact.figure.unit))
    const caption = node("span", "", fact.figure.label)
    caption.append(node("br"), `100 g ${fact.figure.food}`)
    figure.append(value, caption)
    copy.append(figure)
  }
  copy.append(node("h2", "", fact.title), node("p", "text", fact.text))
  if (fact.compare) copy.append(comparison(fact.compare))

  const scene = node("div", `scene ${fact.art.length > 1 ? "two" : "one"}`)
  scene.setAttribute("aria-hidden", "true")
  scene.append(node("canvas", "net"))
  if (fact.art[1]) scene.append(picture(fact.art[1], "side"))
  scene.append(picture(fact.art[0], "main"))

  const source = node("a", "source", `Kaynak: ${fact.source}`)
  source.href = fact.url
  source.target = "_blank"
  source.rel = "noopener noreferrer"

  el.append(copy, scene, source)
  return el
}

export default function ({ data, parentElement }) {
  const root = parentElement.querySelector(".facts")
  if (root.stop) return root.stop

  const view = root.querySelector(".view")
  const time = root.querySelector(".time")
  const count = root.querySelector(".count")
  const pause = root.querySelector(".pause")
  const still = window.matchMedia("(prefers-reduced-motion: reduce)")
  const listeners = new AbortController()
  const on = (el, type, run) => el.addEventListener(type, run, { signal: listeners.signal, passive: true })
  let current = null

  function setPaused(paused) {
    state.paused = paused
    root.classList.toggle("paused", paused)
    view.setAttribute("aria-live", paused ? "polite" : "off")
    pause.setAttribute("aria-label", paused ? "Otomatik geçişi başlat" : "Otomatik geçişi durdur")
  }

  function show(step) {
    state.at = (state.at + step + data.length) % data.length
    const fact = data[state.at]
    const label = `${state.at + 1} / ${data.length}`
    const incoming = slide(fact, label)
    const outgoing = current
    for (const old of [...view.children]) if (old !== outgoing) old.remove()
    view.append(incoming)
    current = incoming
    count.textContent = label
    root.className = `facts ${fact.tone}${state.paused ? " paused" : ""}`
    const fill = time.querySelector(".fill")
    fill.replaceWith(fill.cloneNode(true))

    if (!outgoing) return
    if (still.matches) {
      outgoing.remove()
      return
    }
    outgoing.inert = true
    const timing = { duration: 650, easing: "cubic-bezier(0.22, 0.8, 0.24, 1)", fill: "both" }
    const side = Math.sign(step) * 100
    incoming.animate([{ transform: `translateX(${side}%)` }, { transform: "none" }], timing)
    outgoing
      .animate([{ transform: "none" }, { transform: `translateX(${-side}%)` }], timing)
      .finished.then(() => outgoing.remove(), () => {})
  }

  on(root.querySelector(".prev"), "click", () => show(-1))
  on(root.querySelector(".next"), "click", () => show(1))
  on(pause, "click", () => setPaused(!state.paused))
  on(time, "animationend", () => show(1))

  let startX = null
  on(view, "touchstart", (event) => (startX = event.touches[0].clientX))
  on(view, "touchend", (event) => {
    const moved = event.changedTouches[0].clientX - startX
    if (Math.abs(moved) > 50) show(moved < 0 ? 1 : -1)
  })

  if (state.at === null) state.at = Math.floor(Math.random() * data.length)
  show(0)
  setPaused(state.paused)
  const replay = () => runNet(root, still)
  on(document, "visibilitychange", replay)
  on(still, "change", replay)
  replay()

  root.stop = () => {
    cancelAnimationFrame(NET.frame)
    listeners.abort()
    root.stop = null
  }
  return root.stop
}
