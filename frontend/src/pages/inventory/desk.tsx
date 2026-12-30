import { useQuery } from '@tanstack/react-query'
import { useState, type ReactNode } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { api, qs } from '@/lib/api'
import { qty, shortDay, words, type Col } from '@/lib/format'
import { useLookups, useSession } from '@/lib/session'
import { Failed, Loading, Page, Panel, Segmented, Tag } from '@/ui/kit'
import { DataTable, Rows } from '@/ui/table'
import { All, Facts, G, Items, Lines, Strip, useDash, Wait } from '../dashboards'
import { FormBtn, GoBtn, Post } from '../lists'

/** Dashboard D7 (Inventory and Warehouse): the seven panels and six screens of the specification. */
const c = (key: string, label: string, kind = 'text'): Col => ({ key, label, kind }) as Col
const A = '/app/inventory'
const PLACES: [string, string][] = [['company', 'Company'], ['warehouse', 'Warehouse'], ['bin', 'Bin'], ['unit', 'Unit']]
const papers = (x: any) => [`Invoice ${x.invoice ? 'done' : 'missing'}`, x.irn === 'not_needed' ? 'IRN not needed' : `IRN ${x.irn === 'missing' ? 'missing' : 'done'}`, x.eway === 'not_needed' ? 'e-way bill not needed' : x.eway === 'not_known' ? '' : `e-way bill ${x.eway === 'missing' ? 'missing' : 'done'}`].filter(Boolean).join(', ')

export function Inventory() {
  const q = useDash('inventory'), d = q.d, [by, setBy] = useState('warehouse'), go = useNavigate()
  if (!d) return <Wait q={q} />
  return (
    <Page title="Warehouse home" actions={d.can.receive && <GoBtn to={`${A}/receive`}>Receive goods</GoBtn>}>
      <Strip items={d.totals} />
      <G>
        <Panel title="Stock by location" className="lg:col-span-2 xl:col-span-3" side={<All to={`${A}/stock`} />}><div className="px-[18px] pt-1 pb-3"><Segmented value={by} items={PLACES} onChange={setBy} /></div>
          <Rows max={320} rows={d.places[by]} onRow={(r) => r.link && go(r.link)} empty="No stock here yet." columns={[c('label', PLACES.find((x) => x[0] === by)![1]), c('hand', 'On hand', 'qty'), ...(by === 'bin' ? [] : [c('reserved', 'Reserved', 'qty'), c('incoming', 'Incoming', 'qty'), c('free', 'Available', 'qty')])]} />{by === 'bin' && <p className="soft px-[18px] pt-2 pb-4 text-[13.5px]">Stock is reserved and ordered for a warehouse, not for a single bin.</p>}</Panel>
        <Panel title="Receipts and put-away" side={<All to={`${A}/receive`} />}><Facts rows={[['Receipts to finish', qty(d.receipts.open)], ['Units to put away', qty(d.receipts.units), Number(d.receipts.units) ? 'warn' : '']]} />
          <Items empty="No receipt is open." rows={d.receipts.rows.slice(0, 3).map((x: any) => ({ id: x.id, a: x.supplier, b: `${x.no}, ${shortDay(x.received_on)}`, s: x.status, link: x.link }))} />
          {d.receipts.place.slice(0, 3).map((x: any) => <div key={`${x.product_id}-${x.warehouse_id}`} className="flex items-center gap-3 border-t px-[18px] py-2.5 rule"><span className="min-w-0 flex-1"><b className="block truncate font-semibold">{x.name}</b><span className="soft text-[13px]">{qty(x.qty)} in {x.warehouse}</span></span><Place x={x} bins={d.receipts.bins[x.warehouse_id]} /></div>)}</Panel>
        <Panel title="Picking and dispatch" side={<All to={`${A}/dispatch`} />}><Facts rows={[['Orders to pick', <Link to={`${A}/pick`}>{qty(d.dispatch.orders)}</Link>], ['Ready to go', qty(d.dispatch.ready), d.dispatch.ready ? 'good' : ''], ['Blocked', qty(d.dispatch.stopped), d.dispatch.stopped ? 'bad' : '']]} />
          <Items empty="No packed order is waiting." rows={d.dispatch.gate.map((x: any) => ({ id: x.id, a: `${x.customer}, ${x.order}`, b: papers(x), s: x.state, link: `${A}/dispatch` }))} /></Panel>
        <Panel title="Transfers and adjustments"><Facts rows={[['Transfers open', <Link to={`${A}/transfers?open=1`}>{qty(d.moves.transfers)}</Link>], ['Adjustments to approve', <Link to={`${A}/adjustments?status=pending_approval`}>{qty(d.moves.adjustments)}</Link>, d.moves.adjustments ? 'warn' : '']]} />
          <Items empty="Nothing is waiting." rows={d.moves.rows.map((x: any) => ({ id: x.no, a: x.what, b: x.no, s: x.status, link: x.link }))} /></Panel>
        <Panel title="Physical count" side={<All to={`${A}/counts`} />}><Facts rows={[['Counting', qty(d.counts.open)], ['With a variance', qty(d.counts.off), d.counts.off ? 'bad' : ''], ['To approve', qty(d.counts.approve), d.counts.approve ? 'warn' : '']]} />
          <Items empty="No count is open." rows={d.counts.rows.map((x: any) => ({ id: x.id, a: `${x.warehouse}, ${x.no}`, b: x.off ? `${qty(x.off)} products differ` : `${qty(x.done)} of ${qty(x.lines)} counted${x.who ? ` by ${x.who}` : ''}`, s: x.status, link: x.link }))} /></Panel>
        <Panel title="Stock health"><Lines rows={d.health} /></Panel>
        <Panel title="Backorders" side={<All to={`${A}/backorders`} />}><Facts rows={[['Lines waiting for stock', qty(d.backorders.count), d.backorders.count ? 'warn' : '']]} />
          <Items empty="No customer is waiting for stock." rows={d.backorders.rows.map((x: any) => ({ id: x.id, a: `${qty(x.missing)} × ${x.product}`, b: `${x.customer}, ${x.no}`, c: Number(x.free) > 0 ? 'Allocate' : '', link: `${A}/backorders` }))} /></Panel>
      </G>
    </Page>
  )
}
const Place = ({ x, bins = [] }: { x: any; bins?: any[] }) => useSession().can('grn.edit', 'transfer.edit') && bins.length ? <FormBtn label="Put away" title={`Put away ${x.name}`} sub={`${qty(x.qty)} in ${x.warehouse} have no bin yet.`} path="/stock/putaway" submit="Put away" fields={[{ name: 'to_location_id', label: 'Bin', kind: 'select', options: bins, required: true, half: true }, { name: 'qty', label: 'Quantity', kind: 'number', value: Number(x.qty), required: true, half: true }]} pack={(v) => ({ ...v, warehouse_id: x.warehouse_id, product_id: x.product_id })} /> : null

