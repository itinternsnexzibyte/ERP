import { AnimatePresence, motion, useReducedMotion } from 'motion/react'
import { ArrowRight, Check, Inbox, LoaderCircle, X } from 'lucide-react'
import { createContext, useCallback, useContext, useEffect, useId, useRef, useState, type ButtonHTMLAttributes, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { ApiError } from '@/lib/api'
import { initials, toneOf, words } from '@/lib/format'
import { Icon } from './icons'

export const ease = [0.22, 1, 0.36, 1] as const
export const cx = (...c: (string | false | null | undefined)[]) => c.filter(Boolean).join(' ')

// ------------------------------------------------------------------ toasts
type Toast = { id: number; text: string; tone: 'good' | 'bad' | 'info' }
const ToastCtx = createContext<(text: string, tone?: Toast['tone']) => void>(() => {})
export const useToast = () => useContext(ToastCtx)
export function ToastProvider({ children }: { children: ReactNode }) {
  const [list, set] = useState<Toast[]>([])
  const push = useCallback((text: string, tone: Toast['tone'] = 'good') => {
    const id = Date.now() + Math.random()
    set((l) => [...l.slice(-3), { id, text, tone }])
    setTimeout(() => set((l) => l.filter((t) => t.id !== id)), tone === 'bad' ? 7000 : 4200)
  }, [])
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="fixed bottom-5 left-1/2 z-[90] flex w-[min(92vw,460px)] -translate-x-1/2 flex-col items-center gap-2" role="status" aria-live="polite">
        <AnimatePresence>
          {list.map((t) => (
            <motion.div key={t.id} layout initial={{ opacity: 0, y: 40, scale: 0.9 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0, y: 16, scale: 0.94 }} transition={{ type: 'spring', stiffness: 420, damping: 30 }}
              className="flex items-start gap-3 rounded-2xl px-4 py-3 text-white shadow-2xl" style={{ background: t.tone === 'bad' ? '#9f1d25' : '#1b1726' }}>
              <span className="mt-0.5 grid size-5 shrink-0 place-items-center rounded-full" style={{ background: t.tone === 'bad' ? '#ffffff33' : '#0f9d63' }}>{t.tone === 'bad' ? <X size={13} /> : <Check size={13} strokeWidth={3} />}</span>
              <span className="font-medium">{t.text}</span>
              <button onClick={() => set((l) => l.filter((x) => x.id !== t.id))} aria-label="Dismiss" className="ml-1 opacity-60 hover:opacity-100"><X size={16} /></button>
            </motion.div>
          ))}
        </AnimatePresence>
      </div>
    </ToastCtx.Provider>
  )
}
export const problem = (e: unknown) => (e instanceof ApiError ? e.message : 'Something went wrong. Please try again.')

// ------------------------------------------------------------------ button
interface BtnProps extends Omit<ButtonHTMLAttributes<HTMLButtonElement>, 'onClick'> { tone?: 'primary' | 'default' | 'danger' | 'ghost' | 'white' | 'glass'; size?: 'sm' | 'lg'; icon?: string; go?: boolean; busy?: boolean; onClick?: (e: React.MouseEvent<HTMLButtonElement>) => any }
/** Waits for async clicks by itself: the icon turns into a spinner, then a tick. Errors appear as a toast. */
export function Btn({ tone = 'default', size, icon, go, busy, onClick, children, className, disabled, ...rest }: BtnProps) {
  const [state, set] = useState<'idle' | 'loading' | 'done'>('idle')
  const toast = useToast(), alive = useRef(true)
  useEffect(() => { alive.current = true; return () => { alive.current = false } }, [])
  const s = busy ? 'loading' : state, n = size === 'lg' ? 20 : size === 'sm' ? 15 : 17
  const click = async (e: React.MouseEvent<HTMLButtonElement>) => {
    const out = onClick?.(e)
    if (!(out instanceof Promise)) return
    set('loading')
    try { await out; if (alive.current) { set('done'); setTimeout(() => alive.current && set('idle'), 1100) } } catch (x) { toast(problem(x), 'bad'); if (alive.current) set('idle') }
  }
  return (
    <button type="button" {...rest} data-state={s} disabled={disabled || s === 'loading'} onClick={onClick && click} className={cx('btn', tone !== 'default' && `btn-${tone}`, size && `btn-${size}`, !children && 'btn-icon', className)}>
      {(icon || s !== 'idle') && (s === 'loading' ? <LoaderCircle size={n} className="spin" /> : s === 'done' ? <motion.span initial={{ scale: 0, rotate: -40 }} animate={{ scale: 1, rotate: 0 }} transition={{ type: 'spring', stiffness: 500, damping: 18 }}><Check size={n} strokeWidth={3} /></motion.span> : <Icon name={icon} size={n} />)}
      {children}
      {go && <ArrowRight size={n} className="go" aria-hidden />}
    </button>
  )
}

