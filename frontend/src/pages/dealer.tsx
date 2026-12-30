import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/react-query'
import { ChevronRight, Download, MessageCircle, Mic, Minus, Plus, Printer, Search, ShoppingCart } from 'lucide-react'
import { useContext, useEffect, useState, type ReactNode } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { api, download, qs } from '@/lib/api'
import { day, iso, moment, money, qty, words } from '@/lib/format'
import { useMe } from '@/lib/session'
import { FormSheet, useDebounced } from '@/ui/form'
import { Icon } from '@/ui/icons'
import { Avatar, Btn, Empty, Failed, Loading, Only, Page, Panel, Segmented, Sheet, Tag, useToast } from '@/ui/kit'
import { DataTable, Rows } from '@/ui/table'
import { DealerTalk, DueCard, InvoiceSheet, PayWith } from './invoice'

const use = (path: string) => useQuery({ queryKey: ['dealer', path], queryFn: () => api(`/dealer/${path}`) })
const Wait = ({ q }: { q: any }) => (q.error ? <Failed error={q.error} retry={q.refetch} /> : <Loading rows={8} />)
const Progress = ({ pct }: { pct: number }) => <div className="mt-2 h-2.5 rounded-full" style={{ background: 'var(--mute-bg)' }}><span className="block h-full rounded-full" style={{ background: 'var(--line)', width: `${Math.min(100, Math.max(0, pct))}%` }} /></div>

function SchemeList({ items }: { items: any[] }) {
  if (!items.length) return <p className="soft px-[18px] pt-1 pb-5">No scheme is running now.</p>
  return <ul className="grid gap-3 px-[18px] pt-1 pb-5">{items.map((s) => <li key={s.id} className="rounded-2xl p-4" style={{ background: 'var(--sunk)' }}><div className="flex items-baseline justify-between gap-3"><b>{s.title}</b><span className="soft text-[13px]">until {day(s.ends)}</span></div><p className="soft mt-1 text-[14px]">Bought {money(s.bought, false)}. Earned {money(s.earned, false)} at {qty(s.rate)}%.{s.more ? ` ${money(s.more, false)} more reaches the next step.` : ''}</p>{s.terms && <p className="soft mt-1 text-[13px]">{s.terms}</p>}<ul className="mt-2 flex flex-wrap gap-2">{(s.slabs ?? []).map((x: any, i: number) => <li key={i} className="tag tag-info">From {money(x.from_amount, false)}: {qty(x.pct ?? x.percent ?? x.rate)}%</li>)}</ul></li>)}</ul>
}

const PERIODS: [string, string][] = [['month', 'Month'], ['quarter', 'Quarter'], ['year', 'Year']]
const hours = (h: number | null) => (h === null || h === undefined ? 'None yet' : h < 48 ? `${qty(h)} h` : `${qty(Math.round(h / 24))} days`)
const More = ({ to, children = 'See all' }: { to: string; children?: ReactNode }) => <Link to={to} className="linkish text-[13.5px]">{children}</Link>
const None = ({ children }: { children: ReactNode }) => <p className="soft px-[18px] pt-1 pb-5">{children}</p>
/** One line of a panel: a name, what it means, a figure. */
const Line_ = ({ a, b, c, to, onClick, side }: { a: ReactNode; b?: ReactNode; c?: ReactNode; to?: string; onClick?: () => void; side?: ReactNode }) => { const nav = useNavigate(), go = onClick ?? (to ? () => nav(to) : undefined); return <li className="flex items-center gap-3 border-b px-[18px] py-2.5 last:border-0 rule"><button className="min-w-0 flex-1 text-left enabled:hover:underline" disabled={!go} onClick={go}><b className="block truncate font-semibold">{a}</b>{b && <span className="soft block text-[13px]">{b}</span>}</button>{c && <span className="num font-bold">{c}</span>}{side}</li> }
const Ages = ({ rows }: { rows: any[] }) => <dl className="grid grid-cols-2 gap-2 px-[18px] pt-1 pb-3 sm:grid-cols-3">{rows.map((x) => <div key={x.label} className="rounded-xl px-3 py-2.5" style={{ background: 'var(--sunk)' }}><dt className="soft text-[12.5px]">{x.label}</dt><dd className="num mt-0.5 font-bold">{money(x.value, false)}</dd></div>)}</dl>
function Goals({ rows }: { rows: any[] }) {
  const nav = useNavigate()
  if (!rows.length) return <None>No target is set for this period.</None>
  return <ul className="grid gap-4 px-[18px] pt-1 pb-4">{rows.map((t) => { const pct = (100 * t.done) / (t.target || 1); return <li key={t.id}><button className="block w-full text-left" onClick={() => nav(t.link)}><span className="flex justify-between"><b>{t.title}</b><b className="num">{Math.round(pct)}%</b></span><Progress pct={pct} /><span className="soft num mt-1.5 flex flex-wrap gap-x-4 text-[13px]"><span>Target {money(t.target, false)}</span><span>Achieved {money(t.done, false)}</span><span>Balance {money(t.left, false)}</span><span>until {day(t.ends)}</span></span></button></li> })}</ul>
}
const paper = (kind: string, x: any) => <Btn size="sm" onClick={() => download(`/dealer/pdf/${kind}/${x.id}`)} aria-label={`Download ${x.no}`}><Download size={15} />PDF</Btn>

