export type Kind = string
export interface Col { key: string; label: string; kind: Kind }
export type Row = Record<string, any>

const inr = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', minimumFractionDigits: 2, maximumFractionDigits: 2 })
const inr0 = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 })
const plain = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 3 })

export const money = (v: any, exact = true) => (v === null || v === undefined || v === '' ? '' : (exact ? inr : inr0).format(Math.abs(Number(v)) < 0.005 ? 0 : Number(v)))
/** 12,34,567 becomes ₹12.35 L: short enough for a card, in Indian units. */
export const short = (v: any, cur = true) => {
  const n = Number(v ?? 0), a = Math.abs(n), s = cur ? '₹' : ''
  const f = (x: number) => (Math.abs(x) >= 100 ? x.toFixed(0) : x.toFixed(Math.abs(x) >= 10 ? 1 : 2)).replace(/\.0+$|(\.\d*?)0+$/, '$1')
  return a >= 1e7 ? `${s}${f(n / 1e7)} Cr` : a >= 1e5 ? `${s}${f(n / 1e5)} L` : a >= 1e4 ? `${s}${f(n / 1e3)}K` : `${s}${plain.format(Math.round(n))}`
}
export const qty = (v: any) => (v === null || v === undefined || v === '' ? '' : plain.format(Number(v)))
export const words = (v: any) => { const s = String(v ?? '').replace(/_/g, ' '); return s.charAt(0).toUpperCase() + s.slice(1) }

const parse = (v: any) => (v instanceof Date ? v : /^\d{4}-\d{2}-\d{2}$/.test(v) ? new Date(v + 'T00:00') : new Date(v))
export const day = (v: any) => (v ? parse(v).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' }) : '')
export const shortDay = (v: any) => (v ? parse(v).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' }) : '')
export const time = (v: any) => (v ? parse(v).toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit' }) : '')
export const moment = (v: any) => (v ? `${shortDay(v)}, ${time(v)}` : '')
export const month = (v: string) => (v.length === 7 ? new Date(v + '-01T00:00').toLocaleDateString('en-IN', { month: 'short' }) : v)
export const iso = (d = new Date()) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
export const plus = (n: number, from = new Date()) => { const d = new Date(from); d.setDate(d.getDate() + n); return iso(d) }
export function ago(v: any) {
  const s = (Date.now() - parse(v).getTime()) / 1000
  return s < 60 ? 'just now' : s < 3600 ? `${Math.floor(s / 60)} min ago` : s < 86400 ? `${Math.floor(s / 3600)} h ago` : s < 604800 ? `${Math.floor(s / 86400)} d ago` : day(v)
}
export const bytes = (n: number) => (n < 1024 ? `${n} B` : n < 1048576 ? `${Math.round(n / 1024)} KB` : `${(n / 1048576).toFixed(1)} MB`)
export const initials = (s = '') => s.split(/\s+/).map((x) => x[0]).slice(0, 2).join('').toUpperCase()
export const right = (k: Kind) => k === 'money' || k === 'qty' || k === 'pct'

export function text(v: any, kind: Kind): string {
  if (v === null || v === undefined || v === '') return ''
  switch (kind) {
    case 'money': return money(v)
    case 'qty': return qty(v)
    case 'pct': return `${qty(v)}%`
    case 'date': case 'due': return day(v)
    case 'datetime': return moment(v)
    case 'status': return words(v)
    case 'bool': return v ? 'Yes' : 'No'
    default: return String(v)
  }
}

const TONES: Record<string, string> = {}
const tone = (t: string, s: string) => s.split(' ').forEach((k) => (TONES[k] = t))
tone('good', 'generated filed approved_by_finance running working connected live good present office available reversed_ok released joined accepted answered renewed keep approved posted paid completed delivered fully_received accepted won converted matched verified ok selected done in_stock closed dispatched received active sent_back_ok interested order_received acknowledged consumed healthy quoted met')
tone('warn', 'warning in_hand deposited on_hold needs_review calculated to_order slow maintenance reduce waiting pending_approval partially_received partially_dispatched part_paid to_answer low expiring clarification medium inspected review approval in_transit draft sent_for_approval delayed pending queued follow_up quotation_requested viewed slow_moving')
tone('bad', 'critical bounced nonconforming revoked reversed withdrawn escalate remove missing rejected cancelled lost mismatch out expired overdue high late failed unsuccessful different damaged declined not_met not_interested non_moving blocked not_paid')
tone('info', 'field home info started suggested in_progress on_the_way interview offered applied confirmed sent new assigned contacted qualified proposal negotiation in_rfq ordered processing submitted picked packed open planned in_progress shipped counting invited reserved')
export const toneOf = (s: any) => TONES[String(s ?? '').toLowerCase()] ?? ''
