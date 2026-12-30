import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/react-query'
import { Building2, Camera, ChevronRight, Download, House, LocateFixed, MapPin } from 'lucide-react'
import { useContext, useMemo, useRef, useState, type ReactNode } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { api, download, qs } from '@/lib/api'
import { DOORS } from '@/lib/doors'
import { day as asDay, iso, moment, money, qty, text } from '@/lib/format'
import { tidy, useDesk, useRegisters, type Reg } from '@/lib/own'
import { useMe, useSession } from '@/lib/session'
import { Bars, ChartCard, Trend } from '@/ui/charts'
import { Icon } from '@/ui/icons'
import { FormSheet } from '@/ui/form'
import { Btn, cx, Empty, Failed, Flag, Loading, Only, Page, Panel, problem, Segmented, useToast } from '@/ui/kit'
import { Cell, Rows } from '@/ui/table'
import { AiCards } from './Assistant'
import { Kpis, Targets } from './dashboards'
import { ImportSheet } from './Register'
import { AboutMe } from './people'


const Wrap = ({ children }: { children: ReactNode }) => <div className="mx-auto w-full max-w-[1480px] px-4 pb-6 sm:px-7">{children}</div>
const Tile = ({ to, icon, title, text, open }: { to: string; icon: string; title: string; text?: string; open?: number }) => (
  <Link to={to} className="card group flex items-start gap-3 p-4 transition-shadow hover:shadow-md"><span className="grid size-10 shrink-0 place-items-center rounded-xl" style={{ background: 'var(--deep)', color: 'var(--tone)' }}><Icon name={icon} size={19} /></span><span className="min-w-0 flex-1"><b className="flex items-center gap-2 font-semibold">{title}{!!open && <span className="num rounded-full px-2 text-[12px]" style={{ background: 'var(--line)', color: 'var(--on-line)' }} title="Still open">{open}</span>}</b>{text && <span className="soft mt-0.5 line-clamp-2 text-[13.5px]">{text}</span>}</span><ChevronRight size={16} className="faint mt-1" /></Link>
)
const Grid = ({ children }: { children: ReactNode }) => <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">{children}</div>

/** Under every dashboard: the modules that belong to it. */
export function Modules({ area, ai = true }: { area: string; ai?: boolean }) {
  const list = useRegisters().filter((r) => r.area === area && r.full), only = useContext(Only)
  if (only) return null
  return <Wrap>{ai && <AiCards area={area} />}{list.length > 0 && <><h2 className="mt-7 mb-3">Modules</h2><Grid>{list.map((r) => <Tile key={r.key} to={`/app/m/${r.key}`} icon={r.icon} title={r.many} text={r.help} open={r.open} />)}</Grid></>}</Wrap>
}

/** The owner's way into the other fourteen dashboards. */
export function AllBoards() {
  const only = useContext(Only), { can } = useSession(), mine = DOORS.filter((x) => x.key !== 'owner' && x.key !== 'dealer' && can(x.need))
  if (only) return null
  return <Wrap><AiCards area="owner" />{mine.length > 1 && <><h2 className="mt-7 mb-3">Dashboards</h2><Grid>{mine.map((x) => <div key={x.key} data-line={x.line} className="contents"><Tile to={x.home} icon={x.icon} title={x.name} text={x.text} /></div>)}</Grid></>}</Wrap>
}

const AREAS: [string, string][] = [['sales', 'Sales'], ['purchase', 'Purchase'], ['inventory', 'Inventory'], ['accounts', 'Accounts'], ['bank', 'Banking'], ['hr', 'People and pay'], ['make', 'Production'], ['service', 'Service'], ['marketing', 'Marketing'], ['audit', 'Audit'], ['owner', 'Company'], ['admin', 'System']]
export function AllModules() {
  const list = useRegisters(), [q, set] = useState(''), hit = (r: Reg) => (r.many + r.help).toLowerCase().includes(q.toLowerCase())
  return (
    <Page title="All modules" sub="Every register you may open, by department." actions={<input type="search" className="input !w-64" placeholder="Find a module" aria-label="Find a module" value={q} onChange={(e) => set(e.target.value)} />}>
      {!list.length ? <Loading /> : AREAS.map(([a, n]) => { const rows = list.filter((r) => r.area === a && hit(r)); return rows.length > 0 && <section key={a} data-line={a} className="mb-7"><h2 className="mb-3">{n}</h2><Grid>{rows.map((r) => <Tile key={r.key} to={`/app/m/${r.key}`} icon={r.icon} title={r.many} text={r.help} open={r.open} />)}</Grid></section> })}
    </Page>
  )
}

