# The 31 modules and the workflows

Checked against the Master SRS and the Developer Build Specification, module by module. **Built** means the screens, rules, records and reports of the module's main functions work. **Partly** means the work can be done here, but the listed part is done by hand, by file, or not at all. This is a check of main functions, not a sign-off of every line of the specification.

AI is frontend only, as agreed: the screens exist and nothing is connected behind them.

| No. | Module | State | What is left |
|---|---|---|---|
| M01 | Owner Command Centre | Built | AI insight is frontend only |
| M02 | Multi-company and inter-company | Built | |
| M03 | Products, SKUs, product tree | Built | |
| M04 | Price lists, rates, discounts | Built | |
| M05 | CRM and leads | Built | |
| M06 | Sales, quotations, orders, dispatch | Built | |
| M07 | Credit control, collections, payables | Built | |
| M08 | Purchase | Built | |
| M09 | Suppliers and supplier portal | Built | |
| M10 | Inventory | Built | |
| M11 | General accounting | Built | |
| M12 | Banking and payment gateway | Partly | Live bank feed and online payment. Statements are imported |
| M13 | GST, e-invoice, e-way bill | Partly | Link to the government portals. Numbers are typed in |
| M14 | TDS, income tax, auditor | Built | Returns are filed by a person |
| M15 | HR and payroll | Built | The field code goes by e-mail or is shown in the app. By SMS it needs an SMS provider |
| M16 | Performance, targets, incentives | Built | |
| M17 | Field sales on a phone | Built | Without internet: visits, follow-ups and leads. New orders need internet |
| M18 | Dealer portal | Built | |
| M19 | Social media and marketing | Partly | Direct link to Facebook, Instagram and YouTube |
| M20 | WhatsApp | Partly | Sending by itself. Messages are prepared, a person sends them |
| M21 | AI voice ordering | Frontend only | As agreed. Orders can be typed in |
| M22 | AI calling | Frontend only | As agreed. Calls can be logged by hand |
| M23 | Manufacturing | Built | |
| M24 | Workshop and service | Built | |
| M25 | Warranty and maintenance contracts | Built | |
| M26 | Assets | Built | |
| M27 | Marketplaces | Partly | Direct link to Amazon and Flipkart. Order files are imported |
| M28 | Audit trail, security, approvals | Partly | Second step at sign-in (MFA). Left out for now, as asked |
| M29 | Local server, cloud, offline | Partly | A server in the office that keeps working by itself. Field work without internet is built |
| M30 | Backend, API, workflow rules | Built | |
| M31 | Reports, documents, export | Built | |

## Workflows

`backend/tests/test_demo.py` is named **DEMO**. It runs these from the first step to the last:

| Workflow | Result |
|---|---|
| Lead to cash; procure to pay | Passes |
| W-1, W-9 Shortage to purchase, backorders | Passes |
| W-2 Attendance and approval | Passes, with a one-time code for field staff |
| W-3 Tax invoice and e-way bill before dispatch | Passes, number typed in |
| W-4 Cash discount and credit block | Passes |
| W-5, W-6, W-10 WhatsApp notes, statements, invoices, receipts | Passes, a person sends |
| W-7 Incentives into payroll; hire to pay | Passes |
| W-8 Marketplace to cash | Passes, orders imported or typed |
| Stock to replenishment | Passes |
| Dealer to order | Passes |
| Call to collection | Passes, calls logged by hand |
| Plan to produce | Passes |
| Service to renewal; warranty claim | Passes |
| Inter-company | Passes |
| Record to report | Passes |
| Offline to sync | Passes, for field work on a phone |
| A workflow the company drew itself | Passes |
