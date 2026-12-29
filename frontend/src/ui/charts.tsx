import { motion, useReducedMotion } from 'motion/react'
import { Table2, X } from 'lucide-react'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { useNavigate } from 'react-router-dom'
import { month, qty, short, shortDay, words } from '@/lib/format'
import { cx, ease, Panel, Empty } from './kit'

/* One measure per axis, thin marks, text in text inks, a tooltip on every mark, and a table behind every chart. */
/* Pastel fills; every mark also has its label or a table, so colour never carries the meaning alone. */
export const SERIES = ['var(--sales)', 'var(--inventory)', 'var(--purchase)', ...['sales', 'inventory', 'purchase'].map((x) => `color-mix(in oklab, var(--${x}) 62%, var(--ink))`)]
type P = { label: string; value: number; link?: string; [k: string]: any }
const label = (s: string) => (/^\d{4}-\d{2}$/.test(s) ? month(s) : /^\d{4}-\d{2}-\d{2}$/.test(s) ? shortDay(s) : s.includes('_') || /^[a-z]/.test(s) ? words(s) : s)

function useWidth() {
  const ref = useRef<HTMLDivElement>(null), [w, set] = useState(0)
  useEffect(() => { const o = new ResizeObserver(([e]) => set(e.contentRect.width)); if (ref.current) o.observe(ref.current); return () => o.disconnect() }, [])
  return [ref, w] as const
}
const nice = (max: number) => { if (max <= 0) return [0, 1]; const raw = max / 3, p = 10 ** Math.floor(Math.log10(raw)), s = [1, 2, 2.5, 5, 10].map((x) => x * p).find((x) => x >= raw)!; const out = []; for (let v = 0; v < max + s * 0.999; v += s) out.push(v); return out }
const Tip = ({ x, y, w, children }: { x: number; y: number; w: number; children: ReactNode }) => (
  <motion.div initial={{ opacity: 0, scale: 0.94 }} animate={{ opacity: 1, scale: 1 }} transition={{ duration: 0.14 }} className="pointer-events-none absolute z-20 rounded-xl px-3 py-2 text-[13px] whitespace-nowrap" style={{ left: Math.min(Math.max(x, 74), Math.max(w - 74, 74)), top: y, translate: '-50% -112%', background: 'var(--ink)', color: 'var(--bg)', boxShadow: 'var(--shadow-lg)' }}>{children}</motion.div>
)

/** Card that holds a chart and can show the same numbers as a table. */
export function ChartCard({ title, side, data, cols, children, className, i }: { title: string; side?: ReactNode; data: P[]; cols: [string, string, (v: any) => string][]; children: ReactNode; className?: string; i?: number }) {
  const [table, set] = useState(false)
  const none = !data.length || data.every((d) => cols.every(([k]) => !Number(d[k])))
  return (
    <Panel title={title} i={i} className={className} side={<>{side}{!none && <button className="icon-btn !size-8" onClick={() => set(!table)} aria-pressed={table} aria-label={table ? 'Show the chart' : 'Show as a table'} title={table ? 'Show the chart' : 'Show as a table'}>{table ? <X size={16} /> : <Table2 size={16} />}</button>}</>}>
      <div className="flex-1 px-[18px] pt-1 pb-[18px]">
        {none ? <Empty title="No figures yet" icon="bar-chart">They appear as soon as work is posted.</Empty> : table ? (
          <div className="max-h-[270px] overflow-auto"><table className="grid-table"><thead><tr><th>Item</th>{cols.map((c) => <th key={c[0]} className="r">{c[1]}</th>)}</tr></thead><tbody>{data.map((d, n) => <tr key={n}><td>{label(d.label)}</td>{cols.map((c) => <td key={c[0]} className="r">{c[2](d[c[0]])}</td>)}</tr>)}</tbody></table></div>
        ) : children}
      </div>
    </Panel>
  )
}
export const Legend = ({ items }: { items: [string, string][] }) => <div className="mb-2 flex flex-wrap gap-x-4 gap-y-1 text-[13px] font-medium soft">{items.map(([n, c]) => <span key={n} className="inline-flex items-center gap-2"><i className="h-2.5 w-2.5 rounded-[3px]" style={{ background: c }} />{n}</span>)}</div>