// ------------------------------------------------------------------ small pieces
export const Tag = ({ v, tone }: { v: any; tone?: string }) => { const t = tone ?? toneOf(v); return <span className={cx('tag', t && `tag-${t}`)}>{words(v)}</span> }
export function Avatar({ name, size = 28 }: { name?: string | null; size?: number }) {
  const h = [...(name ?? '?')].reduce((a, c) => (a * 31 + c.charCodeAt(0)) % 360, 7)
  return <span className="grid shrink-0 place-items-center rounded-full font-bold" style={{ width: size, height: size, fontSize: size * 0.38, background: `oklch(.88 .07 ${h})`, color: `oklch(.35 .11 ${h})` }} aria-hidden>{initials(name ?? '?')}</span>
}
export const Person = ({ name }: { name?: string | null }) => (name ? <span className="inline-flex items-center gap-2 whitespace-nowrap"><Avatar name={name} size={24} />{name}</span> : <span className="faint">Nobody yet</span>)
export const Skeleton = ({ h = 16, className }: { h?: number; className?: string }) => <div className={cx('skeleton', className)} style={{ height: h }} />
export const Loading = ({ rows = 6 }: { rows?: number }) => <div className="grid gap-3 p-5" aria-busy="true" aria-label="Loading">{Array.from({ length: rows }, (_, i) => <Skeleton key={i} h={i ? 18 : 28} className={i % 3 === 2 ? 'w-2/3' : ''} />)}</div>
export function Empty({ title, children, icon }: { title: string; children?: ReactNode; icon?: string }) {
  return (
    <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} className="grid place-items-center gap-2 px-6 py-12 text-center">
      <span className="mb-1 grid size-14 place-items-center rounded-2xl" style={{ background: 'color-mix(in srgb, var(--line) 13%, transparent)', color: 'var(--line)' }}>{icon ? <Icon name={icon} size={26} /> : <Inbox size={26} />}</span>
      <h3>{title}</h3>
      {children && <div className="soft max-w-[46ch]">{children}</div>}
    </motion.div>
  )
}
export const Failed = ({ error, retry }: { error: unknown; retry?: () => void }) => <Empty title={error instanceof ApiError && error.status === 404 ? 'Not found' : error instanceof ApiError && error.status === 403 ? 'Not available to your role' : 'This did not load'} icon="triangle-alert">{problem(error)}{retry && <div className="mt-3"><Btn onClick={retry} icon="refresh-cw">Try again</Btn></div>}</Empty>
export const Flag = ({ tone, children }: { tone: string; children: ReactNode }) => (
  <motion.div initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: 'auto' }} className="flex items-center gap-3 overflow-hidden rounded-xl px-4 py-2.5 font-semibold" style={{ background: `var(--${tone}-bg)`, color: `var(--${tone})` }}><Icon name={tone === 'good' ? 'badge-check' : tone === 'info' ? 'bell' : 'triangle-alert'} />{children}</motion.div>
)

export function Tabs({ value, onChange, items }: { value: string; onChange: (v: string) => void; items: { key: string; label: string; count?: number }[] }) {
  const id = useId()
  return (
    <div className="tabs border-b rule" role="tablist">
      {items.map((t) => (
        <button key={t.key} role="tab" aria-selected={t.key === value} onClick={() => onChange(t.key)}>
          {t.label}{t.count !== undefined && <span className="faint num ml-1.5">{t.count}</span>}
          {t.key === value && <motion.span layoutId={`tab-${id}`} className="absolute inset-x-2 -bottom-px h-[3px] rounded-full" style={{ background: 'var(--line)' }} transition={{ type: 'spring', stiffness: 480, damping: 36 }} />}
        </button>
      ))}
    </div>
  )
}
export function Segmented({ value, onChange, items }: { value: string; onChange: (v: string) => void; items: [string, string][] }) {
  const id = useId()
  return (
    <div className="inline-flex rounded-xl p-1" style={{ background: 'var(--mute-bg)' }} role="radiogroup">
      {items.map(([k, l]) => (
        <button key={k} role="radio" aria-checked={k === value} onClick={() => onChange(k)} className="relative min-h-8 px-3 text-[13.5px] font-semibold" style={{ color: k === value ? 'var(--ink)' : 'var(--soft)' }}>
          {k === value && <motion.span layoutId={`seg-${id}`} className="absolute inset-0 rounded-[9px]" style={{ background: 'var(--card)', boxShadow: 'var(--shadow)' }} transition={{ type: 'spring', stiffness: 480, damping: 36 }} />}
          <span className="relative">{l}</span>
        </button>
      ))}
    </div>
  )
}

