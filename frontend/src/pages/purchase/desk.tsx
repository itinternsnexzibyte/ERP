import { useQuery } from '@tanstack/react-query'
import { ArrowDownRight, ArrowRight, ArrowUpRight } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { api } from '@/lib/api'
import { moment, money, qty, short, shortDay, words, type Col } from '@/lib/format'
import { Bars } from '@/ui/charts'
import { Loading, Page, Panel, Segmented, Sheet, Tag } from '@/ui/kit'
import { DataTable, Rows } from '@/ui/table'
import { All, Facts, G, Items, Note, useDash, Wait } from '../dashboards'
import { GoBtn } from '../lists'

/** Dashboard D6 (Purchase): the seven panels of the specification and nothing else. */
const c = (key: string, label: string, kind = 'text'): Col => ({ key, label, kind }) as Col
const P = '/app/purchase'

export function Purchase() {
  const q = useDash('purchase'), d = q.d, [sku, setSku] = useState<number | null>(null), go = useNavigate()
  if (!d) return <Wait q={q} />
  const f = (n: any, to: string) => <Link to={to}>{qty(n)}</Link>
  return (
    <Page title="Purchase home" actions={<><GoBtn to={`${P}/orders/new/edit`} need="po.edit">New purchase order</GoBtn>{q.picker}</>}>
      <G>
        <Panel title="Requisition queue" side={<All to={`${P}/requisitions?open=1`} />}><Facts rows={[['To review', f(d.requisitions.waiting, `${P}/requisitions?status=pending_approval`), d.requisitions.waiting ? 'warn' : ''], ['Raised by the system', qty(d.requisitions.auto)], ['Typed in', qty(d.requisitions.manual)]]} />
          <Items empty="No requisition is waiting." rows={d.requisitions.rows.map((x: any) => ({ id: x.id, a: x.customer ? `${x.customer}, ${x.order}` : x.justification ?? x.no, b: `${x.no}, ${words(x.source).toLowerCase()}${x.required_on ? `, needed by ${shortDay(x.required_on)}` : ''}`, s: x.status, link: x.link }))} /></Panel>
        <Panel title="Purchase orders" side={<All to={`${P}/orders?open=1`} />}><Facts rows={[['Open', f(d.orders.open, `${P}/orders?open=1`)], ['Supplier to confirm', f(d.orders.confirm, `${P}/orders?status=sent,clarification`), d.orders.confirm ? 'warn' : ''], ['Delayed', f(d.orders.late, `${P}/orders?late=1`), d.orders.late ? 'bad' : '']]} />
          <Note>Still to come: <b className="num">{qty(d.orders.units)}</b> units worth <b className="num">{money(d.orders.value, false)}</b>.</Note>
          <Items empty="No open purchase order." rows={d.orders.rows.map((x: any) => ({ id: x.id, a: x.supplier, b: `${x.no}${x.due ? `, due ${shortDay(x.due)}` : ''}`, s: x.late ? 'delayed' : x.status, link: x.link }))} /></Panel>
        <Panel title="Reorder" side={<All to={`${P}/reorder`} />}><Facts rows={[['Products to buy', qty(d.reorder.count), d.reorder.count ? 'warn' : ''], ['Short for customers', qty(d.reorder.short), d.reorder.short ? 'bad' : '']]} />
          <Items empty="Every product is above its minimum." rows={d.reorder.rows.map((x: any) => ({ id: `${x.product_id}-${x.warehouse_id}`, a: x.name, b: `${qty(x.free)} free, minimum ${qty(x.reorder_level)}, maximum ${qty(x.max_stock)}`, c: `Buy ${qty(x.suggested)}`, link: `${P}/reorder` }))} />{d.reorder.count > 0 && <div className="px-[18px] pb-4"><GoBtn to={`${P}/reorder`} need="pr.edit">Create requisition</GoBtn></div>}</Panel>
        <Panel title="Price guidance" className="lg:col-span-2 xl:col-span-3"><Guide rows={d.prices} open={(r) => setSku(r.id)} /><Note>Advice only. The expected rate is a straight line through your own purchases of the last 12 months, 30 days ahead. It needs at least three purchases; more of them close to that line give a higher confidence.</Note></Panel>
        <Panel title="GRN and quality" side={<All to={`${P}/grn`} />}><Facts rows={[['Due', f(d.goods.due, `${P}/grn`)], ['Partly received', f(d.goods.partial, `${P}/orders?status=partially_received`)], ['To put away', qty(d.goods.putaway)]]} /><Facts rows={[['Damaged', qty(d.goods.damaged), Number(d.goods.damaged) ? 'bad' : ''], ['Rejected', qty(d.goods.rejected), Number(d.goods.rejected) ? 'bad' : '']]} />
          <Items empty="No receipt needs attention." rows={d.goods.rows.map((x: any) => ({ id: x.id, a: x.supplier, b: `${x.no}, ${shortDay(x.received_on)}${Number(x.bad) ? `, ${qty(x.bad)} damaged or rejected` : ''}`, s: x.status, link: x.link }))} /></Panel>
        <Panel title="Invoice matching" side={<All to={`${P}/invoices`} />}><Facts rows={[['Mismatch', f(d.matching.mismatch, `${P}/invoices?status=mismatch`), d.matching.mismatch ? 'bad' : ''], ['To verify', f(d.matching.waiting, `${P}/invoices?status=submitted,matched`)]]} />
          <Items empty="Every invoice agrees with its order and receipt." rows={d.matching.rows.map((x: any) => ({ id: x.id, a: `${x.supplier}, ${x.invoice_no}`, b: `${x.po}: ${x.why.join(', ') || 'see the checks'} differs`, c: 'Resolve', link: x.link }))} /></Panel>
        <Panel title="Recent activity"><Items empty="Nothing has happened yet." rows={d.activity.map((x: any, i: number) => ({ id: i, a: `${words(x.kind === 'po' ? 'purchase order' : x.kind === 'grn' ? 'goods receipt' : x.kind)} ${x.no}`, b: `${moment(x.at)}${x.by ? `, ${x.by}` : ''}`, s: x.status, link: x.link }))} /></Panel>
        <Panel title="Supplier payables" side={<All to={`${P}/suppliers`} />}><Facts rows={[['Owed now', short(d.payables.total)], ['Committed on orders', short(d.payables.committed)]]} /><div className="px-[18px] pb-3"><Bars data={d.payables.ageing} /></div><p className="label px-[18px] pt-1 pb-1">Payment calendar</p>
          <Items empty="Nothing is due." rows={d.payables.calendar.map((x: any) => ({ id: x.id, a: x.supplier, b: `${x.invoice_no}, ${x.due_on ? `${x.late ? 'was due' : 'due'} ${shortDay(x.due_on)}` : 'no due date'}`, c: short(x.owed), link: x.link }))} /></Panel>
      </G>
      <RateHistory id={sku} close={() => setSku(null)} go={go} />
    </Page>
  )
}