/** Trend over time. One or two series on the same axis. */
export function Trend({ data, keys = [['value', 'var(--tone)', '']], fmt = short, h = 226 }: { data: P[]; keys?: [string, string, string][]; fmt?: (v: any) => string; h?: number }) {
  const [ref, w] = useWidth(), [at, setAt] = useState<number | null>(null), still = useReducedMotion()
  const L = 52, R = 10, T = 12, B = 26
  const top = nice(Math.max(...data.flatMap((d) => keys.map(([k]) => Number(d[k])))))
  const max = top[top.length - 1] || 1, iw = Math.max(w - L - R, 1), ih = h - T - B
  const x = (i: number) => L + (data.length === 1 ? iw / 2 : (i / (data.length - 1)) * iw), y = (v: number) => T + ih - (Number(v) / max) * ih
  const path = (k: string) => data.map((d, i) => { if (!i) return `M${x(0)},${y(d[k])}`; const a = x(i - 1), b = x(i), m = (a + b) / 2; return `C${m},${y(data[i - 1][k])} ${m},${y(d[k])} ${b},${y(d[k])}` }).join('')
  const every = Math.max(1, Math.ceil(data.length / Math.max(2, Math.floor(iw / 62))))
  const move = (cx0: number) => { const r = ref.current!.getBoundingClientRect(); setAt(Math.max(0, Math.min(data.length - 1, Math.round(((cx0 - r.left - L) / iw) * (data.length - 1))))) }
  return (
    <div ref={ref} className="relative outline-offset-4" style={{ height: h }} tabIndex={0} role="img" aria-label={`Trend: ${data.map((d) => `${label(d.label)} ${keys.map(([k]) => fmt(d[k])).join(' and ')}`).slice(-6).join(', ')}`}
      onPointerMove={(e) => move(e.clientX)} onPointerDown={(e) => move(e.clientX)} onPointerLeave={() => setAt(null)} onBlur={() => setAt(null)}
      onKeyDown={(e) => { if (e.key === 'ArrowRight') setAt((a) => Math.min(data.length - 1, (a ?? -1) + 1)); if (e.key === 'ArrowLeft') setAt((a) => Math.max(0, (a ?? data.length) - 1)) }}>
      {w > 0 && (
        <svg width={w} height={h} className="block overflow-visible">
          {top.map((v) => <g key={v}><line x1={L} x2={w - R} y1={y(v)} y2={y(v)} stroke="var(--rule)" /><text x={L - 9} y={y(v) + 4} textAnchor="end" fontSize="12" fill="var(--faint)" className="num">{fmt(v)}</text></g>)}
          {data.map((d, i) => (i % every === (data.length - 1) % every) && <text key={i} x={x(i)} y={h - 6} textAnchor={i === data.length - 1 ? 'end' : i === 0 ? 'start' : 'middle'} fontSize="12" fill="var(--faint)">{label(d.label)}</text>)}
          {keys.map(([k, c]) => (
            <g key={k}>
              {keys.length === 1 && <motion.path d={`${path(k)}L${x(data.length - 1)},${T + ih}L${x(0)},${T + ih}Z`} fill={c} initial={{ opacity: 0 }} animate={{ opacity: 0.14 }} transition={{ delay: still ? 0 : 0.5, duration: 0.6 }} />}
              <motion.path d={path(k)} fill="none" stroke={c} strokeWidth={2.5} strokeLinecap="round" initial={still ? false : { pathLength: 0 }} animate={{ pathLength: 1 }} transition={{ duration: 1.1, ease }} />
              {at === null && <motion.circle initial={still ? false : { opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: 0.9 }} cx={x(data.length - 1)} cy={y(data[data.length - 1][k])} r={4.5} fill={c} stroke="var(--card)" strokeWidth={2} />}
            </g>
          ))}
          {at !== null && <g><line x1={x(at)} x2={x(at)} y1={T} y2={T + ih} stroke="var(--rule-strong)" />{keys.map(([k, c]) => <circle key={k} cx={x(at)} cy={y(data[at][k])} r={5.5} fill={c} stroke="var(--card)" strokeWidth={2} />)}</g>}
        </svg>
      )}
      {at !== null && data[at] && <Tip x={x(at)} y={Math.min(...keys.map(([k]) => y(data[at][k])))} w={w}><div className="opacity-70">{label(data[at].label)}</div>{keys.map(([k, c, n]) => <div key={k} className="num font-bold">{n && <i className="mr-1.5 inline-block size-2 rounded-sm" style={{ background: c }} />}{fmt(data[at][k])}{n && <span className="ml-1 font-normal opacity-70">{n}</span>}</div>)}</Tip>}
    </div>
  )
}

