/** The fifteen dashboards. Each has its own card on the Dashboards page and its own sign-in. `need` opens it. */
export interface Door { key: string; name: string; text: string; icon: string; home: string; need: string; line: string }
const d = (key: string, name: string, text: string, icon: string, home: string, need: string): Door => ({ key, name, text, icon, home, need, line: key })
// Three blues in all, alternating along the page. index.css says which one each key wears on its card, its sign-in and inside.
export const DOORS: Door[] = [
  d('owner', 'Owner Command Centre', 'The whole company on one page, thirty daily figures and alerts', 'gauge', '/app/owner', 'owner.dashboard'),
  d('system', 'System Administrator', 'Users, roles, rules, access keys, health and backups', 'monitor', '/app/system', 'it.view'),
  d('sales', 'Sales Manager', 'Pipeline, quotations, orders, backorders, credit gate and team targets', 'trending-up', '/app/sales', 'sales.dashboard'),
  d('field', 'Employee and Field Sales', 'My day, customers, quick orders, PDF sharing, attendance and targets', 'map-pin', '/app/sales/me', 'order.edit'),
  d('dealer', 'Dealer Portal', 'Your ledger, orders, payments, targets and documents', 'store', '/dealer', 'dealer.use'),
  d('marketing', 'Marketing and CRM', 'Campaigns, leads, messages, calls and marketplaces', 'megaphone', '/app/marketing', 'marketing.view'),
  d('purchase', 'Purchase', 'Requisitions, orders, price guidance, receipts and payables', 'shopping-cart', '/app/purchase', 'purchase.dashboard'),
  d('accounts', 'Accounts', 'Bills, receipts, payments, vouchers, GST, TDS and final accounts', 'landmark', '/app/accounts', 'accounts.view'),
  d('bank', 'Banking and Treasury', 'Balances, statement matching, cheques, loans and cash ahead', 'banknote', '/app/bank', 'bank.view'),
  d('hr', 'HR and Payroll', 'People, attendance, leave, hiring, payroll and payslips', 'users', '/app/hr', 'hr.view'),
  d('performance', 'Employee Performance', 'Scorecards, targets reached, reviews and training', 'trophy', '/app/performance', 'perf.view'),
  d('audit', 'Auditor', 'Read-only books, unusual entries, remarks and the audit pack', 'search-check', '/app/audit', 'audit.view'),
  d('inventory', 'Inventory and Warehouse', 'Stock, receiving, pick and pack, dispatch and counts', 'boxes', '/app/inventory', 'inventory.dashboard'),
  d('make', 'Manufacturing', 'Bills of material, work orders, stages, cost and quality', 'factory', '/app/make', 'make.view'),
  d('service', 'Workshop and Service', 'Requests, job cards, warranty, claims and maintenance contracts', 'wrench', '/app/service', 'service.view'),
]
/** Suppliers keep their own door as well. */
export const SUPPLIER = d('supplier', 'Supplier Portal', 'Requests to quote, orders, shipments, invoices and payments', 'truck', '/supplier', 'portal.use')
export const DOOR: Record<string, Door> = Object.fromEntries([...DOORS, SUPPLIER].map((x) => [x.key, x]))
/** Only these offer a sign-up. For the rest, the administrator adds the e-mail address and the person signs in. */
export const SIGN_UP = ['owner', 'system']
const INSIDE: Record<string, string> = {
  owner: 'Daily report of thirty figures|Alerts|All companies together|Approvals|Every department',
  accounts: 'Vouchers and expenses|Receipts and payments|GST and TDS|Balance sheet|Budgets and assets',
  sales: 'Pipeline board|Quotations and orders|Backorder tracker|Team performance|Dealer order desk',
  field: 'My day|Customers|Quick order|PDF share centre|Attendance|My targets',
  dealer: 'Ledger and ageing|Orders at your price|Payment submission|Targets and purchases|Documents',
  purchase: 'Requisition review|PO entry with price guidance|Goods receipts|Invoice matching|Supplier ledger',
  inventory: 'Receive goods|Pick and pack|Dispatch|Count|Stock ledger',
  hr: 'Employees|Attendance and leave|Hiring|Payroll|Payslips',
  performance: 'Scorecards|Targets reached|Activity|Reviews|Training',
  bank: 'Bank accounts|Statement matching|Cheques|Loans|Cash ahead',
  make: 'Bills of material|Work orders|Stages|Quality checks|Cost per piece',
  service: 'Service requests|Job cards|Warranty|Claims|Maintenance contracts',
  marketing: 'Campaigns|Leads by source|Messages|Calls|Marketplaces',
  audit: 'Read-only books|Unusual entries|Remarks|Audit trail|Audit pack',
  system: 'Users and roles|Rules|Access keys|Signed-in devices|Backups',
  supplier: 'Requests to quote|Purchase orders|Shipments|Invoices|Payments',
}
export const inside = (key: string) => (INSIDE[key] ?? '').split('|')
