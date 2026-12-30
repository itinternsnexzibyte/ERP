import { useQuery, useQueryClient } from '@tanstack/react-query'
import { createContext, useContext, useEffect, useMemo, useRef, type ReactNode } from 'react'
import { api, ApiError } from './api'
import { DOOR } from './doors'
import { deskAt } from '../shell/nav'
import { forget, offlineFor } from './offline'

export interface Me {
  id: number; name: string; email: string; role: string; role_key: string; home: string; scope: string; permissions: string[]; looking: boolean; supplier_id: number | null; customer_id: number | null
  must_change_password: boolean; consent: boolean; company: { id: number; name: string; demo: boolean; state_code: string }
  companies: { id: number; name: string; role: string; is_demo: boolean }[]; unread: number; approvals: number
}
const Ctx = createContext<{ me: Me | null; loading: boolean; can: (...p: string[]) => boolean }>({ me: null, loading: true, can: () => false })
/** An administrator looks at everything and works only on these pages. The server keeps to the same list. */
const WORK = /^\/app\/(admin\/(users|roles|settings|teams|setup)|system\/sessions)(\/|$)/
const working = new WeakMap<Me, Me>()
const here = (me: Me | null) => {
  if (!me?.looking || !WORK.test(location.pathname)) return me
  if (!working.has(me)) working.set(me, { ...me, looking: false, permissions: [...me.permissions, 'team.manage', 'sales.config', 'product.edit'] })
  return working.get(me)!
}
export const useSession = () => { const s = useContext(Ctx), me = here(s.me); return me === s.me ? s : { ...s, me, can: (...p: string[]) => p.some((x) => me!.permissions.includes(x)) } }
export const useMe = () => here(useContext(Ctx).me)!

/** Homes that have moved. */
const HOME: Record<string, string> = { '/app/admin/users': '/app/system', '/app/warehouse': '/app/inventory', '/app/purchase/me': '/app/purchase' }
export function SessionProvider({ children }: { children: ReactNode }) {
  const client = useQueryClient()
  const { data: got, isLoading } = useQuery<Me | null>({
    queryKey: ['me'], staleTime: 60_000,
    queryFn: () => api<Me>('/auth/me').catch((e) => { if (e instanceof ApiError && e.status === 401) return null; throw e }),
  })
  const data = useMemo(() => got && { ...got, home: HOME[got.home] ?? got.home }, [got])
  // The dashboard someone signed in to is their home, as long as their role still opens it.
  const at = data ? localStorage.getItem('door') : null
  const me = useMemo(() => { const d = at ? DOOR[at] : null; return !data ? null : d && data.role_key !== 'owner' && !data.supplier_id && !data.customer_id && data.permissions.includes(d.need) && deskAt(d.home) !== deskAt(data.home) ? { ...data, home: d.home } : data }, [data, at])
  useEffect(() => {
    const out = () => { forget(); client.setQueryData(['me'], null) }
    addEventListener('signed-out', out)
    return () => removeEventListener('signed-out', out)
  }, [client])
  useEffect(() => { offlineFor(me) }, [me?.id, me?.company.id]) // eslint-disable-line
  useLive(me)
  return <Ctx.Provider value={{ me, loading: isLoading, can: (...p) => !!me && p.some((x) => me.permissions.includes(x)) }}>{children}</Ctx.Provider>
}

/** Live updates. The server says "something changed"; open screens then ask the API again, which checks permissions as usual. */
function useLive(me: Me | null) {
  const client = useQueryClient()
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined)
  const key = me ? `${me.id}:${me.company.id}` : ''
  useEffect(() => {
    if (!key) return
    let ws: WebSocket | undefined, stop = false, wait = 1000, retry: ReturnType<typeof setTimeout>, first = true
    const refresh = () => { clearTimeout(timer.current); timer.current = setTimeout(() => client.invalidateQueries({ predicate: (q) => q.queryKey[0] !== 'static' }), 500) }
    const open = () => {
      ws = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/api/live`)
      ws.onopen = () => { wait = 1000; if (!first) refresh(); first = false }
      ws.onmessage = (e) => { const m = JSON.parse(e.data); if (m.topic !== 'pong') refresh() }
      ws.onclose = (e) => { if (!stop && e.code !== 4401) { retry = setTimeout(open, wait); wait = Math.min(wait * 2, 30000) } }
    }
    open()
    const ping = setInterval(() => ws?.readyState === 1 && ws.send('ping'), 30000)
    return () => { stop = true; clearInterval(ping); clearTimeout(retry); clearTimeout(timer.current); ws?.close() }
  }, [key, client])
}

/** Lists that fill select boxes. */
export interface Opt { value: any; label: string; hint?: string; kind?: string }
export function useLookups() {
  const { me } = useSession()
  return useQuery<Record<string, any>>({ queryKey: ['lookups', me?.company.id], queryFn: () => api('/lookups'), staleTime: 60_000, enabled: !!me && !me.supplier_id && !me.customer_id }).data ?? {}
}

/** Whether passwords live in Neon Auth or in the ERP itself. The server decides. */
const useWays = () => useQuery<{ neon: boolean; logins?: Record<string, { email: string; password: string }> }>({ queryKey: ['static', 'auth'], queryFn: () => api('/auth/config'), staleTime: Infinity }).data
export const useNeon = () => !!useWays()?.neon
/** The ready login of a dashboard, when the server offers them. */
export const useReady = (door?: string) => { const w = useWays(); return door ? w?.logins?.[door] : undefined }
