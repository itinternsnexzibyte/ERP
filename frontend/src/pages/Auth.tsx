import { useQueryClient } from '@tanstack/react-query'
import { AnimatePresence, motion } from 'motion/react'
import { ArrowLeft, Eye, EyeOff } from 'lucide-react'
import { useEffect, useState, type ReactNode } from 'react'
import { Link, Navigate, useNavigate, useSearchParams } from 'react-router-dom'
import { api, ApiError } from '@/lib/api'
import { useNeon, useSession } from '@/lib/session'
import { ease, problem, useToast, Btn } from '@/ui/kit'
import { CoPowered, Logo } from '@/ui/logo'

/* The ten sign-in colours from the client's design sheet. The person picks one; it is remembered on this device. */
const COLOURS: [string, string, string][] = [['Purple', '#6d28d9', '#35107a'], ['Red', '#c81e2d', '#6b0c16'], ['Orange', '#c2410c', '#6b2106'], ['Gold', '#a16207', '#573403'], ['Green', '#15803d', '#07401d'], ['Teal', '#0f766e', '#053f3b'], ['Sky', '#0369a1', '#033757'], ['Blue', '#1d4ed8', '#0e2873'], ['Pink', '#be185d', '#650a30'], ['Slate', '#334155', '#141c28']]
const STOPS: Record<string, [string, string][]> = {
  staff: [['Lead', 'Sales'], ['Quotation', 'Sales'], ['Sales order', 'Sales'], ['Stock check', 'Inventory'], ['Purchase order', 'Purchase'], ['Goods receipt', 'Inventory'], ['Dispatch', 'Inventory'], ['Paid', 'Accounts']],
  portal: [['Request to quote', 'You receive it'], ['Your quotation', 'You send it'], ['Purchase order', 'You confirm it'], ['Shipment', 'You update it'], ['Goods receipt', 'Buyer counts it'], ['Invoice', 'You submit it'], ['Payment', 'You see it']],
}

