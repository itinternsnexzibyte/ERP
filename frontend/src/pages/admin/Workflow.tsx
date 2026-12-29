import { DndContext, DragOverlay, KeyboardSensor, PointerSensor, useDraggable, useDroppable, useSensor, useSensors } from '@dnd-kit/core'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { motion } from 'motion/react'
import { ArrowDown, ArrowUp, GripVertical, Plus, X } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { api } from '@/lib/api'
import { words } from '@/lib/format'
import { Icon } from '@/ui/icons'
import { Btn, cx, Failed, Flag, Loading, Page, problem, useToast } from '@/ui/kit'

type Do = 'approval' | 'task' | 'tell' | 'wait'
interface StepRow { id: string; do: Do; role?: string; text?: string; days?: number | string }
interface Cond { id: string; field: string; is: string; value: string }
const KIND: Record<Do, { name: string; icon: string; help: string }> = {
  approval: { name: 'Ask for approval', icon: 'stamp', help: 'The record waits until this role says yes.' },
  task: { name: 'Give a task', icon: 'list-checks', help: 'Goes to the person in the role with the fewest open tasks. The next step starts when it is done.' },
  tell: { name: 'Send a message', icon: 'bell', help: 'Everyone in the role gets a notification.' },
  wait: { name: 'Wait', icon: 'hourglass', help: 'The next step starts after this many days.' },
}
const IS: [string, string][] = [['equal', 'is'], ['not_equal', 'is not'], ['at_least', 'is at least'], ['at_most', 'is at most'], ['contains', 'contains'], ['filled', 'is filled in'], ['empty', 'is empty']]
const FOR: Record<string, string[]> = { number: ['at_least', 'at_most', 'equal', 'not_equal'], date: ['at_least', 'at_most', 'equal', 'filled', 'empty'], bool: ['equal'], text: ['equal', 'not_equal', 'contains', 'filled', 'empty'], link: ['equal', 'not_equal', 'contains', 'filled', 'empty'] }
const uid = () => Math.random().toString(36).slice(2, 9)

const Line = () => <span aria-hidden className="mx-auto block h-5 w-[3px] rounded-full" style={{ background: 'color-mix(in srgb, var(--line) 40%, transparent)' }} />
function Slot({ at, on }: { at: number; on: boolean }) {
  const { setNodeRef, isOver } = useDroppable({ id: `at-${at}` })
  return <li ref={setNodeRef} aria-hidden className={cx('grid place-items-center transition-[height]', on ? 'h-12' : 'h-5')}>{on ? <span className="grid h-10 w-full place-items-center rounded-xl border-2 border-dashed text-[13px] font-semibold" style={{ borderColor: 'var(--line)', background: isOver ? 'color-mix(in srgb, var(--line) 22%, transparent)' : undefined, color: 'var(--tone)' }}>Drop here</span> : <Line />}</li>
}
function Tool({ k, add }: { k: Do; add: () => void }) {
  const { setNodeRef, listeners, attributes, isDragging } = useDraggable({ id: `new-${k}` })
  return <button ref={setNodeRef} {...listeners} {...attributes} onClick={add} className="flex w-full touch-none items-center gap-3 rounded-xl border p-3 text-left transition-shadow rule hover:shadow-md" style={{ background: 'var(--raise)', opacity: isDragging ? 0.4 : 1 }}><span className="grid size-10 shrink-0 place-items-center rounded-xl text-(--on-line)" style={{ background: 'var(--glass)' }}><Icon name={KIND[k].icon} size={19} /></span><span className="flex-1"><b className="block font-semibold">{KIND[k].name}</b><span className="soft block text-[13px] leading-snug">{KIND[k].help}</span></span><Plus size={17} className="faint shrink-0" /></button>
}