function Products({ rows, className }: { rows: any[]; className?: string }) {
  const [of, set] = useState<any>(null), nav = useNavigate(), d = useQuery({ queryKey: ['dealer', 'bought', of?.id], queryFn: () => api(`/dealer/purchases/${of.id}`), enabled: !!of }).data
  return <div className={className}>{rows.length ? <Rows columns={[{ key: 'label', label: 'Product', kind: 'text' }, { key: 'qty', label: 'Quantity', kind: 'qty' }, { key: 'value', label: 'Value before GST', kind: 'money' }]} rows={rows} onRow={set} /> : <None>Nothing bought in this period.</None>}
    <Sheet open={!!of} onClose={() => set(null)} title={of?.label ?? ''} sub="Your invoices with this product">{d ? <Rows columns={[{ key: 'no', label: 'Invoice', kind: 'text' }, { key: 'on', label: 'Date', kind: 'date' }, { key: 'qty', label: 'Quantity', kind: 'qty' }, { key: 'rate', label: 'Rate', kind: 'money' }]} rows={d.items} onRow={(r) => nav(`/dealer/doc/invoice/${r.id}`)} /> : <Loading rows={3} />}</Sheet></div>
}
/** Whether a product can be had now. How many there are is not shown to dealers. */
function Availability() {
  const [q, set] = useState(''), term = useDebounced(q), { data } = useQuery({ queryKey: ['dealer', 'products', term, '', 1], queryFn: () => api(`/dealer/products${qs({ search: term, page: 1 })}`), placeholderData: keepPreviousData })
  return <><div className="relative mx-[18px] mt-1 mb-2"><Search size={16} className="faint absolute top-1/2 left-3 -translate-y-1/2" /><input type="search" className="input !pl-9" placeholder="Product, code or brand" aria-label="Check stock" value={q} onChange={(e) => set(e.target.value)} /></div>
    {!data ? <Loading rows={3} /> : !data.items.length ? <None>No product matches.</None> : <ul className="pb-2">{data.items.slice(0, 5).map((p: any) => <Line_ key={p.id} a={p.name} b={p.sku} side={<Tag v={p.stock === 'available' ? 'In stock' : 'On order'} tone={p.stock === 'available' ? 'good' : 'warn'} />} />)}</ul>}</>
}

const Alerts = ({ rows }: { rows: any[] }) => { const nav = useNavigate(), only = useContext(Only); return !only && rows?.length ? <ul className="mb-4 grid gap-2">{rows.map((x) => <li key={x.text}><button className="w-full rounded-2xl px-4 py-3 text-left font-medium hover:underline" style={{ background: `var(--${x.tone}-bg)`, color: `var(--${x.tone})` }} onClick={() => nav(x.link)}>{x.text}</button></li>)}</ul> : null }
/** What is late and what credit is left. A dealer without a limit is told so. */
const Credit = ({ c }: { c: any }) => <dl className="grid grid-cols-2 gap-2 px-[18px] pb-2">{[['Overdue', money(c.overdue, false), Number(c.overdue) > 0 ? 'var(--bad)' : undefined], ['Credit left', c.available === null ? 'No limit set' : money(c.available, false), c.available !== null && Number(c.available) < 0 ? 'var(--bad)' : undefined]].map(([a, b, color]) => <div key={a} className="rounded-xl px-3 py-2.5" style={{ background: 'var(--sunk)' }}><dt className="soft text-[12.5px]">{a}</dt><dd className="num mt-0.5 font-bold" style={{ color }}>{b}</dd></div>)}</dl>

