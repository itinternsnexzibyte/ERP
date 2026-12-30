import { useQuery, useQueryClient } from '@tanstack/react-query'
import { motion } from 'motion/react'
import { ArrowLeft, Lock, Plus, Send, Trash2 } from 'lucide-react'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { api } from '@/lib/api'
import { ago, day, iso, money, plus, qty } from '@/lib/format'
import { useLookups, useMe } from '@/lib/session'
import { Picker, useDebounced } from '@/ui/form'
import { Btn, cx, Failed, Flag, Loading, Panel, problem, Segmented, Sheet, Tabs, Tag, useToast } from '@/ui/kit'

/** The tax invoice as it is printed: the same page on the screen, in the portal and in the PDF. */
export function InvoiceSheet({ d, draft }: { d: any; draft?: boolean }) {
  const N = (v: any) => Number(v ?? 0), gross = d.lines.map((l: any) => Math.round(N(l.qty) * N(l.rate) * 100) / 100), all = gross.reduce((a: number, b: number) => a + b, 0), off = Math.round((all - N(d.subtotal)) * 100) / 100
  const rates = [...new Set(d.lines.map((l: any) => N(l.tax)))] as number[], pct = (t: string) => (rates.length === 1 ? ` @ ${t === 'IGST' ? rates[0] : rates[0] / 2}%` : ''), note = d.title === 'DEBIT NOTE'
  const who = (t: string, x: any) => <section className="grid content-start gap-0.5"><h3 className="inv-head">{t}</h3><b>{x.name}</b>{x.address && <span>{x.address}</span>}{x.phone && <span>Phone {x.phone}</span>}{x.gstin && <span className="mt-1">GSTIN NO.: {x.gstin}</span>}</section>
  const refs = [['Order', d.order_no], ['E-way bill', d.eway], ['Sent by', d.ship_via]].filter(([, b]) => b).map((x) => x.join(' ')).join(', '), got = N(d.paid) + N(d.credited)
  const sums: [string, any][] = [['SUBTOTAL', all], ['DISCOUNT', off], ['SUBTOTAL LESS DISCOUNT', d.subtotal], ...d.taxes.map((t: any) => [t.label + pct(t.label), t.value]), ['Received Balance', got]]
  return (
    <article className="paper" aria-label={`${d.title} ${d.no}`}>
      {draft && <p className="paper-draft">Draft, not an invoice yet</p>}
      <div className="form-page">
        <header className="px-3 pt-2 pb-3"><h2 className="inv-title">{note ? 'Debit Note' : 'Tax Invoice'}</h2><p className="inv-name">{d.company.name}</p>{[d.company.address, d.company.email, d.company.phone].filter(Boolean).map((v) => <p key={v} className="inv-soft">{v}</p>)}{d.company.gstin && <b>GSTIN NO.: {d.company.gstin}</b>}</header>
        <div className="inv-band"><div><b className="text-[16px]">{note ? 'NOTE' : 'INVOICE'} NO.: {d.no}</b>{refs && <p className="inv-soft">{refs}</p>}</div><div className="text-right font-semibold"><p>{note ? 'Note' : 'Invoice'} Date: {day(d.date)}</p>{d.due && <p>Due Date: {day(d.due)}</p>}</div></div>
        <div className="grid gap-4 px-3 py-3 sm:grid-cols-2">{who('BILL TO', d.bill_to)}{who('SHIP TO', d.ship_to)}</div>
        <div className="overflow-x-auto"><table className="inv-lines"><thead><tr><th>Description</th><th>Qty</th><th>Unit price</th><th>Total</th></tr></thead><tbody>
          {d.lines.map((l: any, i: number) => <tr key={l.id ?? i}><td className="min-w-[180px]">{l.name}<small>{[l.sku, l.hsn && `HSN ${l.hsn}`, `GST ${qty(l.tax)}%`, N(l.discount) > 0 && `less ${qty(l.discount)}%`].filter(Boolean).join(', ')}</small></td><td className="text-center">{qty(l.qty)} {l.unit}</td><td className="text-right">{money(l.rate)}</td><td className="text-right">{money(gross[i])}</td></tr>)}
          {Array.from({ length: Math.max(0, 8 - d.lines.length) }, (_, i) => <tr key={`blank${i}`} aria-hidden><td>&nbsp;</td><td /><td /><td /></tr>)}</tbody></table></div>
        <div className="inv-end">
          <div className="inv-left"><h3 className="inv-head">Terms &amp; Instructions</h3><div className="grid content-start gap-1">{d.notes.map((n: string) => <p key={n}>{n}</p>)}</div><p><b>Payment Mode: </b>{d.payment_mode || (d.bank ? 'Bank transfer' : '')}</p><div className="flex min-h-[110px] flex-col justify-between gap-4"><p className="whitespace-pre-line">{d.bank}</p><p className="text-center"><span className="inv-soft">For {d.company.name}</span><b className="mt-7 block">Seal &amp; Signature</b></p></div></div>
          <dl className="inv-sum">{sums.map(([a, b]) => <div key={a}><dt>{a}</dt><dd className="num">{money(b)}</dd></div>)}<div className="inv-due"><dt>Balance Due</dt><dd className="num">{money(d.owed ?? d.total)}</dd></div><div className="inv-all"><dt>GRAND TOTAL</dt><dd className="num">{money(d.total)}</dd></div></dl>
        </div>
      </div>
    </article>
  )
}

