import { useQuery, useQueryClient } from '@tanstack/react-query'
import { motion } from 'motion/react'
import { ArrowLeft } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { api } from '@/lib/api'
import { day, money, qty, words, type Col } from '@/lib/format'
import { useLookups, useSession } from '@/lib/session'
import { ChartCard, Stacked, Trend } from '@/ui/charts'
import { Field, pack, type FieldDef } from '@/ui/form'
import { Btn, cx, Empty, Failed, Flag, Loading, Page, Panel, problem, Rise, useToast } from '@/ui/kit'
import { Rows } from '@/ui/table'
import { FormBtn, productFields } from '../lists'

const c = (key: string, label: string, kind = 'text'): Col => ({ key, label, kind })
export function Product() {
  const { id } = useParams(), l = useLookups(), nav = useNavigate(), { can } = useSession(), { data: d, error, refetch } = useQuery({ queryKey: ['product', id], queryFn: () => api(`/products/${id}`) })
  if (!d) return error ? <Failed error={error} retry={refetch} /> : <Loading rows={9} />
  const sum = (k: string) => d.balances.reduce((a: number, b: any) => a + Number(b[k] ?? 0), 0), free = sum('free'), see = d.balances.some((b: any) => b.value !== undefined)
  const tiles: [string, number, string?][] = [['On hand', sum('on_hand')], ['Reserved', sum('reserved')], ['Blocked', sum('blocked')], ['Damaged', sum('damaged')], ['In transit', sum('in_transit')], ['On order', Number(d.incoming)]]
  return (
    <Page title={<><button className="soft mb-2 flex items-center gap-1.5 text-[14.5px] font-medium tracking-normal" onClick={() => nav('/app/inventory/products')}><ArrowLeft size={16} />Products</button>{d.name}</>} sub={<span className="num">{[d.sku, d.category, d.brand, d.barcode && `barcode ${d.barcode}`].filter(Boolean).join(', ')}</span>}
      actions={<>{d.can.edit && <FormBtn size={null} label={d.photo ? 'Change photo' : 'Add photo'} title="Product photo" sub="JPG, PNG or WebP. It appears in the product list and on quotations." path={`/products/${id}/photo`} fields={[{ name: 'file', label: 'Photo', kind: 'photo', required: true }]} />}{d.can.edit && <FormBtn size={null} label="Edit" title="Edit product" path={`/products/${id}`} method="PUT" fields={productFields(l)} initial={d} pack={(v) => ({ ...v, attributes: d.attributes ?? {} })} />}{can('grn.edit', 'transfer.edit') && <PutAway d={d} />}{can('pr.edit') && <Btn tone="primary" go onClick={() => nav(`/app/purchase/requisitions/new/edit?product_id=${id}${d.warehouse_id ? `&warehouse_id=${d.warehouse_id}` : ''}`)}>Request more</Btn>}</>}>
      <div className={d.photo ? 'grid gap-4 sm:grid-cols-[200px_minmax(0,1fr)] xl:grid-cols-[200px_300px_minmax(0,1fr)]' : 'grid gap-4 xl:grid-cols-[300px_minmax(0,1fr)]'}>
        {d.photo && <img src={`/api/products/${d.photo}`} alt={d.name} className="card h-[200px] w-full !bg-white object-contain p-3" />}
        <Rise className="relative isolate flex flex-col justify-between rounded-[20px] p-5 text-(--on-deep)"><div className="absolute inset-0 -z-10 rounded-[20px]" style={{ background: 'var(--deep)' }} /><p className="font-semibold opacity-80">Free to promise</p><p className="display num text-[46px]">{qty(free)}<span className="ml-2 text-[19px] opacity-70">{d.unit}</span></p><p className="num opacity-80">Sells at {money(d.list_price)}, GST {qty(d.tax_rate)}%</p></Rise>
        <div className="card grid grid-cols-2 overflow-hidden sm:grid-cols-3" style={{ gap: 1, background: 'var(--rule)' }}>{tiles.map(([a, b]) => <div key={a} className="px-4 py-3.5" style={{ background: 'var(--card)' }}><p className="label">{a}</p><p className="display num text-[23px]">{qty(b)}</p></div>)}</div>
      </div>
      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        <ChartCard title="Stock over time" data={d.series} cols={[['value', 'On hand', qty]]} i={2}><Trend data={d.series} fmt={qty} /></ChartCard>
        <ChartCard title="Where it is" data={d.balances.map((b: any) => ({ ...b, label: b.warehouse }))} cols={[['free', 'Free', qty], ['reserved', 'Reserved', qty], ['blocked', 'Blocked', qty], ['damaged', 'Damaged', qty], ...(see ? [['value', 'Value', money] as [string, string, (v: any) => string]] : [])]} i={3}><Stacked data={d.balances.map((b: any) => ({ ...b, label: b.warehouse }))} parts={[['free', 'Free', 'var(--inventory)'], ['reserved', 'Reserved', 'var(--c5)'], ['blocked', 'Blocked', 'var(--stone)'], ['damaged', 'Damaged', 'var(--bad)']]} /></ChartCard>
        <Panel title="Bins and batches" i={4}><Rows max={360} rows={d.lots.map((x: any) => ({ ...x, bin: x.bin ?? 'Not placed' }))} columns={[c('warehouse', 'Warehouse'), c('bin', 'Bin'), ...(d.track_batch ? [c('batch_no', 'Batch'), c('expires_on', 'Expires', 'date')] : []), c('qty', 'Quantity', 'qty')]} empty="No stock in any bin." /></Panel>
        <Panel title="Movements" i={5}><Rows max={360} rows={d.moves} columns={[c('at', 'When', 'datetime'), c('kind', 'Type', 'status'), c('ref_no', 'Document'), c('qty', 'Quantity', 'qty'), c('balance_after', 'Balance', 'qty')]} onRow={(r) => r.ref_id && r.ref_type !== 'putaway' && nav(`/app/doc/${r.ref_type}/${r.ref_id}`)} /></Panel>
        {(d.parent || d.variants.length > 0) && <Panel title={d.parent ? `Variants of ${d.parent}` : 'Variants'} side={d.parent && <Btn size="sm" go onClick={() => nav(`/app/inventory/products/${d.parent_id}`)}>Main product</Btn>}><Rows max={320} rows={d.variants} empty="No other variant." onRow={(r) => nav(`/app/inventory/products/${r.id}`)} columns={[c('sku', 'SKU'), c('variant', 'Variant'), c('list_price', 'Price', 'money'), c('free', 'Free', 'qty')]} /></Panel>}
        {d.track_serial && <Panel title="Serial numbers" i={6}><Rows max={320} rows={d.serials} columns={[c('serial_no', 'Serial number'), c('warehouse', 'Warehouse'), c('status', 'Status', 'status')]} /></Panel>}
      </div>
    </Page>
  )
}
function PutAway({ d }: { d: any }) {
  const held = d.balances.filter((b: any) => b.on_hand > 0), wh = held[0]?.id, { data } = useQuery({ queryKey: ['bins', wh], queryFn: () => api(`/warehouses/${wh}/locations`), enabled: !!wh }), bins = (data?.items ?? []).filter((x: any) => x.kind === 'bin').map((x: any) => ({ value: x.id, label: x.code }))
  if (!wh || !bins.length) return null
  return <FormBtn size={null} label="Move to a bin" icon="arrow-left-right" path="/stock/putaway" sub={`Inside ${held[0].warehouse}. The total does not change.`} fields={[{ name: 'from_location_id', label: 'From', kind: 'select', options: bins, half: true, hint: 'None means stock not placed yet.' }, { name: 'to_location_id', label: 'To', kind: 'select', options: bins, required: true, half: true }, { name: 'qty', label: 'Quantity', kind: 'number', required: true }]} pack={(v) => ({ ...v, warehouse_id: wh, product_id: d.id })} />
}

