import { useQuery, useQueryClient } from '@tanstack/react-query'
import { motion } from 'motion/react'
import { useNavigate, useParams } from 'react-router-dom'
import { api } from '@/lib/api'
import { day, money, shortDay, words } from '@/lib/format'
import { useMe, useSession } from '@/lib/session'
import { ChartCard, Ring, Trend } from '@/ui/charts'
import { Empty, Failed, Flag, Loading, Page, Panel, Tag, useToast } from '@/ui/kit'
import { Files } from '../Doc'
import { Kpis } from '../dashboards'
import { FormBtn } from '../lists'
import { DOCS, QuoteForm } from '../purchase/screens'

export function PortalHome() {
  const me = useMe(), nav = useNavigate(), { data: d, error, refetch } = useQuery({ queryKey: ['portal'], queryFn: () => api('/portal/dashboard') })
  if (!d) return error ? <Failed error={error} retry={refetch} /> : <Loading rows={9} />
  const p = d.performance ?? {}
  return (
    <Page title={d.supplier} sub={`Your work with ${me.company.name}.`}>
      {!d.approved && <div className="mb-4"><Flag tone="warn">The buyer has not approved your company yet. Orders start after that.</Flag></div>}
      {d.papers.map((x: any) => <div key={x.name} className="mb-4"><Flag tone={x.gone ? 'bad' : 'warn'}>{x.name} {x.gone ? 'ended' : 'ends'} on {day(x.expires_on)}. Upload the new one under Profile and documents.</Flag></div>)}
      <Kpis items={d.kpis} />
      <div className="mt-4 grid gap-4 lg:grid-cols-3">
        <ChartCard title="Orders by month" className="lg:col-span-2" data={d.trend} cols={[['value', 'Value', money]]} i={2}><Trend data={d.trend} /></ChartCard>
        {d.performance && <Panel title="How you are doing" i={3}><div className="flex items-center gap-5 px-[18px] pt-2 pb-5"><Ring pct={p.score ?? 0} size={104}><span className="display text-[28px]">{p.score == null ? '-' : Math.round(p.score)}</span></Ring><dl className="grid flex-1 gap-2">{[['On time', p.on_time], ['Quality', p.quality], ['Requests answered', p.response]].map(([a, b]) => <div key={a as string} className="flex justify-between"><dt className="soft">{a}</dt><dd className="num font-bold">{b == null ? 'No data' : `${Math.round(b as number)}%`}</dd></div>)}</dl></div></Panel>}
        <Panel title="Next deliveries" className="lg:col-span-3" i={4}>{d.next.length ? <ul className="grid gap-2 px-3 pb-4 md:grid-cols-2">{d.next.map((o: any, i: number) => <motion.li key={o.id} initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: i * 0.06 }}><button onClick={() => nav(`/supplier/doc/po/${o.id}`)} className="flex w-full items-center gap-4 rounded-2xl p-4 text-left transition-transform hover:-translate-y-0.5" style={{ background: 'var(--sunk)' }}><span className="grid size-14 place-items-center rounded-xl text-center leading-none font-extrabold text-(--on-deep)" style={{ background: 'var(--deep)' }}>{o.due ? shortDay(o.due) : '-'}</span><span className="flex-1"><b className="num block">{o.no}</b><span className="soft num">{money(o.total)}</span></span><Tag v={o.status} /></button></motion.li>)}</ul> : <Empty title="No delivery is open" icon="truck">Confirmed orders appear here until they are received.</Empty>}</Panel>
      </div>
    </Page>
  )
}
export function PortalProfile() {
  const { can } = useSession(), { data: d, error } = useQuery({ queryKey: ['profile'], queryFn: () => api('/portal/profile') })
  if (!d) return error ? <Failed error={error} /> : <Loading />
  const F = [['contact', 'Contact person'], ['phone', 'Phone'], ['email', 'E-mail'], ['address', 'Address'], ['gstin', 'GSTIN'], ['pan', 'PAN'], ['categories', 'What you supply'], ['bank_name', 'Bank'], ['bank_account', 'Account number'], ['bank_ifsc', 'IFSC']], wait = d.changes.find((x: any) => x.status === 'pending')
  const form = (names: string[], label: string, sub: string) => can('portal.profile') && <FormBtn label={label} sub={sub} submit="Send for approval" path="/portal/profile" fields={F.filter((f) => names.includes(f[0])).map(([name, l]) => ({ name, label: l, kind: name === 'address' ? 'textarea' : 'text' }))} initial={names.includes('bank_name') ? {} : d} pack={(v) => ({ changes: names.includes('bank_name') ? Object.fromEntries(Object.entries(v).filter(([, x]) => x)) : v })} />
  return (
    <Page title="Profile and documents" sub="Changes are used only after the buyer approves them.">
      {wait && <div className="mb-4"><Flag tone="warn">Waiting for approval: {wait.fields.map((x: string) => words(x).toLowerCase()).join(', ')}.</Flag></div>}
      <div className="grid items-start gap-4 lg:grid-cols-2">
        <Panel title="Company details" side={!wait && form(['contact', 'phone', 'email', 'address', 'gstin', 'pan', 'categories'], 'Change', 'The buyer checks this before it is used.')}><dl className="grid gap-3 px-[18px] pt-1 pb-5">{F.slice(0, 7).map(([k, l]) => <div key={k} className="flex justify-between gap-6"><dt className="soft">{l}</dt><dd className="text-right font-semibold">{d[k] ?? 'Not given'}</dd></div>)}<div className="flex justify-between"><dt className="soft">Credit days</dt><dd className="font-semibold">{d.payment_days}</dd></div></dl></Panel>
        <Panel title="Bank details" i={1} side={!wait && form(['bank_name', 'bank_account', 'bank_ifsc'], 'Change', 'Payments keep going to your current account until this is approved. Someone may call you to confirm it.')}><dl className="grid gap-3 px-[18px] pt-1 pb-5">{F.slice(7).map(([k, l]) => <div key={k} className="flex justify-between gap-6"><dt className="soft">{l}</dt><dd className="num font-semibold">{d[k] ?? 'Not given'}</dd></div>)}</dl></Panel>
        <Panel title="Documents" i={2}><Files entity="supplier" id={d.id} files={d.documents} kinds={DOCS} /></Panel>
        {d.changes.length > 0 && <Panel title="Earlier requests" i={3}><ul className="grid gap-3 px-[18px] pt-1 pb-5">{d.changes.map((x: any) => <li key={x.id} className="flex items-center gap-3"><span className="flex-1"><b className="font-semibold">{x.fields.map((y: string) => words(y)).join(', ')}</b><span className="faint block text-[13px]">{day(x.created_at)}{x.reason && `, ${x.reason}`}</span></span><Tag v={x.status} /></li>)}</ul></Panel>}
      </div>
    </Page>
  )
}
export function PortalQuote() {
  const { id } = useParams(), nav = useNavigate(), client = useQueryClient(), toast = useToast(), { data: d, error } = useQuery({ queryKey: ['doc', 'rfq', id], queryFn: () => api(`/portal/docs/rfq/${id}`) })
  if (!d) return error ? <Failed error={error} /> : <Loading />
  return <Page title="Your quotation" sub={<span className="num">{d.no}. Other suppliers cannot see it.</span>}><QuoteForm lines={d.lines} quote={d.quote} back={() => nav(-1)} submit={async (v) => { await api(`/portal/rfqs/${id}/quote`, v); toast('Quotation sent.'); client.invalidateQueries(); nav(`/supplier/doc/rfq/${id}`) }} /></Page>
}
