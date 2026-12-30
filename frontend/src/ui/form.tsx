import { useQuery } from '@tanstack/react-query'
import { ScanBarcode, Search, X } from 'lucide-react'
import { lazy, Suspense, useEffect, useId, useMemo, useRef, useState, type ReactNode } from 'react'
import { api, ApiError, qs } from '@/lib/api'
import { iso, qty, right, text } from '@/lib/format'
import { Btn, cx, problem, Sheet, Tag, useToast } from './kit'

const PlacePicker = lazy(() => import('./map'))

export interface FieldDef {
  name: string; label: string; kind?: string; required?: boolean; hint?: string; value?: any; options?: { value: any; label: string; hint?: string }[]
  pick?: string; columns?: any[]; rows?: any[]; key?: string; scan?: boolean; units?: boolean; half?: boolean; min?: any; placeholder?: string; show?: (v: any) => boolean; step?: string; accept?: string
}

/** Search box that finds records on the server while you type. */
export function Picker({ kind, value, onChange, id, placeholder, invalid, small }: { kind: string; value: any; onChange: (v: any, label?: string) => void; id?: string; placeholder?: string; invalid?: boolean; small?: boolean }) {
  const [q, setQ] = useState(''), [open, setOpen] = useState(false), [hot, setHot] = useState(0), box = useRef<HTMLDivElement>(null), auto = useId(), key = id ?? auto
  const chosen = useQuery({ queryKey: ['static', 'pick', kind, value], queryFn: () => api(`/pick/${kind}${qs({ id: value })}`), enabled: !!value }).data?.items?.[0]
  const { data, isFetching } = useQuery({ queryKey: ['pick', kind, q], queryFn: () => api(`/pick/${kind}${qs({ q })}`), enabled: open, placeholderData: (p: any) => p })
  const items = data?.items ?? []
  useEffect(() => { const f = (e: PointerEvent) => !box.current?.contains(e.target as Node) && setOpen(false); addEventListener('pointerdown', f); return () => removeEventListener('pointerdown', f) }, [])
  const take = (o: any) => { onChange(o.value, o.label); setOpen(false); setQ('') }
  return (
    <div ref={box} className="relative">
      <Search size={15} className="faint pointer-events-none absolute top-1/2 left-3 -translate-y-1/2" />
      <input id={key} className={cx('input !pl-9', small && 'input-sm')} role="combobox" aria-expanded={open} aria-controls={`${key}-list`} aria-invalid={invalid} autoComplete="off" placeholder={placeholder ?? (kind.startsWith('rec.') ? 'Type to find' : `Find a ${kind}`)} value={open ? q : chosen ? chosen.label : ''}
        onFocus={() => { setOpen(true); setHot(0) }} onChange={(e) => { setQ(e.target.value); setOpen(true); setHot(0) }}
        onKeyDown={(e) => { if (e.key === 'ArrowDown') { setHot((h) => Math.min(h + 1, items.length - 1)); e.preventDefault() } else if (e.key === 'ArrowUp') { setHot((h) => Math.max(h - 1, 0)); e.preventDefault() } else if (e.key === 'Enter' && open && items[hot]) { take(items[hot]); e.preventDefault() } else if (e.key === 'Escape' && open) { setOpen(false); e.stopPropagation() } else if (e.key === 'Tab') setOpen(false) }} />
      {value && !open && <button type="button" className="faint absolute top-1/2 right-2 -translate-y-1/2 rounded p-1 hover:text-(--ink)" onClick={() => onChange(null)} aria-label="Clear"><X size={14} /></button>}
      {open && (
        <ul id={`${key}-list`} role="listbox" className="card absolute z-30 mt-1.5 max-h-64 w-full min-w-[230px] overflow-auto p-1.5" style={{ boxShadow: 'var(--shadow-lg)', background: 'var(--raise)' }}>
          {items.map((o: any, i: number) => <li key={o.value} role="option" aria-selected={i === hot} onPointerDown={(e) => { e.preventDefault(); take(o) }} onPointerEnter={() => setHot(i)} className="cursor-pointer rounded-lg px-3 py-2" style={i === hot ? { background: 'color-mix(in srgb, var(--line) 12%, transparent)' } : undefined}><span className="block font-medium">{o.label}</span><span className="faint text-[12.5px]">{o.hint}</span></li>)}
          {!items.length && <li className="soft px-3 py-3">{isFetching ? 'Searching' : 'Nothing matches.'}</li>}
        </ul>
      )}
    </div>
  )
}