/** Warehouses drawn as their zones and bins, shaded by how full each bin is. */
export function Warehouses() {
  const { data } = useQuery({ queryKey: ['list', 'warehouses'], queryFn: () => api('/warehouses?size=100') }), [id, set] = useState<number | null>(null), l = useLookups(), { can } = useSession(), wh = id ?? data?.items?.[0]?.id, w = data?.items?.find((x: any) => x.id === wh)
  const bins = useQuery({ queryKey: ['bins', wh], queryFn: () => api(`/warehouses/${wh}/locations`), enabled: !!wh }).data
  const fields: FieldDef[] = [{ name: 'code', label: 'Short code', required: true, half: true }, { name: 'name', label: 'Name', required: true, half: true }, { name: 'address', label: 'Address', kind: 'textarea' }, { name: 'contact', label: 'Contact', half: true }, { name: 'manager_id', label: 'Manager', kind: 'select', options: l.staff, half: true }, { name: 'capacity', label: 'Capacity in units', kind: 'number', half: true }, { name: 'active', label: 'In use', kind: 'bool', value: true, half: true }]
  if (!data) return <Loading />
  const all = bins?.items ?? [], zones = all.filter((x: any) => !x.parent_id), inside = (p: any): any[] => all.filter((x: any) => x.parent_id === p.id).flatMap((x: any) => (x.kind === 'bin' ? [x] : inside(x)))
  const edit = can('warehouse.manage')
  return (
    <Page title="Warehouses" actions={edit && <FormBtn size={null} tone="primary" label="New warehouse" icon="warehouse" path="/warehouses" fields={fields} />}>
      {!data.items.length && <div className="card"><Empty title="No warehouse yet" icon="warehouse">Add the first place where you keep stock. Orders, receipts and stock all need one.</Empty></div>}
      <div className="mb-4 flex gap-3 overflow-x-auto pb-1">{data.items.map((x: any) => <button key={x.id} onClick={() => set(x.id)} aria-pressed={x.id === wh} className="relative min-w-[250px] overflow-hidden rounded-2xl border p-4 text-left transition-colors rule" style={{ background: x.id === wh ? 'var(--deep)' : 'var(--card)', color: x.id === wh ? '#fff' : undefined }}><b className="display block text-[18px]">{x.name}</b><span className="num block text-[13.5px] opacity-75">{x.code}{x.on_hand !== undefined && `, ${qty(x.on_hand)} units`}</span></button>)}</div>
      {w && <Panel title={`Layout of ${w.name}`} side={edit && <><FormBtn label="Edit warehouse" path={`/warehouses/${wh}`} method="PUT" fields={fields} initial={w} /><FormBtn label="Add a place" path={`/warehouses/${wh}/locations`} fields={[{ name: 'kind', label: 'Type', kind: 'select', required: true, value: 'bin', half: true, options: ['zone', 'rack', 'shelf', 'bin'].map((v) => ({ value: v, label: words(v) })) }, { name: 'code', label: 'Code', required: true, half: true }, { name: 'parent_id', label: 'Inside', kind: 'select', half: true, options: all.filter((x: any) => x.kind !== 'bin').map((x: any) => ({ value: x.id, label: `${words(x.kind)} ${x.code}` })) }, { name: 'capacity', label: 'Holds units', kind: 'number', half: true }]} /></>}>
        <div className="px-[18px] pb-5">{bins?.unplaced > 0 && <div className="mb-4"><Flag tone="info">{qty(bins.unplaced)} units are not in a bin yet.</Flag></div>}
          {zones.length ? <div className="grid gap-4 md:grid-cols-2">{zones.map((z: any, i: number) => { const bs = z.kind === 'bin' ? [z] : inside(z); return <Rise key={z.id} i={i} className="relative isolate rounded-2xl p-4"><div className="absolute inset-0 -z-10 rounded-2xl" style={{ background: 'var(--sunk)' }} /><h3 className="mb-3">{words(z.kind)} {z.code}</h3><div className="grid grid-cols-3 gap-2 sm:grid-cols-4">{bs.map((b: any) => { const full = b.capacity ? Math.min(1, Number(b.qty) / Number(b.capacity)) : 0; return <div key={b.id} title={`${qty(b.qty)} units of ${b.skus} products${b.capacity ? `, holds ${qty(b.capacity)}` : ''}`} className="relative overflow-hidden rounded-xl border p-2.5 rule" style={{ background: 'var(--card)' }}><motion.span className="absolute inset-x-0 bottom-0" style={{ background: 'color-mix(in srgb, var(--line) 32%, transparent)' }} initial={{ height: 0 }} animate={{ height: `${full * 100}%` }} transition={{ duration: 0.8, delay: 0.1 }} /><b className="relative block text-[14px]">{b.code}</b><span className="num relative text-[13px] soft">{qty(b.qty)}</span></div> })}{!bs.length && <p className="soft col-span-full text-[13.5px]">No bins here yet.</p>}</div></Rise> })}</div> : <Empty title="No zones or bins yet" icon="warehouse">Goods can still be received. Add bins to know exactly where they are.</Empty>}
        </div>
      </Panel>}
    </Page>
  )
}

