import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ChevronLeft, ChevronRight } from 'lucide-react'
import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { api, qs } from '@/lib/api'
import { iso, plus, qty, shortDay, words } from '@/lib/format'
import { Btn, cx, Failed, Loading, Page, Panel, Tag } from '@/ui/kit'
import { FormBtn } from './lists'

const move = (d: string, n: number) => { const x = new Date(`${d}T12:00:00`); x.setDate(x.getDate() + n); return iso(x) }

/** The week of every person in one table: planned shift, leave, holidays and what was marked. */
export function Week() {
  const [sp, set] = useSearchParams(), at = sp.get('start') ?? iso(), { data: d, error, refetch } = useQuery({ queryKey: ['week', at], queryFn: () => api(`/hr/week${qs({ start: at })}`) }), [picked, pick] = useState<number[]>([]), [dep, setDep] = useState(''), [q, setQ] = useState(''), c = useQueryClient()
  if (!d) return error ? <Failed error={error} retry={refetch} /> : <Loading rows={10} />
  const deps = [...new Set(d.people.map((p: any) => p.department).filter(Boolean))] as string[], people = d.people.filter((p: any) => (!dep || p.department === dep) && p.name.toLowerCase().includes(q.toLowerCase())), go = (n: number) => set({ start: move(d.days[0].day, n) }, { replace: true })
  const all = people.length > 0 && people.every((p: any) => picked.includes(p.id))
  return (
    <Page title="Week plan" sub="Shifts, leave, holidays and marked days of everyone in one place." actions={<><Btn onClick={() => go(-7)} aria-label="Week before"><ChevronLeft size={16} /></Btn><Btn onClick={() => set({}, { replace: true })}>This week</Btn><Btn onClick={() => go(7)} aria-label="Next week"><ChevronRight size={16} /></Btn>
      {d.can && picked.length > 0 && <FormBtn size={null} tone="primary" label={`Plan ${picked.length} ${picked.length === 1 ? 'person' : 'people'}`} title="Plan a shift" path="/hr/roster" submit="Save the plan" fields={[{ name: 'shift_id', label: 'Shift', kind: 'select', options: d.shifts, hint: 'Leave empty to take the plan away.' }, { name: 'start', label: 'From', kind: 'date', required: true, half: true, value: d.days[0].day }, { name: 'end', label: 'To', kind: 'date', required: true, half: true, value: d.days[6].day }]} pack={(v) => ({ ...v, users: picked })} done={() => { pick([]); c.invalidateQueries({ queryKey: ['week'] }) }} />}</>}>
      <div className="mb-3 flex flex-wrap gap-3"><input type="search" className="input !w-60" placeholder="Find a person" aria-label="Find a person" value={q} onChange={(e) => setQ(e.target.value)} />{deps.length > 0 && <select className="input !w-52" aria-label="Department" value={dep} onChange={(e) => setDep(e.target.value)}><option value="">All departments</option>{deps.map((x) => <option key={x}>{x}</option>)}</select>}</div>
      <div className="card overflow-x-auto">
        <table className="grid-table min-w-[900px]"><thead><tr><th>{d.can && <input type="checkbox" className="mr-2 size-4 accent-(--line)" aria-label="Choose everyone" checked={all} onChange={() => pick(all ? [] : people.map((p: any) => p.id))} />}Person</th>{d.days.map((x: any) => <th key={x.day} style={x.day === iso() ? { color: 'var(--line)' } : undefined}>{shortDay(x.day)}{x.holiday && <span className="soft block text-[12px] font-normal">{x.holiday}</span>}</th>)}</tr></thead>
          <tbody>{people.map((p: any) => <tr key={p.id}><td className="min-w-[170px]"><label className="flex items-center gap-2">{d.can && <input type="checkbox" className="size-4 accent-(--line)" checked={picked.includes(p.id)} onChange={() => pick(picked.includes(p.id) ? picked.filter((x) => x !== p.id) : [...picked, p.id])} />}<span><b className="block font-semibold">{p.name}</b><span className="soft text-[12.5px]">{p.department}</span></span></label></td>
            {p.days.map((x: any) => <td key={x.day} className="align-top text-[13px]" style={x.day === iso() ? { background: 'var(--sunk)' } : undefined}>
              {x.leave ? <Tag v={`${words(x.leave[0])} leave`} tone={x.leave[1] === 'approved' ? 'info' : 'warn'} /> : x.shift ? <span title={x.hours}><b className="font-semibold">{x.shift}</b><span className="soft block">{x.hours}</span></span> : null}
              {x.mark && <Link to={`/app/doc/attendance/${x.mark.id}`} className={cx('linkish block')} title={x.mark.flag ?? undefined}>{x.mark.status === 'approved' ? 'Present' : words(x.mark.status)}{x.mark.flag ? ', see note' : ''}</Link>}
              {!x.leave && !x.shift && !x.mark && <span className="faint">-</span>}</td>)}</tr>)}</tbody></table>
        {!people.length && <p className="soft px-5 py-6">Nobody matches.</p>}
      </div>
    </Page>
  )
}

/** What a person may see about themself, and what waits for them as a manager. */
export function AboutMe() {
  const { data: d } = useQuery({ queryKey: ['about-me'], queryFn: () => api('/hr/me') })
  if (!d) return null
  const list = 'grid gap-2 px-[18px] pt-1 pb-[18px]'
  return <>
    {d.leads && <Panel title={`Your team${d.team.length ? ` (${d.team.length})` : ''}`} side={<Link className="linkish text-[13.5px]" to="/app/hr/week">Week plan</Link>}>{d.team.length ? <ul className={list}>{d.team.map((x: any) => <li key={x.kind + x.id}><Link to={x.link} className="flex justify-between gap-3 hover:underline"><b className="font-semibold">{x.title}</b><span className="soft">{x.note}</span></Link></li>)}</ul> : <p className="soft px-[18px] pb-5">Nothing waits for your decision.</p>}</Panel>}
    <Panel title="Your days"><dl className={list}>
      <div className="flex justify-between gap-3"><dt className="soft">Shift today</dt><dd>{d.shift ? `${d.shift.title}, ${d.shift.starts} to ${d.shift.ends}` : 'Not set'}</dd></div>
      {d.plan.filter((x: any) => x.day > iso() && x.day <= plus(7)).map((x: any) => <div key={x.day} className="flex justify-between gap-3"><dt className="soft">{shortDay(x.day)}</dt><dd>{x.shift}</dd></div>)}
      {d.holidays.map((x: any) => <div key={x.day} className="flex justify-between gap-3"><dt className="soft">{shortDay(x.day)}</dt><dd>{x.title}, holiday</dd></div>)}</dl></Panel>
    {d.balance.length > 0 && <Panel title="Leave left"><dl className={list}>{d.balance.map((x: any) => <div key={x.type} className="flex justify-between gap-3"><dt className="soft">{words(x.type)}</dt><dd className="num">{qty(x.left)} of {qty(x.days)}{Number(x.asked) > 0 ? `, ${qty(x.asked)} asked for` : ''}</dd></div>)}</dl></Panel>}
    {d.assets.length > 0 && <Panel title="Company assets with you"><ul className={list}>{d.assets.map((x: any) => <li key={x.id}><Link className="linkish" to={x.link}>{x.title}{x.tag ? `, ${x.tag}` : ''}</Link></li>)}</ul></Panel>}
  </>
}
