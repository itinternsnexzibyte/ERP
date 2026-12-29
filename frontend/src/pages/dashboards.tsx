import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { motion } from 'motion/react'
import { ArrowDownRight, ArrowUpRight, Check, ChevronRight, ScanBarcode } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { api, qs } from '@/lib/api'
import { ago, money, qty, short, shortDay, time, words } from '@/lib/format'
import { useLookups, useMe, useSession } from '@/lib/session'
import { Bars, ChartCard, Columns, Funnel, Legend, Ring, Stacked, Trend } from '@/ui/charts'
import { Icon } from '@/ui/icons'
import { Avatar, Btn, Count, cx, Empty, Failed, Loading, Page, Panel, problem, Rise, Segmented, Tag, useToast } from '@/ui/kit'
import { FormBtn, GoBtn, Post, taskFields } from './lists'

const rs = (v: any) => short(v), n = (v: any) => qty(v)
const PERIODS: [string, string][] = [['today', 'Today'], ['week', 'Week'], ['month', 'Month'], ['quarter', 'Quarter'], ['year', 'Year']]
export function useDash(key: string) {
  const [sp, set] = useSearchParams(), period = sp.get('period') ?? 'month', me = useMe()
  const q = useQuery({ queryKey: ['dash', key, period, me.company.id], queryFn: () => api(`/dashboards/${key}${qs({ period })}`), placeholderData: keepPreviousData, refetchInterval: 120_000 })
  return { ...q, d: q.data, picker: <Segmented value={period} items={PERIODS} onChange={(p) => set((s) => { s.set('period', p); return s }, { replace: true })} /> }
}
const live = (s: any[] = []) => { const i = s.findIndex((x) => Object.entries(x).some(([k, v]) => k !== 'label' && Number(v))); return i < 0 ? s : s.slice(Math.max(0, Math.min(i, s.length - 4))) }
const show = (k: any) => (k.kind === 'money' ? rs : n)