/** Dashboard D5 of the specification: nine panels and nothing else. */
export function Home() {
  const [period, setPeriod] = useState('month'), q = useQuery({ queryKey: ['dealer', 'dashboard', period], queryFn: () => api(`/dealer/dashboard${qs({ period })}`), placeholderData: keepPreviousData }), d: any = q.data, me = useMe(), nav = useNavigate()
  if (!d) return <Wait q={q} />
  return (
    <Page title={d.name} sub={`Account ${d.code} with ${me.company.name}.`} actions={<><Btn onClick={() => nav('/dealer/profile')}>My details</Btn><Segmented value={period} items={PERIODS} onChange={setPeriod} /></>}>
      <Alerts rows={d.alerts} />
      <div className="grid items-stretch gap-4 lg:grid-cols-2 xl:grid-cols-3">
        <Panel title="My account" side={<More to="/dealer/ledger">Ledger</More>}><p className="px-[18px] pt-1 pb-3"><span className="soft block text-[13px]">{Number(d.account.balance) >= 0 ? 'Outstanding' : 'In your favour'}</span><span className="display num text-[32px]">{money(Math.abs(d.account.balance))}</span></p><Credit c={d.account} /><Ages rows={d.account.ageing} /></Panel>
        <Panel title="Orders" side={<More to="/dealer/orders?tab=history">History</More>}><OrderWays d={d} /><ul>{d.orders.rows.map((x: any) => <Line_ key={x.id} a={x.no} b={`${day(x.on)}${x.hours !== null ? `, filled in ${hours(x.hours)}` : ''}`} c={money(x.total, false)} side={<Tag v={x.status} />} to={`/dealer/doc/order/${x.id}`} />)}</ul>{!d.orders.rows.length && <None>You have not ordered yet.</None>}{d.orders.timed && <p className="soft px-[18px] pt-2 pb-4 text-[13.5px]">Average time to fill an order: <b className="num">{hours(d.orders.hours)}</b></p>}</Panel>
        <Panel title="Direct payment" side={<More to="/dealer/payments">Payments</More>}><div className="flex flex-wrap items-center gap-3 px-[18px] pt-1 pb-3"><PayOnline gate={d.gateway} due={d.account.balance} /><Paid /><span className="soft text-[13px]">{!d.gateway.on ? 'Online payment is not set up. Pay by bank or UPI, then send the reference.' : d.gateway.test ? 'Online payment is in test mode.' : 'Or pay by bank and send the reference.'}</span></div><ul>{d.payments.map((x: any) => <Line_ key={x.id} a={money(x.amount)} b={`${x.reference}, ${day(x.on)}`} side={<Tag v={x.status} />} to="/dealer/payments" />)}</ul></Panel>
        <Panel title="Stock position"><Availability /></Panel>
        <Panel title="Credit notes" side={<More to="/dealer/documents?kind=credit_note" />}>{d.notes.length ? <ul className="pb-2">{d.notes.map((x: any) => <Line_ key={x.kind + x.id} a={x.no} b={`${x.reason ?? ''}, ${day(x.on)}`} c={money(x.amount)} side={paper(x.kind, x)} />)}</ul> : <None>No credit note yet.</None>}</Panel>
        <Panel title="Targets vs purchases" side={<More to="/dealer/targets">Details</More>}><Goals rows={d.targets} />{d.schemes.length > 0 && <ul className="pb-2">{d.schemes.map((x: any) => <Line_ key={x.id} a={x.title} b={Number(x.rate) ? `You qualify at ${qty(x.rate)}%, earned ${money(x.earned, false)}` : x.more ? `Buy ${money(x.more, false)} more to qualify` : 'Not reached yet'} to="/dealer/targets" />)}</ul>}</Panel>
        <Panel title="Product-wise purchases" side={<More to="/dealer/targets" />} className="lg:col-span-2 xl:col-span-1"><Products rows={d.products} /></Panel>
        <Panel title="Price list and catalogue"><div className="flex flex-wrap gap-2 px-[18px] pt-1 pb-3"><Btn onClick={() => download('/dealer/price-list')}><Download size={16} />My price list</Btn><Btn onClick={() => download('/dealer/catalogue')}><Download size={16} />Catalogue with photos</Btn></div><p className="soft px-[18px] pb-5 text-[13.5px]">The prices are agreed for you, before GST.</p></Panel>
        <Panel title="Downloads" side={<More to="/dealer/documents" />}><ul className="pb-2">{[['Invoices', '/dealer/documents?kind=invoice'], ['Statement', '/dealer/ledger'], ['Credit notes', '/dealer/documents?kind=credit_note'], ['Price list', '/dealer/documents?kind=price_list']].map(([a, to]) => <Line_ key={a} a={a} to={to} side={<ChevronRight size={16} className="faint" />} />)}</ul></Panel>
      </div>
    </Page>
  )
}
const PROOF = '.pdf,.png,.jpg,.jpeg,.webp'
const sendProof = (id: number, file: File) => { const b = new FormData(); b.append('file', file); return api(`/dealer/payments/${id}/proof`, b) }
function Paid() {
  const [open, set] = useState(false), client = useQueryClient(), toast = useToast()
  return <><Btn tone="primary" onClick={() => set(true)}>Submit a payment</Btn><FormSheet open={open} onClose={() => set(false)} title="Tell us about a payment" sub="It stays pending until our accounts team finds it in the bank." label="Send" fields={[{ name: 'amount', label: 'Amount', kind: 'number', required: true, half: true }, { name: 'on_date', label: 'Paid on', kind: 'date', value: iso(), required: true, half: true }, { name: 'method', label: 'How', kind: 'select', value: 'bank', required: true, half: true, options: [['bank', 'Bank transfer'], ['upi', 'UPI'], ['cheque', 'Cheque'], ['cash', 'Cash']].map(([value, label]) => ({ value, label })) }, { name: 'reference', label: 'Reference number', required: true, half: true }, { name: 'title', label: 'For which invoices' }, { name: 'file', label: 'Proof, a picture or PDF', kind: 'file', accept: PROOF }]}
    submit={async (v, raw) => { const { file: _, ...body } = v, r = await api('/dealer/payments', body); if (raw.file) await sendProof(r.id, raw.file).catch((e) => toast(`The payment was sent, but not the proof. ${e.message}`, 'bad')); client.invalidateQueries(); return r }} /></>
}
/** Razorpay's own checkout, loaded only when someone pays. Card and UPI details go to Razorpay, never through us. */
const checkout = () => new Promise<void>((ok, no) => {
  if ((window as any).Razorpay) return ok()
  const s = document.createElement('script')
  s.src = 'https://checkout.razorpay.com/v1/checkout.js'
  s.onload = () => ok()
  s.onerror = () => { s.remove(); no(new Error('The payment page could not be loaded. Check your internet or ad blocker.')) }
  document.head.append(s)
})
/** Opens Razorpay's checkout for an amount. It returns when the window is open; the answer comes from our server. */
function usePay() {
  const client = useQueryClient(), toast = useToast()
  return async (v: { amount: any; method?: string }) => {
    await checkout()
    const o = await api('/dealer/pay/order', { amount: v.amount })
    let paid = false
    const box = new (window as any).Razorpay({
      key: o.key, order_id: o.order_id, amount: o.amount, currency: o.currency, name: o.name, description: o.about, prefill: { ...o.who, ...(v.method ? { method: v.method } : {}) }, theme: { color: getComputedStyle(document.documentElement).getPropertyValue('--line').trim() || undefined },
      handler: async (r: any) => {
        paid = true
        try { const a = await api('/dealer/pay/verify', { razorpay_order_id: r.razorpay_order_id, razorpay_payment_id: r.razorpay_payment_id, razorpay_signature: r.razorpay_signature }); toast(a.message, a.status === 'started' ? 'bad' : undefined) }
        catch (e: any) { toast(`${e.message} If money left your account, press Check beside the payment.`, 'bad') }
        client.invalidateQueries()
      },
      modal: { ondismiss: () => { if (!paid) { toast('The payment was not finished.', 'bad'); client.invalidateQueries() } } },
    })
    box.on('payment.failed', (r: any) => toast(r.error?.description || 'The payment failed. You can try again.', 'bad'))
    box.open()
  }
}
function PayOnline({ gate, due }: { gate?: { on: boolean; test: boolean }; due?: any }) {
  const [open, set] = useState(false), pay = usePay()
  if (!gate?.on) return null
  return <><Btn tone="primary" onClick={() => set(true)}>Pay online</Btn><FormSheet open={open} onClose={() => set(false)} title="Pay online" sub={gate.test ? 'Test mode. No real money moves and your account does not change.' : 'UPI, card or net banking. Your receipt is made at once.'} label="Continue" fields={[{ name: 'amount', label: 'Amount in rupees', kind: 'number', required: true, value: Number(due) > 0 ? String(due) : '' }]} submit={pay} /></>
}
function CheckPaid({ id }: { id: number }) {
  const [busy, set] = useState(false), client = useQueryClient(), toast = useToast()
  return <Btn size="sm" disabled={busy} onClick={async () => { set(true); try { const r = await api(`/dealer/pay/${id}/check`, {}); toast(r.message); client.invalidateQueries() } catch (e: any) { toast(e.message, 'bad') } finally { set(false) } }}>Check</Btn>
}
function AddProof({ id }: { id: number }) {
  const [open, set] = useState(false), client = useQueryClient()
  return <><Btn size="sm" onClick={() => set(true)}>Add proof</Btn><FormSheet open={open} onClose={() => set(false)} title="Add proof of payment" label="Add" fields={[{ name: 'file', label: 'A picture or PDF', kind: 'file', accept: PROOF, required: true }]} submit={async (_, raw) => { const r = await sendProof(id, raw.file); client.invalidateQueries(); return r }} /></>
}
/** Portal, WhatsApp or voice. Voice is a screen only: nothing listens behind it. */
function OrderWays({ d }: { d: any }) {
  const nav = useNavigate(), [talk, set] = useState(false), n = (d.phone ?? '').replace(/\D/g, '')
  return <div className="flex flex-wrap gap-2 px-[18px] pt-1 pb-3"><Btn tone="primary" onClick={() => nav('/dealer/orders')}><ShoppingCart size={16} />Place an order</Btn>{n && <Btn title="A message is a request. It becomes an order when you place it here or we confirm it." onClick={() => window.open(`https://wa.me/${n.length === 10 ? `91${n}` : n}?text=${encodeURIComponent(`Order from ${d.name}:\n`)}`, '_blank', 'noopener')}><MessageCircle size={16} />Ask on WhatsApp</Btn>}<Btn onClick={() => set(true)}><Mic size={16} />Voice</Btn>
    <Sheet open={talk} onClose={() => set(false)} title="Order by voice" footer={<Btn tone="primary" onClick={() => { set(false); nav('/dealer/orders') }}>Use the catalogue</Btn>}><div className="grid justify-items-center gap-4 py-8 text-center"><span className="grid size-20 place-items-center rounded-full text-(--on-line)" style={{ background: 'var(--line)', opacity: 0.55 }}><Mic size={34} /></span><p className="max-w-xs">Voice ordering is not connected yet. Please order from the catalogue.</p></div></Sheet></div>
}

