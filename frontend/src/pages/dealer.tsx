import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/react-query'
import { Download, Minus, Plus, Search, ShoppingCart } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { api, download, qs } from '@/lib/api'
import { day, iso, money, qty } from '@/lib/format'
import { useMe } from '@/lib/session'
import { ChartCard, Trend } from '@/ui/charts'
import { FormSheet, useDebounced } from '@/ui/form'
import { Icon } from '@/ui/icons'
import { Btn, Empty, Failed, Loading, Page, Panel, Tag, useToast } from '@/ui/kit'
import { DataTable, Rows } from '@/ui/table'
import { Kpis } from './dashboards'
import { FormBtn } from './lists'

const use = (path: string) => useQuery({ queryKey: ['dealer', path], queryFn: () => api(`/dealer/${path}`) })
const Wait = ({ q }: { q: any }) => (q.error ? <Failed error={q.error} retry={q.refetch} /> : <Loading rows={8} />)
const Progress = ({ pct }: { pct: number }) => <div className="mt-2 h-2.5 rounded-full" style={{ background: 'var(--mute-bg)' }}><span className="block h-full rounded-full" style={{ background: 'var(--line)', width: `${Math.min(100, Math.max(0, pct))}%` }} /></div>

function SchemeList({ items }: { items: any[] }) {
  if (!items.length) return <p className="soft px-[18px] pt-1 pb-5">No scheme is running now.</p>
  return <ul className="grid gap-3 px-[18px] pt-1 pb-5">{items.map((s) => <li key={s.id} className="rounded-2xl p-4" style={{ background: 'var(--sunk)' }}><div className="flex items-baseline justify-between gap-3"><b>{s.title}</b><span className="soft text-[13px]">until {day(s.ends)}</span></div><p className="soft mt-1 text-[14px]">Bought {money(s.bought, false)}. Earned {money(s.earned, false)} at {qty(s.rate)}%.{s.more ? ` ${money(s.more, false)} more reaches the next step.` : ''}</p>{s.terms && <p className="soft mt-1 text-[13px]">{s.terms}</p>}<ul className="mt-2 flex flex-wrap gap-2">{(s.slabs ?? []).map((x: any, i: number) => <li key={i} className="tag tag-info">From {money(x.from_amount, false)}: {qty(x.pct ?? x.percent ?? x.rate)}%</li>)}</ul></li>)}</ul>
}

export function Home() {
  const q = use('dashboard'), d: any = q.data, nav = useNavigate(), me = useMe()
  if (!d) return <Wait q={q} />
  return (
    <Page title={d.name} sub={`Your account with ${me.company.name}.`} actions={<Btn tone="primary" onClick={() => nav('/dealer/catalogue')}>Place an order</Btn>}>
      <Kpis items={d.kpis.filter((k: any) => k.value !== null)} />
      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        <ChartCard title="Bought by month" data={d.bought} cols={[['value', 'Value', money]]}>{d.bought.some((x: any) => Number(x.value)) ? <Trend data={d.bought} /> : <p className="soft">Your purchases appear here after the first invoice.</p>}</ChartCard>
        <Panel title="Your targets">{d.targets.length ? <ul className="grid gap-4 px-[18px] pt-1 pb-5">{d.targets.map((t: any, i: number) => <li key={i}><div className="flex justify-between"><b>{t.title}</b><span className="num">{Math.round((100 * t.done) / (t.target || 1))}%</span></div><Progress pct={(100 * t.done) / (t.target || 1)} /><p className="soft mt-1 text-[13px]">{money(t.done, false)} of {money(t.target, false)}, until {day(t.ends)}</p></li>)}</ul> : <p className="soft px-[18px] pt-1 pb-5">No target is set for this period.</p>}</Panel>
        <Panel title="Schemes for you" className="lg:col-span-2"><SchemeList items={d.schemes} /></Panel>
      </div>
    </Page>
  )
}