/** Serial numbers, one per scan. A scanner types the code and presses Enter. */
export function TagInput({ value, onChange, id, small }: { value: string[]; onChange: (v: string[]) => void; id?: string; small?: boolean }) {
  const [t, set] = useState('')
  const add = (s: string) => { const n = s.split(/[\s,;]+/).filter(Boolean).filter((x) => !value.includes(x)); if (n.length) onChange([...value, ...n]); set('') }
  return (
    <div className={cx('input flex flex-wrap items-center gap-1.5 !py-1.5', small && 'input-sm')}>
      {value.map((v) => <span key={v} className="tag !pl-2 before:hidden">{v}<button type="button" onClick={() => onChange(value.filter((x) => x !== v))} aria-label={`Remove ${v}`}><X size={12} /></button></span>)}
      <input id={id} className="min-w-[92px] flex-1 bg-transparent outline-none" placeholder="Scan or type" value={t} onChange={(e) => set(e.target.value)} onBlur={() => add(t)} onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ',') { e.preventDefault(); add(t) } if (e.key === 'Backspace' && !t) onChange(value.slice(0, -1)) }} />
    </div>
  )
}

function useCamera(onCode: (c: string) => void) {
  const [on, set] = useState(false), video = useRef<HTMLVideoElement>(null)
  const ready = 'BarcodeDetector' in window && !!navigator.mediaDevices
  useEffect(() => {
    if (!on) return
    let s: MediaStream | undefined, t: ReturnType<typeof setInterval>, last = '', at = 0
    const D = new (window as any).BarcodeDetector()
    navigator.mediaDevices.getUserMedia({ video: { facingMode: 'environment' } }).then((m) => { s = m; if (video.current) { video.current.srcObject = m; video.current.play() } t = setInterval(async () => { const [c] = video.current ? await D.detect(video.current).catch(() => []) : []; if (c && (c.rawValue !== last || Date.now() - at > 1800)) { last = c.rawValue; at = Date.now(); onCode(last) } }, 260) }).catch(() => set(false))
    return () => { clearInterval(t); s?.getTracks().forEach((x) => x.stop()) }
  }, [on]) // eslint-disable-line
  return { ready, on, toggle: () => set(!on), video }
}

