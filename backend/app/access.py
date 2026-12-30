"""Permission catalogue and the default roles. Roles can be edited later in Administration."""

PERMISSIONS = {
    "sales": {
        "sales.dashboard": "See the sales manager dashboard", "lead.view": "See leads", "lead.edit": "Create and edit leads",
        "lead.assign": "Assign and reassign leads", "customer.view": "See customers", "customer.edit": "Create and edit customers",
        "opportunity.view": "See the pipeline", "opportunity.edit": "Move and edit opportunities", "activity.edit": "Plan and complete follow-ups",
        "visit.view": "See field visits", "visit.edit": "Plan visits, check in and check out", "quotation.view": "See quotations",
        "quotation.edit": "Create, revise and send quotations", "order.view": "See sales orders", "order.edit": "Create and amend sales orders",
        "order.confirm": "Confirm sales orders", "order.cancel": "Cancel sales orders", "credit.override": "Release an order from a credit block",
        "collection.view": "See outstanding balances", "collection.edit": "Record collection follow-ups", "target.view": "See targets",
        "target.manage": "Set targets and incentive rules", "team.manage": "Manage sales teams", "sales.config": "Set lead sources, stages and price lists",
        "crm.view": "See contracts, schemes, territories and tickets", "crm.edit": "Manage contracts, schemes, territories and tickets", "price.edit": "Upload price lists", "price.approve": "Put old prices back"},
    "inventory": {
        "inventory.dashboard": "See the inventory dashboard", "product.view": "See products", "product.edit": "Create and edit products",
        "stock.view": "See stock and the ledger", "stock.cost": "See stock cost and valuation", "warehouse.manage": "Manage warehouses and bins",
        "grn.edit": "Receive goods", "grn.approve": "Inspect and approve goods receipts", "grn.post": "Post goods receipts to stock",
        "reserve.manage": "Release and allocate reservations", "pick.do": "Pick and pack", "dispatch.do": "Dispatch goods",
        "transfer.edit": "Create and move transfers", "adjust.edit": "Request stock adjustments", "count.edit": "Run stock counts",
        "reorder.manage": "Set reorder rules and raise purchase requests", "task.manage": "Assign warehouse tasks", "return.edit": "Receive customer returns",
        "ops.edit": "Manage units, vehicles, trips and labels"},
    "purchase": {
        "purchase.dashboard": "See the purchase manager dashboard", "pr.view": "See requisitions", "pr.edit": "Create requisitions",
        "rfq.view": "See RFQs and supplier quotes", "rfq.edit": "Create RFQs and choose suppliers", "po.view": "See purchase orders",
        "po.edit": "Create, amend and cancel purchase orders", "supplier.view": "See suppliers", "supplier.edit": "Create and approve suppliers",
        "pinvoice.view": "See supplier invoices", "pinvoice.match": "Match and verify supplier invoices", "preturn.edit": "Create purchase returns"},
    "accounts": {
        "accounts.view": "See receivables, payables and journals", "invoice.post": "Post sales invoices", "receipt.post": "Post customer receipts",
        "payment.post": "Post supplier invoices and record payments", "accounts.edit": "Enter vouchers, notes, GST and TDS", "accounts.approve": "Reverse entries, charge interest and lock periods"},
    "bank": {"bank.view": "See banks, cheques and settlements", "bank.edit": "Import statements and match them"},
    "hr": {"hr.view": "See employees, pay and attendance", "hr.edit": "Manage employees, leave and hiring", "hr.approve": "Approve attendance", "payroll.run": "Prepare payroll", "asset.view": "See assets", "asset.edit": "Give out, take back and maintain assets", "perf.view": "See the performance of every employee"},
    "make": {"make.view": "See production", "make.edit": "Plan and run production", "make.approve": "Approve bills, release and close work orders, scrap and extra material"},
    "service": {"service.view": "See service jobs, warranties and contracts", "service.edit": "Manage service jobs, warranties and contracts", "service.manage": "See and assign every job, not only one's own"},
    "marketing": {"marketing.view": "See campaigns, messages and marketplaces", "marketing.edit": "Work on messages, calls and marketplaces", "marketing.manage": "Manage campaigns, spend, channels, rules and call campaigns"},
    "admin": {
        "owner.dashboard": "See the owner dashboard", "user.manage": "Manage users and roles", "settings.manage": "Change company settings and approval rules",
        "audit.view": "See the audit trail", "audit.remark": "Raise audit remarks", "report.audit": "Reports of the audit trail", "audit.grant": "Give auditors access to years and books", "it.view": "See the system dashboard", "it.edit": "Manage rules, schedules, backups and services"},
    "reports": {"report.sales": "Run sales reports", "report.inventory": "Run inventory reports", "report.purchase": "Run purchase reports",
                "report.accounts": "Run accounts reports", "report.hr": "Run employee reports", "report.make": "Run production and service reports", "report.marketing": "Run marketing reports", "report.perf": "Run performance reports", "report.bank": "Run bank reports"},
    "portal": {"portal.use": "Use the supplier portal", "portal.orders": "Answer requests, orders and deliveries in the supplier portal", "portal.money": "Send invoices and see payments in the supplier portal", "portal.profile": "Change the supplier's own details and bank account", "dealer.use": "Use the dealer portal"},
}
ALL = [k for area, group in PERMISSIONS.items() if area != "portal" for k in group]
S, I, P = (list(PERMISSIONS[a]) for a in ("sales", "inventory", "purchase"))
BOOKS, HR, MAKE, SERVE, MARKET = (list(PERMISSIONS[a]) for a in ("bank", "hr", "make", "service", "marketing"))
SELL = ["lead.view", "lead.edit", "customer.view", "customer.edit", "opportunity.view", "opportunity.edit", "activity.edit", "visit.view",
        "visit.edit", "quotation.view", "quotation.edit", "order.view", "order.edit", "order.confirm", "collection.view", "collection.edit",
        "target.view", "product.view", "stock.view", "crm.view"]