/** Ranked horizontal bars. Click a bar to open its records. */
export function Bars({ data, fmt = short, color = 'var(--line)', max }: { data: P[]; fmt?: (v: any) => string; color?: string; max?: number }) {
  const go = useNavigate(), top = max ?? Math.max(...data.map((d) => Number(d.value)), 1)
  return (
    <ol className="grid gap-[11px]">
      {data.map((d, i) => {
        const inner = <><span className="flex justify-between gap-3 text-[13.5px]"><span className="truncate font-medium" title={label(d.label)}>{label(d.label)}</span><span className="num shrink-0 font-bold">{fmt(d.value)}</span></span>
          <span className="mt-1 block h-[9px] rounded-r-[4px]" style={{ background: 'var(--mute-bg)' }}><motion.span className="block h-full rounded-r-[4px]" style={{ background: color, opacity: d.dim ? 0.45 : 1 }} initial={{ width: 0 }} animate={{ width: `${Math.max((Number(d.value) / top) * 100, Number(d.value) ? 1.2 : 0)}%` }} transition={{ duration: 0.8, ease, delay: i * 0.05 }} /></span></>
        return <li key={d.label + i} title={`${label(d.label)}: ${fmt(d.value)}`}>{d.link ? <button className="group block w-full text-left transition-transform hover:translate-x-1" onClick={() => go(d.link!)}>{inner}</button> : inner}</li>
      })}
    </ol>
  )
}

/** Vertical columns, for ageing buckets and similar short ordered sets. */
export function Columns({ data, fmt = short, h = 226, color = () => 'var(--line)' }: { data: P[]; fmt?: (v: any) => string; h?: number; color?: (i: number) => string }) {
  const go = useNavigate(), max = Math.max(...data.map((d) => Number(d.value)), 1)
  return (
    <div className="flex items-end gap-2 sm:gap-4" style={{ height: h }}>
      {data.map((d, i) => (
        <button key={d.label} className="group flex h-full flex-1 flex-col items-center justify-end gap-1.5" onClick={() => d.link && go(d.link)} disabled={!d.link} title={`${label(d.label)}: ${fmt(d.value)}`}>
          <span className="num text-[13px] font-bold">{fmt(d.value)}</span>
          <motion.span className="block w-full max-w-[52px] rounded-t-[5px] transition-[filter] group-hover:brightness-110" style={{ background: color(i) }} initial={{ height: 0 }} animate={{ height: `${Math.max((Number(d.value) / max) * 72, 1)}%` }} transition={{ duration: 0.8, ease, delay: i * 0.06 }} />
          <span className="text-[12.5px] soft">{label(d.label)}</span>
        </button>
      ))}
    </div>
  )
}

