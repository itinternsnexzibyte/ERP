import { useQuery, useQueryClient } from '@tanstack/react-query'
import { AnimatePresence, motion } from 'motion/react'
import { ArrowLeft, Plus, ScanBarcode, Trash2 } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { api } from '@/lib/api'
import { moment, money, plus, qty, shortDay } from '@/lib/format'
import { useOffline } from '@/lib/offline'
import { useDesk } from '@/lib/own'
import { useLookups } from '@/lib/session'
import { Field, pack, Picker, useDebounced, type FieldDef } from '@/ui/form'
import { Btn, Failed, Flag, Loading, Panel, problem, useToast } from '@/ui/kit'
import { GuidePanel } from './purchase/desk'

type Kind = 'estimate' | 'quotation' | 'order' | 'requisition' | 'rfq' | 'po'
interface Line { key: number; product_id: number | null; qty: number | null; unit_price: number | null; discount_pct: number | null; tax_rate?: number; name?: string }
const line = (x: Partial<Line> = {}): Line => ({ key: Math.random(), product_id: null, qty: 1, unit_price: null, discount_pct: 0, ...x })
const KIND: Record<Kind, { title: string; path: string; sale?: boolean; buy?: boolean; priced?: boolean; fields: (l: any) => FieldDef[]; back: string }> = {
  quotation: { title: 'quotation', path: '/quotations', sale: true, priced: true, back: '/app/sales/quotations', fields: () => [{ name: 'customer_id', label: 'Customer', pick: 'customer', required: true, half: true }, { name: 'email', label: "Customer's e-mail", kind: 'email', required: true, half: true }, { name: 'valid_until', label: 'Valid until', kind: 'date', value: plus(15), half: true }, { name: 'payment_terms', label: 'Payment terms', value: '30 days from invoice', half: true }, { name: 'delivery_terms', label: 'Delivery terms', half: true }, { name: 'notes', label: 'Notes for the customer', kind: 'textarea' }] },
  estimate: { title: 'estimate', path: '/estimates', sale: true, priced: true, back: '/app/sales/me', fields: () => [{ name: 'customer_id', label: 'Customer', pick: 'customer', required: true, half: true }, { name: 'email', label: "Customer's e-mail", kind: 'email', required: true, half: true }, { name: 'valid_until', label: 'Valid until', kind: 'date', value: plus(15), half: true }, { name: 'payment_terms', label: 'Payment terms', half: true }, { name: 'delivery_terms', label: 'Delivery terms', half: true }, { name: 'notes', label: 'Notes for the customer', kind: 'textarea' }] },
  order: { title: 'sales order', path: '/orders', sale: true, priced: true, back: '/app/sales/orders', fields: (l) => [{ name: 'customer_id', label: 'Customer', pick: 'customer', required: true, half: true }, { name: 'email', label: "Customer's e-mail", kind: 'email', required: true, half: true }, { name: 'warehouse_id', label: 'Send from', kind: 'select', options: l.all_warehouses, required: true, value: l.all_warehouses?.[0]?.value, half: true }, { name: 'deliver_by', label: 'Deliver by', kind: 'date', value: plus(5), half: true }, { name: 'customer_ref', label: "Customer's order number", half: true }, { name: 'payment_terms', label: 'Payment terms', half: true }, { name: 'delivery_address', label: 'Delivery address', half: true }, { name: 'notes', label: 'Notes', kind: 'textarea' }] },
  requisition: { title: 'requisition', path: '/requisitions', buy: true, back: '/app/purchase/requisitions', fields: (l) => [{ name: 'warehouse_id', label: 'For warehouse', kind: 'select', options: l.all_warehouses, required: true, value: l.all_warehouses?.[0]?.value, half: true }, { name: 'required_on', label: 'Needed by', kind: 'date', value: plus(7), half: true }, { name: 'department_id', label: 'Department', kind: 'select', options: l.departments, half: true }, { name: 'priority', label: 'Priority', kind: 'select', value: 'medium', required: true, half: true, options: [{ value: 'low', label: 'Low' }, { value: 'medium', label: 'Medium' }, { value: 'high', label: 'High' }] }, { name: 'preferred_supplier_id', label: 'Preferred supplier', pick: 'supplier', half: true }, { name: 'justification', label: 'Why it is needed', kind: 'textarea', required: true }] },
  rfq: { title: 'request for quotation', path: '/rfqs', buy: true, back: '/app/purchase/rfqs', fields: (l) => [{ name: 'warehouse_id', label: 'Deliver to', kind: 'select', options: l.all_warehouses, required: true, value: l.all_warehouses?.[0]?.value, half: true }, { name: 'respond_by', label: 'Answer by', kind: 'date', required: true, value: plus(4), half: true }, { name: 'required_on', label: 'Goods needed', kind: 'date', value: plus(12), half: true }, { name: 'supplier_ids', label: 'Ask these suppliers', kind: 'multi', required: true, options: l.suppliers }, { name: 'specs', label: 'Specifications', kind: 'textarea' }] },
  po: { title: 'purchase order', path: '/purchase-orders', buy: true, priced: true, back: '/app/purchase/orders', fields: (l) => [{ name: 'supplier_id', label: 'Supplier', pick: 'supplier', required: true, half: true }, { name: 'warehouse_id', label: 'Deliver to', kind: 'select', options: l.all_warehouses, required: true, value: l.all_warehouses?.[0]?.value, half: true }, { name: 'expected_on', label: 'Expected on', kind: 'date', value: plus(7), half: true }, { name: 'payment_days', label: 'Credit days', kind: 'number', value: 30, required: true, half: true }, { name: 'freight', label: 'Freight', kind: 'number', value: 0, half: true, required: true }, { name: 'other_charges', label: 'Other charges', kind: 'number', value: 0, half: true, required: true }, { name: 'terms', label: 'Delivery terms and notes', kind: 'textarea' }, { name: 'rate_reason', label: 'Why a rate differs from the agreed or last one', kind: 'textarea', hint: 'Only then. A manager approves such an order whatever its value.' }] },
}
const Num = ({ v, set, label, w = 92 }: { v: number | null; set: (n: number | null) => void; label: string; w?: number }) => <label className="grid gap-1" style={{ width: w }}><span className="label">{label}</span><input className="input input-sm num" type="number" step="any" min={0} inputMode="decimal" value={v ?? ''} onChange={(e) => set(e.target.value === '' ? null : Number(e.target.value))} onWheel={(e) => e.currentTarget.blur()} /></label>

