const SVG = "http://www.w3.org/2000/svg"
const state = { at: null, paused: false }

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

  root.stop = () => {
    listeners.abort()
    root.stop = null
  }
  return root.stop
}
