import { ArrowRight, Home } from 'lucide-react'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Link, NavLink, useNavigate } from 'react-router-dom'
import { DOORS, SUPPLIER, type Door } from '@/lib/doors'
import { useSession } from '@/lib/session'
import { Btn, cx } from '@/ui/kit'
import { CoPowered, Logo } from '@/ui/logo'
import { motion, useInView, useReducedMotion } from 'motion/react'
import { Preview } from '@/ui/preview'
import { Ribbons } from '@/ui/ribbons'
import { Waves } from '@/ui/waves'

const wide = 'mx-auto max-w-[1240px] px-5 sm:px-8'
const big = '!text-[clamp(30px,3.9vw,50px)]'

/** The frame both public pages share. They always wear the light palette. */
function Site({ children, plain }: { children: ReactNode; plain?: boolean }) {
  const { me } = useSession(), nav = useNavigate(), [top, set] = useState(true), page = useRef<HTMLDivElement>(null)
  return (
    <div data-theme="light" data-line="owner" className="relative isolate h-full overflow-hidden" style={{ background: plain ? '#fdeef1' : 'var(--sky)', color: 'var(--ink)' }}>
      <Ribbons />
      <div ref={page} className="h-full overflow-y-auto" onScroll={(e) => set(e.currentTarget.scrollTop < 40)}>
      <header className={cx('sticky top-0 z-40 transition-shadow duration-300', !top && 'frost shadow-[0_1px_0_var(--rule-strong)]')}>
        <div className={`${wide} flex h-[72px] items-center gap-2 sm:gap-4`}>
          <span className="min-w-0 max-sm:leading-tight max-sm:[&_svg]:shrink-0 max-sm:[&>span]:!text-[15px]"><Logo size={32} /></span><span className="flex-1" />
          <NavLink to="/" end className="btn btn-white shrink-0" aria-label="Home" onClick={() => page.current?.scrollTo({ top: 0, behavior: 'smooth' })}><Home size={17} /><span className="hidden sm:inline">Home</span></NavLink>
          <NavLink to="/dashboards" className="btn btn-primary shrink-0 aria-[current=page]:hidden">Dashboards</NavLink>
          {me && <Btn tone="white" className="hidden sm:inline-flex" onClick={() => nav(me.home)}>My workspace</Btn>}
        </div>
      </header>
      <main>{children}</main>
      <footer style={{ background: 'var(--side)', color: '#fff6f8' }}><div className={`${wide} flex flex-wrap items-center gap-x-8 gap-y-4 py-9`}><Logo size={26} /><span className="flex-1" /><Link to="/forgot" className="hover:underline">Forgot password</Link><CoPowered /></div></footer>
      </div>
    </div>
  )
}

/* One order as the ERP records it. The quantities belong to the illustration and are labelled as such. */
const STEPS: [string, string, string, string][] = [
  ['Order', 'Price, credit and stock are checked before a salesperson can confirm it.', 'Sales order confirmed', '100 pieces'],
  ['Shortage', 'What is in stock is held for the customer. The rest becomes a request to buy.', '60 held, 40 to buy', 'Requisition raised'],
  ['Purchase', 'Suppliers quote in their own portal. A manager compares the offers and approves one.', 'Best of 3 offers', 'Order approved'],
  ['Receipt', 'The store counts what arrives. Only a checked receipt adds to the stock.', '40 accepted', '100 of 100 ready'],
  ['Dispatch', 'Picked by barcode and packed. The tax invoice is ready before the vehicle leaves.', '100 pieces sent', 'Invoice posted'],
  ['Payment', 'The receipt is matched to the invoice, and the books agree with the stock.', 'Paid in full', 'Balance 0'],
]
function Order() {
  const [at, set] = useState(0), [picked, pick] = useState(false), ref = useRef<HTMLElement>(null), seen = useInView(ref, { amount: 0.4 }), still = useReducedMotion()
  // The order moves on by itself until the visitor chooses a step.
  useEffect(() => { if (picked || !seen || still) return; const id = setInterval(() => set((x) => (x + 1) % STEPS.length), 2800); return () => clearInterval(id) }, [picked, seen, still])
  return (
    <section ref={ref} className={`${wide} pt-20 lg:pt-24`}>
      <div className="pane grid gap-x-14 gap-y-10 rounded-[32px] p-6 sm:p-10 lg:grid-cols-[1fr_430px] lg:p-14">
        <div>
          <h2 className={`${big} max-w-[16ch]`}>One order, one record, every team.</h2>
          <ol className="mt-9">{STEPS.map(([a, b], i) => (
            <li key={a} className="border-t" style={{ borderColor: 'var(--rule-strong)' }}><button onClick={() => { pick(true); set(i) }} aria-expanded={i === at} className="group flex w-full items-baseline gap-5 py-4 text-left">
              <span className="num w-6 shrink-0 font-semibold" style={{ color: 'var(--purchase-tone)' }}>{i + 1}</span>
              <span className="flex-1"><span className={cx('display block text-[23px] transition-colors', i !== at && 'opacity-75 group-hover:opacity-100')}>{a}</span>{i === at && <span className="mt-1.5 block min-h-[78px] max-w-[52ch] text-[17px] sm:min-h-[52px]" style={{ color: 'var(--soft)' }}>{b}</span>}</span>
            </button></li>))}</ol>
        </div>
        <div className="self-center" aria-live={picked ? 'polite' : 'off'}>
          <article className="pane rounded-3xl p-7 sm:p-8">
            <p className="display text-[24px]">Order record</p><p className="soft text-[14px]">An example, with example quantities</p>
            <ul className="mt-5">{STEPS.map(([a, , c, e], i) => (
              <li key={a} className="flex min-h-[66px] items-start gap-3.5 border-t border-dashed py-3 transition-opacity duration-500" style={{ borderColor: 'var(--rule-strong)', opacity: i <= at ? 1 : 0.5 }}>
                <i className="mt-1.5 size-3 shrink-0 rounded-full border-2 transition-colors duration-500" style={{ borderColor: 'var(--purchase)', background: i <= at ? 'var(--purchase)' : 'transparent' }} /><span className="flex-1"><b className="block leading-tight">{i <= at ? c : a}</b>{i <= at && <span className="soft text-[14px]">{e}</span>}</span>
              </li>))}</ul>
          </article>
        </div>
      </div>
    </section>
  )
}