/** Draw a workflow: what starts it, when it applies, and the steps in order. */
export default function Workflow() {
  const { id = 'new' } = useParams(), edit = id !== 'new', nav = useNavigate(), client = useQueryClient(), toast = useToast()
  const { data: o, error } = useQuery({ queryKey: ['static', 'workflow'], queryFn: () => api('/workflows/options') })
  const { data: was, error: gone } = useQuery({ queryKey: ['form', 'workflow', id], queryFn: () => api(`/m/workflow/form?id=${id}`), enabled: edit, gcTime: 0, staleTime: Infinity })
  const [name, setName] = useState(''), [record, setRecord] = useState(''), [becomes, setBecomes] = useState(''), [match, setMatch] = useState('all'), [conds, setConds] = useState<Cond[]>([]), [steps, setSteps] = useState<StepRow[]>([]), [drag, setDrag] = useState(''), [err, setErr] = useState(''), [busy, setBusy] = useState(false), [seen, setSeen] = useState<any>(null)
  useEffect(() => { if (!was) return; const v = Object.fromEntries(was.fields.map((f: any) => [f.name, f.value])); setName(v.title ?? ''); setRecord(v.record ?? ''); setBecomes(v.becomes ?? ''); setMatch(v.match ?? 'all'); setConds((v.conditions ?? []).map((c: any) => ({ ...c, value: c.value ?? '', id: uid() }))); setSteps((v.steps ?? []).map((s: any) => ({ ...s, id: uid() }))) }, [was])
  const sensors = useSensors(useSensor(PointerSensor, { activationConstraint: { distance: 6 } }), useSensor(KeyboardSensor))
  const kind = o?.records.find((r: any) => r.key === record), role = (k?: string) => o?.roles.find((r: any) => r.value === k)?.label ?? 'choose a role'
  const say = useMemo(() => {
    if (!kind || !becomes) return 'Choose what starts the workflow.'
    const c = conds.filter((x) => x.field).map((x) => `${kind.fields.find((f: any) => f.key === x.field)?.label.toLowerCase()} ${IS.find((i) => i[0] === x.is)?.[1]}${['filled', 'empty'].includes(x.is) ? '' : ` ${x.value || '...'}`}`)
    const s = steps.map((x) => (x.do === 'approval' ? `${role(x.role)} approves` : x.do === 'task' ? `${role(x.role)} gets the task "${x.text || '...'}"` : x.do === 'tell' ? `${role(x.role)} is told "${x.text || '...'}"` : `wait ${x.days || '...'} days`))
    return `When a ${kind.label.toLowerCase()} becomes ${words(becomes).toLowerCase()}${c.length ? ` and ${c.join(match === 'all' ? ' and ' : ' or ')}` : ''}: ${s.length ? s.join(', then ') : 'add the first step'}.`
  }, [kind, becomes, conds, match, steps, o]) // eslint-disable-line
  if ((!o || (edit && !was)) && (error || gone)) return <Failed error={error ?? gone} />
  if (!o || (edit && !was)) return <Loading rows={9} />
  const put = (i: number, p: Partial<StepRow>) => setSteps((a) => a.map((s, n) => (n === i ? { ...s, ...p } : s)))
  const add = (k: Do, at = steps.length) => setSteps((a) => [...a.slice(0, at), { id: uid(), do: k, role: k === 'wait' ? undefined : o.roles.find((r: any) => r.value === 'owner')?.value, text: '', days: k === 'wait' ? 1 : '' }, ...a.slice(at)])
  const move = (from: number, to: number) => setSteps((a) => { const b = [...a], [x] = b.splice(from, 1); b.splice(to > from ? to - 1 : to, 0, x); return b })
  const drop = (e: any) => { setDrag(''); const at = String(e.over?.id ?? ''), what = String(e.active.id); if (!at.startsWith('at-')) return; const n = +at.slice(3); what.startsWith('new-') ? add(what.slice(4) as Do, n) : move(steps.findIndex((s) => s.id === what), n) }
  const setCond = (i: number, p: Partial<Cond>) => { setSeen(null); setConds((a) => a.map((c, n) => (n === i ? { ...c, ...p } : c))) }
  const bare = () => conds.filter((c) => c.field).map(({ id: _, ...c }) => c)
  const save = async () => {
    setErr(''); setBusy(true)
    try {
      if (!name.trim()) throw Object.assign(new Error(), { say: 'Give the workflow a name.' })
      if (!steps.length) throw Object.assign(new Error(), { say: 'Add at least one step.' })
      const r = await api(edit ? `/m/workflow/${id}` : '/m/workflow', { title: name, record, becomes, match, conditions: bare(), steps: steps.map(({ id: _, ...s }) => ({ ...s, days: s.days || null })) }, edit ? 'PUT' : 'POST')
      toast(edit ? 'Saved. Workflows already running keep their old steps.' : 'The workflow is on.'); client.invalidateQueries(); nav(`/app/doc/workflow/${r.id}`)
    } catch (e: any) { setErr(e.say ?? problem(e)) } finally { setBusy(false) }
  }
  const attempt = async () => { setErr(''); try { setSeen(await api('/workflows/try', { record, match, conditions: bare() })) } catch (e) { setErr(problem(e)) } }
  const box = 'rounded-2xl border p-4 rule', head = (n: string, t: string) => <h2 className="mb-3 flex items-center gap-2.5 text-[16px] font-bold"><span className="num grid size-7 place-items-center rounded-full text-[13px] text-(--on-line)" style={{ background: 'var(--glass)' }}>{n}</span>{t}</h2>
  const dragging = drag && (drag.startsWith('new-') ? KIND[drag.slice(4) as Do] : KIND[steps.find((s) => s.id === drag)?.do ?? 'tell'])
  return (
    <Page title={edit ? 'Change the workflow' : 'Draw a workflow'} sub="Choose what starts it, then put the steps in order. It never changes stock or money by itself." actions={<><Btn tone="ghost" onClick={() => nav(-1)}>Cancel</Btn><Btn tone="primary" busy={busy} onClick={save}>{edit ? 'Save' : 'Switch it on'}</Btn></>}>
      <DndContext sensors={sensors} onDragStart={(e) => setDrag(String(e.active.id))} onDragCancel={() => setDrag('')} onDragEnd={drop}>
        <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_330px]">
          <div className="card p-4 sm:p-6">
            {err && <div className="mb-4"><Flag tone="bad">{err}</Flag></div>}
            <label className="mb-5 grid gap-1.5"><span className="label">Name</span><input className="input" value={name} onChange={(e) => setName(e.target.value)} placeholder="Large orders need a second look" maxLength={200} /></label>
            <section className={box} style={{ background: 'var(--sunk)' }}>{head('1', 'What starts it')}
              <div className="grid gap-3 sm:grid-cols-2">
                <label className="grid gap-1.5"><span className="label">When this kind of record</span><select className="input" value={record} onChange={(e) => { setRecord(e.target.value); setBecomes(''); setConds([]); setSeen(null) }}><option value="">Choose</option>{[['Main documents', o.records.filter((r: any) => !r.area)], ['Registers', o.records.filter((r: any) => r.area)]].map(([g, l]: any) => <optgroup key={g} label={g}>{l.map((r: any) => <option key={r.key} value={r.key}>{r.label}</option>)}</optgroup>)}</select></label>
                <label className="grid gap-1.5"><span className="label">Reaches this state</span><select className="input" value={becomes} disabled={!kind} onChange={(e) => setBecomes(e.target.value)}><option value="">Choose</option>{kind?.states.map((s: string) => <option key={s} value={s}>{words(s)}</option>)}</select></label>
              </div>
            </section>
            <Line />
            <section className={box} style={{ background: 'var(--sunk)' }}>{head('2', 'Only if')}
              {conds.length > 1 && <label className="mb-3 flex items-center gap-2 text-[14px]">Apply when<select className="input input-sm !w-auto" value={match} onChange={(e) => { setMatch(e.target.value); setSeen(null) }}><option value="all">all of these are true</option><option value="any">any of these is true</option></select></label>}
              <ul className="grid gap-2">{conds.map((c, i) => { const f = kind?.fields.find((x: any) => x.key === c.field), ways = FOR[f?.kind ?? 'text']; return (
                <li key={c.id} className="grid grid-cols-[1fr_auto] items-center gap-2 sm:grid-cols-[1fr_150px_1fr_auto]">
                  <select className="input input-sm" aria-label="Look at" value={c.field} onChange={(e) => setCond(i, { field: e.target.value, is: FOR[kind.fields.find((x: any) => x.key === e.target.value)?.kind ?? 'text'][0], value: '' })}><option value="">Look at</option>{kind?.fields.map((x: any) => <option key={x.key} value={x.key}>{x.label}</option>)}</select>
                  <button className="icon-btn sm:order-last" aria-label="Remove this condition" onClick={() => { setSeen(null); setConds(conds.filter((x) => x.id !== c.id)) }}><X size={16} /></button>
                  <select className="input input-sm" aria-label="How" value={c.is} onChange={(e) => setCond(i, { is: e.target.value })}>{IS.filter(([k]) => ways.includes(k)).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
                  {['filled', 'empty'].includes(c.is) ? <span className="hidden sm:block" /> : f?.kind === 'bool' ? <select className="input input-sm" aria-label="Value" value={c.value} onChange={(e) => setCond(i, { value: e.target.value })}><option value="">Choose</option><option value="yes">Yes</option><option value="no">No</option></select> : <input className="input input-sm" aria-label="Value" type={f?.kind === 'date' ? 'date' : 'text'} inputMode={f?.kind === 'number' ? 'decimal' : undefined} placeholder="Value" value={c.value} onChange={(e) => setCond(i, { value: e.target.value })} />}
                </li>) })}</ul>
              {!conds.length && <p className="soft mb-3 text-[14px]">No condition: it runs every time.</p>}
              <div className="mt-3 flex flex-wrap items-center gap-2"><Btn size="sm" disabled={!kind} onClick={() => { setSeen(null); setConds([...conds, { id: uid(), field: '', is: 'equal', value: '' }]) }}><Plus size={14} />Add a condition</Btn><Btn size="sm" disabled={!kind} onClick={attempt}>Try on the latest records</Btn>{seen && <span className="text-[13.5px] font-medium" role="status">{seen.looked_at ? `${seen.met} of the last ${seen.looked_at} would match${seen.examples.length ? `: ${seen.examples.join(', ')}` : ''}.` : 'There are no records of this kind yet.'}</span>}</div>
            </section>
            <Line />
            <section className={box} style={{ background: 'var(--sunk)' }}>{head('3', 'Steps, one after the other')}
              <ol><Slot at={0} on={!!drag} />{steps.flatMap((s, i) => [
                <motion.li layout="position" key={s.id} className="rounded-2xl border p-3.5 rule" style={{ background: 'var(--card)', opacity: drag === s.id ? 0.4 : 1 }}><Card s={s} i={i} last={i === steps.length - 1} roles={o.roles} put={(p) => put(i, p)} up={() => move(i, i - 1)} down={() => move(i, i + 2)} off={() => setSteps(steps.filter((x) => x.id !== s.id))} /></motion.li>,
                <Slot key={`${s.id}-s`} at={i + 1} on={!!drag} />])}</ol>
              {!steps.length && <p className="soft rounded-xl border-2 border-dashed p-6 text-center rule">Drag a step here, or press one on the {' '}<span className="hidden lg:inline">right</span><span className="lg:hidden">list below</span>.</p>}
            </section>
          </div>
          <aside className="grid gap-4 lg:sticky lg:top-4">
            <div className="card grid gap-2 p-4"><h2 className="mb-1 font-bold">Steps you can add</h2>{(Object.keys(KIND) as Do[]).map((k) => <Tool key={k} k={k} add={() => add(k)} />)}</div>
            <div className="card p-4"><h2 className="mb-1.5 font-bold">In words</h2><p className="soft leading-relaxed" aria-live="polite">{say}</p></div>
          </aside>
        </div>
        <DragOverlay>{dragging && <div className="card flex items-center gap-3 p-3 font-semibold" style={{ boxShadow: 'var(--shadow-lg)' }}><Icon name={dragging.icon} size={19} />{dragging.name}</div>}</DragOverlay>
      </DndContext>
    </Page>
  )
}

