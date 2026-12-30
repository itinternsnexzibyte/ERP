import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Download, Upload } from 'lucide-react'
import { useState } from 'react'
import { useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { api, download } from '@/lib/api'
import { words } from '@/lib/format'
import { useSession } from '@/lib/session'
import { FormSheet, type FieldDef } from '@/ui/form'
import { Btn, Empty, Failed, Loading, Page, problem, Sheet, Tag, useToast } from '@/ui/kit'
import { DataTable } from '@/ui/table'
import { FormBtn, Post } from './lists'

/** Adds or changes a record of any register. The server describes the fields. */
export function RegisterForm({ kind, id, close, initial }: { kind: string; id?: number; close: () => void; initial?: any }) {
  const { data: d, error } = useQuery({ queryKey: ['form', kind, id], queryFn: () => api(`/m/${kind}/form${id ? `?id=${id}` : ''}`), gcTime: 0, staleTime: 0 }), c = useQueryClient(), nav = useNavigate()
  if (!d) return <Sheet open onClose={close} title={id ? 'Edit' : 'New record'}>{error ? <Failed error={error} /> : <Loading rows={6} />}</Sheet>
  return <FormSheet open onClose={close} title={id ? `Edit ${d.title.toLowerCase()}` : `New ${d.title.toLowerCase()}`} sub={d.help || undefined} fields={d.fields as FieldDef[]} initial={initial} submit={async (v) => { const r = await api(id ? `/m/${kind}/${id}` : `/m/${kind}`, v, id ? 'PUT' : 'POST'); c.invalidateQueries(); if (r.open) nav(r.open); return r }} />
}

/** Reads an Excel or CSV file, shows what would happen to every row, and saves only when asked. */
export function ImportSheet({ path, template, title, fields = [], close }: { path: string; template?: string; title: string; fields?: FieldDef[]; close: () => void }) {
  const [file, setFile] = useState<File | null>(null), [seen, setSeen] = useState<any>(null), [v, setV] = useState<any>({}), [busy, setBusy] = useState(false), [err, setErr] = useState(''), c = useQueryClient(), toast = useToast(), nav = useNavigate()
  const send = async (save: boolean) => {
    if (!file) return setErr('Choose a file first.')
    setBusy(true); setErr('')
    try {
      const b = new FormData(); b.append('file', file); if (save) b.append('save', 'true'); for (const [k, x] of Object.entries(v)) if (x) b.append(k, String(x))
      const r = await api(path, b)
      if (save) { toast(r.message); c.invalidateQueries(); close(); if (r.open) nav(r.open) } else setSeen(r)
    } catch (e) { setErr(problem(e)); setSeen(null) } finally { setBusy(false) }
  }
  return (
    <Sheet open wide onClose={close} title={title} sub="Every row is checked first. Nothing is saved until you say so." footer={<><Btn tone="ghost" onClick={close}>Cancel</Btn>{seen && <Btn onClick={() => send(false)}>Check again</Btn>}<Btn tone="primary" busy={busy} disabled={!!seen && !seen.new} onClick={() => send(!!seen)}>{seen ? `Save ${seen.new} record${seen.new === 1 ? '' : 's'}` : 'Check the file'}</Btn></>}>
      <div className="grid gap-4 pt-2">
        {err && <p role="alert" className="rounded-xl px-4 py-3 font-medium" style={{ background: 'var(--bad-bg)', color: 'var(--bad)' }}>{err}</p>}
        <label className="grid gap-1.5"><span className="label">Excel or CSV file</span><input type="file" accept=".xlsx,.csv" className="input" onChange={(e) => { setFile(e.target.files?.[0] ?? null); setSeen(null) }} /></label>
        {fields.map((f) => <label key={f.name} className="grid gap-1.5"><span className="label">{f.label}</span>{f.options ? <select className="input" value={v[f.name] ?? ''} onChange={(e) => { setV({ ...v, [f.name]: e.target.value }); setSeen(null) }}><option value="">Choose</option>{f.options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}</select> : <input className="input" value={v[f.name] ?? ''} onChange={(e) => setV({ ...v, [f.name]: e.target.value })} />}</label>)}
        {template && <button type="button" className="linkish inline-flex items-center gap-2 justify-self-start" onClick={() => download(template)}><Download size={16} />Download the empty form</button>}
        {seen && <div><p className="mb-2 font-semibold">{seen.new} new, {seen.already} already here, {seen.problems} with a problem</p><p className="soft mb-3 text-[13.5px]">Columns found: {seen.columns.join(', ')}</p><div className="max-h-[420px] overflow-auto rounded-xl border rule"><table className="grid-table stack"><thead><tr><th>Row</th><th>What it says</th><th>Result</th></tr></thead><tbody>{seen.rows.map((r: any) => <tr key={r.id}><td data-l="Row" className="num">{r.row}</td><td data-l="What it says" className="soft">{r.about}</td><td data-l="Result"><Tag v={r.state} />{r.note && <span className="soft block pt-1 text-[13px]">{r.note}</span>}</td></tr>)}</tbody></table></div></div>}
      </div>
    </Sheet>
  )
}

const LOADED = ['bank_txn', 'price_change', 'employee', 'itc', 'market_order', 'sku_map', 'expense', 'holiday', 'dnc', 'consent', 'spend', 'asset', 'unit_rule', 'tree', 'alias', 'opening', 'candidate', 'rate_contract', 'warranty', 'cheque', 'budget', 'commitment', 'account', 'cost_centre', 'territory', 'vehicle', 'market_settlement', 'settlement', 'call', 'dealer_target', 'warranty_rule', 'loan', 'compliance']

export default function Register() {
  const { kind = '' } = useParams(), [sp, set] = useSearchParams(), { can } = useSession(), nav = useNavigate(), [load, setLoad] = useState(false)
  const { data: d, error, refetch } = useQuery({ queryKey: ['register', kind], queryFn: () => api(`/m/${kind}?size=1`) })
  const banks = useQuery({ queryKey: ['pick', 'rec.bank_account', ''], queryFn: () => api('/pick/rec.bank_account'), enabled: load && kind === 'bank_txn' }).data
  const m = d?.module
  if (!m) return error ? <Failed error={error} retry={refetch} /> : <Loading rows={9} />
  const extra: FieldDef[] = kind === 'bank_txn' ? [{ name: 'bank', label: 'Bank account', options: banks?.items ?? [] }] : kind === 'price_change' ? [{ name: 'title', label: 'Name of this price list' }] : []
  return (
    <Page title={m.many} sub={m.help || undefined} actions={<>
      {kind === 'interest' && can('accounts.edit') && <Post path="/books/interest" icon="calculator">Work out interest</Post>}
      {kind === 'message' && can('marketing.edit') && <FormBtn size={null} label="Statements to all" title="Send statements" sub="Prepares one message for every customer who owes money and has agreed to messages." path="/messages/statements" submit="Prepare" fields={[{ name: 'template', label: 'Template', pick: 'rec.template', required: true }]} />}
      {m.can_add && LOADED.includes(kind) && <Btn onClick={() => setLoad(true)}><Upload size={16} />Import</Btn>}
      {m.can_add && <Btn tone="primary" onClick={() => kind === 'workflow' ? nav('/app/system/workflow/new') : set((p) => { p.set('new', '1'); return p })}>New {m.one.toLowerCase()}</Btn>}
    </>}>
      <DataTable key={kind} api={`/m/${kind}`} dates open={(r) => `/app/doc/${kind}/${r.id}`} filters={[{ key: 'status', label: 'Status', options: m.statuses.map((s: string) => ({ value: s, label: words(s) })) }, ...m.filters, { key: 'overdue', label: 'Past the date', kind: 'flag' }, { key: 'mine', label: 'Mine', kind: 'flag' }]}
        empty={<Empty title={`No ${m.many.toLowerCase()} yet`} icon={m.icon}>{m.help || (m.can_add ? `Add the first one with the button above.` : 'These appear by themselves.')}</Empty>} />
      {sp.get('new') && m.can_add && <RegisterForm kind={kind} close={() => set((p) => { p.delete('new'); return p }, { replace: true })} />}
      {load && <ImportSheet path={`/m/${kind}/import`} template={kind === 'bank_txn' ? undefined : `/m/${kind}/template`} title={`Import ${m.many.toLowerCase()}`} fields={extra} close={() => setLoad(false)} />}
    </Page>
  )
}