const RULES = [['Nobody approves their own request', 'It goes to the next role, by amount.'], ['Stock moves only with a posted document', 'Buyers and suppliers cannot change a quantity.'], ['Every change keeps its history', 'Who, when, and the value before and after.'], ['People see their own work', 'The administrator decides who opens which dashboard.']]
export default function Landing() {
  return (
    <Site>
      <section className={`${wide} pt-4 sm:pt-6`}>
        <div className="relative isolate overflow-hidden rounded-[32px] px-5 py-10 sm:px-12 lg:py-14" style={{ background: 'linear-gradient(168deg, rgb(255 255 255 / .16), transparent 38%), #2a1f25', color: '#fff6f8', boxShadow: 'inset 0 1px 0 rgb(255 255 255 / .5), 0 40px 70px -40px #2a1f25' }}>
          <i className="glow absolute -top-1/3 right-[-10%] -z-10 size-[70%] rounded-full" style={{ background: 'radial-gradient(closest-side, #d08c9b, transparent)' }} /><i className="glow absolute -bottom-1/2 left-[-5%] -z-10 size-[75%] rounded-full" style={{ background: 'radial-gradient(closest-side, #7a4b57, transparent)', animationDelay: '-7s' }} />
          <div className="grid items-center gap-12 lg:grid-cols-[1fr_1.02fr] lg:gap-14">
            <div>
              <h1 className="!text-[clamp(40px,4.8vw,70px)] !leading-[.98]">{['Every order.', 'Every rupee.', 'Under control.'].map((l, i) => <span key={l} className="block overflow-hidden pb-[.1em]"><motion.span className="block" initial={{ y: '105%' }} animate={{ y: 0 }} transition={{ duration: 0.9, delay: 0.1 + i * 0.16, ease: [0.22, 1, 0.36, 1] }} style={i === 2 ? { color: '#f1d6dc' } : undefined}>{l}</motion.span></span>)}</h1>
              <p className="mt-6 max-w-[38ch] text-[19px] leading-relaxed" style={{ color: '#f1d6dc' }}>Bhavya Sales Corporation runs buying, stock, sales, accounts and people from one place.</p>
            </div>
            <Preview />
          </div>
        </div>
      </section>
      <div className="relative isolate overflow-hidden">
        <Order />
        <section className={`${wide} grid items-center gap-x-14 gap-y-10 py-20 lg:grid-cols-[1fr_1.55fr] lg:py-28`}>
          <h2 className={`${big} max-w-[14ch]`}>The rules hold, whoever is at the desk.</h2>
          <dl className="grid gap-4 sm:grid-cols-2 lg:gap-5">{RULES.map(([a, b]) => <div key={a} className="pane rounded-3xl p-6 sm:p-7"><dt className="display text-[22px]">{a}</dt><dd className="soft mt-2.5 text-[17px]">{b}</dd></div>)}</dl>
        </section>
      </div>
    </Site>
  )
}

/** A dashboard's name on its own blue. */
const Cell = ({ d, dock }: { d: Door; dock?: boolean }) => (
  <Link to={`/enter/${d.key}/login`} data-line={d.line} className={cx('sheet group flex h-full gap-5 rounded-[20px] p-5 transition-transform duration-300 hover:-translate-y-1 sm:p-[26px]', dock ? 'items-center' : 'flex-col sm:min-h-[184px]')}>
    <Waves />
    <div className="flex-1"><h2 className="!text-[23px]">{d.name}</h2><p className="mt-2 max-w-[60ch] text-[15.5px] leading-normal" style={{ color: 'var(--on-sheet)' }}>{d.text}</p></div>
    <ArrowRight size={20} className="shrink-0 self-end transition-transform duration-300 group-hover:translate-x-1" />
  </Link>
)
/** The fifteen dashboards, five rows of three, and the supplier portal beneath them. */
export function Dashboards() {
  useEffect(() => { document.title = 'Dashboards, Bhavya Sales Corporation'; return () => { document.title = 'Bhavya Sales Corporation' } }, [])
  return (
    <Site plain>
      <div className={`${wide} pt-10 pb-20 sm:pt-14`}>
        <h1 className="!text-[clamp(36px,5vw,64px)]">Dashboards</h1>
        <p className="soft mt-3 mb-10 text-[18px]">Choose yours to sign in.</p>
        <ul id="dashboards" className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 lg:gap-5">{DOORS.map((d) => <li key={d.key}><Cell d={d} /></li>)}</ul>
        <div className="mt-4 lg:mt-5"><Cell d={SUPPLIER} dock /></div>
      </div>
    </Site>
  )
}