function Frame({ children, portal }: { children: ReactNode; portal?: boolean }) {
  const [c, set] = useState(() => { const n = localStorage.getItem('login-colour'); return Math.max(0, COLOURS.findIndex((x) => x[0] === (n ?? (portal ? 'Blue' : 'Purple')))) })
  const [at, setAt] = useState(0), stops = STOPS[portal ? 'portal' : 'staff'], [, line, deep] = COLOURS[c]
  useEffect(() => { const t = setInterval(() => setAt((x) => (x + 1) % stops.length), 1500); return () => clearInterval(t) }, [stops.length])
  const gap = 100 / (stops.length - 1)
  return (
    <div className="grid min-h-full lg:grid-cols-[1.08fr_1fr]" style={{ ['--line' as any]: line, ['--deep' as any]: deep }}>
      <div className="relative hidden overflow-hidden text-white lg:block">
        <AnimatePresence initial={false}><motion.div key={c} className="absolute inset-0" style={{ background: line }} initial={{ clipPath: 'circle(0% at 12% 92%)' }} animate={{ clipPath: 'circle(150% at 12% 92%)' }} exit={{ opacity: 0.99 }} transition={{ duration: 0.9, ease }} /></AnimatePresence>
        <svg className="absolute inset-0 size-full" preserveAspectRatio="xMidYMid slice" viewBox="0 0 700 900" aria-hidden><path d="M-40 640 H210 L420 430 V-40" fill="none" stroke={deep} strokeOpacity=".55" strokeWidth="96" strokeLinejoin="round" /><path d="M-40 800 H330 L620 510 V-40" fill="none" stroke="#fff" strokeOpacity=".1" strokeWidth="96" strokeLinejoin="round" /><path d="M760 760 H520 L330 950" fill="none" stroke={deep} strokeOpacity=".4" strokeWidth="96" strokeLinejoin="round" /></svg>
        <div className="relative flex h-full flex-col p-12">
          <Link to="/" className="self-start"><Logo size={34} /></Link>
          <div className="my-auto grid grid-cols-[1fr_auto] items-center gap-8">
            <p className="display max-w-[11ch] text-[clamp(38px,4.2vw,62px)] leading-[1.02]">{portal ? 'Every order, delivery and payment in one place.' : 'Pick up where the last team left off.'}</p>
            <ol className="relative w-[216px] py-2">
              <span className="absolute top-5 bottom-5 left-[9px] w-1 rounded bg-white/25" /><motion.span className="absolute top-5 left-[9px] w-1 rounded bg-white" animate={{ height: `calc((100% - 40px) * ${(at * gap) / 100})` }} transition={{ duration: 0.8, ease }} />
              {stops.map(([a, b], i) => <li key={a} className="relative flex items-center gap-4 py-[9px]"><motion.span className="grid size-[22px] place-items-center rounded-full border-4 border-white" animate={{ backgroundColor: i <= at ? '#ffffff' : deep, scale: i === at ? 1.25 : 1 }} transition={{ type: 'spring', stiffness: 380, damping: 18 }} /><motion.span animate={{ opacity: i <= at ? 1 : 0.6, x: i === at ? 5 : 0 }}><b className="block leading-tight">{a}</b><span className="text-[13px] opacity-75">{b}</span></motion.span></li>)}
            </ol>
          </div>
        </div>
      </div>
      <div className="flex min-h-dvh flex-col px-5 py-6 sm:px-12" style={{ background: 'var(--card)' }}>
        <div className="flex items-center justify-between"><Link to="/" className="lg:invisible" style={{ color: line }}><Logo /></Link><Link to="/" className="soft inline-flex items-center gap-1.5 font-medium hover:underline"><ArrowLeft size={16} />Home page</Link></div>
        <motion.div initial={{ opacity: 0, y: 24 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.6, ease }} className="mx-auto my-auto w-full max-w-[400px] py-10">{children}</motion.div>
        <div className="flex flex-wrap items-center justify-center gap-2.5" role="radiogroup" aria-label="Page colour">{COLOURS.map(([n, a], i) => <button key={n} role="radio" aria-checked={i === c} aria-label={n} title={n} onClick={() => { set(i); localStorage.setItem('login-colour', n) }} className="grid size-7 place-items-center rounded-full transition-transform hover:scale-115" style={{ background: a }}>{i === c && <motion.span layoutId="swatch" className="size-2.5 rounded-full bg-white" />}</button>)}</div>
        <CoPowered className="soft mt-6 justify-center" />
      </div>
    </div>
  )
}

function Text({ label, type = 'text', value, onChange, auto, hint, invalid, digits }: { digits?: boolean; label: string; type?: string; value: string; onChange: (v: string) => void; auto: string; hint?: string; invalid?: boolean }) {
  const [show, set] = useState(false), id = label.replace(/\W/g, '').toLowerCase()
  return (
    <div>
      <label htmlFor={id} className="label mb-1.5 block">{label}</label>
      <div className="relative"><input id={id} name={id} className="input !min-h-[50px] !text-[16px]" type={type === 'password' && show ? 'text' : type} inputMode={digits ? 'numeric' : undefined} maxLength={digits ? 8 : undefined} autoComplete={auto} value={value} onChange={(e) => onChange(e.target.value)} required aria-invalid={invalid || undefined} />{type === 'password' && <button type="button" onClick={() => set(!show)} className="icon-btn absolute top-1.5 right-1.5" aria-label={show ? 'Hide the password' : 'Show the password'}>{show ? <EyeOff size={18} /> : <Eye size={18} />}</button>}</div>
      {hint && <p className="faint mt-1.5 text-[13px]">{hint}</p>}
    </div>
  )
}
const Wrong = ({ children }: { children: ReactNode }) => <motion.div role="alert" initial={{ opacity: 0, x: 0 }} animate={{ opacity: 1, x: [0, -9, 8, -5, 0] }} transition={{ duration: 0.4 }} className="rounded-xl px-4 py-3 font-medium" style={{ background: 'var(--bad-bg)', color: 'var(--bad)' }}>{children}</motion.div>

