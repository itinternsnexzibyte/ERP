import { DOORS } from '../lib/doors'

export interface Item { to: string; label: string; icon: string; need?: string[]; end?: boolean; badge?: 'approvals' }
export interface Space { key: string; label: string; icon: string; home: string; need: string[]; groups: [string, Item[]][] }
const i = (to: string, label: string, icon: string, need?: string[], more?: Partial<Item>): Item => ({ to, label, icon, need, ...more })

export const SPACES: Space[] = [
  { key: 'owner', label: 'Company', icon: 'gauge', home: '/app/owner', need: ['owner.dashboard'], groups: [
    ['', [i('/app/owner', 'Company overview', 'gauge', ['owner.dashboard'], { end: true }), i('/app/owner/day', 'Daily report', 'calendar', ['owner.dashboard']), i('/app/modules', 'All modules', 'layers')]],
    ['Dashboards', DOORS.filter((d) => !['owner', 'dealer'].includes(d.key)).map((d) => i(d.home, d.name, d.icon, [d.need], { end: true }))],
  ] },
  { key: 'sales', label: 'Sales', icon: 'trending-up', home: '/app/sales', need: ['lead.view', 'customer.view', 'sales.dashboard'], groups: [
    ['', [i('/app/sales', 'Overview', 'dashboard', ['sales.dashboard'], { end: true }), i('/app/sales/me', 'My day', 'calendar', ['activity.edit'])]],
    ['Find', [i('/app/sales/leads', 'Leads', 'user-plus', ['lead.view']), i('/app/sales/customers', 'Customers', 'building', ['customer.view']), i('/app/sales/pipeline', 'Pipeline', 'kanban', ['opportunity.view'])]],
    ['In the field', [i('/app/sales/followups', 'Follow-ups', 'calendar-clock', ['activity.edit']), i('/app/sales/visits', 'Visits', 'map-pin', ['visit.view'])]],
    ['Sell', [i('/app/sales/quotations', 'Quotations', 'file-text', ['quotation.view']), i('/app/sales/orders', 'Sales orders', 'shopping-cart', ['order.view']), i('/app/sales/backorders', 'Backorder tracker', 'hourglass', ['sales.dashboard']), i('/app/sales/dealer-orders', 'Dealer order desk', 'store', ['sales.dashboard']), i('/app/sales/invoices', 'Invoices', 'receipt-text', ['order.view', 'accounts.view']), i('/app/sales/collections', 'Collections', 'wallet', ['collection.view'])]],
    ['Team', [i('/app/sales/team', 'Team performance', 'trophy', ['sales.dashboard']), i('/app/sales/targets', 'Targets', 'target', ['target.view']), i('/app/sales/incentives', 'Incentives', 'star', ['target.view']), i('/app/admin/teams', 'Teams', 'users', ['team.manage']), i('/app/admin/price-lists', 'Price lists', 'tags', ['sales.config'])]],
  ] },
  { key: 'inventory', label: 'Inventory', icon: 'boxes', home: '/app/inventory', need: ['stock.view'], groups: [
    ['', [i('/app/inventory', 'Warehouse home', 'dashboard', ['inventory.dashboard', 'grn.edit', 'pick.do'], { end: true }), i('/app/inventory/health', 'Stock health', 'gauge', ['inventory.dashboard'])]],
    ['Stock', [i('/app/inventory/products', 'Products', 'package', ['product.view']), i('/app/inventory/stock', 'Stock on hand', 'boxes', ['stock.view']), i('/app/inventory/ledger', 'Stock ledger', 'scroll', ['stock.view']), i('/app/inventory/batches', 'Batches', 'tags', ['stock.view']), i('/app/inventory/serials', 'Serial numbers', 'scan-barcode', ['stock.view']), i('/app/inventory/reservations', 'Reservations', 'lock', ['stock.view']), i('/app/m/stock_ticket', 'No-stock tickets', 'life-buoy', ['stock.view'])]],
    ['Inward', [i('/app/inventory/expected', 'Expected goods', 'calendar-clock', ['grn.edit', 'po.view']), i('/app/inventory/receipts', 'Goods receipts', 'package-check', ['grn.edit', 'po.view'])]],
    ['Outward', [i('/app/inventory/pick', 'Pick and pack', 'list-checks', ['pick.do']), i('/app/inventory/dispatch', 'Dispatch', 'send', ['dispatch.do']), i('/app/inventory/backorders', 'Backorders', 'hourglass', ['inventory.dashboard']), i('/app/inventory/picking', 'Picking', 'list-checks', ['pick.do', 'order.view']), i('/app/inventory/packing', 'Packing', 'package-open', ['pick.do', 'order.view']), i('/app/inventory/dispatches', 'Dispatches', 'truck', ['dispatch.do', 'pick.do', 'order.view']), i('/app/inventory/returns', 'Customer returns', 'undo-2', ['return.edit', 'order.view'])]],
    ['Control', [i('/app/inventory/transfers', 'Transfers', 'arrow-left-right', ['transfer.edit', 'stock.view']), i('/app/inventory/adjustments', 'Adjustments', 'scale', ['adjust.edit', 'stock.view']), i('/app/inventory/counts', 'Stock counts', 'clipboard-check', ['count.edit', 'adjust.edit']), i('/app/inventory/reorder', 'Reorder planning', 'refresh-cw', ['reorder.manage']), i('/app/inventory/tasks', 'Tasks', 'clipboard-list', ['stock.view']), i('/app/inventory/warehouses', 'Warehouses', 'warehouse', ['stock.view'])]],
  ] },
  { key: 'purchase', label: 'Purchase', icon: 'shopping-cart', home: '/app/purchase', need: ['po.view', 'pr.view', 'rfq.view'], groups: [
    ['', [i('/app/purchase', 'Purchase home', 'dashboard', ['purchase.dashboard', 'po.edit'], { end: true })]],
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
  { key: 'bank', label: 'Banking', icon: 'banknote', home: '/app/bank', need: ['bank.view'], groups: [['', [i('/app/bank', 'Overview', 'dashboard', ['bank.view'], { end: true })]], ['Invoices', [i('/app/bank/receivables', 'Customer invoices due', 'arrow-down-left', ['accounts.view']), i('/app/bank/payables', 'Supplier invoices due', 'arrow-up-right', ['accounts.view'])]]] },
  { key: 'hr', label: 'HR and payroll', icon: 'users', home: '/app/hr', need: ['hr.view'], groups: [['', [i('/app/hr', 'Overview', 'dashboard', ['hr.view'], { end: true }), i('/app/hr/week', 'Week plan', 'calendar-range', ['hr.view'])]]] },
  { key: 'performance', label: 'Performance', icon: 'trophy', home: '/app/performance', need: ['perf.view'], groups: [['', [i('/app/performance', 'Overview', 'dashboard', ['perf.view'], { end: true }), i('/app/performance/targets', 'Targets', 'target', ['target.view']), i('/app/performance/incentives', 'Incentives', 'star', ['target.view'])]]] },
  { key: 'make', label: 'Manufacturing', icon: 'factory', home: '/app/make', need: ['make.view'], groups: [['', [i('/app/make', 'Overview', 'dashboard', ['make.view'], { end: true })]]] },
  { key: 'service', label: 'Service', icon: 'wrench', home: '/app/service', need: ['service.view'], groups: [['', [i('/app/service', 'Overview', 'dashboard', ['service.view'], { end: true })]]] },
  { key: 'marketing', label: 'Marketing', icon: 'megaphone', home: '/app/marketing', need: ['marketing.view'], groups: [['', [i('/app/marketing', 'Overview', 'dashboard', ['marketing.view'], { end: true }), i('/app/marketing/ai-calls', 'AI calling', 'bot', ['marketing.view'])]], ['Find', [i('/app/marketing/leads', 'Leads', 'user-plus', ['lead.view']), i('/app/marketing/customers', 'Customers', 'building', ['customer.view']), i('/app/marketing/followups', 'Follow-ups', 'calendar-clock', ['activity.edit'])]]] },
  { key: 'audit', label: 'Audit', icon: 'search-check', home: '/app/audit', need: ['audit.remark', 'audit.view'], groups: [['', [i('/app/audit', 'Overview', 'dashboard', ['audit.view'], { end: true }), i('/app/admin/audit', 'Audit trail', 'scroll', ['audit.view']), i('/app/m/audit_pack', 'Audit packs', 'archive', ['audit.view'])]], ['Read-only books', [i('/app/audit/books', 'Trial balance and checks', 'scale', ['accounts.view']), i('/app/audit/journals', 'Journal', 'book', ['accounts.view']), i('/app/audit/invoices', 'Sales invoices', 'receipt-text', ['accounts.view']), i('/app/audit/payables', 'Supplier invoices', 'file-text', ['accounts.view']), i('/app/audit/orders', 'Sales orders', 'shopping-cart', ['order.view']), i('/app/audit/customers', 'Customers', 'building', ['customer.view']), i('/app/audit/stock', 'Stock on hand', 'boxes', ['stock.view'])]]] },
  { key: 'admin', label: 'Administration', icon: 'settings', home: '/app/admin/users', need: ['user.manage', 'settings.manage', 'it.view'], groups: [
    ['', [i('/app/system', 'System overview', 'monitor', ['it.view'], { end: true }), i('/app/system/sessions', 'Signed-in devices', 'smartphone', ['it.view', 'user.manage']), i('/app/admin/users', 'Users', 'users', ['user.manage']), i('/app/admin/roles', 'Roles and access', 'shield', ['user.manage']), i('/app/admin/settings', 'Rules and company', 'settings', ['settings.manage']), i('/app/admin/setup', 'Lists and stages', 'list-checks', ['settings.manage', 'sales.config']), i('/app/admin/audit', 'Audit trail', 'scroll', ['audit.view']), i('/app/admin/outbox', 'Outgoing e-mail', 'mail', ['settings.manage'])]],
  ] },
]
/** D3, D4, D6 and D7 of the specification have their own short menus: these screens and no others. `more` are pages that open from a panel, not from the menu. */
const REPORTS_PAGE = i('/app/reports', 'Reports', 'bar-chart', ['report.sales', 'report.inventory', 'report.purchase'])
export const SHORT: Record<string, { label: string; items: Item[]; more: string[] }> = {
  sales: { label: 'Sales Manager', items: [i('/app/sales', 'Dashboard', 'dashboard', undefined, { end: true }), i('/app/sales/pipeline', 'Pipeline board', 'kanban'), i('/app/sales/quotations', 'Quotations', 'file-text'), i('/app/sales/orders', 'Orders', 'shopping-cart'), i('/app/sales/backorders', 'Backorder tracker', 'hourglass'), i('/app/sales/team', 'Team performance', 'trophy'), i('/app/sales/dealer-orders', 'Dealer order desk', 'store'), REPORTS_PAGE],
    more: ['leads', 'customers', 'followups', 'invoices', 'targets'] },
  field: { label: 'Field sales', items: [i('/app/sales/me', 'Mobile home', 'calendar', undefined, { end: true }), i('/app/sales/customers', 'Customer 360', 'building'), i('/app/sales/orders/new/edit', 'Quick order', 'shopping-cart'), i('/app/m/field_receipt', 'Collection entry', 'hand-coins'), i('/app/sales/share', 'PDF share centre', 'file-text'), i('/app/mine', 'Attendance', 'calendar-check'), i('/app/sales/targets', 'My targets', 'target')],
    more: ['leads', 'followups', 'visits', 'estimates', 'quotations', 'orders', 'invoices'] },
  purchase: { label: 'Purchase', items: [i('/app/purchase', 'Purchase home', 'dashboard', undefined, { end: true }), i('/app/purchase/requisitions', 'Requisition review', 'clipboard-list'), i('/app/purchase/orders/new/edit', 'PO entry', 'shopping-cart', ['po.edit']), i('/app/purchase/grn', 'Goods receipts', 'package-check'), i('/app/purchase/suppliers', 'Suppliers', 'building'), REPORTS_PAGE],
    more: ['orders', 'invoices', 'reorder', 'rfqs', 'compare'] },
  inventory: { label: 'Inventory and warehouse', items: [i('/app/inventory', 'Warehouse home', 'dashboard', undefined, { end: true }), i('/app/inventory/receive', 'Receive goods', 'package-check'), i('/app/inventory/pick', 'Pick and pack', 'list-checks'), i('/app/inventory/dispatch', 'Dispatch', 'send'), i('/app/inventory/counts', 'Count', 'clipboard-check'), i('/app/inventory/ledger', 'Stock ledger', 'scroll'), REPORTS_PAGE],
    more: ['stock', 'products', 'receipts', 'transfers', 'adjustments', 'dispatches', 'health', 'backorders'] },
}
export const SHARED: Item[] = [i('/app/mine', 'Attendance and requests', 'calendar-check'), i('/app/assistant', 'Assistant', 'bot'), i('/app/approvals', 'Approvals', 'stamp', undefined, { badge: 'approvals' }), i('/app/reports', 'Reports', 'bar-chart', ['report.sales', 'report.inventory', 'report.purchase', 'report.accounts', 'report.hr', 'report.make', 'report.marketing', 'report.perf', 'report.bank'])]
export const PORTAL: Space = { key: 'supplier', label: 'Supplier portal', icon: 'truck', home: '/supplier', need: [], groups: [['', [
  i('/supplier', 'Overview', 'dashboard', undefined, { end: true }), i('/supplier/products', 'Your products', 'package'), i('/supplier/rfqs', 'Requests to quote', 'file-question', ['portal.orders']), i('/supplier/orders', 'Purchase orders', 'shopping-cart'), i('/supplier/receipts', 'Goods received', 'package-check'), i('/supplier/invoices', 'Invoices', 'receipt-text', ['portal.money']), i('/supplier/payments', 'Payments', 'banknote', ['portal.money']), i('/supplier/returns', 'Returns', 'undo-2'), i('/supplier/profile', 'Profile and documents', 'building')]]] }

export const DEALER: Space = { key: 'dealer', label: 'Dealer portal', icon: 'store', home: '/dealer', need: [], groups: [['', [
i('/dealer', 'Home', 'dashboard', undefined, { end: true }), i('/dealer/ledger', 'Ledger and ageing', 'scroll'), i('/dealer/orders', 'Orders', 'shopping-cart'), i('/dealer/payments', 'Payment submission', 'banknote'), i('/dealer/targets', 'Targets and purchases', 'target'), i('/dealer/documents', 'Documents', 'file-text'), i('/dealer/profile', 'My details', 'building')]]] }

/** Which department a register belongs to, so that its pages keep that department's menu and colour. */
const REGISTERS: Record<string, string> = {
  accounts: 'account cost_centre voucher expense note advance interest period budget commitment einvoice eway itc gst_return tds tds_challan asset asset_care depreciation dispute compliance interco interco_in dealer_payment online_payment credit_change field_receipt',
  bank: 'bank_account bank_import bank_txn bank_recon cheque settlement loan',
  performance: 'attribution clawback',
  hr: 'employee attendance leave leave_rule shift roster holiday opening candidate interview offer onboarding staff_doc payroll pay_item staff_loan payslip review training',
  make: 'work_centre bom plan work_order downtime quality',
  service: 'service_request job_card warranty_rule warranty claim amc amc_visit',
  marketing: 'campaign spend connector source_map event escalation assignment_rule template consent message call_campaign call dnc voice_order alias market_account sku_map market_order market_return market_settlement',
  sales: 'contract scheme territory route ticket price_change dealer_target credit_release',
  purchase: 'supplier_claim rate_contract po_cancel',
  inventory: 'stock_ticket unit_rule tree vehicle trip label brand',
  owner: 'alert',
  admin: 'workflow workflow_run task automation offline_work report_plan integration api_key access_review backup conflict release incident policy notify_choice',
  audit: 'audit_grant audit_pack finding legal_hold',
}
const AREA_OF: Record<string, string> = Object.fromEntries(Object.entries(REGISTERS).flatMap(([a, l]) => l.split(' ').map((k) => [k, a])))

const DOCS: Record<string, string> = { visit: 'sales', quotation: 'sales', order: 'sales', incentive: 'sales', invoice: 'accounts', supplier_invoice: 'purchase', grn: 'inventory', pick: 'inventory', pack: 'inventory', dispatch: 'inventory', transfer: 'inventory', adjustment: 'inventory', count: 'inventory', sales_return: 'inventory', requisition: 'purchase', rfq: 'purchase', po: 'purchase', purchase_return: 'purchase' }
/** The dashboard a home page belongs to. */
export const deskAt = (home: string) => (home.startsWith('/app/sales/me') ? 'field' : spaceOf(home) ?? 'none')
/** Which line a page belongs to. Shared pages keep the line you came from. */
export function spaceOf(path: string): string | null {
  const [, root, a, b] = path.split('/')
  if (root === 'supplier' || root === 'dealer') return root
  if (a === 'm') return AREA_OF[b] ?? null
  if (a === 'system') return 'admin'
  if (a === 'modules') return 'owner'
  if (a === 'warehouse') return 'inventory'
  if (a === 'doc') return DOCS[b] ?? AREA_OF[b] ?? null
  if (a === 'admin' && ['teams', 'price-lists'].includes(b)) return 'sales'
  return SPACES.some((s) => s.key === a) ? a : null
}
