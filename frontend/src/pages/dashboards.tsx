import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { motion } from 'motion/react'
import { ArrowDownRight, ArrowUpRight, Check, ChevronRight } from 'lucide-react'
import { useContext, useMemo, type ReactNode } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { api, qs } from '@/lib/api'
import { ago, money, qty, short, words } from '@/lib/format'
import { tidy, useDesk } from '@/lib/own'
import { useMe } from '@/lib/session'
import { Bars, ChartCard, Columns, Legend, Trend } from '@/ui/charts'
import { Icon } from '@/ui/icons'
import { Avatar, Btn, Count, cx, Failed, Loading, Only, Page, Panel, Rise, Segmented, Tag } from '@/ui/kit'
import { FormBtn, GoBtn } from './lists'

const rs = (v: any) => short(v), n = (v: any) => qty(v)
const PERIODS: [string, string][] = [['today', 'Today'], ['week', 'Week'], ['month', 'Month'], ['quarter', 'Quarter'], ['year', 'Year']]
export function useDash(key: string, more: string[] = []) {
  const [sp, set] = useSearchParams(), period = sp.get('period') ?? 'month', me = useMe(), pick = more.filter((k) => sp.get(k)).map((k) => `&${k}=${sp.get(k)}`).join('')
  const q = useQuery({ queryKey: ['dash', key, period, me.company.id, pick], queryFn: () => api(`/dashboards/${key}${qs({ period })}${pick}`), placeholderData: keepPreviousData, refetchInterval: 120_000 })
  const { own } = useDesk(), d = useMemo(() => q.data && tidy(q.data, own), [q.data, own])
  return { ...q, d, picker: <Segmented value={period} items={PERIODS} onChange={(p) => set((s) => { s.set('period', p); return s }, { replace: true })} /> }
}
const live = (s: any[] = []) => { const i = s.findIndex((x) => Object.entries(x).some(([k, v]) => k !== 'label' && Number(v))); return i < 0 ? s : s.slice(Math.max(0, Math.min(i, s.length - 4))) }
const show = (k: any) => (k.kind === 'money' ? rs : n)

/** Figures at the top. The first carries the page; each one opens exactly the records behind it. */
export function Kpis({ items, lead = 1 }: { items: any[]; lead?: number }) {
  const only = useContext(Only), go = useNavigate(), head = items.slice(0, lead), rest = items.slice(lead)
  if (only) return null
  return (
    <div className="grid gap-4 xl:grid-cols-[330px_minmax(0,1fr)]">
      {head.map((k) => (
        <Rise key={k.key}><button disabled={!k.link} onClick={() => k.link && go(k.link)} className="group shine relative flex h-full min-h-[168px] w-full flex-col justify-between overflow-hidden rounded-[20px] p-5 text-left text-(--on-line) polish">
          <span className="relative flex items-center gap-2 text-[15px] font-semibold"><Icon name={k.icon} size={19} />{k.label}</span>
          <span className="relative"><span className="display block text-[42px]" title={k.kind === 'money' ? money(k.value) : undefined}>{k.value === null || k.value === undefined ? 'None' : <Count value={Number(k.value)} format={show(k)} />}</span><Delta k={k} light /></span>
        </button></Rise>
      ))}
      <div className="card grid grid-cols-2 overflow-hidden md:grid-cols-3 lg:grid-cols-4" style={{ gap: 1 }}>
        {rest.map((k, i) => (
          <motion.button key={k.key} initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: 0.06 + i * 0.035 }} disabled={!k.link} onClick={() => k.link && go(k.link)} title={k.kind === 'money' ? money(k.value) : undefined} className="group relative flex flex-col items-start gap-1 px-4 py-3.5 text-left" style={{ boxShadow: '1px 1px 0 var(--rule)' }}>
            <span className="absolute inset-x-0 bottom-0 h-[3px] origin-left scale-x-0 transition-transform duration-300 group-hover:scale-x-100" style={{ background: 'var(--line)' }} />
            <span className="soft flex w-full items-center gap-1.5 text-[13.5px] font-medium"><span className="transition-transform duration-300 group-hover:-rotate-6 group-hover:scale-110" style={{ color: k.tone ? `var(--${k.tone})` : 'var(--tone)' }}><Icon name={k.icon} size={16} /></span><span className="truncate">{k.label}</span></span>
            <span className="display num text-[24px]" style={k.tone && Number(k.value) ? { color: `var(--${k.tone})` } : undefined}>{k.value === null || k.value === undefined ? 'None' : <Count value={Number(k.value)} format={show(k)} />}</span><Delta k={k} />
          </motion.button>
        ))}
      </div>
    </div>
  )
}
const Delta = ({ k, light }: { k: any; light?: boolean }) => k.delta !== null && k.delta !== undefined
  ? <span className="num inline-flex items-center gap-1 text-[13px] font-semibold" style={{ color: light ? 'inherit' : k.delta >= 0 ? 'var(--good)' : 'var(--bad)' }}>{k.delta >= 0 ? <ArrowUpRight size={15} /> : <ArrowDownRight size={15} />}{Math.abs(k.delta).toFixed(0)}% <span className="font-normal opacity-75">{light ? 'on the period before' : 'vs before'}</span></span>
  : k.hint ? <span className={cx('text-[13px]', light ? 'opacity-75' : 'faint')}>{k.hint}</span> : null