function use(path: string) { return useQuery({ queryKey: ['floor', path], queryFn: () => api(path), refetchInterval: 60_000 }) }
const Load = ({ q }: { q: any }) => (q.error ? <Failed error={q.error} retry={q.refetch} /> : <Loading rows={8} />)
const Card = ({ children }: { children: ReactNode }) => <div className="card overflow-hidden">{children}</div>

export function Receive() {
  const q = use('/warehouse/receive'), d: any = q.data, [tab, set] = useState('expected'), go = useNavigate()
  return <Page title="Receive goods" sub={{ expected: 'Choose the order that has arrived.', open: 'Inspect, approve, then post. Stock changes only when a receipt is posted.', place: 'Received stock that has no bin yet.' }[tab]} actions={<Segmented value={tab} items={[['expected', 'Expected'], ['open', `Receipts${d?.open ? ` (${d.open})` : ''}`], ['place', `Put away${d?.loose ? ` (${d.loose})` : ''}`]]} onChange={set} />}>
    {tab === 'expected' ? <DataTable api="/expected-receipts" open={(r) => `/app/doc/po/${r.id}`} rowActions={(r) => <GoBtn to={`${A}/receipts/new?po=${r.id}`} need="grn.edit">Receive</GoBtn>} /> : !d ? <Load q={q} />
      : tab === 'open' ? <Card><Rows rows={d.rows} onRow={(r) => go(r.link)} empty="No receipt is open." columns={[c('no', 'Receipt'), c('supplier', 'Supplier'), c('received_on', 'Received', 'date'), c('status', 'Status', 'status')]} /></Card>
      : <Card><Rows rows={d.place.map((x: any) => ({ ...x, id: `${x.product_id}-${x.warehouse_id}` }))} empty="Everything is in its bin." columns={[c('sku', 'Code'), c('name', 'Product'), c('warehouse', 'Warehouse'), c('qty', 'To put away', 'qty')]} action={(x) => <Place x={x} bins={d.bins[x.warehouse_id]} />} /></Card>}</Page>
}

