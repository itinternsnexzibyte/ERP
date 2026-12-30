import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowDownRight, ArrowRight, ArrowUpRight, Camera, ChevronLeft, ChevronRight, CloudOff, CloudUpload, Download, MapPin, MessageCircle, Search, Share2 } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { api, download, qs } from '@/lib/api'
import { iso, moment, money, qty, right, short, shortDay, time, words, type Col } from '@/lib/format'
import { nameOf, sendWaiting, useOffline } from '@/lib/offline'
import { useLookups, useMe, useSession } from '@/lib/session'
import { Bars, ChartCard, Trend } from '@/ui/charts'
import { Picker, useDebounced } from '@/ui/form'
import { Icon } from '@/ui/icons'
import { Btn, cx, Empty, Failed, Flag, Loading, Page, Panel, problem, Segmented, Sheet, Tag, useToast } from '@/ui/kit'
import { Rows } from '@/ui/table'
import { All, Done, Facts, G, hello, Items, Lines, Note, Strip, Targets, useDash, Wait } from '../dashboards'
import { FormBtn, GoBtn } from '../lists'
import { usePunch } from './punch'

/** Dashboards D3 (Sales Manager) and D4 (Employee and Field Sales). Each panel reads only the modules the specification gives it. */
const c = (key: string, label: string, kind = 'text'): Col => ({ key, label, kind }) as Col
const val: [string, string, (v: any) => string][] = [['value', 'Before tax', money]]
const hours = (h: number | null) => (h === null ? 'None yet' : h < 48 ? `${qty(h)} h` : `${qty(Math.round(h / 24))} days`)
// ================================================================== D3 Sales Manager
export function Sales() {
  const q = useDash('sales', ['source_id', 'segment_id']), d = q.d, l = useLookups(), [sp, set] = useSearchParams(), [sku, setSku] = useState<any>(null), by = sp.get('by') ?? 'stage', go = useNavigate()
  if (!d) return <Wait q={q} />
  const pick = (k: string, label: string, options: any[] = []) => <select className="input input-sm flex-1" aria-label={label} value={sp.get(k) ?? ''} onChange={(e) => set((s) => { e.target.value ? s.set(k, e.target.value) : s.delete(k); return s }, { replace: true })}><option value="">{label}</option>{options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}</select>
  // A widget that could not be read says so. The others stay.
  const part = (keys: string[], show: () => ReactNode) => (keys.some((k) => !d[k]) ? <div className="px-[18px] pt-1 pb-4"><p className="soft pb-2.5">This part could not be read just now.</p><Btn size="sm" onClick={() => q.refetch()}>Try again</Btn></div> : show())
  return (
    <Page title="Sales overview" actions={<><GoBtn to="/app/sales/quotations/new/edit" need="quotation.edit">New quotation</GoBtn><GoBtn to="/app/sales/orders/new/edit" need="order.edit">New order</GoBtn>{q.picker}</>}>
      {d.glance ? <><Strip items={d.glance.cards} /><div className="mb-4 grid gap-4 lg:grid-cols-3"><ChartCard title="Sales, last 12 months" className={d.glance.companies.length ? 'lg:col-span-2' : 'lg:col-span-3'} data={d.glance.trend} cols={val}><Trend data={d.glance.trend} /></ChartCard>{d.glance.companies.length > 0 && <Panel title="Sales by company"><div className="px-[18px] pb-[18px]"><Bars data={d.glance.companies} /></div></Panel>}</div></> : d.failed?.includes('glance') && <div className="card mb-4">{part(['glance'], () => null)}</div>}
      <G>
        <Panel title="Lead funnel">{part(['funnel', 'groups'], () => <><div className="px-[18px] pt-1 pb-3"><Segmented value={by} items={[['stage', 'Stage'], ['channel', 'Channel'], ['segment', 'Segment']]} onChange={(v) => set((s) => { v === 'stage' ? s.delete('by') : s.set('by', v); return s }, { replace: true })} /></div>
          {by === 'stage' ? <><div className="flex gap-2 px-[18px] pb-3">{pick('source_id', 'All channels', l.sources)}{pick('segment_id', 'All segments', l.categories)}</div><div className="px-[18px] pb-[18px]"><Bars data={d.funnel} fmt={qty} /></div></>
            : d.groups[by].length ? <Items empty="" rows={d.groups[by].map((x: any) => ({ id: x.id ?? 0, a: x.label, b: x.id ? 'Open its funnel' : 'Not filled in on the lead', c: qty(x.value), link: x.id ? `/app/sales${qs({ period: sp.get('period') ?? undefined, [by === 'channel' ? 'source_id' : 'segment_id']: x.id })}` : '' }))} /> : <Note>No lead yet.</Note>}</>)}</Panel>
        <Panel title="Follow-up and SLA">{part(['follow'], () => <><Facts rows={[['Overdue follow-ups', <Link to="/app/sales/followups?overdue=1">{qty(d.follow.late)}</Link>, d.follow.late ? 'bad' : ''], [`High priority, not contacted in ${qty(d.follow.hours)} h`, qty(d.follow.cold), d.follow.cold ? 'bad' : '']]} />
          <Items empty="Every lead and follow-up is on time." rows={[...d.follow.leads.map((x: any) => ({ id: `l${x.id}`, a: x.name, b: `${x.person ?? 'No salesperson'}, came in ${shortDay(x.created_at)}`, s: 'not_contacted', link: x.link })), ...d.follow.activities.map((x: any) => ({ id: `a${x.id}`, a: x.party ?? x.subject, b: `${x.person}, due ${shortDay(x.due_at)}`, s: 'overdue', link: x.link }))].slice(0, 5)} /></>)}</Panel>
        <Panel title="Quotation pipeline" side={<All to="/app/sales/quotations" />}>{part(['quotes'], () => <><Lines rows={d.quotes.items} /><div className="px-[18px] pb-[18px]"><div className="flex justify-between border-t pt-3 rule"><span className="font-semibold">Conversion rate</span><b className="num">{d.quotes.rate === null ? 'None yet' : `${d.quotes.rate}%`}</b></div></div></>)}</Panel>
        <Panel title="Open orders" side={<All to="/app/sales/orders?open=1" />}>{part(['orders'], () => <><Lines rows={d.orders} /></>)}</Panel>
        <Panel title="Stock and backorders" side={<All to="/app/sales/backorders" />}>{part(['stock'], () => <><Facts rows={[['Available', qty(d.stock.available)], ['Reserved', qty(d.stock.reserved)], ['Incoming', qty(d.stock.incoming)]]} />
          <Items empty="No order is waiting for stock." rows={d.stock.rows.map((x: any) => ({ id: x.id, a: `${qty(x.missing)} × ${x.product}`, b: `${x.no}, ${x.request ? `${x.request} ${words(x.request_status).toLowerCase()}` : 'no requisition yet'}`, link: x.link }))} />{d.stock.count > d.stock.rows.length && <Note>{qty(d.stock.count)} lines wait in all.</Note>}</>)}</Panel>
        <Panel title="Credit and discount gate">{part(['credit'], () => <><Facts rows={[['Blocked', qty(d.credit.blocked), d.credit.blocked ? 'bad' : ''], ['Near block', qty(d.credit.near), d.credit.near ? 'warn' : ''], ['Collect to release', short(d.credit.release)]]} />
          <Items empty="No customer is near a block." rows={d.credit.customers.map((x: any) => ({ id: x.id, a: x.name, b: Number(x.release) ? `Collect ${short(x.release)} to release` : `Owes ${short(x.owed)}`, s: x.state === 'near' ? 'near_block' : 'blocked', link: x.link }))} />
          {d.credit.offers.length > 0 && <><p className="label px-[18px] pt-1 pb-1">Cash discount ends soon</p><Items rows={d.credit.offers.map((x: any) => ({ id: x.id, a: x.customer, b: `${x.no}, until ${shortDay(x.until)}, saves ${short(x.saves)}`, c: short(x.owed), link: x.link }))} /></>}</>)}</Panel>
        <Panel title="Team targets" className="lg:col-span-2" side={<All to="/app/sales/team" />}>{part(['team'], () => <><People rows={d.team.people} /><div className="grid gap-6 border-t px-[18px] py-4 rule md:grid-cols-2"><div><p className="label pb-2">By product</p>{d.team.products.length ? <Bars data={d.team.products.slice(0, 4)} /> : <p className="soft">Nothing invoiced yet.</p>}<Against rows={d.team.targets.filter((x: any) => x.product)} /></div><div><p className="label pb-2">By segment</p>{d.team.segments.length ? <Bars data={d.team.segments.slice(0, 4)} /> : <p className="soft">Nothing invoiced yet.</p>}<Against rows={d.team.targets.filter((x: any) => x.segment)} /></div></div></>)}</Panel>
        <Panel title="Dealer orders and fulfilment time" side={<All to="/app/sales/dealer-orders" />}>{part(['dealers'], () => <><Facts rows={[['Received', qty(d.dealers.received)], ['Not filled yet', qty(d.dealers.waiting)], ['Average time to fill', d.dealers.rule ? hours(d.dealers.hours) : 'Not decided']]} /><Items empty="No dealer order is waiting." rows={d.dealers.rows.map((x: any) => ({ id: x.id, a: x.customer, b: `${x.no}, received ${shortDay(x.created_at)}`, s: x.status, link: x.link }))} /><Note>{fillNote(d.dealers.rule)}</Note></>)}</Panel>
        <Panel title="Price and demand guidance" className="lg:col-span-2 xl:col-span-3">{part(['prices'], () => <><PriceTable rows={d.prices} open={setSku} /><Note>Advice only. Sold and trend compare the last 30 days with the 30 before.</Note></>)}</Panel>
      </G>
      <History of={sku} close={() => setSku(null)} go={go} />
    </Page>
  )
}
/** Target against achievement for a product or a segment. */
const Against = ({ rows }: { rows: any[] }) => (rows.length ? <div className="-mx-[18px] mt-4"><Targets rows={rows.slice(0, 3)} /></div> : <p className="soft mt-3 text-[13.5px]">No target is set here.</p>)
const FILL: Record<string, string> = { received_dispatched: 'Counted from the moment the order comes in until all of it is dispatched.', confirmed_dispatched: 'Counted from the confirmation until all of it is dispatched.', received_delivered: 'Counted from the moment the order comes in until it is delivered.' }
const fillNote = (rule: string) => FILL[rule] ?? 'The client has not confirmed yet how this time is counted, so none is shown. The owner chooses it under Rules and company.'
function Pager({ d }: { d: any }) {
  const [, set] = useSearchParams(), pages = Math.max(1, Math.ceil(d.total / d.size)), to = (n: number) => set((s) => { s.set('page', String(n)); return s })
  return <div className="soft flex items-center gap-2 px-4 py-2.5 text-[13.5px]"><span className="num flex-1">{qty(d.total)} {d.total === 1 ? 'record' : 'records'}</span>{pages > 1 && <><button className="icon-btn !size-8" disabled={d.page <= 1} style={d.page <= 1 ? { opacity: 0.35 } : undefined} onClick={() => to(d.page - 1)} aria-label="Previous page"><ChevronLeft size={18} /></button><span className="num">{d.page} of {pages}</span><button className="icon-btn !size-8" disabled={d.page >= pages} style={d.page >= pages ? { opacity: 0.35 } : undefined} onClick={() => to(d.page + 1)} aria-label="Next page"><ChevronRight size={18} /></button></>}</div>
}