export const All = ({ to }: { to: string }) => <Link to={to} className="linkish inline-flex items-center text-[13.5px]">See all<ChevronRight size={15} /></Link>
/** Compact list of records for a dashboard card. */
export function Items({ rows: all, to: more, icon, empty = 'Nothing waiting.' }: { rows: { id: any; a: ReactNode; b?: ReactNode; c?: ReactNode; s?: string; link: string }[]; to?: string; icon?: string; empty?: string }) {
  const go = useNavigate(), { own } = useDesk(), to = (more && own(more)) || undefined, rows = all.map((r) => ({ ...r, link: r.link && own(r.link) }))
  if (!rows.length) return <p className="soft flex items-center gap-2 px-[18px] pt-2 pb-5"><Icon name={icon ?? 'check'} size={17} />{empty}</p>
  return <ul className="px-2 pb-2">{rows.map((r, i) => <motion.li key={r.id} initial={{ opacity: 0, x: -10 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: i * 0.04 }}><button disabled={!r.link} onClick={() => r.link && go(r.link)} className="group flex w-full items-center gap-3 rounded-xl px-2.5 py-2 text-left transition-colors hover:bg-(--mute-bg)"><span className="flex-1"><b className="block truncate font-semibold">{r.a}</b><span className="soft block truncate text-[13px]">{r.b}</span></span><span className="flex flex-col items-end gap-1"><span className="num font-semibold">{r.c}</span>{r.s && <Tag v={r.s} />}</span></button></motion.li>)}{to && <li className="px-2.5 pt-1"><All to={to} /></li>}</ul>
}
const doc = (t: string, id: any) => `/app/doc/${t}/${id}`
function Feed({ rows }: { rows: any[] }) {
  const go = useNavigate()
  return <ol className="max-h-[360px] overflow-auto px-[18px] pt-1 pb-4">{rows.map((f, i) => <li key={i} className="relative pb-3.5 pl-6 last:pb-0"><span className="absolute top-[7px] left-0 size-2.5 rounded-full" style={{ background: 'var(--line)' }} />{i < rows.length - 1 && <span className="absolute top-5 bottom-0 left-1 w-0.5" style={{ background: 'var(--rule)' }} />}<button className="text-left hover:underline" onClick={() => go(f.doc_type === 'lead' ? `/app/sales/leads/${f.doc_id}` : f.doc_type === 'opportunity' ? '/app/sales/pipeline' : doc(f.doc_type, f.doc_id))}><b className="font-semibold">{words(f.doc_type)}</b> {words(f.to_status).toLowerCase()}</button><span className="faint block text-[13px]">{f.by ?? 'System'}, {ago(f.at)}</span></li>)}{!rows.length && <li className="soft">Nothing has moved yet.</li>}</ol>
}
export function Targets({ rows }: { rows: any[] }) {
  if (!rows.length) return <p className="soft px-[18px] pt-1 pb-5">No target is set for this period.</p>
  return <ul className="grid gap-4 px-[18px] pt-1 pb-[18px]">{rows.map((t) => { const f = t.metric === 'revenue' ? rs : n; return <li key={t.id}><div className="flex items-baseline justify-between gap-3"><span className="flex items-center gap-2 font-semibold">{t.kind === 'person' && <Avatar name={t.who} size={24} />}{t.who}<span className="soft font-normal">{t.product ?? t.segment ?? words(t.metric)}</span></span><b className="num">{Math.round(t.pct)}%</b></div><div className="relative mt-2 h-3 rounded-full" style={{ background: 'var(--mute-bg)' }}><motion.span className="block h-full rounded-full" style={{ background: 'var(--line)' }} initial={{ width: 0 }} animate={{ width: `${Math.min(t.pct, 100)}%` }} transition={{ duration: 1, ease: [0.22, 1, 0.36, 1] }} /><span className="absolute -top-1 h-5 w-0.5" style={{ left: `${Math.min(t.pace, 100)}%`, background: 'var(--ink)' }} title="Where today should be" /></div><p className="faint num mt-1 text-[13px]">{f(t.achieved)} of {f(t.target)}, {t.pct >= t.pace ? 'on pace' : `${Math.max(1, Math.round(t.pace - t.pct))}% behind pace`}</p></li> })}</ul>
}
export const G = ({ children, cols = 'lg:grid-cols-2 xl:grid-cols-3' }: { children: ReactNode; cols?: string }) => <div className={cx('mt-4 grid items-stretch gap-4', cols)}>{children}</div>
const val: [string, string, (v: any) => string][] = [['value', 'Value', money]]
export const Note = ({ children }: { children: ReactNode }) => <p className="soft px-[18px] pt-2.5 pb-4 text-[13.5px]">{children}</p>
/** Two or three figures side by side at the top of a panel. */
export const Facts = ({ rows }: { rows: [string, ReactNode, string?][] }) => <dl className="grid auto-cols-fr grid-flow-col gap-2 px-[18px] pt-1 pb-3">{rows.map(([a, b, tone]) => <div key={a} className="rounded-xl px-3 py-2.5" style={{ background: 'var(--sunk)' }}><dt className="soft text-[12.5px] leading-tight">{a}</dt><dd className="display num mt-1 text-[21px]" style={tone ? { color: `var(--${tone})` } : undefined}>{b}</dd></div>)}</dl>
/** A strip of small figures. Each one opens the records behind it. */
export const Strip = ({ items }: { items: any[] }) => useContext(Only) ? null : <div className="card mb-4 grid grid-cols-2 overflow-hidden sm:grid-cols-3 xl:grid-cols-6">{items.map((k) => { const v = <><span className="soft block text-[12.5px]">{k.label}</span><b className="display num text-[21px]" title={k.kind === 'money' ? money(k.value) : undefined}>{k.value === null || k.value === undefined ? 'None yet' : k.kind === 'pct' ? `${n(k.value)}%` : show(k)(k.value)}</b></>; return k.link ? <Link key={k.key} to={k.link} className="px-4 py-3 hover:bg-(--mute-bg)" style={{ boxShadow: '1px 1px 0 var(--rule)' }}>{v}</Link> : <div key={k.key} className="px-4 py-3" style={{ boxShadow: '1px 1px 0 var(--rule)' }}>{v}</div> })}</div>
export const Wait = ({ q }: { q: any }) => (q.error ? <Failed error={q.error} retry={q.refetch} /> : <Loading rows={10} />)
export const hello = () => { const h = new Date().getHours(); return h < 12 ? 'Good morning' : h < 17 ? 'Good afternoon' : 'Good evening' }