const PERIODS: [string, string][] = [['month', 'This month'], ['quarter', 'Quarter'], ['year', 'Year']]
const unitOf = (u: string) => (v: any) => (u === 'money' ? money(v, false) : u === 'pct' ? `${qty(v)}%` : qty(v))
const EXTRA: Record<string, (ctx: { can: (...p: string[]) => boolean; owner: boolean; open: (k: string) => void }) => ReactNode> = {
  hr: () => <Link className="btn" to="/app/mine">Mark my attendance</Link>,
  marketing: ({ can, open }) => can('marketing.edit', 'lead.edit') && <Btn onClick={() => open('leads')}>Import leads</Btn>,
  audit: ({ open }) => <><span className="tag" title="The server refuses every change from an auditor.">Read-only</span><Btn onClick={() => open('pack')}><Download size={16} />Make an audit pack</Btn></>,
  system: ({ owner }) => <><Link className="btn" to="/app/system/sessions">Signed-in devices</Link>{owner && <Btn onClick={() => download('/system/export')}><Download size={16} />Download all data</Btn>}</>,
}

/** HR, performance, banking, manufacturing, service, marketing, audit and system: the server says what is on them. */
export function Board({ of, area = of }: { of: string; area?: string }) {
  const [sp, set] = useSearchParams(), period = sp.get('period') ?? 'month', extra = Object.fromEntries([...sp].filter(([k]) => k !== 'period' && k !== 'panel')), me = useMe(), { can } = useSession(), nav = useNavigate(), [sheet, open] = useState('')
  const only = useContext(Only), { own } = useDesk(), { data: raw, error, refetch } = useQuery({ queryKey: ['board', of, period, extra, me.company.id], queryFn: () => api(`/boards/${of}${qs({ period, ...extra })}`), placeholderData: keepPreviousData, refetchInterval: 120_000 })
  const d = useMemo(() => raw && tidy(raw, own), [raw, own])
  if (!d) return error ? <Failed error={error} retry={refetch} /> : <Loading rows={10} />
  const more = (p: any) => p.link && <Link to={p.link} className="linkish text-[13.5px]">See all</Link>
  return (
    <>
      <Page title={d.title} actions={<>{EXTRA[of]?.({ can, owner: me.role_key === 'owner', open })}{d.periods && <Segmented value={period} items={PERIODS} onChange={(p) => set((s) => { s.set('period', p); s.delete('from'); s.delete('to'); return s }, { replace: true })} />}</>}>
        {(d.filters?.length > 0) && <Narrow d={d} sp={sp} set={set} />}
        <Kpis items={d.kpis} />
        <div className="mt-4 grid grid-flow-dense items-stretch gap-4 lg:grid-cols-2">
          {d.panels.map((p: any) => {
            const has = p.rows.some((r: any) => Number(r.value)), f = unitOf(p.unit)
            if (p.kind === 'table') return <Panel key={p.title} title={p.title} side={more(p)} className={p.wide || p.columns.length > 5 ? 'lg:col-span-2' : ''}><Rows columns={p.columns} rows={p.rows.map((r: any, i: number) => ({ id: i, ...r }))} onRow={p.rows.some((r: any) => r.link) ? (r) => r.link && nav(r.link) : undefined} max={420} empty="No records yet." /></Panel>
            if (!has) return <Panel key={p.title} title={p.title} side={more(p)}><p className="soft px-[18px] pt-1 pb-5">No records yet.</p></Panel>
            const rows = p.rows.map((r: any) => ({ label: String(r.label), value: Number(r.value ?? 0) }))
            return <ChartCard key={p.title} title={p.title} side={more(p)} data={rows} cols={[['value', 'Value', f]]}>{p.kind === 'trend' ? <Trend data={rows} fmt={f} /> : <Bars data={rows} fmt={f} />}{p.help && <p className="soft mt-3 text-[13px]">{p.help}</p>}</ChartCard>
          })}
        </div>
      </Page>
      {of !== 'performance' && <Modules area={area} />}
      {of === 'performance' && !only && <Wrap><AiCards area="performance" /></Wrap>}
      {of === 'audit' && <PackSheet open={sheet === 'pack'} years={d.filters?.find((f: any) => f.key === 'year')?.options ?? []} close={() => open('')} />}
      {sheet === 'leads' && <ImportSheet path="/marketing/leads/import" title="Import leads" close={() => open('')} fields={[{ name: 'source', label: 'Where they came from', options: ['Facebook', 'Instagram', 'IndiaMART', 'JustDial', 'Website', 'Exhibition', 'Other'].map((x) => ({ value: x, label: x })) }, { name: 'campaign', label: 'Campaign number, if there is one' }]} />}
    </>
  )
}

