import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/react-query'
import { ChevronRight, Download, MessageCircle, Mic, Minus, Plus, Search, ShoppingCart } from 'lucide-react'
import { useEffect, useState, type ReactNode } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { api, download, qs } from '@/lib/api'
import { day, iso, moment, money, qty, words } from '@/lib/format'
import { useMe } from '@/lib/session'
import { FormSheet, useDebounced } from '@/ui/form'
import { Icon } from '@/ui/icons'
import { Btn, Empty, Failed, Loading, Page, Panel, Segmented, Sheet, Tag, useToast } from '@/ui/kit'
import { DataTable, Rows } from '@/ui/table'
import { FormBtn } from './lists'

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
const Ages = ({ rows }: { rows: any[] }) => <dl className="grid grid-cols-2 gap-2 px-[18px] pt-1 pb-3 sm:grid-cols-4">{rows.map((x) => <div key={x.label} className="rounded-xl px-3 py-2.5" style={{ background: 'var(--sunk)' }}><dt className="soft text-[12.5px]">{x.label}</dt><dd className="num mt-0.5 font-bold">{money(x.value, false)}</dd></div>)}</dl>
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

/** Dashboard D5 of the specification: nine panels and nothing else. */
export function Home() {
  const [period, setPeriod] = useState('month'), q = useQuery({ queryKey: ['dealer', 'dashboard', period], queryFn: () => api(`/dealer/dashboard${qs({ period })}`), placeholderData: keepPreviousData }), d: any = q.data, me = useMe()
  if (!d) return <Wait q={q} />
  return (
    <Page title={d.name} sub={`Your account with ${me.company.name}.`} actions={<Segmented value={period} items={PERIODS} onChange={setPeriod} />}>
      <div className="grid items-stretch gap-4 lg:grid-cols-2 xl:grid-cols-3">
        <Panel title="My account" side={<More to="/dealer/ledger">Ledger</More>}><p className="px-[18px] pt-1 pb-3"><span className="soft block text-[13px]">{Number(d.account.balance) >= 0 ? 'Outstanding' : 'In your favour'}</span><span className="display num text-[32px]">{money(Math.abs(d.account.balance))}</span></p><Ages rows={d.account.ageing} /></Panel>
        <Panel title="Orders" side={<More to="/dealer/orders?tab=history">History</More>}><OrderWays d={d} /><ul>{d.orders.rows.map((x: any) => <Line_ key={x.id} a={x.no} b={`${day(x.on)}${x.hours !== null ? `, filled in ${hours(x.hours)}` : ''}`} c={money(x.total, false)} side={<Tag v={x.status} />} to={`/dealer/doc/order/${x.id}`} />)}</ul>{!d.orders.rows.length && <None>You have not ordered yet.</None>}<p className="soft px-[18px] pt-2 pb-4 text-[13.5px]">Average time to fill an order: <b className="num">{hours(d.orders.hours)}</b></p></Panel>
        <Panel title="Direct payment" side={<More to="/dealer/payments">Payments</More>}><div className="flex flex-wrap items-center gap-3 px-[18px] pt-1 pb-3"><Paid /><span className="soft text-[13px]">Online payment is not set up. Pay by bank or UPI, then send the reference.</span></div><ul>{d.payments.map((x: any) => <Line_ key={x.id} a={money(x.amount)} b={`${x.reference}, ${day(x.on)}`} side={<Tag v={x.status} />} to="/dealer/payments" />)}</ul></Panel>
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
const Paid = () => <FormBtn size={null} tone="primary" label="Submit a payment" title="Tell us about a payment" path="/dealer/payments" submit="Send" fields={[{ name: 'amount', label: 'Amount', kind: 'number', required: true, half: true }, { name: 'on_date', label: 'Paid on', kind: 'date', value: iso(), required: true, half: true }, { name: 'method', label: 'How', kind: 'select', value: 'bank', required: true, half: true, options: [['bank', 'Bank transfer'], ['upi', 'UPI'], ['cheque', 'Cheque'], ['cash', 'Cash']].map(([value, label]) => ({ value, label })) }, { name: 'reference', label: 'Reference number', required: true, half: true }, { name: 'title', label: 'For which invoices' }]} />
/** Portal, WhatsApp or voice. Voice is a screen only: nothing listens behind it. */
function OrderWays({ d }: { d: any }) {
  const nav = useNavigate(), [talk, set] = useState(false), n = (d.phone ?? '').replace(/\D/g, '')
  return <div className="flex flex-wrap gap-2 px-[18px] pt-1 pb-3"><Btn tone="primary" onClick={() => nav('/dealer/orders')}><ShoppingCart size={16} />Place an order</Btn><Btn onClick={() => window.open(`https://wa.me/${n.length === 10 ? `91${n}` : n}?text=${encodeURIComponent(`Order from ${d.name}:\n`)}`, '_blank', 'noopener')}><MessageCircle size={16} />WhatsApp</Btn><Btn onClick={() => set(true)}><Mic size={16} />Voice</Btn>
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
  const q = use('ledger'), d: any = q.data
  if (!d) return <Wait q={q} />
  return <Page title="Ledger and ageing" sub={Number(d.balance) >= 0 ? `Outstanding ${money(d.balance)}.` : `${money(-d.balance)} is in your favour.`} actions={<Btn onClick={() => download('/dealer/ledger?export=pdf')}><Download size={16} />Statement PDF</Btn>}><div className="card mb-4 pt-4 pb-1"><Ages rows={d.ageing} /></div><div className="card overflow-hidden"><Rows columns={[{ key: 'date', label: 'Date', kind: 'date' }, { key: 'what', label: 'What', kind: 'text' }, { key: 'no', label: 'Number', kind: 'text' }, { key: 'billed', label: 'Billed', kind: 'money' }, { key: 'paid', label: 'Paid', kind: 'money' }, { key: 'balance', label: 'Balance', kind: 'money' }]} rows={d.items} empty="Nothing has been billed yet." /></div></Page>
}
export function Payments() {
  const q = use('payments'), d: any = q.data
  if (!d) return <Wait q={q} />
  return <Page title="Payment submission" sub="A payment counts once our accounts team has found it in the bank. Then its receipt is here." actions={<Paid />}><div className="card overflow-hidden"><Rows columns={[{ key: 'no', label: 'Number', kind: 'text' }, { key: 'on', label: 'Paid on', kind: 'date' }, { key: 'amount', label: 'Amount', kind: 'money' }, { key: 'method', label: 'How', kind: 'text' }, { key: 'reference', label: 'Reference', kind: 'text' }, { key: 'status', label: 'Status', kind: 'status' }, { key: 'reason', label: 'Our answer', kind: 'text' }]} rows={d.items} action={(r) => (r.receipt_id ? paper('receipt', { id: r.receipt_id, no: r.receipt }) : null)} empty="You have not told us about a payment yet." /></div></Page>
}
export function Targets() {
  const [period, set] = useState('month'), q = useQuery({ queryKey: ['dealer', 'purchases', period], queryFn: () => api(`/dealer/purchases${qs({ period })}`), placeholderData: keepPreviousData }), d: any = q.data
  if (!d) return <Wait q={q} />
  return <Page title="Targets and purchases" actions={<Segmented value={period} items={PERIODS} onChange={set} />}><div className="grid gap-4 lg:grid-cols-2"><Panel title="Targets"><Goals rows={d.targets} /></Panel><Panel title="Schemes"><SchemeList items={d.schemes} /></Panel><Panel title="Purchases by product" className="lg:col-span-2"><Products rows={d.products} /></Panel></div></Page>
}
export function Documents() {
  const [sp, set] = useSearchParams(), kind = sp.get('kind') ?? 'invoice', nav = useNavigate(), from = sp.get('from'), to = sp.get('to'), q = useQuery({ queryKey: ['dealer', 'documents', kind], queryFn: () => api(`/dealer/documents${qs({ kind })}`), enabled: kind !== 'price_list' }), d: any = q.data
  const rows = (d?.items ?? []).filter((x: any) => (!from || x.on >= from) && (!to || x.on <= to))
  return <Page title="Documents" sub={from ? `${day(from)} to ${day(to)}` : 'Every download is written down.'} actions={<Segmented value={kind} items={[['invoice', 'Invoices'], ['credit_note', 'Credit notes'], ['price_list', 'Price list and statement'], ['log', 'Downloaded']]} onChange={(k) => set({ kind: k }, { replace: true })} />}>
    <div className="card overflow-hidden">{kind === 'price_list' ? <ul>{[['My price list', 'Every product with your price', '/dealer/price-list'], ['Catalogue', 'Every product with its photo and your price', '/dealer/catalogue'], ['Statement of account', 'All bills, payments and credits', '/dealer/ledger?export=pdf']].map(([a, b, p]) => <Line_ key={a} a={a} b={b} side={<Btn size="sm" onClick={() => download(p)}><Download size={15} />PDF</Btn>} />)}</ul> : !d ? <Wait q={q} />
      : kind === 'log' ? <Rows columns={[{ key: 'on', label: 'When', kind: 'datetime' }, { key: 'no', label: 'File', kind: 'text' }]} rows={rows} empty="Nothing downloaded yet." />
      : kind === 'invoice' ? <Rows columns={[{ key: 'no', label: 'Invoice', kind: 'text' }, { key: 'on', label: 'Date', kind: 'date' }, { key: 'due', label: 'Due', kind: 'date' }, { key: 'amount', label: 'Total', kind: 'money' }, { key: 'owed', label: 'Still to pay', kind: 'money' }, { key: 'status', label: 'Status', kind: 'status' }]} rows={rows} onRow={(r) => nav(`/dealer/doc/invoice/${r.id}`)} action={(r) => paper('invoice', r)} empty="No invoice yet." />
      : <Rows columns={[{ key: 'no', label: 'Credit note', kind: 'text' }, { key: 'on', label: 'Date', kind: 'date' }, { key: 'reason', label: 'Reason', kind: 'text' }, { key: 'amount', label: 'Amount', kind: 'money' }]} rows={rows.map((x: any) => ({ ...x, id: x.kind + x.id, raw: x }))} action={(r) => paper(r.kind, r.raw)} empty="No credit note yet." />}</div></Page>
}
export function Document() {
  const { type = '', id = '' } = useParams(), q = use(`doc/${type}/${id}`), d: any = q.data, nav = useNavigate(), [, setCart] = useCart(), toast = useToast()
  if (!d) return <Wait q={q} />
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
