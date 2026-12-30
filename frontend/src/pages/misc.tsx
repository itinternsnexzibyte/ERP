import { useQuery, useQueryClient } from '@tanstack/react-query'
import { AnimatePresence, motion } from 'motion/react'
import { ArrowLeft, Download, Printer } from 'lucide-react'
import { useMemo, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { api, download, qs } from '@/lib/api'
import { ago, iso, money, moment, plus, qty, right, words } from '@/lib/format'
import { reportFits, useDesk } from '@/lib/own'
import { useLookups, useMe } from '@/lib/session'
import { Bars, ChartCard, Trend } from '@/ui/charts'
import { FormSheet, Picker } from '@/ui/form'
import { Btn, Empty, Failed, Loading, Page, Panel, Rise, Segmented, Tabs, useToast } from '@/ui/kit'
import { Rows } from '@/ui/table'
import { Icon } from '@/ui/icons'
import { PasswordForm } from './Auth'
import { FormBtn } from './lists'

// ------------------------------------------------------------------ approval centre
const ICON: Record<string, string> = { quotation: 'file-text', order: 'shopping-cart', requisition: 'clipboard-list', rfq: 'scale', po: 'shopping-cart', transfer: 'arrow-left-right', adjustment: 'scale', purchase_return: 'undo-2', incentive: 'star', sales_return: 'undo-2', credit_change: 'scale', credit_release: 'shield', po_cancel: 'x', field_receipt: 'hand-coins', price_change: 'tags', leave: 'calendar', supplier_bank: 'landmark', supplier_profile: 'building', invoice_mismatch: 'receipt-text', quality_rejection: 'triangle-alert', grn: 'package-check', count: 'clipboard-check', attendance: 'calendar-check', dealer_payment: 'banknote' }
const LINE: Record<string, string> = { quotation: 'sales', order: 'sales', incentive: 'sales', transfer: 'inventory', adjustment: 'inventory', sales_return: 'inventory', credit_release: 'sales', credit_change: 'accounts', field_receipt: 'accounts', attendance: 'hr', leave: 'hr', count: 'inventory', grn: 'inventory', quality_rejection: 'inventory', dealer_payment: 'accounts', supplier_bank: 'accounts' }
export function Approvals() {
  const [sp, set] = useSearchParams(), view = sp.get('view') ?? 'mine', nav = useNavigate(), client = useQueryClient(), toast = useToast(), [no, setNo] = useState<any>(null), { data: d, error, refetch } = useQuery({ queryKey: ['approvals', view], queryFn: () => api(`/approvals?view=${view}&size=100`) })
  const others = useQuery({ queryKey: ['approvals-desk'], queryFn: () => api('/approvals/desk'), enabled: view === 'mine' }).data?.items ?? []
  const decide = async (a: any, approve: boolean, reason?: string) => { await api(`/approvals/${a.id}/decide`, { approve, reason }); toast(approve ? `${a.doc_no} approved.` : `${a.doc_no} rejected.`); client.invalidateQueries() }
  return (
    <Page title="Approvals" sub="Requests that your role decides. Your own requests go to someone else.">
      <div className="mb-4"><Tabs value={view} onChange={(v) => set({ view: v }, { replace: true })} items={[{ key: 'mine', label: 'For you' }, { key: 'sent', label: 'Sent by you' }, { key: 'decided', label: 'Decided by you' }]} /></div>
      {error ? <Failed error={error} retry={refetch} /> : !d ? <Loading /> : !d.items.length ? <div className="card"><Empty title={view === 'mine' ? 'You are up to date' : 'Nothing here yet'} icon="badge-check">{view === 'mine' ? 'New requests appear here and in your notifications.' : ''}</Empty></div> : (
        <ul className="grid gap-3"><AnimatePresence initial={false} mode="popLayout">{d.items.map((a: any, i: number) => (
          <motion.li layout key={a.id} data-line={LINE[a.doc_type] ?? 'purchase'} initial={{ opacity: 0, y: 14 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, x: 220, transition: { duration: 0.3 } }} transition={{ delay: Math.min(i, 8) * 0.04 }} className="card flex flex-wrap items-center gap-4 p-4">
            <span className="grid size-12 place-items-center rounded-2xl text-(--on-line)" style={{ background: 'var(--glass)' }}><Icon name={ICON[a.doc_type]} size={22} /></span>
            <button className="min-w-[190px] flex-1 text-left hover:underline" onClick={() => nav(`/app/doc/${a.doc_type}/${a.doc_id}`)}><b className="block text-[16px]">{a.title}</b><span className="soft num text-[13.5px]">{words(a.doc_type)} {a.doc_no}{(a.by ?? a.requested_by) && `, asked by ${a.by ?? a.requested_by}`}, {ago(a.created_at ?? a.at)}</span>{a.reason && <span className="block text-[13.5px]">{a.reason}</span>}</button>
            {a.amount > 0 && <span className="display num text-[21px]">{a.doc_type === 'quotation' && a.amount <= 100 ? `${qty(a.amount)}% off` : money(a.amount)}</span>}
            {view === 'mine' ? <span className="flex gap-2"><Btn onClick={() => nav(`/app/doc/${a.doc_type}/${a.doc_id}`)}>Review</Btn><Btn tone="danger" icon="x" onClick={() => setNo(a)}>Reject</Btn><Btn tone="primary" icon="check" onClick={() => decide(a, true)}>Approve</Btn></span> : <span className={`tag tag-${a.status === 'approved' ? 'good' : a.status === 'rejected' ? 'bad' : 'warn'}`}>{words(a.status)}</span>}
          </motion.li>))}</AnimatePresence></ul>
      )}
      {view === 'mine' && others.length > 0 && <div className="mt-6"><Panel title="Other decisions waiting"><p className="soft px-[18px] pb-2">These are decided on the record itself.</p><ul>{others.map((x: any) => (
        <li key={`${x.kind}${x.id}`} data-line={LINE[x.kind] ?? 'purchase'} className="flex flex-wrap items-center gap-3 border-t px-[18px] py-3 rule"><Icon name={ICON[x.kind]} size={18} /><span className="min-w-[180px] flex-1"><b className="block font-semibold">{x.label}: {x.title}</b><span className="soft num text-[13.5px]">{[x.no, x.by, ago(x.at)].filter(Boolean).join(', ')}</span></span>{x.amount > 0 && <span className="num font-semibold">{money(x.amount)}</span>}<Btn size="sm" onClick={() => nav(x.link)}>Review</Btn></li>))}</ul></Panel></div>}
      <FormSheet open={!!no} onClose={() => setNo(null)} title={`Reject ${no?.doc_no ?? ''}`} sub="The person who asked will see your reason." danger label="Reject" fields={[{ name: 'reason', label: 'Reason', kind: 'textarea', required: true }]} submit={(v) => decide(no, false, v.reason)} />
    </Page>
  )
}

// ------------------------------------------------------------------ reports
const AREA: Record<string, [string, string]> = { sales: ['Sales', 'trending-up'], inventory: ['Inventory', 'boxes'], purchase: ['Purchase', 'shopping-cart'], accounts: ['Accounts', 'landmark'], hr: ['People and pay', 'users'], make: ['Production and service', 'factory'], marketing: ['Marketing', 'megaphone'], perf: ['Performance', 'star'], bank: ['Banking', 'landmark'], audit: ['Audit', 'search-check'] }
export function Reports() {
  const [sp, set] = useSearchParams(), key = sp.get('key'), l = useLookups(), [q, setQ] = useState(''), { data: all } = useQuery({ queryKey: ['static', 'reports'], queryFn: () => api('/reports') })
  const { desk } = useDesk(), fits = reportFits(desk), mine = all?.items.filter(fits) ?? []
  const r = all?.items.find((x: any) => x.key === key), args = Object.fromEntries([...sp].filter(([k]) => k !== 'key' && k !== 'x'))
  const { data: d, error, isFetching } = useQuery({ queryKey: ['report', key, args], queryFn: () => api(`/reports/${key}${qs(args)}`), enabled: !!key, placeholderData: (p: any) => (p?.key === key ? p : undefined) })
  const books = useQuery({ queryKey: ['books-accounts'], queryFn: () => api('/books/accounts'), enabled: !!r?.filters.includes('account') }).data
  const put = (k: string, v: any) => set((p) => { v ? p.set(k, String(v)) : p.delete(k); return p }, { replace: true })
  const chart = useMemo(() => (d?.chart && d.items.length > 1 ? d.items.map((x: any) => ({ label: String(x[d.chart.x] ?? 'Not set'), value: Number(x[d.chart.y] ?? 0) })) : null), [d])
  if (!all) return <Loading />
  if (!key) return (
    <Page title="Reports" sub={`${mine.length} reports on live records. Each one opens on screen, and as PDF, Excel or CSV.`} actions={<input type="search" className="input !w-64" placeholder="Find a report" aria-label="Find a report" value={q} onChange={(e) => setQ(e.target.value)} />}>
      <div className="grid gap-4 lg:grid-cols-2">{Object.entries(AREA).map(([a, [name, icon]], i) => { const list = mine.filter((x: any) => x.area === a && (x.title + x.help).toLowerCase().includes(q.toLowerCase())); return list.length > 0 && <Rise key={a} i={i} className="card overflow-hidden"><div data-line={a}><header className="flex items-center gap-3 px-5 py-4 text-(--on-deep)" style={{ background: 'var(--deep)' }}><Icon name={icon} size={22} /><h2 className="flex-1 !text-[19px]">{name}</h2><span className="num opacity-70">{list.length}</span></header><ul className="grid gap-x-4 p-2 sm:grid-cols-2">{list.map((x: any) => <li key={x.key}><button onClick={() => set({ key: x.key })} title={x.help} className="group flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left font-medium hover:bg-(--mute-bg)"><span className="h-4 w-1 rounded transition-all group-hover:h-6" style={{ background: 'var(--line)' }} />{x.title}</button></li>)}</ul></div></Rise> })}</div>
    </Page>
  )
  const opts: Record<string, any[]> = { owner_id: l.sellers, buyer_id: l.buyers, warehouse_id: l.warehouses, campaign_id: l.campaigns, source_id: l.sources, user_id: l.staff }, out = (f: string) => download(`/reports/${key}${qs({ ...args, export: f })}`), yc = d?.columns.find((c: any) => c.key === d.chart?.y), fmt = (v: any) => (yc?.kind === 'money' ? money(v, false) : yc?.kind === 'pct' ? `${qty(v)}%` : qty(v)), time = d?.columns.find((c: any) => c.key === d?.chart?.x)?.kind === 'date' || d?.chart?.x === 'period'
  return (
    <Page title={<><button className="soft no-print mb-2 flex items-center gap-1.5 text-[14.5px] font-medium tracking-normal" onClick={() => set({})}><ArrowLeft size={16} />Reports</button>{r?.title ?? 'Report'}</>} sub={r?.help} actions={<><Btn onClick={() => print()}><Printer size={16} />Print</Btn>{[['pdf', 'PDF'], ['xlsx', 'Excel'], ['csv', 'CSV']].map(([k, n]) => <Btn key={k} onClick={() => out(k)}><Download size={16} />{n}</Btn>)}</>}>
      {r && (r.dates || r.filters.length > 0) && <div className="card no-print mb-4 flex flex-wrap items-end gap-3 p-4">
        {r.dates && <>{['from', 'to'].map((k) => <label key={k} className="grid gap-1"><span className="label">{k === 'from' ? 'From' : 'To'}</span><input type="date" className="input input-sm" value={sp.get(k) ?? d?.[k] ?? ''} onChange={(e) => put(k, e.target.value)} /></label>)}<Segmented value="" items={[['7', '7 days'], ['30', '30 days'], ['90', '90 days']]} onChange={(n) => set((p) => { p.set('from', plus(1 - Number(n))); p.set('to', iso()); return p }, { replace: true })} /></>}
        {r.filters.map((f: string) => <div key={f} className="grid w-52 gap-1"><span className="label">{{ owner_id: 'Salesperson', buyer_id: 'Buyer', warehouse_id: 'Warehouse', customer_id: 'Customer', supplier_id: 'Supplier', product_id: 'Product', account: 'Account', campaign_id: 'Campaign', source_id: 'Channel', user_id: 'Person' }[f] ?? words(f)}</span>{f === 'account' ? <select className="input input-sm" value={sp.get(f) ?? ''} onChange={(e) => put(f, e.target.value)}><option value="">All</option>{(books?.items ?? []).map((o: any) => <option key={o.value}>{o.value}</option>)}</select> : f in opts ? <select className="input input-sm" value={sp.get(f) ?? ''} onChange={(e) => put(f, e.target.value)}><option value="">All</option>{(opts[f] ?? []).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}</select> : <Picker small kind={f.replace('_id', '')} value={Number(sp.get(f)) || null} onChange={(v) => put(f, v)} placeholder="All" />}</div>)}
      </div>}
      {error ? <Failed error={error} /> : !d ? <Loading /> : <div className="grid gap-4" style={{ opacity: isFetching ? 0.65 : 1, transition: 'opacity .2s' }}>
        {chart && <ChartCard title={yc?.label ?? 'Chart'} data={time ? [...chart].sort((a: any, b: any) => a.label.localeCompare(b.label)) : [...chart].sort((a: any, b: any) => b.value - a.value).slice(0, 10)} cols={[['value', yc?.label ?? 'Value', fmt]]}>{time ? <Trend data={[...chart].sort((a: any, b: any) => a.label.localeCompare(b.label))} fmt={(v) => (yc?.kind === 'money' ? fmt(v).replace('.00', '') : fmt(v))} /> : <Bars data={[...chart].sort((a: any, b: any) => b.value - a.value).slice(0, 10)} fmt={fmt} />}</ChartCard>}
        <Panel title={`${qty(d.total)} ${d.total === 1 ? 'row' : 'rows'}`} side={d.from && <span className="soft text-[13.5px]">{d.from} to {d.to}</span>}><Rows max={620} columns={d.columns} rows={d.items.map((x: any, i: number) => ({ id: i, ...x }))} empty="No records match these filters." />{Object.keys(d.totals ?? {}).length > 0 && d.items.length > 0 && <footer className="flex flex-wrap gap-x-6 gap-y-1 border-t px-5 py-3.5 rule">{d.columns.filter((c: any) => right(c.kind) && d.totals[c.key] !== undefined).map((c: any) => <span key={c.key} className="soft">{c.label} <b className="num" style={{ color: 'var(--ink)' }}>{c.kind === 'money' ? money(d.totals[c.key]) : qty(d.totals[c.key])}</b></span>)}</footer>}</Panel>
      </div>}
    </Page>
  )
}

export function Notifications() {
  const { data: d } = useQuery({ queryKey: ['notifications'], queryFn: () => api('/notifications') }), nav = useNavigate(), client = useQueryClient(), read = async (ids: number[] | null) => { await api('/notifications/read', { ids }); client.invalidateQueries() }
  if (!d) return <Loading />
  return <Page title="Notifications" actions={<Btn icon="check" onClick={() => read(null)}>Mark all as read</Btn>}><div className="card overflow-hidden">{d.items.length ? <ul>{d.items.map((n: any, i: number) => <motion.li key={n.id} initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: Math.min(i, 12) * 0.025 }} className="border-b rule last:border-0"><button className="flex w-full items-start gap-4 px-5 py-4 text-left transition-colors hover:bg-(--mute-bg)" onClick={() => { if (!n.read_at) read([n.id]); if (n.link) nav(n.link) }}><span className="mt-1.5 size-2.5 shrink-0 rounded-full" style={{ background: n.read_at ? 'var(--rule-strong)' : 'var(--line)' }} /><span className="flex-1"><b className={n.read_at ? 'font-medium' : ''}>{n.title}</b><span className="soft block">{n.body}</span></span><span className="faint text-[13px]">{moment(n.at)}</span></button></motion.li>)}</ul> : <Empty title="No notifications" icon="bell" />}</div></Page>
}

export function Account() {
  const me = useMe(), l = useLookups()
  return <Page title="Your account" sub={`${me.name}, ${me.role}`}><div className="grid items-start gap-4 lg:grid-cols-2"><Panel title="Change password"><div className="px-[18px] pt-2 pb-5"><PasswordForm onDone={() => {}} /></div></Panel>{!me.supplier_id && !me.customer_id && <Panel title="Stand-in for approvals" i={1}><div className="grid gap-4 px-[18px] pt-1 pb-5"><p className="soft">While you are away, someone else can decide the approvals that come to your role. They still cannot approve their own requests.</p><div><FormBtn size={null} label="Choose a stand-in" icon="users" path="/delegations" fields={[{ name: 'to_user_id', label: 'Person', kind: 'select', options: l.staff?.filter((s: any) => s.value !== me.id), required: true }, { name: 'starts_on', label: 'From', kind: 'date', value: iso(), required: true, half: true }, { name: 'ends_on', label: 'To', kind: 'date', value: plus(7), required: true, half: true }, { name: 'reason', label: 'Reason' }]} /></div></div></Panel>}</div></Page>
}
