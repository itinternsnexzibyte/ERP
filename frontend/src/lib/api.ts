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
  const form = body instanceof FormData
  let r: Response
  try {
    r = await fetch('/api' + path, {
      method: method ?? (body === undefined ? 'GET' : 'POST'),
      headers: { 'x-erp': '1', ...(body !== undefined && !form ? { 'content-type': 'application/json' } : {}) },
      body: body === undefined ? undefined : form ? body : JSON.stringify(body),
    })
  } catch {
    throw new ApiError(0, { message: navigator.onLine ? 'The server is not answering. Please try again.' : 'You are offline. Nothing was sent.' })
  }
  const data = (r.headers.get('content-type') ?? '').includes('json') ? await r.json() : await r.text()
  if (!r.ok) {
    if (r.status === 401 && !path.startsWith('/auth/')) window.dispatchEvent(new Event('signed-out'))
    throw new ApiError(r.status, typeof data === 'string' ? { message: `The server answered with an error (${r.status}).` } : data)
  }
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
