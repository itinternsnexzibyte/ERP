import { useQueryClient } from '@tanstack/react-query'
import { motion } from 'motion/react'
import { ArrowLeft, Eye, EyeOff, Home } from 'lucide-react'
import { useEffect, useState, type ReactNode } from 'react'
import { Link, Navigate, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { api, ApiError } from '@/lib/api'
import { DOOR, inside, SIGN_UP } from '@/lib/doors'
import { useNeon, useReady, useSession } from '@/lib/session'
import { problem, useToast, Btn } from '@/ui/kit'
import { CoPowered, Logo } from '@/ui/logo'
import { Ribbons } from '@/ui/ribbons'
import { Waves } from '@/ui/waves'

const STAFF = ['Sales', 'Stock', 'Purchase', 'Accounts', 'People']
/** Each dashboard has its own address for signing in and signing up. Without one, the general page is used. */
const way = (door: string | undefined, to: 'login' | 'signup') => (door ? `/enter/${door}/${to}` : `/${to}`)
const useDoor = () => { const { door } = useParams(); return door && DOOR[door] ? door : undefined }

function Frame({ children, door }: { children: ReactNode; door?: string }) {
  const d = door ? DOOR[door] : null, stops = d ? inside(d.key) : STAFF
  return (
    <div className="plain relative isolate grid min-h-full lg:grid-cols-2" data-line={d?.line ?? 'owner'}>
      <div data-theme="light" className="hidden lg:block"><div data-line={d?.line ?? 'owner'} className="sheet flex h-full flex-col px-14 py-11">
        <Waves className="!h-[30%]" />
        <span className="self-start"><Logo size={32} /></span>
        <div className="my-auto py-10">
          <p className="display max-w-[11ch] text-[clamp(42px,4.8vw,68px)] leading-[1.05]">{d ? d.name : 'Good to see you.'}</p>
          <ul className="mt-8 max-w-[400px] text-[17px]">{stops.map((a) => <li key={a} className="border-t py-3" style={{ borderColor: 'color-mix(in srgb, currentColor 24%, transparent)' }}>{a}</li>)}</ul>
        </div>
      </div></div>
      <div className="flex min-h-dvh flex-col px-5 py-6 sm:px-12 relative isolate" style={{ background: 'color-mix(in srgb, var(--card) 45%, transparent)' }}><Ribbons />
        <div className="flex flex-wrap items-center justify-between gap-x-5 gap-y-3"><span className="lg:invisible"><Logo /></span><nav className="flex items-center gap-5"><Link to="/" className="soft inline-flex items-center gap-1.5 font-medium hover:underline"><Home size={16} />Home</Link><Link to="/dashboards" className="soft inline-flex items-center gap-1.5 font-medium hover:underline"><ArrowLeft size={16} />All dashboards</Link></nav></div>
        <div className="pane mx-auto my-6 w-full max-w-[460px] rounded-3xl p-6 sm:my-auto sm:p-8">{children}</div>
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

/** Signs in and opens the dashboard whose card was chosen, or the person's own one when their role does not open it. */
/** Someone already signed in who opens another dashboard that their role allows moves to it. */
function Enter({ door }: { door: string }) { useEffect(() => { localStorage.setItem('door', door); location.replace(DOOR[door].home) }, [door]); return null }
function useEnter() {
  const client = useQueryClient(), nav = useNavigate(), toast = useToast()
  return async (v: { email: string; password: string; door?: string }, next = '') => {
    const who = await api('/auth/login', { ...v, portal: v.door === 'supplier' })
    if (v.door) localStorage.setItem('door', v.door); else localStorage.removeItem('door')
    client.removeQueries({ predicate: (q) => q.queryKey[0] !== 'me' }); client.setQueryData(['me'], who)
    const d = v.door ? DOOR[v.door] : null, may = !d || who.permissions.includes(d.need), root = who.supplier_id ? '/supplier' : who.customer_id ? '/dealer' : '/app'
    if (!may) toast(`Your role does not open ${d!.name}. This is your own page.`)
    nav(next.startsWith(root) && !next.startsWith('//') ? next : d && may ? d.home : who.home, { replace: true })
  }
}
const elsewhere = (e: any): string | undefined => (e?.data?.other ? (e.data.kind === 'staff' ? '' : e.data.kind) : undefined)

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
function Tabs({ at, door }: { at: 'in' | 'up'; door?: string }) {
  return (
    <nav className="mb-8 grid grid-cols-2 gap-1 rounded-2xl p-1" style={{ background: 'var(--sunk)' }} aria-label="Sign in or sign up">
      {([['in', 'Sign in', way(door, 'login')], ['up', 'Sign up', way(door, 'signup')]] as const).map(([k, t, to]) => <Link key={k} to={to} aria-current={k === at ? 'page' : undefined} className={`rounded-xl py-2.5 text-center font-semibold transition-colors ${k === at ? 'shadow-sm' : 'soft hover:underline'}`} style={k === at ? { background: 'var(--card)' } : undefined}>{t}</Link>)}
    </nav>
  )
}
const Head = ({ door, title, children }: { door?: string; title: string; children: ReactNode }) => <>{door && <p className="mb-1 font-semibold lg:hidden" style={{ color: 'var(--tone)' }}>{DOOR[door].name}</p>}<h1 className="!text-[34px]">{title}</h1><p className="soft mt-2 mb-7">{children}</p></>
const Waiting = ({ email, door }: { email: string; door?: string }) => <Frame door={door}><Head door={door} title="Your account is ready">{email} is confirmed. The company's administrator now has to approve it{door ? ` for ${DOOR[door].name}` : ''}. After that, sign in with the same e-mail and password.</Head><Link className="btn btn-primary btn-lg w-full" to={way(door, 'login')} reloadDocument>Go to sign in</Link></Frame>
const RULE = 'At least 10 characters with letters and numbers.'

/** Sign up: choose a password, then confirm the address with the e-mailed code. */
export function SignUp() {
  const door = useDoor(), enter = useEnter(), neon = useNeon()
  const [email, setEmail] = useState(''), [password, setPassword] = useState(''), [step, setStep] = useState(''), [err, setErr] = useState<ApiError | null>(null), [busy, setBusy] = useState(false)
  const start = async (e: React.FormEvent) => { e.preventDefault(); setErr(null); setBusy(true); try { const { step } = await api('/auth/join', { email, password, door }); if (step === 'signin') await finish('', step); else setStep(step) } catch (x) { setErr(x as ApiError) } finally { setBusy(false) } }
  const finish = async (code: string, now = step) => {
    if (now === 'confirm') await api('/auth/confirm', { email, code })
    if (now === 'reset') await api('/auth/reset', { email, token: code, password })
    if (step) setStep('done')
    const go = (d?: string) => enter({ email, password, door: d })
    await go(door).catch((x) => { const at = elsewhere(x); if (at !== undefined) return go(at || undefined); if (x.data?.need === 'wait') return setStep('wait'); throw x })
  }
  if (!door || !SIGN_UP.includes(door)) return <Navigate to={way(door ?? 'owner', door ? 'login' : 'signup')} replace />
  if (step === 'wait') return <Waiting email={email} door={door} />
  return (
    <Frame door={door}>
      {!step && <Tabs at="up" door={door} />}
      <Head door={door} title={step ? 'Check your e-mail' : 'Create your account'}>{step ? `We sent a code to ${email}. It works for a few minutes.` : 'We send a code to your e-mail address to confirm it is yours. If your administrator already added you, just sign in.'}</Head>
      {step ? <CodeStep email={email} then={(c) => finish(c)} again={step === 'reset' ? '/auth/forgot' : undefined} label="Confirm and sign in" /> : (
        <form className="grid gap-4" onSubmit={start}>
          {err && <Wrong key={Date.now()}>{problem(err)}</Wrong>}
          <Text label="E-mail" type="email" value={email} onChange={setEmail} auto="username" />
          <Text label="Password" type="password" value={password} onChange={setPassword} auto="new-password" hint={RULE} />
          <button className="btn btn-primary btn-lg mt-2 w-full" disabled={busy || !neon} data-state={busy ? 'loading' : ''}>Sign up</button>
        </form>)}
      <Link className="linkish mt-6 inline-block" to={way(door, 'login')}>I already have an account</Link>
    </Frame>
  )
}

/** Sign in. People the administrator added never sign up: the first time they choose a password and confirm a code. */
export function Login() {
  const door = useDoor(), { me, can } = useSession(), client = useQueryClient()
  const [email, setEmail] = useState(''), [password, setPassword] = useState(''), [need, setNeed] = useState(''), [err, setErr] = useState<ApiError | null>(null), [busy, setBusy] = useState(false), [sp] = useSearchParams(), enter = useEnter(), neon = useNeon(), ready = useReady(door)
  if (me && !busy) {
    const d = door ? DOOR[door] : null
    if (!d) return <Navigate to={me.home} replace />
    if (can(d.need)) return <Enter door={d.key} />
    return <Frame door={door}><Head door={door} title="Not open to your role">You are signed in as {me.name}, {me.role}. That role does not open {d.name}. Ask the administrator for it, or sign in as someone else.</Head><div className="grid gap-3"><Link className="btn btn-primary btn-lg w-full" to={me.home}>Open my own page</Link><Btn size="lg" onClick={async () => { await api('/auth/logout', {}); client.setQueryData(['me'], null) }}>Sign in as someone else</Btn></div></Frame>
  }
  const go = () => enter({ email, password, door }, sp.get('next') ?? '')
  const send = async (e: React.FormEvent) => {
    e.preventDefault(); setErr(null); setBusy(true)
    try { await go() } catch (x) { setErr(x as ApiError); setNeed((x as ApiError).data?.need ?? ''); setBusy(false) }
  }
  if (need === 'wait') return <Waiting email={email} door={door} />
  if (need === 'code' || need === 'reset') return <Frame door={door}><Head door={door} title="Check your e-mail">We sent a code to {email}. It works for a few minutes.</Head><CodeStep email={email} again={need === 'reset' ? '/auth/forgot' : undefined} label="Confirm and sign in" then={async (code) => { await (need === 'reset' ? api('/auth/reset', { email, token: code, password }) : api('/auth/confirm', { email, code })); setNeed(''); await go().catch((x) => { setErr(x); setNeed(x.data?.need ?? '') }) }} /></Frame>
  const first = need === 'choose', at = elsewhere(err)
  return (
    <Frame door={door}>
      {neon && !first && door && SIGN_UP.includes(door) && <Tabs at="in" door={door} />}
      <Head door={door} title={first ? 'Welcome' : 'Sign in'}>{first ? 'Your administrator has already added you. Choose your password now; you use it from here on.' : neon ? door && SIGN_UP.includes(door) ? 'Use your e-mail and password.' : 'Use the e-mail address your administrator added. The first time, type the password you want to use.' : 'Use the account your administrator gave you.'}</Head>
      {ready && !first && <button type="button" onClick={() => { setErr(null); setEmail(ready.email); setPassword(ready.password) }} className="mb-6 flex w-full items-center gap-3 rounded-2xl px-4 py-3 text-left transition-shadow hover:shadow-md" style={{ background: 'var(--deep)' }}>
        <span className="min-w-0 flex-1"><b className="block break-all">{ready.email}</b><span className="soft block text-[14px]">Password: {ready.password}</span></span>
        <span className="inline-flex shrink-0 items-center rounded-xl border px-3.5 py-2 font-semibold" style={{ background: 'var(--card)', borderColor: 'var(--rule-strong)' }}>Autofill</span>
      </button>}
      <form onSubmit={send} className="grid gap-4">
        {err && !first && <Wrong key={Date.now()}>{problem(err)}{at !== undefined && <Link className="ml-1 underline" to={way(at || undefined, 'login')}>Go to the right page</Link>}</Wrong>}
        <Text label="E-mail" type="email" value={email} onChange={setEmail} auto="username" />
        <Text label={first ? 'New password' : 'Password'} type="password" value={password} onChange={setPassword} auto={first ? 'new-password' : 'current-password'} hint={first ? RULE : undefined} />
        <button className="btn btn-primary btn-lg mt-2 w-full" disabled={busy} data-state={busy ? 'loading' : ''}>{busy ? 'Signing in' : first ? 'Save and send me a code' : 'Sign in'}</button>
      </form>
      {!first && <div className="mt-6 flex flex-wrap justify-between gap-3"><Link className="linkish" to={`/forgot${door ? `?door=${door}` : ''}`}>Forgot password?</Link><Link className="soft hover:underline" to="/dashboards">Choose another dashboard</Link></div>}
    </Frame>
  )
}

export function Forgot() {
  const [email, set] = useState(''), [password, setPassword] = useState(''), [done, setDone] = useState(false), [err, setErr] = useState(''), [sp] = useSearchParams(), at = sp.get('door') ?? '', door = DOOR[at] ? at : undefined, back = way(door, 'login'), neon = useNeon(), nav = useNavigate(), toast = useToast()
  return (
    <Frame door={door}>
      <Head door={door} title={done ? 'Check your e-mail' : 'Reset your password'}>{done ? `If ${email} has an account, a ${neon ? 'code' : 'link'} is on its way. It works once and for a short time.` : `We will send a ${neon ? 'code' : 'link'} to your e-mail address.`}</Head>
      {!done && <form className="grid gap-4" onSubmit={async (e) => { e.preventDefault(); try { await api('/auth/forgot', { email }); setDone(true) } catch (x) { setErr(problem(x)) } }}>{err && <Wrong>{err}</Wrong>}<Text label="E-mail" type="email" value={email} onChange={set} auto="username" /><button className="btn btn-primary btn-lg w-full">Send the {neon ? 'code' : 'link'}</button></form>}
      {done && neon && <CodeStep email={email} label="Save password" extra={<Text label="New password" type="password" value={password} onChange={setPassword} auto="new-password" hint={RULE} />} then={async (code) => { await api('/auth/reset', { token: code, email, password }); toast('Password changed. Please sign in.'); nav(back) }} />}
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