function PriceTable({ rows, open }: { rows: any[]; open: (r: any) => void }) {
  const cols: Col[] = [c('name', 'Product'), c('price', 'Approved price', 'money'), c('last', 'Last sale rate', 'money'), c('margin', 'Margin %', 'qty'), c('sold', 'Sold', 'qty')]
  if (!rows.length) return <p className="soft px-[18px] py-5">No product yet.</p>
  return <div className="overflow-auto"><table className="grid-table stack"><thead><tr>{cols.map((x) => <th key={x.key} className={cx(right(x.kind) && 'r')}>{x.label}</th>)}<th>Demand</th></tr></thead><tbody>{rows.map((r) => <tr key={r.id} className="click" onClick={() => open(r)}><td data-l="Product" className="min-w-[180px] !whitespace-normal">{r.name}</td><td data-l="Approved price" className="r num">{r.price ? money(r.price) : 'Not set'}</td><td data-l="Last sale rate" className="r num">{r.last ? money(r.last) : 'None'}</td><td data-l="Margin" className="r num">{r.margin === null ? 'Not known' : `${qty(r.margin)}%`}</td><td data-l="Sold" className="r num">{qty(r.sold)}</td><td data-l="Demand"><span className="inline-flex items-center gap-1 font-semibold" style={{ color: `var(--${r.trend === 'up' ? 'good' : r.trend === 'down' ? 'bad' : 'soft'})` }}>{r.trend === 'up' ? <ArrowUpRight size={15} /> : r.trend === 'down' ? <ArrowDownRight size={15} /> : <ArrowRight size={15} />}{r.trend === 'up' ? 'Rising' : r.trend === 'down' ? 'Falling' : 'Steady'}</span></td></tr>)}</tbody></table></div>
}
function History({ of, close, go }: { of: any; close: () => void; go: (l: string) => void }) {
  const d = useQuery({ queryKey: ['price-history', of?.id], queryFn: () => api(`/sales/prices/${of.id}`), enabled: !!of }).data
  return <Sheet open={!!of} onClose={close} title={of?.name ?? ''} sub="What it was sold for, newest first" wide>{d ? <Rows rows={d.items} empty="It has not been invoiced yet." onRow={(r) => go(`/app/doc/invoice/${r.invoice_id}`)} columns={[c('no', 'Invoice'), c('invoice_on', 'Date', 'date'), c('customer', 'Customer'), c('qty', 'Quantity', 'qty'), c('rate', 'Rate', 'money')]} /> : <Loading rows={4} />}</Sheet>
}
function People({ rows }: { rows: any[] }) {
  const go = useNavigate()
  return <Rows rows={rows.map((x) => ({ ...x, goal: x.target ?? null, reached: x.pct === null ? null : Math.round(x.pct) }))} onRow={(r) => go(r.link)} empty="Nothing sold or collected in this period, and no target is set." columns={[c('name', 'Salesperson', 'person'), c('sales', 'Sales', 'money'), c('goal', 'Target', 'money'), c('reached', 'Reached %', 'qty'), c('collected', 'Collected', 'money'), c('share', 'Share of collection %', 'qty')]} />
}