type Line = { id: number; name: string; unit: string; price: number; qty: number }
function useCart() {
  const me = useMe(), key = `cart-${me.id}-${me.company.id}`, [c, set] = useState<Line[]>(() => { try { return JSON.parse(localStorage.getItem(key) ?? '[]') } catch { return [] } })
  useEffect(() => localStorage.setItem(key, JSON.stringify(c)), [c, key])
  return [c, set] as const
}
export function Catalogue() {
  const [term, setTerm] = useState(''), search = useDebounced(term, 250), [cat, setCat] = useState(''), [page, setPage] = useState(1), [cart, setCart] = useCart(), [send, setSend] = useState(false), nav = useNavigate(), client = useQueryClient()
  useEffect(() => setPage(1), [search, cat])
  const { data: d, error } = useQuery({ queryKey: ['dealer', 'products', search, cat, page], queryFn: () => api(`/dealer/products${qs({ search, category_id: cat, page })}`), placeholderData: keepPreviousData })
  const put = (p: any, n: number) => setCart((c) => (n <= 0 ? c.filter((x) => x.id !== p.id) : c.some((x) => x.id === p.id) ? c.map((x) => (x.id === p.id ? { ...x, qty: n } : x)) : [...c, { id: p.id, name: p.name, unit: p.unit, price: Number(p.price), qty: n }]))
  const Step = ({ p, n }: { p: any; n: number }) => <span className="inline-flex items-center gap-1"><button className="icon-btn !size-8" aria-label={`One less ${p.name}`} onClick={() => put(p, n - 1)}><Minus size={15} /></button><input className="input input-sm num !w-16 text-center" type="number" min={0} aria-label={`Quantity of ${p.name}`} value={n} onChange={(e) => put(p, Number(e.target.value))} /><button className="icon-btn !size-8" aria-label={`One more ${p.name}`} onClick={() => put(p, n + 1)}><Plus size={15} /></button></span>
  return (
    <Page title="Products" sub="Prices are yours, before GST.">
      <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_350px]">
        <div>
          <div className="mb-4 flex flex-wrap gap-3"><div className="relative min-w-56 flex-1"><Search size={16} className="faint absolute top-1/2 left-3 -translate-y-1/2" /><input className="input !pl-9" type="search" placeholder="Name, code or brand" aria-label="Find a product" value={term} onChange={(e) => setTerm(e.target.value)} /></div><select className="input !w-56" aria-label="Category" value={cat} onChange={(e) => setCat(e.target.value)}><option value="">All categories</option>{d?.categories.map((c: any) => <option key={c.value} value={c.value}>{c.label}</option>)}</select></div>
          {!d ? error ? <Failed error={error} /> : <Loading /> : !d.items.length ? <div className="card"><Empty title="No products found" icon="package-search">Try another word or category.</Empty></div> : <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">{d.items.map((p: any) => { const n = cart.find((x) => x.id === p.id)?.qty ?? 0; return (
            <article key={p.id} className="card flex flex-col p-4"><div className="mb-3 grid h-32 place-items-center overflow-hidden rounded-xl bg-white">{p.photo ? <img src={`/api/products/${p.photo}`} alt="" loading="lazy" className="h-full object-contain" /> : <span className="faint"><Icon name="package" size={34} /></span>}</div><b className="line-clamp-2">{p.name}</b><span className="faint text-[13px]">{p.sku}{p.brand && `, ${p.brand}`}</span><div className="mt-auto flex items-end justify-between gap-2 pt-3"><span>{p.price ? <b className="num text-[17px]">{money(p.price)}</b> : <span className="soft text-[13px]">Ask for the price</span>}<span className="soft block text-[12.5px]">{p.stock === 'available' ? 'In stock' : 'On order'}</span></span>{p.price && (n ? <Step p={p} n={n} /> : <Btn size="sm" onClick={() => put(p, 1)}>Add</Btn>)}</div></article>) })}</div>}
          {d && d.total > 24 && <div className="mt-4 flex items-center justify-center gap-3"><Btn disabled={page < 2} onClick={() => setPage(page - 1)}>Back</Btn><span className="num soft">{page} of {Math.ceil(d.total / 24)}</span><Btn disabled={page * 24 >= d.total} onClick={() => setPage(page + 1)}>Next</Btn></div>}
        </div>
        <Panel title="Your order" className="xl:sticky xl:top-4">{!cart.length ? <Empty title="Nothing added" icon="shopping-cart">Add products from the list.</Empty> : <div className="grid gap-3 px-[18px] pt-1 pb-5"><ul className="grid max-h-[46vh] gap-3 overflow-auto">{cart.map((x) => <li key={x.id} className="border-b pb-3 rule"><b className="block font-semibold">{x.name}</b><span className="mt-1 flex items-center justify-between"><Step p={x} n={x.qty} /><span className="num">{money(x.price * x.qty)}</span></span></li>)}</ul><p className="flex justify-between"><span>Before GST</span><b className="num">{money(cart.reduce((a, x) => a + x.price * x.qty, 0))}</b></p><p className="soft text-[13px]">Quantity prices and GST are worked out when you send it.</p><Btn tone="primary" size="lg" onClick={() => setSend(true)}><ShoppingCart size={17} />Send the order</Btn></div>}</Panel>
      </div>
      <FormSheet open={send} onClose={() => setSend(false)} title="Send the order" sub="We check it and confirm. Nothing is dispatched before that." label="Send" fields={[{ name: 'deliver_by', label: 'Needed by', kind: 'date', half: true }, { name: 'customer_ref', label: 'Your order number', half: true }, { name: 'delivery_address', label: 'Deliver to, if not your usual address', kind: 'textarea' }, { name: 'notes', label: 'Message', kind: 'textarea' }]} submit={async (v) => { const r = await api('/dealer/orders', { ...v, items: cart.map((x) => ({ product_id: x.id, qty: x.qty })) }); setCart([]); client.invalidateQueries(); nav(r.open); return r }} />
    </Page>
  )
}