/** Messages as bubbles. Ours on the right, theirs on the left, notes for our own people with a dashed edge. */
function Bubbles({ items, ours }: { items: any[]; ours: (x: any) => boolean }) {
  const end = useRef<HTMLDivElement>(null)
  useEffect(() => { if (end.current) end.current.scrollTop = end.current.scrollHeight }, [items.length])
  return <div ref={end} className="flex max-h-80 flex-col gap-2 overflow-auto" aria-live="polite">{items.map((x) => { const m = ours(x); return <motion.div key={x.id} initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} className={cx('max-w-[85%] rounded-2xl px-4 py-2.5', m ? 'self-end' : 'self-start', m && !x.internal && 'text-(--on-deep)', x.internal && 'border-2 border-dashed')} style={x.internal ? { borderColor: 'var(--rule-strong)', background: 'var(--card)' } : { background: m ? 'var(--deep)' : 'var(--mute-bg)' }}><p className="break-words whitespace-pre-line">{x.body}</p><p className="mt-0.5 text-[12px] opacity-75">{x.internal ? 'Note, ' : ''}{x.by}, {ago(x.at)}{m && !x.internal && x.seen ? ', read' : ''}</p></motion.div> })}{!items.length && <p className="soft py-2">No messages yet.</p>}</div>
}
function Write({ label, send, children }: { label: string; send: (t: string) => Promise<any>; children?: ReactNode }) {
  const [t, set] = useState(''), [busy, setBusy] = useState(false), c = useQueryClient(), toast = useToast()
  const go = async () => { if (!t.trim() || busy) return; setBusy(true); try { const r = await send(t.trim()); set(''); toast(r.message); c.invalidateQueries() } catch (e) { toast(problem(e), 'bad') } finally { setBusy(false) } }
  return <div className="grid gap-2">{children}<div className="flex items-end gap-2"><textarea className="input min-h-[44px] flex-1" rows={2} maxLength={1000} placeholder={label} aria-label={label} value={t} onChange={(e) => set(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); go() } }} /><Btn tone="primary" disabled={busy || !t.trim()} onClick={go}><Send size={16} />Send</Btn></div></div>
}
/** On our side of the counter: write to the customer, or keep a note for our own people. */
export function InvoiceTalk({ id }: { id: number }) {
  const { data: d, error } = useQuery({ queryKey: ['doc', 'invoice', id, 'talk'], queryFn: () => api(`/invoices/${id}/messages`) }), [to, set] = useState('customer')
  if (error) return null
  return <Panel title="Conversation about this invoice"><div className="grid gap-3 px-[18px] pt-2 pb-[18px]">{!d ? <Loading rows={2} /> : <><Bubbles items={d.items} ours={(x) => !x.from_customer} />{d.write && <Write label={to === 'customer' ? 'Write to the customer' : 'Write a note for our own people'} send={(body) => api(`/invoices/${id}/messages`, { body, internal: to === 'note' })}><div className="flex flex-wrap items-center gap-3"><Segmented value={to} items={[['customer', 'To the customer'], ['note', 'Internal note']]} onChange={set} /><span className="soft text-[13px]">{to === 'note' ? 'The customer never sees this.' : d.portal ? 'The customer reads it in the dealer portal.' : 'This customer has no portal login yet.'}</span></div></Write>}</>}</div></Panel>
}
/** On the dealer's side. */
export const DealerTalk = ({ d, id }: { d: any; id: string }) => <Panel title={d.salesperson ? `Send ${d.salesperson} a message` : 'Send us a message'}><div className="grid gap-3 px-[18px] pt-2 pb-[18px]"><Bubbles items={d.messages} ours={(x) => x.from_customer} /><Write label="Write about this invoice" send={(body) => api(`/dealer/doc/invoice/${id}/messages`, { body })} /></div></Panel>

