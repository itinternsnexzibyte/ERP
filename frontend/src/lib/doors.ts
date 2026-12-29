/** The fifteen dashboards. Each has its own card on the Dashboards page and its own sign-in. `need` opens it. */
export interface Door { key: string; name: string; text: string; icon: string; home: string; need: string; line: string }
const d = (key: string, name: string, text: string, icon: string, home: string, need: string, line: string): Door => ({ key, name, text, icon, home, need, line })
// Three colours in all. `line` names the one a dashboard uses on its card, its sign-in and inside:
// sales = deep green (company and selling), inventory = green (goods), purchase = bronze (buying, money and people).
export const DOORS: Door[] = [
  d('owner', 'Owner Command Centre', 'The whole company on one page, thirty daily figures and alerts', 'gauge', '/app/owner', 'owner.dashboard', 'sales'),
  d('system', 'System Administrator', 'Users, roles, rules, access keys, health and backups', 'monitor', '/app/system', 'it.view', 'sales'),
  d('sales', 'Sales Manager', 'Team pipeline, targets, quotations, orders and collections', 'trending-up', '/app/sales', 'sales.dashboard', 'sales'),
  d('field', 'Employee and Field Sales', 'My day, visits on a map, follow-ups, attendance and claims', 'map-pin', '/app/sales/me', 'order.edit', 'sales'),
  d('dealer', 'Dealer Portal', 'Your prices, orders, bills, payments, schemes and questions', 'store', '/dealer', 'dealer.use', 'sales'),
  d('marketing', 'Marketing and CRM', 'Campaigns, leads, messages, calls and marketplaces', 'megaphone', '/app/marketing', 'marketing.view', 'sales'),
  d('purchase', 'Purchase', 'Requisitions, supplier offers, orders and invoice matching', 'shopping-cart', '/app/purchase', 'purchase.dashboard', 'purchase'),
  d('accounts', 'Accounts', 'Bills, receipts, payments, vouchers, GST, TDS and final accounts', 'landmark', '/app/accounts', 'accounts.view', 'purchase'),
  d('bank', 'Banking and Treasury', 'Balances, statement matching, cheques, loans and cash ahead', 'banknote', '/app/bank', 'bank.view', 'purchase'),
  d('hr', 'HR and Payroll', 'People, attendance, leave, hiring, payroll and payslips', 'users', '/app/hr', 'hr.view', 'purchase'),
  d('performance', 'Employee Performance', 'Scorecards, targets reached, reviews and training', 'trophy', '/app/performance', 'perf.view', 'purchase'),
  d('audit', 'Auditor', 'Read-only books, unusual entries, remarks and the audit pack', 'search-check', '/app/audit', 'audit.view', 'purchase'),
  d('inventory', 'Inventory and Warehouse', 'Stock, receiving, picking, dispatch, transfers and counts', 'boxes', '/app/inventory', 'inventory.dashboard', 'inventory'),
  d('make', 'Manufacturing', 'Bills of material, work orders, stages, cost and quality', 'factory', '/app/make', 'make.view', 'inventory'),
  d('service', 'Workshop and Service', 'Requests, job cards, warranty, claims and maintenance contracts', 'wrench', '/app/service', 'service.view', 'inventory'),
]
/** Suppliers keep their own door as well. */
export const SUPPLIER = d('supplier', 'Supplier Portal', 'Requests to quote, orders, shipments, invoices and payments', 'truck', '/supplier', 'portal.use', 'inventory')
export const DOOR: Record<string, Door> = Object.fromEntries([...DOORS, SUPPLIER].map((x) => [x.key, x]))
/** Only these offer a sign-up. For the rest, the administrator adds the e-mail address and the person signs in. */
export const SIGN_UP = ['owner', 'system']
const INSIDE: Record<string, string> = {
  owner: 'Daily report of thirty figures|Alerts|All companies together|Approvals|Every department',
  accounts: 'Vouchers and expenses|Receipts and payments|GST and TDS|Balance sheet|Budgets and assets',
  sales: 'Leads and pipeline|Quotations and orders|Targets|Schemes and prices|Collections',
  field: 'My day|Visits on a map|Follow-ups|Attendance|Expense claims',
  dealer: 'Products at your price|Your orders|Invoices and statement|Payments|Schemes and questions',
  purchase: 'Requisitions|Requests to quote|Purchase orders|Invoice matching|Supplier claims',
  inventory: 'Stock on hand|Goods receipts|Picking and dispatch|Transfers|Stock counts',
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
