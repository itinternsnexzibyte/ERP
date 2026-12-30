import { useQuery, useQueryClient } from '@tanstack/react-query'
import { AnimatePresence, motion } from 'motion/react'
import { Bell, ChevronsUpDown, LogOut, Menu, Moon, Search, Sun, UserRound, X } from 'lucide-react'
import { Suspense, useEffect, useRef, useState } from 'react'
import { Navigate, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { api, qs } from '@/lib/api'
import { ago } from '@/lib/format'
import { useMe, useSession } from '@/lib/session'
import { useDebounced } from '@/ui/form'
import { Icon } from '@/ui/icons'
import { Avatar, Loading, problem, useToast } from '@/ui/kit'
import { CoPowered, Mark } from '@/ui/logo'
import { useDesk } from '@/lib/own'
import { forget, waiting } from '@/lib/offline'
import { OfflineBar } from './Offline'
import { DEALER, PORTAL, SHARED, SHORT, spaceOf, type Item } from './nav'

export type Portal = 'supplier' | 'dealer'

const TAB: Record<string, string> = { '/app/sales/me': 'Home', '/app/sales/customers': 'Customer', '/app/mine': 'Attend', '/app/m/field_receipt': 'Collect', '/app/sales/orders/new/edit': 'Order', '/app/sales/share': 'Share', '/app/sales/targets': 'Targets' }

function useTheme() {
  const [t, set] = useState(document.documentElement.dataset.theme!)
  return [t, () => { const n = t === 'dark' ? 'light' : 'dark'; document.documentElement.dataset.theme = n; localStorage.setItem('theme', n); set(n) }] as const
}

/** Search everything the signed-in person may see, plus every screen. Ctrl K opens it. */
function Palette({ open, close, items }: { open: boolean; close: () => void; items: Item[] }) {
  const { own } = useDesk()
  const [q, setQ] = useState(''), term = useDebounced(q, 200), [hot, setHot] = useState(0), nav = useNavigate(), box = useRef<HTMLInputElement>(null), { me } = useSession()
  const { data } = useQuery({ queryKey: ['search', term], queryFn: () => api(`/search${qs({ q: term })}`), enabled: open && term.length > 1 && !me?.supplier_id && !me?.customer_id })
  useEffect(() => { if (open) { setQ(''); setHot(0); setTimeout(() => box.current?.focus(), 40) } }, [open])
  const screens = items.filter((x) => !q || x.label.toLowerCase().includes(q.toLowerCase())).slice(0, q ? 6 : 8).map((x) => ({ kind: 'Screen', title: x.label, sub: '', link: x.to, icon: x.icon }))
  const all = [...(q.length > 1 ? (data?.items ?? []).filter((x: any) => own(x.link)) : []), ...screens]
  const go = (l: string) => { close(); nav(l) }
  return (
    <AnimatePresence>
      {open && (
        <div className="fixed inset-0 z-[80] grid place-items-start justify-center px-3 pt-[11vh]">
          <motion.div className="absolute inset-0 bg-[#081f5c]/60" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={close} />
          <motion.div role="dialog" aria-modal="true" aria-label="Search" initial={{ opacity: 0, y: -26, scale: 0.96 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0, y: -14, scale: 0.97 }} transition={{ type: 'spring', stiffness: 420, damping: 32 }} className="relative w-[min(94vw,620px)] overflow-hidden rounded-3xl" style={{ background: 'var(--raise)', boxShadow: 'var(--shadow-lg)' }}>
            <div className="flex items-center gap-3 px-5"><Search size={20} className="faint" /><input ref={box} className="h-16 flex-1 bg-transparent text-[17px] outline-none" placeholder={me?.supplier_id || me?.customer_id ? 'Go to a screen' : 'Find a customer, order, product or screen'} aria-label="Search" value={q} onChange={(e) => { setQ(e.target.value); setHot(0) }}
              onKeyDown={(e) => { if (e.key === 'Escape') close(); if (e.key === 'ArrowDown') { e.preventDefault(); setHot((h) => Math.min(h + 1, all.length - 1)) } if (e.key === 'ArrowUp') { e.preventDefault(); setHot((h) => Math.max(h - 1, 0)) } if (e.key === 'Enter' && all[hot]) go(all[hot].link) }} /><span className="kbd">Esc</span></div>
            <ul className="max-h-[52vh] overflow-auto border-t p-2 rule">
              {all.map((x: any, i: number) => (
                <li key={x.link + x.title}><button onClick={() => go(x.link)} onPointerMove={() => setHot(i)} className="relative flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-left">
                  {i === hot && <motion.span layoutId="palette" className="absolute inset-0 rounded-xl" style={{ background: 'color-mix(in srgb, var(--line) 14%, transparent)' }} transition={{ duration: 0.16 }} />}
                  <span className="relative grid size-8 place-items-center rounded-lg" style={{ background: 'var(--mute-bg)' }}><Icon name={x.icon ?? { Customer: 'building', Product: 'package', Lead: 'user-plus', Supplier: 'truck' }[x.kind as string] ?? 'file-text'} size={16} /></span>
                  <span className="relative flex-1 truncate font-semibold">{x.title}<span className="soft ml-2 font-normal">{x.sub}</span></span><span className="faint relative text-[13px]">{x.kind}</span></button></li>
              ))}
              {!all.length && <li className="soft p-6 text-center">Nothing matches "{q}".</li>}
            </ul>
          </motion.div>
        </div>
      )}
    </AnimatePresence>
  )
}

function Bells({ portal }: { portal?: Portal }) {
  const me = useMe(), [open, set] = useState(false), nav = useNavigate(), client = useQueryClient(), box = useRef<HTMLDivElement>(null)
  const { data } = useQuery({ queryKey: ['notifications'], queryFn: () => api('/notifications') })
  useEffect(() => { const f = (e: PointerEvent) => !box.current?.contains(e.target as Node) && set(false); addEventListener('pointerdown', f); return () => removeEventListener('pointerdown', f) }, [])
  const read = (ids?: number[]) => api('/notifications/read', { ids: ids ?? null }).then(() => { client.invalidateQueries({ queryKey: ['notifications'] }); client.invalidateQueries({ queryKey: ['me'] }) })
  return (
    <div ref={box} className="relative">
      <button className="icon-btn relative" onClick={() => set(!open)} aria-label={`Notifications, ${me.unread} unread`} aria-expanded={open}>
        <motion.span key={me.unread} animate={me.unread ? { rotate: [0, -16, 13, -8, 0] } : undefined} transition={{ duration: 0.55 }}><Bell size={19} /></motion.span>
        {me.unread > 0 && <motion.span key={`n${me.unread}`} initial={{ scale: 0 }} animate={{ scale: 1 }} className="num absolute top-0.5 right-0 grid h-[18px] min-w-[18px] place-items-center rounded-full px-1 text-[11px] font-bold text-white" style={{ background: '#a32f2a' }}>{me.unread > 99 ? '99+' : me.unread}</motion.span>}
      </button>
      <AnimatePresence>
        {open && (
          <motion.div initial={{ opacity: 0, y: -8, scale: 0.97 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0, y: -6, scale: 0.98 }} transition={{ duration: 0.18 }} className="card fixed right-3 z-50 mt-2 w-[min(94vw,390px)] origin-top-right overflow-hidden sm:absolute sm:right-0" style={{ background: 'var(--raise)', boxShadow: 'var(--shadow-lg)' }}>
            <div className="panel-head pb-2"><h2 className="flex-1">Notifications</h2>{me.unread > 0 && <button className="linkish text-[13px]" onClick={() => read()}>Mark all as read</button>}</div>
            <ul className="max-h-[56vh] overflow-auto">{(data?.items ?? []).slice(0, 12).map((n: any) => <li key={n.id}><button className="flex w-full gap-3 px-4 py-3 text-left transition-colors hover:bg-(--mute-bg)" onClick={() => { if (!n.read_at) read([n.id]); set(false); if (n.link) nav(n.link) }}><span className="mt-1.5 size-2 shrink-0 rounded-full" style={{ background: n.read_at ? 'var(--rule-strong)' : { bad: 'var(--bad)', warn: 'var(--purchase)', good: 'var(--inventory)' }[n.tone as string] ?? 'var(--line)' }} /><span className="flex-1"><b className="block font-semibold">{n.title}</b><span className="soft block text-[13.5px]">{n.body}</span><span className="faint text-[12.5px]">{ago(n.at)}</span></span></button></li>)}{!data?.items?.length && <li className="soft px-5 py-8 text-center">You are up to date.</li>}</ul>
            <button className="linkish w-full border-t py-3 rule" onClick={() => { set(false); nav(`/${portal ?? 'app'}/notifications`) }}>See all</button>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  )
}

function Profile({ portal }: { portal?: Portal }) {
  const me = useMe(), [open, set] = useState(false), box = useRef<HTMLDivElement>(null), client = useQueryClient(), nav = useNavigate(), toast = useToast()
  useEffect(() => { const f = (e: PointerEvent) => !box.current?.contains(e.target as Node) && set(false); addEventListener('pointerdown', f); return () => removeEventListener('pointerdown', f) }, [])
  const out = async () => { const n = waiting(); if (n && !confirm(`${n} ${n === 1 ? 'piece' : 'pieces'} of your work still ${n === 1 ? 'waits' : 'wait'} on this phone. It is sent when you sign in here again. Sign out now?`)) return; try { await api('/auth/logout', {}) } catch (e: any) { if (!e.status) localStorage.setItem('leave', '1') } finally { await forget(); client.removeQueries({ predicate: (q) => q.queryKey[0] !== 'me' }); client.setQueryData(['me'], null); nav(portal ? `/enter/${portal}/login` : '/login') } }
  const move = async (id: number) => { try { await api(`/auth/company/${id}`, {}); client.removeQueries({ predicate: (q) => q.queryKey[0] !== 'me' }); nav('/app'); location.reload() } catch (e) { toast(problem(e), 'bad') } }
  return (
    <div ref={box} className="relative">
      <button onClick={() => set(!open)} className="flex items-center gap-2 rounded-full p-0.5 pr-2 transition-colors hover:bg-(--mute-bg)" aria-expanded={open} aria-label="Your account"><Avatar name={me.name} size={34} /><ChevronsUpDown size={14} className="faint hidden sm:block" /></button>
      <AnimatePresence>
        {open && (
          <motion.div initial={{ opacity: 0, y: -8, scale: 0.97 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0, y: -6 }} transition={{ duration: 0.18 }} className="card absolute right-0 z-50 mt-2 w-72 origin-top-right p-2" style={{ background: 'var(--raise)', boxShadow: 'var(--shadow-lg)' }}>
            <div className="flex items-center gap-3 px-3 py-2.5"><Avatar name={me.name} size={42} /><div><b className="block">{me.name}</b><span className="soft text-[13px]">{me.role}</span></div></div>
            {me.companies.length > 1 && <div className="border-t py-1 rule"><p className="label px-3 pt-2 pb-1">Company</p>{me.companies.map((c) => <button key={c.id} onClick={() => c.id !== me.company.id && move(c.id)} className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left hover:bg-(--mute-bg)"><span className="flex-1">{c.name}</span>{c.id === me.company.id && <Icon name="check" size={16} />}</button>)}</div>}
            <div className="border-t pt-1 rule"><button className="flex w-full items-center gap-3 rounded-lg px-3 py-2 text-left hover:bg-(--mute-bg)" onClick={() => { set(false); nav(`/${portal ?? 'app'}/account`) }}><UserRound size={17} />{portal ? 'Password' : 'Password and stand-in'}</button><button className="flex w-full items-center gap-3 rounded-lg px-3 py-2 text-left hover:bg-(--mute-bg)" onClick={out}><LogOut size={17} />Sign out</button></div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  )
}

export function Shell({ portal }: { portal?: Portal }) {
  const { can } = useSession(), me = useMe(), at = useLocation(), nav = useNavigate()
  const [theme, flip] = useTheme(), [menu, setMenu] = useState(false), [find, setFind] = useState(false), kept = useRef('')
  const ok = (n?: string[]) => !n || !n.length || can(...n)
  const { desk, spaces: mine, own } = useDesk(), shared = SHORT[desk] ? [] : SHARED.filter((x) => own(x.to)), spaces = portal ? [portal === 'dealer' ? DEALER : PORTAL] : mine
  const found = spaceOf(at.pathname)
  if (found && spaces.some((s) => s.key === found)) kept.current = found
  const homeKey = spaceOf(me.home) ?? spaces[0]?.key
  const line = kept.current || homeKey, space = spaces.find((s) => s.key === line) ?? spaces[0]
  // Field sales shares the Sales pages but keeps the colour of its own card.
  const wear = (k: string) => (k === 'sales' && desk === 'field' ? 'field' : k)
  // A page of another dashboard does not open here: it leads to this one's own version, or home.
  const here = at.pathname + at.search, to = portal ? here : own(here)
  useEffect(() => { setMenu(false) }, [at.pathname])
  useEffect(() => { const f = (e: KeyboardEvent) => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); setFind((x) => !x) } }; addEventListener('keydown', f); return () => removeEventListener('keydown', f) }, [])
  const everything = [...spaces.flatMap((s) => s.groups.flatMap((g) => g[1])), ...(portal ? [] : shared)].filter((x) => ok(x.need)).filter((x, n, a) => a.findIndex((y) => y.to === x.to) === n)

  const bar = !portal && desk === 'field' ? SHORT.field.items.filter((x) => x.to !== '/app/sales/targets') : null  // the field works on a phone: six screens stay under the thumb, targets are in the menu
  if (to !== here) return <Navigate to={to ?? me.home} replace />
  const link = (x: Item) => (
    <NavLink key={x.to} to={x.to} end={x.end} className="nav-item">
      <><span className="relative"><Icon name={x.icon} size={17} /></span><span className="relative flex-1">{x.label}</span>{x.badge && me.approvals > 0 && <span className="num relative rounded-full bg-white px-2 text-[12px] font-bold" style={{ color: '#081f5c' }}>{me.approvals}</span>}</>
    </NavLink>
  )
  const side = (
    <div className="flex h-full" data-line={wear(line)}>
      {spaces.length > 1 && (
        <div className="flex w-[66px] shrink-0 flex-col items-center gap-1 overflow-y-auto border-r py-4 no-bar rule" style={{ background: 'var(--raise)' }}>
          <button onClick={() => nav('/app')} className="mb-3 shrink-0" style={{ color: 'var(--tone)' }} aria-label="Home"><Mark size={34} /></button>
          {spaces.map((s) => { const on = s.key === line; const home = s.groups.flatMap((g) => g[1]).find((x) => ok(x.need))!.to
            return <button key={s.key} data-line={wear(s.key)} onClick={() => nav(home)} title={s.label} aria-label={s.label} aria-current={on || undefined} className="group relative grid size-10 shrink-0 place-items-center rounded-xl transition-colors hover:bg-(--deep)" style={on ? { background: 'var(--glass)', color: 'var(--on-line)' } : { color: 'var(--tone)' }}>
              <Icon name={s.icon} size={20} />
            </button> })}
        </div>
      )}
      <nav aria-label="Main" className="flex w-[236px] flex-1 flex-col overflow-y-auto px-3 py-4 no-bar" style={{ background: 'var(--side)', color: 'var(--on-side)' }}>
        <div className="mb-3 px-2"><span className="display block text-[18px]">{space?.label}</span><span className="block truncate text-[13px] opacity-95">{portal ? me.name : me.company.name}</span></div>
        <div>
            {space?.groups.map(([g, items]) => { const seen = items.filter((x) => ok(x.need)); return seen.length > 0 && <div key={g} className="mb-2.5">{g && <p className="px-3 pt-1.5 pb-1 text-[12.5px] font-semibold opacity-95">{g}</p>}{seen.map(link)}</div> })}
        </div>
        <div className="mt-auto border-t border-white/25 pt-3">{!portal && shared.filter((x) => ok(x.need)).map(link)}</div>
      </nav>
    </div>
  )
  return (
    <div className="flex h-full" data-line={wear(line)}>
      <aside className="no-print hidden lg:block">{side}</aside>
      <AnimatePresence>
        {menu && <div className="fixed inset-0 z-[60] lg:hidden"><motion.div className="absolute inset-0 bg-[#081f5c]/60" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={() => setMenu(false)} /><motion.div className="absolute inset-y-0 left-0" initial={{ x: '-100%' }} animate={{ x: 0 }} exit={{ x: '-100%' }} transition={{ type: 'spring', stiffness: 360, damping: 38 }}>{side}<button className="absolute top-4 -right-12 grid size-10 place-items-center rounded-full bg-white text-black" onClick={() => setMenu(false)} aria-label="Close menu"><X size={20} /></button></motion.div></div>}
      </AnimatePresence>
      <div className="flex flex-1 flex-col overflow-hidden">
        <header className="no-print flex h-[60px] shrink-0 items-center gap-2 border-b px-3 rule sm:px-6" style={{ background: 'var(--bar)' }}>
          <button className="icon-btn lg:hidden" onClick={() => setMenu(true)} aria-label="Open menu"><Menu size={21} /></button>
          <button onClick={() => setFind(true)} className="flex h-10 flex-1 items-center gap-2.5 rounded-xl px-3.5 text-left transition-shadow hover:shadow-md sm:max-w-md" style={{ background: 'var(--sunk)' }}><Search size={17} className="faint" /><span className="faint flex-1 truncate">Search</span><span className="kbd hidden sm:inline">Ctrl K</span></button>
          <span className="hidden flex-1 sm:block" />
          {me.company.demo && <span className="tag tag-warn hidden md:inline-flex">Demo company</span>}
          <button className="icon-btn" onClick={flip} aria-label={theme === 'dark' ? 'Use the light theme' : 'Use the dark theme'}><AnimatePresence mode="wait" initial={false}><motion.span key={theme} initial={{ rotate: -90, scale: 0 }} animate={{ rotate: 0, scale: 1 }} exit={{ rotate: 90, scale: 0 }} transition={{ duration: 0.18 }}>{theme === 'dark' ? <Moon size={19} /> : <Sun size={19} />}</motion.span></AnimatePresence></button>
          {!portal && <OfflineBar />}
          <Bells portal={portal} />
          <Profile portal={portal} />
        </header>
        <main className="relative flex-1 overflow-hidden">
          <div key={at.pathname} className={`absolute inset-x-0 top-0 ${bar ? 'bottom-[62px] lg:bottom-0' : 'bottom-0'} overflow-y-auto overflow-x-hidden`}><div className="flex min-h-full flex-col"><div className="min-w-0 flex-1"><Suspense fallback={<Loading rows={8} />}><Outlet /></Suspense></div><footer className="no-print soft flex justify-center px-5 pt-4 pb-6"><CoPowered /></footer></div></div>
          {bar && <nav aria-label="Main pages" className="no-print absolute inset-x-0 bottom-0 z-30 grid h-[62px] border-t rule lg:hidden" style={{ gridTemplateColumns: `repeat(${bar.length}, minmax(0, 1fr))`, background: 'var(--raise)' }}>{bar.map((x) => <NavLink key={x.to} to={x.to} end={x.end} className="grid content-center justify-items-center gap-1 text-[11px] font-semibold" style={({ isActive }) => ({ color: isActive ? 'var(--tone)' : 'var(--soft)' })}><Icon name={x.icon} size={20} /><span className="max-w-full truncate px-0.5">{TAB[x.to] ?? x.label}</span></NavLink>)}</nav>}
        </main>
      </div>
      <Palette open={find} close={() => setFind(false)} items={everything} />
    </div>
  )
}