const Trend = ({ v }: { v: string | null }) => (v ? <span className="inline-flex items-center gap-1">{v === 'up' ? <ArrowUpRight size={15} /> : v === 'down' ? <ArrowDownRight size={15} /> : <ArrowRight size={15} />}{v === 'up' ? 'Rising' : v === 'down' ? 'Falling' : 'Same'}</span> : <span className="faint">First purchase</span>)
const Sure = ({ v }: { v: string | null }) => (v ? <Tag v={words(v)} tone={v === 'high' ? 'good' : v === 'medium' ? 'info' : 'warn'} /> : null)
/** Last rate, supplier, trend and the rate to expect. Used on the dashboard and beside a purchase order while it is written. */
export function Guide({ rows, open }: { rows: any[]; open?: (r: any) => void }) {
  if (!rows.length) return <p className="soft px-[18px] py-5">Nothing has been bought yet.</p>
  return <div className="overflow-auto"><table className="grid-table stack"><thead><tr><th>Product</th><th className="r">Last rate</th><th>Last supplier</th><th>Trend</th><th className="r">Expected rate</th><th>Confidence</th><th className="r">Selling price</th></tr></thead><tbody>{rows.map((r) => <tr key={r.id} className={open && 'click'} onClick={() => open?.(r)}>
    <td data-l="Product" className="min-w-[180px] !whitespace-normal">{r.name}</td><td data-l="Last rate" className="r num">{r.last ? money(r.last) : 'None'}</td><td data-l="Last supplier">{r.supplier ? `${r.supplier}, ${shortDay(r.last_on)}` : ''}</td><td data-l="Trend"><Trend v={r.trend} /></td><td data-l="Expected rate" className="r num">{r.expect ? money(r.expect) : 'None'}</td><td data-l="Confidence"><Sure v={r.confidence} /></td><td data-l="Selling price" className="r num">{r.sells ? money(r.sells) : 'None'}</td></tr>)}</tbody></table></div>
}
function RateHistory({ id, close, go }: { id: number | null; close: () => void; go: (l: string) => void }) {
  const d = useQuery({ queryKey: ['rates', id], queryFn: () => api(`/purchase/prices/${id}`), enabled: !!id }).data
  return <Sheet open={!!id} onClose={close} title={d?.name ?? 'Rate history'} sub="What was paid, supplier by supplier" wide>{d ? <div className="grid gap-5">
    <Facts rows={[['Last rate', d.last ? money(d.last) : 'None'], ['Expected in 30 days', d.expect ? money(d.expect) : 'None'], ['Confidence', d.confidence ? words(d.confidence) : 'None']]} />
    <div><p className="label px-[18px] pb-1">By supplier</p><Rows rows={d.suppliers} columns={[c('supplier', 'Supplier'), c('agreed', 'Agreed rate', 'money'), c('last', 'Last rate', 'money'), c('low', 'Lowest', 'money'), c('qty', 'Quantity', 'qty'), c('value', 'Value', 'money')]} onRow={(r) => go(`${P}/suppliers/${r.id}`)} /></div>
    <div><p className="label px-[18px] pb-1">Every purchase</p><Rows rows={d.items.map((x: any, i: number) => ({ ...x, po: x.id, id: i }))} empty="Not bought yet." onRow={(r) => go(`/app/doc/po/${r.po}`)} columns={[c('no', 'Order'), c('order_on', 'Date', 'date'), c('supplier', 'Supplier'), c('qty', 'Quantity', 'qty'), c('rate', 'Rate', 'money'), c('value', 'Value', 'money')]} /></div></div> : <Loading rows={5} />}</Sheet>
}

