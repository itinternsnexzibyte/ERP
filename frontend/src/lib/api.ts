import { checkWipe, device, jobOf, keep, kept, learn, overlay, pocket, post, sendWaiting, setDown, settled, wait, waiting } from './offline'

export class ApiError extends Error {
  status: number
  data: any
  constructor(status: number, data: any) {
    super(data?.message || 'Something went wrong.')
    this.status = status
    this.data = data
  }
}

/** Every request goes through here: cookie session, the header that proves it came from this app, and plain error messages. */
export async function api<T = any>(path: string, body?: unknown, method?: string): Promise<T> {
  const form = body instanceof FormData, reads = body === undefined && (!method || method === 'GET')
  let r: Response
  if (path === '/auth/me' && localStorage.getItem('leave')) await fetch('/api/auth/logout', { method: 'POST', headers: { 'x-erp': '1' } }).then(() => localStorage.removeItem('leave')).catch(() => {}) // signed out while offline
  const job = !form && !reads && (!method || method === 'POST') ? jobOf(path, body) : undefined
  if (job && waiting()) { await sendWaiting(); if (waiting()) return (await wait(job)) as T } // keep the order in which things were done
  try {
    r = job ? await post(job) : await fetch('/api' + path, {
      method: method ?? (body === undefined ? 'GET' : 'POST'),
      headers: { 'x-erp': '1', ...(path === '/auth/login' ? { 'x-device': device() } : {}), ...(body !== undefined && !form ? { 'content-type': 'application/json' } : {}) },
      body: body === undefined ? undefined : form ? body : JSON.stringify(body),
    })
    setDown(false)
  } catch {
    setDown(true)
    if (job) return (await wait(job)) as T
    const old = (reads ? await kept(path) : undefined) ?? (reads || path === '/price-check' ? await pocket(path, body) : undefined)
    if (old) { learn(path, old); if (path !== '/auth/me') await settled(); return overlay(path, old) }
    throw new ApiError(0, { message: navigator.onLine ? 'The server is not answering. Please try again.' : 'You are offline. Nothing was sent.' })
  }
  const data = (r.headers.get('content-type') ?? '').includes('json') ? await r.json() : await r.text()
  if (!r.ok) {
    if (r.status === 401 || (r.status === 403 && data?.need === 'wiped')) checkWipe()
    if (r.status === 401 && !path.startsWith('/auth/')) window.dispatchEvent(new Event('signed-out'))
    throw new ApiError(r.status, typeof data === 'string' ? { message: `The server answered with an error (${r.status}).` } : data)
  }
  if (reads) { learn(path, data); keep(path, data); return overlay(path, data) }
  return data
}

export const qs = (o: Record<string, unknown>) => {
  const p = new URLSearchParams()
  for (const [k, v] of Object.entries(o)) if (v !== undefined && v !== null && v !== '') p.set(k, String(v))
  const s = p.toString()
  return s ? '?' + s : ''
}

export function download(path: string) {
  const a = document.createElement('a')
  a.href = '/api' + path
  a.download = ''
  document.body.append(a)
  a.click()
  a.remove()
}
