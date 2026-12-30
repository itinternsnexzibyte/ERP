# Six connected workspaces: gap analysis and result

One backend, one database and one set of masters serve Sales, Field Sales, Marketing, Purchase, the Supplier portal and Inventory. Each keeps its own dashboard and menu.

## What was there and was kept

Leads and their stages, customers with several people and addresses, quotations, orders, picking, packing, invoices, e-way bill numbers, dispatch and delivery proof, the credit block, field visits and attendance, offline work, campaigns and connectors, requisitions, RFQs, purchase orders with revisions, goods receipts, three-way matching, supplier bank changes, stock ledger, transfers, counts, adjustments, reorder rules, approvals, notifications, the audit trail and the reports.

## What was missing and is now built

| Workspace | Added |
|---|---|
| Sales | Overview figures with links to the records behind them: today, month, financial year, targets, quotations, orders, dispatch, collections, approvals, 12 months, companies. Duplicate check on GSTIN. PAN. Merging two records of one customer. Credit terms and credit release by approval. Sales return and credit note by approval. Lost sales, yearly sales and calendar reports. IRN and signed QR code on the invoice when the GST portal has given them. Prices agreed with one customer. Territory. Customer documents. Reserved stock and stock in each warehouse while quoting. The 30-day credit rule also holds back dispatch until money or an approved release arrives. Setting the delivery day and a delivery schedule. Sales register, dispatch register, receipt allocation and sales by territory. |
| Field Sales | Collection entry with proof. It becomes a receipt only when Accounts approves it. Missed visits are flagged and need a reason. Day counters. Week plan. Products with picture, description, category, brand and the price for a chosen customer. Sales by customer and money collected. Asking the manager for help with a lead. |
| Marketing | Lead rules can look at product, segment and source as well as words and city. New role Marketing Executive. |
| Purchase | Cancelling an order the supplier has seen needs approval. Payment advice as PDF. Payment calendar. PAN and what the supplier sells. Duplicate check on phone and e-mail. |
| Supplier portal | Three roles: Admin, Sales, Accounts. Confirm with quantities, refuse with a reason, ask for a change. Goods received with an acknowledgement to download. Payment advice. Expiring documents. The score can be switched off under Rules and company. |
| Inventory | Variants, brand list, usual warehouse. |
| Everyone | Approvals also lists decisions taken on the record itself: supplier bank changes, invoice mismatches, receipts, count variances, attendance corrections, dealer payments. The same payment cannot be recorded twice. |
| Administrator | Sees everything. Changes only users, roles, teams, rules and company, lists and stages, and signed-in devices. The server refuses every other change. Only the owner can give the Owner or Administrator role, or let a role manage users or settings. |

## Integration pending

These need an account with an outside service. Until then the screens say so, and no result is made up.

- GST portal: IRN and e-way bill numbers are typed in by hand.
- WhatsApp Business, Facebook and Instagram leads: need the company's own Meta app.
- Automatic calling, live bank connection and biometric devices: left out on request.
- Push messages on phones: not built. Notifications appear in the application and by e-mail.

## Tests

- `backend/tests/test_customer_to_order.py`: ten tests from a new customer to quotation, order, dispatch and delivery.
- `backend/tests/test_six_workspaces.py`: every new rule, the supplier roles, isolation between suppliers, and the view-only administrator.
- `backend/tests/test_speed.py`: 20,000 products, 3,000 customers, 40,000 invoices, 20 office and 6 field users together. It uses made-up rows in a test database that is wiped.
