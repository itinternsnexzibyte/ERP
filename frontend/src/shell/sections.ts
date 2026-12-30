/** The sidebar of every dashboard: its own sections, which open and close, and in each section its own items.
 *  One line is one item: name > where it opens.
 *  Where: a page after /app/ (with its filters), r:report, m:register, p:one panel of the dashboard (p:panel@page for another page). */
export interface Entry { slug: string; label: string; to: string; only?: string }
export interface Section { slug: string; label: string; icon: string; items: Entry[] }
export interface Desk { key: string; name: string; home: string; sections: Section[] }

export const slug = (s: string) => s.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '')
function read(home: string, text: string): Section[] {
  const root = home.split('/')[1], out: Section[] = [], seen = new Set<string>()
  for (const row of text.trim().split('\n').map((x) => x.trim()).filter(Boolean)) {
    if (row.startsWith('=')) { const [label, icon] = row.slice(1).split('>').map((x) => x.trim()); out.push({ slug: slug(label), label, icon, items: out.length ? [] : [{ slug: 'dashboard', label: 'Dashboard', to: home }] }); continue }
    const [label, where] = row.split('>').map((x) => x.trim()), last = out[out.length - 1]
    let to = where.replace(/^go:/, ''), only: string | undefined
    if (to.startsWith('p:')) { const [panel, page] = to.slice(2).split('@'), at = page ? `/${root}/${page}` : home; only = panel; to = `${at}?panel=${slug(label)}` }
    else if (to.startsWith('r:')) to = `/app/reports?key=${to.slice(2)}`
    else if (to.startsWith('m:')) to = `/app/m/${to.slice(2)}`
    else to = `/${root}/${to}`
    // The last sections of a dashboard hold what no earlier section has.
    if (last.items.some((x) => x.to === to) || (/report|additional/.test(last.slug) && seen.has(to))) continue
    if (out.length > 1) seen.add(to)
    last.items.push({ slug: slug(label), label, to, only })
  }
  return out.filter((x) => x.items.length)
}
const desk = (home: string, key: string, name: string, text: string): [string, Desk] => [key, { key, name, home, sections: read(home, text) }]