/** Signs in and opens the right home page. */
function useEnter() {
  const client = useQueryClient(), nav = useNavigate()
  return async (v: { email: string; password: string; portal: boolean }, next = '') => {
    const who = await api('/auth/login', v)
    client.removeQueries({ predicate: (q) => q.queryKey[0] !== 'me' }); client.setQueryData(['me'], who)
    nav(next.startsWith(v.portal ? '/supplier' : '/app') && !next.startsWith('//') ? next : who.home, { replace: true })
  }
}

/** The code Neon Auth sends by e-mail. */
function CodeStep({ email, then, extra, again = '/auth/code', label = 'Confirm' }: { again?: string; email: string; then: (code: string) => Promise<void>; extra?: ReactNode; label?: string }) {
  const [code, set] = useState(''), [err, setErr] = useState(''), [busy, setBusy] = useState(false), toast = useToast()
  return (
    <form className="grid gap-4" onSubmit={async (e) => { e.preventDefault(); setErr(''); setBusy(true); try { await then(code) } catch (x) { setErr(problem(x)); setBusy(false) } }}>
      {err && <Wrong key={err}>{err}</Wrong>}
      <Text label="Code from the e-mail" value={code} onChange={(v) => set(v.replace(/\D/g, ''))} auto="one-time-code" digits />
      {extra}
      <button className="btn btn-primary btn-lg w-full" disabled={busy} data-state={busy ? 'loading' : ''}>{label}</button>
      {!extra && <button type="button" className="linkish justify-self-start" onClick={async () => { try { toast((await api(again, { email })).message) } catch (x) { setErr(problem(x)) } }}>Send a new code</button>}
    </form>
  )
}

/** Switches between the two ways in. */
function Tabs({ at, portal }: { at: 'in' | 'up'; portal: boolean }) {
  return (
    <nav className="mb-8 grid grid-cols-2 gap-1 rounded-2xl p-1" style={{ background: 'var(--sunk)' }} aria-label="Sign in or sign up">
      {([['in', 'Sign in', portal ? '/supplier/login' : '/login'], ['up', 'Sign up', `/signup${portal ? '?portal=1' : ''}`]] as const).map(([k, t, to]) => <Link key={k} to={to} aria-current={k === at ? 'page' : undefined} className={`rounded-xl py-2.5 text-center font-semibold transition-colors ${k === at ? 'shadow-sm' : 'soft hover:underline'}`} style={k === at ? { background: 'var(--card)' } : undefined}>{t}</Link>)}
    </nav>
  )
}

const Waiting = ({ email, portal }: { email: string; portal: boolean }) => <Frame portal={portal}><h1 className="!text-[34px]">Your account is ready</h1><p className="soft mt-2 mb-7">{email} is confirmed. The company's administrator now has to approve it. After that, sign in with the same e-mail and password.</p><Link className="btn btn-primary btn-lg w-full" to={portal ? '/supplier/login' : '/login'} reloadDocument>Go to sign in</Link></Frame>