type Line = { id: number; name: string; unit: string; price: number; qty: number }
function useCart() {
  const me = useMe(), key = `cart-${me.id}-${me.company.id}`, [c, set] = useState<Line[]>(() => { try { return JSON.parse(localStorage.getItem(key) ?? '[]') } catch { return [] } })
  useEffect(() => localStorage.setItem(key, JSON.stringify(c)), [c, key])
  return [c, set] as const
}
function Catalogue() {
  const [term, setTerm] = useState(''), search = useDebounced(term, 250), [cat, setCat] = useState(''), [page, setPage] = useState(1), [cart, setCart] = useCart(), [send, setSend] = useState(false), nav = useNavigate(), client = useQueryClient()
  useEffect(() => setPage(1), [search, cat])
  const { data: d, error } = useQuery({ queryKey: ['dealer', 'products', search, cat, page], queryFn: () => api(`/dealer/products${qs({ search, category_id: cat, page })}`), placeholderData: keepPreviousData })
  const put = (p: any, n: number) => setCart((c) => (n <= 0 ? c.filter((x) => x.id !== p.id) : c.some((x) => x.id === p.id) ? c.map((x) => (x.id === p.id ? { ...x, qty: n } : x)) : [...c, { id: p.id, name: p.name, unit: p.unit, price: Number(p.price), qty: n }]))
  const Step = ({ p, n }: { p: any; n: number }) => <span className="inline-flex items-center gap-1"><button className="icon-btn !size-8" aria-label={`One less ${p.name}`} onClick={() => put(p, n - 1)}><Minus size={15} /></button><input className="input input-sm num !w-16 text-center" type="number" min={0} aria-label={`Quantity of ${p.name}`} value={n} onChange={(e) => put(p, Number(e.target.value))} /><button className="icon-btn !size-8" aria-label={`One more ${p.name}`} onClick={() => put(p, n + 1)}><Plus size={15} /></button></span>
  return (
    <>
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
    </>
  )
}