/** Which dashboard has this address in its sidebar. */
export const has = (key: string, path: string) => !!DESKS[key]?.sections.some((s) => s.items.some((x) => { const p = x.to.split('?')[0]; return p === path || (p.split('/').length > 3 && !p.endsWith('/edit') && path.startsWith(`${p}/`)) }))
export const DESKS: Record<string, Desk> = Object.fromEntries([
  desk('/app/sales', 'sales', 'Sales', `
    = Sales overview > dashboard
    Sales today > r:daily_sales
    Weekly sales > r:weekly_sales
    Monthly sales > r:monthly_sales
    Yearly sales > r:yearly_sales
    Total quotations > sales/quotations
    Quotation value > p:Quotation pipeline
    Confirmed orders > sales/orders?sure=1
    Pending orders > sales/orders?status=draft,pending_approval
    Sales against targets > p:Team targets
    Pending dispatches > sales/orders?pending=1
    Pending collections > sales/invoices?unpaid=1
    Sales by employee > r:salesperson_sales
    Sales by product > r:product_sales
    Sales by segment > r:segment_sales
    Sales by company > p:Sales by company
    Sales trend > p:Sales, last 12 months
    Important alerts > notifications
    Pending approvals > approvals
    = Lead pipeline > user-plus
    All leads > sales/leads
    Pipeline board > sales/pipeline
    Lead funnel by stage, channel and segment > p:Lead funnel
    Without a salesperson > sales/leads?unassigned=1
    High priority > sales/leads?priority=high
    Possible duplicates > sales/leads?twins=1
    Late follow-ups and response time > p:Follow-up and SLA
    Follow-up calendar > sales/followups
    Won leads > sales/leads?status=won
    Lost leads and reasons > r:lost_leads
    Lead sources > r:lead_source
    Follow-up list > r:followups
    = Customer management > building
    All customers > sales/customers
    Customers who owe money > sales/customers?owing=1
    Territories > m:territory
    Prices agreed with customers > admin/price-lists
    Purchase history > r:customer_sales
    Customer ageing > r:receivable_ageing
    Contracts > m:contract
    Support tickets > m:ticket
    Open support tickets > m:ticket?status=open
    New support ticket > m:ticket?new=1
    Support ticket register > r:ticket_register
    = Quotation management > file-text
    New quotation > go:sales/quotations/new/edit
    All quotations > sales/quotations
    Waiting for approval > sales/quotations?status=pending_approval
    No-stock tickets from quotations > m:stock_ticket
    Sent to customers > sales/quotations?status=sent
    Converted into orders > sales/quotations?status=converted
    Rejected > sales/quotations?status=rejected
    Expired > sales/quotations?status=expired
    Quotation conversion > r:quotation_conversion
    Estimates > m:estimate
    = Sales order management > shopping-cart
    New sales order > go:sales/orders/new/edit
    All orders > sales/orders
    From accepted quotations > sales/orders?from_quote=1
    Where open orders stand > p:Open orders
    Waiting for approval > sales/orders?status=draft,pending_approval
    Partly fulfilled > sales/orders?status=partially_dispatched
    Backorders > sales/backorders
    Stock available, reserved and incoming > p:Stock and backorders
    Dealer orders > sales/dealer-orders
    Delivery schedule > r:delivery_schedule
    Cancelled orders > sales/orders?status=cancelled
    Sales order register > r:sales_orders
    = Dispatch and invoice > truck
    Orders to dispatch > sales/orders?pending=1
    Partly dispatched > sales/orders?status=partially_dispatched
    Dispatched orders > sales/orders?status=dispatched,completed
    Dispatch history > r:dispatch_register
    Invoices > sales/invoices
    Invoice conversations > sales/conversations
    Sales returns and credit notes > r:sales_returns
    = Credit and collection > wallet
    Customer outstanding > sales/invoices?unpaid=1
    Overdue invoices > sales/invoices?overdue=1
    Blocked customers and cash discount > p:Credit and discount gate
    Credit release requests > m:credit_release
    Payment promises and follow-ups > r:collection_followups
    Collection calendar > r:collection_calendar
    Money collected in the field > r:field_collections
    Receipt allocation > r:receipt_allocation
    = Sales team performance > trophy
    Employee-wise sales > p:By employee@sales/team
    Target against achievement > p:Targets running now@sales/team
    Product-wise sales > p:By product@sales/team
    Segment-wise sales > p:By segment@sales/team
    Lead conversion > r:lead_conversion
    Quotation conversion > r:quotation_conversion
    Sales by team > r:team_sales
    Targets > sales/targets
    Incentives > sales/incentives
    Teams > admin/teams
    Dealer targets > m:dealer_target
    Schemes and rebates > m:scheme
    = Additional sales screens > layers
    Sales register > r:sales_register
    Sales returns > r:sales_returns
    Delivery scheduling > r:delivery_schedule
    Dispatch register > r:dispatch_register
    Receipt allocation > r:receipt_allocation
    Sales margin > r:customer_profit
    Price and demand guidance > p:Price and demand guidance
    Approval centre > approvals
    Lost sales analysis > r:lost_sales
    Sales by territory > r:territory_sales
    Field visits > r:field_visits
    Price lists > admin/price-lists
    Price list uploads > m:price_change
    Lost sales, one by one > r:lost_list
    Price upload history > r:price_changes
    Daily field activity > r:daily_field
    Visit routes > m:route
    Papers shared > m:share_log`),

  desk('/app/sales/me', 'field', 'Field sales', `
    = My field dashboard > calendar
    Today's visits > sales/visits?tab=plan
    Completed visits > sales/visits?status=completed
    Pending visits > sales/visits?status=planned,in_progress
    My day and follow-ups due > p:My day
    Today's orders > sales/orders
    Daily sales > sales/invoices
    Monthly sales > p:My performance
    Target progress > sales/targets
    Pending approvals > approvals?view=sent
    = Attendance and location > map-pin
    Check in and check out > p:Today@mine
    My last days and corrections > p:My last days@mine
    Attendance history > m:attendance
    Leave > m:leave
    = Visit planning > calendar-range
    Day plan > sales/visits?tab=plan
    Week plan > sales/visits?tab=week
    All visits > sales/visits?tab=list
    Visit log and new visit > p:Visit log
    = Customer 360 > building
    My customers > sales/customers
    Find a customer or dealer > p:Customers and dealers
    Customers who owe money > sales/customers?owing=1
    My leads > sales/leads
    = Product catalogue and stock > package
    Products, photos, stock and prices > p:Products, stock and price
    = Quick quotation and order > shopping-cart
    New estimate > go:sales/estimates/new/edit
    New quotation > go:sales/quotations/new/edit
    New order > go:sales/orders/new/edit
    Latest papers > p:Estimate, quotation and order
    My quotations > sales/quotations
    My orders and their status > sales/orders
    Share a PDF > sales/share
    = Payment and collection > hand-coins
    Pending invoices > sales/invoices?unpaid=1
    Overdue invoices > sales/invoices?overdue=1
    Invoice conversations > sales/conversations
    Collection entry and history > m:field_receipt
    Waiting for approval > m:field_receipt?status=pending_approval
    Confirmed by Accounts > m:field_receipt?status=posted
    = Follow-up management > calendar-clock
    Follow-up calendar > sales/followups
    Overdue follow-ups > sales/followups?overdue=1
    Due today > sales/followups?today=1
    = My performance > trophy
    Sales by product and customer > p:My performance
    Targets and achievement > sales/targets
    Visits > sales/visits?tab=list
    Orders > sales/orders
    Collections > m:field_receipt
    Incentives > sales/incentives
    = Offline and synchronisation > refresh-cw
    Waiting work and conflicts > p:Offline and sync
    = Support tickets > life-buoy
    Raise a support ticket > m:ticket?new=1
    My support tickets > m:ticket?mine=1
    No-stock tickets from my quotations > m:stock_ticket?mine=1`),

  desk('/app/marketing', 'marketing', 'Marketing', `
    = Marketing overview > dashboard
    Total leads > marketing/leads
    Leads by source > p:Leads by channel
    Leads by campaign > r:campaign_result
    New leads, not contacted > marketing/leads?status=new,assigned
    Unassigned leads > marketing/leads?unassigned=1
    Duplicate leads > marketing/leads?twins=1
    Qualified leads > marketing/leads?status=qualified,proposal,negotiation,won
    Converted into quotations and orders > p:From the lead to the money
    Newest leads > p:Newest leads
    Campaigns running > m:campaign?status=running
    Marketing spend > m:spend
    Cost per lead and return > r:campaign_cost
    = Marketing channels > plug
    Results of each channel > p:Channels
    Connected channels > m:connector
    Channel events > m:event
    Events that failed > m:event?status=failed
    Lead source mapping > m:source_map
    WhatsApp messages > m:message
    Message templates > m:template
    Marketplace accounts > m:market_account
    Message register > r:message_register
    = Lead inbox > user-plus
    All leads > marketing/leads
    High priority, waiting > marketing/leads?status=new,assigned&priority=high
    Possible duplicates > marketing/leads?twins=1
    Late follow-ups > marketing/leads?late=1
    Follow-up calendar > marketing/followups
    Customers > marketing/customers
    Age of overdue follow-ups > r:followup_ageing
    = Campaign management > megaphone
    All campaigns > m:campaign
    Planned > m:campaign?status=planned
    Running > m:campaign?status=running
    Finished > m:campaign?status=finished
    Campaign spend > m:spend
    Campaign results > r:campaign_result
    Spend register > r:spend_register
    = Lead assignment > users
    Assignment rules > m:assignment_rule
    Unassigned leads > marketing/leads?unassigned=1
    Who works on what > p:Who works on what
    Leads by person > r:lead_load
    = AI calling and telecalling > phone
    Call campaigns > m:call_campaign
    Call log > m:call
    Calls by outcome > p:Calls by outcome
    Promises to pay > r:promise_calls
    Escalations > m:escalation
    AI calling > marketing/ai-calls
    Do-not-contact list > m:dnc
    Customer consent > m:consent
    Call register > r:call_register
    Escalation register > r:escalation_register
    = Campaign attribution and ROI > target
    Campaign cost and return > r:campaign_cost
    From campaign to collection > r:campaign_flow
    Results by channel > r:channel_flow
    Qualified leads > r:qualification
    Lead to order > r:lead_to_order
    Lead to invoice and collection > r:lead_to_invoice
    = Marketplaces and message orders > store
    Marketplace orders > m:market_order
    Marketplace returns > m:market_return
    Marketplace settlements > m:market_settlement
    Marketplace listings > m:sku_map
    Voice and message orders > m:voice_order
    Product short names > m:alias
    Marketplace sales > r:marketplace_sales
    Settlement register > r:settlement_register
    = Marketing reports > bar-chart
    Channel-wise leads > r:channel_flow
    Campaign-wise leads > r:campaign_result
    Employee-wise assignment > r:lead_load
    Lead conversion > r:lead_to_order
    Calling performance > r:call_outcomes
    Channel events and failures > r:event_register
    = Support tickets > life-buoy
    Raise a support ticket > m:ticket?new=1
    Support tickets > m:ticket`),

  desk('/app/purchase', 'purchase', 'Purchase', `
    = Purchase overview > dashboard
    Total purchase value > r:daily_purchase
    Purchase orders created > purchase/orders
    Pending purchase orders > purchase/orders?open=1
    Requisitions awaiting approval > purchase/requisitions?status=pending_approval
    Delayed supplier deliveries > purchase/orders?late=1
    Pending GRNs > purchase/grn
    Invoice mismatches > purchase/invoices?status=mismatch
    Supplier-wise purchase value > r:supplier_purchase
    Purchase trend > r:monthly_purchase
    Stock shortage alerts > p:Reorder
    = Purchase requisition > clipboard-list
    New requisition > go:purchase/requisitions/new/edit
    Low stock and suggested purchases > purchase/reorder
    Requisition queue > p:Requisition queue
    Awaiting approval > purchase/requisitions?status=pending_approval
    Approved, not ordered yet > purchase/requisitions?status=approved
    Requisition history > purchase/requisitions
    = Supplier selection > building
    All suppliers > purchase/suppliers
    Approved suppliers > purchase/suppliers?approved=true
    Preferred suppliers > purchase/suppliers?preferred=1
    Requests for quotation > purchase/rfqs
    Supplier quotations compared > r:quote_comparison
    Purchase history > r:supplier_purchase
    Delivery performance > r:supplier_delivery
    = Price comparison and guidance > tags
    Last, expected and selling price > p:Price guidance
    Price history > r:price_history
    Rate deviation > r:price_variance
    Supplier rate agreements > m:rate_contract
    Savings > r:purchase_savings
    = Purchase order management > shopping-cart
    New purchase order > go:purchase/orders/new/edit
    All purchase orders > purchase/orders
    Waiting for approval > purchase/orders?status=pending_approval
    Supplier to confirm > purchase/orders?status=sent,clarification
    Confirmed by the supplier > purchase/orders?status=confirmed
    Pending quantity and value > p:Purchase orders
    Pending value > r:pending_po
    Shipments on the way > purchase/expected
    Cancellation requests > m:po_cancel
    Approvals > r:approvals
    = GRN and quality inspection > package-check
    Goods to come and receipts > purchase/grn
    Partly received orders > purchase/orders?status=partially_received
    Quality and put-away > p:GRN and quality
    Waiting for approval > purchase/receipts?status=inspected
    Posted to stock > purchase/receipts?status=posted
    Short, damaged and rejected goods > r:grn_short
    = Purchase invoice matching > receipt-text
    Order, receipt and invoice compared > p:Invoice matching
    Waiting for matching > purchase/invoices?status=submitted,matched
    Mismatches > purchase/invoices?status=mismatch
    Verified > purchase/invoices?status=verified
    Rejected > purchase/invoices?status=rejected
    Matching history > r:invoice_matching
    = Supplier payables > wallet
    Supplier bills > purchase/invoices
    Outstanding, ageing and payment dates > p:Supplier payables
    Ageing > r:supplier_payables
    Payment calendar > r:payment_calendar
    Overdue bills > purchase/invoices?overdue=1
    Supplier ledgers > purchase/suppliers
    = Purchase reports > bar-chart
    Purchase register > r:purchase_orders
    Supplier-wise purchases > r:supplier_purchase
    Product-wise purchases > r:product_purchase
    Price variation > r:price_variance
    Pending purchase orders > r:pending_po
    Delayed deliveries > r:delivery_delays
    Goods receipts > r:grn_register
    Rejected goods > r:grn_short
    Invoice mismatches > r:invoice_matching
    Purchase returns > purchase/returns
    Supplier claims > m:supplier_claim
    Recent activity > p:Recent activity
    Purchases by brand > r:brand_purchase
    Purchases by segment > r:segment_purchase
    Purchases by department > r:department_purchase
    Purchase return register > r:purchase_returns
    Supplier claim register > r:supplier_claims
    = Support tickets > life-buoy
    Raise a support ticket > m:ticket?new=1
    My support tickets > m:ticket`),

  desk('/supplier', 'supplier', 'Supplier portal', `
    = Supplier home > dashboard
    New purchase orders > orders?status=sent
    Orders to confirm > orders?status=sent,clarification
    Accepted orders > orders?status=confirmed
    Next deliveries > p:Next deliveries
    Goods received > receipts
    Invoices waiting > invoices?status=submitted,matched,mismatch
    Orders by month > p:Orders by month
    Notifications > notifications
    = Supplier profile > building
    Company details > p:Company details@profile
    Bank details > p:Bank details@profile
    Documents > p:Documents@profile
    Earlier requests > p:Earlier requests@profile
    Your products and rates > products
    = Purchase orders > shopping-cart
    All orders > orders
    Changes asked > orders?status=clarification
    Declined > orders?status=declined
    Order history > orders?status=fully_received,closed,cancelled
    Requests to quote > rfqs
    = Deliveries > truck
    Orders to deliver > orders?status=confirmed,partially_received
    Late deliveries > orders?late=1
    Partly delivered > orders?status=partially_received
    = Invoices > receipt-text
    Orders ready to invoice > orders?status=partially_received,fully_received
    All invoices > invoices
    Being checked > invoices?status=submitted,matched
    With a mismatch > invoices?status=mismatch
    Verified > invoices?status=verified,posted,part_paid,paid
    Rejected > invoices?status=rejected
    = GRN status > package-check
    All receipts > receipts
    Being inspected > receipts?status=draft,inspected
    Accepted > receipts?status=approved,posted
    Goods returned to you > returns
    = Payments > banknote
    Payments and advice > payments
    To be paid > invoices?status=verified,posted,part_paid
    Paid invoices > invoices?status=paid
    = Messages > message-circle
    Messages on your orders > orders
    Messages on requests to quote > rfqs
    Notifications > notifications
    = Your performance > trophy
    On time, quality and response > p:How you are doing`),

  desk('/app/inventory', 'inventory', 'Inventory and warehouse', `
    = Inventory overview > dashboard
    Total products > inventory/products
    Total stock value > r:stock_valuation
    Available stock > inventory/stock
    Reserved stock > inventory/stock?reserved=1
    Incoming stock > inventory/stock?coming=1
    Low-stock products > inventory/health?kind=low
    Negative stock > inventory/health?kind=negative
    Non-moving stock > inventory/health?kind=still
    Pending GRNs > inventory/receipts?status=draft,inspected,approved
    Pending transfers > inventory/transfers?open=1
    Pending dispatches > inventory/dispatch
    Adjustments to approve > inventory/adjustments?status=pending_approval
    = Product and stock master > package
    All products > inventory/products
    Brands > m:brand
    Product tree and variants > m:tree
    Units and conversions > m:unit_rule
    Batches > inventory/batches
    Serial numbers > inventory/serials
    Barcode labels > m:label
    Products with missing details > r:data_gaps
    Products switched off > inventory/products?active=false
    = Stock by location > warehouse
    Company, warehouse, bin and unit > p:Stock by location
    Stock on hand > inventory/stock
    Reservations > inventory/reservations?status=active
    Warehouses and bins > inventory/warehouses
    Stock in other units > r:stock_units
    Stock position > r:stock_position
    Batch stock > r:batch_stock
    Stock without a bin > r:putaway_pending
    = Goods receipt and put-away > package-check
    Receive goods and put away > inventory/receive
    Expected goods > inventory/expected
    Late goods > inventory/expected?late=1
    Units to put away > p:Receipts and put-away
    All receipts > inventory/receipts
    Posted to stock > inventory/receipts?status=posted
    Receipts not posted yet > r:grn_pending
    = Stock transfer > arrow-left-right
    Transfers and new transfer > inventory/transfers
    Waiting for approval > inventory/transfers?status=pending_approval
    Goods in transit > inventory/transfers?status=in_transit
    Received > inventory/transfers?status=completed
    = Picking and packing > list-checks
    Orders to pick > p:Orders to pick@inventory/pick
    Being picked and packed > p:Being picked and packed@inventory/pick
    Pick history > inventory/picking
    Packed orders > inventory/packing?status=packed
    Orders to pick, list > r:pick_pending
    = Dispatch management > send
    Ready, held and blocked > inventory/dispatch
    Dispatched orders > inventory/dispatches
    On the way > inventory/dispatches?status=dispatched
    Delivered > inventory/dispatches?status=delivered
    Vehicles > m:vehicle
    Delivery trips > m:trip
    Customer returns > inventory/returns
    Packed, not dispatched > r:dispatch_pending
    Trip register > r:trip_register
    = Stock adjustment > scale
    Adjustments and new adjustment > inventory/adjustments
    Waiting for approval > inventory/adjustments?status=pending_approval
    Posted > inventory/adjustments?status=posted
    Damaged stock > inventory/stock?damaged=1
    = Physical stock count > clipboard-check
    Counts and new count > inventory/counts
    Being counted > inventory/counts?status=counting
    Differences to review > inventory/counts?status=review
    Waiting for approval > inventory/counts?status=approval
    Count history > inventory/counts?status=closed
    Count differences > r:count_variance
    = Stock health and replenishment > gauge
    Below the minimum > inventory/health?kind=low
    Out of stock > inventory/health?kind=out
    Reorder suggestions and requisitions > inventory/reorder
    Slow-moving > inventory/health?kind=slow
    Never moved > inventory/health?kind=still
    Ageing stock > inventory/health?kind=old
    Above the maximum > inventory/health?kind=excess
    Moving fastest > inventory/health?kind=fast
    Backorders > inventory/backorders
    No-stock tickets > m:stock_ticket
    How long the stock lasts > r:stock_cover
    Reorder list > r:reorder_list
    Backorder list > r:backorder_list
    Slow stock list > r:slow_stock
    Never moved, list > r:still_stock
    = Stock ledger and reports > scroll
    Stock ledger > inventory/ledger
    Every stock movement > inventory/movements
    Stock movement, opening to closing > r:stock_movement
    Goods received > r:inward
    Goods sent > r:outward
    Closing stock by warehouse > r:stock_warehouse
    Stock valuation > r:stock_valuation
    Stock ageing > r:stock_ageing
    Reconciliation > r:reconciliation
    Warehouse tasks > inventory/tasks
    Stock by segment > r:stock_segment
    Closing stock by brand > r:stock_brand
    Stock value by day > r:valuation_history
    = Support tickets > life-buoy
    Raise a support ticket > m:ticket?new=1
    My support tickets > m:ticket`),

  desk('/app/owner', 'owner', 'Company', `
    = Company overview > gauge
    Sales and purchases by month > p:Sales and purchases by month
    How work moves through the company > p:Orders on the line
    What customers owe, by age > p:Customers owe, by age in days
    Owed to suppliers > r:payable_ageing
    Stock value by warehouse > p:Stock value by warehouse
    Purchases by department > p:Purchases by department
    Latest activity > p:Latest activity
    Set up your company > p:Set up your company
    = Daily report > calendar
    Thirty figures for one day > owner/day
    = Stock and purchases > boxes
    Stock by segment > r:stock_segment
    Opening and closing stock > r:stock_movement
    Stock valuation > r:stock_valuation
    Purchases by segment > r:segment_purchase
    Daily purchases > r:daily_purchase
    Monthly purchases > r:monthly_purchase
    Pending purchase orders > r:pending_po
    = Sales and margin > trending-up
    Daily sales > r:daily_sales
    Monthly sales > r:monthly_sales
    Yearly sales > r:yearly_sales
    Sales by segment > r:segment_sales
    Sales by employee > r:salesperson_sales
    Orders still open > r:sales_orders
    Margin by customer > r:customer_profit
    = Debtors and creditors > scale
    Customer ageing > r:receivable_ageing
    Supplier ageing > r:payable_ageing
    Collections expected > r:collection_calendar
    Payments to make > r:payment_calendar
    = Cash, bank and expenses > landmark
    Cash book > r:cash_book
    Bank and books > r:bank_vs_books
    Expenses by account > r:expense_summary
    Cash expected > r:cash_ahead
    = Employees > users
    Attendance summary > r:attendance_month
    Targets and what was reached > r:target_result
    = Final accounts > book
    Trading account > r:trading_account
    Profit and loss > r:profit_loss
    Balance sheet > r:balance_sheet
    Cash flow > r:cash_flow
    = Alerts > bell
    Alert centre > m:alert
    Notifications > notifications
    Every change made > admin/audit
    = Approvals > stamp
    Waiting for you > approvals
    Sent by you > approvals?view=sent
    Decided by you > approvals?view=decided
    = Assistant and daily delivery > bot
    Assistant > assistant
    Daily report delivery > m:report_plan
    Delivery log > admin/outbox
    = System and marketplaces > monitor
    Outside services > m:integration
    Backups > m:backup
    Marketplace orders > m:market_order
    Marketplace settlements > m:market_settlement
    = Department dashboards > layers
    Sales manager > go:sales
    Field sales > go:sales/me
    Marketing > go:marketing
    Purchase > go:purchase
    Inventory and warehouse > go:inventory
    Accounts > go:accounts
    Banking > go:bank
    HR and payroll > go:hr
    Performance > go:performance
    Manufacturing > go:make
    Service > go:service
    Auditor > go:audit
    Administration > go:system
    Every record list > modules
    = Support tickets > life-buoy
    All support tickets > m:ticket
    Open support tickets > m:ticket?status=open`),

  desk('/app/system', 'admin', 'Administration', `
    = Users > users
    All users > admin/users
    Waiting for approval > admin/users?waiting=1
    Switched off > admin/users?active=false
    Supplier users > admin/users?portal=1
    Signed-in devices > system/sessions
    Phones and devices > m:device
    Access reviews > m:access_review
    = Roles and access > shield
    What each role may do > admin/roles
    People by role > p:People by role
    Access keys > m:api_key
    = Teams > users
    Teams and team leaders > admin/teams
    = Rules and company > settings
    Company, rules and approval levels > admin/settings
    Workflows > m:workflow
    Running workflows > m:workflow_run
    Alert and workflow rules > m:automation
    Scheduled reports > m:report_plan
    Procedures and policies > m:policy
    My notification choices > m:notify_choice
    = Lists and stages > list-checks
    Pipeline stages, sources, units and branches > admin/setup
    = System health > monitor
    What is running > p:What is running
    Outside services > m:integration
    Outgoing e-mail > admin/outbox
    Backups > m:backup
    Incidents > m:incident
    Releases > m:release
    Offline changes to sort out > m:conflict
    Work done without internet > m:offline_work
    Tasks > m:task
    = Audit trail > scroll
    Every change > admin/audit
    = View other dashboards > layers
    Company > go:owner
    Sales manager > go:sales
    Field sales > go:sales/me
    Marketing > go:marketing
    Purchase > go:purchase
    Inventory and warehouse > go:inventory
    Accounts > go:accounts
    Banking > go:bank
    HR and payroll > go:hr
    Performance > go:performance
    Manufacturing > go:make
    Service > go:service
    Auditor > go:audit
    = Support tickets > life-buoy
    Support tickets > m:ticket`),

  desk('/app/accounts', 'accounts', 'Accounts', `
    = Accounts overview > dashboard
    What customers owe, by age > p:Customers owe, by age in days
    Overdue from customers > accounts/receivables?overdue=1
    Money received and paid > p:Money received and paid
    Packed, not invoiced > accounts/to-invoice
    Owed to suppliers > accounts/payables
    Overdue to suppliers > accounts/payables?overdue=1
    Due within 30 days > r:payment_calendar
    Supplier invoices to post > accounts/payables?status=verified
    = Sales invoices > receipt-text
    To invoice > accounts/to-invoice
    New invoice > go:accounts/invoices/new
    Invoice drafts > m:invoice_draft
    All sales invoices > accounts/invoices
    Unpaid > accounts/invoices?unpaid=1
    Invoice conversations > accounts/conversations
    E-invoices > m:einvoice
    E-way bills > m:eway
    Credit and debit notes > m:note
    Bill disputes > m:dispute
    E-invoice register > r:einvoice_register
    E-way bill register > r:eway_register
    = Receipts and receivables > wallet
    Record a receipt > go:accounts/receive
    Receipts > accounts/receipts
    Receivables > accounts/receivables
    Customer advances > m:advance
    Payments sent by dealers > m:dealer_payment
    Online payments by dealers > m:online_payment
    Money collected in the field > m:field_receipt
    Interest on late payments > m:interest
    Credit terms requests > m:credit_change
    Customer ledger > r:party_ledger
    Interest register > r:interest_register
    Credit release requests > m:credit_release
    = Supplier bills and payments > banknote
    Supplier invoices > accounts/payables
    To verify and post > accounts/payables?status=submitted,matched,verified
    With a mismatch > accounts/payables?status=mismatch
    Payments > accounts/payments
    Payment calendar > m:commitment
    Supplier ageing > r:payable_ageing
    Supplier ledger > r:supplier_ledger
    = Vouchers and expenses > book
    Vouchers > m:voucher
    Expenses > m:expense
    Journal > accounts/journals
    Chart of accounts > m:account
    Cost centres > m:cost_centre
    Bank lines to match > m:bank_txn?status=unmatched,suggested
    Bank reconciliation > m:bank_recon
    Inter-company sales > m:interco
    Inter-company purchases > m:interco_in
    Expense register > r:expense_register
    Expenses by account > r:expense_summary
    Inter-company register > r:interco_register
    = GST and TDS > landmark
    GST on sales > r:gst_summary
    GST sales register > r:gst_sales
    GST purchase register > r:gst_purchases
    GST returns > m:gst_return
    Input credit check > m:itc
    GST exceptions > r:gst_gaps
    TDS deducted > m:tds
    TDS challans > m:tds_challan
    TDS payable by section > r:tds_section
    Compliance calendar > m:compliance
    HSN summary > r:hsn_summary
    GST returns prepared > r:gst_return_register
    Input credit register > r:itc_register
    TDS register > r:tds_register
    TDS by supplier > r:tds_party
    TDS challan register > r:tds_challans
    TDS against the books > r:tds_books
    = Assets and budgets > building
    Assets > m:asset
    Asset maintenance > m:asset_care
    Depreciation > m:depreciation
    Budgets > m:budget
    Budget and actual > r:budget_actual
    Asset register > r:asset_register
    = Approvals and messages > stamp
    Waiting for your approval > approvals
    Attendance to approve > m:attendance?status=pending
    Payrolls > m:payroll
    Incentives > performance/incentives
    Messages to customers > m:message
    = Final accounts > scale
    Trial balance and checks > accounts/books
    Trading account > r:trading_account
    Profit and loss > r:profit_loss
    Balance sheet > r:balance_sheet
    Cash flow > r:cash_flow
    Financial years and periods > m:period
    Trial balance > r:trial_balance
    Trial balance with opening and closing > r:trial_balance_full
    Profit and loss, compared with last year > r:profit_compare
    = Reports > bar-chart
    Day book > r:day_book
    Cash book > r:cash_book
    Bank book > r:bank_book
    Account ledger > r:ledger
    Voucher register > r:voucher_register
    = Support tickets > life-buoy
    Raise a support ticket > m:ticket?new=1
    My support tickets > m:ticket`),

  desk('/app/bank', 'bank', 'Banking', `
    = Banking overview > dashboard
    Bank and books, account by account > p:Each account: the bank and the books
    Held and expected > p:What is held and what is expected
    Customer invoices due > bank/receivables
    Supplier invoices due > bank/payables
    = Bank accounts > landmark
    All bank accounts > m:bank_account
    Bank book > r:bank_book
    Cash book > r:cash_book
    = Statement matching > git-compare
    Lines to match > m:bank_txn?status=unmatched,suggested
    Matched lines > m:bank_txn?status=matched
    Imported statements > m:bank_import
    Reconciliations > m:bank_recon
    Entries not at the bank yet > r:recon_open
    Statement register > r:bank_statement
    Lines matched, register > r:bank_matched
    Age of open lines > r:bank_ageing
    Import register > r:bank_imports
    Reconciliation register > r:recon_register
    = Cheques and settlements > receipt-text
    Cheques in hand > m:cheque?status=in_hand
    Cheques to deposit or clear > p:Cheques to deposit or clear
    Cheques returned > m:cheque?status=bounced
    All cheques > m:cheque
    Card and UPI settlements > m:settlement
    Settlements that differ > r:settlement_gaps
    Cheque register > r:cheques
    Returned cheque register > r:cheques_returned
    Settlement register > r:settlements
    = Loans and deposits > coins
    All loans and deposits > m:loan
    Loans report > r:loans_deposits
    = Cash ahead > trending-up
    Week by week > p:Expected week by week
    Payment calendar > p:Payment calendar
    Cash expected > r:cash_ahead
    = Reports > bar-chart
    Bank and books > r:bank_vs_books
    Lines not matched > r:bank_unmatched
    Bank and gateway charges > r:bank_costs
    = Support tickets > life-buoy
    Raise a support ticket > m:ticket?new=1
    My support tickets > m:ticket`),

  desk('/app/hr', 'hr', 'HR and payroll', `
    = HR overview > dashboard
    At work today > p:Marked today
    On leave today > m:leave?status=approved
    Not marked today > hr/week
    Late or incomplete, last 7 days > p:Late, incomplete or unsure
    Employees by department > p:Employees by department
    New joiners > p:New joiners
    Waiting in payroll > p:Waiting in payroll
    Mark my own attendance > mine
    = Employees > users
    All employees > m:employee
    People who left > m:employee?status=exited
    Employee documents > m:staff_doc
    Documents that end soon > p:Documents that end soon
    Joining and leaving tasks > m:onboarding
    Assets with people who left > p:With people who left
    Assets with employees > r:staff_assets
    Assets given out and taken back > r:asset_moves
    Asset maintenance > r:asset_maintenance
    Asset worth > r:asset_worth
    = Attendance and shifts > calendar-check
    Attendance > m:attendance
    To approve > m:attendance?status=pending
    Week plan > hr/week
    Shifts and rosters > m:shift
    Shift plan > m:roster
    Attendance summary > r:attendance_month
    Corrections > r:corrections
    Late arrivals > r:late_arrival
    Days without an out time > r:missing_punch
    Shift plan register > r:shift_plan
    Shifts by month > r:shift_summary
    = Leave and holidays > palmtree
    To decide > m:leave?status=pending_approval
    All leave > m:leave
    Leave coming up > p:Leave coming up
    Leave rules > m:leave_rule
    Holidays > m:holiday
    = Hiring > briefcase
    Job openings > m:opening
    Candidates > m:candidate
    Interviews > m:interview
    Offer letters > m:offer
    Hiring pipeline > r:hiring_pipeline
    Joining and leaving register > r:joining_tasks
    = Payroll > indian-rupee
    Payrolls > m:payroll
    Additions and deductions > m:pay_item
    Employee advances > m:staff_loan
    Payslips > m:payslip
    Net pay by month > p:Net pay by month
    Statutory deductions > r:statutory_pay
    = Training and reviews > trophy
    Performance reviews > m:review
    Training > m:training
    = Reports > bar-chart
    Employee list > r:employee_list
    Attendance register > r:attendance_register
    Leave register > r:leave_register
    Payroll register > r:payroll_register
    Employees by department, list > r:headcount
    = Support tickets > life-buoy
    Raise a support ticket > m:ticket?new=1
    My support tickets > m:ticket`),

  desk('/app/performance', 'performance', 'Performance', `
    = Performance overview > dashboard
    Ranking by sales > p:Ranking by sales
    Team against team > p:Team against team
    From lead to invoice > p:From lead to invoice
    Targets at risk > p:Targets at risk
    = Scorecards > trophy
    Sales by product > p:Sales by product
    Sales by brand > p:Sales by brand
    Sales by segment > p:Sales by segment
    Sales by customer > p:Sales by customer
    Collection > p:Collection
    Payment promises > p:Payment promises
    Margin and discount > p:Margin and discount
    Late follow-ups > r:followups
    Employee and product > r:person_product
    Employee and brand > r:person_brand
    Employee and segment > r:person_segment
    Employee and customer > r:person_customer
    Margin and discount by employee > r:margin_result
    Promises by employee > r:promise_result
    = Targets > target
    All targets > performance/targets
    Targets and what was reached > r:target_result
    = Incentives > star
    All incentives > performance/incentives
    To approve > performance/incentives?status=pending_approval
    Incentives by step > p:Incentives by step
    Sales claimed by somebody else > m:attribution
    Incentives to recover > m:clawback
    Incentive rules > r:incentive_rules
    Incentive register > r:incentive_register
    Sales claimed register > r:sales_claimed
    Incentives to recover, register > r:incentive_recover
    = Reviews and training > calendar-check
    Performance reviews > m:review
    Training > m:training
    = Reports > bar-chart
    Sales by employee, invoice by invoice > r:person_contribution
    From lead to order > r:conversion_result
    Collection by employee > r:collection_result
    Sales by team > r:team_result
    = Support tickets > life-buoy
    Raise a support ticket > m:ticket?new=1
    My support tickets > m:ticket`),

  desk('/app/make', 'make', 'Manufacturing', `
    = Manufacturing overview > dashboard
    Running orders > m:work_order?status=released,in_progress
    Behind schedule > m:work_order?status=planned,released,in_progress&overdue=1
    Orders by status > p:Work orders by status
    Units finished by month > p:Units finished by month
    Work in progress > r:wip_register
    = Bills of material > layers
    All bills of material > m:bom
    Work centres > m:work_centre
    Bill of material list > r:bom_list
    Work centre time > r:centre_load
    = Planning > calendar-range
    Production plan > m:plan
    Material for open orders > p:Material for all open orders
    Material short > r:material_short
    Plan register > r:plan_register
    = Work orders > factory
    All work orders > m:work_order
    Waiting for release > m:work_order?status=planned
    Finished > m:work_order?status=completed
    Machine downtime > m:downtime
    Stages worked > r:stage_register
    Downtime register > r:downtime_register
    = Quality > microscope
    All checks > m:quality
    Checks open > m:quality?status=open
    Rework and scrap > r:rework_scrap
    Quality register > r:quality_register
    = Cost > indian-rupee
    Cost of running orders > p:Cost of running orders
    Cost of work orders > r:work_cost
    Material used by order > r:material_use
    Material taken and given back > r:material_moves
    = Reports > bar-chart
    Production register > r:production_register
    Planned and finished > r:plan_actual
    Finished goods received > r:finished_goods
    = Support tickets > life-buoy
    Raise a support ticket > m:ticket?new=1
    My support tickets > m:ticket`),

  desk('/app/service', 'service', 'Service', `
    = Service overview > dashboard
    Requests to handle > p:Requests to handle
    Jobs by status > p:Jobs by status
    Technicians > p:Technicians
    Service income by month > p:Service income by month
    = Service requests > life-buoy
    All requests > m:service_request
    Open > m:service_request?status=open,assigned
    Past the promised day > m:service_request?status=open,assigned&overdue=1
    Request register > r:request_register
    = Job cards > wrench
    All job cards > m:job_card
    Waiting for diagnosis > m:job_card?status=open
    Waiting for the customer > m:job_card?status=estimated
    Waiting for parts > r:parts_short
    In repair > m:job_card?status=approved,in_progress
    Tested, to hand over > m:job_card?status=tested
    Finished, not billed > m:job_card?status=done
    Estimates with the customer > p:Estimates with the customer
    Estimate register > r:estimate_register
    Open jobs > r:jobs_open
    Job register > r:job_register
    Parts used > r:parts_used
    Labour > r:labour_register
    = Warranty and claims > shield
    Warranties > m:warranty
    Warranty terms > m:warranty_rule
    Claims > m:claim
    Warranties ending > r:warranty_expiry
    Claim register > r:claim_register
    Warranty register > r:warranty_register
    = Maintenance contracts > calendar-check
    Contracts > m:amc
    Visits > m:amc_visit
    Contracts to renew > r:amc_due
    Contract register > r:amc_register
    Visit register > r:amc_visits
    = Reports > bar-chart
    Service history by customer > r:service_history
    Service bills > r:service_bills
    How long jobs took > r:job_time
    Service income > r:service_income
    Work by technician > r:technician_work
    Products that came back > r:repeat_jobs
    = Support tickets > life-buoy
    Raise a support ticket > m:ticket?new=1
    My support tickets > m:ticket`),

  desk('/app/audit', 'audit', 'Auditor', `
    = Audit overview > dashboard
    Your access > p:Your access
    Financial statements > p:Financial statements
    Registers against the books > p:Registers against the books
    GST > p:GST
    TDS > p:TDS
    = Read-only books > book
    Trial balance and checks > audit/books
    Journal > audit/journals
    Sales invoices > audit/invoices
    Supplier invoices > audit/payables
    Sales orders > audit/orders
    Customers > audit/customers
    Stock on hand > audit/stock
    Vouchers > m:voucher
    Expenses > m:expense
    Financial years and periods > m:period
    = Unusual entries > triangle-alert
    Entries to look at > p:Unusual entries
    Not posted yet > r:voucher_register
    = Audit remarks > message-circle
    All remarks > m:finding
    Open > m:finding?status=open
    Answered, to check > m:finding?status=answered
    Remark register > r:finding_register
    = Audit pack > archive
    Audit packs > m:audit_pack
    Records to keep > m:legal_hold
    Audit access > m:audit_grant
    = Audit trail > scroll
    Every change > admin/audit
    Changes by kind > p:Changes by kind
    Changes by person > p:Changes by person
    What auditors opened > r:access_register
    Trail register > r:trail_register
    = Reports > bar-chart
    Approvals > r:approval_register
    Day book > r:day_book
    GST sales register > r:gst_sales
    GST purchase register > r:gst_purchases
    TDS register > r:tds_register
    Trial balance > r:trial_balance_full
    Trading account > r:trading_account
    Profit and loss > r:profit_loss
    Balance sheet > r:balance_sheet`),

  desk('/dealer', 'dealer', 'Dealer portal', `
    = Dealer home > dashboard
    My account > p:My account
    Latest orders > p:Orders
    Stock position > p:Stock position
    Notifications > notifications
    = Ledger and ageing > scroll
    My ledger > ledger
    = Orders > shopping-cart
    New order > orders?tab=new
    Order history > orders?tab=history
    = Payments > banknote
    Pay or send a payment > p:Direct payment
    Payments sent > payments
    = Targets and purchases > target
    Targets and schemes > targets
    Product-wise purchases > p:Product-wise purchases
    = Documents > file-text
    Invoices > documents?kind=invoice
    Invoice conversations > conversations
    Credit notes > documents?kind=credit_note
    Price list and statement > documents?kind=price_list
    Price list and catalogue > p:Price list and catalogue
    = My details > building
    Address and contacts > profile
    = Support > life-buoy
    Support tickets > tickets`),
])
