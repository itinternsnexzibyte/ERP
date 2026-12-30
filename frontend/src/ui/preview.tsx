import { animate, AnimatePresence, motion, useMotionValue, useReducedMotion, useSpring } from 'motion/react'
import { useEffect, useRef, useState } from 'react'
import { Icon } from '@/ui/icons'

/* The landing page's picture of the ERP at work. Every two seconds one department posts something, and the figures it changes move with it.
   The figures are examples and are labelled so. */
const EVENTS = [
  { at: 'sales', icon: 'trending-up', who: 'Sales', text: 'Order confirmed', value: '₹5,310' },
  { at: 'stock', icon: 'boxes', who: 'Inventory', text: '5 pieces received', value: '+5' },
  { at: 'wait', icon: 'badge-check', who: 'Purchase', text: 'Supplier order approved', value: '₹2,950' },
  { at: 'cash', icon: 'landmark', who: 'Accounts', text: 'Invoice paid', value: '₹5,310' },
]
const LAST = 40, N = 9, W = 420, H = 150
const inr = (n: number) => '₹' + Math.round(n).toLocaleString('en-IN')
const level = (i: number) => 24 + i * 6.5 + [0, 9, -5, 6, -8, 11, 2][i % 7]
/** A window of nine points that slides forward with every sale. */
const curve = (s: number) => {
  const v = Array.from({ length: N }, (_, i) => level(s + i)), lo = Math.min(...v) - 8, hi = Math.max(...v) + 6
  const p = v.map((y, i) => [i * (W / (N - 1)), H - ((y - lo) / (hi - lo)) * H])
  const line = p.slice(1).reduce((d, [x, y], i) => { const [a, b] = p[i], m = (a + x) / 2; return `${d}C${m.toFixed(1)} ${b.toFixed(1)} ${m.toFixed(1)} ${y.toFixed(1)} ${x.toFixed(1)} ${y.toFixed(1)}` }, `M0 ${p[0][1].toFixed(1)}`)
  return { line, end: p[N - 1][1] }
}
function Count({ to, as = inr }: { to: number; as?: (n: number) => string }) {
  const ref = useRef<HTMLSpanElement>(null), was = useRef(to), still = useReducedMotion()
  useEffect(() => { const c = animate(was.current, to, { duration: still ? 0 : 0.9, ease: 'easeOut', onUpdate: (n) => { was.current = n; if (ref.current) ref.current.textContent = as(n) } }); return () => c.stop() }, [to]) // eslint-disable-line react-hooks/exhaustive-deps
  return <span ref={ref} className="num">{as(was.current)}</span>
}
const GLASS = { background: 'linear-gradient(150deg, rgb(255 255 255 / .24), rgb(255 255 255 / .07) 55%, rgb(255 255 255 / .15))', borderColor: 'rgb(255 255 255 / .28)', boxShadow: 'inset 0 1px 0 rgb(255 255 255 / .45)' }