const Period = () => { const [sp, set] = useSearchParams(); return <Segmented value={sp.get('period') ?? 'month'} items={[['today', 'Today'], ['week', 'Week'], ['month', 'Month'], ['quarter', 'Quarter'], ['year', 'Year']]} onChange={(p) => set((s) => { s.set('period', p); return s }, { replace: true })} /> }
function useScreen(path: string) { const [sp] = useSearchParams(), period = sp.get('period') ?? 'month'; return useQuery({ queryKey: ['screen', path, period], queryFn: () => api(`${path}${qs({ period })}`), placeholderData: (p: any) => p }) }

export function Backorders() {
  const [sp, set] = useSearchParams(), only = sp.get('unasked') ?? '', page = sp.get('page') ?? '1'
  const { data: d, error, refetch } = useQuery({ queryKey: ['backorders', only, page], queryFn: () => api(`/sales/backorders${qs({ unasked: only || undefined, page })}`), placeholderData: (p: any) => p }), go = useNavigate(), [of, setOf] = useState<any>(null)
  if (!d) return error ? <Failed error={error} retry={refetch} /> : <Loading rows={9} />
  const rows = d.items.map((x: any) => ({ ...x, asked: x.request ? `${x.request}, ${words(x.request_status).toLowerCase()}` : 'Not requested', bought: x.purchase ? `${x.purchase}, ${words(x.purchase_status).toLowerCase()}` : '' }))
  return (
    <Page title="Backorder tracker" sub="Order lines without stock, the requisition each one led to, and the purchase order behind it." actions={<Segmented value={only} items={[['', 'All'], ['1', 'Not requested']]} onChange={(v) => set(v ? { unasked: v } : {}, { replace: true })} />}>
      <div className="card overflow-hidden"><Rows rows={rows} onRow={setOf} empty="No order is waiting for stock." columns={[c('no', 'Order'), c('customer', 'Customer'), c('product', 'Product'), c('qty', 'Ordered', 'qty'), c('reserved', 'Reserved', 'qty'), c('missing', 'Missing', 'qty'), c('incoming', 'Incoming', 'qty'), c('asked', 'Requisition'), c('bought', 'Purchase order'), c('due', 'Expected', 'date')]} /><Pager d={d} /></div>
      <Trail of={of} close={() => setOf(null)} go={go} />
    </Page>
  )
}