const st = (s: string) => ({ key: 'status', label: 'Status', options: s.split(' ').map((v) => ({ value: v, label: v.replace(/_/g, ' ').replace(/^./, (c) => c.toUpperCase()) })) })
export function Orders() {
  const [sp, set] = useSearchParams(), tab = sp.get('tab') ?? (sp.get('status') ? 'history' : 'new')
  return <Page title="Orders" sub={tab === 'new' ? 'Prices are yours, before GST.' : undefined} actions={<Segmented value={tab} items={[['new', 'New order'], ['history', 'History']]} onChange={(t) => set({ tab: t }, { replace: true })} />}>
    {tab === 'new' ? <Catalogue /> : <DataTable api="/dealer/orders" dates filters={[st('draft pending_approval confirmed processing partially_dispatched dispatched completed cancelled')]} open={(r) => `/dealer/doc/order/${r.id}`} empty={<Empty title="No orders yet" icon="shopping-cart">Choose products and send your first order.</Empty>} />}</Page>
}
export function Ledger() {
  const [from, setFrom] = useState(''), [to, setTo] = useState(''), nav = useNavigate(), range = qs({ from, to }), q = useQuery({ queryKey: ['dealer', 'ledger', from, to], queryFn: () => api(`/dealer/ledger${range}`), placeholderData: keepPreviousData }), d: any = q.data
  if (!d) return <Wait q={q} />
  const day_ = (label: string, v: string, set: (s: string) => void) => <label className="soft inline-flex items-center gap-2 text-[14px]">{label}<input type="date" className="input !w-40" value={v} onChange={(e) => set(e.target.value)} /></label>
  return <Page title="Ledger and ageing" sub={Number(d.balance) >= 0 ? `Outstanding ${money(d.balance)}.` : `${money(-d.balance)} is in your favour.`} actions={<>{day_('From', from, setFrom)}{day_('To', to, setTo)}<Btn onClick={() => download(`/dealer/ledger${qs({ from, to, export: 'pdf' })}`)}><Download size={16} />Statement PDF</Btn></>}>
    <div className="card mb-4 pt-4 pb-1"><Credit c={d.credit} /><Ages rows={d.ageing} /></div>
    <div className="card overflow-hidden"><p className="flex flex-wrap justify-between gap-3 border-b px-[18px] py-3 rule"><span><span className="soft">Opening balance </span><b className="num">{money(d.opening)}</b></span><span><span className="soft">Closing balance </span><b className="num">{money(d.closing)}</b></span></p>
      <Rows columns={[{ key: 'date', label: 'Date', kind: 'date' }, { key: 'what', label: 'What', kind: 'text' }, { key: 'no', label: 'Number', kind: 'text' }, { key: 'billed', label: 'Billed', kind: 'money' }, { key: 'paid', label: 'Paid', kind: 'money' }, { key: 'balance', label: 'Balance', kind: 'money' }]} rows={d.items} empty="Nothing in these days." onRow={(r) => (r.kind === 'invoice' ? nav(`/dealer/doc/invoice/${r.ref}`) : download(`/dealer/pdf/${r.kind}/${r.ref}`))} /></div></Page>
}
export function Profile() {
  const q = use('profile'), d: any = q.data
  if (!d) return <Wait q={q} />
  const facts = (rows: [string, ReactNode][]) => <dl className="grid gap-2.5 px-[18px] pt-1 pb-5">{rows.filter(([, b]) => b).map(([a, b]) => <div key={a} className="flex justify-between gap-4"><dt className="soft">{a}</dt><dd className="min-w-0 text-right font-semibold break-words">{b}</dd></div>)}</dl>
  return <Page title={d.name} sub="What we have on file about you. Call us to change it."><div className="grid items-start gap-4 lg:grid-cols-2">
    <Panel title="Your details">{facts([['Account', d.code], ['Group', d.category], ['GSTIN', d.gstin], ['Phone', d.phone], ['E-mail', d.email], ['City', d.city], ['Salesperson', d.salesperson]])}</Panel>
    <Panel title="Credit">{facts([['Credit days', d.payment_days], ['Credit limit', d.credit.limit ? money(d.credit.limit) : 'No limit set'], ['Orders not billed yet', money(d.credit.open_orders)], ['Credit left', d.credit.available === null ? null : money(d.credit.available)], ['Overdue', money(d.credit.overdue)]])}</Panel>
    <Panel title="Addresses">{d.addresses.length ? <ul className="pb-2">{d.addresses.map((x: any, i: number) => <Line_ key={i} a={x.line} b={[words(x.kind), x.city, x.pincode].filter(Boolean).join(', ')} />)}</ul> : <None>No address on file.</None>}</Panel>
    <Panel title="Contacts">{d.contacts.length ? <ul className="pb-2">{d.contacts.map((x: any, i: number) => <Line_ key={i} a={x.name} b={[x.title, x.phone, x.email].filter(Boolean).join(', ')} />)}</ul> : <None>No contact on file.</None>}</Panel>
    <Panel title={d.company.name} className="lg:col-span-2">{facts([['Address', d.company.address], ['Phone', d.company.phone], ['E-mail', d.company.email], ['GSTIN', d.company.gstin]])}</Panel></div></Page>
}
export function Payments() {
  const q = use('payments'), d: any = q.data
  if (!d) return <Wait q={q} />
  return <Page title="Payment submission" sub="A payment you tell us about counts once our accounts team has found it in the bank. Then its receipt is here." actions={<><PayOnline gate={d} /><Paid /></>}><div className="card overflow-hidden"><Rows columns={[{ key: 'no', label: 'Number', kind: 'text' }, { key: 'on', label: 'Paid on', kind: 'date' }, { key: 'amount', label: 'Amount', kind: 'money' }, { key: 'method', label: 'How', kind: 'text' }, { key: 'reference', label: 'Reference', kind: 'text' }, { key: 'status', label: 'Status', kind: 'status' }, { key: 'proof', label: 'Proof', kind: 'text' }, { key: 'reason', label: 'Our answer', kind: 'text' }]} rows={d.items} action={(r) => (r.receipt_id ? paper('receipt', { id: r.receipt_id, no: r.receipt }) : r.online ? (r.status === 'not_finished' ? <CheckPaid id={r.id} /> : null) : r.status === 'pending' ? <AddProof id={r.id} /> : null)} empty="You have not told us about a payment yet." /></div></Page>
}
export function Targets() {
  const [period, set] = useState('month'), q = useQuery({ queryKey: ['dealer', 'purchases', period], queryFn: () => api(`/dealer/purchases${qs({ period })}`), placeholderData: keepPreviousData }), d: any = q.data
  if (!d) return <Wait q={q} />
  return <Page title="Targets and purchases" actions={<Segmented value={period} items={PERIODS} onChange={set} />}><div className="grid gap-4 lg:grid-cols-2"><Panel title="Targets"><Goals rows={d.targets} /></Panel><Panel title="Schemes"><SchemeList items={d.schemes} /></Panel><Panel title="Purchases by product" className="lg:col-span-2"><Products rows={d.products} /></Panel></div></Page>
}
export function Documents() {
  const [sp, set] = useSearchParams(), kind = sp.get('kind') ?? 'invoice', nav = useNavigate(), from = sp.get('from'), to = sp.get('to'), late = sp.get('late'), q = useQuery({ queryKey: ['dealer', 'documents', kind], queryFn: () => api(`/dealer/documents${qs({ kind })}`), enabled: kind !== 'price_list' }), d: any = q.data
  const rows = (d?.items ?? []).filter((x: any) => (!from || x.on >= from) && (!to || x.on <= to) && (!late || (Number(x.owed) > 0 && x.due < iso())))
  return <Page title="Documents" sub={late ? 'Only invoices past their due date.' : from ? `${day(from)} to ${day(to)}` : 'Every download is written down.'} actions={<Segmented value={kind} items={[['invoice', 'Invoices'], ['credit_note', 'Credit notes'], ['price_list', 'Price list and statement'], ['log', 'Downloaded']]} onChange={(k) => set({ kind: k }, { replace: true })} />}>
    <div className="card overflow-hidden">{kind === 'price_list' ? <ul>{[['My price list', 'Every product with your price', '/dealer/price-list'], ['Catalogue', 'Every product with its photo and your price', '/dealer/catalogue'], ['Statement of account', 'All bills, payments and credits', '/dealer/ledger?export=pdf']].map(([a, b, p]) => <Line_ key={a} a={a} b={b} side={<Btn size="sm" onClick={() => download(p)}><Download size={15} />PDF</Btn>} />)}</ul> : !d ? <Wait q={q} />
      : kind === 'log' ? <Rows columns={[{ key: 'on', label: 'When', kind: 'datetime' }, { key: 'no', label: 'File', kind: 'text' }]} rows={rows} empty="Nothing downloaded yet." />
      : kind === 'invoice' ? <Rows columns={[{ key: 'no', label: 'Invoice', kind: 'text' }, { key: 'on', label: 'Date', kind: 'date' }, { key: 'due', label: 'Due', kind: 'date' }, { key: 'amount', label: 'Total', kind: 'money' }, { key: 'owed', label: 'Still to pay', kind: 'money' }, { key: 'status', label: 'Status', kind: 'status' }]} rows={rows} onRow={(r) => nav(`/dealer/doc/invoice/${r.id}`)} action={(r) => paper('invoice', r)} empty="No invoice yet." />
      : <Rows columns={[{ key: 'no', label: 'Credit note', kind: 'text' }, { key: 'on', label: 'Date', kind: 'date' }, { key: 'reason', label: 'Reason', kind: 'text' }, { key: 'amount', label: 'Amount', kind: 'money' }]} rows={rows.map((x: any) => ({ ...x, id: x.kind + x.id, raw: x }))} action={(r) => paper(r.kind, r.raw)} empty="No credit note yet." />}</div></Page>
}
export function Document() {
  const { type = '', id = '' } = useParams(), q = use(`doc/${type}/${id}`), d: any = q.data, nav = useNavigate(), [, setCart] = useCart(), toast = useToast()
  if (!d) return <Wait q={q} />
  if (type === 'invoice' && d.sheet) return <Invoice d={d} id={id} />
  const again = () => { setCart(d.lines.filter((l: any) => l.product_id).map((l: any) => ({ id: l.product_id, name: l.name, unit: '', price: Number(l.rate), qty: Number(l.qty) }))); toast('Added to your order.'); nav('/dealer/orders') }
  return (
    <Page title={<span className="flex flex-wrap items-center gap-3">{type === 'order' ? 'Order' : 'Invoice'} {d.no}<Tag v={d.status} /></span>} sub={`${day(d.on)}${d.due ? `, ${type === 'order' ? 'needed by' : 'due'} ${day(d.due)}` : ''}`} actions={<>{type === 'invoice' && <Btn onClick={() => download(`/dealer/pdf/invoice/${id}`)}><Download size={16} />PDF</Btn>}{type === 'order' && d.lines[0]?.product_id && <Btn onClick={again}>Order again</Btn>}<Btn onClick={() => nav(-1)}>Back</Btn></>}>
      <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_340px]">
        <div className="card overflow-hidden"><Rows columns={[...(d.lines.some((l: any) => l.photo) ? [{ key: 'photo', label: 'Photo', kind: 'photo' }] : []), { key: 'sku', label: 'Code', kind: 'text' }, { key: 'name', label: 'Product', kind: 'text' }, { key: 'qty', label: 'Quantity', kind: 'qty' }, ...(type === 'order' ? [{ key: 'sent', label: 'Sent', kind: 'qty' }] : []), { key: 'rate', label: 'Rate', kind: 'money' }, { key: 'tax', label: 'GST', kind: 'pct' }, { key: 'amount', label: 'Amount', kind: 'money' }]} rows={d.lines} />{d.memo && <p className="soft border-t px-5 py-3 rule">{d.memo}</p>}<dl className="ml-auto grid max-w-[320px] gap-1.5 border-t px-5 py-4 rule">{[['Before GST', d.subtotal], ['GST', d.tax], ['Total', d.total]].map(([a, b]) => <div key={a} className="flex justify-between"><dt className="soft">{a}</dt><dd className="num font-semibold">{money(b)}</dd></div>)}</dl></div>
        <Panel title={type === 'order' ? 'Tracking' : 'Deliveries'}>{d.steps?.length > 0 && <ol className="grid gap-2 px-[18px] pt-1 pb-3">{d.steps.map((x: any, i: number) => <li key={i} className="flex justify-between gap-3"><span className="font-semibold">{x.to === 'draft' ? 'Sent to us' : words(x.to)}</span><span className="soft num text-[13px]">{moment(x.at)}</span></li>)}</ol>}{(d.sent ?? d.deliveries ?? []).length ? <ul className="grid gap-3 px-[18px] pt-1 pb-5">{(d.sent ?? d.deliveries).map((x: any) => <li key={x.no}><span className="flex justify-between"><b>{x.no}</b><Tag v={x.status} /></span><span className="soft text-[13.5px]">{x.on && day(x.on)}{x.transporter && `, ${x.transporter}`}{x.tracking && `, ${x.tracking}`}</span></li>)}</ul> : <p className="soft px-[18px] pt-1 pb-5">Nothing has been sent yet.</p>}</Panel>
      </div>
    </Page>
  )
}
/** An invoice as the dealer sees it: what is due and how to pay on the left, the printed page beside it, the talk under it. */
function Invoice({ d, id }: { d: any; id: string }) {
  const [open, set] = useState(false), pay = usePay(), client = useQueryClient(), toast = useToast(), nav = useNavigate()
  return (
    <Page title={<span className="flex flex-wrap items-center gap-3">Invoice {d.no}<Tag v={Number(d.owed) <= 0 ? 'paid' : d.status === 'part_paid' ? 'part_paid' : 'not_paid'} /></span>} sub={day(d.on)} actions={<Btn onClick={() => nav(-1)}>Back</Btn>}>
      <div className="grid items-start gap-4 xl:grid-cols-[320px_minmax(0,1fr)]">
        <aside className="no-print grid gap-4">
          <DueCard d={d}>{Number(d.owed) > 0 && <Btn tone="primary" size="lg" onClick={() => set(true)}>Pay now</Btn>}<div className="flex gap-2"><Btn className="flex-1" onClick={() => download(`/dealer/pdf/invoice/${id}`)}><Download size={16} />Download</Btn><Btn aria-label="Print" title="Print" onClick={() => print()}><Printer size={16} /></Btn></div></DueCard>
          {d.salesperson && <Panel title="Salesperson"><div className="flex items-center gap-3 px-[18px] pt-1 pb-[18px]"><Avatar name={d.salesperson} size={40} /><div><b>{d.salesperson}</b><button className="linkish block" onClick={() => { const t = document.querySelector<HTMLTextAreaElement>('#talk textarea'); t?.scrollIntoView({ block: 'center' }); t?.focus() }}>Send message</button></div></div></Panel>}
          <Panel title="Deliveries">{d.sent?.length ? <ul className="grid gap-3 px-[18px] pt-1 pb-5">{d.sent.map((x: any) => <li key={x.no}><span className="flex justify-between"><b>{x.no}</b><Tag v={x.status} /></span><span className="soft text-[13.5px]">{[x.on && day(x.on), x.transporter, x.tracking].filter(Boolean).join(', ')}</span></li>)}</ul> : <None>Nothing has been sent yet.</None>}</Panel>
        </aside>
        <div className="grid gap-4"><InvoiceSheet d={d.sheet} /><div id="talk" className="no-print"><DealerTalk d={d} id={id} /></div></div>
      </div>
      <PayWith open={open} onClose={() => set(false)} d={d} online={(method) => pay({ amount: d.owed, method }).catch((e: any) => toast(e.message, 'bad'))} transfer={async (v) => { const r = await api('/dealer/payments', v); toast(r.message); client.invalidateQueries(); return r }} />
    </Page>
  )
}
export function Conversations() {
  const q = use('conversations'), d: any = q.data, nav = useNavigate()
  if (!d) return <Wait q={q} />
  return <Page title="Invoice conversations" sub="Your questions about an invoice and our answers."><div className="card overflow-hidden"><Rows columns={[{ key: 'no', label: 'Invoice', kind: 'text' }, { key: 'body', label: 'Last message', kind: 'text' }, { key: 'by', label: 'From', kind: 'text' }, { key: 'at', label: 'When', kind: 'datetime' }, { key: 'n', label: 'Messages', kind: 'talk' }, { key: 'owed', label: 'Still to pay', kind: 'money' }, { key: 'state', label: 'State', kind: 'status' }]} rows={d.items.map((x: any) => ({ ...x, by: x.mine ? 'You' : 'Us', state: x.mine ? 'waiting' : x.fresh ? 'new' : 'answered' }))} onRow={(r) => nav(`/dealer/doc/invoice/${r.id}`)} empty="No messages yet. Open an invoice and write to us there." /></div></Page>
}
export function Tickets() {
  const q = use('tickets'), d: any = q.data, client = useQueryClient(), toast = useToast(), [open, set] = useState(false)
  if (!d) return <Wait q={q} />
  const ask = <Btn tone="primary" onClick={() => set(true)}><Plus size={16} />Raise a ticket</Btn>
  return <Page title="Support tickets" sub="Ask us anything, or tell us what went wrong. Our sales team answers here." actions={ask}>
    {d.items.length ? <ul className="grid gap-3">{d.items.map((x: any) => <li key={x.id} className="card p-[18px]"><div className="flex flex-wrap items-center justify-between gap-2"><b>{x.title}</b><Tag v={x.status} /></div><p className="soft text-[13.5px]">{[x.no, words(x.type), moment(x.at)].filter(Boolean).join(', ')}</p>{x.details && <p className="mt-2 whitespace-pre-wrap">{x.details}</p>}{x.answer && <div className="mt-3 rounded-xl p-3.5" style={{ background: 'var(--sunk)' }}><b className="text-[13.5px]">Our answer</b><p className="whitespace-pre-wrap">{x.answer}</p></div>}</li>)}</ul>
      : <Empty title="No tickets yet" icon="life-buoy">Raise the first one with the button above.</Empty>}
    <FormSheet open={open} onClose={() => set(false)} title="Raise a support ticket" fields={[{ name: 'title', label: 'Subject', required: true }, { name: 'type', label: 'Type', kind: 'select', options: ['question', 'complaint', 'delivery', 'billing', 'quality', 'other'].map((v) => ({ value: v, label: words(v) })) }, { name: 'details', label: 'Details', kind: 'textarea' }]} initial={{ type: 'question' }} submit={async (v: any) => { const r = await api('/dealer/tickets', { title: v.title, type: v.type || 'question', details: v.details ?? '' }); toast(r.message); client.invalidateQueries(); return r }} />
  </Page>
}