/** The printed page of a posted invoice, inside the document screen. */
export function InvoicePage({ id }: { id: number }) {
  const { data: d, error } = useQuery({ queryKey: ['doc', 'invoice', id, 'page'], queryFn: () => api(`/invoices/${id}/page`) })
  return error ? <Failed error={error} /> : d ? <InvoiceSheet d={d} /> : <Loading rows={9} />
}

interface L { key: number; product_id: number | null; description: string; qty: number | null; unit_price: number | null; discount_pct: number | null; tax_rate?: number }
const line = (x: Partial<L> = {}): L => ({ key: Math.random(), product_id: null, description: '', qty: 1, unit_price: null, discount_pct: 0, ...x })
/** A customer invoice written by hand: a draft first, posted when it is confirmed. */
export function InvoiceForm() {
  const { id = 'new' } = useParams(), fresh = id === 'new', [sp] = useSearchParams(), look = useLookups(), me = useMe(), nav = useNavigate(), client = useQueryClient(), toast = useToast()
  const old = useQuery({ queryKey: ['invoice-draft', id], queryFn: () => api(`/invoice-drafts/${id}`), enabled: !fresh })
  const [v, setV] = useState<any>(null), [lines, setLines] = useState<L[]>([line()]), [tab, setTab] = useState('lines'), [err, setErr] = useState(''), [show, setShow] = useState(false), [busy, setBusy] = useState(false)
  useEffect(() => {
    if (v || !look.warehouses || (!fresh && !old.data)) return
    const e = old.data?.edit
    setV(e ? { ...e } : { customer_id: Number(sp.get('customer_id')) || null, warehouse_id: look.warehouses[0]?.value ?? null, due_on: null, customer_ref: '', delivery_address: '', notes: '' })
    if (e?.lines?.length) setLines(e.lines.map((l: any) => line(l)))
  }, [look.warehouses, old.data, v, fresh, sp])
  const kid = v?.customer_id, k = useQuery({ queryKey: ['invoice-customer', kid], queryFn: () => api(`/invoice-customer/${kid}`), enabled: !!kid }).data
  const filled = lines.filter((l) => l.product_id), ask = useDebounced(JSON.stringify({ customer_id: kid ?? null, warehouse_id: v?.warehouse_id ?? null, lines: filled.filter((l) => Number(l.qty) > 0).map((l) => ({ product_id: l.product_id, qty: l.qty })) }), 300)
  const check = useQuery({ queryKey: ['price', ask], queryFn: () => api('/price-check', JSON.parse(ask)), enabled: JSON.parse(ask).lines.length > 0, placeholderData: (p: any) => p }).data
  if (old.error) return <Failed error={old.error} />
  if (!v) return <Loading rows={9} />
  const posted = !fresh && old.data?.status !== 'draft', locked = posted || me.looking, fact = (l: L) => check?.lines.find((x: any) => x.product_id === l.product_id)
  const price = (l: L) => Number(l.unit_price ?? fact(l)?.price ?? 0), rate = (l: L) => Number(fact(l)?.tax_rate ?? l.tax_rate ?? 0), amount = (l: L) => Math.round(Number(l.qty ?? 0) * price(l) * (100 - Number(l.discount_pct ?? 0))) / 100
  const sub = filled.reduce((a, l) => a + amount(l), 0), tax = filled.reduce((a, l) => a + Math.round(amount(l) * rate(l)) / 100, 0), due = v.due_on || (k ? plus(k.days) : null)
  const set = (key: number, p: Partial<L>) => setLines((x) => x.map((l) => (l.key === key ? { ...l, ...p } : l))), put = (p: any) => setV((o: any) => ({ ...o, ...p }))
  const save = async (confirm?: boolean) => {
    setErr('')
    if (!v.customer_id) return setErr('Choose the customer.')
    if (!filled.length) return setErr('Add at least one product.')
    if (filled.some((l) => !(Number(l.qty) > 0))) return setErr('Every line needs a quantity.')
    setBusy(true)
    try {
      const body = { ...v, lines: filled.map((l) => ({ product_id: l.product_id, description: l.description, qty: l.qty, unit_price: price(l), discount_pct: l.discount_pct ?? 0 })) }
      const r = await api(`/m/invoice_draft${fresh ? '' : `/${id}`}`, body, fresh ? 'POST' : 'PUT'), rid = r.id ?? id
      if (confirm) {
        try { const x = await api(`/m/invoice_draft/${rid}/do/post`, {}); toast(x.message); client.invalidateQueries(); return nav(x.open, { replace: true }) }
        catch (e) { if (fresh) nav(`/app/accounts/invoices/${rid}`, { replace: true }); toast(`Kept as a draft. ${problem(e)}`, 'bad'); setErr(problem(e)); return client.invalidateQueries() }
      }
      toast('Draft saved.'); client.invalidateQueries()
      if (fresh) nav(`/app/accounts/invoices/${rid}`, { replace: true })
    } catch (e) { setErr(problem(e)) } finally { setBusy(false) }
  }
  const box = (label: string, x: ReactNode, wide?: boolean) => <label className={cx('grid content-start gap-1', wide && 'sm:col-span-2')}><span className="label">{label}</span>{x}</label>
  const paper = { title: 'TAX INVOICE', no: old.data?.no ?? 'Draft', date: iso(), due, customer_no: k?.code, company: { name: me.company.name }, bill_to: { name: k?.name ?? 'Customer', address: k?.address, phone: k?.phone, gstin: k?.gstin }, ship_to: { name: k?.name ?? 'Customer', address: v.delivery_address || k?.delivery, phone: k?.phone }, salesperson: me.name, order_no: v.customer_ref, terms: k ? `${k.days} days` : '', lines: filled.map((l) => ({ id: l.key, sku: fact(l)?.sku, name: l.description || fact(l)?.name, hsn: fact(l)?.hsn, qty: l.qty, rate: price(l), discount: l.discount_pct, tax: rate(l), amount: amount(l) })), subtotal: sub, taxes: tax ? [{ label: 'GST', value: tax }] : [], total: sub + tax, paid: 0, credited: 0, notes: [due && `Please pay by ${day(due)}.`, 'The invoice number is given when the draft is confirmed.', v.notes].filter(Boolean) }
  return (
    <div className="mx-auto w-full max-w-[1320px] px-4 py-5 sm:px-7">
      <button className="soft mb-2 inline-flex items-center gap-1.5 font-medium hover:text-(--ink)" onClick={() => nav(-1)}><ArrowLeft size={16} />Back</button>
      <div className="mb-4 flex flex-wrap items-center gap-2.5">
        {!locked && <><Btn tone="primary" disabled={busy} onClick={() => save(true)}>Confirm</Btn><Btn disabled={busy} onClick={() => save()}>Save draft</Btn></>}
        <Btn disabled={!filled.length} onClick={() => setShow(true)}>Preview</Btn>
        {posted && old.data.invoice && <Btn tone="primary" go onClick={() => nav(`/app/doc/invoice/${old.data.invoice.id}`)}>Open {old.data.invoice.no}</Btn>}
        <ol className="stages ml-auto" aria-label="Progress"><li aria-current={!posted ? 'step' : undefined}>Draft</li><li aria-current={posted ? 'step' : undefined}>Posted</li></ol>
      </div>
      <Panel><div className="p-5 sm:p-7">
        <p className="soft font-semibold">Customer invoice</p><h1 className="mt-0.5 mb-5">{fresh ? 'Draft' : old.data.no}</h1>
        {err && <div className="mb-4"><Flag tone="bad">{err}</Flag></div>}
        <fieldset disabled={locked} className="grid gap-x-10 gap-y-4 lg:grid-cols-2">
          <div className="grid content-start gap-3">{box('Customer', <Picker kind="customer" value={v.customer_id} onChange={(x) => put({ customer_id: x })} />)}{k && <div className="grid gap-0.5 text-[14px]">{k.address && <span>{k.address}</span>}{k.gstin && <span className="soft">GSTIN {k.gstin}</span>}{k.email ? <span className="soft">{k.email}</span> : <span style={{ color: 'var(--bad)' }}>No e-mail address yet. Add it to the customer first.</span>}<span className="soft">Owes {money(k.credit.outstanding ?? 0)} now</span></div>}</div>
          <div className="grid content-start gap-4 sm:grid-cols-2">{box('Invoice date', <input className="input" value={day(iso())} disabled title="The day it is confirmed" />)}{box('Due date', <input type="date" className="input" value={due ?? ''} onChange={(e) => put({ due_on: e.target.value || null })} />)}{box("Customer's order number", <input className="input" maxLength={80} value={v.customer_ref ?? ''} onChange={(e) => put({ customer_ref: e.target.value })} />)}{box('Goods from', <select className="input" value={v.warehouse_id ?? ''} onChange={(e) => put({ warehouse_id: Number(e.target.value) })}>{(look.warehouses ?? []).map((w: any) => <option key={w.value} value={w.value}>{w.label}</option>)}</select>)}</div>
        </fieldset>
        <div className="mt-6"><Tabs value={tab} onChange={setTab} items={[{ key: 'lines', label: 'Invoice lines' }, { key: 'info', label: 'Other info' }]} /></div>
        {tab === 'info' ? <fieldset disabled={locked} className="grid gap-4 pt-4 sm:grid-cols-2">{box('Deliver to', <textarea className="input" rows={3} placeholder={k?.delivery ?? 'The address of the customer'} value={v.delivery_address ?? ''} onChange={(e) => put({ delivery_address: e.target.value })} />)}{box('Notes', <textarea className="input" rows={3} value={v.notes ?? ''} onChange={(e) => put({ notes: e.target.value })} />)}<p className="soft text-[13.5px] sm:col-span-2">Amounts are in Indian rupees. When you confirm, the goods are packed and wait at dispatch, and the sale is posted to the books.</p></fieldset>
          : <fieldset disabled={locked} className="pt-2">
            <ul>{lines.map((l) => { const f = fact(l), short = f && Number(l.qty) > Number(f.free); return (
              <li key={l.key} className="grid items-end gap-2.5 border-b py-3 rule sm:grid-cols-[minmax(170px,1.3fr)_minmax(140px,1fr)_84px_112px_84px_92px_118px_36px]">
                {box('Product', <Picker kind="product" small value={l.product_id} onChange={(x, label) => set(l.key, { product_id: x, unit_price: null, description: label ?? '' })} />)}
                {box('Label', <input className="input input-sm" value={l.description ?? ''} onChange={(e) => set(l.key, { description: e.target.value })} />)}
                {([['Quantity', l.qty, 'qty'], ['Price', l.unit_price ?? (f ? price(l) : null), 'unit_price'], ['Disc. %', l.discount_pct, 'discount_pct']] as [string, any, string][]).map(([a, x, n]) => <label key={n} className="grid gap-1"><span className="label">{a}</span><input className="input input-sm num" type="number" min={0} step="any" value={x ?? ''} onChange={(e) => set(l.key, { [n]: e.target.value === '' ? null : Number(e.target.value) })} onWheel={(e) => e.currentTarget.blur()} /></label>)}
                <span className="grid gap-1"><span className="label">Taxes</span><span className="flex h-9 items-center">{l.product_id ? <span className="tag tag-info before:hidden">{qty(rate(l))}% GST</span> : <span className="faint">-</span>}</span></span>
                <span className="grid gap-1 text-right"><span className="label">Tax excl.</span><b className="num flex h-9 items-center justify-end">{money(amount(l))}</b></span>
                <button type="button" className="icon-btn !size-9" aria-label="Remove this line" onClick={() => setLines((x) => (x.length > 1 ? x.filter((y) => y.key !== l.key) : [line()]))}><Trash2 size={16} /></button>
                {short && <p className="text-[13px] font-semibold sm:col-span-8" style={{ color: 'var(--bad)' }}>Only {qty(Math.max(0, Number(f.free)))} free in this warehouse.</p>}
              </li>) })}</ul>
            {!locked && <Btn className="mt-3" onClick={() => setLines((x) => [...x, line()])}><Plus size={16} />Add a line</Btn>}
          </fieldset>}
        <dl className="mt-5 ml-auto grid w-full max-w-[320px] gap-1.5">{[['Untaxed amount', sub], ['GST', tax]].map(([a, b]) => <div key={a} className="flex justify-between"><dt className="soft">{a}</dt><dd className="num">{money(b)}</dd></div>)}<div className="display flex justify-between border-t pt-2 text-[20px] rule"><dt>Total</dt><dd className="num">{money(sub + tax)}</dd></div></dl>
      </div></Panel>
      <Sheet open={show} onClose={() => setShow(false)} title="Preview" sub="This is how it will be printed." wide><InvoiceSheet d={paper} draft /></Sheet>
    </div>
  )
}

