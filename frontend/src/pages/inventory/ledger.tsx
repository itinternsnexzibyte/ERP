import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { Download, Printer, Search } from 'lucide-react'
import { useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { api, download, qs } from '@/lib/api'
import { day, iso, money, qty } from '@/lib/format'
import { useLookups } from '@/lib/session'
import { Picker, useDebounced } from '@/ui/form'
import { Btn, Empty, Failed, Loading, Page, Segmented } from '@/ui/kit'
import { Rows } from '@/ui/table'

/** The stock ledger as a book. First one line for each product: opening, in, out, closing. Then the page of one product, entry by entry with its balance. */
export function StockBook() {
  const [sp, set] = useSearchParams(), look = useLookups(), nav = useNavigate(), first = iso().slice(0, 8) + '01', [term, setTerm] = useState(''), search = useDebounced(term, 300)
  const pid = sp.get('product_id'), start = sp.get('start') ?? first, end = sp.get('end') ?? iso(), wh = sp.get('warehouse_id'), ask = { product_id: pid, warehouse_id: wh, start, end, search: pid ? undefined : search }
  const put = (o: Record<string, any>) => set((p) => { for (const [k, v] of Object.entries(o)) v ? p.set(k, String(v)) : p.delete(k); return p })
  const sheet = !pid && sp.get('view') !== 'products', from = sheet ? '/stock/inventory-ledger' : '/stock/book'
  const { data: d, error, refetch } = useQuery({ queryKey: ['doc', 'book', sheet, ask], queryFn: () => api(`${from}${qs(ask)}`), placeholderData: keepPreviousData })
  const f = d?.figures, cards: [string, any, any][] = f ? [[`Opening, ${day(d.from)}`, f.opening, f.opening_value], ['In', f.came, f.came_value], ['Out', f.went, f.went_value], [`Closing, ${day(d.to)}`, f.closing, f.closing_value]] : []
  return (
    <Page title={pid && d?.product ? d.product.name : 'Stock ledger'} sub={pid && d?.product ? `${d.product.sku}, counted in ${d.product.unit}. Every entry keeps the document that caused it and cannot be changed.` : 'What was there, what came in, what went out and what is left. Open a product to read its page.'}
      actions={<>{!pid && <Segmented value={sheet ? 'sheet' : 'products'} items={[['sheet', 'Inventory ledger'], ['products', 'By product']]} onChange={(v) => put({ view: v === 'products' ? v : null })} />}{sheet && <Btn onClick={() => print()}><Printer size={16} />Print</Btn>}{pid && <Btn onClick={() => put({ product_id: null })}>All products</Btn>}<Btn onClick={() => nav('/app/inventory/movements')}>Every movement</Btn>{['pdf', 'xlsx'].map((x) => <Btn key={x} onClick={() => download(`${from}${qs({ ...ask, export: x })}`)}><Download size={16} />{x === 'pdf' ? 'PDF' : 'Excel'}</Btn>)}</>}>
      <div className="card no-print mb-4 flex flex-wrap items-end gap-3 p-3.5">
        <label className="grid w-full gap-1 sm:w-72"><span className="label">Product</span><Picker kind="product" value={pid ? Number(pid) : null} onChange={(x) => put({ product_id: x })} /></label>
        <label className="grid gap-1"><span className="label">Warehouse</span><select className="input !w-48" value={wh ?? ''} onChange={(e) => put({ warehouse_id: e.target.value })}><option value="">All warehouses</option>{(look.warehouses ?? []).map((w: any) => <option key={w.value} value={w.value}>{w.label}</option>)}</select></label>
        <label className="grid gap-1"><span className="label">From</span><input type="date" className="input" value={start} max={end} onChange={(e) => put({ start: e.target.value })} /></label>
        <label className="grid gap-1"><span className="label">To</span><input type="date" className="input" value={end} min={start} onChange={(e) => put({ end: e.target.value })} /></label>
        {!pid && <label className="relative ml-auto w-full sm:w-60"><Search size={16} className="faint absolute top-1/2 left-3 -translate-y-1/2" /><input className="input !pl-9" type="search" placeholder="Search this ledger" aria-label="Search this ledger" value={term} onChange={(e) => setTerm(e.target.value)} /></label>}
      </div>
      {error && !d ? <Failed error={error} retry={refetch} /> : !d || (sheet ? !d.company : !d.columns) ? <Loading rows={8} /> : sheet ? <LedgerSheet d={d} /> : <>
        {pid && <dl className="mb-4 grid grid-cols-2 gap-3 lg:grid-cols-4">{cards.map(([a, b, c]) => <div key={a} className="card px-[18px] py-3.5"><dt className="soft text-[13.5px]">{a}</dt><dd className="display num text-[26px] leading-tight">{qty(b)}</dd>{c !== undefined && <dd className="soft num text-[13.5px]">{money(c)}</dd>}</div>)}</dl>}
        <div className="card overflow-hidden">
          {d.items.length ? <Rows columns={d.columns} rows={d.items} max={620} onRow={(r) => (pid ? r.ref_id && r.ref_type && r.ref_type !== 'putaway' && nav(`/app/doc/${r.ref_type}/${r.ref_id}`) : put({ product_id: r.id }))} /> : <Empty title={pid ? 'Nothing moved in these days' : 'No stock yet'} icon="scroll">{pid ? 'The opening and closing figures above still hold. Choose other dates to see entries.' : 'Entries appear here when goods are received, sold, moved or counted.'}</Empty>}
          {!pid && d.totals?.closing_value !== undefined && d.items.length > 0 && <footer className="flex flex-wrap justify-end gap-x-6 gap-y-1 border-t px-4 py-3 rule">{([['Opening value', d.totals.opening_value], ['In', d.totals.came_value], ['Out', d.totals.went_value], ['Closing value', d.totals.closing_value]] as [string, any][]).map(([a, b]) => <span key={a} className="soft">{a} <b className="num" style={{ color: 'var(--ink)' }}>{money(b)}</b></span>)}</footer>}
        </div>
      </>}
    </Page>
  )
}

const long = (v: string) => new Date(`${v.slice(0, 10)}T00:00`).toLocaleDateString('en-US', { year: 'numeric', month: 'long', day: 'numeric' })
/** The Inventory Ledger as it is printed: the banner, the entries of these days, and what the stock is worth. */
function LedgerSheet({ d }: { d: any }) {
  const nav = useNavigate(), worth = d.total !== null && d.total !== undefined, k = d.company
  return (
    <article className="paper !p-0 overflow-hidden" aria-label="Inventory Ledger">
      <header className="book-top"><address>{[k.email, k.address, k.phone].filter(Boolean).map((v: string) => <div key={v}>{v}</div>)}</address><div className="book-mark"><b>{k.name[0]}.</b>{k.name}</div></header>
      <div className="px-[clamp(14px,4vw,48px)] py-8">
        <h2 className="mb-5 text-center !text-[32px] font-bold !text-[#2a1f25]">Inventory Ledger</h2>
        <p className="font-bold">{k.name}</p>{k.address && <p className="font-bold">{k.address}</p>}
        <p className="mt-3"><b>Date: </b>{long(iso())}</p><p className="inv-soft mb-5">Entries from {long(d.from)} to {long(d.to)}{d.count > d.items.length && `, the latest ${d.items.length} of ${d.count}`}</p>
        <div className="overflow-x-auto"><table className="book-grid"><thead><tr><th>Date</th><th>Item Description</th><th>Quantity</th>{worth && <th>Value</th>}<th>Transaction Type</th></tr></thead><tbody>
          {d.items.map((x: any) => <tr key={x.id} data-open onClick={() => nav(`/app/doc/${x.ref_type}/${x.ref_id}`)}><td className="whitespace-nowrap">{long(x.day)}</td><td className="min-w-[170px]">{x.item}<small>({qty(x.qty)} {x.unit ?? 'units'})</small></td><td className="num">{qty(x.qty)}</td>{worth && <td className="num">{money(x.value)}</td>}<td>{x.type}<small>{x.no}</small></td></tr>)}
          {Array.from({ length: Math.max(0, 5 - d.items.length) }, (_, i) => <tr key={`blank${i}`} aria-hidden><td>&nbsp;</td><td /><td />{worth && <td />}<td /></tr>)}</tbody></table></div>
        {!d.items.length && <p className="inv-soft mt-3">Nothing moved in these days. Choose earlier dates above.</p>}
        {worth && <p className="mt-7 text-[17px] font-bold">Total Inventory Value: {money(d.total)}</p>}
        <hr className="my-6 border-t-2" style={{ borderColor: 'var(--e)' }} /><p>For more details, you can contact:</p><p className="font-bold">{d.contact.name}</p><p className="font-bold">Email: {d.contact.email}</p>
      </div>
    </article>
  )
}