/** Shown to the owner until the company has its own basic records. */
function Start({ steps }: { steps: { label: string; help: string; link: string; done: boolean }[] }) {
  const done = steps.filter((s) => s.done).length, next = steps.findIndex((s) => !s.done)
  return (
    <Panel title="Set up your company" className="mb-4" side={<span className="soft num text-[13.5px]">{done} of {steps.length} done</span>}>
      <ol className="grid gap-1.5 px-3 pt-2 pb-4 sm:grid-cols-2 xl:grid-cols-4">{steps.map((s, i) => <li key={s.label}><Link to={s.link} className="group flex h-full items-start gap-3 rounded-xl p-3 transition-colors hover:bg-(--mute-bg)" style={i === next ? { background: 'color-mix(in srgb, var(--line) 11%, transparent)' } : undefined}><motion.span initial={{ scale: 0 }} animate={{ scale: 1 }} transition={{ type: 'spring', stiffness: 380, damping: 18, delay: 0.1 + i * 0.07 }} className="num grid size-8 shrink-0 place-items-center rounded-full border-[3px] font-extrabold" style={{ borderColor: s.done || i === next ? 'var(--line)' : 'var(--rule-strong)', background: s.done ? 'var(--line)' : 'transparent', color: s.done ? 'var(--on-line)' : undefined }}>{s.done ? <Check size={15} strokeWidth={4} /> : i + 1}</motion.span><span><b className="block group-hover:underline">{s.label}</b><span className="soft block text-[13.5px]">{s.help}</span></span></Link></li>)}</ol>
    </Panel>
  )
}
export function Owner() {
  const q = useDash('owner'), d = q.d, me = useMe(), go = useNavigate()
  if (!d) return <Wait q={q} />
  const both = d.sales.map((s: any, i: number) => ({ label: s.label, sales: s.value, purchases: d.purchases[i]?.value ?? 0 }))
  return (
    <Page title={me.company.name} sub="Everything the departments have posted, in one place." actions={q.picker}>
      {d.start.length > 0 && <Start steps={d.start} />}
      <Kpis items={d.kpis} />
      <Panel title="Orders on the line" className="mt-4" i={2} side={<span className="soft text-[13.5px]">How work moved through the company in this period</span>}>
        <ol className="flex overflow-x-auto px-2 pt-3 pb-5 no-bar">{d.chain.map((c: any, i: number) => { const col = `var(--${['sales', 'sales', 'sales', 'purchase', 'inventory', 'inventory', 'purchase'][i] ?? 'sales'})`; return <li key={c.key} className="relative min-w-[116px] flex-1">{i > 0 && <span className="absolute top-[27px] right-1/2 h-2 w-full" style={{ background: 'var(--mute-bg)' }}><motion.span className="block h-full origin-left" style={{ background: col }} initial={{ scaleX: 0 }} animate={{ scaleX: 1 }} transition={{ duration: 0.3, delay: 0.2 + i * 0.16 }} /></span>}<button onClick={() => go(c.link)} className="group relative z-[1] flex w-full flex-col items-center gap-2"><motion.span className="num grid h-[62px] min-w-[62px] place-items-center rounded-full border-[6px] px-2 text-[18px] font-extrabold transition-transform group-hover:scale-110" style={{ borderColor: col, background: 'var(--card)' }} initial={{ scale: 0 }} animate={{ scale: 1 }} transition={{ type: 'spring', stiffness: 300, damping: 18, delay: 0.15 + i * 0.16 }}><Count value={c.value} format={n} /></motion.span><span className="text-[13.5px] font-semibold">{c.label}</span></button></li> })}</ol>
      </Panel>
      <G>
        <ChartCard title="Sales and purchases by month" data={live(both)} cols={[['sales', 'Sales', money], ['purchases', 'Purchases', money]]} className="lg:col-span-2" i={3}><Legend items={[['Sales', 'var(--sales-tone)'], ['Purchases', 'var(--purchase-tone)']]} /><Trend data={live(both)} keys={[['sales', 'var(--sales-tone)', 'Sales'], ['purchases', 'var(--purchase-tone)', 'Purchases']]} /></ChartCard>
        <Panel title="Your approval is needed" i={4}><Items icon="badge-check" to="/app/approvals" empty="Nothing is waiting for you." rows={d.approvals.slice(0, 6).map((a: any) => ({ id: a.id, a: a.title, b: `${a.doc_no}, ${ago(a.created_at)}`, c: a.amount ? rs(a.amount) : '', link: doc(a.doc_type, a.doc_id) }))} /></Panel>
        <ChartCard title="Customers owe, by age in days" data={d.ageing} cols={val} i={5}><Columns data={d.ageing} color={(i) => `color-mix(in oklab, var(--purchase) ${100 - i * 16}%, var(--bad))`} /></ChartCard>
        <ChartCard title="Stock value by warehouse" data={d.warehouses} cols={val} i={6}><Bars data={d.warehouses} color="var(--inventory)" /><ul className="mt-5 grid gap-2 border-t pt-4 rule">{d.stock.map((s: any) => <li key={s.key}><Link to={s.link} className="flex justify-between hover:underline"><span className="soft">{s.label}</span><b className="num">{s.kind === 'money' ? rs(s.value) : n(s.value)}</b></Link></li>)}</ul></ChartCard>
        <Panel title="Latest activity" i={7}><Feed rows={d.feed} /></Panel>
        <ChartCard title="Purchases by department" data={d.departments} cols={val} i={8}><Bars data={d.departments} color="var(--purchase)" /></ChartCard>
      </G>
    </Page>
  )
}

