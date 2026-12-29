import { useQuery, useQueryClient } from '@tanstack/react-query'
import { motion } from 'motion/react'
import { Check, X } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { api } from '@/lib/api'
import { day, iso, money } from '@/lib/format'
import { Field, pack, Picker, type FieldDef } from '@/ui/form'
import { Btn, Empty, Failed, Flag, Loading, Page, Panel, problem, Rise, useToast } from '@/ui/kit'
import { Rows } from '@/ui/table'

/** Money received, matched against open invoices, oldest first. */
export function Receive() {
  const [sp, setSp] = useSearchParams(), customer = Number(sp.get('customer')) || null, nav = useNavigate(), client = useQueryClient(), toast = useToast(), [v, setV] = useState<any>({ received_on: iso(), method: 'bank', reference: null, amount: null, discount: 0 }), [split, setSplit] = useState<Record<number, number>>({}), [err, setErr] = useState('')
  const { data } = useQuery({ queryKey: ['open', customer], queryFn: () => api(`/outstanding?customer_id=${customer}&size=200&sort=invoice_on`), enabled: !!customer }), rows: any[] = data?.items ?? []
  const books = useQuery({ queryKey: ['books-accounts'], queryFn: () => api('/books/accounts') }).data
  const pot = Number(v.amount ?? 0) + Number(v.discount ?? 0), used = Object.values(split).reduce((a, b) => a + (b || 0), 0)
  const share = (amount = pot) => { let left = amount; const s: Record<number, number> = {}; for (const r of rows) { const t = Math.min(left, r.balance); if (t > 0) s[r.id] = Math.round(t * 100) / 100; left -= t } setSplit(s) }
  useEffect(() => { share() }, [pot, data]) // eslint-disable-line
  const fields: FieldDef[] = [{ name: 'amount', label: 'Amount received', kind: 'number', required: true }, { name: 'received_on', label: 'Date', kind: 'date', required: true, half: true }, { name: 'method', label: 'How', kind: 'select', required: true, half: true, options: [['bank', 'Bank transfer'], ['upi', 'UPI'], ['cheque', 'Cheque'], ['cash', 'Cash'], ['card', 'Card']].map(([value, label]) => ({ value, label })) }, { name: 'reference', label: 'Reference number', half: true }, { name: 'account', label: 'Into which account', kind: 'select', half: true, options: (books?.items ?? []).filter((x: any) => ['cash', 'bank'].includes(x.group)) }, { name: 'discount', label: 'Early payment discount', kind: 'number', hint: 'Allowed only within the days set in the company rules.' }]
  const save = async () => { setErr(''); try { await api('/receipts', { customer_id: customer, ...pack(fields, v), discount: v.discount ?? 0, keep_rest: !!v.keep_rest, allocations: Object.entries(split).filter(([, a]) => a > 0).map(([invoice_id, amount]) => ({ invoice_id: Number(invoice_id), amount })) }); toast('Receipt recorded.'); client.invalidateQueries(); nav('/app/accounts/receipts') } catch (e) { setErr(problem(e)) } }
  return (
    <Page title="Record a receipt" sub="Money that has already reached the bank or the cash box.">
      {err && <div className="mb-4"><Flag tone="bad">{err}</Flag></div>}
      <div className="grid items-start gap-4 lg:grid-cols-[390px_minmax(0,1fr)]">
        <Panel><div className="grid grid-cols-2 gap-4 p-5"><div className="col-span-2"><p className="label mb-1.5">Customer</p><Picker kind="customer" value={customer} onChange={(x) => setSp(x ? { customer: String(x) } : {})} /></div>{fields.map((f) => <Field key={f.name} f={f} value={v[f.name]} onChange={(x) => setV((o: any) => ({ ...o, [f.name]: x }))} />)}{pot > used + 0.004 && <Field f={{ name: 'keep_rest', label: `Keep the rest as an advance (${money(pot - used)})`, kind: 'bool' }} value={v.keep_rest} onChange={(x) => setV((o: any) => ({ ...o, keep_rest: x }))} />}<Btn tone="primary" size="lg" className="col-span-2" icon="banknote" disabled={!customer || !(v.amount > 0)} onClick={save}>Record {v.amount > 0 ? money(v.amount) : 'receipt'}</Btn></div></Panel>
        <Panel title="Settles these invoices" i={1} side={rows.length > 0 && <Btn size="sm" onClick={() => share()}>Oldest first</Btn>}>{!customer ? <Empty title="Choose a customer" icon="building">Their unpaid invoices appear here.</Empty> : !rows.length ? <Empty title="Nothing is unpaid" icon="badge-check">The amount will be kept as an advance.</Empty> : <><table className="grid-table stack"><thead><tr><th>Invoice</th><th>Date</th><th className="r">Balance</th><th className="r">Settle</th></tr></thead><tbody>{rows.map((r) => <tr key={r.id}><td data-l="Invoice" className="num font-bold">{r.no}</td><td data-l="Date">{day(r.invoice_on)}<span className="faint ml-2">{r.age} days</span></td><td className="r" data-l="Balance">{money(r.balance)}</td><td className="r" data-l="Settle"><input type="number" min={0} max={r.balance} step="any" className="input input-sm num !w-32 text-right" aria-label={`Settle ${r.no}`} value={split[r.id] ?? ''} onChange={(e) => setSplit({ ...split, [r.id]: Number(e.target.value) })} /></td></tr>)}</tbody></table><p className="num flex justify-end gap-6 border-t px-5 py-3.5 rule"><span className="soft">Settled <b style={{ color: 'var(--ink)' }}>{money(used)}</b></span><span className="soft">Kept as advance <b style={{ color: pot - used < 0 ? 'var(--bad)' : 'var(--ink)' }}>{money(pot - used)}</b></span></p></>}</Panel>
      </div>
    </Page>
  )
}

