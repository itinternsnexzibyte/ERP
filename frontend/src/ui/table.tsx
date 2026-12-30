import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { AnimatePresence, motion } from 'motion/react'
import { ArrowDown, ArrowUp, Check, ChevronLeft, ChevronRight, Download, ListFilter, MessageCircle, Minus, Search, X } from 'lucide-react'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { api, download, qs } from '@/lib/api'
import { day, iso, money, qty, right, text, words, type Col, type Row } from '@/lib/format'
import { Btn, cx, Empty, Failed, Loading, Person, Tag } from './kit'

export function Cell({ v, kind, done }: { v: any; kind: string; done?: boolean }) {
  if (kind === 'person') return <Person name={v} />
  if (v === null || v === undefined || v === '') return <span className="faint">-</span>
  if (kind === 'due') { const n = Math.round((Date.parse(v) - Date.parse(iso())) / 864e5); return <span className="font-medium whitespace-nowrap" title={day(v)} style={done ? undefined : { color: n < 0 ? 'var(--bad)' : n === 0 ? 'var(--warn)' : undefined }}>{done ? day(v) : n === 0 ? 'Today' : n > 0 ? `In ${n} ${n === 1 ? 'day' : 'days'}` : `${-n} ${n === -1 ? 'day' : 'days'} ago`}</span> }
  if (kind === 'talk') return <span className="inline-flex items-center gap-1.5" title={`${v} messages`}><MessageCircle size={16} />{v}</span>
  if (kind === 'photo') return <img src={`/api/products/${v}`} alt="" loading="lazy" className="size-14 max-w-none rounded-lg bg-white object-contain p-0.5" />
  if (kind === 'status') return <Tag v={v} />
  if (kind === 'bool') return v ? <Check size={17} style={{ color: 'var(--good)' }} aria-label="Yes" /> : <Minus size={16} className="faint" aria-label="No" />
  if (kind === 'changes') return <span className="soft line-clamp-2 max-w-[420px] text-[13px]">{Object.entries(v).slice(0, 5).map(([k, x]: any) => `${words(k)}: ${Array.isArray(x) ? `${x[0] ?? 'empty'} to ${x[1] ?? 'empty'}` : typeof x === 'object' ? JSON.stringify(x) : x}`).join(', ')}</span>
  if (kind.startsWith('doc:')) return <span className="font-bold whitespace-nowrap">{v}</span>
  if (kind === 'date' || kind === 'datetime') return <span className="whitespace-nowrap">{text(v, kind)}</span>
  if (right(kind)) return <span className="num whitespace-nowrap">{text(v, kind)}</span>
  return <>{String(v)}</>
}
const blank = (v: any) => v === null || v === undefined || v === ''

/** True for a click on the row itself. A window opened from the row sits outside it on the page, yet React passes its clicks on to the row. */
const onRowItself = (e: { target: EventTarget; currentTarget: HTMLElement }) => e.currentTarget.contains(e.target as Node) && !(e.target as HTMLElement).closest('button,a,input,select,textarea,label')

/** Plain table for lines and panels that are already loaded. */
export function Rows({ columns, rows, onRow, empty = 'Nothing here yet.', action, max }: { columns: Col[]; rows: Row[]; onRow?: (r: Row) => void; empty?: string; action?: (r: Row) => ReactNode; max?: number }) {
  if (!rows.length) return <p className="soft px-[18px] py-5">{empty}</p>
  return (
    <div className="overflow-auto" style={{ maxHeight: max }}>
      <table className="grid-table stack">
        <thead><tr>{columns.map((c) => <th key={c.key} className={cx(right(c.kind) && 'r')}>{c.label}</th>)}{action && <th />}</tr></thead>
        <tbody>{rows.map((r, i) => <tr key={r.id ?? i} className={cx(onRow && 'click')} onClick={onRow && ((e) => { if (onRowItself(e)) onRow(r) })}>{columns.map((c) => <td key={c.key} data-l={c.label} className={cx(right(c.kind) && 'r', blank(r[c.key]) && 'blank', c.kind === 'text' && c.key !== 'sku' && String(r[c.key] ?? '').length > 14 && 'min-w-[130px] !whitespace-normal')}><Cell v={r[c.key]} kind={c.kind} done={r.payment === 'paid'} /></td>)}{action && <td className="r">{action(r)}</td>}</tr>)}</tbody>
      </table>
    </div>
  )
}