/** Backorder, then its requisition, then the purchase order. Purchase keeps the papers; Sales reads where they stand. */
function Trail({ of: x, close, go }: { of: any; close: () => void; go: (l: string) => void }) {
  const steps = x ? [
    { a: 'Backorder', no: x.no, tag: 'waiting', text: `${qty(x.missing)} of ${qty(x.qty)} missing for ${x.customer}`, on: true },
    { a: 'Purchase requisition', no: x.request, tag: x.request_status, text: 'Purchase has not been asked yet.', on: !!x.request },
    { a: 'Purchase order', no: x.purchase, tag: x.purchase_status, text: x.purchase ? (x.due ? `Expected ${shortDay(x.due)}` : 'No date from the supplier yet') : 'Not ordered from a supplier yet.', on: !!x.purchase },
  ] : []
  return <Sheet open={!!x} onClose={close} title={x?.product ?? ''} sub="From the order to the supplier" footer={x && <Btn tone="primary" onClick={() => go(x.link)}>Open the order</Btn>}><ol className="grid pt-1">{steps.map((s, i) => <li key={s.a} className="relative pb-5 pl-7 last:pb-0" style={{ opacity: s.on ? 1 : 0.65 }}><span className="absolute top-[5px] left-0 size-3 rounded-full" style={{ background: s.on ? 'var(--line)' : 'var(--mute-bg)' }} />{i < 2 && <span className="absolute top-5 bottom-0 left-[5px] w-0.5" style={{ background: 'var(--rule)' }} />}<span className="soft block text-[13px]">{s.a}</span><span className="flex flex-wrap items-center gap-2"><b className="num font-semibold">{s.no ?? 'None'}</b>{s.on && s.tag && <Tag v={s.tag} />}</span>{(s.a !== 'Purchase requisition' || !s.on) && <span className="soft block text-[13.5px]">{s.text}</span>}</li>)}</ol></Sheet>
}

export function Team() {
  const { data: d, error, refetch } = useScreen('/sales/team')
  if (!d) return error ? <Failed error={error} retry={refetch} /> : <Loading rows={9} />
  return (
    <Page title="Team performance" sub="Sales from posted invoices, before tax. Collection counts money received against each person's invoices." actions={<Period />}>
      <Panel title="By employee"><People rows={d.people} /></Panel>
      <G cols="lg:grid-cols-2 xl:grid-cols-3">
        <ChartCard title="By product" data={d.products} cols={val}><Bars data={d.products} /></ChartCard>
        <ChartCard title="By segment" data={d.segments} cols={val}><Bars data={d.segments} /></ChartCard>
        <Panel title="Targets running now" side={<All to="/app/sales/targets" />}><Targets rows={d.targets} /></Panel>
      </G>
    </Page>
  )
}

export function DealerDesk() {
  const [sp, set] = useSearchParams(), open = sp.get('show') ?? 'open', page = sp.get('page') ?? '1', period = sp.get('period') ?? 'month', go = useNavigate()
  const { data: d, error, refetch } = useQuery({ queryKey: ['dealer-desk', open, page, period], queryFn: () => api(`/sales/dealer-orders${qs({ period, page, waiting: open === 'open' ? 1 : undefined })}`), placeholderData: (p: any) => p })
  if (!d) return error ? <Failed error={error} retry={refetch} /> : <Loading rows={9} />
  const rows = d.items.map((x: any) => ({ ...x, took: d.rule ? hours(x.hours) : 'Not decided' }))
  return (
    <Page title="Dealer order desk" sub={fillNote(d.rule)} actions={<><Segmented value={open} items={[['open', 'To fill'], ['all', 'All']]} onChange={(v) => set((s) => { s.set('show', v); s.delete('page'); return s }, { replace: true })} /><Period /></>}>
      <div className="card mb-4 pt-4 pb-1"><Facts rows={[['Received in this period', qty(d.received)], ['Not filled yet', qty(d.waiting)], ['Average time to fill', d.rule ? hours(d.hours) : 'Not decided']]} /></div>
      <div className="card overflow-hidden"><Rows rows={rows} onRow={(r) => go(r.link)} empty={open === 'open' ? 'No dealer order is waiting.' : 'No dealer has ordered yet.'} columns={[c('no', 'Order'), c('customer', 'Dealer'), c('person', 'Salesperson', 'person'), c('created_at', 'Received', 'datetime'), c('filled_at', 'Filled', 'datetime'), c('took', 'Time so far or taken'), c('total', 'Total', 'money'), c('status', 'Status', 'status')]} /><Pager d={d} /></div>
    </Page>
  )
}