const st = (s: string) => ({ key: 'status', label: 'Status', options: s.split(' ').map((v) => ({ value: v, label: v.replace(/_/g, ' ').replace(/^./, (c) => c.toUpperCase()) })) })
export const Orders = () => <Page title="My orders"><DataTable api="/dealer/orders" dates filters={[st('draft pending_approval confirmed processing completed cancelled')]} open={(r) => `/dealer/doc/order/${r.id}`} empty={<Empty title="No orders yet" icon="shopping-cart">Choose products and send your first order.</Empty>} /></Page>
export const Invoices = () => <Page title="My invoices"><DataTable api="/dealer/invoices" dates filters={[{ key: 'open', label: 'Not paid', kind: 'flag' }, { key: 'overdue', label: 'Past due', kind: 'flag' }]} open={(r) => `/dealer/doc/invoice/${r.id}`} empty={<Empty title="No invoices yet" icon="receipt-text" />} /></Page>
export function Statement() {
  const q = use('statement'), d: any = q.data
  if (!d) return <Wait q={q} />
  return <Page title="Statement" sub={Number(d.balance) >= 0 ? `You owe ${money(d.balance)}.` : `${money(-d.balance)} is in your favour.`} actions={<Btn onClick={() => print()}>Print</Btn>}><div className="card overflow-hidden"><Rows columns={[{ key: 'date', label: 'Date', kind: 'date' }, { key: 'what', label: 'What', kind: 'text' }, { key: 'no', label: 'Number', kind: 'text' }, { key: 'billed', label: 'Billed', kind: 'money' }, { key: 'paid', label: 'Paid', kind: 'money' }, { key: 'balance', label: 'Balance', kind: 'money' }]} rows={d.items} empty="Nothing has been billed yet." /></div></Page>
}
export function Payments() {
  const q = use('payments'), d: any = q.data
  if (!d) return <Wait q={q} />
  return <Page title="Payments" sub="Tell us about a payment. It counts once our accounts team has found it in the bank." actions={<FormBtn size={null} tone="primary" label="I have paid" title="Tell us about a payment" path="/dealer/payments" submit="Send" fields={[{ name: 'amount', label: 'Amount', kind: 'number', required: true, half: true }, { name: 'on_date', label: 'Paid on', kind: 'date', value: iso(), required: true, half: true }, { name: 'method', label: 'How', kind: 'select', value: 'bank', required: true, half: true, options: [['bank', 'Bank transfer'], ['upi', 'UPI'], ['cheque', 'Cheque'], ['cash', 'Cash']].map(([value, label]) => ({ value, label })) }, { name: 'reference', label: 'Reference number', required: true, half: true }, { name: 'title', label: 'For which invoices' }]} />}><div className="card overflow-hidden"><Rows columns={[{ key: 'no', label: 'Number', kind: 'text' }, { key: 'on', label: 'Paid on', kind: 'date' }, { key: 'amount', label: 'Amount', kind: 'money' }, { key: 'method', label: 'How', kind: 'text' }, { key: 'reference', label: 'Reference', kind: 'text' }, { key: 'status', label: 'Status', kind: 'status' }, { key: 'reason', label: 'Our answer', kind: 'text' }]} rows={d.items} empty="You have not told us about a payment yet." /></div></Page>
}
export function Schemes() { const q = use('schemes'), d: any = q.data; return d ? <Page title="Schemes" sub="What you have bought and earned so far."><div className="card pt-4"><SchemeList items={d.items} /></div></Page> : <Wait q={q} /> }
export function Questions() {
  const q = use('tickets'), d: any = q.data
  if (!d) return <Wait q={q} />
  return <Page title="Questions and complaints" actions={<FormBtn size={null} tone="primary" label="Ask us" title="Ask us" path="/dealer/tickets" submit="Send" fields={[{ name: 'title', label: 'Subject', required: true }, { name: 'type', label: 'About', kind: 'select', value: 'question', required: true, options: [['question', 'Question'], ['complaint', 'Complaint'], ['request', 'Request']].map(([value, label]) => ({ value, label })) }, { name: 'details', label: 'Details', kind: 'textarea' }]} />}>{!d.items.length ? <div className="card"><Empty title="Nothing asked yet" icon="message-circle">We answer here, and you see it at once.</Empty></div> : <ul className="grid gap-3">{d.items.map((t: any) => <li key={t.id} className="card p-5"><div className="flex items-center gap-3"><b className="flex-1">{t.title}</b><Tag v={t.status} /></div><p className="faint text-[13px]">{t.no}, {day(t.on)}</p>{t.details && <p className="soft mt-2">{t.details}</p>}{t.answer && <p className="mt-3 rounded-xl p-3" style={{ background: 'var(--deep)' }}>{t.answer}</p>}</li>)}</ul>}</Page>
}
export function Document() {
  const { type = '', id = '' } = useParams(), q = use(`doc/${type}/${id}`), d: any = q.data, nav = useNavigate(), [, setCart] = useCart(), toast = useToast()
  if (!d) return <Wait q={q} />
  const again = () => { setCart(d.lines.filter((l: any) => l.product_id).map((l: any) => ({ id: l.product_id, name: l.name, unit: '', price: Number(l.rate), qty: Number(l.qty) }))); toast('Added to your order.'); nav('/dealer/catalogue') }
  return (
    <Page title={<span className="flex flex-wrap items-center gap-3">{type === 'order' ? 'Order' : 'Invoice'} {d.no}<Tag v={d.status} /></span>} sub={`${day(d.on)}${d.due ? `, ${type === 'order' ? 'needed by' : 'due'} ${day(d.due)}` : ''}`} actions={<>{type === 'invoice' && <Btn onClick={() => download(`/dealer/pdf/invoice/${id}`)}><Download size={16} />PDF</Btn>}{type === 'order' && d.lines[0]?.product_id && <Btn onClick={again}>Order again</Btn>}<Btn onClick={() => nav(-1)}>Back</Btn></>}>
      <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_340px]">
        <div className="card overflow-hidden"><Rows columns={[...(d.lines.some((l: any) => l.photo) ? [{ key: 'photo', label: 'Photo', kind: 'photo' }] : []), { key: 'sku', label: 'Code', kind: 'text' }, { key: 'name', label: 'Product', kind: 'text' }, { key: 'qty', label: 'Quantity', kind: 'qty' }, ...(type === 'order' ? [{ key: 'sent', label: 'Sent', kind: 'qty' }] : []), { key: 'rate', label: 'Rate', kind: 'money' }, { key: 'tax', label: 'GST', kind: 'pct' }, { key: 'amount', label: 'Amount', kind: 'money' }]} rows={d.lines} />{d.memo && <p className="soft border-t px-5 py-3 rule">{d.memo}</p>}<dl className="ml-auto grid max-w-[320px] gap-1.5 border-t px-5 py-4 rule">{[['Before GST', d.subtotal], ['GST', d.tax], ['Total', d.total]].map(([a, b]) => <div key={a} className="flex justify-between"><dt className="soft">{a}</dt><dd className="num font-semibold">{money(b)}</dd></div>)}</dl></div>
        <Panel title="Deliveries">{(d.sent ?? d.deliveries ?? []).length ? <ul className="grid gap-3 px-[18px] pt-1 pb-5">{(d.sent ?? d.deliveries).map((x: any) => <li key={x.no}><span className="flex justify-between"><b>{x.no}</b><Tag v={x.status} /></span><span className="soft text-[13.5px]">{x.on && day(x.on)}{x.transporter && `, ${x.transporter}`}{x.tracking && `, ${x.tracking}`}</span></li>)}</ul> : <p className="soft px-[18px] pt-1 pb-5">Nothing has been sent yet.</p>}</Panel>
      </div>
    </Page>
  )
}