/** Receipts as Purchase sees them. Only the warehouse can receive goods or change stock. */
export function Grn() {
  const [sp, set] = useSearchParams(), tab = sp.get('tab') ?? 'due'
  return <Page title="Goods receipts" sub={tab === 'due' ? 'Orders still to arrive, in full or in part. The warehouse receives them.' : 'Open a receipt to see its lines: accepted, damaged and rejected.'} actions={<Segmented value={tab} items={[['due', 'Due and partial'], ['done', 'Receipts']]} onChange={(t) => set({ tab: t }, { replace: true })} />}>
    {tab === 'due' ? <DataTable key="due" api="/expected-receipts" open={(r) => `/app/doc/po/${r.id}`} filters={[{ key: 'late', label: 'Delayed', options: [{ value: '1', label: 'Delayed' }] }]} /> : <DataTable key="done" api="/grns" dates open={(r) => `/app/doc/grn/${r.id}`} filters={[{ key: 'status', label: 'Status', options: ['draft', 'inspected', 'approved', 'posted'].map((v) => ({ value: v, label: words(v) })) }]} />}</Page>
}

/** Guidance beside a purchase order while it is being written. */
export function GuidePanel({ facts }: { facts: any[] }) {
  const [sku, setSku] = useState<number | null>(null)
  if (!facts.length) return null
  return <Panel title="Stock and price guidance"><div className="overflow-auto"><table className="grid-table stack"><thead><tr><th>Product</th>{['In stock', 'Reserved', 'On order', 'Minimum', 'Maximum', 'To buy', 'Stock value', 'Last quantity', 'Last value'].map((x) => <th key={x} className="r">{x}</th>)}</tr></thead><tbody>{facts.map((x) => <tr key={x.product_id}><td data-l="Product" className="min-w-[180px] !whitespace-normal">{x.name}</td>{([['In stock', x.on_hand], ['Reserved', x.reserved], ['On order', x.incoming], ['Minimum', x.min_stock], ['Maximum', x.max_stock], ['To buy', x.to_buy], ['Stock value', x.stock_value, 1], ['Last quantity', x.guide.last_qty], ['Last value', x.guide.last_value, 1]] as [string, any, number?][]).map(([a, b, m]) => <td key={a} data-l={a} className="r num">{b === null || b === undefined ? <span className="faint">Not set</span> : m ? money(b, false) : qty(b)}</td>)}</tr>)}</tbody></table></div><Guide rows={facts.map((x) => ({ ...x.guide, id: x.product_id, name: x.name, sells: x.sells }))} open={(r) => setSku(r.id)} /><Note>Advice only. Open a product for every rate paid, supplier by supplier.</Note><RateHistory id={sku} close={() => setSku(null)} go={(l) => window.open(l, '_blank', 'noopener')} /></Panel>
}