// ================================================================== D4 Employee and Field Sales
export function SalesMe() {
  const q = useDash('sales/me'), d = q.d, { punch, sheets } = usePunch(), { can } = useSession(), day = useQuery({ queryKey: ['punch'], queryFn: () => api('/hr/today') }).data
  if (!d) return <Wait q={q} />
  const at = day?.record, left = d.visits.filter((v: any) => ['planned', 'in_progress'].includes(v.status)).length
  return (
    <Page title={`${hello()}, ${d.name.split(' ')[0]}`} sub={`${left ? `${left} ${left === 1 ? 'visit' : 'visits'}` : 'No visits'} and ${d.todo.length || 'no'} ${d.todo.length === 1 ? 'follow-up' : 'follow-ups'} left today.`} actions={q.picker}>
      {sheets}
      <Strip items={d.cards} />
      <div className="grid items-start gap-4 lg:grid-cols-2 xl:grid-cols-3">
        <Panel title="My day">
          <div className="mx-[18px] mt-1 mb-2 flex items-center gap-3 rounded-xl p-3" style={{ background: 'var(--sunk)' }}><Icon name="calendar-check" size={18} /><span className="flex-1"><b className="block font-semibold">Attendance</b><span className="soft num text-[13.5px]">{at?.out_at ? `In ${at.in_at}, out ${at.out_at}` : at ? `In at ${at.in_at}` : 'Not marked yet today'}</span></span>{!at?.out_at && <GoBtn to="/app/mine">{at ? 'Mark out' : 'Mark in'}</GoBtn>}</div>
          <p className="label flex items-center justify-between px-[18px] pt-2">Visit plan<All to="/app/sales/visits" /></p>
          {d.visits.length ? <ul className="px-[18px] pb-2">{d.visits.map((v: any) => <li key={v.id} className="flex flex-wrap items-center gap-2 border-b py-2.5 last:border-0 rule"><span className="min-w-[130px] flex-1"><b className="block font-semibold">{v.party}</b><span className="soft text-[13.5px]">{time(v.planned_at)}, {v.purpose}</span></span><Tag v={v.status} />{punch(v)}</li>)}</ul> : <Note>No visit is planned today.</Note>}
          <p className="label flex items-center justify-between px-[18px] pt-2">Follow-ups due<All to="/app/sales/followups" /></p>
          {d.todo.length ? <ul className="px-[18px] pb-3">{d.todo.map((t: any) => <li key={t.id} className="flex items-center gap-3 border-b py-2.5 last:border-0 rule"><span className="flex-1">{t.lead_id || t.customer_id ? <Link className="block font-semibold hover:underline" to={t.lead_id ? `/app/sales/leads/${t.lead_id}` : `/app/sales/customers/${t.customer_id}`}>{t.party}</Link> : <b className="block font-semibold">{t.subject}</b>}<span className="soft text-[13.5px]">{t.subject}, {shortDay(t.due_at)}</span></span><Done id={t.id} /></li>)}</ul> : <Note>Nothing is due today.</Note>}
        </Panel>
        <Parties />
        <StockPrice />
        <Panel title="Estimate, quotation and order">
          <div className="flex flex-wrap gap-2 px-[18px] pt-1 pb-2">{can('quotation.edit') && <><GoBtn to="/app/sales/estimates/new/edit">New estimate</GoBtn><GoBtn to="/app/sales/quotations/new/edit">New quotation</GoBtn></>}{can('order.edit') && <GoBtn to="/app/sales/orders/new/edit">New order</GoBtn>}<GoBtn to="/app/sales/share">Share a PDF</GoBtn></div>
          <Items empty="Your estimates, quotations and orders appear here." rows={d.papers.map((x: any) => ({ id: `${x.type}${x.id}`, a: x.customer, b: x.no, c: short(x.total), s: x.status, link: `/app/doc/${x.type}/${x.id}` }))} />
          <p className="flex gap-4 px-[18px] pb-4"><All to="/app/sales/quotations" /><Link className="linkish text-[13.5px]" to="/app/sales/orders">Order status</Link></p>
        </Panel>
        <Panel title="Visit log" side={d.can.visit && <AddVisit />}>
          {d.log.length ? <ul className="px-[18px] pt-1 pb-3">{d.log.map((v: any) => <li key={v.id} className="border-b py-2.5 last:border-0 rule"><Link to={`/app/doc/visit/${v.id}`} className="flex flex-wrap items-center gap-2 hover:underline"><b className="flex-1 font-semibold">{v.party}</b><Tag v={v.outcome ?? v.status} /></Link><p className="soft num mt-0.5 flex flex-wrap items-center gap-x-3 text-[13.5px]"><span>{moment(v.in_at)}{v.out_at && ` to ${time(v.out_at)}`}</span><span className="inline-flex items-center gap-1"><MapPin size={13} />{v.placed ? 'Location saved' : 'No location'}</span><span className="inline-flex items-center gap-1"><Camera size={13} />{v.files ? `${v.files} ${v.files === 1 ? 'file' : 'files'}` : 'No photo'}</span></p>{v.notes && <p className="mt-1 text-[14px]">{v.notes}</p>}{v.next_followup_on && <p className="soft text-[13.5px]">Next: {shortDay(v.next_followup_on)}</p>}</li>)}</ul> : <Empty title="No visit yet" icon="map-pin">Visits you check in to are listed here.</Empty>}
        </Panel>
        <Panel title="My performance" side={<All to="/app/sales/targets" />}>
          <Targets rows={d.targets} /><p className="label px-[18px] pb-2">Sales by product</p><div className="px-[18px] pb-4">{d.products.length ? <Bars data={d.products} /> : <p className="soft">Nothing invoiced in this period.</p>}</div>
          <p className="label px-[18px] pb-2">Sales by customer</p><div className="px-[18px] pb-4">{d.buyers.length ? <Bars data={d.buyers} /> : <p className="soft">Nothing invoiced in this period.</p>}</div>
          <p className="label px-[18px] pb-1">Incentive statement</p><Items empty="No incentive has been worked out yet." rows={d.incentives.map((x: any) => ({ id: x.id, a: x.no, c: money(x.amount), s: x.status, link: `/app/doc/incentive/${x.id}` }))} />
        </Panel>
        <Sync conflicts={d.conflicts} />
      </div>
    </Page>
  )
}
const AddVisit = () => <FormBtn icon="map-pin" label="Add visit" title="Plan a visit" path="/visits" fields={[{ name: 'lead_id', label: 'Lead', pick: 'lead', required: true }, { name: 'planned_at', label: 'When', kind: 'datetime', required: true, value: `${iso()}T10:00` }, { name: 'purpose', label: 'Purpose', required: true }]} />
const Find = ({ value, set, label }: { value: string; set: (v: string) => void; label: string }) => <div className="relative mx-[18px] mt-1 mb-2"><Search size={16} className="faint absolute top-1/2 left-3 -translate-y-1/2" /><input type="search" className="input !pl-9" placeholder={label} aria-label={label} value={value} onChange={(e) => set(e.target.value)} /></div>