export function ReceiveGoods() {
  const [sp] = useSearchParams(), po = sp.get('po'), nav = useNavigate(), client = useQueryClient(), toast = useToast(), [head, setHead] = useState<any>({}), [rows, setRows] = useState<any[]>([]), [err, setErr] = useState('')
  const { data: d, error } = useQuery({ queryKey: ['receivable', po], queryFn: () => api(`/purchase-orders/${po}/receivable`), enabled: !!po }), bins = useQuery({ queryKey: ['bins', d?.warehouse_id], queryFn: () => api(`/warehouses/${d.warehouse_id}/locations`), enabled: !!d }).data
  useEffect(() => { if (!d || rows.length) return; const v = d.deliveries.find((x: any) => ['shipped', 'delayed'].includes(x.status)) ?? d.deliveries[0]; setHead({ delivery_id: v?.id ?? null, vehicle_no: v?.vehicle_no ?? null, challan_no: null, notes: null }); setRows(d.lines.filter((x: any) => x.pending > 0).map((x: any) => ({ id: x.po_item_id, scan: x.barcode ?? x.sku, name: `${x.name}`, sku: x.sku, pending: x.pending, received: x.pending, accepted: x.pending, rejected: 0, damaged: 0, location_id: null, batch_no: null, expires_on: null, serials: [], remarks: null, batch: x.batch, serial: x.serial, expiry: x.expiry }))) }, [d]) // eslint-disable-line
  if (!po) return <Page title="Receive goods"><Empty title="Choose the order first" icon="package-check"><Btn tone="primary" go onClick={() => nav('/app/inventory/expected')}>Expected goods</Btn></Empty></Page>
  if (!d) return error ? <Failed error={error} /> : <Loading />
  const any = (k: string) => rows.some((r) => r[k]), places = (bins?.items ?? []).filter((x: any) => x.kind === 'bin').map((x: any) => ({ value: x.id, label: x.code }))
  const f: FieldDef = { name: 'items', label: 'What arrived', kind: 'lines', key: 'po_item_id', scan: true, columns: [c('name', 'Product'), c('pending', 'Expected', 'qty'), { name: 'received', label: 'Received', kind: 'number' }, { name: 'damaged', label: 'Damaged', kind: 'number' }, { name: 'rejected', label: 'Rejected', kind: 'number' }, { name: 'accepted', label: 'Accepted', kind: 'number' }, ...(places.length ? [{ name: 'location_id', label: 'Bin', kind: 'select', options: places }] : []), ...(any('batch') ? [{ name: 'batch_no', label: 'Batch' }] : []), ...(any('expiry') ? [{ name: 'expires_on', label: 'Expires', kind: 'date' }] : []), ...(any('serial') ? [{ name: 'serials', label: 'Serial numbers', kind: 'tags' }] : []), { name: 'remarks', label: 'Remarks' }] }
  const hf: FieldDef[] = [...(d.deliveries.length ? [{ name: 'delivery_id', label: 'Shipment', kind: 'select', half: true, options: d.deliveries.map((x: any) => ({ value: x.id, label: `${x.no}${x.expected_on ? `, ${day(x.expected_on)}` : ''}` })) } as FieldDef] : []), { name: 'challan_no', label: 'Delivery note number', half: true }, { name: 'vehicle_no', label: 'Vehicle number', half: true }, { name: 'notes', label: 'Notes', kind: 'textarea' }]
  const save = async () => { const items = pack([f], { items: rows }).items.filter((x: any) => x.received > 0); if (!items.length) return setErr('Enter what arrived.'); try { const r = await api('/grns', { po_id: d.po_id, ...pack(hf, head), items }); toast('Receipt saved. It now needs inspection.'); client.invalidateQueries(); nav(`/app/doc/grn/${r.id}`) } catch (e) { setErr(problem(e)) } }
  return (
    <Page title={`Receive from ${d.supplier}`} sub={<span className="num">{d.no}. Stock changes only after inspection, approval and posting.</span>} actions={<><Btn onClick={() => nav(-1)}>Cancel</Btn><Btn tone="primary" icon="package-check" onClick={save}>Save receipt</Btn></>}>
      {err && <div className="mb-4"><Flag tone="bad">{err}</Flag></div>}
      <div className="grid gap-4"><Panel><div className={cx('p-5')}>{rows.length ? <Field f={f} value={rows} onChange={setRows} /> : <Empty title="Everything on this order has arrived" icon="badge-check" />}</div></Panel><Panel title="Delivery"><div className="grid grid-cols-2 gap-4 px-[18px] pt-2 pb-5">{hf.map((x) => <Field key={x.name} f={x} value={head[x.name]} onChange={(v) => setHead((o: any) => ({ ...o, [x.name]: v }))} />)}</div></Panel></div>
    </Page>
  )
}
