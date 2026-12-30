import { useEffect, useRef } from 'react'

/* The movement behind every page: two ribbons made of fine lines that turn slowly, like silk in the air.
   It is drawn only while it is on screen, and stands still for people who have switched motion off. */
const RIBBONS = [
  { rgb: '122,75,87', lines: 34, from: 0.62, to: 0.2, wide: 0.17, wave: 0.075, pace: 0.16, shift: 0 },
  { rgb: '208,140,155', lines: 30, from: 0.5, to: 0.86, wide: 0.15, wave: 0.085, pace: 0.12, shift: 2.4 },
]
const DARK = ['196,154,165', '208,140,155']
export function Ribbons({ quiet }: { quiet?: boolean }) {
  const ref = useRef<HTMLCanvasElement>(null)
  useEffect(() => {
    const el = ref.current!, g = el.getContext('2d')!, still = matchMedia('(prefers-reduced-motion: reduce)').matches
    let w = 0, h = 0, id = 0, seen = false, last = 0
    const paint = (ms: number) => {
      const t = ms / 1000, tall = Math.min(h, w * 1.3), step = quiet ? 26 : 16, dark = el.closest<HTMLElement>('[data-theme]')?.dataset.theme === 'dark', soft = quiet ? 0.8 : 1 // on a phone the page is long and narrow: keep the ribbons lying down
      g.clearRect(0, 0, w, h)
      for (const [n, r] of RIBBONS.entries()) {
        const lines = quiet ? r.lines / 2 : r.lines, tint = g.createLinearGradient(0, 0, w, 0)
        for (const [at, a] of [[0, 0.1], [0.3, 0.34], [0.7, 0.5], [1, 0.14]]) tint.addColorStop(at, `rgba(${dark ? DARK[n] : r.rgb},${a})`)
        g.strokeStyle = tint; g.lineWidth = quiet ? 1.8 : 1.1
        for (let i = 0; i < lines; i++) {
        const k = i / (lines - 1), edge = Math.sin(k * Math.PI)
          g.globalAlpha = soft * (0.35 + edge * 0.65); g.beginPath()
        for (let x = -20; x <= w + 20; x += step) {
          const u = x / w, a = t * r.pace + r.shift
          const mid = r.from + (r.to - r.from) * u + Math.sin(u * 4.4 + a * 2) * r.wave + Math.sin(u * 8.2 - a * 1.3) * r.wave * 0.35
          const turn = Math.cos(u * 3.6 + a * 1.7) // the ribbon narrows to an edge and opens again as it turns
          const y = (r.from + r.to) / 2 * h + (mid - (r.from + r.to) / 2 + (k - 0.5) * r.wide * turn) * tall
          if (x < 0) g.moveTo(x, y); else g.lineTo(x, y)
        }
        g.stroke()
        }
      }
    }
    const frame = (ms: number) => { if (ms - last > (quiet ? 45 : 32)) { last = ms; paint(ms) } id = seen && !still ? requestAnimationFrame(frame) : 0 }
    const size = new ResizeObserver(() => { const d = Math.min(devicePixelRatio || 1, 2) * (quiet ? 0.5 : 1); w = el.clientWidth; h = el.clientHeight; el.width = w * d; el.height = h * d; g.setTransform(d, 0, 0, d, 0, 0); paint(performance.now()) })
    const watch = new IntersectionObserver(([e]) => { seen = e.isIntersecting; if (seen && !id) id = requestAnimationFrame(frame) })
    const theme = new MutationObserver(() => paint(performance.now()))
    theme.observe(document.documentElement, { attributeFilter: ['data-theme'] }); size.observe(el); watch.observe(el)
    return () => { size.disconnect(); theme.disconnect(); watch.disconnect(); cancelAnimationFrame(id); seen = false }
  }, [])
  return <canvas ref={ref} aria-hidden className="no-print pointer-events-none absolute inset-0 -z-10 size-full" />
}