/** Plain figures in a list. Those with a link open the records they count. */
export const Lines = ({ rows }: { rows: { key: string; label: string; value: number | null; link?: string | null; unit?: string }[] }) => <ul className="grid gap-2.5 px-[18px] pt-1 pb-[18px]">{rows.map((r) => { const v = <><span className="soft">{r.label}</span><b className="num">{r.value === null ? 'None yet' : `${n(r.value)}${r.unit ?? ''}`}</b></>; return <li key={r.key}>{r.link ? <Link to={r.link} className="flex justify-between gap-3 hover:underline">{v}</Link> : <span className="flex justify-between gap-3">{v}</span>}</li> })}</ul>

export const Done = ({ id }: { id: number }) => <FormBtn label="Done" icon="check" title="What happened?" path={`/activities/${id}/complete`} submit="Mark as done" fields={[{ name: 'outcome', label: 'Result', kind: 'textarea', required: true }, { name: 'next_at', label: 'Follow up again', kind: 'datetime' }]} />

export function Accounts() {
  const q = useDash('accounts'), d = q.d
  if (!d) return <Wait q={q} />
  const flow = d.receipts.map((r: any, i: number) => ({ label: r.label, receipts: r.value, payments: d.payments[i]?.value ?? 0 }))
  return (
    <Page title="Accounts overview" actions={<GoBtn to="/app/accounts/receive" need="receipt.post">Record a receipt</GoBtn>}>
      <Kpis items={d.kpis} />
      <G cols="lg:grid-cols-2">
        <ChartCard title="Customers owe, by age in days" data={d.ageing} cols={val} i={2}><Columns data={d.ageing} color={(i) => `color-mix(in oklab, var(--purchase) ${100 - i * 16}%, var(--bad))`} /></ChartCard>
        <ChartCard title="Money received and paid" data={live(flow)} cols={[['receipts', 'Received', money], ['payments', 'Paid', money]]} i={3}><Legend items={[['Received', 'var(--inventory)'], ['Paid', 'var(--purchase)']]} /><Trend data={live(flow)} keys={[['receipts', 'var(--inventory)', 'Received'], ['payments', 'var(--purchase)', 'Paid']]} /></ChartCard>
      </G>
    </Page>
  )
}
export { Btn }