/** Figures at the top. The first carries the page; each one opens exactly the records behind it. */
export function Kpis({ items, lead = 1 }: { items: any[]; lead?: number }) {
  const go = useNavigate(), head = items.slice(0, lead), rest = items.slice(lead)
  return (
    <div className="grid gap-4 xl:grid-cols-[330px_minmax(0,1fr)]">
      {head.map((k) => (
        <Rise key={k.key}><button onClick={() => k.link && go(k.link)} className="group relative flex h-full min-h-[168px] w-full flex-col justify-between overflow-hidden rounded-[20px] p-5 text-left text-(--on-deep)" style={{ background: 'var(--deep)' }}>
          <svg className="absolute inset-0 size-full" viewBox="0 0 330 170" preserveAspectRatio="xMaxYMid slice" aria-hidden><path d="M150 200 V120 L250 20 V-30" fill="none" stroke="var(--line)" strokeWidth="34" strokeLinejoin="round" /><path d="M215 200 V150 L320 45 V-30" fill="none" stroke="var(--line)" strokeOpacity=".45" strokeWidth="34" strokeLinejoin="round" /></svg>
          <span className="relative flex items-center gap-2 text-[15px] font-semibold"><Icon name={k.icon} size={19} />{k.label}</span>
          <span className="relative"><span className="display block text-[42px]" title={k.kind === 'money' ? money(k.value) : undefined}>{k.value === null || k.value === undefined ? 'None' : <Count value={Number(k.value)} format={show(k)} />}</span><Delta k={k} light /></span>
        </button></Rise>
      ))}
      <div className="card grid grid-cols-2 overflow-hidden md:grid-cols-3 lg:grid-cols-4" style={{ gap: 1 }}>
        {rest.map((k, i) => (
          <motion.button key={k.key} initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: 0.06 + i * 0.035 }} onClick={() => k.link && go(k.link)} title={k.kind === 'money' ? money(k.value) : undefined} className="group relative flex flex-col items-start gap-1 px-4 py-3.5 text-left" style={{ boxShadow: '1px 1px 0 var(--rule)' }}>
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
  ? <span className="num inline-flex items-center gap-1 text-[13px] font-semibold" style={{ color: k.delta >= 0 ? 'var(--good)' : 'var(--bad)' }}>{k.delta >= 0 ? <ArrowUpRight size={15} /> : <ArrowDownRight size={15} />}{Math.abs(k.delta).toFixed(0)}% <span className="font-normal opacity-75">{light ? 'on the period before' : 'vs before'}</span></span>
  : k.hint ? <span className={cx('text-[13px]', light ? 'opacity-75' : 'faint')}>{k.hint}</span> : null

const All = ({ to }: { to: string }) => <Link to={to} className="linkish inline-flex items-center text-[13.5px]">See all<ChevronRight size={15} /></Link>
/** Compact list of records for a dashboard card. */
function Items({ rows, to, icon, empty = 'Nothing waiting.' }: { rows: { id: any; a: ReactNode; b?: ReactNode; c?: ReactNode; s?: string; link: string }[]; to?: string; icon?: string; empty?: string }) {
  const go = useNavigate()
  if (!rows.length) return <p className="soft flex items-center gap-2 px-[18px] pt-2 pb-5"><Icon name={icon ?? 'check'} size={17} />{empty}</p>
  return <ul className="px-2 pb-2">{rows.map((r, i) => <motion.li key={r.id} initial={{ opacity: 0, x: -10 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: i * 0.04 }}><button onClick={() => go(r.link)} className="group flex w-full items-center gap-3 rounded-xl px-2.5 py-2 text-left transition-colors hover:bg-(--mute-bg)"><span className="flex-1"><b className="block truncate font-semibold">{r.a}</b><span className="soft block truncate text-[13px]">{r.b}</span></span><span className="flex flex-col items-end gap-1"><span className="num font-semibold">{r.c}</span>{r.s && <Tag v={r.s} />}</span></button></motion.li>)}{to && <li className="px-2.5 pt-1"><All to={to} /></li>}</ul>
}
const doc = (t: string, id: any) => `/app/doc/${t}/${id}`
function Feed({ rows }: { rows: any[] }) {
  const go = useNavigate()
  return <ol className="max-h-[360px] overflow-auto px-[18px] pt-1 pb-4">{rows.map((f, i) => <li key={i} className="relative pb-3.5 pl-6 last:pb-0"><span className="absolute top-[7px] left-0 size-2.5 rounded-full" style={{ background: 'var(--line)' }} />{i < rows.length - 1 && <span className="absolute top-5 bottom-0 left-1 w-0.5" style={{ background: 'var(--rule)' }} />}<button className="text-left hover:underline" onClick={() => go(f.doc_type === 'lead' ? `/app/sales/leads/${f.doc_id}` : f.doc_type === 'opportunity' ? '/app/sales/pipeline' : doc(f.doc_type, f.doc_id))}><b className="font-semibold">{words(f.doc_type)}</b> {words(f.to_status).toLowerCase()}</button><span className="faint block text-[13px]">{f.by ?? 'System'}, {ago(f.at)}</span></li>)}{!rows.length && <li className="soft">Nothing has moved yet.</li>}</ol>
}
export function Targets({ rows }: { rows: any[] }) {
  if (!rows.length) return <p className="soft px-[18px] pt-1 pb-5">No target is set for this period.</p>
  return <ul className="grid gap-4 px-[18px] pt-1 pb-[18px]">{rows.map((t) => { const f = t.metric === 'revenue' ? rs : n; return <li key={t.id}><div className="flex items-baseline justify-between gap-3"><span className="flex items-center gap-2 font-semibold">{t.kind === 'person' && <Avatar name={t.who} size={24} />}{t.who}<span className="soft font-normal">{words(t.metric)}</span></span><b className="num">{Math.round(t.pct)}%</b></div><div className="relative mt-2 h-3 rounded-full" style={{ background: 'var(--mute-bg)' }}><motion.span className="block h-full rounded-full" style={{ background: 'var(--line)' }} initial={{ width: 0 }} animate={{ width: `${Math.min(t.pct, 100)}%` }} transition={{ duration: 1, ease: [0.22, 1, 0.36, 1] }} /><span className="absolute -top-1 h-5 w-0.5" style={{ left: `${Math.min(t.pace, 100)}%`, background: 'var(--ink)' }} title="Where today should be" /></div><p className="faint num mt-1 text-[13px]">{f(t.achieved)} of {f(t.target)}, {t.pct >= t.pace ? 'on pace' : `${Math.max(1, Math.round(t.pace - t.pct))}% behind pace`}</p></li> })}</ul>
}
const G = ({ children, cols = 'lg:grid-cols-2 xl:grid-cols-3' }: { children: ReactNode; cols?: string }) => <div className={cx('mt-4 grid items-stretch gap-4', cols)}>{children}</div>
const val: [string, string, (v: any) => string][] = [['value', 'Value', money]], cnt: [string, string, (v: any) => string][] = [['value', 'Count', n]]
const Wait = ({ q }: { q: any }) => (q.error ? <Failed error={q.error} retry={q.refetch} /> : <Loading rows={10} />)
const hello = () => { const h = new Date().getHours(); return h < 12 ? 'Good morning' : h < 17 ? 'Good afternoon' : 'Good evening' }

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
        <ChartCard title="Customers owe, by age in days" data={d.ageing} cols={val} i={5}><Columns data={d.ageing} color={(i) => `color-mix(in oklab, var(--purchase) ${100 - i * 16}%, #a8552a)`} /></ChartCard>
        <ChartCard title="Stock value by warehouse" data={d.warehouses} cols={val} i={6}><Bars data={d.warehouses} color="var(--inventory)" /><ul className="mt-5 grid gap-2 border-t pt-4 rule">{d.stock.map((s: any) => <li key={s.key}><Link to={s.link} className="flex justify-between hover:underline"><span className="soft">{s.label}</span><b className="num">{s.kind === 'money' ? rs(s.value) : n(s.value)}</b></Link></li>)}</ul></ChartCard>
        <Panel title="Latest activity" i={7}><Feed rows={d.feed} /></Panel>
        <ChartCard title="Purchases by department" data={d.departments} cols={val} i={8}><Bars data={d.departments} color="var(--purchase)" /></ChartCard>
      </G>
    </Page>
  )
}

export function Sales() {
  const q = useDash('sales'), d = q.d
  if (!d) return <Wait q={q} />
  return (
    <Page title="Sales overview" actions={q.picker}>
      <Kpis items={d.kpis} />
      <G>
        <ChartCard title="Sales by month" data={live(d.trend)} cols={val} className="lg:col-span-2" i={2}><Trend data={live(d.trend)} /></ChartCard>
        <ChartCard title="From lead to won" data={d.funnel} cols={cnt} i={3}><Funnel data={d.funnel} /></ChartCard>
        <ChartCard title="Sales by salesperson" data={d.people} cols={[['value', 'Sales', money], ['count', 'Invoices', n]]} i={4}><Bars data={d.people} /></ChartCard>
        <Panel title="Targets" i={5} side={<All to="/app/sales/targets" />}><Targets rows={d.targets} /></Panel>
        <Panel title="Late follow-ups" i={6}><Items to="/app/sales/followups" empty="Every follow-up is on time." rows={d.late.map((x: any) => ({ id: x.id, a: x.subject, b: `${x.owner}, due ${shortDay(x.due_at)}`, link: '/app/sales/followups?overdue=1' }))} /></Panel>
        <Panel title="Quotations waiting for an answer" i={7}><Items to="/app/sales/quotations?status=sent" rows={d.waiting.map((x: any) => ({ id: x.id, a: x.customer, b: `${x.no}, valid to ${shortDay(x.valid_until)}`, c: rs(x.total), s: x.status, link: doc('quotation', x.id) }))} /></Panel>
        <Panel title="Newest orders" i={8}><Items to="/app/sales/orders" rows={d.recent.map((x: any) => ({ id: x.id, a: x.customer, b: x.no, c: rs(x.total), s: x.status, link: doc('order', x.id) }))} /></Panel>
        <ChartCard title="Where leads come from" data={d.sources} cols={cnt} i={9}><Bars data={d.sources} fmt={n} /></ChartCard>
        <ChartCard title="Best-selling products" data={d.products} cols={val} i={10}><Bars data={d.products} /></ChartCard>
        <ChartCard title="Largest customers" data={d.customers} cols={val} i={10}><Bars data={d.customers.map((c: any) => ({ ...c, link: `/app/sales/customers/${c.id}` }))} /></ChartCard>
        <Panel title="Latest activity" i={10}><Feed rows={d.feed} /></Panel>
      </G>
    </Page>
  )
}

export function SalesMe() {
  const q = useDash('sales/me'), d = q.d
  if (!d) return <Wait q={q} />
  const first = d.name.split(' ')[0]
  return (
    <Page title={`${hello()}, ${first}`} sub={`${d.visits.length ? `${d.visits.length} ${d.visits.length === 1 ? 'visit' : 'visits'}` : 'No visits'} and ${d.todo.length || 'no'} ${d.todo.length === 1 ? 'follow-up' : 'follow-ups'} on your list.`} actions={<><GoBtn to="/app/sales/orders/new/edit" need="order.edit">New order</GoBtn>{q.picker}</>}>
      <div className="mb-4 grid gap-4 lg:grid-cols-2">
        <Panel title="Today's visits" side={<All to="/app/sales/visits" />}>{d.visits.length ? <ol className="px-[18px] pt-1 pb-4">{d.visits.map((v: any, i: number) => <li key={v.id} className="relative flex items-start gap-4 pb-4 last:pb-0">{i < d.visits.length - 1 && <span className="absolute top-9 bottom-0 left-[17px] w-1" style={{ background: 'color-mix(in srgb, var(--line) 30%, transparent)' }} />}<span className="num grid size-9 shrink-0 place-items-center rounded-full font-bold text-(--on-line)" style={{ background: v.status === 'completed' ? 'var(--good)' : 'var(--line)' }}>{i + 1}</span><span className="flex-1"><b className="block">{v.party ?? v.customer}</b><span className="soft text-[13.5px]">{time(v.planned_at)}, {v.purpose}</span></span><Tag v={v.status} /></li>)}</ol> : <Empty title="No visits planned today" icon="map-pin"><GoBtn to="/app/sales/visits">Plan a visit</GoBtn></Empty>}</Panel>
        <Panel title="Follow-ups to do" side={<All to="/app/sales/followups" />}>{d.todo.length ? <ul className="px-2 pb-3">{d.todo.map((t: any) => <li key={t.id} className="flex items-center gap-3 rounded-xl px-2.5 py-2"><span style={{ color: 'var(--tone)' }}><Icon name={t.kind === 'visit' ? 'map-pin' : t.kind === 'email' ? 'mail' : 'phone-missed'} /></span><span className="flex-1"><b className="block font-semibold">{t.party ?? t.subject}</b><span className="soft text-[13.5px]">{t.subject}, {shortDay(t.due_at)}</span></span><Done id={t.id} /></li>)}</ul> : <Empty title="All caught up" icon="badge-check">New follow-ups appear here on the day they are due.</Empty>}</Panel>
      </div>
      <Kpis items={d.kpis} />
      <G>
        <ChartCard title="Your sales by month" data={live(d.trend)} cols={val} i={3}><Trend data={live(d.trend)} /></ChartCard>
        <Panel title="Your targets" i={4}><Targets rows={d.targets} /></Panel>
        <ChartCard title="Your leads" data={d.funnel} cols={cnt} i={5}><Funnel data={d.funnel} /></ChartCard>
        <Panel title="New leads for you" i={6}><Items to="/app/sales/leads" empty="No new leads." rows={d.leads.map((x: any) => ({ id: x.id, a: x.name, b: x.company_name ?? x.phone ?? x.interest, s: x.status, link: `/app/sales/leads/${x.id}` }))} /></Panel>
        <Panel title="Your orders" i={7} className="xl:col-span-2"><Items to="/app/sales/orders" rows={d.orders.map((x: any) => ({ id: x.id, a: x.customer, b: x.no, c: rs(x.total), s: x.status, link: doc('order', x.id) }))} /></Panel>
      </G>
    </Page>
  )
}
export const Done = ({ id }: { id: number }) => <FormBtn label="Done" icon="check" title="What happened?" path={`/activities/${id}/complete`} submit="Mark as done" fields={[{ name: 'outcome', label: 'Result', kind: 'textarea', required: true }, { name: 'next_at', label: 'Follow up again', kind: 'datetime' }]} />

export function Inventory() {
  const q = useDash('inventory'), d = q.d, { can } = useSession()
  if (!d) return <Wait q={q} />
  return (
    <Page title="Inventory overview" actions={<GoBtn to="/app/inventory/expected" need="grn.edit">Receive goods</GoBtn>}>
      <Kpis items={d.kpis} />
      <G>
        <ChartCard title="Units in and out, last 30 days" data={d.flow} cols={[['inward', 'In', n], ['outward', 'Out', n]]} className="lg:col-span-2" i={2}><Legend items={[['In', 'var(--inventory)'], ['Out', 'var(--purchase)']]} /><Trend data={d.flow} keys={[['inward', 'var(--inventory)', 'in'], ['outward', 'var(--purchase)', 'out']]} fmt={(v) => short(v, false)} /></ChartCard>
        <Panel title="Below the reorder level" i={3} side={<span className="tag tag-warn">{d.reorder_count}</span>}><Items to="/app/purchase/reorder" empty="Every product is above its level." rows={d.reorder.map((x: any) => ({ id: `${x.product_id}-${x.warehouse_id ?? x.warehouse}`, a: x.name, b: `${n(x.free)} free, level ${n(x.reorder_level)}`, c: `Buy ${n(x.suggested)}`, link: '/app/purchase/reorder' }))} /></Panel>
        <ChartCard title="Stock by warehouse" data={d.warehouses.map((w: any) => ({ ...w, link: `/app/inventory/stock?warehouse_id=${w.id}` }))} cols={[['free', 'Free', n], ['reserved', 'Reserved', n], ['blocked', 'Blocked', n], ['damaged', 'Damaged', n]]} i={4}><Stacked data={d.warehouses.map((w: any) => ({ ...w, link: `/app/inventory/stock?warehouse_id=${w.id}` }))} parts={[['free', 'Free', 'var(--inventory)'], ['reserved', 'Reserved', 'var(--sales)'], ['blocked', 'Blocked', 'var(--purchase)'], ['damaged', 'Damaged', 'color-mix(in oklab, var(--purchase) 62%, var(--ink))']]} /></ChartCard>
        <ChartCard title={d.category_kind === 'money' ? 'Stock value by category' : 'Units by category'} data={d.categories} cols={d.category_kind === 'money' ? val : cnt} i={5}><Bars data={d.categories} fmt={d.category_kind === 'money' ? rs : n} /></ChartCard>
        <ChartCard title="Fastest movers" data={d.fast} cols={cnt} i={6}><Bars data={d.fast.map((x: any) => ({ ...x, link: `/app/inventory/products/${x.id}` }))} fmt={n} /></ChartCard>
        <Panel title="Arriving next" i={7}><Items to="/app/inventory/expected" empty="No open orders on the way." rows={d.coming.map((x: any) => ({ id: x.id, a: x.supplier, b: `${x.no}, due ${shortDay(x.due)}`, s: x.status, link: doc('po', x.id) }))} /></Panel>
        <Panel title="Expiring soon" i={8}><Items to="/app/inventory/batches?state=expiring" empty="No batch is close to its date." rows={d.expiring.map((x: any, i: number) => ({ id: i, a: x.name ?? x.product ?? x.label, b: `Batch ${x.batch_no}, ${shortDay(x.expires_on)}`, c: n(x.qty), link: '/app/inventory/batches?state=expiring' }))} /></Panel>
        <Panel title="Not moving" i={9}><Items empty="Everything has moved recently." to={can('report.inventory') ? '/app/reports?key=slow_stock' : undefined} rows={d.slow.map((x: any) => ({ id: x.id, a: x.label ?? x.name, b: x.days ? `${x.days} days without a sale` : 'No recent sale', c: x.value !== undefined ? (d.category_kind === 'money' ? rs(x.value) : n(x.value)) : n(x.qty), link: `/app/inventory/products/${x.id}` }))} /></Panel>
      </G>
    </Page>
  )
}

export function WarehouseFloor() {
  const [wh, setWh] = useState(''), me = useMe(), l = useLookups(), go = useNavigate(), toast = useToast(), [code, setCode] = useState('')
  const q = useQuery({ queryKey: ['dash', 'warehouse', wh], queryFn: () => api(`/dashboards/warehouse${qs({ warehouse_id: wh })}`), placeholderData: keepPreviousData, refetchInterval: 60_000 }), d = q.data
  if (!d) return <Wait q={q} />
  const find = async () => { if (!code.trim()) return; try { const p = await api(`/products/scan/${encodeURIComponent(code.trim())}`); go(`/app/inventory/products/${p.id ?? p.product_id}`) } catch (e) { toast(problem(e), 'bad'); setCode('') } }
  return (
    <Page title="Warehouse floor" sub={`${hello()}, ${me.name.split(' ')[0]}. Work moves from left to right.`} actions={<><div className="relative"><ScanBarcode size={18} className="faint absolute top-1/2 left-3 -translate-y-1/2" /><input className="input !w-56 !pl-10" placeholder="Scan a product" aria-label="Scan a product" value={code} onChange={(e) => setCode(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && find()} /></div>{d.warehouses.length > 1 && <select className="input !w-52" value={wh} onChange={(e) => setWh(e.target.value)} aria-label="Warehouse"><option value="">Every warehouse</option>{d.warehouses.map((w: any) => <option key={w.id} value={w.id}>{w.name}</option>)}</select>}{d.can.manage && <FormBtn size={null} label="Give a task" icon="clipboard-list" tone="primary" path="/tasks" fields={taskFields(l)} />}</>}>
      <div className="flex snap-x gap-3 overflow-x-auto pb-3">
        {d.lanes.map((x: any, i: number) => (
          <Rise key={x.key} i={i} className="min-w-[232px] flex-1 snap-start"><section className="flex h-full flex-col rounded-2xl p-2.5" style={{ background: 'var(--sunk)', border: '1px solid var(--rule)' }}>
            <h2 className="flex items-center justify-between px-1.5 pt-1 pb-2.5">{x.label}<span className="num grid h-7 min-w-7 place-items-center rounded-full px-2 text-[14px] text-(--on-deep)" style={{ background: x.items.length ? 'var(--deep)' : 'var(--faint)' }}>{x.items.length}</span></h2>
            <ul className="grid max-h-[430px] min-h-24 content-start gap-2 overflow-auto">{x.items.map((r: any) => <motion.li key={r.id} layout><button onClick={() => go(doc(x.type, r.id))} className="card group w-full p-3 text-left transition-transform hover:-translate-y-0.5"><span className="mb-1.5 block h-1 w-9 rounded-full transition-[width] duration-300 group-hover:w-full" style={{ background: 'var(--line)' }} /><b className="block truncate">{r.party}</b><span className="soft num block text-[13px]">{r.no}{r.due && `, ${shortDay(r.due)}`}</span><span className="mt-2 block">{r.status && <Tag v={r.status} />}</span></button></motion.li>)}{!x.items.length && <li className="faint grid place-items-center py-6 text-[13.5px]">Clear</li>}</ul>
          </section></Rise>
        ))}
      </div>
      <G>
        <Panel title="Your tasks" i={3}>{d.tasks.length ? <ul className="px-2 pb-3">{d.tasks.map((t: any) => <li key={t.id} className="flex items-center gap-3 px-2.5 py-2"><span className="flex-1"><b className="block font-semibold">{t.title}</b><span className="soft text-[13px]">{[t.assigned ?? t.person, t.due_at && shortDay(t.due_at)].filter(Boolean).join(', ')}</span></span><Tag v={t.priority ?? t.kind} /><Post path={`/tasks/${t.id}/done`} icon="check">Done</Post></li>)}</ul> : <Empty title="No tasks" icon="badge-check">Tasks given to you appear here.</Empty>}</Panel>
        <Panel title="Transfers" i={4}><Items to="/app/inventory/transfers?open=1" empty="No open transfers." rows={d.transfers.map((x: any) => ({ id: x.id, a: x.party, b: x.no, s: x.status, link: doc('transfer', x.id) }))} /></Panel>
        <Panel title="Counts" i={5}><Items to="/app/inventory/counts" empty="No count is open." rows={d.counts.map((x: any) => ({ id: x.id, a: x.party ?? x.no, b: x.no, s: x.status, link: doc('count', x.id) }))} /></Panel>
        {d.crew.length > 0 && <ChartCard title="Work open for each person" data={d.crew.map((c: any) => ({ label: c.label ?? c.name, value: c.value ?? c.open ?? c.count }))} cols={cnt} i={6}><Bars data={d.crew.map((c: any) => ({ label: c.label ?? c.name, value: c.value ?? c.open ?? c.count }))} fmt={n} /></ChartCard>}
      </G>
    </Page>
  )
}

export function Purchase({ mine }: { mine?: boolean }) {
  const q = useDash(mine ? 'purchase/me' : 'purchase'), d = q.d
  if (!d) return <Wait q={q} />
  return (
    <Page title={mine ? `${hello()}, ${d.name.split(' ')[0]}` : 'Purchase overview'} sub={mine ? 'Your requisitions, requests and orders.' : undefined} actions={<><GoBtn to="/app/purchase/orders/new/edit" need="po.edit">New order</GoBtn>{q.picker}</>}>
      <Kpis items={d.kpis} />
      <G>
        <ChartCard title="Purchases by month" data={live(d.trend)} cols={val} className="lg:col-span-2" i={2}><Trend data={live(d.trend)} /></ChartCard>
        {d.approvals ? <Panel title="Waiting for approval" i={3}><Items icon="badge-check" to="/app/approvals" empty="Nothing is waiting." rows={d.approvals.filter((a: any) => ['requisition', 'rfq', 'po', 'purchase_return'].includes(a.doc_type)).map((a: any) => ({ id: a.id, a: a.title, b: a.doc_no, c: a.amount ? rs(a.amount) : '', link: doc(a.doc_type, a.doc_id) }))} /></Panel>
          : <ChartCard title="Orders by status" data={d.status} cols={cnt} i={3}><Bars data={d.status.map((s: any) => ({ ...s, link: `/app/purchase/orders?status=${s.label}` }))} fmt={n} /></ChartCard>}
        <Panel title="Requisitions to act on" i={4}><Items to="/app/purchase/requisitions?open=1" empty="No requisition is open." rows={d.requisitions.map((x: any) => ({ id: x.id, a: x.justification ?? x.no, b: `${x.no}, ${words(x.source).toLowerCase()}`, c: rs(x.amount), s: x.status, link: doc('requisition', x.id) }))} /></Panel>
        <Panel title="Quotations coming in" i={5}><Items to="/app/purchase/rfqs" empty="No open request." rows={d.rfqs.map((x: any) => ({ id: x.id, a: x.no, b: `Answer by ${shortDay(x.respond_by)}`, c: `${x.quoted} of ${x.asked}`, s: x.status, link: x.quoted ? `/app/purchase/compare/${x.id}` : doc('rfq', x.id) }))} /></Panel>
        <Panel title="Late deliveries" i={6}><Items to="/app/purchase/orders?late=1" empty="Nothing is late." rows={d.late.map((x: any) => ({ id: x.id, a: x.supplier, b: `${x.no}, due ${shortDay(x.due)}`, s: x.status, link: doc('po', x.id) }))} /></Panel>
        <Panel title="Newest orders" i={7}><Items to="/app/purchase/orders" rows={d.orders.map((x: any) => ({ id: x.id, a: x.supplier, b: x.no, c: rs(x.total), s: x.status, link: doc('po', x.id) }))} /></Panel>
        {d.performance && <Panel title="Supplier performance" i={8}><ul className="grid gap-3 px-[18px] pt-1 pb-[18px]">{d.performance.map((p: any) => <li key={p.id}><Link to={`/app/purchase/suppliers/${p.id}`} className="flex items-center gap-3 transition-transform hover:translate-x-1"><Ring pct={p.score ?? 0} size={52}>{Math.round(p.score ?? 0)}</Ring><span className="flex-1"><b className="block">{p.label}</b><span className="soft num text-[13px]">On time {Math.round(p.on_time ?? 0)}%, quality {Math.round(p.quality ?? 0)}%</span></span></Link></li>)}</ul></Panel>}
        {d.suppliers && <ChartCard title="Spend by supplier" data={d.suppliers} cols={[['value', 'Value', money], ['count', 'Orders', n]]} i={9}><Bars data={d.suppliers.map((x: any) => ({ ...x, link: `/app/purchase/suppliers/${x.id}` }))} /></ChartCard>}
        {d.products && <ChartCard title="Most bought products" data={d.products} cols={val} i={10}><Bars data={d.products.map((x: any) => ({ ...x, link: `/app/inventory/products/${x.id}` }))} /></ChartCard>}
        {d.team && <ChartCard title="Buying team" data={d.team} cols={[['value', 'Value', money], ['count', 'Orders', n]]} i={10}><Bars data={d.team} /></ChartCard>}
        {d.approvals && <ChartCard title="Orders by status" data={d.status} cols={cnt} i={10}><Bars data={d.status.map((s: any) => ({ ...s, link: `/app/purchase/orders?status=${s.label}` }))} fmt={n} /></ChartCard>}
      </G>
    </Page>
  )
}

export function Accounts() {
  const q = useDash('accounts'), d = q.d
  if (!d) return <Wait q={q} />
  const flow = d.receipts.map((r: any, i: number) => ({ label: r.label, receipts: r.value, payments: d.payments[i]?.value ?? 0 }))
  return (
    <Page title="Accounts overview" actions={<GoBtn to="/app/accounts/receive" need="receipt.post">Record a receipt</GoBtn>}>
      <Kpis items={d.kpis} />
      <G cols="lg:grid-cols-2">
        <ChartCard title="Customers owe, by age in days" data={d.ageing} cols={val} i={2}><Columns data={d.ageing} color={(i) => `color-mix(in oklab, var(--purchase) ${100 - i * 16}%, #a8552a)`} /></ChartCard>
        <ChartCard title="Money received and paid" data={live(flow)} cols={[['receipts', 'Received', money], ['payments', 'Paid', money]]} i={3}><Legend items={[['Received', 'var(--inventory)'], ['Paid', 'var(--purchase)']]} /><Trend data={live(flow)} keys={[['receipts', 'var(--inventory)', 'Received'], ['payments', 'var(--purchase)', 'Paid']]} /></ChartCard>
      </G>
    </Page>
  )
}
export { Btn }
