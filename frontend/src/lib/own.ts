import { useQuery } from '@tanstack/react-query'
import { useCallback } from 'react'
import { deskAt, SHORT, SPACES, spaceOf, type Item, type Space } from '../shell/nav'
import { has } from '../shell/sections'
import { api } from './api'
import { useSession, type Me } from './session'

export interface Reg { key: string; one: string; many: string; area: string; icon: string; help: string; open: number; mine: boolean; full: boolean }
const NONE: Reg[] = []
export const useRegisters = () => { const { me } = useSession(); return useQuery<{ items: Reg[] }>({ queryKey: ['registers', me?.company.id], queryFn: () => api('/registers'), staleTime: 60_000, enabled: !!me && !me.supplier_id && !me.customer_id }).data?.items ?? NONE }

/** Every dashboard stands alone: a person works in the one they signed in to. Only the owner has them all. */
export const deskOf = (me: Me) => (me.role_key === 'owner' || me.home.startsWith('/app/owner') ? 'owner' : deskAt(me.home))

// Attendance, leave and claims are pages of HR and of the field staff only.
const STAFF = ['hr', 'field']
// Registers another department keeps, which this one also works with.
const ALSO: Record<string, string> = { hr: 'asset asset_care', performance: 'review training', audit: 'voucher expense period' }
// The same list, on this dashboard's own page.
const SAME: Record<string, Record<string, string>> = {
  inventory: { '/app/purchase/reorder': '/app/inventory/health', '/app/warehouse': '/app/inventory', '/app/inventory/expected': '/app/inventory/receive', '/app/inventory/picking': '/app/inventory/pick', '/app/inventory/packing': '/app/inventory/dispatch' },
  purchase: { '/app/purchase/me': '/app/purchase', '/app/purchase/receipts': '/app/purchase/grn', '/app/inventory/receipts': '/app/purchase/grn', '/app/inventory/reorder': '/app/purchase/reorder' },
  // Money is collected by Accounts. Here the overdue invoices of the customer are what helps.
  sales: { '/app/sales/collections': '/app/sales/invoices' }, field: { '/app/sales/collections': '/app/sales/invoices' },
  marketing: { '/app/sales/leads': '/app/marketing/leads', '/app/sales/customers': '/app/marketing/customers', '/app/sales/followups': '/app/marketing/followups' },
  accounts: { '/app/sales/collections': '/app/accounts/receivables', '/app/sales/invoices': '/app/accounts/invoices', '/app/purchase/invoices': '/app/accounts/payables' },
  bank: { '/app/sales/collections': '/app/bank/receivables', '/app/accounts/receivables': '/app/bank/receivables', '/app/accounts/payables': '/app/bank/payables' },
  performance: { '/app/sales/targets': '/app/performance/targets', '/app/sales/incentives': '/app/performance/incentives' },
  audit: { '/app/accounts/books': '/app/audit/books', '/app/accounts/payables': '/app/audit/payables', '/app/accounts/invoices': '/app/audit/invoices', '/app/accounts/journals': '/app/audit/journals', '/app/sales/orders': '/app/audit/orders', '/app/sales/customers': '/app/audit/customers', '/app/inventory/stock': '/app/audit/stock' },
}
const COMMON = ['mine', 'assistant', 'approvals', 'reports', 'notifications', 'account', 'doc']