/** Choosing how to pay, over the invoice. Nothing is marked as paid here: Razorpay or our accounts team confirms it. */
export function PayWith({ open, onClose, d, online, transfer }: { open: boolean; onClose: () => void; d: any; online: (method: string) => Promise<void>; transfer: (v: any) => Promise<any> }) {
  const box = useRef<HTMLDialogElement>(null), on = d.gate?.on, [how, setHow] = useState(on ? 'upi' : 'bank'), [v, set] = useState({ reference: '', on_date: iso() }), [busy, setBusy] = useState(false), [err, setErr] = useState('')
  useEffect(() => { const b = box.current; if (open && b && !b.open) b.showModal(); if (!open && b?.open) b.close() }, [open])
  const go = async () => {
    setErr('')
    if (how === 'bank' && !v.reference.trim()) return setErr('Enter the reference number of your transfer.')
    setBusy(true)
    try { if (how === 'bank') await transfer({ ...v, method: 'bank', amount: d.owed, title: `Invoice ${d.no}` }); else { onClose(); await online(how) } if (how === 'bank') onClose() } catch (e: any) { setErr(e.message ?? problem(e)) } finally { setBusy(false) }
  }
  const row = (key: string, title: string, sub: ReactNode, off?: boolean) => <li className="border-b rule last:border-0"><label className={cx('flex items-start gap-3 px-5 py-3.5', off ? 'opacity-60' : 'cursor-pointer hover:bg-(--mute-bg)')}><input type="radio" name="pay" className="mt-1 size-4 accent-(--line)" checked={how === key} disabled={off} onChange={() => setHow(key)} /><span className="flex-1"><b>{title}</b><span className="soft block text-[13.5px]">{off ? 'Not set up yet. Please pay by bank transfer.' : sub}</span></span></label></li>
  return (
    <dialog ref={box} className="float pay m-auto w-[min(480px,calc(100vw-24px))] rounded-3xl p-0" style={{ boxShadow: 'var(--shadow-lg)', color: 'var(--ink)' }} aria-label="Pay with" onClose={onClose} onClick={(e) => e.target === box.current && onClose()}>
      <header className="flex items-baseline justify-between gap-4 border-b px-5 py-4 rule"><h2 className="!text-[21px]">Pay with</h2><span className="num font-semibold">{d.no}, {money(d.owed)}</span></header>
      <ul>{row('upi', 'UPI', 'Any UPI app, through Razorpay', !on)}{row('card', 'Credit and debit card', 'Visa, Mastercard, RuPay, American Express, through Razorpay', !on)}{row('bank', 'Bank transfer', 'NEFT, RTGS or IMPS from your bank')}</ul>
      {how === 'bank' && <div className="grid gap-3 px-5 pb-4">{d.bank ? <p className="rounded-xl p-3 whitespace-pre-line" style={{ background: 'var(--sunk)' }}>{d.bank}</p> : <p className="soft">Ask your salesperson for the bank account.</p>}<p className="text-[14px]">Pay {money(d.owed)} and write <b>{d.no}</b> with it. Then tell us the reference.</p><div className="grid grid-cols-2 gap-3"><label className="grid gap-1"><span className="label">Reference or UTR</span><input className="input" value={v.reference} onChange={(e) => set({ ...v, reference: e.target.value })} /></label><label className="grid gap-1"><span className="label">Paid on</span><input className="input" type="date" value={v.on_date} max={iso()} onChange={(e) => set({ ...v, on_date: e.target.value })} /></label></div></div>}
      {err && <div className="px-5 pb-3"><Flag tone="bad">{err}</Flag></div>}
      <footer className="flex flex-wrap items-center justify-end gap-2 border-t px-5 py-4 rule"><span className="soft mr-auto text-[13px]">{on && d.gate.test && how !== 'bank' ? 'Test mode: no money moves.' : 'Payments settle your oldest invoice first.'}</span><Btn onClick={onClose}>Cancel</Btn><Btn tone="primary" disabled={busy} onClick={go}><Lock size={15} />{how === 'bank' ? 'I have paid' : 'Pay'}</Btn></footer>
    </dialog>
  )
}
/** The amount and the days left, at the top of the dealer's invoice. */
export function DueCard({ d, children }: { d: any; children: ReactNode }) {
  const owed = Number(d.owed), left = d.due ? Math.round((Date.parse(d.due) - Date.parse(iso())) / 864e5) : 0
  return <Panel><div className="grid gap-3 px-[18px] py-[18px]"><div><p className="display num text-[32px] leading-tight">{money(owed > 0 ? owed : d.total)}</p><p className="soft" style={owed > 0 && left < 0 ? { color: 'var(--bad)' } : undefined}>{owed <= 0 ? <Tag v="paid" /> : left > 0 ? `Due in ${left} ${left === 1 ? 'day' : 'days'}` : left === 0 ? 'Due today' : `${-left} days overdue`}</p></div>{children}</div></Panel>
}