BUY = ["pr.view", "pr.edit", "rfq.view", "rfq.edit", "po.view", "po.edit", "supplier.view", "pinvoice.view", "pinvoice.match", "preturn.edit",
       "product.view", "stock.view", "stock.cost", "report.purchase"]
STORE = ["product.view", "stock.view", "grn.edit", "pick.do", "transfer.edit", "count.edit"]

# key: (name, scope of sales records, home page, permissions)
ROLES = {
    "owner": ("Owner", "all", "/app/owner", ALL),
    "admin": ("Administrator", "all", "/app/admin/users", ALL),  # sees all of it and changes only what core.ADMIN_WORK names
    "sales_manager": ("Sales Manager", "all", "/app/sales", S + ["product.view", "stock.view", "report.sales", "report.perf", "perf.view", "marketing.view", "service.view"]),
    "team_leader": ("Sales Team Leader", "team", "/app/sales", SELL + ["sales.dashboard", "lead.assign", "order.cancel", "report.sales"]),
    "sales_executive": ("Sales Executive", "own", "/app/sales/me", SELL),
    "field_executive": ("Field Sales Executive", "own", "/app/sales/me", SELL),
    "inside_sales": ("Inside Sales Executive", "own", "/app/sales/me", [p for p in SELL if p != "visit.edit"]),
    "sales_admin": ("Sales Coordinator", "all", "/app/sales", SELL + ["lead.assign", "sales.config", "sales.dashboard", "target.manage", "team.manage", "report.sales"]),
    "inventory_manager": ("Inventory Manager", "all", "/app/inventory", I + ["pr.view", "pr.edit", "po.view", "order.view", "supplier.view", "report.inventory"]),
    "warehouse_manager": ("Warehouse Manager", "all", "/app/inventory", [p for p in I if p != "product.edit"] + ["po.view", "order.view", "report.inventory", "invoice.post"]),
    "warehouse_supervisor": ("Warehouse Supervisor", "all", "/app/warehouse", STORE + ["inventory.dashboard", "grn.approve", "dispatch.do", "adjust.edit", "task.manage", "return.edit", "reserve.manage", "po.view", "order.view"]),
    "storekeeper": ("Storekeeper", "all", "/app/warehouse", STORE),
    "stock_controller": ("Stock Controller", "all", "/app/inventory", STORE + ["inventory.dashboard", "stock.cost", "adjust.edit", "grn.approve", "grn.post", "reserve.manage", "reorder.manage", "report.inventory"]),
    "dispatch_executive": ("Dispatch Executive", "all", "/app/warehouse", ["product.view", "stock.view", "pick.do", "dispatch.do", "order.view", "invoice.post"]),
    "inventory_auditor": ("Inventory Auditor", "all", "/app/inventory", ["product.view", "stock.view", "stock.cost", "count.edit", "inventory.dashboard", "report.inventory", "audit.view"]),
    "purchase_manager": ("Purchase Manager", "all", "/app/purchase", P + ["product.view", "product.edit", "stock.view", "stock.cost", "reorder.manage", "report.purchase"]),
    "purchase_leader": ("Purchase Team Leader", "all", "/app/purchase", BUY + ["purchase.dashboard"]),
    "purchase_executive": ("Purchase Executive", "own", "/app/purchase/me", BUY),
    "procurement_officer": ("Procurement Officer", "own", "/app/purchase/me", BUY),
    "purchase_approver": ("Purchase Approver", "all", "/app/purchase", ["purchase.dashboard", "pr.view", "rfq.view", "po.view", "supplier.view", "pinvoice.view", "product.view", "stock.view", "report.purchase"]),
    "purchase_accounts": ("Purchase Accounts Executive", "all", "/app/accounts", ["pinvoice.view", "pinvoice.match", "po.view", "supplier.view", "accounts.view", "payment.post", "report.purchase", "report.accounts", "product.view"]),
    "accountant": ("Accountant", "all", "/app/accounts", ["accounts.view", "invoice.post", "receipt.post", "payment.post", "collection.view", "customer.view", "order.view", "pinvoice.view", "po.view", "supplier.view", "stock.view", "stock.cost", "product.view", "report.accounts", "report.sales", "report.purchase", "accounts.edit", "hr.approve", "asset.view", "asset.edit", "report.bank", *BOOKS]),
    "accounts_manager": ("Accounts Manager", "all", "/app/accounts", [*PERMISSIONS["accounts"], *BOOKS, "report.bank", "report.perf", "target.view", "hr.approve", "payroll.run", "hr.view", "asset.view", "asset.edit", "collection.view", "customer.view", "order.view", "pinvoice.view", "po.view", "supplier.view", "stock.view", "stock.cost", "product.view", "report.accounts", "report.sales", "report.purchase", "report.hr", "audit.view"]),
    "treasury": ("Bank and Treasury Executive", "all", "/app/bank", [*BOOKS, "accounts.view", "report.accounts", "report.bank"]),
    "hr_manager": ("HR Manager", "all", "/app/hr", [*HR, "report.hr", "report.perf", "target.view"]),
    "hr_executive": ("HR Executive", "all", "/app/hr", ["hr.view", "hr.edit", "report.hr", "asset.view", "asset.edit"]),
    "performance_manager": ("Performance Manager", "all", "/app/performance", ["perf.view", "target.view", "target.manage", "report.perf", "report.sales"]),
    "production_manager": ("Production Manager", "all", "/app/make", [*MAKE, "product.view", "stock.view", "stock.cost", "pr.view", "pr.edit", "report.make", "report.inventory"]),
    "quality_inspector": ("Quality Inspector", "all", "/app/make", ["make.view", "make.edit", "product.view", "stock.view"]),
    "service_manager": ("Service Manager", "all", "/app/service", [*SERVE, "customer.view", "product.view", "stock.view", "report.make"]),
    "technician": ("Technician", "all", "/app/service", ["service.view", "service.edit", "customer.view", "product.view", "stock.view"]),
    "marketing_manager": ("Marketing Manager", "all", "/app/marketing", [*MARKET, "crm.view", "crm.edit", "lead.view", "lead.edit", "lead.assign", "customer.view", "product.view", "report.marketing", "report.sales"]),
    "telecaller": ("Telecaller", "all", "/app/marketing", ["marketing.view", "marketing.edit", "lead.view", "lead.edit", "customer.view", "activity.edit", "product.view"]),
    "auditor": ("Auditor", "all", "/app/audit", ["audit.view", "asset.view", "audit.remark", "accounts.view", "bank.view", "order.view", "po.view", "pinvoice.view", "supplier.view", "customer.view", "product.view", "stock.view", "stock.cost", "report.accounts", "report.sales", "report.purchase", "report.inventory", "report.hr", "report.bank", "report.audit"]),
    "it_admin": ("IT Administrator", "all", "/app/system", ["it.view", "it.edit", "user.manage", "audit.view"]),
    "marketing_executive": ("Marketing Executive", "all", "/app/marketing", ["marketing.view", "marketing.edit", "lead.view", "lead.edit", "customer.view", "product.view", "activity.edit", "report.marketing"]),
    "supplier": ("Supplier Admin", "own", "/supplier", ["portal.use", "portal.orders", "portal.money", "portal.profile"]),
    "supplier_sales": ("Supplier Sales", "own", "/supplier", ["portal.use", "portal.orders"]),
    "supplier_accounts": ("Supplier Accounts", "own", "/supplier", ["portal.use", "portal.money"]),
    "dealer": ("Dealer", "own", "/dealer", ["dealer.use"]),
}