/** One company, one financial year. It is made in the background and then waits in the list of audit packs. */
function PackSheet({ open, years, close }: { open: boolean; years: any[]; close: () => void }) {
  const c = useQueryClient(), toast = useToast()
  return <FormSheet open={open} onClose={close} title="Make an audit pack" label="Make the pack" fields={[
    { name: 'year', label: 'Financial year', kind: 'select', options: years, value: years[0]?.value, required: true, half: true }, { name: 'format', label: 'Files as', kind: 'select', options: [{ value: 'xlsx', label: 'Excel' }, { value: 'pdf', label: 'PDF' }], value: 'xlsx', required: true, half: true },
    { name: 'parts', label: 'What goes in', kind: 'multi', options: [{ value: 'financial', label: 'Financial statements and ledgers' }, { value: 'gst', label: 'GST registers' }, { value: 'tds', label: 'TDS registers' }, { value: 'evidence', label: 'Audit trail and approvals' }], required: true },
    { name: 'from', label: 'From', kind: 'date', half: true, hint: 'Empty: the whole year.' }, { name: 'to', label: 'To', kind: 'date', half: true }]}
    submit={async (v) => { toast((await api('/audit/packs', Object.fromEntries(Object.entries(v).filter(([, x]) => x)))).message); c.invalidateQueries() }} />
}

/** The same choices for every figure on the page. */
function Narrow({ d, sp, set }: { d: any; sp: URLSearchParams; set: any }) {
  const put = (k: string, v: string) => set((s: URLSearchParams) => { v ? s.set(k, v) : s.delete(k); if (k === 'from' && !s.get('to')) s.set('to', d.to); if (k === 'to' && !s.get('from')) s.set('from', d.from); return s }, { replace: true }), on = [...sp.keys()].some((k) => k !== 'period')
  return <div className="mb-4 flex flex-wrap items-end gap-3">
    {[['from', 'From', d.from], ['to', 'To', d.to]].map(([k, l, v]) => <label key={k} className="grid gap-1 text-[13px]"><span className="soft">{l}</span><input type="date" className="input !w-40" value={sp.get(k) ?? v} onChange={(e) => e.target.value && put(k, e.target.value)} /></label>)}
    {d.filters.filter((f: any) => f.options.length).map((f: any) => <label key={f.key} className="grid gap-1 text-[13px]"><span className="soft">{f.label}</span><select className="input !w-44" value={sp.get(f.key) ?? ''} onChange={(e) => put(f.key, e.target.value)}><option value="">All</option>{f.options.map((o: any) => <option key={o.value} value={o.value}>{o.label}</option>)}</select></label>)}
    {on && <Btn onClick={() => set({}, { replace: true })}>Clear</Btn>}
  </div>
}