/** Sign up: choose a password, then confirm the address with the e-mailed code. */
export function SignUp() {
  const [sp] = useSearchParams(), portal = !!sp.get('portal'), enter = useEnter(), neon = useNeon()
  const [email, setEmail] = useState(''), [password, setPassword] = useState(''), [step, setStep] = useState(''), [err, setErr] = useState<ApiError | null>(null), [busy, setBusy] = useState(false)
  const start = async (e: React.FormEvent) => { e.preventDefault(); setErr(null); setBusy(true); try { const { step } = await api('/auth/join', { email, password }); if (step === 'signin') await finish('', step); else setStep(step) } catch (x) { setErr(x as ApiError) } finally { setBusy(false) } }
  const finish = async (code: string, now = step) => {
    if (now === 'confirm') await api('/auth/confirm', { email, code })
    if (now === 'reset') await api('/auth/reset', { email, token: code, password })
    if (step) setStep('done')
    const go = (p: boolean) => enter({ email, password, portal: p })
    await go(portal).catch((x) => { if (x.data?.other) return go(!portal); if (x.data?.need === 'wait') return setStep('wait'); throw x })
  }
  if (step === 'wait') return <Waiting email={email} portal={portal} />
  return (
    <Frame portal={portal}>
      {!step && <Tabs at="up" portal={portal} />}
      <h1 className="!text-[34px]">{step ? 'Check your e-mail' : 'Create your account'}</h1>
      <p className="soft mt-2 mb-7">{step ? `We sent a code to ${email}. It works for a few minutes.` : 'We will send a code to your e-mail address to confirm it is yours.'}</p>
      {step ? <CodeStep email={email} then={(c) => finish(c)} again={step === 'reset' ? '/auth/forgot' : undefined} label="Confirm and sign in" /> : (
        <form className="grid gap-4" onSubmit={start}>
          {err && <Wrong key={Date.now()}>{problem(err)}</Wrong>}
          <Text label="E-mail" type="email" value={email} onChange={setEmail} auto="username" />
          <Text label="Password" type="password" value={password} onChange={setPassword} auto="new-password" hint="At least 10 characters with letters and numbers." />
          <button className="btn btn-primary btn-lg mt-2 w-full" disabled={busy || !neon} data-state={busy ? 'loading' : ''}>Sign up</button>
        </form>)}
      <Link className="linkish mt-6 inline-block" to={portal ? '/supplier/login' : '/login'}>I already have an account</Link>
    </Frame>
  )
}

export function Login({ portal = false }: { portal?: boolean }) {
  const { me } = useSession(), [email, setEmail] = useState(''), [password, setPassword] = useState(''), [need, setNeed] = useState(''), [err, setErr] = useState<ApiError | null>(null), [busy, setBusy] = useState(false), [sp] = useSearchParams(), enter = useEnter(), neon = useNeon()
  if (me && !busy) return <Navigate to={me.home} replace />
  const go = () => enter({ email, password, portal }, sp.get('next') ?? '')
  const send = async (e: React.FormEvent) => {
    e.preventDefault(); setErr(null); setBusy(true)
    try { await go() } catch (x) { setErr(x as ApiError); setNeed((x as ApiError).data?.need ?? need); setBusy(false) }
  }
  if (need === 'wait') return <Waiting email={email} portal={portal} />
  if (need === 'code') return <Frame portal={portal}><h1 className="!text-[34px]">Check your e-mail</h1><p className="soft mt-2 mb-7">We sent a code to {email}. It works for a few minutes.</p><CodeStep email={email} label="Confirm and sign in" then={async (code) => { await api('/auth/confirm', { email, code }); setNeed(''); await go().catch((x) => { setErr(x); setNeed(x.data?.need ?? '') }) }} /></Frame>
  return (
    <Frame portal={portal}>
      {neon && <Tabs at="in" portal={portal} />}
      <h1 className="!text-[34px]">{portal ? 'Supplier sign in' : 'Sign in'}</h1>
      <p className="soft mt-2 mb-7">{portal ? 'For suppliers invited by the purchase team.' : neon ? 'Use your e-mail and password.' : 'Use the account your administrator gave you.'}</p>
      <form onSubmit={send} className="grid gap-4">
        {err && <Wrong key={Date.now()}>{problem(err)}{err.data?.other && <Link className="ml-1 underline" to={portal ? '/login' : '/supplier/login'}>Go to the right page</Link>}</Wrong>}
        <Text label="E-mail" type="email" value={email} onChange={setEmail} auto="username" />
        <Text label="Password" type="password" value={password} onChange={setPassword} auto="current-password" />
        <button className="btn btn-primary btn-lg mt-2 w-full" disabled={busy} data-state={busy ? 'loading' : ''}>{busy ? 'Signing in' : 'Sign in'}</button>
      </form>
      <div className="mt-6 flex flex-wrap justify-between gap-3"><Link className="linkish" to={`/forgot${portal ? '?portal=1' : ''}`}>Forgot password?</Link><Link className="soft hover:underline" to={portal ? '/login' : '/supplier/login'}>{portal ? 'I work at the company' : 'I am a supplier'}</Link></div>
    </Frame>
  )
}