// ------------------------------------------------------------------ dialog that slides in from the right
export function Sheet({ open, onClose, title, sub, children, wide, footer }: { open: boolean; onClose: () => void; title: string; sub?: ReactNode; children: ReactNode; wide?: boolean; footer?: ReactNode }) {
  const box = useRef<HTMLDivElement>(null), still = useReducedMotion(), id = useId()
  const line = typeof document === 'undefined' ? '' : document.querySelector('[data-line]')?.getAttribute('data-line') ?? 'sales'
  useEffect(() => {
    if (!open) return
    const back = document.activeElement as HTMLElement | null
    const key = (e: KeyboardEvent) => {
      if (e.key === 'Escape') { e.stopPropagation(); onClose() }
      if (e.key === 'Tab' && box.current) {
        const f = [...box.current.querySelectorAll<HTMLElement>('a[href],button:not(:disabled),input:not(:disabled),select,textarea,[tabindex="0"]')]
        if (!f.length) return
        const [a, z] = [f[0], f[f.length - 1]]
        if (e.shiftKey && document.activeElement === a) { z.focus(); e.preventDefault() } else if (!e.shiftKey && document.activeElement === z) { a.focus(); e.preventDefault() }
      }
    }
    addEventListener('keydown', key)
    document.body.style.overflow = 'hidden'
    const t = setTimeout(() => (box.current?.querySelector<HTMLElement>('[data-body] input,[data-body] select,[data-body] textarea') ?? box.current)?.focus(), 60)
    return () => { removeEventListener('keydown', key); document.body.style.overflow = ''; clearTimeout(t); back?.focus?.() }
  }, [open]) // eslint-disable-line
  return createPortal(
    <AnimatePresence>
      {open && (
        <div className="fixed inset-0 z-[70] flex justify-end" data-line={line}>
          <motion.div className="absolute inset-0 bg-[#120d1f]/55" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={onClose} />
          <motion.div ref={box} role="dialog" aria-modal="true" aria-labelledby={id} tabIndex={-1} className={cx('relative flex h-full w-full flex-col outline-none sm:m-3 sm:h-[calc(100%-24px)] sm:rounded-3xl', wide ? 'sm:max-w-[940px]' : 'sm:max-w-[520px]')} style={{ background: 'var(--raise)', boxShadow: 'var(--shadow-lg)' }}
            initial={still ? { opacity: 0 } : { x: '105%' }} animate={{ x: 0, opacity: 1 }} exit={still ? { opacity: 0 } : { x: '105%' }} transition={{ type: 'spring', stiffness: 330, damping: 34 }}>
            <header className="flex items-start gap-3 px-6 pt-5 pb-3">
              <div className="flex-1"><h2 id={id} className="!text-[21px]">{title}</h2>{sub && <p className="soft mt-1">{sub}</p>}</div>
              <button className="icon-btn -mr-2" onClick={onClose} aria-label="Close"><X size={20} /></button>
            </header>
            <div data-body className="flex-1 overflow-y-auto px-6 pb-6">{children}</div>
            {footer && <footer className="flex flex-wrap justify-end gap-2 border-t px-6 py-4 rule">{footer}</footer>}
          </motion.div>
        </div>
      )}
    </AnimatePresence>, document.body,
  )
}

/** Numbers roll up to their value the first time they appear. */
export function Count({ value, format }: { value: number; format: (n: number) => string }) {
  const still = useReducedMotion(), [n, set] = useState(still ? value : 0), last = useRef(still ? value : 0)
  useEffect(() => {
    if (still || document.hidden) { set(value); last.current = value; return }
    const from = last.current, t0 = performance.now()
    let raf = 0
    const go = (t: number) => { const p = Math.min(1, (t - t0) / 850), e = 1 - (1 - p) ** 4; set(p === 1 ? value : from + (value - from) * e); if (p < 1) raf = requestAnimationFrame(go) }
    raf = requestAnimationFrame(go)
    const safe = setTimeout(() => set(value), 1100)
    last.current = value
    return () => { cancelAnimationFrame(raf); clearTimeout(safe) }
  }, [value, still])
  return <span className="num">{format(n)}</span>
}
export const Rise = ({ children, i = 0, className }: { children: ReactNode; i?: number; className?: string }) => <motion.div className={className} initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.5, ease, delay: Math.min(i, 10) * 0.045 }}>{children}</motion.div>
export function Panel({ title, side, children, className, i }: { title?: ReactNode; side?: ReactNode; children: ReactNode; className?: string; i?: number }) {
  return <Rise i={i} className={cx('card flex flex-col', className)}>{title && <div className="panel-head"><h2 className="flex-1">{title}</h2>{side}</div>}{children}</Rise>
}
export function Page({ title, sub, actions, children }: { title: ReactNode; sub?: ReactNode; actions?: ReactNode; children: ReactNode }) {
  return (
    <div className="mx-auto w-full max-w-[1480px] px-4 py-5 sm:px-7 sm:py-7">
      <header className="mb-5 flex flex-wrap items-end gap-x-6 gap-y-3"><div className="min-w-[200px] flex-1"><h1>{title}</h1>{sub && <div className="soft mt-1">{sub}</div>}</div>{actions && <div className="no-print flex flex-wrap items-center gap-2">{actions}</div>}</header>
      {children}
    </div>
  )
}