export function Sessions() {
  const { data: d, error } = useQuery({ queryKey: ['sessions'], queryFn: () => api('/system/sessions') }), { can, me } = useSession(), c = useQueryClient(), toast = useToast()
  const end = async (id: number) => { try { toast((await api(`/system/sessions/${id}`, undefined, 'DELETE')).message); c.invalidateQueries({ queryKey: ['sessions'] }) } catch (e) { toast(problem(e), 'bad') } }
  if (!d) return error ? <Failed error={error} /> : <Loading />
  return <Page title="Signed-in devices" sub="Everyone who is signed in to this company now."><div className="card overflow-hidden"><Rows columns={[{ key: 'name', label: 'Person', kind: 'person' }, { key: 'created_at', label: 'Signed in', kind: 'datetime' }, { key: 'expires_at', label: 'Until', kind: 'datetime' }, { key: 'ip', label: 'Address', kind: 'text' }, { key: 'agent', label: 'Browser', kind: 'text' }]} rows={d.items} action={(r) => (r.mine ? <span className="soft">This device</span> : can('user.manage') && !me?.looking ? <Btn size="sm" onClick={() => end(r.id)}>Sign out</Btn> : null)} /></div></Page>
}

/** The owner's daily report: thirty indicators for one day. */
export function OwnerDay() {
  const [sp, set] = useSearchParams(), day = sp.get('day') ?? iso(), all = sp.get('companies') === 'all', [shown, show] = useState('')
  const { data: d, error, refetch } = useQuery({ queryKey: ['owner-day', day, all], queryFn: () => api(`/owner/day${qs({ day, companies: all ? 'all' : '' })}`), placeholderData: keepPreviousData })
  const { data: kept } = useQuery({ queryKey: ['owner-days'], queryFn: () => api('/owner/days') }), { data: one } = useQuery({ queryKey: ['owner-day', day, false], queryFn: () => api(`/owner/day${qs({ day })}`) })
  const put = (k: string, v: string) => set((p) => { v ? p.set(k, v) : p.delete(k); return p }, { replace: true })
  const val = (x: any, v = x.value) => (v === null || v === undefined ? <span className="faint">Not available</span> : text(v, x.kind))
  return (
    <Page title="Daily report" sub={d?.kept ? `Kept on ${moment(d.made_at)}. A kept day does not change later.` : 'Thirty figures for one day, worked out from posted records.'} actions={<>
      {one?.several && <Segmented value={all ? 'all' : ''} items={[['', 'This company'], ['all', 'All companies']]} onChange={(v) => put('companies', v)} />}
      <input type="date" className="input !w-40" aria-label="Day" max={iso()} value={day} onChange={(e) => put('day', e.target.value)} />
      {[['pdf', 'PDF'], ['xlsx', 'Excel']].map(([k, n]) => <Btn key={k} onClick={() => download(`/owner/day${qs({ day, export: k })}`)}><Download size={16} />{n}</Btn>)}</>}>
      {error && !d ? <Failed error={error} retry={refetch} /> : !d ? <Loading rows={12} /> : (
        <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_330px]">
          <div className="card overflow-x-auto"><table className="grid-table"><thead><tr><th className="w-12">No.</th><th>Indicator</th>{d.companies?.length > 1 && d.companies.map((c: any) => <th key={c.name} className="r">{c.name}</th>)}<th className="r">{d.companies ? 'Total' : 'Value'}</th></tr></thead>
            <tbody>{d.items.map((x: any) => { const open = shown === x.no, more = x.rows?.length > 0; return [
              <tr key={x.no}><td className="num faint">{x.no}</td><td className="!whitespace-normal">{x.link ? <Link className="linkish font-semibold" to={x.link}>{x.label}</Link> : <b className="font-semibold">{x.label}</b>}{(x.pending || x.note) && <span className="soft block text-[13px]">{x.pending || x.note}</span>}{more && <button className="linkish mt-0.5 block text-[13px]" aria-expanded={open} onClick={() => show(open ? '' : x.no)}>{open ? 'Hide details' : `Show ${x.rows.length} ${x.rows.length === 1 ? 'line' : 'lines'}`}</button>}</td>{d.companies?.length > 1 && x.each.map((v: any, i: number) => <td key={i} className="r num">{val(x, v)}</td>)}<td className="r num font-semibold">{val(x)}</td></tr>,
              open && <tr key={x.no + 'd'}><td /><td colSpan={9} className="!p-0"><Rows columns={x.columns} rows={x.rows.map((r: any, i: number) => ({ id: i, ...r }))} /></td></tr>] })}</tbody></table></div>
          <aside className="grid gap-4">
            {d.checks && <Panel title="Do the books agree?"><ul className="grid gap-3 px-[18px] pt-1 pb-4">{d.checks.map((c: any) => <li key={c.name} className="flex items-start gap-3"><span style={{ color: Math.abs(c.gap) < 0.01 ? 'var(--good)' : 'var(--bad)' }}><Icon name={Math.abs(c.gap) < 0.01 ? 'badge-check' : 'triangle-alert'} size={19} /></span><span><b className="font-semibold">{c.name}</b><span className="soft block text-[13px]">{Math.abs(c.gap) < 0.01 ? 'They agree.' : `Different by ${money(c.gap)}.`}</span></span></li>)}</ul></Panel>}
            <Panel title="Kept reports">{kept?.items.length ? <ul className="max-h-[420px] overflow-auto px-2 pb-3">{kept.items.map((x: any) => <li key={x.day}><button className={cx('w-full rounded-lg px-3 py-2 text-left font-medium hover:bg-(--mute-bg)', x.day === day && 'bg-(--mute-bg)')} onClick={() => put('day', x.day)}>{asDay(x.day)}</button></li>)}</ul> : <p className="soft px-[18px] pt-1 pb-5">Each evening's report is kept here by itself.</p>}</Panel>
          </aside>
        </div>)}
    </Page>
  )
}

