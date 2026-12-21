const VIOLET = [139, 92, 246]
const BLUE = [56, 189, 248]
const TEAL = [94, 234, 212]
const TONES = [VIOLET, BLUE, TEAL]
const PAGES = {
  sohbet: [0.95, 1],
  vivid: [0.95, 1],
  etiket: [0.85, 0.85],
  bugun: [0.75, 0.7],
  hafta: [0.72, 0.65],
  profil: [0.65, 0.55],
  gecmis: [0.65, 0.55],
  performans: [0.55, 0.45],
  calm: [0.7, 0.65],
}
const MARGIN = 40

function seeded(seed) {
  let s = seed >>> 0
  return () => {
    s = (s + 0x6d2b79f5) >>> 0
    let t = s
    t = Math.imul(t ^ (t >>> 15), t | 1)
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61)
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

function rgba(color, alpha) {
  return `rgba(${color[0]}, ${color[1]}, ${color[2]}, ${alpha})`
}

function sprite(color) {
  const size = 64
  const c = document.createElement("canvas")
  c.width = size
  c.height = size
  const g = c.getContext("2d")
  const grad = g.createRadialGradient(size / 2, size / 2, 0, size / 2, size / 2, size / 2)
  grad.addColorStop(0, rgba(color, 0.9))
  grad.addColorStop(0.25, rgba(color, 0.35))
  grad.addColorStop(1, rgba(color, 0))
  g.fillStyle = grad
  g.fillRect(0, 0, size, size)
  return c
}

function ring(cx, cy, turn) {
  return Array.from({ length: 6 }, (_, k) => {
    const a = turn + (k * Math.PI) / 3
    return [cx + Math.cos(a), cy + Math.sin(a)]
  })
}

function molecule(rand) {
  const kind = rand()
  const atoms = []
  const bonds = []
  const add = (x, y, role) => {
    const found = atoms.findIndex((p) => Math.hypot(p.x - x, p.y - y) < 0.2)
    if (found >= 0) return found
    atoms.push({ x, y, role })
    return atoms.length - 1
  }
  const bond = (a, b, double) => {
    if (a !== b && !bonds.some(([i, j]) => (i === a && j === b) || (i === b && j === a))) bonds.push([a, b, double])
  }
  const branch = (from, angle, length) => {
    let last = from
    for (let s = 0; s < length; s += 1) {
      const p = atoms[last]
      const a = angle + (s % 2 ? 0.5 : -0.5)
      const next = add(p.x + Math.cos(a), p.y + Math.sin(a), s === length - 1 ? "tip" : "atom")
      bond(last, next, false)
      last = next
    }
  }
  if (kind < 0.42) {
    const ids = ring(0, 0, Math.PI / 6).map(([x, y]) => add(x, y, "atom"))
    ids.forEach((id, k) => bond(id, ids[(k + 1) % 6], k % 2 === 0))
    const picks = 1 + Math.floor(rand() * 2)
    for (let p = 0; p < picks; p += 1) {
      const k = Math.floor(rand() * 6)
      branch(ids[k], Math.PI / 6 + (k * Math.PI) / 3, 1 + Math.floor(rand() * 2))
    }
  } else if (kind < 0.62) {
    const w = Math.sqrt(3)
    const a = ring(-w / 2, 0, Math.PI / 6).map(([x, y]) => add(x, y, "atom"))
    const b = ring(w / 2, 0, Math.PI / 6).map(([x, y]) => add(x, y, "atom"))
    a.forEach((id, k) => bond(id, a[(k + 1) % 6], k % 2 === 1))
    b.forEach((id, k) => bond(id, b[(k + 1) % 6], k % 2 === 0))
    if (rand() < 0.6) branch(b[0], Math.PI / 6, 1)
  } else if (kind < 0.82) {
    const hub = add(0, 0, "atom")
    const arms = 3 + Math.floor(rand() * 2)
    const turn = rand() * Math.PI
    for (let k = 0; k < arms; k += 1) {
      const angle = turn + (k * Math.PI * 2) / arms
      const end = add(Math.cos(angle), Math.sin(angle), "atom")
      bond(hub, end, k === 0)
      if (rand() < 0.5) branch(end, angle, 1)
    }
  } else {
    const count = 5 + Math.floor(rand() * 2)
    let last = -1
    for (let k = 0; k < count; k += 1) {
      const id = add((k - (count - 1) / 2) * 0.87, k % 2 ? 0.25 : -0.25, k === 0 || k === count - 1 ? "tip" : "atom")
      if (last >= 0) bond(last, id, k === 2)
      last = id
    }
  }
  const core = atoms.reduce((best, p, i) => (Math.hypot(p.x, p.y) < Math.hypot(atoms[best].x, atoms[best].y) ? i : best), 0)
  return { atoms, bonds, core }
}

function veins(ctx, rand, sx, sy, ex, ey, bend, scale) {
  const mx = (sx + ex) / 2 + (ey - sy) * bend
  const my = (sy + ey) / 2 - (ex - sx) * bend
  const at = (u) => {
    const v = 1 - u
    return [v * v * sx + 2 * v * u * mx + u * u * ex, v * v * sy + 2 * v * u * my + u * u * ey]
  }
  const dir = (u) => {
    const dx = 2 * (1 - u) * (mx - sx) + 2 * u * (ex - mx)
    const dy = 2 * (1 - u) * (my - sy) + 2 * u * (ey - my)
    return Math.atan2(dy, dx)
  }
  const length = Math.hypot(ex - sx, ey - sy)
  const grad = ctx.createLinearGradient(sx, sy, ex, ey)
  grad.addColorStop(0, rgba(TEAL, 0.11 * scale))
  grad.addColorStop(0.6, rgba(BLUE, 0.07 * scale))
  grad.addColorStop(1, rgba(VIOLET, 0))
  ctx.strokeStyle = grad
  ctx.lineCap = "round"
  ctx.lineWidth = 1.3
  ctx.beginPath()
  ctx.moveTo(sx, sy)
  ctx.quadraticCurveTo(mx, my, ex, ey)
  ctx.stroke()
  const side = new Path2D()
  const fine = new Path2D()
  const steps = 13
  for (let s = 1; s < steps; s += 1) {
    const u = s / steps + (rand() - 0.5) * 0.02
    const [px, py] = at(u)
    const base = dir(u)
    const flip = s % 2 ? 1 : -1
    const angle = base + flip * (0.72 + rand() * 0.2)
    const reach = length * (0.2 + rand() * 0.06) * (1 - u * 0.75)
    const qx = px + Math.cos(angle - flip * 0.25) * reach * 0.55
    const qy = py + Math.sin(angle - flip * 0.25) * reach * 0.55
    const tx = px + Math.cos(angle) * reach
    const ty = py + Math.sin(angle) * reach
    side.moveTo(px, py)
    side.quadraticCurveTo(qx, qy, tx, ty)
    for (let f = 1; f <= 2; f += 1) {
      const k = f / 3
      const fx = px + (qx - px) * k * 1.4
      const fy = py + (qy - py) * k * 1.4
      const fa = angle + flip * (0.6 + rand() * 0.3) * (f % 2 ? 1 : -1)
      const fl = reach * (0.22 + rand() * 0.12)
      fine.moveTo(fx, fy)
      fine.lineTo(fx + Math.cos(fa) * fl, fy + Math.sin(fa) * fl)
    }
  }
  ctx.lineWidth = 0.8
  ctx.strokeStyle = rgba(TEAL, 0.06 * scale)
  ctx.stroke(side)
  ctx.lineWidth = 0.5
  ctx.strokeStyle = rgba(BLUE, 0.04 * scale)
  ctx.stroke(fine)
}

function backdrop(w, h, ratio, small) {
  const c = document.createElement("canvas")
  const bw = w + MARGIN * 2
  const bh = h + MARGIN * 2
  c.width = Math.round(bw * ratio)
  c.height = Math.round(bh * ratio)
  const ctx = c.getContext("2d")
  ctx.setTransform(ratio, 0, 0, ratio, 0, 0)
  const big = Math.max(bw, bh)
  const glows = [
    [0.1, 0.02, 0.62, VIOLET, 0.2],
    [0.95, 0.3, 0.48, BLUE, 0.09],
    [0.55, 1.05, 0.55, TEAL, 0.07],
    [0.02, 0.9, 0.4, VIOLET, 0.1],
  ]
  for (const [gx, gy, size, color, alpha] of glows) {
    const g = ctx.createRadialGradient(gx * bw, gy * bh, 0, gx * bw, gy * bh, big * size)
    g.addColorStop(0, rgba(color, alpha))
    g.addColorStop(1, rgba(color, 0))
    ctx.fillStyle = g
    ctx.fillRect(0, 0, bw, bh)
  }
  const rand = seeded(20261221)
  veins(ctx, rand, -bw * 0.05, bh * 1.02, bw * 0.46, bh * 0.38, 0.12, 1)
  if (!small) veins(ctx, rand, bw * 1.04, -bh * 0.04, bw * 0.66, bh * 0.52, -0.1, 0.8)
  ctx.lineWidth = 0.7
  const shapes = small ? 3 : 6
  for (let i = 0; i < shapes; i += 1) {
    const cx = bw * (0.08 + rand() * 0.84)
    const cy = bh * (0.08 + rand() * 0.84)
    const r = (small ? 26 : 40) + rand() * (small ? 30 : 60)
    ctx.strokeStyle = rgba(TONES[i % 3], 0.045)
    ctx.beginPath()
    ring(0, 0, Math.PI / 6 + rand()).forEach(([x, y], k) => {
      if (k) ctx.lineTo(cx + x * r, cy + y * r)
      else ctx.moveTo(cx + x * r, cy + y * r)
    })
    ctx.closePath()
    ctx.stroke()
  }
  const dust = small ? 50 : 110
  for (let i = 0; i < dust; i += 1) {
    ctx.fillStyle = rgba(TONES[i % 3], 0.12 + rand() * 0.22)
    ctx.beginPath()
    ctx.arc(rand() * bw, rand() * bh, 0.4 + rand() * 0.8, 0, Math.PI * 2)
    ctx.fill()
  }
  return c
}

function startScene(canvas) {
  const ctx = canvas.getContext("2d")
  const still = window.matchMedia("(prefers-reduced-motion: reduce)")
  const glows = TONES.map(sprite)
  const spark = sprite([220, 250, 255])
  const state = { w: 0, h: 0, mx: 0, my: 0, px: 0, py: 0, frame: 0, last: 0, small: false, density: 1, ratio: 1 }
  let back = null
  let items = []

  function build() {
    const rand = seeded(7331)
    const area = state.w * state.h
    const count = Math.max(6, Math.min(state.small ? 9 : 20, Math.round(area / (state.small ? 42000 : 62000))))
    const cols = Math.ceil(Math.sqrt((count * state.w) / state.h))
    const rows = Math.ceil(count / cols)
    items = Array.from({ length: count }, (_, i) => {
      const depth = 0.45 + rand() * 0.55
      const shape = molecule(rand)
      const col = i % cols
      const row = Math.floor(i / cols)
      return {
        ...shape,
        depth,
        tone: Math.floor(rand() * 3),
        bx: ((col + 0.2 + rand() * 0.6) / cols) * state.w,
        by: ((row + 0.2 + rand() * 0.6) / rows) * state.h,
        vx: (rand() - 0.5) * 6 * depth,
        vy: (rand() - 0.5) * 4 * depth,
        rot: rand() * Math.PI * 2,
        spin: (rand() - 0.5) * 0.05,
        phase: rand() * Math.PI * 2,
        rank: rand(),
        a: 0,
        x: 0,
        y: 0,
        pts: shape.atoms.map(() => [0, 0]),
      }
    })
  }

  function resize() {
    state.w = window.innerWidth
    state.h = window.innerHeight
    state.small = state.w < 760
    state.ratio = Math.min(window.devicePixelRatio || 1, state.small ? 1.25 : 1.5)
    canvas.width = Math.round(state.w * state.ratio)
    canvas.height = Math.round(state.h * state.ratio)
    back = backdrop(state.w, state.h, state.ratio, state.small)
    build()
    items.forEach((m) => (m.a = m.rank < state.density ? 1 : 0))
    if (still.matches || document.hidden) draw(0)
  }

  function place(t) {
    const pad = state.small ? 120 : 220
    const spanX = state.w + pad * 2
    const spanY = state.h + pad * 2
    const bond = state.small ? 11 : 14
    for (const m of items) {
      const target = m.rank < state.density ? 1 : 0
      m.a += (target - m.a) * 0.025
      const drift = Math.sin(t * 0.07 + m.phase) * 14
      const x = ((((m.bx + t * m.vx + drift + pad) % spanX) + spanX) % spanX) - pad
      const y = ((((m.by + t * m.vy + Math.cos(t * 0.05 + m.phase) * 10 + pad) % spanY) + spanY) % spanY) - pad
      m.x = x + state.px * 26 * m.depth
      m.y = y + state.py * 18 * m.depth
      const angle = m.rot + t * m.spin
      const c = Math.cos(angle)
      const s = Math.sin(angle)
      const size = bond * (0.7 + m.depth * 0.6)
      m.atoms.forEach((p, i) => {
        m.pts[i][0] = m.x + (p.x * c - p.y * s) * size
        m.pts[i][1] = m.y + (p.x * s + p.y * c) * size
      })
    }
  }

  function interactions(t) {
    const reach = state.small ? 170 : 250
    ctx.lineWidth = 0.7
    for (let i = 0; i < items.length; i += 1) {
      const a = items[i]
      if (a.a < 0.02) continue
      const [ax, ay] = a.pts[a.core]
      for (let j = i + 1; j < items.length; j += 1) {
        const b = items[j]
        if (b.a < 0.02) continue
        const [bx, by] = b.pts[b.core]
        const dx = bx - ax
        const dy = by - ay
        const d = Math.hypot(dx, dy)
        if (d > reach || d < 1) continue
        const strength = (1 - d / reach) ** 1.4 * Math.min(a.a, b.a) * (a.depth + b.depth) * 0.5
        const bend = ((i + j) % 2 ? 1 : -1) * 0.18
        const cx = (ax + bx) / 2 - dy * bend
        const cy = (ay + by) / 2 + dx * bend
        const tone = TONES[(a.tone + b.tone) % 3]
        ctx.strokeStyle = rgba(tone, 0.2 * strength)
        ctx.setLineDash([2, 5])
        ctx.beginPath()
        ctx.moveTo(ax, ay)
        ctx.quadraticCurveTo(cx, cy, bx, by)
        ctx.stroke()
        if ((i * 7 + j * 3) % 3 === 0) continue
        const u = (t * (0.05 + ((i + j) % 4) * 0.012) + (i * 0.37 + j * 0.61)) % 1
        const v = 1 - u
        const px = v * v * ax + 2 * v * u * cx + u * u * bx
        const py = v * v * ay + 2 * v * u * cy + u * u * by
        const r = state.small ? 5 : 7
        ctx.globalAlpha = Math.sin(Math.PI * u) * strength * 0.9
        ctx.drawImage(spark, px - r, py - r, r * 2, r * 2)
        ctx.globalAlpha = 1
      }
    }
    ctx.setLineDash([])
  }

  function molecules(t) {
    for (const m of items) {
      if (m.a < 0.02) continue
      const color = TONES[m.tone]
      const alpha = m.a * m.depth
      const lines = new Path2D()
      const doubles = new Path2D()
      for (const [i, j, double] of m.bonds) {
        const [x1, y1] = m.pts[i]
        const [x2, y2] = m.pts[j]
        lines.moveTo(x1, y1)
        lines.lineTo(x2, y2)
        if (!double) continue
        const dx = x2 - x1
        const dy = y2 - y1
        const len = Math.hypot(dx, dy) || 1
        let nx = -dy / len
        let ny = dx / len
        if ((m.x - x1) * nx + (m.y - y1) * ny < 0) {
          nx = -nx
          ny = -ny
        }
        doubles.moveTo(x1 + nx * 3 + dx * 0.18, y1 + ny * 3 + dy * 0.18)
        doubles.lineTo(x2 + nx * 3 - dx * 0.18, y2 + ny * 3 - dy * 0.18)
      }
      ctx.lineWidth = 0.9
      ctx.strokeStyle = rgba(color, 0.26 * alpha)
      ctx.stroke(lines)
      ctx.lineWidth = 0.6
      ctx.strokeStyle = rgba(color, 0.16 * alpha)
      ctx.stroke(doubles)
      const dots = new Path2D()
      const radius = 1.1 + m.depth * 0.9
      m.pts.forEach(([x, y], i) => {
        if (i === m.core) return
        dots.moveTo(x + radius, y)
        dots.arc(x, y, m.atoms[i].role === "tip" ? radius * 1.25 : radius, 0, Math.PI * 2)
      })
      ctx.fillStyle = rgba(color, 0.42 * alpha)
      ctx.fill(dots)
      const [hx, hy] = m.pts[m.core]
      const pulse = 0.6 + 0.4 * Math.sin(t * 0.5 + m.phase)
      const halo = (state.small ? 12 : 16) * (0.7 + m.depth * 0.5)
      ctx.globalAlpha = 0.5 * alpha * pulse
      ctx.drawImage(glows[m.tone], hx - halo, hy - halo, halo * 2, halo * 2)
      ctx.globalAlpha = 1
      ctx.fillStyle = `rgba(236, 252, 255, ${0.55 * alpha})`
      ctx.beginPath()
      ctx.arc(hx, hy, radius * 1.15, 0, Math.PI * 2)
      ctx.fill()
    }
  }

  function draw(t) {
    state.px += (state.mx - state.px) * 0.04
    state.py += (state.my - state.py) * 0.04
    ctx.setTransform(state.ratio, 0, 0, state.ratio, 0, 0)
    ctx.globalCompositeOperation = "source-over"
    ctx.clearRect(0, 0, state.w, state.h)
    if (back) ctx.drawImage(back, -MARGIN + state.px * 10, -MARGIN + state.py * 8, state.w + MARGIN * 2, state.h + MARGIN * 2)
    place(t)
    ctx.globalCompositeOperation = "lighter"
    interactions(t)
    molecules(t)
  }

  function loop(now) {
    state.frame = requestAnimationFrame(loop)
    if (now - state.last < 1000 / (state.small ? 24 : 30)) return
    state.last = now
    draw(now / 1000)
  }

  function play() {
    cancelAnimationFrame(state.frame)
    if (still.matches || document.hidden) {
      draw(0)
      return
    }
    state.frame = requestAnimationFrame(loop)
  }

  let pending = 0
  window.addEventListener("resize", () => {
    clearTimeout(pending)
    pending = setTimeout(resize, 160)
  })
  if (window.matchMedia("(pointer: fine)").matches) {
    window.addEventListener(
      "pointermove",
      (event) => {
        state.mx = event.clientX / state.w - 0.5
        state.my = event.clientY / state.h - 0.5
      },
      { passive: true },
    )
  }
  document.addEventListener("visibilitychange", play)
  still.addEventListener("change", play)
  resize()
  play()

  return (density) => {
    state.density = density
    if (still.matches || document.hidden) {
      items.forEach((m) => (m.a = m.rank < density ? 1 : 0))
      draw(0)
    }
  }
}

export default function ({ data }) {
  let canvas = document.getElementById("bs-ambient")
  if (!canvas || !canvas.setDensity) {
    canvas?.remove()
    canvas = document.createElement("canvas")
    canvas.id = "bs-ambient"
    canvas.setAttribute("aria-hidden", "true")
    Object.assign(canvas.style, {
      position: "fixed",
      inset: "0",
      width: "100vw",
      height: "100vh",
      zIndex: "-1",
      pointerEvents: "none",
      transition: "opacity 1200ms ease",
      opacity: "0",
    })
    document.body.prepend(canvas)
    canvas.setDensity = startScene(canvas)
  }
  const [opacity, density] = PAGES[data?.mode] ?? PAGES.calm
  canvas.setDensity(density)
  requestAnimationFrame(() => {
    canvas.style.opacity = String(opacity)
  })
}
