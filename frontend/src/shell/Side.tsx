import { Waves } from '@/ui/waves'
import { useQuery } from '@tanstack/react-query'
import { ArrowLeft, ChevronDown } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { api } from '@/lib/api'
import { DOORS } from '@/lib/doors'
import { useRegisters } from '@/lib/own'
import { useSession } from '@/lib/session'
import { Icon } from '@/ui/icons'
import { Mark } from '@/ui/logo'
import { DEALER, PORTAL, SHARED, SPACES } from './nav'
import { DESKS, slug, type Entry, type Section } from './sections'

const REPORTS = SHARED.find((x) => x.to === '/app/reports')!.need!
/** What a page needs. An address that is not named here is checked by its register or report. */
const NEED: Record<string, string[] | undefined> = {
  ...Object.fromEntries([...SPACES, PORTAL, DEALER].flatMap((s) => s.groups.flatMap((g) => g[1])).concat(SHARED).map((x) => [x.to, x.need])),
  ...Object.fromEntries(DOORS.map((d) => [d.home, [d.need]])),
  '/app/sales/quotations/new/edit': ['quotation.edit'], '/app/sales/estimates/new/edit': ['quotation.edit'], '/app/sales/orders/new/edit': ['order.edit'], '/app/purchase/orders/new/edit': ['po.edit'], '/app/purchase/requisitions/new/edit': ['pr.edit'], '/app/accounts/receive': ['receipt.post'], '/app/accounts/invoices/new': ['invoice.post'], '/app/purchase/grn': ['po.view'], '/app/inventory/receive': ['grn.edit', 'po.view'], '/supplier/invoices/new': ['portal.money'],
}

/** The sections of one dashboard, with only what this person may open. */
export function useSections(key: string): Section[] {
  const { me, can } = useSession(), regs = useRegisters(), d = DESKS[key], inApp = !!d?.home.startsWith('/app')
  const { data } = useQuery({ queryKey: ['static', 'reports', me?.id], queryFn: () => api('/reports'), enabled: inApp && can(...REPORTS), retry: false }), reports: { key: string }[] | undefined = data?.items
  return useMemo(() => {
    if (!d) return []
    const may = (x: Entry) => {
      const [path, q] = x.to.split('?'), kind = path.startsWith('/app/m/') && path.slice(7)
      if (kind) return regs.some((r) => r.key === kind)
      if (path === '/app/reports') return !!reports?.some((r) => r.key === new URLSearchParams(q).get('key'))
      return !NEED[path]?.length || can(...NEED[path]!)
    }
    const out = d.sections.map((s) => ({ ...s, items: s.items.filter(may) })).filter((s) => s.items.length)
    // A record list that is made later and is not in a section yet still has its place.
    const named = new Set(d.sections.flatMap((s) => s.items.map((i) => i.to.split('?')[0]))), left = regs.filter((r) => r.area === key && r.full && !named.has(`/app/m/${r.key}`))
    return left.length ? [...out, { slug: 'other-records', label: 'Other records', icon: 'folder', items: left.map((r) => ({ slug: slug(r.many), label: r.many, to: `/app/m/${r.key}` })) }] : out
  }, [d, regs, reports, me]) // eslint-disable-line
}

/** The item the open page belongs to: same address, and every filter of the item is on. */
function match(sections: Section[], path: string, search: string, last: string) {
  const now = new URLSearchParams(search); let best = '', most = -1
  for (const s of sections) for (const x of s.items) {
    const [p, q] = x.to.split('?'); if (p !== path) continue
    const want = [...new URLSearchParams(q)]; if (!want.every(([k, v]) => now.get(k) === v)) continue
    const id = `${s.slug}/${x.slug}`, n = want.length * 2 + (id === last ? 1 : 0)
    if (n > most) { most = n; best = id }
  }
  return best
}

export function Side({ desk, who, up, picked }: { desk: string; who: string; up?: { to: string; label: string } | null; picked: () => void }) {
  const sections = useSections(desk), at = useLocation(), store = `side:${desk}`, [last, setLast] = useState(() => sessionStorage.getItem(store) ?? ''), on = match(sections, at.pathname, at.search, last)
  const [open, setOpen] = useState((on || last).split('/')[0] || sections[0]?.slug), box = useRef<HTMLElement>(null)
  // The section of the page that is open stays open. A page that no item names, such as one order, leaves the sidebar as it is.
  useEffect(() => { if (on) setOpen(on.split('/')[0]); else setOpen((o) => o || last.split('/')[0] || sections[0]?.slug) }, [on, store, sections.length]) // eslint-disable-line
  useEffect(() => { box.current?.querySelector('[aria-current]')?.scrollIntoView({ block: 'nearest' }) }, [open, on])
  return (
    <div className="relative h-full overflow-hidden" style={{ background: 'var(--side)' }}><Waves className="!h-[26%]" /><nav ref={box} aria-label={DESKS[desk]?.name} className="relative z-[1] flex h-full w-[272px] flex-col overflow-y-auto px-3 py-4 no-bar" style={{ color: 'var(--on-side)' }}>
      {up && <Link to={up.to} onClick={picked} className="nav-item mb-1 text-[13.5px]"><span className="relative"><ArrowLeft size={16} /></span><span className="relative">{up.label}</span></Link>}
      <Link to={DESKS[desk]?.home ?? '/'} onClick={picked} className="mb-3 flex items-center gap-2.5 px-2"><Mark size={32} /><span className="min-w-0"><span className="display block text-[18px] leading-tight">{DESKS[desk]?.name}</span><span className="block truncate text-[13px] opacity-95">{who}</span></span></Link>
      {sections.map((s) => { const shown = s.slug === open; return (
        <div key={s.slug} className="mb-0.5">
          <button aria-expanded={shown} onClick={() => setOpen(shown ? 'none' : s.slug)} className="nav-item w-full text-left font-semibold"><span className="relative"><Icon name={s.icon} size={18} /></span><span className="relative flex-1">{s.label}</span><ChevronDown size={16} className="relative transition-transform" style={{ transform: shown ? 'rotate(180deg)' : undefined }} /></button>
          {shown && <ul className="mb-2">{s.items.map((x) => { const id = `${s.slug}/${x.slug}`, here = id === on; return (
            <li key={x.slug}><Link to={x.to} aria-current={here ? 'page' : undefined} onClick={() => { sessionStorage.setItem(store, id); setLast(id); picked() }} className={`nav-item side-item ${here ? 'active' : ''}`}><span className="relative">{x.label}</span></Link></li>) })}</ul>}
        </div>) })}
    </nav></div>
  )
}