/** The last days as they were marked. A wrong time is not typed over: a correction is asked for and decided by HR. */
function MyDays() {
  const nav = useNavigate(), { data } = useQuery({ queryKey: ['my-days'], queryFn: () => api('/m/attendance?mine=1&size=7&sort=-on_date') })
  return <Panel title="My last days">{!data ? <Loading rows={3} /> : <Rows rows={data.items} empty="No day is marked yet." onRow={(r) => nav(`/app/doc/attendance/${r.id}`)} columns={data.columns.filter((x: any) => ['on_date', 'in_at', 'out_at', 'status'].includes(x.key))} />}<p className="soft px-[18px] pt-1 pb-4 text-[13.5px]">Open a day to ask for a correction while it waits for approval.</p></Panel>
}

/** Attendance for the signed-in person, and the requests that everyone may make. */
export function Mine() {
  const { data: d, error, refetch } = useQuery({ queryKey: ['punch'], queryFn: () => api('/hr/today') }), field = useDesk().desk === 'field', list = useRegisters().filter((r) => r.mine && !field)
  const [place, setPlace] = useState('office'), [spot, setSpot] = useState<GeolocationCoordinates | null>(null), [photo, setPhoto] = useState<File | null>(null), [note, setNote] = useState(''), [code, setCode] = useState(''), [got, setGot] = useState<any>(null), [busy, setBusy] = useState(false), [err, setErr] = useState(''), box = useRef<HTMLInputElement>(null), toast = useToast(), c = useQueryClient()
  const locate = () => new Promise<GeolocationCoordinates | null>((ok) => (navigator.geolocation ? navigator.geolocation.getCurrentPosition((p) => { setSpot(p.coords); ok(p.coords) }, () => ok(null), { enableHighAccuracy: true, timeout: 12000 }) : ok(null)))
  const mark = async () => {
    setBusy(true); setErr('')
    try {
      const at = place === 'home' && !d.proof ? null : (await locate()) ?? spot, b = new FormData()
      b.append('place', place); if (note) b.append('note', note); if (photo) b.append('photo', photo); if (place === 'field' || d.proof) b.append('code', code)
      if (at) { b.append('lat', String(at.latitude)); b.append('lng', String(at.longitude)); b.append('accuracy', String(at.accuracy)) }
      toast((await api('/hr/punch', b)).message); setPhoto(null); setNote(''); setCode(''); setGot(null); c.invalidateQueries()
    } catch (e) { setErr(problem(e)) } finally { setBusy(false) }
  }
  const ask = async () => { setErr(''); try { setGot(await api('/hr/punch/code', {})); setCode('') } catch (e) { setErr(problem(e)) } }
  if (!d) return error ? <Failed error={error} retry={refetch} /> : <Loading />
  const r = d.record, done = !!r?.out_at
  return (
    <Page title={field ? 'Attendance' : 'Attendance and requests'} sub={asDay(d.day)}>
      <div className="grid items-start gap-4 lg:grid-cols-[420px_minmax(0,1fr)]">
        <Panel title="Today"><div className="grid gap-4 px-[18px] pt-1 pb-5">
          <dl className="grid grid-cols-2 gap-3">{[['In', r?.in_at], ['Out', r?.out_at]].map(([a, b]) => <div key={a} className="rounded-2xl p-4" style={{ background: 'var(--sunk)' }}><dt className="label">{a}</dt><dd className="display num text-[27px]">{b ?? '--:--'}</dd></div>)}</dl>
          {err && <Flag tone="bad">{err}</Flag>}
          {done ? <p className="soft">You have marked in and out today.</p> : <>
            <div className="grid grid-cols-3 gap-2" role="radiogroup" aria-label="Where are you?">{([['office', 'Office', Building2], ['field', 'In the field', MapPin], ['home', 'Home', House]] as const).map(([k, l, I]) => <button key={k} role="radio" aria-checked={place === k} onClick={() => setPlace(k)} className="grid justify-items-center gap-1.5 rounded-xl border p-3 font-semibold rule" style={place === k ? { background: 'var(--line)', color: 'var(--on-line)' } : undefined}><I size={20} />{l}</button>)}</div>
            {(place === 'field' || d.proof) && <><Btn onClick={() => box.current?.click()}><Camera size={16} />{photo ? photo.name : 'Take a photo'}</Btn><input ref={box} type="file" accept="image/*" capture="environment" hidden onChange={(e) => setPhoto(e.target.files?.[0] ?? null)} />
              {d.code && <div className="grid gap-3 rounded-2xl p-4" style={{ background: 'var(--sunk)' }}>
                <div className="flex flex-wrap items-center justify-between gap-2"><b className="font-semibold">One-time code</b><Btn size="sm" onClick={ask}>{got ? 'Get a new code' : 'Get my code'}</Btn></div>
                {got && <p className="soft text-[13.5px]" role="status">{got.sent === 'app' ? <>Your code is <b className="num text-[20px] tracking-[.18em]" style={{ color: 'var(--ink)' }}>{got.code}</b>. </> : `${got.message} `}It works once, for {got.minutes} minutes.</p>}
                <input className="input num" inputMode="numeric" autoComplete="one-time-code" maxLength={6} placeholder="6-digit code" aria-label="One-time code" value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ''))} />
              </div>}</>}
            {(place !== 'home' || d.proof) && <p className="soft flex items-center gap-2 text-[13.5px]"><LocateFixed size={16} />{spot ? `Location found, within ${Math.round(spot.accuracy)} m` : 'Your location is read only when you press the button.'}</p>}
            <input className="input" placeholder="Note, if needed" aria-label="Note" value={note} onChange={(e) => setNote(e.target.value)} />
            <Btn tone="primary" size="lg" busy={busy} onClick={mark}>{r ? 'Mark out' : 'Mark in'}</Btn></>}
        </div></Panel>
        <div className="grid gap-4">{field && <MyDays />}<div className="grid items-start gap-4 xl:grid-cols-2"><AboutMe /></div>
        <div className="grid gap-3 sm:grid-cols-2">{list.map((x) => <Tile key={x.key} to={`/app/m/${x.key}`} icon={x.icon} title={x.many} text={x.help} />)}{!list.length && !field && <Empty title="Nothing here yet" />}</div></div>
      </div>
    </Page>
  )
}
export { Cell, Targets }
