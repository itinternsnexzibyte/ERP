import { useQuery, useQueryClient } from '@tanstack/react-query'
import { AnimatePresence, motion } from 'motion/react'
import { ArrowLeft, Check, Download, FileUp, Paperclip, Printer, Send, Trash2 } from 'lucide-react'
import { useMemo, useRef, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { api, ApiError, download } from '@/lib/api'
import { ago, bytes, day, moment, money, words } from '@/lib/format'
import { tidy, useDesk } from '@/lib/own'
import { useMe } from '@/lib/session'
import { FormSheet } from '@/ui/form'
import { Avatar, Btn, cx, Failed, Flag, Loading, Panel, problem, Rise, Tag, useToast } from '@/ui/kit'
import { Sign } from '@/ui/sign'
import { Cell, Rows } from '@/ui/table'
import { Icon } from '@/ui/icons'
import { InvoicePage, InvoiceTalk } from './invoice'
import { RegisterForm } from './Register'

/** Progress of a document, drawn as a line with stops. */
export function Steps({ steps, status }: { steps: string[]; status: string }) {
  const at = steps.indexOf(status), off = at < 0
  return (
    <ol className="flex overflow-x-auto pt-1 pb-1 no-bar" aria-label="Progress">
      {steps.map((s, i) => { const done = !off && i <= at, now = i === at
        return (
          <li key={s} className="relative flex min-w-[96px] flex-1 flex-col items-center gap-2 text-center" aria-current={now ? 'step' : undefined}>
            {i > 0 && <span className="absolute top-[12px] right-1/2 h-1 w-full" style={{ background: 'var(--rule)' }}><motion.span className="block h-full origin-left" style={{ background: 'var(--line)' }} initial={{ scaleX: 0 }} animate={{ scaleX: done ? 1 : 0 }} transition={{ duration: 0.35, delay: i * 0.12 }} /></span>}
            <motion.span className="relative z-[1] grid size-7 place-items-center rounded-full border-4 text-(--on-line)" initial={{ scale: 0.4 }} animate={{ scale: now ? 1.12 : 1 }} transition={{ type: 'spring', stiffness: 380, damping: 18, delay: i * 0.12 }} style={{ background: done ? 'var(--line)' : 'var(--card)', borderColor: done ? 'var(--line)' : 'var(--rule-strong)', animation: now ? 'pulse-ring 2.2s infinite' : undefined }}>{done && <Check size={13} strokeWidth={4} />}</motion.span>
            <span className={cx('px-1 text-[13px] leading-tight', now ? 'font-bold' : 'soft')}>{words(s)}</span>
          </li>
        ) })}
      {off && <li className="flex items-center pl-4"><Tag v={status} /></li>}
    </ol>
  )
}

export function Files({ entity, id, files, kinds }: { entity: string; id: number; files: any[]; kinds?: { value: string; label: string }[] }) {
  const { looking } = useMe(), box = useRef<HTMLInputElement>(null), c = useQueryClient(), toast = useToast(), [over, setOver] = useState(false), [kind, setKind] = useState(kinds?.[0]?.value ?? ''), [until, setUntil] = useState(''), [busy, setBusy] = useState(false)
  const up = async (list: FileList | null) => {
    if (!list?.length) return
    setBusy(true)
    try { for (const f of list) { const b = new FormData(); b.append('entity', entity); b.append('id', String(id)); b.append('file', f); if (kind) b.append('kind', kind); if (until) b.append('expires_on', until); await api('/files', b) } toast('File added.'); c.invalidateQueries() } catch (e) { toast(problem(e), 'bad') } finally { setBusy(false); if (box.current) box.current.value = '' }
  }
  return (
    <div className="px-[18px] pb-[18px]">
      {kinds && !looking && <div className="mb-2 grid grid-cols-2 gap-2"><select className="input input-sm" aria-label="Kind of document" value={kind} onChange={(e) => setKind(e.target.value)}>{kinds.map((k) => <option key={k.value} value={k.value}>{k.label}</option>)}</select><input type="date" className="input input-sm" aria-label="Valid until" title="Valid until" value={until} onChange={(e) => setUntil(e.target.value)} /></div>}
      {!looking && <button onClick={() => box.current?.click()} disabled={busy} onDragOver={(e) => { e.preventDefault(); setOver(true) }} onDragLeave={() => setOver(false)} onDrop={(e) => { e.preventDefault(); setOver(false); up(e.dataTransfer.files) }} className="soft flex w-full items-center justify-center gap-2 rounded-xl border-2 border-dashed py-3.5 font-medium transition-colors hover:text-(--ink)" style={{ borderColor: over ? 'var(--line)' : 'var(--rule-strong)' }}><FileUp size={17} />{busy ? 'Uploading' : 'Add a file'}</button>}
      <input ref={box} type="file" multiple hidden onChange={(e) => up(e.target.files)} />
      <ul className="mt-2">{files.map((f) => <li key={f.id} className="flex items-center gap-2.5 py-2"><Paperclip size={15} className="faint" /><button className="linkish flex-1 truncate text-left" onClick={() => download(`/files/${f.id}`)} title={f.filename}>{f.filename}</button><span className="faint text-[12.5px]">{f.expires_on ? `until ${day(f.expires_on)}` : bytes(f.size)}</span>{!looking && <button className="icon-btn !size-7" aria-label={`Remove ${f.filename}`} onClick={async () => { if (confirm(`Remove ${f.filename}?`)) try { await api(`/files/${f.id}`, undefined, 'DELETE'); c.invalidateQueries() } catch (e) { toast(problem(e), 'bad') } }}><Trash2 size={14} /></button>}</li>)}{looking && !files.length && <li className="soft">No files.</li>}</ul>
    </div>
  )
}

function Chat({ d, kind, id, portal }: { d: any; kind: string; id: number; portal?: boolean }) {
  const { looking } = useMe(), [to, setTo] = useState<number | ''>(d.suppliers[0]?.id ?? ''), [t, set] = useState(''), c = useQueryClient(), toast = useToast(), many = d.suppliers.length > 1
  const list = d.messages.filter((x: any) => portal || !many || x.supplier_id === to), can = portal ? d.open !== false : !looking && d.suppliers.length > 0
  const send = async () => { if (!t.trim()) return; try { await api(d.post, { doc_type: kind, doc_id: id, body: t.trim(), ...(portal ? {} : { supplier_id: to }) }); set(''); c.invalidateQueries() } catch (e) { toast(problem(e), 'bad') } }
  return (
    <Panel title={portal ? 'Messages with the buyer' : 'Messages with the supplier'} side={many && <select className="input input-sm !w-44" aria-label="Supplier" value={to} onChange={(e) => setTo(Number(e.target.value))}>{d.suppliers.map((s: any) => <option key={s.id} value={s.id}>{s.name}</option>)}</select>}>
      <div className="grid gap-2 px-[18px] pt-2 pb-[18px]">
        <div className="flex max-h-72 flex-col gap-2 overflow-auto">{list.map((x: any) => { const mine = !!portal === x.from_supplier; return <motion.div key={x.id} layout initial={{ opacity: 0, scale: 0.9, y: 12 }} animate={{ opacity: 1, scale: 1, y: 0 }} className={cx('max-w-[85%] rounded-2xl px-4 py-2.5', mine ? 'self-end text-(--on-deep)' : 'self-start')} style={{ background: mine ? 'var(--deep)' : 'var(--mute-bg)' }}><p>{x.body}</p><p className="mt-0.5 text-[12px] opacity-70">{x.by ?? x.supplier}, {ago(x.created_at)}</p></motion.div> })}{!list.length && <p className="soft py-2">No messages yet.</p>}</div>
        {can && <div className="flex gap-2"><input className="input" placeholder="Write a message" aria-label="Message" value={t} onChange={(e) => set(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && send()} /><Btn tone="primary" onClick={send} aria-label="Send"><Send size={16} /></Btn></div>}
      </div>
    </Panel>
  )
}

export function Actions({ actions, reload }: { actions: any[]; reload: () => void }) {
  const [at, set] = useState<any>(null), [edit, setEdit] = useState(''), [secret, setSecret] = useState(''), nav = useNavigate(), c = useQueryClient(), toast = useToast()
  const run = async (a: any, v: any = {}) => { const r = await api(a.path, { ...(a.body ?? {}), ...v }); await c.invalidateQueries(); reload(); if (r?.secret) setSecret(r.secret); if (r?.open_url) window.open(r.open_url, '_blank', 'noopener'); if (r?.open) nav(r.open); return { message: r?.message ?? `${a.label}: done.` } }
  return (
    <>
      {[...actions].sort((a, b) => (a.tone === 'primary' ? 1 : 0) - (b.tone === 'primary' ? 1 : 0)).map((a) => <Btn key={a.key} tone={a.tone} icon={a.icon} onClick={() => (a.path.startsWith('goto:') ? nav(a.path.slice(5)) : a.path.startsWith('edit:workflow/') ? nav(`/app/system/workflow/${a.path.slice(14)}`) : a.path.startsWith('edit:') ? setEdit(a.path.slice(5)) : set(a))}>{a.label}</Btn>)}
      {edit && <RegisterForm kind={edit.split('/')[0]} id={Number(edit.split('/')[1])} close={() => setEdit('')} />}
      <FormSheet open={!!secret} onClose={() => setSecret('')} title="Copy this key now" sub="It is shown once. Anyone who has it can send leads to this company, so keep it private." fields={[]} submit={async () => {}} label="I have copied it">{() => <p className="rounded-2xl p-5 font-mono text-[15px] break-all select-all" style={{ background: 'var(--sunk)' }}>{secret}</p>}</FormSheet>
      <FormSheet key={at?.key ?? 'none'} open={!!at} onClose={() => set(null)} title={at?.label ?? ''} sub={at?.confirm ?? (at && !at.fields?.length ? 'This is recorded with your name and the time.' : undefined)} fields={at?.fields ?? []} label={at?.label} danger={at?.tone === 'danger'} submit={async (v) => { try { return await run(at, v) } catch (e) { if (e instanceof ApiError && e.data?.can_override) toast('Reload the page to release the credit block with a reason.', 'info'); throw e } }} />
    </>
  )
}

export default function Doc({ portal }: { portal?: boolean }) {
  const { type = '', id = '' } = useParams(), me = useMe(), nav = useNavigate()
  const { own } = useDesk(), { data: got, error, refetch } = useQuery({ queryKey: ['doc', type, id], queryFn: () => api(`${portal ? '/portal' : ''}/docs/${type}/${id}`) })
  const d = useMemo(() => got && (portal ? got : tidy(got, own)), [got, own, portal])
  if (error && !d) return <Failed error={error} retry={refetch} />
  if (!d) return <Loading rows={9} />
  const related = (d.related ?? []).filter((r: any) => r && (portal || own(`/app/doc/${r.type}/${r.id}`)))
  const open = (r: any) => nav(`${portal ? '/supplier' : '/app'}/doc/${r.type}/${r.id}`), long = d.facts.filter((f: any) => f.kind === 'long' && f.value), short = d.facts.filter((f: any) => f.kind !== 'long' && f.value !== null && f.value !== undefined && f.value !== '')
  return (
    <div className="mx-auto w-full max-w-[1480px] px-4 py-5 sm:px-7 sm:py-6">
      <button className="soft no-print mb-2 inline-flex items-center gap-1.5 font-medium hover:text-(--ink)" onClick={() => (history.length > 1 ? nav(-1) : nav(me.home))}><ArrowLeft size={16} />Back</button>
      <header className="mb-4 flex flex-wrap items-center gap-x-5 gap-y-3">
        <div className="min-w-[240px] flex-1"><div className="flex flex-wrap items-center gap-3"><h1>{d.title}</h1><motion.span key={d.status} initial={{ scale: 0.6, opacity: 0 }} animate={{ scale: 1, opacity: 1 }} transition={{ type: 'spring', stiffness: 420, damping: 20 }}><Tag v={d.status} /></motion.span></div><p className="soft num mt-0.5 font-medium">{d.no}</p></div>
        <div className="no-print flex flex-wrap items-center gap-2">
          {d.pdf && <><Btn onClick={() => download(d.pdf)} title="Download as PDF" aria-label="Download as PDF"><Download size={16} /></Btn><Btn onClick={() => print()} title="Print" aria-label="Print"><Printer size={16} /></Btn></>}
          {!portal && (type === 'estimate' || type === 'quotation') && ['draft', 'approved', 'sent', 'accepted'].includes(d.status) && <Sign entity={type} id={Number(id)} who={d.title} />}
          <Actions actions={d.actions.filter(Boolean)} reload={refetch} />
        </div>
      </header>
      <div className="grid gap-3 pb-4"><AnimatePresence>{(d.flags ?? []).filter(Boolean).map((f: any) => <Flag key={f.text} tone={f.tone}>{f.text}</Flag>)}</AnimatePresence>
        {d.steps?.length > 0 && <Rise className="card px-2 py-4"><Steps steps={d.steps} status={d.status} /></Rise>}</div>
      <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_370px]">
        <div className="grid gap-4">
          <Rise i={1} className="card p-5"><dl className="grid grid-cols-2 gap-x-6 gap-y-4 md:grid-cols-3 lg:grid-cols-4">{short.map((f: any) => <div key={f.label}><dt className="label">{f.label}</dt><dd className="mt-0.5 font-semibold break-words">{f.link ? <Link className="linkish" to={f.link}>{f.value}</Link> : <Cell v={f.value} kind={f.kind} />}</dd></div>)}</dl>{long.map((f: any) => <div key={f.label} className="mt-4 border-t pt-3 rule"><p className="label">{f.label}</p><p className="mt-0.5 whitespace-pre-line">{f.value}</p></div>)}</Rise>
          {type === 'invoice' && !portal && <InvoicePage id={Number(id)} />}
          {d.columns?.length > 0 && type !== 'invoice' && <Rise i={2} className="card overflow-hidden"><Rows columns={d.columns} rows={d.lines} empty="No lines." />
            {d.totals?.length > 0 && <dl className="ml-auto grid w-full max-w-[330px] gap-1.5 border-t px-5 py-4 rule">{d.totals.map((t: any, i: number) => { const last = i === d.totals.length - 1; return <div key={t.label} className={cx('flex justify-between', last && 'display text-[19px]')}><dt className={last ? '' : 'soft'}>{t.label}</dt><dd className="num">{money(t.value)}</dd></div> })}</dl>}</Rise>}
          {(d.panels ?? []).filter(Boolean).map((p: any, i: number) => <Panel key={p.title} title={p.title} i={3 + i}><Rows columns={p.columns} rows={p.rows} /></Panel>)}
          {type === 'invoice' && !portal && <InvoiceTalk id={Number(id)} />}
          {d.chat && <Chat d={d.chat} kind={type} id={Number(id)} portal={portal} />}
        </div>
        <aside className="grid gap-4">
          {related.length > 0 && <Panel title="Connected records" i={2}><ul className="px-2 pb-2.5">{related.map((r: any) => <li key={r.type + r.id}><button onClick={() => open(r)} className="group flex w-full items-center gap-3 rounded-xl px-2.5 py-2 text-left transition-colors hover:bg-(--mute-bg)"><span className="h-8 w-1 rounded-full transition-all group-hover:w-1.5" style={{ background: 'var(--line)' }} /><span className="flex-1"><span className="faint block text-[12.5px]">{r.label}</span><b className="num text-[14px]">{r.no}</b></span><Tag v={r.status} /></button></li>)}</ul></Panel>}
          {d.approvals?.length > 0 && <Panel title="Approvals" i={3}><ul className="grid gap-3 px-[18px] pt-1 pb-4">{d.approvals.map((a: any, i: number) => <li key={i} className="flex items-start gap-3"><span className="mt-0.5" style={{ color: a.status === 'rejected' ? 'var(--bad)' : a.status === 'approved' ? 'var(--good)' : 'var(--warn)' }}><Icon name={a.status === 'approved' ? 'badge-check' : a.status === 'rejected' ? 'x' : 'hourglass'} /></span><span className="flex-1"><b className="font-semibold">{a.role ?? `Level ${a.level}`}</b><span className="soft block text-[13.5px]">{a.status === 'pending' ? 'Waiting' : `${words(a.status)}${a.name || a.by ? ` by ${a.name ?? a.by}` : ''}, ${moment(a.decided_at)}`}</span>{a.reason && <span className="block text-[13.5px]">{a.reason}</span>}</span></li>)}</ul></Panel>}
          {d.files && <Panel title={type === 'visit' ? 'Photos and files' : 'Files'} i={4} className="no-print"><Files entity={type} id={Number(id)} files={d.files} /></Panel>}
          {d.history?.length > 0 && <Panel title="History" i={5}><ol className="max-h-[430px] overflow-auto px-[18px] pt-1 pb-4">{d.history.map((h: any, i: number) => <li key={i} className="relative flex gap-3 pb-4 last:pb-0">{i < d.history.length - 1 && <span className="absolute top-7 bottom-0 left-[13px] w-0.5" style={{ background: 'var(--rule)' }} />}<Avatar name={h.name ?? 'System'} size={28} /><span className="flex-1"><b className="font-semibold">{words(h.to_status)}</b>{h.note && <span className="block text-[13.5px]">{h.note}</span>}<span className="faint block text-[12.5px]">{h.name ?? 'System'}, {moment(h.at)}</span></span></li>)}</ol></Panel>}
        </aside>
      </div>
    </div>
  )
}
