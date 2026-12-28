import { AnimatePresence, motion, useReducedMotion } from 'motion/react'
import { Pause, Play } from 'lucide-react'
import { useEffect, useState, type ReactNode } from 'react'
import { useNavigate } from 'react-router-dom'
import { useNeon, useSession } from '@/lib/session'
import { Icon } from '@/ui/icons'
import { Btn, cx, ease } from '@/ui/kit'
import { CoPowered, Logo } from '@/ui/logo'

/* One order, followed through the four systems. The figures belong to the illustration and are labelled as such. */
const LINE: Record<string, [string, string, string]> = { sales: ['Sales', '#8b5cf6', '#3b1180'], inventory: ['Inventory', '#14b8a6', '#00443d'], purchase: ['Purchase', '#ff7a3d', '#7a2503'], supplier: ['Supplier portal', '#4f93ff', '#0d3677'], accounts: ['Accounts', '#e0a52e', '#5c3a08'] }
interface Stop { line: string; name: string; title: string; text: string; card: [string, string, string]; rows: [string, string][]; x: number; y: number }
const STOPS: Stop[] = [
  { line: 'sales', name: 'Order', title: 'A salesperson confirms an order', text: 'Price, credit and stock are checked before it can be confirmed.', card: ['Sales order', 'Confirmed', '100 LED panels'], rows: [['Credit', 'Within the limit'], ['In stock', '60 of 100'], ['Reserved', '60']], x: 60, y: 250 },
  { line: 'inventory', name: 'Shortage', title: 'The warehouse is 40 short', text: 'The 60 in stock are held for this customer. The missing 40 become a request to buy.', card: ['Requisition', 'Raised by the system', '40 LED panels'], rows: [['For order', 'Linked'], ['Already coming', '0'], ['To buy', '40']], x: 215, y: 250 },
  { line: 'purchase', name: 'RFQ', title: 'Three suppliers are asked for a price', text: 'Each one answers in the portal and cannot see the others.', card: ['Request for quotation', 'Sent', '3 suppliers'], rows: [['Supplier A', 'Rs 196'], ['Supplier B', 'Rs 204'], ['Supplier C', 'Waiting']], x: 345, y: 120 },
  { line: 'purchase', name: 'Approval', title: 'A manager approves the choice', text: 'Offers sit side by side: landed cost, delivery days, past quality.', card: ['Purchase order', 'Approved', 'Supplier A'], rows: [['Best price', 'Yes'], ['Delivery', '4 days'], ['Approved by', 'Purchase manager']], x: 505, y: 120 },
  { line: 'supplier', name: 'Shipment', title: 'The supplier confirms and ships', text: 'Vehicle, tracking and expected date go straight to the store. Stock does not move yet.', card: ['Shipment', 'On the way', '40 LED panels'], rows: [['Expected', 'Thursday'], ['Vehicle', 'Added'], ['Stock changed', 'No']], x: 640, y: 60 },
  { line: 'inventory', name: 'Receipt', title: 'The store counts what arrived', text: 'Only a checked and approved receipt adds stock. The waiting order gets it first.', card: ['Goods receipt', 'Posted', '40 accepted'], rows: [['Received', '40'], ['Damaged', '0'], ['Reserved now', '100 of 100']], x: 790, y: 190 },
  { line: 'inventory', name: 'Dispatch', title: 'Picked, packed and sent', text: 'Barcodes are scanned while picking. The tax invoice is ready before the truck leaves.', card: ['Dispatch', 'Delivered', '100 LED panels'], rows: [['Picked', '100'], ['Packages', '10'], ['Invoice', 'Posted']], x: 935, y: 190 },
  { line: 'accounts', name: 'Paid', title: 'Accounts sees both sides', text: 'The customer owes, the supplier is owed, and the books already agree with the stock.', card: ['Receipt', 'Matched', 'Balance 0'], rows: [['Customer', 'Paid'], ['Supplier invoice', 'Matched 3 ways'], ['Stock and ledger', 'Agree']], x: 1080, y: 250 },
]
const SEG = ['M60 250H215', 'M215 250L345 120', 'M345 120H505', 'M505 120L565 60H640', 'M640 60H660L790 190', 'M790 190H935', 'M935 190L995 250H1080']

