import { useSyncExternalStore } from 'react'

/** Field work without internet.
 *  Pages a salesperson has opened are kept on the phone, and check-ins, check-outs, finished follow-ups and new leads wait here until they can be sent.
 *  Everything kept belongs to one person and is wiped when they sign out. Waiting work stays, and only that person's next sign-in sends it. */
export interface Job { id?: number; who: string; key: string; what: 'checkin' | 'checkout' | 'followup' | 'lead'; target: number | null; data: any; at: string; label: string; error?: string }

const KEEP = 7 * 864e5
const READ = /^\/(auth\/me|lookups|registers|visits|activities|leads|customers|products|dashboards\/sales\/me|sales\/(?:parties|stock)|hr\/today|notifications|docs\/visit|approvals)(?=$|[/?])/
const JOBS: [RegExp, Job['what']][] = [[/^\/visits\/(\d+)\/checkin$/, 'checkin'], [/^\/visits\/(\d+)\/checkout$/, 'checkout'], [/^\/activities\/(\d+)\/complete$/, 'followup'], [/^\/leads$/, 'lead']]
const NAME = { checkin: 'Check in', checkout: 'Check out', followup: 'Follow-up done', lead: 'New lead' }

let who = '', down = false, box: Job[] = [], snap = { down, waiting: box, busy: false }, busy = false
const seen = new Map<string, string>(), ears = new Set<() => void>()
const tell = () => { snap = { down, waiting: box, busy }; ears.forEach((f) => f()) }
export const useOffline = () => useSyncExternalStore((f) => { ears.add(f); return () => ears.delete(f) }, () => snap)
export const waiting = () => box.filter((j) => !j.error).length
export const nameOf = (j: Job) => NAME[j.what]
export const setDown = (v: boolean) => { if (v !== down) { down = v; tell() } }

// ------------------------------------------------------------------ the phone's own storage
let store: Promise<IDBDatabase> | undefined
const open = () => (store ??= new Promise((ok, no) => {
  const r = indexedDB.open('erp-field', 1)
  r.onupgradeneeded = () => { r.result.createObjectStore('pages'); r.result.createObjectStore('jobs', { keyPath: 'id', autoIncrement: true }) }
  r.onsuccess = () => ok(r.result); r.onerror = () => no(r.error)
}))
async function run<T>(name: 'pages' | 'jobs', mode: IDBTransactionMode, fn: (s: IDBObjectStore) => IDBRequest<T>): Promise<T | undefined> {
  const db = await open()
  return new Promise((ok, no) => { const t = db.transaction(name, mode), r = fn(t.objectStore(name)); t.oncomplete = () => ok(r.result); t.onerror = t.onabort = () => no(t.error) })
}
const loadJobs = async () => { box = ((await run<Job[]>('jobs', 'readonly', (s) => s.getAll())) ?? []).filter((j) => j.who === who); tell() }

let ready: Promise<void> = Promise.resolve()
export const settled = () => ready
/** Called whenever the signed-in person changes. Only people who do field visits keep anything. */
export const offlineFor = (me: any) => (ready = settle(me))
async function settle(me: any) {
  const next = me && !me.supplier_id && !me.customer_id && me.permissions.includes('visit.edit') ? `${me.id}:${me.company.id}` : ''
  if (next === who) return
  who = next
  try {
    if (who) {
      const owner = await run<any>('pages', 'readonly', (s) => s.get('owner'))
      if (owner !== who) { await run('pages', 'readwrite', (s) => s.clear()); await run('pages', 'readwrite', (s) => s.put(who, 'owner')) }
      await run('pages', 'readwrite', (s) => s.put({ data: me, at: Date.now() }, '/auth/me'))
      navigator.serviceWorker?.register('/sw.js').catch(() => {})
    }
    await loadJobs()
  } catch { /* private window: the app works as before, without the offline part */ }
}
export async function forget() { who = ''; box = []; tell(); try { await run('pages', 'readwrite', (s) => s.clear()) } catch { /* nothing was kept */ } }

export async function keep(path: string, data: any) {
  if (!who || !READ.test(path) || path === '/auth/me') return
  await run('pages', 'readwrite', (s) => s.put({ data, at: Date.now() }, path)).catch(() => {})
}
export async function kept(path: string) {
  if (!READ.test(path)) return
  const x = await run<any>('pages', 'readonly', (s) => s.get(path)).catch(() => undefined)
  if (x && Date.now() - x.at < KEEP) return x.data
}