export function Books() {
  const { data: d, error, refetch } = useQuery({ queryKey: ['books'], queryFn: () => api('/accounts/summary') }), nav = useNavigate()
  if (!d) return error ? <Failed error={error} retry={refetch} /> : <Loading />
  const dr = d.trial.reduce((a: number, x: any) => a + x.debit, 0), cr = d.trial.reduce((a: number, x: any) => a + x.credit, 0)
  return (
    <Page title="Trial balance and checks" sub="These compare the records of the four systems with the accounts, live.">
      <div className="mb-4 grid gap-4 md:grid-cols-2 xl:grid-cols-4">{d.checks.map((x: any, i: number) => <Rise key={x.label} i={i} className="card p-5"><motion.span initial={{ scale: 0, rotate: -90 }} animate={{ scale: 1, rotate: 0 }} transition={{ type: 'spring', delay: 0.15 + i * 0.1 }} className="grid size-10 place-items-center rounded-full" style={{ background: x.ok ? 'var(--good-bg)' : 'var(--bad-bg)', color: x.ok ? 'var(--good)' : 'var(--bad)' }}>{x.ok ? <Check size={20} strokeWidth={3} /> : <X size={20} strokeWidth={3} />}</motion.span><h3 className="mt-3">{x.label}</h3><p className="soft num mt-1">{x.ok ? `Both show ${money(x.a)}` : `${money(x.a)} against ${money(x.b)}`}</p></Rise>)}</div>
      <Panel title="Trial balance"><Rows rows={[...d.trial.map((x: any) => ({ ...x, id: x.account })), { id: 'sum', account: 'Total', debit: dr, credit: cr }]} columns={[{ key: 'account', label: 'Account', kind: 'text' }, { key: 'debit', label: 'Debit', kind: 'money' }, { key: 'credit', label: 'Credit', kind: 'money' }]} onRow={(r) => r.id !== 'sum' && nav(`/app/${location.pathname.startsWith('/app/audit') ? 'audit' : 'accounts'}/journals?account=${encodeURIComponent(r.account)}`)} /></Panel>
    </Page>
  )
}