/** Editable table inside a form: receipts, picks, counts, returns, amendments. Scanning a barcode adds one to that row. */
function LinesEditor({ f, value, onChange }: { f: FieldDef; value: any[]; onChange: (v: any[]) => void }) {
  const cols = f.columns!, first = cols.find((c) => c.kind === 'number')?.name, [code, setCode] = useState(''), [note, setNote] = useState(''), [counting, setCounting] = useState(false)
  const live = useRef({ value, counting })
  live.current = { value, counting }
  const set = (i: number, k: string, v: any) => onChange(value.map((r, n) => {
    if (n !== i) return r
    const next = { ...r, [k]: v }
    if ('accepted' in r && ['received', 'rejected', 'damaged'].includes(k)) next.accepted = Math.max(0, Number(next.received || 0) - Number(next.rejected || 0) - Number(next.damaged || 0))
    return next
  }))
  const hit = (raw: string) => {
    const c = raw.trim(), { value: rows, counting: on } = live.current
    setCode('')
    if (!c || !first) return
    const i = rows.findIndex((r) => String(r.scan).toLowerCase() === c.toLowerCase())
    if (i < 0) return setNote(`${c} is not on this list.`)
    setCounting(true)
    const n = (on ? Number(rows[i][first] || 0) : 0) + 1
    onChange(rows.map((r, k) => (k === i ? { ...r, [first]: n } : on ? r : { ...r, [first]: 0 })))
    setNote(`${rows[i].name}: ${n}`)
  }
  const cam = useCamera(hit)
  return (
    <div>
      {f.scan && first && (
        <div className="mb-3">
          <div className="flex gap-2">
            <div className="relative flex-1"><ScanBarcode size={17} className="faint absolute top-1/2 left-3 -translate-y-1/2" /><input className="input !pl-10" placeholder="Scan a barcode to count" aria-label="Scan a barcode" value={code} onChange={(e) => setCode(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); hit(code) } }} /></div>
            {cam.ready && <Btn onClick={cam.toggle}>{cam.on ? 'Stop camera' : 'Use camera'}</Btn>}
          </div>
          {cam.on && <video ref={cam.video} muted playsInline className="mt-2 aspect-video w-full rounded-xl bg-black object-cover" />}
          <p className="mt-1.5 text-[13px] font-medium" role="status" style={{ color: 'var(--tone)' }}>{note}</p>
        </div>
      )}
      <div className="overflow-x-auto rounded-xl border rule">
        <table className="grid-table stack"><thead><tr>{cols.map((c) => <th key={c.key ?? c.name} className={cx(right(c.kind) && 'r')}>{c.label}</th>)}</tr></thead>
          <tbody>{value.map((r, i) => (
            <tr key={r.id ?? i}>{cols.map((c) => c.key
              ? <td key={c.key} data-l={c.label} className={cx(right(c.kind) && 'r', c.key === 'name' && 'min-w-[150px] font-medium')}>{text(r[c.key], c.kind) || '-'}</td>
              : <td key={c.name} data-l={c.label} style={{ minWidth: c.kind === 'number' ? 84 : 128 }}><Control small f={c} id={`${f.name}-${i}-${c.name}`} value={r[c.name]} onChange={(v) => set(i, c.name, v)} aria={`${c.label}, ${r.name}`} /></td>)}</tr>
          ))}</tbody></table>
      </div>
    </div>
  )
}

function Control({ f, value, onChange, id, invalid, small, aria }: { f: FieldDef; value: any; onChange: (v: any) => void; id: string; invalid?: boolean; small?: boolean; aria?: string }) {
  const p = { id, 'aria-invalid': invalid || undefined, 'aria-label': aria, className: cx('input', small && 'input-sm') }
  switch (f.pick ? 'pick' : f.kind) {
    case 'pick': return <Picker kind={f.pick!} value={value} onChange={onChange} id={id} invalid={invalid} small={small} placeholder={f.placeholder} />
    case 'textarea': return <textarea {...p} value={value ?? ''} onChange={(e) => onChange(e.target.value)} placeholder={f.placeholder} />
    case 'select': return <select {...p} value={value ?? ''} onChange={(e) => { const o = f.options?.find((x) => String(x.value) === e.target.value); onChange(o ? o.value : null) }}><option value="">{f.required ? 'Choose' : 'None'}</option>{f.options?.map((o) => <option key={String(o.value)} value={String(o.value)}>{o.label}</option>)}</select>
    case 'multi': return <div className="grid max-h-56 gap-1 overflow-auto rounded-xl border p-2 rule">{f.options?.map((o) => { const on = (value ?? []).includes(o.value); return <label key={o.value} className="flex cursor-pointer items-center gap-3 rounded-lg px-2 py-1.5 hover:bg-(--mute-bg)"><input type="checkbox" className="size-4 accent-(--line)" checked={on} onChange={() => onChange(on ? value.filter((x: any) => x !== o.value) : [...(value ?? []), o.value])} /><span className="flex-1">{o.label}</span><span className="faint text-[12.5px]">{o.hint}</span></label> })}</div>
    case 'bool': return <button type="button" role="switch" id={id} aria-checked={!!value} aria-label={aria} onClick={() => onChange(!value)} className="relative h-7 w-12 rounded-full transition-colors" style={{ background: value ? 'var(--line)' : 'var(--rule-strong)' }}><span className="absolute top-1 left-1 size-5 rounded-full bg-white shadow transition-transform duration-300" style={{ transform: value ? 'translateX(20px)' : 'none', transitionTimingFunction: 'var(--ease)' }} /></button>
    case 'tags': return <TagInput id={id} small={small} value={Array.isArray(value) ? value : []} onChange={onChange} />
    case 'photo': return <input id={id} type="file" accept="image/jpeg,image/png,image/webp" className="input" onChange={(e) => onChange(e.target.files?.[0] ?? null)} />
    case 'file': return <input id={id} type="file" accept={f.accept ?? '.xlsx,.csv'} className="input" onChange={(e) => onChange(e.target.files?.[0] ?? null)} />
    case 'number': return <input {...p} type="number" inputMode="decimal" step={f.step ?? 'any'} min={f.min ?? 0} value={value ?? ''} onChange={(e) => onChange(e.target.value === '' ? null : Number(e.target.value))} onWheel={(e) => e.currentTarget.blur()} />
    default: return <input {...p} type={{ date: 'date', datetime: 'datetime-local', email: 'email', password: 'password' }[f.kind ?? ''] ?? 'text'} value={value ?? ''} min={f.min} placeholder={f.placeholder} onChange={(e) => onChange(e.target.value)} />
  }
}