/** Funnel as a tapering line: each step keeps its share of the first. */
export function Funnel({ data }: { data: P[] }) {
  const go = useNavigate(), first = Math.max(Number(data[0]?.value), 1)
  return (
    <ol className="grid gap-1.5">
      {data.map((d, i) => {
        const share = Number(d.value) / first, prev = i ? Number(data[i - 1].value) : 0
        return (
          <li key={d.label}>
            <button onClick={() => d.link && go(d.link)} className="group grid w-full grid-cols-[92px_1fr_auto] items-center gap-3 text-left" title={i && prev ? `${Math.round((Number(d.value) / prev) * 100)}% of ${label(data[i - 1].label).toLowerCase()}` : undefined}>
              <span className="text-[13.5px] font-medium">{label(d.label)}</span>
              <span className="flex h-8 justify-center"><motion.span className="h-full rounded-[5px] transition-[filter] group-hover:brightness-110" style={{ background: `color-mix(in oklab, var(--line) ${100 - i * 9}%, var(--deep))` }} initial={{ width: 0 }} animate={{ width: `${Math.max(share * 100, 1)}%` }} transition={{ duration: 0.8, ease, delay: i * 0.07 }} /></span>
              <span className="num w-20 text-right"><b>{qty(d.value)}</b> <span className="faint text-[12.5px]">{Math.round(share * 100)}%</span></span>
            </button>
          </li>
        )
      })}
    </ol>
  )
}

/** Parts of a whole for each row, with a gap between parts. */
export function Stacked({ data, parts, fmt = (v: any) => qty(v) }: { data: P[]; parts: [string, string, string][]; fmt?: (v: any) => string }) {
  const go = useNavigate(), max = Math.max(...data.map((d) => parts.reduce((a, [k]) => a + Number(d[k]), 0)), 1)
  return (
    <div>
      <Legend items={parts.map(([, n, c]) => [n, c])} />
      <ol className="grid gap-3.5">
        {data.map((d) => {
          const sum = parts.reduce((a, [k]) => a + Number(d[k]), 0)
          return (
            <li key={d.label}>
              <button className="block w-full text-left" onClick={() => d.link && go(d.link)}>
                <span className="flex justify-between text-[13.5px]"><span className="font-medium">{d.label}</span><b className="num">{fmt(sum)}</b></span>
                <span className="mt-1 flex h-4 gap-[2px]" style={{ width: `${(sum / max) * 100}%` }}>{parts.map(([k, n, c], i) => Number(d[k]) > 0 && <motion.span key={k} title={`${n}: ${fmt(d[k])}`} className={cx('h-full', i === parts.length - 1 && 'rounded-r-[4px]')} style={{ background: c, flexGrow: Number(d[k]), minWidth: 3 }} initial={{ scaleX: 0 }} animate={{ scaleX: 1 }} transition={{ duration: 0.6, ease, delay: i * 0.08 }} />)}</span>
              </button>
            </li>
          )
        })}
      </ol>
    </div>
  )
}
export function Ring({ pct, size = 74, children, color = 'var(--line)' }: { pct: number; size?: number; children?: ReactNode; color?: string }) {
  const r = size / 2 - 5, c = 2 * Math.PI * r
  return (
    <span className="relative grid shrink-0 place-items-center" style={{ width: size, height: size }}>
      <svg width={size} height={size} className="absolute -rotate-90"><circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="var(--mute-bg)" strokeWidth="8" /><motion.circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke={color} strokeWidth="8" strokeLinecap="round" strokeDasharray={c} initial={{ strokeDashoffset: c }} animate={{ strokeDashoffset: c * (1 - Math.min(Math.max(pct, 0), 100) / 100) }} transition={{ duration: 1, ease }} /></svg>
      <span className="num relative text-[13.5px] font-bold">{children ?? `${Math.round(pct)}%`}</span>
    </span>
  )
}
