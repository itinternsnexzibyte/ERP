import { useEffect, useRef } from 'react'

/* The landing page's own movement: two ribbons made of fine lines that turn slowly, like silk in the air.
   It is drawn only while it is on screen, and stands still for people who have switched motion off. */
const RIBBONS = [
  { rgb: '51,78,172', lines: 34, from: 0.62, to: 0.2, wide: 0.17, wave: 0.075, pace: 0.16, shift: 0 },
  { rgb: '112,150,209', lines: 30, from: 0.5, to: 0.86, wide: 0.15, wave: 0.085, pace: 0.12, shift: 2.4 },
]
export function Ribbons() {
  const ref = useRef<HTMLCanvasElement>(null)
  useEffect(() => {
    const el = ref.current!, g = el.getContext('2d')!, still = matchMedia('(prefers-reduced-motion: reduce)').matches
    let w = 0, h = 0, id = 0, seen = false
    const paint = (ms: number) => {
      const t = ms / 1000, tall = Math.min(h, w * 1.3) // on a phone the page is long and narrow: keep the ribbons lying down
      g.clearRect(0, 0, w, h)
      for (const r of RIBBONS) for (let i = 0; i < r.lines; i++) {
        const k = i / (r.lines - 1), edge = Math.sin(k * Math.PI)
        const tint = g.createLinearGradient(0, 0, w, 0)
        for (const [at, a] of [[0, 0.1], [0.3, 0.34], [0.7, 0.5], [1, 0.14]]) tint.addColorStop(at, `rgba(${r.rgb},${(a * (0.35 + edge * 0.65)).toFixed(3)})`)
        g.strokeStyle = tint; g.lineWidth = 1.1; g.beginPath()
        for (let x = -20; x <= w + 20; x += 16) {
          const u = x / w, a = t * r.pace + r.shift
          const mid = r.from + (r.to - r.from) * u + Math.sin(u * 4.4 + a * 2) * r.wave + Math.sin(u * 8.2 - a * 1.3) * r.wave * 0.35
          const turn = Math.cos(u * 3.6 + a * 1.7) // the ribbon narrows to an edge and opens again as it turns
          const y = (r.from + r.to) / 2 * h + (mid - (r.from + r.to) / 2 + (k - 0.5) * r.wide * turn) * tall
          if (x < 0) g.moveTo(x, y); else g.lineTo(x, y)
        }
        g.stroke()
      }
    }
    const frame = (ms: number) => { paint(ms); id = seen && !still ? requestAnimationFrame(frame) : 0 }
    const size = new ResizeObserver(() => { const d = Math.min(devicePixelRatio || 1, 2); w = el.clientWidth; h = el.clientHeight; el.width = w * d; el.height = h * d; g.setTransform(d, 0, 0, d, 0, 0); paint(performance.now()) })
    const watch = new IntersectionObserver(([e]) => { seen = e.isIntersecting; if (seen && !id) id = requestAnimationFrame(frame) })
    size.observe(el); watch.observe(el)
    return () => { size.disconnect(); watch.disconnect(); cancelAnimationFrame(id); seen = false }
  }, [])
  return <canvas ref={ref} aria-hidden className="pointer-events-none absolute inset-0 -z-10 size-full" />
}