/** Short list of products with a quantity, for transfers and adjustments. */
function ProductRows({ f, value, onChange }: { f: FieldDef; value: any[]; onChange: (v: any[]) => void }) {
  const set = (i: number, p: any) => onChange(value.map((r, n) => (n === i ? { ...r, ...p } : r)))
  return (
    <div className="grid gap-2">
      {value.map((r, i) => <div key={i} className="flex gap-2"><div className="flex-1"><Picker kind="product" value={r.product_id} onChange={(v) => set(i, { product_id: v })} /></div><input className="input !w-24" type="number" min={0} step="any" placeholder="Quantity" aria-label="Quantity" title="Quantity" value={r.qty ?? ''} onChange={(e) => set(i, { qty: e.target.value === '' ? null : Number(e.target.value) })} />{f.units && <input className="input !w-24" placeholder="Unit" aria-label="Another unit" title="Leave empty for the product's own unit" value={r.unit ?? ''} onChange={(e) => set(i, { unit: e.target.value || null })} />}{f.scan && <input className="input !w-24" type="number" min={0} step="any" placeholder={f.placeholder ?? 'Unit cost'} aria-label="Unit cost, for stock added" title="Unit cost, for stock added" value={r.unit_cost ?? ''} onChange={(e) => set(i, { unit_cost: e.target.value === '' ? null : Number(e.target.value) })} />}<button type="button" className="icon-btn" onClick={() => onChange(value.length > 1 ? value.filter((_, n) => n !== i) : [{}])} aria-label="Remove this line"><X size={16} /></button></div>)}
      <button type="button" className="linkish justify-self-start" onClick={() => onChange([...value, {}])}>Add another product</button>
    </div>
  )
}

