# Build prompt

Paste everything below the line into Claude Code, in an empty folder, and attach your specification PDFs and reference pictures. Change the names, colours and limits to yours first.

---

Build a production-quality ERP, first phase, for **NexziByte**: a landing page, sign-in, and four connected workspaces on one backend and one database. Build it, run it, and test it in a browser. Do not stop at a plan or a mock-up.

## 1. Technology

- **Frontend:** React 19 with TypeScript, Vite, React Router, TanStack Query, Tailwind CSS, Motion for animation, Lucide icons, dnd-kit for drag and drop, Leaflet for maps.
- **Backend:** Python with FastAPI, SQLAlchemy, Alembic migrations, Argon2 password hashing, openpyxl, ReportLab.
- **Database:** PostgreSQL. Tests run on a separate database.
- Ask before replacing any of these.

## 2. Rules that must never be broken

1. No sample records, invented figures, hard-coded KPI values, placeholder charts or dead buttons. The system starts empty, and a setup command creates the first company and owner.
2. One product list, one supplier list, one customer list. No copies per module.
3. Stock changes only through a posted entry in a stock ledger that cannot be edited. Purchase and suppliers never change stock.
4. Two orders can never reserve the same unit, even when confirmed at the same moment. Posting a receipt twice counts once.
5. Salespeople cannot change balances. Only Accounts records money.
6. Nobody approves their own request, except the owner.
7. Suppliers use a separate portal and see only their own records. They never see a competitor's name or price.
8. Permissions are checked by the server on every call. Hiding a button is not security.
9. Approval limits, tolerances, credit days, discounts and incentive rules are settings, not code.
10. Every change records who, when, and the old and new value.

## 3. Workspaces

**Public pages.** A landing page that explains the product by showing how one order travels through the departments. Staff sign-in with a choice of ten colour themes. A separate supplier sign-in. Forgotten password, first sign-in password change, lock after repeated failures.

**Sales and field sales.** Leads with source, priority, first-contact deadline, import and assignment; follow-ups with escalation; customers with contacts, addresses, history and outstanding; a pipeline board with drag and drop; quotations with discount approval; orders with stock check; price lists; targets and incentives; collections. For field staff: a day plan, a map with pins, check-in and check-out with location and distance from the customer.

**Inventory and warehouse.** Products, units, batches, serial numbers and expiry; warehouses, zones and bins; on hand, reserved, free and in transit; receiving against an order with inspection, accepted, damaged and rejected quantities; put-away, picking, packing, dispatch and delivery proof; customer returns; transfers; adjustments; blind counts with recount; reorder planning; a warehouse floor screen for barcode scanners and tablets.

**Purchase.** Requisitions from people, shortages and reorder levels; requests to several suppliers; side-by-side comparison of landed cost, delivery, credit and past performance; approval; orders and amendments; late deliveries; three-way match of order, receipt and invoice; returns; supplier rating.

**Supplier portal.** Requests, quotations, decline, order confirmation or question, shipment details, invoices, payments, returns, messages, document uploads with expiry dates, and profile changes that wait for approval.

**Accounts hand-off.** Sales invoices, receipts with allocation, receivables by age, payables, payments, journals, trial balance, and checks that stock and accounts agree.

**Owner.** One page across all departments, and a setup checklist until the company's basic records exist.

## 4. Two stories that must work from start to finish

1. **Shortage:** an order needs more than is free → requisition for exactly the shortage → request to suppliers → quotations in the portal → comparison → approval → purchase order → supplier confirms and ships → receipt and inspection → stock posted and reserved for the waiting order → supplier invoice matched → payables → payment.
2. **Sale:** lead → customer → quotation → approval → order → reservation → pick → pack → tax invoice → dispatch → delivery → receipt.

Click through both as different people before calling the work finished.

## 5. Every module needs

Overview, list, detail page and forms; search, filters, sorting and paging; status steps; approvals; files; messages or notes; notifications; history; reports as PDF, Excel, CSV and print. Every KPI opens the exact records behind it, and the count matches. Changes by one person appear for others without reloading.

## 6. Design

Study the reference pictures for density and structure. Do not copy them.

- **Idea:** each department is a line on a transit map with its own colour. Work travels along the lines. Use this in the menu, the order progress, the landing page and the sign-in page.
- **Colours:** sales violet `#6d28d9`, inventory green `#00907f`, purchase orange `#d9480f`, supplier blue `#1d6fe0`, accounts ochre `#b7791f`, owner crimson `#c2255c`. Deep versions for menus. Neutral page background. Status colours stay separate from department colours.
- **Type:** Red Hat Display for headings, Hanken Grotesk for text. Figures aligned in tables. Rupees grouped as ₹12,34,567.
- **Dashboards:** one dominant figure, then a compact KPI grid, then charts and lists to act on. Vary the layout by department. Avoid rows of identical cards.
- **Charts:** drawn from live data, with hover values and a table view. Colours distinguishable with colour blindness.
- **Light and dark**, both designed. Phones get a bottom bar, cards instead of wide tables, and large touch targets.
- **Words:** plain and short. Name buttons by what they do. Empty pages say what to do next. Errors say how to fix the problem.

## 7. Motion

- **Page changes:** the new page slides in along the menu's direction in 200 to 300 ms. The active menu marker glides to its new place.
- **Buttons:** a sheen on hover, a small press, a spinner while working. No change in width.
- **Dashboards:** figures count up once, lines draw, bars grow. The chart's end point appears after the line arrives.
- **Status:** progress lines fill stop by stop. Approving stamps the document.
- **Board:** cards lift, tilt slightly and settle.
- **Side panels, menus and messages:** spring in, leave faster than they came.
- **Sign-in:** choosing a theme sweeps the new colour across the page.
- Respect reduced motion. Never delay work for an animation. Never animate a figure again on a background refresh.

## 8. Documents

Architecture, database, API list, module flow, wireframes, integration points, test scenarios, and a tracker that says honestly what is not built. Generate the database and API lists from the code.

## 9. Order of work

1. Read all attached material. List conflicts and choose sensible defaults.
2. Tables, migrations, permissions, stock and accounts posting, with tests.
3. API for each module, with tests of the ten rules.
4. Design tokens, shell and shared parts. Look at them in the browser before going on.
5. Screens: sales, inventory, purchase, portal, accounts, owner, administration.
6. Both stories in the browser, as different people.
7. Every page empty and filled, on phone, tablet and desktop, light and dark.
8. Documents and handover.

## 10. Finished means

- All tests pass and the production build is served by the backend.
- Both stories work by clicking, and stock and accounts agree afterwards.
- Every menu entry, KPI and report opens without an error, for every role, including on an empty company.
- Nothing is wider than the screen on a 390-pixel phone.
- No sample data, password or key is in the project.
- You tell me plainly what is not done.