function Journey() {
  const [at, set] = useState(0), [run, setRun] = useState(true), still = useReducedMotion(), s = STOPS[at], [, bright, deep] = LINE[s.line]
  useEffect(() => { if (!run || still) return; const t = setTimeout(() => set((a) => (a + 1) % STOPS.length), 3600); return () => clearTimeout(t) }, [at, run, still])
  return (
    <motion.section className="relative overflow-hidden text-white" animate={{ backgroundColor: deep }} initial={false} transition={{ duration: 0.9, ease }}>
      <div className="mx-auto grid max-w-[1240px] gap-x-12 gap-y-6 px-5 pt-28 pb-8 sm:px-8 lg:grid-cols-[1fr_410px] lg:pt-32">
        <div className="self-center">
          <h1 className="!text-[clamp(38px,5.4vw,70px)] !leading-[1]">Follow one order from enquiry to paid.</h1>
          <p className="mt-5 max-w-[42ch] text-[18px] leading-relaxed text-white/80">Sales, inventory, purchase and your suppliers work on the same records. When one team finishes, the next one already has it.</p>
          <Enter />
        </div>
        <div className="relative min-h-[322px]">
          <AnimatePresence mode="popLayout" initial={false}>
            <motion.article key={at} initial={{ opacity: 0, x: 90, rotate: 3 }} animate={{ opacity: 1, x: 0, rotate: 0 }} exit={{ opacity: 0, x: -90, rotate: -3 }} transition={{ duration: 0.55, ease }} className="overflow-hidden rounded-3xl bg-white text-[#1b1726] shadow-2xl">
              <div className="px-6 pt-5 pb-4 text-white" style={{ background: bright, color: '#150d26' }}><div className="flex justify-between text-[14px] font-semibold"><span>{s.card[0]}</span><span>{LINE[s.line][0]}</span></div><p className="display mt-1 text-[27px]">{s.card[2]}</p></div>
              <div className="px-6 py-4"><span className="inline-flex items-center gap-2 font-bold"><motion.i initial={{ scale: 0 }} animate={{ scale: 1 }} transition={{ delay: 0.3, type: 'spring', stiffness: 400 }} className="grid size-6 place-items-center rounded-full text-white" style={{ background: deep }}><Icon name="check" size={14} /></motion.i>{s.card[1]}</span>
                <dl className="mt-3">{s.rows.map(([a, b], i) => <motion.div key={a} initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.22 + i * 0.09 }} className="flex justify-between border-t border-black/10 py-2.5"><dt className="text-[#5d5870]">{a}</dt><dd className="font-bold">{b}</dd></motion.div>)}</dl></div>
            </motion.article>
          </AnimatePresence>
        </div>
      </div>
      <div className="mx-auto max-w-[1240px] px-5 pb-12 sm:px-8">
        <div className="hidden md:block">
          <svg viewBox="0 0 1140 320" className="w-full" role="group" aria-label="Stages of the order">
            {SEG.map((d, i) => <path key={i} d={d} fill="none" stroke="#fff" strokeOpacity=".16" strokeWidth="13" strokeLinecap="round" />)}
            {SEG.map((d, i) => <motion.path key={i} d={d} fill="none" stroke={LINE[STOPS[i + 1].line][1]} strokeWidth="13" strokeLinecap="round" initial={false} animate={{ pathLength: at > i ? 1 : 0, opacity: at > i ? 1 : 0 }} transition={{ pathLength: { duration: 0.8, ease }, opacity: { duration: 0.05 } }} />)}
            {STOPS.map((p, i) => (
              <g key={i} role="button" tabIndex={0} aria-label={p.title} aria-pressed={i === at} className="cursor-pointer outline-none [&:focus-visible>circle]:stroke-[#ffe066]" onClick={() => { set(i); setRun(false) }} onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); set(i); setRun(false) } }}>
                <circle cx={p.x} cy={p.y} r="34" fill="transparent" />
                {i === at && <motion.circle cx={p.x} cy={p.y} fill="none" stroke="#fff" strokeWidth="2" initial={{ r: 16, opacity: 0.9 }} animate={{ r: 38, opacity: 0 }} transition={{ duration: 1.5, repeat: Infinity }} />}
                <motion.circle cx={p.x} cy={p.y} stroke="#fff" strokeWidth="6" initial={false} animate={{ r: i === at ? 20 : 14, fill: i <= at ? LINE[p.line][1] : deep }} transition={{ type: 'spring', stiffness: 320, damping: 18 }} />
                <text x={p.x} y={p.y + 48} textAnchor="middle" fill="#fff" fontSize="18" fontWeight={i === at ? 800 : 500} opacity={i === at ? 1 : 0.72}>{p.name}</text>
              </g>
            ))}
          </svg>
        </div>
        <div className="flex gap-2 overflow-x-auto pb-4 no-bar md:hidden">{STOPS.map((p, i) => <button key={i} onClick={() => { set(i); setRun(false) }} className={cx('shrink-0 rounded-full px-4 py-2.5 font-semibold transition-colors', i === at ? 'bg-white text-[#1b1726]' : 'bg-white/15')}>{p.name}</button>)}</div>
        <div className="flex items-start gap-5 border-t border-white/20 pt-5">
          <button className="btn btn-glass btn-icon shrink-0 !rounded-full" onClick={() => setRun(!run)} aria-label={run ? 'Pause the tour' : 'Play the tour'}>{run ? <Pause size={16} /> : <Play size={16} />}</button>
          <div aria-live={run ? 'off' : 'polite'}><p className="display text-[21px]">{s.title}</p><p className="mt-0.5 max-w-[70ch] text-white/80">{s.text}</p><p className="mt-2 text-[13px] text-white/55">An illustration with example quantities.</p></div>
        </div>
      </div>
    </motion.section>
  )
}