# The fifteen dashboards. Each has its own card and its own sign-in page: key: (name, page, permission that opens it)
DOORS = {
    "owner": ("Owner Command Centre", "/app/owner", "owner.dashboard"), "accounts": ("Accounts", "/app/accounts", "accounts.view"), "sales": ("Sales Manager", "/app/sales", "sales.dashboard"),
    "field": ("Employee and Field Sales", "/app/sales/me", "order.edit"), "dealer": ("Dealer Portal", "/dealer", "dealer.use"), "purchase": ("Purchase", "/app/purchase", "purchase.dashboard"),
    "inventory": ("Inventory and Warehouse", "/app/inventory", "inventory.dashboard"), "hr": ("HR and Payroll", "/app/hr", "hr.view"), "performance": ("Employee Performance", "/app/performance", "perf.view"),
    "bank": ("Banking and Treasury", "/app/bank", "bank.view"), "make": ("Manufacturing", "/app/make", "make.view"), "service": ("Workshop and Service", "/app/service", "service.view"),
    "marketing": ("Marketing and CRM", "/app/marketing", "marketing.view"), "audit": ("Auditor", "/app/audit", "audit.view"), "system": ("System Administrator", "/app/system", "it.view"), "supplier": ("Supplier Portal", "/supplier", "portal.use")}

# Only these two may be asked for by signing up. Everywhere else the administrator adds the e-mail address first.
SIGN_UP = ("owner", "system")


def opens(home):
    """The dashboard a role starts on, from its home page."""
    home = {"/app/warehouse": "/app/inventory", "/app/admin/users": "/app/system"}.get(home, home)
    fits = [(len(page), name) for name, page, _ in DOORS.values() if home == page or home.startswith(page + "/")]
    return max(fits)[1] if fits else None
