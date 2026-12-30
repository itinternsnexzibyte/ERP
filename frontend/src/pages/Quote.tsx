import { useQuery } from '@tanstack/react-query'
import { CheckCircle2, Download } from 'lucide-react'
import { useState } from 'react'
import { useParams } from 'react-router-dom'
import { api } from '@/lib/api'
import { day, moment, money, qty } from '@/lib/format'
import { Btn, Flag, Loading, problem } from '@/ui/kit'
import { CoPowered } from '@/ui/logo'

const CLOSED: Record<string, string> = {
  expired: 'This quotation has expired. Ask us for a new one.',
  replaced: 'A newer version of this quotation was made. Please use that one.',
  closed: 'This quotation is closed. Please contact us if you still need it.',
}

/** What the customer sees from the e-mail. It needs no sign-in: the long key in the address opens this one quotation only. */
export default function Quote() {
  const { key } = useParams(), [busy, setBusy] = useState(false), [err, setErr] = useState('')
  const { data: d, error, refetch } = useQuery({ queryKey: ['quote', key], queryFn: () => api(`/quote/${key}`), retry: false })
  const confirm = async () => { setBusy(true); setErr(''); try { await api(`/quote/${key}/confirm`, {}) } catch (e) { setErr(problem(e)) } finally { await refetch(); setBusy(false) } }
  return (
    <div data-theme="light" className="plain min-h-dvh px-4 py-8 sm:py-12" style={{ background: 'var(--sunk)', color: 'var(--ink)' }}>
      <main className="mx-auto w-full max-w-[720px]">
        {!d ? error ? <div className="rounded-3xl p-7" style={{ background: 'var(--card)' }}><h1 className="!text-[26px]">Quotation</h1><p className="mt-3">{problem(error)}</p></div> : <Loading rows={6} /> : <>
          <article className="rounded-3xl p-5 sm:p-9" style={{ background: 'var(--card)' }}>
            <p className="font-semibold">{d.company}</p>
            <h1 className="mt-1 !text-[clamp(26px,6vw,36px)]">Quotation {d.no}</h1>
            <p className="soft mt-1.5">For {d.customer}, {day(d.on)}. Valid until {day(d.valid_until)}.</p>
            <ul className="mt-6 border-t rule">{d.items.map((i: any, n: number) => <li key={n} className="flex items-start justify-between gap-4 border-b py-3.5 rule"><span className="min-w-0"><b className="block font-semibold break-words">{i.name}</b><span className="soft num text-[14.5px]">{qty(i.qty)} at {money(i.unit_price)}{Number(i.discount_pct) > 0 && `, ${Number(i.discount_pct)}% discount`}</span></span><span className="num font-semibold">{money(i.amount)}</span></li>)}</ul>
            <dl className="num mt-4 ml-auto grid max-w-[300px] gap-1.5"><div className="flex justify-between"><dt className="soft">Goods</dt><dd>{money(d.subtotal)}</dd></div><div className="flex justify-between"><dt className="soft">GST</dt><dd>{money(d.tax)}</dd></div><div className="display mt-1 flex justify-between border-t pt-3 text-[24px] rule"><dt>Total</dt><dd>{money(d.total)}</dd></div></dl>
            {(d.payment_terms || d.delivery_terms) && <dl className="mt-6 grid gap-3 sm:grid-cols-2">{[['Payment', d.payment_terms], ['Delivery', d.delivery_terms]].filter((x) => x[1]).map(([a, b]) => <div key={a}><dt className="soft text-[14px]">{a}</dt><dd className="mt-0.5">{b}</dd></div>)}</dl>}
            <div className="mt-8" aria-live="polite">
              {d.state === 'confirmed' ? <p className="flex items-start gap-3 rounded-2xl p-4 text-[17px]" style={{ background: 'var(--good-bg)', color: 'var(--good)' }}><CheckCircle2 size={24} className="mt-0.5 shrink-0" /><span><b className="block">Confirmed. Thank you.</b>{d.confirmed_at && <span>We received it on {moment(d.confirmed_at)} and will contact you about delivery.</span>}</span></p>
                : d.state !== 'open' && <Flag tone="warn">{CLOSED[d.state] ?? CLOSED.closed}</Flag>}
              {err && d.state === 'open' && <div className="mb-3"><Flag tone="bad">{err}</Flag></div>}
              <div className="mt-4 flex flex-wrap gap-3">{d.state === 'open' && <Btn tone="primary" size="lg" busy={busy} onClick={confirm}>Confirm this quotation</Btn>}<a className="btn btn-lg" href={`/api/quote/${key}/pdf`}><Download size={17} />Download PDF</a></div>
              {d.state === 'open' && <p className="soft mt-3 text-[14.5px]">Want a change? Reply to our e-mail{d.phone ? ` or call ${d.phone}` : ''} before you confirm.</p>}
            </div>
          </article>
        </>}
        <CoPowered className="soft mt-7 justify-center" />
      </main>
    </div>
  )
}