function Enter() {
  const { me } = useSession(), nav = useNavigate(), neon = useNeon()
  return <div className="mt-8 flex flex-wrap gap-3">{me ? <Btn tone="white" size="lg" go onClick={() => nav(me.home)}>Open your workspace</Btn> : <><Btn tone="white" size="lg" go onClick={() => nav('/login')}>Sign in</Btn>{neon && <Btn tone="glass" size="lg" onClick={() => nav('/signup')}>Sign up</Btn>}<Btn tone="glass" size="lg" onClick={() => nav('/supplier/login')}>Supplier sign in</Btn></>}</div>
}

const Bar = ({ w, c = 'var(--l)', d = 0 }: { w: number; c?: string; d?: number }) => <span className="block h-3 rounded-r" style={{ background: '#eceaf1' }}><motion.i className="block h-full rounded-r" style={{ background: c }} initial={{ width: 0 }} animate={{ width: `${w}%` }} transition={{ duration: 0.9, ease, delay: 0.15 + d }} /></span>
const Shot = ({ title, children }: { title: string; children: ReactNode }) => <div className="overflow-hidden rounded-[22px] bg-[#f6f5f8] text-[#1b1726] shadow-2xl"><div className="flex items-center gap-2 px-5 py-3 text-white" style={{ background: 'var(--d)' }}><b className="flex-1">{title}</b><i className="h-2.5 w-20 rounded-full bg-white/25" /><i className="size-6 rounded-full bg-white/30" /></div><div className="p-4 sm:p-5">{children}</div></div>
const tile = 'rounded-xl bg-white p-3.5 shadow-sm'
const SCREENS: { key: string; head: string; points: string[]; shot: ReactNode }[] = [
  { key: 'sales', head: 'Leads, visits, quotations and collections', points: ['Pipeline board you drag, and a 360 degree page for every customer', 'Visit planner with a map, route order and check-in on site', 'Quotations with live stock, allowed discount and approval', 'Orders stop by themselves when a customer is past the credit rule'],
    shot: <Shot title="Pipeline"><div className="grid grid-cols-3 gap-2.5">{[['Qualified', ['Showroom lights', 'School rewiring']], ['Proposal', ['Hotel fit-out', 'Villa conduits', 'Clinic panels']], ['Won', ['Office floor']]].map(([h, c], i) => <div key={h as string}><p className="mb-2 text-[13px] font-bold">{h}</p>{(c as string[]).map((x, n) => <motion.div key={x} initial={{ opacity: 0, y: 26 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: i * 0.12 + n * 0.08, ease, duration: 0.5 }} className={cx(tile, 'mb-2.5')}><i className="mb-2 block h-1.5 w-8 rounded-full" style={{ background: 'var(--l)' }} /><p className="text-[13.5px] leading-tight font-semibold">{x}</p><i className="mt-3 block h-2 w-3/5 rounded-full bg-[#e6e3ec]" /></motion.div>)}</div>)}</div></Shot> },
  { key: 'inventory', head: 'Every unit, and why it moved', points: ['Free, reserved, blocked, damaged and in-transit stock kept apart', 'Receive, inspect, pick and count with a barcode scanner or a phone camera', 'Bins, batches, serial numbers, expiry and slow stock', 'A ledger that only grows: corrections are new entries'],
    shot: <Shot title="Stock on hand"><div className="grid gap-2.5">{[['Cat 6 cable', 78, 12], ['LED batten 20 W', 54, 26], ['MCB 16 A', 33, 9], ['Conduit 25 mm', 88, 4]].map(([n, a, b], i) => <div key={n as string} className={tile}><div className="mb-2 flex justify-between text-[13.5px] font-semibold"><span>{n}</span><span className="text-[#5d5870]">free and reserved</span></div><span className="flex gap-[2px]"><motion.i className="block h-3.5" style={{ background: 'var(--l)' }} initial={{ width: 0 }} animate={{ width: `${a}%` }} transition={{ duration: 0.8, ease, delay: i * 0.1 }} /><motion.i className="block h-3.5 rounded-r" style={{ background: 'var(--d)' }} initial={{ width: 0 }} animate={{ width: `${b}%` }} transition={{ duration: 0.8, ease, delay: 0.2 + i * 0.1 }} /></span></div>)}</div></Shot> },
  { key: 'purchase', head: 'From shortage to the right supplier', points: ['Shortages and reorder levels raise requisitions without duplicates', 'Offers compared on landed cost, delivery, quality and terms', 'Approval levels you set by amount and role', 'Order, receipt and invoice matched before anything is paid'],
    shot: <Shot title="Compare offers"><div className="grid grid-cols-3 gap-2.5">{[['Supplier A', 92, 1], ['Supplier B', 78, 0], ['Supplier C', 64, 0]].map(([n, v, best], i) => <motion.div key={n as string} initial={{ opacity: 0, y: 30 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: i * 0.1, duration: 0.5, ease }} className={tile} style={best ? { boxShadow: '0 0 0 3px var(--l)' } : undefined}><p className="text-[13.5px] font-bold">{n}</p><p className="display my-2 text-[30px]">{v}</p>{['Price', 'Delivery', 'Quality'].map((x, k) => <div key={x} className="mb-2 text-[12.5px]">{x}<Bar w={Math.max(20, (v as number) - k * 9 + i * 7)} d={i * 0.1} /></div>)}{!!best && <span className="mt-1 inline-block rounded-full px-2.5 py-1 text-[12.5px] font-bold text-white" style={{ background: 'var(--d)' }}>Best offer</span>}</motion.div>)}</div></Shot> },
  { key: 'supplier', head: 'A separate door for suppliers', points: ['Their own sign-in, and only their own records', 'Quote, confirm, ship and invoice without an e-mail thread', 'Invoice and payment status without a phone call', 'New bank details wait for your approval'],
    shot: <Shot title="Supplier portal"><div className="grid gap-2.5">{[['Request to quote', 'Answer by Friday', 'file-question'], ['Purchase order', 'Confirm the delivery date', 'shopping-cart'], ['Shipment', 'On the way, due Thursday', 'truck'], ['Invoice', 'Matched, payment planned', 'receipt-text']].map(([a, b, c], i) => <motion.div key={a} initial={{ opacity: 0, x: 40 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: i * 0.1, duration: 0.5, ease }} className={cx(tile, 'flex items-center gap-3')}><span className="grid size-10 place-items-center rounded-xl text-white" style={{ background: 'var(--d)' }}><Icon name={c} /></span><span className="flex-1"><b className="block text-[14px]">{a}</b><span className="text-[13px] text-[#5d5870]">{b}</span></span><Icon name="arrow-right" /></motion.div>)}</div></Shot> },
]
function Systems() {
  const [k, set] = useState('sales'), s = SCREENS.find((x) => x.key === k)!, [, bright, deep] = LINE[k]
  return (
    <section id="systems" className="relative overflow-hidden">
      <AnimatePresence initial={false}><motion.div key={k} className="absolute inset-0" style={{ background: bright }} initial={{ clipPath: 'polygon(0 0,0 0,-20% 100%,-20% 100%)' }} animate={{ clipPath: 'polygon(0 0,125% 0,105% 100%,-20% 100%)' }} exit={{ opacity: 0.99 }} transition={{ duration: 0.75, ease }} /></AnimatePresence>
      <div className="relative mx-auto max-w-[1240px] px-5 py-20 text-[#150d26] sm:px-8" style={{ ['--l' as any]: bright, ['--d' as any]: deep }}>
        <h2 className="!text-[clamp(30px,3.8vw,48px)]">Four systems, one set of records</h2>
        <div className="mt-7 flex gap-2 overflow-x-auto pb-2 no-bar" role="tablist">{SCREENS.map((x) => <button key={x.key} role="tab" aria-selected={x.key === k} onClick={() => set(x.key)} className="relative shrink-0 rounded-full px-5 py-3 text-[16px] font-bold">{x.key === k && <motion.span layoutId="sys" className="absolute inset-0 rounded-full" style={{ background: deep }} transition={{ type: 'spring', stiffness: 380, damping: 32 }} />}<span className="relative transition-colors" style={{ color: x.key === k ? '#fff' : '#150d26' }}>{LINE[x.key][0]}</span></button>)}</div>
        <AnimatePresence mode="wait" initial={false}>
          <motion.div key={k} initial={{ opacity: 0, y: 26 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -16 }} transition={{ duration: 0.35, ease }} className="mt-8 grid items-center gap-10 lg:grid-cols-[1fr_1.15fr]">
            <div><h3 className="display !text-[clamp(24px,2.6vw,34px)] !font-extrabold">{s.head}</h3><ul className="mt-5 grid gap-3.5 text-[17px] font-medium">{s.points.map((p) => <li key={p} className="flex gap-3"><span className="mt-1 grid size-5 shrink-0 place-items-center rounded-full text-white" style={{ background: deep }}><Icon name="check" size={12} /></span>{p}</li>)}</ul></div>
            <div aria-hidden>{s.shot}</div>
          </motion.div>
        </AnimatePresence>
      </div>
    </section>
  )
}