export function Pick() {
  const q = use('/warehouse/pick'), d: any = q.data, l = useLookups(), go = useNavigate()
  if (!d) return <Load q={q} />
  return <Page title="Pick and pack" sub="Start a pick, collect the goods, then pack them. Packed orders move to Dispatch."><div className="grid gap-4">
    <Panel title="Orders to pick"><Rows rows={d.orders} onRow={(r) => go(r.link)} empty="No order has stock waiting to be picked." columns={[c('no', 'Order'), c('customer', 'Customer'), c('deliver_by', 'Deliver by', 'date'), c('qty', 'Units', 'qty')]} action={(r) => d.can.pick && <FormBtn label="Start picking" title={`Pick ${r.no}`} path={`/orders/${r.id}/pick`} submit="Start" fields={[{ name: 'assigned_to', label: 'Given to', kind: 'select', options: l.staff, hint: 'Leave empty if anyone may pick it.' }]} done={(x) => go(x.open)} />} /></Panel>
    <Panel title="Being picked and packed"><Rows rows={d.tasks} onRow={(r) => go(r.link)} empty="No pick is open." columns={[c('no', 'Pick'), c('order', 'Order'), c('customer', 'Customer'), c('who', 'Given to', 'person'), c('deliver_by', 'Deliver by', 'date'), c('status', 'Status', 'status')]} action={(r) => <GoBtn to={r.link}>{r.status === 'picked' ? 'Pack' : 'Pick'}</GoBtn>} /></Panel></div></Page>
}

const paper = (v: string) => (v === 'missing' ? <Tag v="Missing" tone="bad" /> : v === 'not_needed' ? <span className="faint">Not needed</span> : v === 'not_known' ? <span className="faint">After the invoice</span> : <Tag v={v} tone="good" />)
export function Dispatch() {
  const q = use('/warehouse/gate'), d: any = q.data
  if (!d) return <Load q={q} />
  return <Page title="Dispatch" sub="A packed order may leave when its invoice, IRN and e-way bill are in order and nobody holds it." actions={<GoBtn to={`${A}/dispatches`}>Dispatched orders</GoBtn>}>
    {d.items.length ? <div className="grid gap-3">{d.items.map((x: any) => <div key={x.id} className="card flex flex-wrap items-center gap-x-6 gap-y-3 p-4">
      <Link to={x.link} className="min-w-[200px] flex-1 hover:underline"><b className="block">{x.customer}</b><span className="soft num text-[13.5px]">{x.order}, {x.no}, {qty(x.packages)} {Number(x.packages) === 1 ? 'package' : 'packages'}{x.deliver_by ? `, deliver by ${shortDay(x.deliver_by)}` : ''}</span></Link>
      <dl className="flex flex-wrap gap-x-6 gap-y-2">{[['Invoice', x.invoice ?? 'missing'], ['IRN', x.irn], ['E-way bill', x.eway]].map(([a, v]) => <div key={a}><dt className="soft text-[12.5px]">{a}</dt><dd className="num max-w-[170px] truncate">{paper(v)}</dd></div>)}<div><dt className="soft text-[12.5px]">Gate</dt><dd><Tag v={words(x.state)} tone={x.state === 'ready' ? 'good' : 'bad'} /></dd></div></dl>
      {d.can.dispatch && <div className="flex gap-2">{x.held ? <Post path={`/packs/${x.id}/release`} icon="check">Release</Post> : <FormBtn label="Hold" title={`Hold ${x.no}`} path={`/packs/${x.id}/hold`} submit="Hold" fields={[{ name: 'reason', label: 'Why must it wait?', required: true }]} />}{x.state === 'ready' && <FormBtn label="Dispatch" tone="primary" title={`Dispatch ${x.no}`} path={`/packs/${x.id}/dispatch`} submit="Dispatch" fields={[{ name: 'transporter', label: 'Transporter', required: true, half: true }, { name: 'vehicle_no', label: 'Vehicle number', half: true }, { name: 'driver', label: 'Driver', half: true }, { name: 'tracking_no', label: 'Tracking number', half: true }]} />}</div>}
      {x.why.length > 0 && <p className="basis-full text-[13.5px]" style={{ color: 'var(--bad)' }}>{x.why.join(' ')}</p>}</div>)}</div> : <Card><p className="soft px-[18px] py-6">No packed order is waiting.</p></Card>}</Page>
}