/** What is there and what is missing, side by side. */
const StockTags = ({ asked, free }: { asked: number; free: number }) => { const f = Math.max(Number(free), 0), miss = Math.max(asked - f, 0); return <span className="flex gap-2"><span className={`tag ${f ? 'tag-good' : ''}`}>In stock {qty(f)}</span><span className={`tag ${miss ? 'tag-bad' : ''}`}>Out of stock {qty(miss)}</span></span> }
const StockList = ({ title, tone, rows, empty }: { title: string; tone: 'good' | 'bad'; rows: { id: number; name: string; n: number }[]; empty: string }) => (
  <section><h3 className="mb-1.5 flex items-center gap-2 !text-[15px]" style={{ color: `var(--${tone})` }}>{title}</h3>
    {rows.length ? <ul className="grid gap-1.5">{rows.map((r) => <li key={r.id} className="flex justify-between gap-3"><span className="min-w-0 break-words">{r.name}</span><b className="num">{qty(r.n)}</b></li>)}</ul> : <p className="soft text-[13.5px]">{empty}</p>}</section>
)
/** Builder for every document with product lines. Prices, free stock, credit and past rates come from the server while you type. */
export default function Builder({ kind }: { kind: Kind }) {
  const { id = 'new' } = useParams(), [sp] = useSearchParams(), fresh = id === 'new', K = KIND[kind], look = useLookups(), nav = useNavigate(), client = useQueryClient(), toast = useToast(), quick = useDesk().desk === 'field' && kind === 'order', { down } = useOffline()
  const sup = useQuery({ queryKey: ['pick', 'supplier', ''], queryFn: () => api('/pick/supplier?q='), enabled: kind === 'rfq' })
  const l = useMemo(() => ({ ...look, suppliers: sup.data?.items ?? [] }), [look, sup.data]), fields = useMemo(() => K.fields(l), [K, l]), ready = !!look.all_warehouses
  const old = useQuery({ queryKey: [kind === 'estimate' ? 'estimate' : 'doc', kind, id], queryFn: () => api(kind === 'estimate' ? `/estimates/${id}` : `/docs/${kind}/${id}`), enabled: !fresh })
  const [v, setV] = useState<any>(null), [lines, setLines] = useState<Line[]>([line()]), [err, setErr] = useState(''), [bad, setBad] = useState<any>({}), [code, setCode] = useState('')
  useEffect(() => {
    if (v || !ready || (!fresh && !old.data)) return
    const e = old.data?.edit
    setV(Object.fromEntries(fields.map((f) => [f.name, e?.[f.name] ?? (sp.get(f.name) ? (isNaN(Number(sp.get(f.name))) ? sp.get(f.name) : Number(sp.get(f.name))) : f.value ?? (f.kind === 'multi' ? [] : null))])))
    if (e?.items?.length) setLines(e.items.map((i: any) => line(i)))
    else if (sp.get('product_id')) setLines([line({ product_id: Number(sp.get('product_id')), qty: Number(sp.get('qty') ?? 1) })])
  }, [ready, old.data, v, fields, fresh, sp])
  const set = (k: number, p: Partial<Line>) => setLines((x) => x.map((i) => (i.key === k ? { ...i, ...p } : i)))
  const filled = lines.filter((i) => i.product_id)
  const ask = useDebounced(JSON.stringify({ customer_id: v?.customer_id ?? null, warehouse_id: v?.warehouse_id ?? null, lines: filled.filter((i) => Number(i.qty) > 0).map((i) => ({ product_id: i.product_id, qty: i.qty })) }), 300)
  const check = useQuery({ queryKey: ['price', ask, down], queryFn: () => api('/price-check', JSON.parse(ask)), enabled: !!K.sale && (JSON.parse(ask).lines.length > 0 || !!JSON.parse(ask).customer_id), placeholderData: (p: any) => p }).data
  // The address we know comes with the customer. A missing one has to be asked for, and is kept on the customer.
  const mailOf = useRef<number | null>(null), known = check?.customer
  useEffect(() => { if (v?.customer_id && known?.id === v.customer_id && mailOf.current !== known.id) { mailOf.current = known.id; setV((o: any) => ({ ...o, email: known.email ?? null })) } }, [known, v?.customer_id])
  const guide = useQuery({ queryKey: ['guide', v?.supplier_id, v?.warehouse_id, filled.map((i) => i.product_id).join()], enabled: !!K.buy && filled.length > 0, placeholderData: (p: any) => p, queryFn: () => Promise.all(filled.map((i) => api(`/price-guide?product_id=${i.product_id}${v?.supplier_id ? `&supplier_id=${v.supplier_id}` : ''}${v?.warehouse_id ? `&warehouse_id=${v.warehouse_id}` : ''}`))) }).data as any[] | undefined
  const fact = (i: Line) => (K.sale ? check?.lines.find((x: any) => x.product_id === i.product_id) : guide?.find((x) => x.product_id === i.product_id))
  // One product may stand on two lines, so its stock is shared out over all of them.
  const stock = K.sale ? [...new Set(filled.map((i) => i.product_id))].flatMap((pid) => { const f = check?.lines.find((x: any) => x.product_id === pid), asked = filled.filter((i) => i.product_id === pid).reduce((a, i) => a + Number(i.qty ?? 0), 0), free = Math.max(Number(f?.free ?? 0), 0); return f ? [{ id: pid as number, name: f.name as string, have: free, miss: Math.max(asked - free, 0) }] : [] }) : []
  const price = (i: Line) => Number(i.unit_price ?? (K.sale ? fact(i)?.price : fact(i)?.agreed ?? fact(i)?.standard_cost) ?? 0)
  const tax = (i: Line) => Number(fact(i)?.tax_rate ?? i.tax_rate ?? 0), amt = (i: Line) => Number(i.qty ?? 0) * price(i) * (1 - Number(i.discount_pct ?? 0) / 100)
  const sub = filled.reduce((a, i) => a + amt(i), 0), gst = filled.reduce((a, i) => a + (amt(i) * tax(i)) / 100, 0), extra = Number(v?.freight ?? 0) + Number(v?.other_charges ?? 0)
  // The same test the server makes: against the agreed rate, or else the last one paid.
  const odd = (i: Line, f: any) => { const net = price(i) * (1 - Number(i.discount_pct ?? 0) / 100), was = Number(f.agreed ?? f.guide?.last ?? 0), gap = was ? (100 * (net - was)) / was : 0; return !was || (f.agreed ? Math.abs(net - was) <= 0.01 : Math.abs(gap) <= Number(f.alert_pct)) ? '' : `${qty(Math.abs(Math.round(gap * 10) / 10))}% ${gap > 0 ? 'above' : 'below'} the ${f.agreed ? 'agreed' : 'last'} rate, needs a reason and approval` }
  const scan = async () => { const c = code.trim(); setCode(''); if (!c) return; try { const p = await api(`/products/scan/${encodeURIComponent(c)}`); const pid = p.id ?? p.product_id; setLines((x) => { const h = x.find((i) => i.product_id === pid); return h ? x.map((i) => (i === h ? { ...i, qty: Number(i.qty ?? 0) + 1 } : i)) : [...x.filter((i) => i.product_id), line({ product_id: pid })] }) } catch (e) { toast(problem(e), 'bad') } }
  if (old.error) return <Failed error={old.error} />
  if (!v) return <Loading rows={9} />
  if (!fresh && !old.data?.edit) return <Failed error={null} />
  const show = (f: FieldDef) => <Field key={f.name} f={f} value={v[f.name]} error={bad[f.name]} onChange={(x) => setV((o: any) => ({ ...o, [f.name]: x }))} />
  const save = async (then?: string) => {
    const miss = Object.fromEntries(fields.filter((f) => f.required && (v[f.name] === null || v[f.name] === '' || v[f.name]?.length === 0)).map((f) => [f.name, 'This is needed.']))
    setBad(miss); setErr('')
    if (Object.keys(miss).length) return setErr('Fill in the marked fields.')
    if (!filled.length) return setErr('Add at least one product.')
    if (filled.some((i) => !(Number(i.qty) > 0))) return setErr('Every line needs a quantity.')
    const items = filled.map((i) => ({ product_id: i.product_id, qty: i.qty, ...(K.priced ? { unit_price: K.sale ? i.unit_price : price(i), discount_pct: i.discount_pct ?? 0, ...(K.buy ? { tax_rate: tax(i) } : {}) } : {}) }))
    try {
      const r = await api(K.path + (fresh ? '' : `/${id}`), { ...pack(fields, v), ...(kind === 'quotation' && sp.get('opportunity_id') ? { opportunity_id: Number(sp.get('opportunity_id')) } : old.data?.edit?.opportunity_id ? { opportunity_id: old.data.edit.opportunity_id } : {}), items }, fresh ? 'POST' : 'PUT'), rid = r.id ?? id
      if (r.queued) { toast(r.message); client.invalidateQueries(); return nav('/app/sales/me', { replace: true }) }
      if (then) await api(`${K.path}/${rid}/${then}`, {}).then((x) => { if (kind === 'quotation' && x?.message) toast(x.message) }).catch((e) => toast(`Saved as a draft. ${problem(e)}`, 'bad'))
      if (r.tickets?.length) toast(`Inventory has been told: ${r.tickets.map((t: any) => t.no).join(', ')}`)
      client.invalidateQueries(); nav(`/app/doc/${kind}/${rid}`, { replace: true })
    } catch (e: any) { setErr(problem(e)); setBad(e.data?.fields ?? {}) }
  }
  const credit = K.sale && v.customer_id && check?.credit && <Panel title="Customer credit"><div className="grid gap-1.5 px-[18px] pb-4">{check.credit.blocked && <Flag tone="bad">Past the credit rule. The order will need release.</Flag>}<p className="flex justify-between"><span className="soft">Owes now</span><b className="num">{money(check.credit.outstanding)}</b></p><p className="flex justify-between"><span className="soft">Overdue</span><b className="num">{money(check.credit.overdue)}</b></p>{check.credit.limit > 0 && <p className="flex justify-between"><span className="soft">Credit left</span><b className="num">{money(check.credit.available)}</b></p>}</div></Panel>
  const next: string[] | null = kind === 'estimate' ? null : { quotation: ['submit', 'Save and e-mail'], order: ['confirm', 'Save and confirm'], requisition: ['submit', 'Save and submit'], rfq: ['send', 'Save and send'], po: ['submit', 'Save and submit'] }[kind]
  return (
    <div className="mx-auto w-full max-w-[1400px] px-4 py-5 sm:px-7">
      <button className="soft mb-2 inline-flex items-center gap-1.5 font-medium hover:text-(--ink)" onClick={() => nav(-1)}><ArrowLeft size={16} />Back</button>
      <h1 className="mb-5">{fresh ? (quick ? 'Quick order' : `New ${K.title}`) : `Edit ${old.data.no}`}</h1>
      <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_330px]">
        <div className="grid gap-4">
          {err && <Flag tone="bad">{err}</Flag>}
          {K.sale && fresh && down && <Flag tone="warn">No internet. {check?.at ? `Prices, stock and credit are from ${moment(check.at)}. ` : ''}Your {kind} is kept on this phone and sent {kind === 'estimate' ? '' : 'as a draft '}when the internet is back. {kind === 'estimate' ? 'Check the prices then.' : 'You confirm it then.'}</Flag>}
          <Panel><div className="grid grid-cols-2 gap-4 p-5">{fields.filter((f) => !quick || f.required).map(show)}</div>{quick && <details className="border-t px-5 py-3.5 rule"><summary className="linkish cursor-pointer">Delivery, terms and notes</summary><div className="grid grid-cols-2 gap-4 pt-4 pb-1">{fields.filter((f) => !f.required).map(show)}</div></details>}</Panel>
          {credit && <div className="xl:hidden">{credit}</div>}
          <Panel title="Products" side={<div className="relative w-full sm:w-60"><ScanBarcode size={16} className="faint absolute top-1/2 left-3 -translate-y-1/2" /><input className="input input-sm !pl-9" placeholder="Scan or type a barcode" aria-label="Scan a barcode" value={code} onChange={(e) => setCode(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); scan() } }} /></div>} i={1}>
            <ul className="px-[18px] pb-4">
              <AnimatePresence initial={false}>
                {lines.map((i) => { const f = fact(i), over = K.sale && f && Number(i.discount_pct) > f.max_discount, short = K.sale && f && Number(i.qty) > f.free
                  return (
                    <motion.li key={i.key} layout initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: 'auto' }} exit={{ opacity: 0, height: 0 }} transition={{ duration: 0.25 }} className="border-b py-3 rule last:border-0">
                      <div className="flex flex-wrap items-end gap-2.5">
                        <div className="grid min-w-[220px] flex-1 gap-1"><span className="label">Product</span><Picker kind="product" small value={i.product_id} onChange={(x) => set(i.key, { product_id: x, unit_price: null })} /></div>
                        <Num v={i.qty} set={(n) => set(i.key, { qty: n })} label="Quantity" />
                        {K.priced && <><Num v={i.unit_price ?? (f ? price(i) : null)} set={(n) => set(i.key, { unit_price: n })} label="Rate" w={106} /><Num v={i.discount_pct} set={(n) => set(i.key, { discount_pct: n })} label="Discount %" /><span className="num w-28 pb-1.5 text-right font-bold">{money(amt(i))}</span></>}
                        <button className="icon-btn !size-8 mb-0.5" onClick={() => setLines((x) => (x.length > 1 ? x.filter((y) => y.key !== i.key) : [line()]))} aria-label="Remove this line"><Trash2 size={16} /></button>
                      </div>
                      {f && <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1.5 text-[13px]">
                        {K.sale ? <><StockTags asked={Number(i.qty ?? 0)} free={f.free} />{f.elsewhere > 0 && <span className="soft">{f.places?.length > 1 ? f.places.filter((p: any) => Number(p.free) > 0).map((p: any) => `${p.name} ${qty(p.free)}`).join(', ') : `${qty(f.elsewhere)} in other warehouses`}</span>}{f.reserved > 0 && <span className="soft">{qty(f.reserved)} reserved</span>}{f.incoming > 0 && <span className="soft">{qty(f.incoming)} on the way</span>}{over && <span className="font-semibold" style={{ color: 'var(--warn)' }}>Above the {f.max_discount}% limit, needs approval</span>}{short && f.alternatives?.map((a: any) => <button key={a.id ?? a.product_id} className="linkish" onClick={() => set(i.key, { product_id: a.id ?? a.product_id, unit_price: null })}>Use {a.name} ({qty(a.free)} free)</button>)}</>
                          : <><span className="soft">{qty(f.free)} free</span><span className="soft">{qty(f.incoming)} on order</span>{f.unmet > 0 && <span className="font-semibold" style={{ color: 'var(--warn)' }}>{qty(f.unmet)} promised to customers</span>}{f.agreed && <span className="soft">Agreed rate {money(f.agreed)}</span>}{K.priced && odd(i, f) && <span className="font-semibold" style={{ color: 'var(--warn)' }}>{odd(i, f)}</span>}{f.history?.[0] && <span className="soft">Last bought {shortDay(f.history[0].order_on)} from {f.history[0].supplier} at {money(f.history[0].rate)}</span>}</>}
                      </div>}
                    </motion.li>
                  ) })}
              </AnimatePresence>
              <Btn className="mt-3" onClick={() => setLines((x) => [...x, line()])}><Plus size={16} />Add a product</Btn>
            </ul>
          </Panel>
          {kind === 'po' && guide && <GuidePanel facts={guide} />}
        </div>
        <aside className="grid gap-4 xl:sticky xl:top-5">
          <Panel title="Summary" i={2}><div className="grid gap-2 px-[18px] pt-1 pb-[18px]">
            {K.priced ? <><p className="flex justify-between"><span className="soft">Goods</span><span className="num">{money(sub)}</span></p><p className="flex justify-between"><span className="soft">GST</span><span className="num">{money(gst)}</span></p>{extra > 0 && <p className="flex justify-between"><span className="soft">Freight and other</span><span className="num">{money(extra)}</span></p>}<p className="display flex justify-between border-t pt-3 text-[23px] rule"><span>Total</span><motion.span key={Math.round(sub + gst + extra)} initial={{ y: -8, opacity: 0.4 }} animate={{ y: 0, opacity: 1 }} className="num">{money(sub + gst + extra)}</motion.span></p></> : <p className="flex justify-between"><span className="soft">Products</span><b className="num">{filled.length}</b></p>}
            <div className="mt-3 grid gap-2">{next ? <><Btn tone="primary" size="lg" go onClick={() => save(next[0])}>{next[1]}</Btn><Btn onClick={() => save()}>Save as draft</Btn></> : <Btn tone="primary" size="lg" go onClick={() => save()}>Save estimate</Btn>}</div>
          </div></Panel>
          {K.sale && <Panel title="Stock" i={3}><div className="grid gap-4 px-[18px] pt-1 pb-[18px]" aria-live="polite">
            <StockList title="In stock" tone="good" empty="Nothing yet." rows={stock.filter((x) => x.have > 0).map((x) => ({ id: x.id, name: x.name, n: x.have }))} />
            <StockList title="Out of stock" tone="bad" empty="Nothing is missing." rows={stock.filter((x) => x.miss > 0).map((x) => ({ id: x.id, name: x.name, n: x.miss }))} />
            {kind === 'quotation' && stock.some((x) => x.miss > 0) && <p className="soft text-[13.5px]">When you save, a ticket goes to Inventory for what is missing.</p>}
          </div></Panel>}
          {credit && <div className="hidden xl:block">{credit}</div>}
        </aside>
      </div>
    </div>
  )
}