function Card({ s, i, last, roles, put, up, down, off }: { s: StepRow; i: number; last: boolean; roles: any[]; put: (p: Partial<StepRow>) => void; up: () => void; down: () => void; off: () => void }) {
  const { setNodeRef, listeners, attributes } = useDraggable({ id: s.id }), k = KIND[s.do]
  return <>
    <div className="flex items-center gap-2.5">
      <button ref={setNodeRef} {...listeners} {...attributes} className="icon-btn !size-8 cursor-grab touch-none" aria-label={`Move step ${i + 1}`}><GripVertical size={16} /></button>
      <span className="grid size-9 shrink-0 place-items-center rounded-xl text-(--on-line)" style={{ background: 'var(--glass)' }}><Icon name={k.icon} size={18} /></span>
      <b className="flex-1 font-semibold">{i + 1}. {k.name}</b>
      <button className="icon-btn !size-8" disabled={!i} onClick={up} aria-label="Earlier"><ArrowUp size={15} /></button><button className="icon-btn !size-8" disabled={last} onClick={down} aria-label="Later"><ArrowDown size={15} /></button><button className="icon-btn !size-8" onClick={off} aria-label="Remove this step"><X size={16} /></button>
    </div>
    <div className="mt-3 grid gap-2.5 sm:grid-cols-[200px_1fr]">
      {s.do === 'wait' ? <label className="flex items-center gap-2 text-[14px]"><input type="number" min={1} max={365} className="input input-sm !w-24" aria-label="Days" value={s.days ?? ''} onChange={(e) => put({ days: e.target.value })} />days</label> : <>
        <select className="input input-sm" aria-label="Role" value={s.role ?? ''} onChange={(e) => put({ role: e.target.value })}><option value="">Choose a role</option>{roles.map((r) => <option key={r.value} value={r.value}>{r.label}</option>)}</select>
        <input className="input input-sm" aria-label={s.do === 'task' ? 'What must be done' : 'Message'} placeholder={s.do === 'approval' ? 'What is asked (optional)' : s.do === 'task' ? 'What must be done' : 'Message'} value={s.text ?? ''} maxLength={300} onChange={(e) => put({ text: e.target.value })} />
        {s.do === 'task' && <label className="flex items-center gap-2 text-[14px] sm:col-start-2">Due in<input type="number" min={1} max={365} className="input input-sm !w-20" aria-label="Due in days" value={s.days ?? ''} onChange={(e) => put({ days: e.target.value })} />days, if it matters</label>}</>}
    </div>
  </>
}