export function Health() {
  const [sp, set] = useSearchParams(), kind = sp.get('kind') ?? 'low', pick = { kind, warehouse_id: sp.get('warehouse_id'), category_id: sp.get('category_id'), brand: sp.get('brand'), q: sp.get('q') }, q = use(`/warehouse/health${qs(pick)}`), d: any = q.data, l = useLookups(), go = useNavigate()
  const put = (k: string, v: string) => set((p) => { v ? p.set(k, v) : p.delete(k); return p }, { replace: true })
  if (!d) return <Load q={q} />
  const extra: Record<string, Col[]> = { low: [c('reorder_level', 'Minimum', 'qty')], excess: [c('max_stock', 'Maximum', 'qty')], slow: [c('last_out', 'Last sent', 'datetime')], old: [c('old', 'Older than 90 days', 'qty')], negative: [], out: [c('reorder_level', 'Minimum', 'qty')], still: [c('first_in', 'First came in', 'datetime')], fast: [c('sent', 'Sent', 'qty')], reorder: [c('incoming', 'Incoming', 'qty'), c('suggested', 'Suggested', 'qty'), c('supplier', 'Supplier')] }
  return <Page title="Stock health" sub={({ slow: 'On hand, and not sent to a customer for the number of days in Settings.', old: 'Assuming the oldest stock leaves first.', negative: 'The system refuses to go below zero, so this list should stay empty.', still: 'Here longer than the slow-moving days in Settings and never sent to a customer.', fast: `Units sent in the last ${d.days} days, the most first.`, reorder: 'From the reorder levels, less what is already on order.' } as Record<string, string>)[kind]} actions={<Segmented value={kind} items={d.kinds.map((x: any) => [x.key, x.label])} onChange={(k) => put('kind', k)} />}>
    <div className="card no-print mb-4 flex flex-wrap items-end gap-3 p-4">
      <label className="grid gap-1"><span className="label">Product</span><input className="input input-sm !w-52" type="search" defaultValue={pick.q ?? ''} onBlur={(e) => put('q', e.target.value.trim())} onKeyDown={(e) => e.key === 'Enter' && e.currentTarget.blur()} /></label>
      {([['warehouse_id', 'Warehouse', l.warehouses], ['category_id', 'Segment', l.categories], ['brand', 'Brand', d.brands.map((b: string) => ({ value: b, label: b }))]] as [string, string, any[]][]).map(([key, label, list]) => <label key={key} className="grid gap-1"><span className="label">{label}</span><select className="input input-sm !w-44" value={sp.get(key) ?? ''} onChange={(e) => put(key, e.target.value)}><option value="">All</option>{(list ?? []).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}</select></label>)}
    </div>
    <Card><Rows rows={d.items} onRow={(r) => go(r.link)} empty="No product is on this list." columns={[c('sku', 'Code'), c('name', 'Product'), c('warehouse', 'Warehouse'), ...(kind === 'reorder' ? [] : [c('on_hand', 'On hand', 'qty')]), c('free', 'Available', 'qty'), ...(extra[kind] ?? [])]} /></Card></Page>
}

export function Waiting() {
  const q = use('/warehouse/backorders'), d: any = q.data, go = useNavigate()
  if (!d) return <Load q={q} />
  return <Page title="Backorders" sub="Customers waiting for stock, the longest wait first."><Card><Rows rows={d.items} onRow={(r) => go(r.link)} empty="No customer is waiting for stock." columns={[c('product', 'Product'), c('customer', 'Customer'), c('no', 'Order'), c('confirmed_at', 'Waiting since', 'date'), c('qty', 'Ordered', 'qty'), c('missing', 'Missing', 'qty'), c('free', 'Available now', 'qty'), c('incoming', 'On order', 'qty'), c('due', 'Expected', 'date'), c('status', 'Status', 'status')]} action={(r) => d.can.allocate && Number(r.free) > 0 && <Post path={`/orders/${r.order_id}/allocate`}>Allocate stock</Post>} /></Card></Page>
}