/** A table the person fills line by line: voucher lines, materials, slabs. */
function RowsEditor({ f, value, onChange, small }: { f: FieldDef; value: any[]; onChange: (v: any[]) => void; small?: boolean }) {
  const cols: FieldDef[] = f.columns!, set = (i: number, k: string, v: any) => onChange(value.map((r, n) => (n === i ? { ...r, [k]: v } : r)))
  return (
    <div className="grid gap-2.5">
      {value.map((r, i) => <div key={i} className="flex items-end gap-2 rounded-xl p-2.5" style={{ background: 'var(--sunk)' }}><div className="grid flex-1 gap-2" style={{ gridTemplateColumns: `repeat(auto-fit, minmax(${small ? 90 : 104}px, 1fr))` }}>{cols.map((c) => <label key={c.name} className={cx('grid min-w-0 content-end gap-1', (c.pick || c.kind === 'text') && 'col-span-2')}><span className="label !text-[12.5px]">{c.label}</span><Control small f={c} id={`${f.name}-${i}-${c.name}`} value={r[c.name]} onChange={(v) => set(i, c.name, v)} aria={`${c.label}, line ${i + 1}`} /></label>)}</div><button type="button" className="icon-btn shrink-0" onClick={() => onChange(value.length > 1 ? value.filter((_, n) => n !== i) : [{}])} aria-label={`Remove line ${i + 1}`}><X size={16} /></button></div>)}
      <button type="button" className="linkish justify-self-start" onClick={() => onChange([...value, {}])}>Add a line</button>
    </div>
  )
}

export function Field({ f, value, onChange, error }: { f: FieldDef; value: any; onChange: (v: any) => void; error?: string }) {
  const id = useId()
  if (f.kind === 'lines') return <div className="col-span-2"><p className="label mb-1.5">{f.label}</p><LinesEditor f={f} value={value} onChange={onChange} />{error && <p className="mt-1 text-[13px]" style={{ color: 'var(--bad)' }}>{error}</p>}</div>
  if (f.kind === 'products') return <div className="col-span-2"><p className="label mb-1.5">{f.label}</p><ProductRows f={f} value={value} onChange={onChange} />{error && <p className="mt-1 text-[13px]" style={{ color: 'var(--bad)' }}>{error}</p>}</div>
  if (f.kind === 'rows') return <div className="col-span-2"><p className="label mb-1.5">{f.label}</p><RowsEditor f={f} value={value?.length ? value : [{}]} onChange={onChange} />{error && <p className="mt-1 text-[13px]" style={{ color: 'var(--bad)' }}>{error}</p>}</div>
  return (
    <div className={f.half ? 'col-span-2 sm:col-span-1' : 'col-span-2'}>
      <label htmlFor={id} className="label mb-1.5 block">{f.label}{!f.required && f.kind !== 'bool' && <span className="faint font-normal"> (optional)</span>}</label>
      <Control f={f} id={id} value={value} onChange={onChange} invalid={!!error} />
      {error ? <p className="mt-1 text-[13px] font-medium" style={{ color: 'var(--bad)' }} role="alert">{error}</p> : f.hint && <p className="faint mt-1 text-[13px]">{f.hint}</p>}
    </div>
  )
}

const start = (fields: FieldDef[], initial?: any) => Object.fromEntries(fields.map((f) => [f.name, initial?.[f.name] ?? (f.kind === 'lines' ? f.rows : f.value) ?? (f.kind === 'bool' ? false : f.kind === 'multi' || f.kind === 'tags' ? [] : null)]))
/** What the API expects: empty text becomes null, local times get a zone, line rows keep only their id and the edited columns. */
export function pack(fields: FieldDef[], v: any) {
  const clean = (f: FieldDef, x: any): any => {
    if (f.kind === 'lines') return x.map((r: any) => ({ [f.key ?? 'id']: r.id, ...Object.fromEntries(f.columns!.filter((c) => c.name).map((c) => [c.name, c.kind === 'number' ? (r[c.name] ?? (c.name === 'counted' ? null : 0)) : clean(c, r[c.name])])) }))
    if (f.kind === 'rows') return (x ?? []).filter((r: any) => Object.values(r).some((y) => y !== null && y !== undefined && y !== '' && y !== false))
    if (f.kind === 'products') return x.filter((r: any) => r.product_id && r.qty)
    if (f.kind === 'datetime') return x ? new Date(x).toISOString() : null
    if (f.kind === 'tags') return x ?? []
    return x === '' ? null : x
  }
  return Object.fromEntries(fields.filter((f) => !f.show || f.show(v)).map((f) => [f.name, clean(f, v[f.name])]))
}

