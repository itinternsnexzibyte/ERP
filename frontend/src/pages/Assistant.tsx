import { Bot, Send } from 'lucide-react'
import { useState } from 'react'
import { useMe } from '@/lib/session'
import { Icon } from '@/ui/icons'
import { Btn, cx, Empty, Flag, Page, Panel, Tag } from '@/ui/kit'

/* The AI screens. Only the screens: nothing here calls a server, and nothing here shows a made-up answer or figure. */
const NOT_YET = 'AI is not connected yet.'
const CARDS: Record<string, [string, string, string][]> = {
  owner: [['sparkles', 'Business summary', 'A short daily reading of sales, cash and stock'], ['trending-up', 'Sales forecast', 'Expected sales for the coming weeks'], ['triangle-alert', 'Unusual entries', 'Bills, prices or payments that look out of place']],
  accounts: [['wallet', 'Payment prediction', 'When each customer is likely to pay'], ['search-check', 'Entry check', 'Vouchers that may be in the wrong account']],
  sales: [['target', 'Deal score', 'Which open deals are most likely to be won'], ['user-search', 'Next best action', 'Who to call or visit first']],
  purchase: [['tags', 'Price advice', 'When a supplier price is above the usual'], ['truck', 'Late delivery risk', 'Orders that may arrive late']],
  inventory: [['boxes', 'Demand forecast', 'What will sell, by product and month'], ['hourglass', 'Slow stock advice', 'What to discount, return or stop buying']],
  hr: [['user-search', 'CV shortlist', 'Candidates who fit an open position'], ['calendar-clock', 'Attendance patterns', 'Changes worth a conversation']],
  performance: [['trophy', 'Coaching notes', 'Strengths and gaps for each salesperson']],
  bank: [['coins', 'Cash forecast', 'Money in and out for the next weeks'], ['git-compare', 'Match suggestions', 'Bank lines paired with receipts and payments']],
  make: [['factory', 'Production plan', 'What to make first and on which machine'], ['microscope', 'Defect patterns', 'Stages and materials behind rejections']],
  service: [['wrench', 'Fault suggestions', 'Likely cause and parts for a request'], ['clock', 'Visit time', 'How long a job usually takes']],
  marketing: [['star', 'Lead score', 'Which leads to call first'], ['megaphone', 'Campaign advice', 'Where the next rupee works best']],
  audit: [['siren', 'Risk review', 'Entries an auditor would open first']],
  admin: [['shield-alert', 'Access review', 'Permissions that people do not use']],
}
export function AiCards({ area }: { area: string }) {
  const list = CARDS[area]
  if (!list) return null
  return <section className="mt-1"><div className="mb-3 flex items-center gap-3"><h2>AI insights</h2><Tag v="Not connected yet" tone="warn" /></div><div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">{list.map(([i, t, x]) => <article key={t} className="rounded-2xl border border-dashed p-4" style={{ borderColor: 'var(--rule-strong)' }}><p className="flex items-center gap-2.5 font-semibold"><span style={{ color: 'var(--tone)' }}><Icon name={i} size={18} /></span>{t}</p><p className="soft mt-1 text-[13.5px]">{x}</p><p className="faint mt-3 text-[13px]">No result to show</p></article>)}</div></section>
}

const ASK = ['Which customers are past their credit days?', 'What sold best this month?', 'Which items are running low?', 'How much cash do we expect this week?']
export function Assistant() {
  const me = useMe(), [list, set] = useState<string[]>([]), [t, setT] = useState('')
  const send = (x: string) => { if (x.trim()) { set((l) => [...l, x.trim()]); setT('') } }
  return (
    <Page title="Assistant" sub="Ask about your records in plain words.">
      <Flag tone="warn">{NOT_YET} You can look around, but questions are not sent anywhere and are not answered.</Flag>
      <div className="card mt-4 flex h-[max(430px,calc(100dvh-330px))] flex-col">
        <div className="flex flex-1 flex-col gap-3 overflow-auto p-5">
          {!list.length && <div className="m-auto grid max-w-xl justify-items-center gap-5 text-center"><span className="grid size-16 place-items-center rounded-2xl" style={{ background: 'var(--deep)', color: 'var(--tone)' }}><Bot size={32} /></span><p className="display text-[24px]">Hello {me.name.split(' ')[0]}</p><div className="flex flex-wrap justify-center gap-2">{ASK.map((x) => <button key={x} className="btn btn-sm" onClick={() => send(x)}>{x}</button>)}</div></div>}
          {list.map((x, i) => <div key={i} className="grid gap-2"><p className="max-w-[80%] self-end justify-self-end rounded-2xl px-4 py-2.5" style={{ background: 'var(--line)', color: 'var(--on-line)' }}>{x}</p><p className="soft flex max-w-[80%] items-center gap-2 rounded-2xl px-4 py-2.5" style={{ background: 'var(--sunk)' }}><Bot size={17} />{NOT_YET} This question was not sent.</p></div>)}
        </div>
        <form className="flex gap-2 border-t p-4 rule" onSubmit={(e) => { e.preventDefault(); send(t) }}><input className="input" placeholder="Type a question" aria-label="Question" value={t} onChange={(e) => setT(e.target.value)} /><Btn tone="primary" aria-label="Send" onClick={() => send(t)}><Send size={16} /></Btn></form>
      </div>
    </Page>
  )
}

export function AiCalls() {
  const [tab, set] = useState('Agents')
  return (
    <Page title="AI calling" sub="Voice agents that call customers and take orders.">
      <Flag tone="warn">{NOT_YET} No call can be made from this screen. Calls made by your team are kept in the call register.</Flag>
      <div className="mt-4 flex gap-2">{['Agents', 'Call queue', 'Recordings'].map((x) => <button key={x} className={cx('btn btn-sm')} aria-pressed={x === tab} style={x === tab ? { background: 'var(--line)', color: 'var(--on-line)' } : undefined} onClick={() => set(x)}>{x}</button>)}</div>
      <div className="mt-4 grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_360px]">
        <div className="card">{tab === 'Agents' ? <Empty title="No voice agents" icon="bot">Reminder, order-taking and feedback agents will be listed here.</Empty> : tab === 'Call queue' ? <Empty title="No calls in the queue" icon="phone-call">Calls to make, with the best time for each customer.</Empty> : <Empty title="No recordings" icon="mic">Recordings with a written summary of each call.</Empty>}</div>
        <Panel title="New agent"><fieldset disabled className="grid gap-3 px-[18px] pt-1 pb-5 opacity-60">{['Purpose', 'Language', 'Voice', 'Calling hours'].map((x) => <label key={x} className="grid gap-1.5"><span className="label">{x}</span><input className="input" /></label>)}<button className="btn btn-primary btn-lg">Create agent</button></fieldset></Panel>
      </div>
    </Page>
  )
}
