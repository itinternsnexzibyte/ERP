import { useQueryClient } from '@tanstack/react-query'
import { CloudOff, CloudUpload } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api, qs } from '@/lib/api'
import { iso, moment, plus } from '@/lib/format'
import { drop, nameOf, roams, sendWaiting, useOffline } from '@/lib/offline'
import { useMe, useSession } from '@/lib/session'
import { Btn, Empty, Flag, Sheet, useToast } from '@/ui/kit'

export const dayPlan = (d: string, user: string) => `/visits${qs({ from: d, to: d, user_id: user, size: 100, sort: 'planned_at' })}`

/** Says when there is no internet and what still has to be sent. Sends it by itself. */
export function OfflineBar() {
  const { down, waiting, busy } = useOffline(), { can } = useSession(), me = useMe(), field = roams(me), [open, set] = useState(false), client = useQueryClient(), toast = useToast(), n = waiting.length
  const send = async () => {
    const r = await sendWaiting()
    if (r.sent) toast(`${r.sent} ${r.sent === 1 ? 'piece' : 'pieces'} of work sent.`)
    if (r.kept) toast(`${r.kept} could not be applied. What you typed is kept; look in your notifications.`, 'bad')
    if (r.sent || r.kept) client.invalidateQueries()
  }
  useEffect(() => {
    if (!field) return
    const again = () => { send(); client.invalidateQueries() }
    addEventListener('online', again)
    const t = setInterval(() => navigator.onLine && send(), 20000)
    return () => { removeEventListener('online', again); clearInterval(t) }
  }, [field]) // eslint-disable-line
  useEffect(() => { if (field && n) send() }, [field, n > 0]) // eslint-disable-line
  // Today's and tomorrow's plan, and what an order needs, are fetched ahead, so they are there on the road.
  useEffect(() => { if (field && navigator.onLine) { const user = can('lead.assign') ? '' : String(me.id), t = setTimeout(() => { for (const p of [dayPlan(iso(), user), dayPlan(plus(1), user), ...(can('order.edit') && can('customer.view') ? ['/sales/pocket'] : [])]) api(p).catch(() => {}) }, 4000); return () => clearTimeout(t) } }, [field, me.id]) // eslint-disable-line
  if (!field || (!down && !n)) return null
  return <>
    <button onClick={() => set(true)} className="tag tag-warn inline-flex h-9 items-center gap-2 !px-3" role="status" aria-label={down ? `No internet, ${n} waiting to be sent` : `${n} waiting to be sent`}>{down ? <CloudOff size={16} /> : <CloudUpload size={16} />}<span className="hidden sm:inline">{down ? 'No internet' : busy ? 'Sending' : 'To send'}</span>{n > 0 && <b className="num">{n}</b>}</button>
    <Sheet open={open} onClose={() => set(false)} title={down ? 'You are working without internet' : 'Waiting to be sent'} sub="Check-ins, check-outs, finished follow-ups, new leads, estimates, quotations and orders are saved on this phone and sent by themselves. Pages you opened earlier can still be read." footer={<Btn tone="primary" busy={busy} disabled={!n} onClick={send}>Send now</Btn>}>
      {n ? <ul className="grid gap-2 pt-2">{waiting.map((j) => <li key={j.id} className="rounded-xl p-3.5" style={{ background: 'var(--sunk)' }}><b className="block">{nameOf(j)}{j.label && `: ${j.label}`}</b><span className="soft text-[13.5px]">{moment(j.at)}</span>{j.error && <div className="mt-2 grid gap-2"><Flag tone="bad">{j.error}</Flag><Btn size="sm" onClick={() => confirm('Remove this? It will not be sent.') && drop(j)}>Remove</Btn></div>}</li>)}</ul> : <Empty title="Nothing is waiting" icon="check" />}
    </Sheet>
  </>
}