export function Preview() {
  const still = useReducedMotion(), [t, setT] = useState(3)
  useEffect(() => { if (still) return; const id = setInterval(() => { if (!document.hidden) setT((x) => (x >= LAST ? 3 : x + 1)) }, 2000); return () => clearInterval(id) }, [still])
  const x = useMotionValue(-9), y = useMotionValue(5), ry = useSpring(x, { stiffness: 90, damping: 16 }), rx = useSpring(y, { stiffness: 90, damping: 16 })
  const done = (k: number) => Math.floor((t - k) / 4) + 1  // how often event k has happened so far
  const now = EVENTS[t % 4], sold = done(0), { line, end } = curve(sold)
  const tiles = [['stock', 'Stock on hand', <Count key="a" to={240 + done(1) * 5 - done(3) * 5} as={(n) => `${Math.round(n)}`} />], ['wait', 'Waiting for approval', <Count key="b" to={12 - done(2)} as={(n) => `${Math.round(n)}`} />], ['cash', 'Collected today', <Count key="c" to={26550 + done(3) * 5310} />]] as const
  return (
    <div className="relative [perspective:1400px]" role="img" aria-label="A moving example of the ERP: an order is confirmed, goods arrive, a purchase is approved and an invoice is paid, and the figures change each time."
      onPointerMove={(e) => { if (still || e.pointerType !== 'mouse') return; const b = e.currentTarget.getBoundingClientRect(); x.set(((e.clientX - b.left) / b.width - 0.5) * 16); y.set((0.5 - (e.clientY - b.top) / b.height) * 12) }} onPointerLeave={() => { x.set(-9); y.set(5) }}>
      <motion.div aria-hidden className="rounded-[26px] border p-3 text-left sm:p-4" style={{ ...GLASS, rotateX: still ? 0 : rx, rotateY: still ? 0 : ry, transformStyle: 'preserve-3d', boxShadow: 'inset 0 1px 0 rgb(255 255 255 / .55), 0 50px 90px -30px rgb(28 16 22 / .8)' }}>
        <div className="flex items-center gap-2 px-1.5 pb-3"><i className="size-2.5 rounded-full bg-white/40" /><i className="size-2.5 rounded-full bg-white/25" /><i className="size-2.5 rounded-full bg-white/25" /><span className="ml-2 font-semibold whitespace-nowrap">Overview</span><span className="ml-auto whitespace-nowrap rounded-full bg-white/15 px-2.5 py-0.5 text-[13px]">Example figures</span></div>
        <div className="overflow-hidden rounded-2xl border" style={GLASS}>
          <div className="flex items-end justify-between gap-3 px-4 pt-3.5"><span><span className="block text-[14px] text-[#f1d6dc]">Sales today</span><b className="display block text-[clamp(28px,3vw,40px)] leading-tight"><Count to={38700 + sold * 4500} /></b></span>
            <AnimatePresence mode="popLayout">{now.at === 'sales' && <motion.span key={t} initial={{ opacity: 0, y: 16, scale: 0.7 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0, y: -14 }} className="num mb-2 rounded-full bg-[#fff6f8] px-3 py-1 text-[14px] font-bold text-[#2a1f25]">+₹4,500</motion.span>}</AnimatePresence></div>
          <svg viewBox={`0 -14 ${W} ${H + 14}`} className="mt-1 block h-[clamp(96px,11vw,150px)] w-full" preserveAspectRatio="none">
            <defs><linearGradient id="pv" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#f1d6dc" stopOpacity=".6" /><stop offset="1" stopColor="#f1d6dc" stopOpacity="0" /></linearGradient></defs>
            {[0.25, 0.5, 0.75].map((g) => <path key={g} d={`M0 ${H * g}H${W}`} stroke="#fff" strokeOpacity=".13" vectorEffect="non-scaling-stroke" />)}
            <motion.path initial={false} animate={{ d: `${line}L${W} ${H}L0 ${H}Z` }} transition={{ duration: 0.9, ease: [0.22, 1, 0.36, 1] }} fill="url(#pv)" />
            <motion.path initial={false} animate={{ d: line }} transition={{ duration: 0.9, ease: [0.22, 1, 0.36, 1] }} fill="none" stroke="#fff6f8" strokeWidth="3.5" vectorEffect="non-scaling-stroke" style={{ filter: 'drop-shadow(0 0 8px #f1d6dc)' }} />
            <motion.path initial={false} animate={{ d: `M0 ${end.toFixed(1)}H${W}` }} transition={{ duration: 0.9 }} stroke="#f1d6dc" strokeDasharray="4 5" strokeOpacity=".6" vectorEffect="non-scaling-stroke" />
          </svg>
        </div>
        <div className="mt-3 grid grid-cols-3 gap-2 sm:gap-3">{tiles.map(([k, name, v]) => { const on = now.at === k; return <motion.div key={k} animate={{ y: on ? -6 : 0, backgroundColor: on ? 'rgba(255,246,248,1)' : 'rgba(255,255,255,.12)', color: on ? '#2a1f25' : '#fff6f8' }} transition={{ type: 'spring', stiffness: 260, damping: 20 }} className="flex flex-col justify-between rounded-2xl border border-white/25 p-3"><span className="text-[13px] leading-tight sm:text-[14px]">{name}</span><b className="display mt-1.5 block text-[clamp(18px,1.9vw,26px)] leading-tight">{v}</b></motion.div> })}</div>
        <ul className="relative mt-3 grid h-[168px] content-start gap-2 overflow-hidden"><AnimatePresence initial={false} mode="popLayout">{[t, t - 1, t - 2].map((n) => { const e = EVENTS[((n % 4) + 4) % 4]; return (
          <motion.li key={n} layout initial={{ opacity: 0, y: -46, scale: 0.94 }} animate={{ opacity: n === t ? 1 : 0.78, y: 0, scale: 1 }} exit={{ opacity: 0, y: 30 }} transition={{ type: 'spring', stiffness: 240, damping: 24 }} className="flex h-[50px] items-center gap-3 rounded-2xl border px-3" style={GLASS}>
            <span className="grid size-8 shrink-0 place-items-center rounded-xl bg-[#fff6f8] text-[#7a4b57]"><Icon name={e.icon} size={17} /></span><span className="min-w-0 flex-1 truncate"><b className="font-semibold">{e.who}</b> <span className="text-[#f1d6dc]">{e.text}</span></span><b className="num shrink-0 text-[15px]">{e.value}</b></motion.li>) })}</AnimatePresence></ul>
      </motion.div>
    </div>
  )
}
