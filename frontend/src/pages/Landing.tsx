import { ArrowRight } from 'lucide-react'
import { useEffect, useState, type ReactNode } from 'react'
import { Link, NavLink, useNavigate } from 'react-router-dom'
import { DOORS, SUPPLIER, type Door } from '@/lib/doors'
import { useSession } from '@/lib/session'
import { Btn, cx } from '@/ui/kit'
import { CoPowered, Logo } from '@/ui/logo'
import { Room, Street } from '@/ui/rooms'

const wide = 'mx-auto max-w-[1240px] px-5 sm:px-8'
const big = '!text-[clamp(30px,3.9vw,50px)]'

/** The frame both public pages share. They always wear the light palette. */
function Site({ children, dark }: { children: ReactNode; dark?: boolean }) {
  const { me } = useSession(), nav = useNavigate(), [top, set] = useState(true)
  const clear = top && dark
  return (
    <div data-theme="light" data-line="sales" className="h-full overflow-y-auto" style={{ background: 'var(--bg)', color: 'var(--ink)' }} onScroll={(e) => set(e.currentTarget.scrollTop < 40)}>
      <header className="sticky top-0 z-40 transition-colors duration-300" style={clear ? { background: '#1e3a34', color: '#f6ead6' } : { background: 'var(--bg)', color: 'var(--ink)', boxShadow: top ? 'none' : '0 1px 0 var(--rule-strong)' }}>
        <div className={`${wide} flex h-[72px] items-center gap-4`}>
          <Link to="/" className="truncate"><Logo size={32} /></Link><span className="flex-1" />
          <NavLink to="/dashboards" className="shrink-0 rounded-xl border px-4 py-2 font-semibold transition-colors aria-[current=page]:hidden" style={{ borderColor: 'currentColor' }}>Dashboards</NavLink>
          {me && <Btn tone="white" className="hidden sm:inline-flex" onClick={() => nav(me.home)}>My workspace</Btn>}
        </div>
      </header>
      <main>{children}</main>
      <footer style={{ background: '#1e3a34', color: '#f6ead6' }}><div className={`${wide} flex flex-wrap items-center gap-x-8 gap-y-4 py-9`}><Logo size={26} /><span className="flex-1" /><Link to="/dashboards" className="hover:underline">Dashboards</Link><Link to="/forgot" className="hover:underline">Forgot password</Link><CoPowered /></div></footer>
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
  const [at, set] = useState(2)
  return (
    <section style={{ background: 'var(--cream)' }}>
      <div className={`${wide} grid gap-x-16 gap-y-10 py-20 lg:grid-cols-[1fr_400px] lg:py-28`}>
        <div>
          <h2 className={`${big} max-w-[16ch]`}>One order, one record, every team.</h2>
          <ol className="mt-9">{STEPS.map(([a, b], i) => (
            <li key={a} className="border-t" style={{ borderColor: '#d9c9a8' }}><button onClick={() => set(i)} aria-expanded={i === at} className="group flex w-full items-baseline gap-5 py-4 text-left">
              <span className="num w-6 shrink-0 font-semibold" style={{ color: 'var(--purchase-tone)' }}>{i + 1}</span>
              <span className="flex-1"><span className={cx('display block text-[23px] transition-colors', i !== at && 'opacity-75 group-hover:opacity-100')}>{a}</span>{i === at && <span className="mt-1.5 block max-w-[52ch] text-[17px]" style={{ color: 'var(--soft)' }}>{b}</span>}</span>
            </button></li>))}</ol>
        </div>
        <div className="self-center" aria-live="polite">
          <article className="rounded-t-2xl px-7 pt-7 pb-9" style={{ background: 'var(--card)', boxShadow: 'var(--shadow-lg)', clipPath: 'polygon(0 0,100% 0,100% calc(100% - 12px),95% 100%,90% calc(100% - 12px),85% 100%,80% calc(100% - 12px),75% 100%,70% calc(100% - 12px),65% 100%,60% calc(100% - 12px),55% 100%,50% calc(100% - 12px),45% 100%,40% calc(100% - 12px),35% 100%,30% calc(100% - 12px),25% 100%,20% calc(100% - 12px),15% 100%,10% calc(100% - 12px),5% 100%,0 calc(100% - 12px))' }}>
            <p className="display text-[24px]">Order record</p><p className="soft text-[14px]">An example, with example quantities</p>
            <ul className="mt-5">{STEPS.map(([a, , c, e], i) => (
              <li key={a} className="flex items-start gap-3.5 border-t border-dashed py-3 transition-opacity" style={{ borderColor: 'var(--rule-strong)', opacity: i <= at ? 1 : 0.38 }}>
                <i className="mt-1.5 size-3 shrink-0 rounded-full border-2" style={{ borderColor: '#3e5f57', background: i <= at ? '#3e5f57' : 'transparent' }} /><span className="flex-1"><b className="block leading-tight">{i <= at ? c : a}</b>{i <= at && <span className="soft text-[14px]">{e}</span>}</span>
              </li>))}</ul>
          </article>
        </div>
      </div>
    </section>
  )
}

const RULES = [['Nobody approves their own request', 'It goes to the next role, by amount.'], ['Stock moves only with a posted document', 'Buyers and suppliers cannot change a quantity.'], ['Every change keeps its history', 'Who, when, and the value before and after.'], ['People see their own work', 'The administrator decides who opens which dashboard.']]
export default function Landing() {
  const { me } = useSession(), nav = useNavigate()
  return (
    <Site dark>
      <section className="overflow-hidden" style={{ background: '#1e3a34', color: '#f6ead6' }}>
        <div className={`${wide} pt-14 sm:pt-20`}>
          <h1 className="max-w-[13ch] !text-[clamp(44px,7.2vw,96px)] !leading-[.98]">From the truck to the customer.</h1>
          <div className="mt-7 flex flex-wrap items-end justify-between gap-x-12 gap-y-7">
            <p className="max-w-[46ch] text-[19px] leading-relaxed" style={{ color: '#d9d2c1' }}>Buying, stock, sales, accounts and people at Bhavya Sales Corporation, kept in one place.</p>
            <div className="flex flex-wrap gap-3">{me && <Btn tone="glass" size="lg" onClick={() => nav(me.home)}>My workspace</Btn>}<Btn tone="white" size="lg" go onClick={() => nav('/dashboards')}>Open dashboards</Btn></div>
          </div>
        </div>
        <div className="mt-12 -mb-px overflow-hidden sm:mt-16"><Street className="ml-[-290px] block h-auto w-[1240px] max-w-none overflow-visible sm:ml-0 sm:w-full" /></div>
      </section>
      <Order />
      <section className={`${wide} grid gap-x-16 gap-y-10 py-20 lg:grid-cols-[1fr_1.35fr] lg:py-28`}>
        <h2 className={`${big} max-w-[14ch]`}>The rules hold, whoever is at the desk.</h2>
        <dl>{RULES.map(([a, b]) => <div key={a} className="grid gap-x-8 gap-y-1 border-t py-5 sm:grid-cols-2" style={{ borderColor: 'var(--rule-strong)' }}><dt className="display text-[20px]">{a}</dt><dd className="soft text-[17px]">{b}</dd></div>)}</dl>
      </section>
    </Site>
  )
}

const Cell = ({ d, dock }: { d: Door; dock?: boolean }) => (
  <Link to={`/enter/${d.key}/login`} data-line={d.line} className={cx('group flex h-full overflow-hidden rounded-lg', dock ? 'flex-col sm:flex-row' : 'flex-col')} style={{ background: 'var(--card)' }}>
    <span className={cx('relative block overflow-hidden', dock ? 'sm:w-1/2 lg:w-[34%]' : '')} style={{ background: 'var(--line)' }}>
      <span className="absolute inset-0 opacity-0 transition-opacity duration-300 group-hover:opacity-100 group-focus-visible:opacity-100" style={{ background: 'radial-gradient(ellipse at 50% 0, rgb(246 234 214 / .5), transparent 72%)' }} />
      <Room k={d.key} className="relative block h-auto w-full" />
    </span>
    <span className="flex flex-1 items-center gap-4 px-5 py-4"><span className="flex-1"><h2 className="!text-[20px]">{d.name}</h2><span className="soft mt-1 block text-[15px] leading-snug">{d.text}</span></span><ArrowRight size={20} className="shrink-0 transition-transform duration-300 group-hover:translate-x-1" style={{ color: 'var(--tone)' }} /></span>
  </Link>
)
/** The fifteen dashboards as rooms of one building, five floors of three. The supplier portal is the loading bay. */
export function Dashboards() {
  useEffect(() => { document.title = 'Dashboards, Bhavya Sales Corporation'; return () => { document.title = 'Bhavya Sales Corporation' } }, [])
  return (
    <Site>
      <div className={`${wide} pt-10 pb-20 sm:pt-14`}>
        <h1 className="!text-[clamp(36px,5vw,64px)]">Dashboards</h1>
        <p className="soft mt-3 mb-10 text-[18px]">Choose yours to sign in.</p>
        <div className="mx-auto h-4 w-[calc(100%-28px)] rounded-t-md" style={{ background: '#8c7a5a' }} />
        <div className="rounded-lg p-2.5 sm:p-3.5" style={{ background: '#d9d2c1' }}>
          <ul id="dashboards" className="grid gap-2.5 sm:grid-cols-2 sm:gap-3.5 lg:grid-cols-3">{DOORS.map((d) => <li key={d.key}><Cell d={d} /></li>)}</ul>
          <div className="mt-2.5 sm:mt-3.5"><Cell d={SUPPLIER} dock /></div>
        </div>
      </div>
    </Site>
  )
}