/** Any form in a side sheet: fields in, values out. Server messages land beside the field they are about. */
export function FormSheet({ open, onClose, title, sub, fields, initial, submit, label = 'Save', danger, children }: { open: boolean; onClose: () => void; title: string; sub?: ReactNode; fields: FieldDef[]; initial?: any; submit: (v: any, raw: any) => Promise<any>; label?: string; danger?: boolean; children?: (v: any, set: (p: any) => void) => ReactNode }) {
  const [v, set] = useState<any>(() => start(fields, initial)), [err, setErr] = useState<Record<string, string>>({}), [busy, setBusy] = useState(false), [top, setTop] = useState(''), toast = useToast(), form = useId()
  useEffect(() => { if (open) { set(start(fields, initial)); setErr({}); setTop('') } }, [open]) // eslint-disable-line
  const wide = fields.some((f) => f.kind === 'lines' || f.kind === 'products' || f.kind === 'rows')
  const send = async (e: React.FormEvent) => {
    e.preventDefault()
    const miss = Object.fromEntries(fields.filter((f) => f.required && (!f.show || f.show(v)) && (v[f.name] === null || v[f.name] === '' || v[f.name]?.length === 0)).map((f) => [f.name, 'This is needed.']))
    setErr(miss); setTop('')
    if (Object.keys(miss).length) return
    setBusy(true)
    try { const r = await submit(pack(fields, v), v); if (r?.message) toast(r.message); onClose() } catch (x) { setErr(x instanceof ApiError ? Object.fromEntries(Object.entries(x.data?.fields ?? {}).map(([k, m]) => [k.split('.')[0], String(m)])) : {}); setTop(problem(x)) } finally { setBusy(false) }
  }
  return (
    <Sheet open={open} onClose={onClose} title={title} sub={sub} wide={wide} footer={<><Btn tone="ghost" onClick={onClose}>Cancel</Btn><button form={form} type="submit" className={cx('btn', danger ? 'btn-danger' : 'btn-primary')} disabled={busy} data-state={busy ? 'loading' : ''}>{busy ? 'Working' : label}</button></>}>
      <form id={form} onSubmit={send} noValidate className="grid grid-cols-2 gap-x-4 gap-y-4 pt-2">
        {top && <p role="alert" className="col-span-2 rounded-xl px-4 py-3 font-medium" style={{ background: 'var(--bad-bg)', color: 'var(--bad)' }}>{top}</p>}
        {fields.filter((f) => !f.show || f.show(v)).map((f) => f.kind === 'place' ? <div key={f.name} className="col-span-2"><p className="label mb-1.5">{f.label}{!f.required && <span className="faint font-normal"> (optional)</span>}</p><Suspense fallback={<div className="h-[260px] rounded-xl" style={{ background: 'var(--sunk)' }} />}><PlacePicker lat={v.lat ?? null} lng={v.lng ?? null} onChange={(p) => set((o: any) => ({ ...o, ...p }))} /></Suspense></div> : <Field key={f.name} f={f} value={v[f.name]} error={err[f.name]} onChange={(x) => { set((o: any) => ({ ...o, [f.name]: x })); if (err[f.name]) setErr(({ [f.name]: _, ...r }) => r) }} />)}
        {children && <div className="col-span-2">{children(v, (p) => set((o: any) => ({ ...o, ...p })))}</div>}
      </form>
    </Sheet>
  )
}

export function useForm<T extends object>(first: T) { const [v, set] = useState<T>(first); return [v, (p: Partial<T>) => set((o) => ({ ...o, ...p })), set] as const }
export const useDebounced = <T,>(v: T, ms = 260) => { const [d, set] = useState(v); useEffect(() => { const t = setTimeout(() => set(v), ms); return () => clearTimeout(t) }, [v, ms]); return d }
export const today = () => iso()
export const Stat = ({ label, children }: { label: string; children: ReactNode }) => <div><p className="label">{label}</p><p className="num text-[17px] font-bold">{children}</p></div>
export { qty, Tag, useMemo }