export interface Filter { key: string; label: string; options?: { value: any; label: string }[]; kind?: 'flag' | 'select' | 'text' }

/** Every list screen. Filters live in the address bar, so a dashboard figure opens exactly the records behind it. */
export function DataTable({ api: path, filters = [], open, rowActions, dates, selectable, empty, compact, extra }: { api: string; filters?: Filter[]; open?: (r: Row) => string | null | void; rowActions?: (r: Row) => ReactNode; dates?: boolean; selectable?: (rows: Row[], clear: () => void) => ReactNode; empty?: ReactNode; compact?: boolean; extra?: Row }) {
  const [sp, setSp] = useSearchParams(), nav = useNavigate(), [term, setTerm] = useState(sp.get('search') ?? ''), [picked, setPicked] = useState<Map<any, Row>>(new Map()), [more, setMore] = useState(false), first = useRef(true)
  const params: Row = { ...Object.fromEntries(sp), ...extra }
  const { data, error, refetch, isFetching, isPlaceholderData } = useQuery({ queryKey: ['list', path, params], queryFn: () => api(path + qs(params)), placeholderData: keepPreviousData })
  const put = (o: Row) => setSp((p) => { const n = new URLSearchParams(p); n.delete('page'); for (const [k, v] of Object.entries(o)) v === '' || v === null || v === undefined ? n.delete(k) : n.set(k, String(v)); return n }, { replace: true })
  useEffect(() => { if (first.current) { first.current = false; return } const t = setTimeout(() => put({ search: term }), 280); return () => clearTimeout(t) }, [term]) // eslint-disable-line
  const sort = sp.get('sort') ?? '', page = Number(sp.get('page') ?? 1), cols: Col[] = data?.columns ?? [], items: Row[] = data?.items ?? []
  const active = [...sp.entries()].filter(([k]) => !['page', 'size', 'sort', 'search', 'x', 'tab', 'new'].includes(k))
  const name = (k: string, v: string) => { const f = filters.find((x) => x.key === k); if (f?.kind === 'flag') return f.label; if (f) return `${f.label}: ${v.split(',').map((x) => f.options?.find((o) => String(o.value) === x)?.label ?? words(x)).join(', ')}`; return `${{ from: 'From', to: 'To' }[k] ?? words(k.replace(/_id$/, ''))}${v === '1' ? '' : `: ${words(v)}`}` }
  const pages = Math.max(1, Math.ceil((data?.total ?? 0) / (data?.size ?? 25)))
  return (
    <div className="card relative overflow-hidden">
      <div className="no-print flex flex-wrap items-center gap-2 p-3">
        <div className="relative w-full sm:w-72"><Search size={16} className="faint absolute top-1/2 left-3 -translate-y-1/2" /><input className="input !pl-9" type="search" placeholder={`Search ${(data?.title ?? 'this list').toLowerCase()}`} aria-label="Search this list" value={term} onChange={(e) => setTerm(e.target.value)} /></div>
        {(filters.length > 0 || dates) && <Btn onClick={() => setMore(!more)} aria-expanded={more}><ListFilter size={16} />Filters{active.length > 0 && <span className="num grid size-5 place-items-center rounded-full text-[12px] text-(--on-line)" style={{ background: 'var(--line)' }}>{active.length}</span>}</Btn>}
        <span className="flex-1" />
        {data && <span className="soft num text-[13.5px]">{qty(data.total)} {data.total === 1 ? 'record' : 'records'}</span>}
        <details className="group relative" onBlur={(e) => !e.currentTarget.contains(e.relatedTarget as Node) && (e.currentTarget.open = false)}>
          <summary className="btn btn-icon list-none" aria-label="Download this list" title="Download this list"><Download size={16} /></summary>
          <div className="card absolute right-0 z-20 mt-2 w-52 p-1.5" style={{ boxShadow: 'var(--shadow-lg)', background: 'var(--raise)' }}>{[['xlsx', 'Excel workbook'], ['csv', 'CSV file'], ['pdf', 'PDF to print']].map(([k, l]) => <button key={k} className="block w-full rounded-lg px-3 py-2 text-left font-medium hover:bg-(--mute-bg)" onClick={(e) => { (e.currentTarget.closest('details') as HTMLDetailsElement).open = false; download(path + qs({ ...params, export: k, page: undefined })) }}>{l}</button>)}</div>
        </details>
      </div>
      <AnimatePresence initial={false}>
        {more && (
          <motion.div initial={{ height: 0, opacity: 0 }} animate={{ height: 'auto', opacity: 1 }} exit={{ height: 0, opacity: 0 }} className="no-print overflow-hidden">
            <div className="flex flex-wrap items-end gap-3 border-t px-3 py-3 rule">
              {filters.map((f) => f.kind === 'flag'
                ? <button key={f.key} className="btn btn-sm" aria-pressed={!!sp.get(f.key)} onClick={() => put({ [f.key]: sp.get(f.key) ? '' : 1 })} style={sp.get(f.key) ? { background: 'var(--line)', color: 'var(--on-line)' } : undefined}>{f.label}</button>
                : f.kind === 'text' ? <label key={f.key} className="grid gap-1"><span className="label">{f.label}</span><input key={sp.get(f.key) ?? ''} className="input input-sm !w-40" defaultValue={sp.get(f.key) ?? ''} onBlur={(e) => e.target.value.trim() !== (sp.get(f.key) ?? '') && put({ [f.key]: e.target.value.trim() })} onKeyDown={(e) => e.key === 'Enter' && e.currentTarget.blur()} /></label>
                : <label key={f.key} className="grid gap-1"><span className="label">{f.label}</span><select className="input input-sm !w-44" value={sp.get(f.key) ?? ''} onChange={(e) => put({ [f.key]: e.target.value })}><option value="">All</option>{sp.get(f.key)?.includes(',') && <option value={sp.get(f.key)!}>Several</option>}{f.options?.map((o) => <option key={String(o.value)} value={String(o.value)}>{o.label}</option>)}</select></label>)}
              {dates && ['from', 'to'].map((k) => <label key={k} className="grid gap-1"><span className="label">{k === 'from' ? 'From' : 'To'}</span><input type="date" className="input input-sm" value={sp.get(k) ?? ''} onChange={(e) => put({ [k]: e.target.value })} /></label>)}
            </div>
          </motion.div>
        )}
      </AnimatePresence>
      {active.length > 0 && <div className="no-print flex flex-wrap items-center gap-2 px-3 pb-3">{active.map(([k, v]) => <button key={k} className="tag tag-info !pr-2 before:hidden" onClick={() => put({ [k]: '' })}>{name(k, v)}<X size={13} aria-label="Remove filter" /></button>)}<button className="linkish text-[13px]" onClick={() => put(Object.fromEntries(active.map(([k]) => [k, ''])))}>Clear all</button></div>}
      {error && !data ? <Failed error={error} retry={refetch} /> : !data ? <Loading rows={8} /> : !items.length ? (
        <div className="border-t rule">{empty && !active.length && !term ? empty : <Empty title={active.length || term ? 'Nothing matches' : 'Nothing here yet'}>{active.length || term ? 'Try a wider search or remove a filter.' : 'New records appear here on their own.'}</Empty>}</div>
      ) : (
        <div className="overflow-auto border-t rule" style={{ maxHeight: compact ? 420 : 'max(420px, calc(100dvh - 290px))', opacity: isPlaceholderData ? 0.55 : 1, transition: 'opacity .2s' }}>
          <table className="grid-table stack">
            <thead><tr>
              {selectable && <th className="w-10"><input type="checkbox" className="size-4 accent-(--line)" aria-label="Select every row on this page" checked={items.every((r) => picked.has(r.id))} onChange={(e) => setPicked(e.target.checked ? new Map([...picked, ...items.map((r) => [r.id, r] as const)]) : new Map())} /></th>}
              {cols.map((c) => { const on = sort.replace('-', '') === c.key; return <th key={c.key} className={cx(right(c.kind) && 'r')} aria-sort={on ? (sort[0] === '-' ? 'descending' : 'ascending') : undefined}><button className="inline-flex items-center gap-1 hover:text-(--ink)" onClick={() => put({ sort: on && sort[0] === '-' ? c.key : `-${c.key}` })}>{c.label}{on && (sort[0] === '-' ? <ArrowDown size={13} /> : <ArrowUp size={13} />)}</button></th> })}
              {rowActions && <th className="sticky right-0" style={{ background: 'var(--card)' }}><span className="sr-only">Actions</span></th>}
            </tr></thead>
            <tbody>{items.map((r) => {
              const to = open?.(r)
              return (
                <tr key={r.id} className={to ? "click" : undefined} onClick={to ? (e) => { if (onRowItself(e)) (e.ctrlKey || e.metaKey) ? window.open(to) : nav(to) } : undefined} tabIndex={to ? 0 : undefined} onKeyDown={to ? (e) => e.key === 'Enter' && e.target === e.currentTarget && nav(to) : undefined}>
                  {selectable && <td data-l="Select"><input type="checkbox" className="size-4 accent-(--line)" aria-label="Select this row" checked={picked.has(r.id)} onChange={() => { const n = new Map(picked); n.has(r.id) ? n.delete(r.id) : n.set(r.id, r); setPicked(n) }} /></td>}
                  {cols.map((c) => <td key={c.key} data-l={c.label} className={cx(right(c.kind) && 'r', blank(r[c.key]) && 'blank', c.kind === 'text' && 'max-w-[300px] sm:truncate')} title={c.kind === 'text' && String(r[c.key] ?? '').length > 38 ? r[c.key] : undefined}><Cell v={r[c.key]} kind={c.kind} done={r.payment === 'paid'} /></td>)}
                  {rowActions && <td className="r sticky right-0 whitespace-nowrap" style={{ background: 'var(--card)' }}>{rowActions(r)}</td>}
                </tr>
              )
            })}</tbody>
          </table>
        </div>
      )}
      {data && items.length > 0 && (
        <footer className="flex flex-wrap items-center gap-x-5 gap-y-2 border-t px-4 py-2.5 text-[13.5px] rule">
          {Object.entries(data.totals ?? {}).map(([k, v]: any) => { const c = cols.find((x) => x.key === k); return c && <span key={k} className="soft">{c.label} <b className="num" style={{ color: 'var(--ink)' }}>{c.kind === 'money' ? money(v) : qty(v)}</b></span> })}
          <span className="flex-1" />
          {pages > 1 && <span className="no-print flex items-center gap-1"><button className="icon-btn !size-8" disabled={page <= 1} style={page <= 1 ? { opacity: 0.35 } : undefined} onClick={() => setSp((p) => { p.set('page', String(page - 1)); return p })} aria-label="Previous page"><ChevronLeft size={18} /></button><span className="num">{page} of {pages}</span><button className="icon-btn !size-8" disabled={page >= pages} style={page >= pages ? { opacity: 0.35 } : undefined} onClick={() => setSp((p) => { p.set('page', String(page + 1)); return p })} aria-label="Next page"><ChevronRight size={18} /></button></span>}
        </footer>
      )}
      {isFetching && data && <motion.span className="absolute inset-x-0 top-0 h-[3px] origin-left" style={{ background: 'var(--line)' }} initial={{ scaleX: 0 }} animate={{ scaleX: 1 }} transition={{ duration: 0.7 }} />}
      <AnimatePresence>{selectable && picked.size > 0 && <motion.div initial={{ y: 80 }} animate={{ y: 0 }} exit={{ y: 80 }} transition={{ type: 'spring', stiffness: 400, damping: 32 }} className="sticky bottom-0 z-10 flex flex-wrap items-center gap-3 px-4 py-3 text-(--on-deep)" style={{ background: 'var(--deep)' }}><b className="num">{picked.size} selected</b><button className="underline opacity-80" onClick={() => setPicked(new Map())}>Clear</button><span className="flex-1" />{selectable([...picked.values()], () => setPicked(new Map()))}</motion.div>}</AnimatePresence>
    </div>
  )
}