function Parties() {
  const [q, set] = useState(''), term = useDebounced(q), go = useNavigate(), { data, error } = useQuery({ queryKey: ['parties', term], queryFn: () => api(`/sales/parties${qs({ search: term })}`), placeholderData: (p: any) => p })
  return <Panel title="Customers and dealers" side={<All to="/app/sales/customers" />}><Find value={q} set={set} label="Name, city or phone" />
    {error ? <Note>The list could not be read.</Note> : !data ? <Loading rows={3} /> : !data.items.length ? <Note>No customer of yours matches.</Note> : <ul className="px-2 pb-3">{data.items.map((x: any) => <li key={x.id}><button className="w-full rounded-xl px-2.5 py-2 text-left transition-colors hover:bg-(--mute-bg)" onClick={() => go(`/app/sales/customers/${x.id}?tab=ledger`)}><span className="flex items-baseline gap-2"><b className="flex-1 truncate font-semibold">{x.name}</b>{x.dealer && <Tag v="Dealer" />}<b className="num">{Number(x.owed) ? short(x.owed) : 'Owes nothing'}</b></span>{Number(x.owed) > 0 && <span className="soft num mt-1 flex flex-wrap gap-x-3 text-[12.5px]">{[['0-15 days', x.a], ['16-30', x.b], ['31-60', x.c], ['Over 60', x.d]].filter(([, v]) => Number(v)).map(([k, v]) => <span key={k}>{k}: {short(v)}</span>)}</span>}</button></li>)}</ul>}</Panel>
}

const Shot = ({ x, big }: { x: any; big?: boolean }) => <span className={cx('grid shrink-0 place-items-center overflow-hidden rounded-lg', big ? 'h-[190px] w-full' : 'size-11')} style={{ background: 'var(--sunk)' }}>{x.photo ? <img src={`/api/products/${x.photo}`} alt={x.name} loading="lazy" className="h-full w-full bg-white object-contain" /> : <Icon name="package" size={big ? 34 : 18} />}</span>
function StockPrice() {
  const l = useLookups(), [cat, setCat] = useState(''), [brand, setBrand] = useState(''), [who, setWho] = useState<any>(null)
  const [q, set] = useState(''), term = useDebounced(q), [sku, setSku] = useState<any>(null), { data, error } = useQuery({ queryKey: ['stock-price', term, cat, brand], queryFn: () => api(`/sales/stock${qs({ search: term, category_id: cat, brand })}`), placeholderData: (p: any) => p })
  const d = useQuery({ queryKey: ['stock-sku', sku?.id, who], queryFn: () => api(`/sales/stock/${sku.id}${qs({ customer_id: who })}`), enabled: !!sku }).data
  return <Panel title="Products, stock and price"><Find value={q} set={set} label="Product, SKU or brand" />
    <div className="mx-[18px] mb-2 grid grid-cols-2 gap-2"><select className="input input-sm" aria-label="Category" value={cat} onChange={(e) => setCat(e.target.value)}><option value="">All categories</option>{l.categories?.map((x: any) => <option key={x.value} value={x.value}>{x.label}</option>)}</select><select className="input input-sm" aria-label="Brand" value={brand} onChange={(e) => setBrand(e.target.value)}><option value="">All brands</option>{l.brands?.map((x: any) => <option key={x.value} value={x.value}>{x.label}</option>)}</select></div>
    {error ? <Note>The list could not be read.</Note> : !data ? <Loading rows={3} /> : !data.items.length ? <Note>No product matches.</Note> : <ul className="px-2 pb-3">{data.items.map((x: any) => <li key={x.id}><button className="flex w-full items-center gap-3 rounded-xl px-2.5 py-2 text-left transition-colors hover:bg-(--mute-bg)" onClick={() => setSku(x)}><Shot x={x} /><span className="min-w-0 flex-1"><b className="block truncate font-semibold">{x.name}</b><span className="soft num text-[13px]">{x.price ? money(x.price) : 'No price yet'}</span></span><Tag v={Number(x.free) > 0 ? `${qty(x.free)} in stock` : 'Out of stock'} tone={Number(x.free) > 0 ? 'good' : 'bad'} /></button></li>)}</ul>}
    <Sheet open={!!sku} onClose={() => setSku(null)} title={sku?.name ?? ''} sub={sku?.sku}>{!d ? <Loading rows={4} /> : <div className="grid gap-5 pt-1">
      {d.photo && <Shot x={d} big />}
      <div><p className="soft text-[14px]">{[d.category, d.brand, d.hsn && `HSN ${d.hsn}`, `GST ${Number(d.tax)}%`].filter(Boolean).join(', ')}</p>{d.description && <p className="pt-1.5 whitespace-pre-line">{d.description}</p>}</div>
      <div><h3 className="pb-1">Stock by warehouse</h3><Rows rows={d.places} empty="None in any warehouse." columns={[c('name', 'Warehouse'), c('free', 'Free', 'qty'), c('reserved', 'Reserved', 'qty')]} />{Number(d.incoming) > 0 && <p className="soft pt-1">{qty(d.incoming)} more on order.</p>}</div>
      <div><h3 className="pb-1">Approved prices</h3><p className="label pb-1.5">Price for a customer</p><Picker kind="customer" value={who} onChange={setWho} placeholder="Everyone" /><p className="flex justify-between py-2"><span className="soft">{d.customer ? `Price for ${d.customer}` : 'Price today'}</span><b className="num">{d.price ? money(d.price) : 'Not set'}</b></p>{d.prices.length > 0 && <Rows rows={d.prices.map((x: any) => ({ ...x, group: x.group ?? 'Everyone' }))} columns={[c('name', 'Price list'), c('group', 'For'), c('min_qty', 'From', 'qty'), c('price', 'Price', 'money')]} />}</div>
      <GoBtn to={`/app/sales/orders/new/edit?product_id=${d.id}${who ? `&customer_id=${who}` : ''}`} need="order.edit">Order this product</GoBtn></div>}</Sheet></Panel>
}