export function useDesk() {
  const { me, can } = useSession(), regs = useRegisters(), admin = me?.role_key === 'admin', desk = admin ? 'admin' : me && !me.supplier_id && !me.customer_id ? deskOf(me) : '', all = desk === 'owner' || admin  // an administrator opens every dashboard, to look
  const ok = (n?: string[]) => !n?.length || can(...n)
  const spaces: Space[] = !desk ? [] : SPACES.filter((s) => (all ? ok(s.need) : s.key === (desk === 'field' ? 'sales' : desk))).map((s) => {
    const short = SHORT[desk]
    if (short) return { ...s, label: short.label, groups: [['', short.items.filter((x) => ok(x.need))]] as [string, Item[]][] }
    const own = regs.filter((r) => r.full && !s.groups.some(([, items]) => items.some((x) => x.to === `/app/m/${r.key}`)) && (r.area === s.key || (!all && ALSO[desk]?.split(' ').includes(r.key))))
    const groups = s.groups.map(([g, items]) => [g, items.filter((x) => ok(x.need))] as [string, Item[]]).filter(([, items]) => items.length)
    return { ...s, groups: own.length ? [...groups, [s.key === 'owner' ? '' : 'Registers', own.map((r) => ({ to: `/app/m/${r.key}`, label: r.many, icon: r.icon }))] as [string, Item[]]] : groups }
  }).filter((s) => s.groups.length)
  /** Where a link leads on this person's dashboard. Null when it belongs to another dashboard. */
  const own = useCallback((link: string): string | null => {
    const cut = link.search(/[?#]/), path = (cut < 0 ? link : link.slice(0, cut)).replace(/\/$/, ''), rest = cut < 0 ? '' : link.slice(cut), [, root, area, list, id] = path.split('/')
    if (!desk || all || root !== 'app' || !area) return link
    if (has(desk, path)) return link  // it is in this dashboard's own sidebar
    if (area === 'mine' && !STAFF.includes(desk)) return null
    const short = SHORT[desk]
    if (short) {
      if (['doc', 'notifications', 'account', 'approvals'].includes(area) || short.items.some((x) => x.to === path)) return link
      if (SAME[desk]?.[path]) return SAME[desk][path] + rest
      if (area === 'm') return desk === 'inventory' && ['stock_ticket', 'brand'].includes(list) ? link : null  // opened from an alert, and from Products
      const at = desk === 'field' ? 'sales' : desk
      return area === at && list && (short.more.includes(list) || (list !== 'me' && short.items.some((x) => x.to.startsWith(`/app/${at}/${list}`)))) ? link : null
    }
    if (desk === 'bank' && area === 'doc' && ['po', 'grn', 'order', 'dispatch', 'pack', 'pick', 'quotation', 'sales_return', 'purchase_return', 'requisition', 'rfq'].includes(list)) return null  // Banking reads invoices, not the orders behind them
    if (COMMON.includes(area) || path === '/app/hr/week') return link
    if (SAME[desk]?.[path]) return SAME[desk][path] + rest
    if (spaces.some((s) => s.groups.some(([, items]) => items.some((x) => x.to === path)))) return link
    if (area === 'm') return !regs.length || regs.some((r) => r.key === list && ((r.mine && STAFF.includes(desk)) || r.area === desk || ALSO[desk]?.split(' ').includes(r.key))) ? link : null
    if (spaceOf(path) === desk) return link
    // One customer opens from this dashboard's own list of customers. Any department may write a request to buy.
    return id && (SAME[desk]?.[`/app/${area}/${list}`] || path === '/app/purchase/requisitions/new/edit') ? link : null
  }, [desk, regs, me]) // eslint-disable-line
  return { desk, spaces, own }
}

/** Takes links into other dashboards out of what the server sent. */
export function tidy(x: any, own: (l: string) => string | null): any {
  if (Array.isArray(x)) return x.map((v) => tidy(v, own))
  if (!x || typeof x !== 'object') return x
  return Object.fromEntries(Object.entries(x).map(([k, v]) => [k, k === 'link' && typeof v === 'string' ? own(v) : tidy(v, own)]))
}

/** The reports that belong to a dashboard. The owner and the auditor read them all. */
const WORKSHOP = /^(service|job|warranty|amc|labour|parts|repeat|technician|request|claim|estimate)/
const REPORTS: Record<string, (r: { area: string; key: string }) => boolean> = {
  accounts: (r) => r.area === 'accounts', bank: (r) => r.area === 'bank' || ['bank_book', 'cash_book', 'cash_flow', 'payable_ageing'].includes(r.key),
  make: (r) => r.area === 'make' && !WORKSHOP.test(r.key), service: (r) => WORKSHOP.test(r.key), performance: (r) => r.area === 'perf',
}
export const reportFits = (desk: string) => (desk === 'owner' || desk === 'admin' || desk === 'audit' ? () => true : REPORTS[desk] ?? ((r: { area: string; key: string }) => r.area === desk))