/** Show waiting work as done, so that nobody checks in twice. */
export function overlay(path: string, data: any) {
  if (!box.length || !data) return data
  const visit = (v: any) => box.filter((j) => j.target === v.id && !j.error).reduce((o, j) => j.what === 'checkin' ? { ...o, status: 'in_progress', in_at: j.at, unsent: true } : j.what === 'checkout' ? { ...o, status: j.data.outcome === 'not_met' ? 'unsuccessful' : 'completed', outcome: j.data.outcome, unsent: true } : o, v)
  const done = new Set(box.filter((j) => j.what === 'followup' && !j.error).map((j) => j.target))
  if (/^\/visits\?/.test(path)) return { ...data, items: data.items.map(visit) }
  if (/^\/activities\?/.test(path)) return { ...data, items: data.items.map((a: any) => (done.has(a.id) ? { ...a, status: 'done' } : a)) }
  if (/^\/dashboards\/sales\/me/.test(path)) return { ...data, visits: data.visits.map(visit), todo: data.todo.filter((t: any) => !done.has(t.id)) }
  return data
}
/** Remember names, so that a waiting line says "Check in: Sri Lakshmi Stores" and not a number. */
export function learn(path: string, data: any) {
  if (/^\/(visits|dashboards\/sales\/me)(\?|$)/.test(path)) for (const v of data?.items ?? data?.visits ?? []) if (v?.party) seen.set(`v${v.id}`, v.party)
  if (/^\/dashboards\/sales\/me/.test(path)) for (const t of data?.todo ?? []) seen.set(`a${t.id}`, t.party ?? t.subject)
}

export function jobOf(path: string, body: any): Job | undefined {
  if (!who) return
  for (const [re, what] of JOBS) {
    const m = re.exec(path)
    if (m) { const target = m[1] ? +m[1] : null; return { who, key: crypto.randomUUID?.() ?? `${Date.now()}-${Math.random().toString(36).slice(2)}-${Math.random().toString(36).slice(2)}`, what, target, data: body ?? {}, at: new Date().toISOString(), label: what === 'lead' ? body?.name ?? '' : seen.get(`${what === 'followup' ? 'a' : 'v'}${target}`) ?? '' } }
  }
}
export async function wait(j: Job) {
  await run('jobs', 'readwrite', (s) => s.add(j)); await loadJobs()
  return { queued: true, message: 'Saved on this phone. It is sent by itself when the internet is back.' }
}
export async function drop(j: Job) { await run('jobs', 'readwrite', (s) => s.delete(j.id!)); await loadJobs() }

export const post = (j: Job, waited: boolean) => fetch('/api/sync', { method: 'POST', headers: { 'x-erp': '1', 'content-type': 'application/json' }, signal: AbortSignal.timeout?.(25000), body: JSON.stringify({ key: j.key, what: j.what, id: j.target, data: j.data, at: j.at, label: j.label.slice(0, 200), waited }) })

/** Send what waits, oldest first. One tab at a time; the server refuses to do the same piece twice. */
export async function sendWaiting(): Promise<{ sent: number; kept: number }> {
  const out = { sent: 0, kept: 0 }
  if (!who || busy || !box.length) return out
  const work = async () => {
    busy = true; await loadJobs()
    const mine = who
    try {
      for (const j of box.filter((x) => !x.error)) {
        if (who !== mine) break
        const r = await post(j, true)
        setDown(false)
        if (r.ok) { const d = await r.json(); d.conflict ? out.kept++ : out.sent++; await run('jobs', 'readwrite', (s) => s.delete(j.id!)); continue }
        if ([401, 408, 409, 425, 429].includes(r.status) || r.status >= 500) break // later
        const d = await r.json().catch(() => ({})); await run('jobs', 'readwrite', (s) => s.put({ ...j, error: d.message ?? `The server answered ${r.status}.` })); out.kept++
      }
    } catch { setDown(true) } finally { busy = false; await loadJobs() }
  }
  await (navigator.locks ? navigator.locks.request('erp-send', { ifAvailable: true }, (l) => (l ? work() : undefined)) : work())
  return out
}
