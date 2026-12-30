# Developer report: D3 Sales Manager and D4 Employee / Field Sales

Date: 30 December 2026.

## D3 Sales Manager

**1. Architecture inspected.** FastAPI, SQLAlchemy and Alembic on PostgreSQL. Every request is one transaction and runs as a `Ctx` (person, company, role, permissions). D3 is `backend/app/sales_desk.py`; sales rules are in `sales_api.py`, stock in `stock.py`, dues in `ledger.py`, alerts in `jobs.py`.

**2. Features.** Nine widgets, six screens, three alerts, nine modules (M01, M04, M05, M06, M07, M08, M10, M16, M18).

**3. Reused.** Lead, quotation, order, invoice, stock, requisition, purchase order, credit and target records and their lists. No second sales or stock system.

**4. APIs.**

| Address | What it gives | Changed in this round |
|---|---|---|
| `GET /api/dashboards/sales` | All widgets; filters `period`, `source_id`, `segment_id` | Each widget is read on its own. One that fails is named in `failed`; the others still answer |
| `GET /api/sales/backorders` | Order line, requisition, purchase order | `page`, `size`, `total`, `unasked` |
| `GET /api/sales/dealer-orders` | Dealer orders | `page`, `size`, `total`, `waiting` |
| `GET /api/sales/team`, `/sales/prices`, `/sales/prices/{id}` | Targets; price and demand guidance | A wrong `period` is refused |
| `GET /api/invoices` | Invoice list | `past_credit=1`: only bills past the credit days |

**5. Database.** `0005`: targets for a product segment. Nothing new for D3 in this round.

**6. Drill-downs.** Stage to leads; lead to activity; quotation to lines; order to status timeline; backorder to requisition to purchase order; customer to overdue invoices; employee to invoices; dealer order to timeline; SKU to price history.

**7. Alerts.** Follow-up past its time (SLA), credit block on a confirmed order, stock now available. Each is sent once.

**8. Access.** Permission `sales.dashboard`, checked on the server. Every query is limited to the company and to the people the role may see.

**9. Pending with the client.**

- How dealer fulfilment time is counted. No time is shown until the owner chooses it under Rules and company.
- Whether dispatch must also stop when a confirmed order's customer becomes overdue. Today it raises an alert only.

## D4 Employee / Field Sales

**1. Architecture inspected.** As above, plus the phone's own storage in `frontend/src/lib/offline.ts`.

**2. Features.** Six screens (Mobile home, Customer 360, Quick order, PDF share centre, Attendance, My targets), three alerts, ten modules (M04, M05, M06, M07, M10, M11, M15, M16, M17, M29).

**3. Reused.** Quotation, order, price, credit, stock, ledger, visit, follow-up, attendance, target and approval services. An estimate becomes a normal quotation through the normal rules.

**4. New APIs.**

| Address | What it does |
|---|---|
| `POST /api/estimates`, `GET` and `PUT /api/estimates/{id}` | Write and change an estimate |
| `POST /api/m/estimate/{id}/do/quote` | Make the quotation; both stay connected |
| `POST /api/sync/drafts`, `GET /api/sync/drafts` | Send waiting drafts; see what became of each |
| `POST /api/sales/conflicts/{id}` | `choice`: `again`, `today` (today's prices) or `drop` |
| `GET /api/sales/shared` | What this person downloaded or shared |
| `GET /api/sales/me/performance` | Own results for the day, month and financial year |
| `POST /api/auth/device` | A signed-out phone asks whether it must empty itself |

**5. Database.** `0006`: which device a session belongs to. Estimates, shared papers and devices are registers in the existing `records` table.

**6. M17 mobile workflow.** Estimates, visits with location, customer signature printed on the PDF, record of shared papers, one phone per person (off until switched on in Rules and company), remote sign-out and wipe.

**7. M29 offline.** Each draft has its own key and is saved once. An order written offline arrives as a draft. A draft that cannot be applied stays on record exactly as typed, with choices.

**8. Attendance.** Field and office sales staff need photo, one-time code and location for every mark. Nobody can enter or change their own times; they ask for a correction and HR decides.

**9. PDF.** Estimate, quotation, order, invoice, ledger. An estimate whose discount needs approval cannot be sent; it has to become a quotation first.

**10. Alerts.** Follow-up reminders, order approvals, credit-block notifications.

**11. Limits.**

- WhatsApp: on a phone the PDF goes through the phone's share menu; on a computer it is downloaded and attached by hand. Sending by itself needs a WhatsApp Business account.
- The attendance code is shown in the app until outgoing e-mail is set up. By SMS it needs an SMS provider.
- Remote wipe removes what this app keeps on the phone, the next time the phone is online and the app is opened. It does not erase the phone itself.
- Uploaded files (photos, signatures) need lasting storage. On the free Render plan they are lost at every new deploy.

## Tests

| Check | Result |
|---|---|
| All backend tests | 138 passed; then the 11 new D4 tests again after the last change, all passed |
| D3 speed: 3,000 customers, 20,000 leads, 20,000 quotations, 30,000 orders and invoices | Dashboard 0.65 s, lists 0.06 to 0.19 s, on a local computer |
| D3 in the browser | All screens open; two widgets made to fail, the other seven stayed |
| D4 in the browser at phone size | All six screens fit; estimate, signature, quotation, sharing, attendance, offline order and remote wipe worked |
