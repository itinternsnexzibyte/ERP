export interface Item { to: string; label: string; icon: string; need?: string[]; end?: boolean; badge?: 'approvals' }
export interface Space { key: string; label: string; icon: string; home: string; need: string[]; groups: [string, Item[]][] }
const i = (to: string, label: string, icon: string, need?: string[], more?: Partial<Item>): Item => ({ to, label, icon, need, ...more })

export const SPACES: Space[] = [
  { key: 'owner', label: 'Company', icon: 'gauge', home: '/app/owner', need: ['owner.dashboard'], groups: [['', [i('/app/owner', 'Company overview', 'gauge', ['owner.dashboard'])]]] },
  { key: 'sales', label: 'Sales', icon: 'trending-up', home: '/app/sales', need: ['lead.view', 'customer.view', 'sales.dashboard'], groups: [
    ['', [i('/app/sales', 'Overview', 'dashboard', ['sales.dashboard'], { end: true }), i('/app/sales/me', 'My day', 'calendar', ['activity.edit'])]],
    ['Find', [i('/app/sales/leads', 'Leads', 'user-plus', ['lead.view']), i('/app/sales/customers', 'Customers', 'building', ['customer.view']), i('/app/sales/pipeline', 'Pipeline', 'kanban', ['opportunity.view'])]],
    ['In the field', [i('/app/sales/followups', 'Follow-ups', 'calendar-clock', ['activity.edit']), i('/app/sales/visits', 'Visits', 'map-pin', ['visit.view'])]],
    ['Sell', [i('/app/sales/quotations', 'Quotations', 'file-text', ['quotation.view']), i('/app/sales/orders', 'Sales orders', 'shopping-cart', ['order.view']), i('/app/sales/invoices', 'Invoices', 'receipt-text', ['order.view', 'accounts.view']), i('/app/sales/collections', 'Collections', 'wallet', ['collection.view'])]],
    ['Team', [i('/app/sales/targets', 'Targets', 'target', ['target.view']), i('/app/sales/incentives', 'Incentives', 'star', ['target.view']), i('/app/admin/teams', 'Teams', 'users', ['team.manage']), i('/app/admin/price-lists', 'Price lists', 'tags', ['sales.config'])]],
  ] },
  { key: 'inventory', label: 'Inventory', icon: 'boxes', home: '/app/inventory', need: ['stock.view'], groups: [
    ['', [i('/app/inventory', 'Overview', 'dashboard', ['inventory.dashboard'], { end: true }), i('/app/warehouse', 'Warehouse floor', 'warehouse', ['grn.edit', 'pick.do', 'task.manage'])]],
    ['Stock', [i('/app/inventory/products', 'Products', 'package', ['product.view']), i('/app/inventory/stock', 'Stock on hand', 'boxes', ['stock.view']), i('/app/inventory/ledger', 'Stock ledger', 'scroll', ['stock.view']), i('/app/inventory/batches', 'Batches', 'tags', ['stock.view']), i('/app/inventory/serials', 'Serial numbers', 'scan-barcode', ['stock.view']), i('/app/inventory/reservations', 'Reservations', 'lock', ['stock.view'])]],
    ['Inward', [i('/app/inventory/expected', 'Expected goods', 'calendar-clock', ['grn.edit', 'po.view']), i('/app/inventory/receipts', 'Goods receipts', 'package-check', ['grn.edit', 'po.view'])]],
    ['Outward', [i('/app/inventory/picking', 'Picking', 'list-checks', ['pick.do', 'order.view']), i('/app/inventory/packing', 'Packing', 'package-open', ['pick.do', 'order.view']), i('/app/inventory/dispatches', 'Dispatches', 'truck', ['dispatch.do', 'pick.do', 'order.view']), i('/app/inventory/returns', 'Customer returns', 'undo-2', ['return.edit', 'order.view'])]],
    ['Control', [i('/app/inventory/transfers', 'Transfers', 'arrow-left-right', ['transfer.edit', 'stock.view']), i('/app/inventory/adjustments', 'Adjustments', 'scale', ['adjust.edit', 'stock.view']), i('/app/inventory/counts', 'Stock counts', 'clipboard-check', ['count.edit', 'adjust.edit']), i('/app/purchase/reorder', 'Reorder planning', 'refresh-cw', ['reorder.manage']), i('/app/inventory/tasks', 'Tasks', 'clipboard-list', ['stock.view']), i('/app/inventory/warehouses', 'Warehouses', 'warehouse', ['stock.view'])]],
  ] },
  { key: 'purchase', label: 'Purchase', icon: 'shopping-cart', home: '/app/purchase', need: ['po.view', 'pr.view', 'rfq.view'], groups: [
    ['', [i('/app/purchase', 'Overview', 'dashboard', ['purchase.dashboard'], { end: true }), i('/app/purchase/me', 'My work', 'list-checks', ['po.edit'])]],
    ['Need', [i('/app/purchase/requisitions', 'Requisitions', 'clipboard-list', ['pr.view']), i('/app/purchase/reorder', 'Reorder planning', 'refresh-cw', ['reorder.manage', 'pr.view'])]],
    ['Source', [i('/app/purchase/rfqs', 'RFQs', 'file-question', ['rfq.view']), i('/app/purchase/suppliers', 'Suppliers', 'building', ['supplier.view'])]],
    ['Buy', [i('/app/purchase/orders', 'Purchase orders', 'shopping-cart', ['po.view']), i('/app/purchase/expected', 'Shipments', 'truck', ['po.view']), i('/app/purchase/receipts', 'Goods received', 'package-check', ['po.view'])]],
    ['Settle', [i('/app/purchase/invoices', 'Supplier invoices', 'receipt-text', ['pinvoice.view']), i('/app/purchase/returns', 'Returns', 'undo-2', ['po.view', 'preturn.edit'])]],
  ] },
  { key: 'accounts', label: 'Accounts', icon: 'landmark', home: '/app/accounts', need: ['accounts.view'], groups: [
    ['', [i('/app/accounts', 'Overview', 'dashboard', ['accounts.view'], { end: true })]],
    ['Money in', [i('/app/accounts/to-invoice', 'To invoice', 'package-check', ['invoice.post']), i('/app/accounts/invoices', 'Sales invoices', 'receipt-text', ['accounts.view']), i('/app/accounts/receivables', 'Receivables', 'wallet', ['accounts.view']), i('/app/accounts/receipts', 'Receipts', 'banknote', ['accounts.view'])]],
    ['Money out', [i('/app/accounts/payables', 'Supplier invoices', 'file-text', ['accounts.view']), i('/app/accounts/payments', 'Payments', 'send', ['accounts.view'])]],
    ['Books', [i('/app/accounts/books', 'Trial balance and checks', 'scale', ['accounts.view']), i('/app/accounts/journals', 'Journal', 'book', ['accounts.view'])]],
  ] },
  { key: 'admin', label: 'Administration', icon: 'settings', home: '/app/admin/users', need: ['user.manage', 'settings.manage', 'audit.view'], groups: [
    ['', [i('/app/admin/users', 'Users', 'users', ['user.manage']), i('/app/admin/roles', 'Roles and access', 'shield', ['user.manage']), i('/app/admin/settings', 'Rules and company', 'settings', ['settings.manage']), i('/app/admin/setup', 'Lists and stages', 'list-checks', ['settings.manage', 'sales.config']), i('/app/admin/audit', 'Audit trail', 'scroll', ['audit.view']), i('/app/admin/outbox', 'Outgoing e-mail', 'mail', ['settings.manage'])]],
  ] },
]
export const SHARED: Item[] = [i('/app/approvals', 'Approvals', 'stamp', undefined, { badge: 'approvals' }), i('/app/reports', 'Reports', 'bar-chart', ['report.sales', 'report.inventory', 'report.purchase', 'report.accounts'])]
export const PORTAL: Space = { key: 'supplier', label: 'Supplier portal', icon: 'truck', home: '/supplier', need: [], groups: [['', [
  i('/supplier', 'Overview', 'dashboard', undefined, { end: true }), i('/supplier/products', 'Your products', 'package'), i('/supplier/rfqs', 'Requests to quote', 'file-question'), i('/supplier/orders', 'Purchase orders', 'shopping-cart'), i('/supplier/invoices', 'Invoices', 'receipt-text'), i('/supplier/payments', 'Payments', 'banknote'), i('/supplier/returns', 'Returns', 'undo-2'), i('/supplier/profile', 'Profile and documents', 'building')]]] }

const DOCS: Record<string, string> = { visit: 'sales', quotation: 'sales', order: 'sales', incentive: 'sales', invoice: 'accounts', supplier_invoice: 'purchase', grn: 'inventory', pick: 'inventory', pack: 'inventory', dispatch: 'inventory', transfer: 'inventory', adjustment: 'inventory', count: 'inventory', sales_return: 'inventory', requisition: 'purchase', rfq: 'purchase', po: 'purchase', purchase_return: 'purchase' }
/** Which line a page belongs to. Shared pages keep the line you came from. */
export function spaceOf(path: string): string | null {
  const [, root, a, b] = path.split('/')
  if (root === 'supplier') return 'supplier'
  if (a === 'warehouse') return 'inventory'
  if (a === 'doc') return DOCS[b] ?? null
  if (a === 'admin' && ['teams', 'price-lists'].includes(b)) return 'sales'
  return SPACES.some((s) => s.key === a) ? a : null
}