export function Forgot() {
  const [email, set] = useState(''), [password, setPassword] = useState(''), [done, setDone] = useState(false), [err, setErr] = useState(''), [sp] = useSearchParams(), portal = !!sp.get('portal'), back = portal ? '/supplier/login' : '/login', neon = useNeon(), nav = useNavigate(), toast = useToast()
  return (
    <Frame portal={portal}>
      <h1 className="!text-[34px]">{done ? 'Check your e-mail' : 'Reset your password'}</h1>
      <p className="soft mt-2 mb-7">{done ? `If ${email} has an account, a ${neon ? 'code' : 'link'} is on its way. It works once and for a short time.` : `We will send a ${neon ? 'code' : 'link'} to your e-mail address.`}</p>
      {!done && <form className="grid gap-4" onSubmit={async (e) => { e.preventDefault(); try { await api('/auth/forgot', { email }); setDone(true) } catch (x) { setErr(problem(x)) } }}>{err && <Wrong>{err}</Wrong>}<Text label="E-mail" type="email" value={email} onChange={set} auto="username" /><button className="btn btn-primary btn-lg w-full">Send the {neon ? 'code' : 'link'}</button></form>}
      {done && neon && <CodeStep email={email} label="Save password" extra={<Text label="New password" type="password" value={password} onChange={setPassword} auto="new-password" hint="At least 10 characters with letters and numbers." />} then={async (code) => { await api('/auth/reset', { token: code, email, password }); toast('Password changed. Please sign in.'); nav(back) }} />}
      <Link className="linkish mt-6 inline-block" to={back}>Back to sign in</Link>
    </Frame>
  )
}

export function Reset() {
  const [sp] = useSearchParams(), [a, setA] = useState(''), [err, setErr] = useState(''), nav = useNavigate(), toast = useToast()
  return (
    <Frame>
      <h1 className="!text-[34px]">Choose a new password</h1><p className="soft mt-2 mb-7">You will be signed out everywhere else.</p>
      <form className="grid gap-4" onSubmit={async (e) => { e.preventDefault(); try { await api('/auth/reset', { token: sp.get('token') ?? '', password: a }); toast('Password changed. Please sign in.'); nav('/login') } catch (x) { setErr(problem(x)) } }}>
        {err && <Wrong>{err}</Wrong>}<Text label="New password" type="password" value={a} onChange={setA} auto="new-password" hint="At least 10 characters with letters and numbers." /><button className="btn btn-primary btn-lg w-full">Save password</button>
      </form>
    </Frame>
  )
}

export function PasswordForm({ onDone }: { onDone: () => void }) {
  const [a, setA] = useState(''), [b, setB] = useState(''), [err, setErr] = useState(''), toast = useToast(), client = useQueryClient()
  return (
    <form className="grid gap-4" onSubmit={async (e) => { e.preventDefault(); try { await api('/auth/password', { current: a, new: b }); toast('Password changed.'); setA(''); setB(''); setErr(''); await client.invalidateQueries({ queryKey: ['me'] }); onDone() } catch (x) { setErr(problem(x)) } }}>
      {err && <Wrong>{err}</Wrong>}<Text label="Current password" type="password" value={a} onChange={setA} auto="current-password" /><Text label="New password" type="password" value={b} onChange={setB} auto="new-password" hint="At least 10 characters with letters and numbers." /><button className="btn btn-primary btn-lg">Save password</button>
    </form>
  )
}
export function FirstPassword() {
  const client = useQueryClient()
  return <Frame><h1 className="!text-[34px]">Set your own password</h1><p className="soft mt-2 mb-7">The one you were given works only once.</p><PasswordForm onDone={() => {}} /><Btn className="mt-3" tone="ghost" onClick={async () => { await api('/auth/logout', {}); client.setQueryData(['me'], null) }}>Sign out</Btn></Frame>
}