const RULES = [['shield', 'Nobody approves their own request', 'Requests go to the next role by amount. The owner can always step in.'], ['lock', 'Stock moves only with a posted document', 'Purchase and suppliers cannot change a quantity.'], ['scroll', 'Every change keeps its history', 'Who, when, and the value before and after.'], ['building', 'Companies stay apart', 'One sign-in can open several companies. Their data never mixes.']]
export default function Landing() {
  const { me } = useSession(), nav = useNavigate(), [top, set] = useState(true)
  return (
    <div className="h-full overflow-y-auto bg-white text-[#1b1726]" onScroll={(e) => set(e.currentTarget.scrollTop < 60)}>
      <header className={cx('fixed inset-x-0 top-0 z-40 transition-colors duration-300', top ? 'text-white' : 'bg-white text-[#1b1726] shadow-lg')}>
        <div className="mx-auto flex h-[68px] max-w-[1240px] items-center gap-3 px-5 sm:px-8"><Logo size={32} /><span className="flex-1" /><a href="#systems" className="mr-3 hidden font-semibold hover:underline md:block">Systems</a><a href="#control" className="mr-3 hidden font-semibold hover:underline md:block">Control</a>
          {me ? <Btn tone={top ? 'white' : 'primary'} onClick={() => nav(me.home)}>Workspace</Btn> : <Btn tone={top ? 'white' : 'primary'} onClick={() => nav('/login')}>Sign in</Btn>}</div>
      </header>
      <main>
        <Journey />
        <Systems />
        <section id="control" className="mx-auto grid max-w-[1240px] gap-10 px-5 py-20 sm:px-8 lg:grid-cols-[1fr_1.7fr]">
          <h2 className="!text-[clamp(30px,3.8vw,48px)]">Control is built into the way it works</h2>
          <dl className="grid gap-x-12 gap-y-9 sm:grid-cols-2">{RULES.map(([i, a, b]) => <motion.div key={a} whileHover={{ x: 6 }}><dt className="flex items-center gap-3 text-[19px] font-bold"><span className="text-[#6d28d9]"><Icon name={i} size={24} /></span>{a}</dt><dd className="mt-1.5 text-[16px] text-[#5d5870]">{b}</dd></motion.div>)}</dl>
        </section>
        <section className="bg-[#7a2503] text-white"><div className="mx-auto flex max-w-[1240px] flex-wrap items-center justify-between gap-8 px-5 py-16 sm:px-8"><div><h2 className="!text-[clamp(28px,3.4vw,44px)]">Supply us? Your work is waiting inside.</h2><p className="mt-2 text-[17px] text-white/80">Requests, orders, deliveries and payments for your company only.</p></div><Btn tone="white" size="lg" go onClick={() => nav('/supplier/login')}>Supplier sign in</Btn></div></section>
      </main>
      <footer className="bg-[#1b0a08] text-white/70"><div className="mx-auto flex max-w-[1240px] flex-wrap items-center gap-x-8 gap-y-3 px-5 py-8 sm:px-8"><span className="text-white"><Logo size={26} /></span><span className="flex-1" /><button onClick={() => nav('/login')} className="hover:text-white">Staff sign in</button><button onClick={() => nav('/supplier/login')} className="hover:text-white">Supplier sign in</button><button onClick={() => nav('/forgot')} className="hover:text-white">Forgot password</button><CoPowered /></div></footer>
    </div>
  )
}