function Sync({ conflicts }: { conflicts: any[] }) {
  const { down, waiting, busy } = useOffline(), toast = useToast(), client = useQueryClient(), go = useNavigate()
  const settle = async (x: any, choice: string) => { try { const r = await api(`/sales/conflicts/${x.id}`, { choice }); toast(r.message); client.invalidateQueries(); if (r.open) go(r.open) } catch (e) { toast(problem(e), 'bad') } }
  const send = async () => { const r = await sendWaiting(); toast(r.sent ? `${r.sent} sent.` : 'Nothing could be sent now. It is tried again by itself.', r.sent ? undefined : 'bad') }
  return <Panel title="Offline and sync"><div className="mx-[18px] mt-1 mb-3 flex items-center gap-3 rounded-xl p-3" style={{ background: 'var(--sunk)' }}>{down ? <CloudOff size={18} /> : <CloudUpload size={18} />}<span className="flex-1"><b className="block font-semibold">{down ? 'No internet' : waiting.length ? 'Waiting to be sent' : 'Everything is sent'}</b><span className="soft text-[13.5px]">{waiting.length ? `${waiting.length} ${waiting.length === 1 ? 'draft' : 'drafts'} on this phone` : 'Orders, estimates, quotations, visits, follow-ups and leads are saved here when there is no internet.'}</span></span>{waiting.length > 0 && <Btn size="sm" busy={busy} disabled={down} onClick={send}>Send now</Btn>}</div>
    {waiting.length > 0 && <ul className="px-[18px] pb-3">{waiting.map((j) => <li key={j.id} className="py-1.5"><b className="font-semibold">{nameOf(j)}{j.label && `: ${j.label}`}</b><span className="soft block text-[13.5px]">{moment(j.at)}</span>{j.error && <Flag tone="bad">{j.error}</Flag>}</li>)}</ul>}
    {conflicts.length > 0 ? <ul className="grid gap-2 px-[18px] pb-4">{conflicts.map((x) => <li key={x.id} className="rounded-xl p-3" style={{ background: 'var(--sunk)' }}><b className="block">{x.title}</b><p className="soft py-1 text-[13.5px] whitespace-pre-line">{x.why}</p><span className="flex flex-wrap gap-2">{x.choices?.includes('again') && <Btn size="sm" tone="primary" onClick={() => settle(x, 'again')}>Send again</Btn>}{x.choices?.includes('today') && <Btn size="sm" onClick={() => settle(x, 'today')}>Send with today's prices</Btn>}<FormBtn label="Do not send" title="Close this without sending" sub="What you typed stays on the record." path={`/sales/conflicts/${x.id}`} submit="Close it" fields={[{ name: 'note', label: 'What was kept', kind: 'textarea', required: true }]} pack={(v) => ({ ...v, choice: 'drop' })} /></span></li>)}</ul> : <Note>No conflict to resolve.</Note>}</Panel>
}

// ------------------------------------------------------------------ PDF share centre
/** Hands a PDF to WhatsApp or any other app on a phone. On a computer the file is downloaded and WhatsApp opens beside it. */
export function useShare() {
  const me = useMe(), toast = useToast(), files = (() => { try { return !!navigator.canShare?.({ files: [new File(['x'], 'x.pdf', { type: 'application/pdf' })] }) } catch { return false } })() && matchMedia('(pointer: coarse)').matches
  return async (path: string, name: string, text: string, phone?: string | null) => {
    const say = `${text}\n${me.company.name}`, n = (phone ?? '').replace(/\D/g, '')
    const by = (via: string) => `${path}${path.includes('?') ? '&' : '?'}via=${via}` // the server writes down how it left
    if (!files) { download(by('whatsapp')); window.open(`https://wa.me/${n.length === 10 ? `91${n}` : n}?text=${encodeURIComponent(say)}`, '_blank', 'noopener'); return toast('The PDF is downloaded. Attach it in WhatsApp.') }
    try { const r = await fetch('/api' + by('app'), { headers: { 'x-erp': '1' } }); if (!r.ok) throw new Error((await r.json().catch(() => null))?.message); await navigator.share({ files: [new File([await r.blob()], `${name.replace(/\//g, '-')}.pdf`, { type: 'application/pdf' })], text: say }) } catch (e: any) { if (e?.name !== 'AbortError') toast(e instanceof Error && e.message && e.name === 'Error' ? e.message : 'The PDF could not be shared. Download it and send it by hand.', 'bad') }
  }
}
export function Share() {
  const [sp, set] = useSearchParams(), kind = sp.get('kind') ?? 'quotation', [q, setQ] = useState(''), term = useDebounced(q), share = useShare(), go = useNavigate(), { can } = useSession()
  const { data, error, refetch } = useQuery({ queryKey: ['share', kind, term], queryFn: () => api(`/sales/share${qs({ kind, search: term })}`) }), log = useQuery({ queryKey: ['shared'], queryFn: () => api('/sales/shared') }).data
  return (
    <Page title="PDF share centre" sub="Send a customer their estimate, quotation, order or invoice. A ledger is sent from the customer's own page." actions={<><Segmented value={kind} items={[['estimate', 'Estimates'], ['quotation', 'Quotations'], ['order', 'Orders'], ['invoice', 'Invoices']]} onChange={(k) => set({ kind: k }, { replace: true })} />{can('quotation.edit') && <GoBtn to="/app/sales/estimates/new/edit">New estimate</GoBtn>}</>}>
      <div className="card pt-4 pb-2"><Find value={q} set={setQ} label="Number or customer" />
        {error ? <Failed error={error} retry={refetch} /> : !data ? <Loading rows={5} /> : !data.items.length ? <Empty title={`No ${kind} to share`} icon="file-text">{kind === 'estimate' ? 'Your estimates appear here. One with a discount that needs approval is sent as a quotation.' : kind === 'quotation' ? 'Quotations appear here once they are approved.' : 'They appear here once they are confirmed.'}</Empty> : <ul className="px-[18px]">{data.items.map((x: any) => <li key={x.id} className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b py-3 last:border-0 rule"><button className="min-w-[170px] flex-1 text-left hover:underline" onClick={() => go(`/app/doc/${kind}/${x.id}`)}><b className="block font-semibold">{x.customer}</b><span className="soft num text-[13.5px]">{x.no}, {shortDay(x.on)}{x.shared_at && `. Last shared ${moment(x.shared_at)}`}</span></button><b className="num">{money(x.total)}</b><Tag v={x.status} /><span className="flex gap-2"><Btn size="sm" tone="primary" onClick={() => share(`/pdf/${kind}/${x.id}`, x.no, `${words(kind)} ${x.no} for ${x.customer}, ${money(x.total)}`, x.phone)}><MessageCircle size={15} />WhatsApp</Btn><Btn size="sm" onClick={() => download(`/pdf/${kind}/${x.id}`)} aria-label={`Download ${x.no}`}><Download size={15} />PDF</Btn></span></li>)}</ul>}
      </div>
      <Panel title="What you shared" className="mt-4">{log?.items.length ? <ul className="px-[18px] pb-3">{log.items.map((x: any) => <li key={x.id} className="flex items-center gap-3 border-b py-2.5 last:border-0 rule"><span className="flex-1"><b className="block font-semibold">{x.title}</b><span className="soft text-[13.5px]">{moment(x.at)}</span></span><Tag v={x.how} /></li>)}</ul> : <Note>Papers you download or send are listed here.</Note>}</Panel>
    </Page>
  )
}

/** The customer's account, line by line, with its PDF. */
export function Ledger({ id, name, phone }: { id: any; name: string; phone?: string | null }) {
  const { data: d, error } = useQuery({ queryKey: ['ledger', id], queryFn: () => api(`/customers/${id}/ledger`) }), share = useShare(), pdf = `/customers/${id}/ledger?export=pdf`
  if (!d) return error ? <Note>The ledger could not be read.</Note> : <Loading rows={4} />
  return <><div className="flex flex-wrap items-center gap-2 px-[18px] pb-3"><span className="flex-1">Balance <b className="num">{money(d.balance)}</b></span><Btn size="sm" onClick={() => share(pdf, `Ledger ${name}`, `Ledger of ${name}, balance ${money(d.balance)}`, phone)}><Share2 size={15} />Share</Btn><Btn size="sm" onClick={() => download(pdf)}><Download size={15} />PDF</Btn></div><Rows rows={d.items} empty="Nothing has been billed yet." columns={[c('date', 'Date', 'date'), c('what', 'Entry'), c('no', 'Number'), c('billed', 'Billed', 'money'), c('paid', 'Paid', 'money'), c('balance', 'Balance', 'money')]} /></>
}

/** M16: one's own results for the day, the month and the financial year. */
export function MyResults() {
  const [at, set] = useState('month'), { data, error } = useQuery({ queryKey: ['my-results'], queryFn: () => api('/sales/me/performance') }), x = data?.items.find((i: any) => i.key === at), me = useMe()
  return <Panel title="My results" side={<Segmented value={at} items={[['day', 'Today'], ['month', 'Month'], ['year', 'Financial year']]} onChange={set} />}>
    {!x ? error ? <Note>Your results could not be read.</Note> : <Loading rows={3} /> : <>
      <dl className="grid grid-cols-2 gap-2 px-[18px] pt-1 pb-3">{[['Sales', money(x.did.revenue)], ['Orders', qty(x.did.orders)], ['Leads won', qty(x.did.conversions)], ['Visits done', qty(x.did.visits)], ['Collected', money(x.did.collection)]].map(([a, b]) => <div key={a} className="rounded-xl px-3 py-2.5" style={{ background: 'var(--sunk)' }}><dt className="soft text-[12.5px]">{a}</dt><dd className="display num mt-1 text-[20px]">{b}</dd></div>)}</dl>
      {x.targets.length ? <Targets rows={x.targets.map((t: any) => ({ ...t, who: me.name, kind: 'person' }))} /> : <Note>{{ day: 'No target is set for today.', month: 'No monthly target is set.', year: 'No target is set for the financial year.' }[at]}</Note>}</>}
  </Panel>
}
