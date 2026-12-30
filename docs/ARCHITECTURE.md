# Architecture

```mermaid
flowchart LR
  subgraph Browser
    S[Staff screens /app] 
    P[Supplier portal /supplier]
  end
  S & P -->|HTTPS, JSON| A[FastAPI]
  S & P -.->|websocket: something changed| A
  A --> D[(PostgreSQL)]
  A --> F[(File storage)]
  A --> J[Background jobs: reminders, expiry, e-mail]
  J --> D
```

The browser holds no business rules. The server decides which figures, columns, filters and buttons a person gets, and checks permission again on every call.

## Backend files (`backend/app`)

| File | Responsibility |
|---|---|
| `models.py` | All tables |
| `core.py` | Sign-in context, permissions, lists, approvals, numbering, notifications, audit |
| `stock.py` | The only code that changes stock |
| `ledger.py` | The only code that posts to accounts |
| `sales_api.py`, `inventory_api.py`, `purchase_api.py`, `accounts_api.py` | One per department |
| `portal_api.py` | Supplier portal, always limited to the signed-in supplier |
| `docs_api.py` | What a document page shows and which actions are allowed now |
| `sales_desk.py`, `purchase_desk.py`, `stock_desk.py`, `dealer_api.py` | Dashboards 3 to 7, with the module number beside each block |
| `nostock.py` | Tickets for products missing on a quotation |
| `dash_api.py`, `reports_api.py` | The other dashboards and the reports |
| `pdf.py`, `export.py` | PDF, Excel, CSV |
| `jobs.py` | Work done on a timer |

## Frontend files (`frontend/src`)

`pages/` holds screens by department, `ui/` the shared pieces (buttons, tables, forms, charts, maps), `shell/` the menu, search and page transitions, `lib/` the API client and formats. Most lists and documents share one page each, driven by what the server returns.

## How the modules depend on each other

```mermaid
flowchart LR
  L[Lead] --> C[Customer] --> Q[Quotation] --> O[Sales order]
  O -->|free stock| R[Reservation]
  O -->|shortage| PR[Requisition]
  RO[Reorder level] --> PR
  PR --> RFQ --> SQ[Supplier quotations] --> CMP[Comparison] --> PO[Purchase order]
  PO -->|supplier confirms and ships| GRN[Goods receipt]
  GRN -->|posted| ST[Stock ledger] --> R
  R --> PK[Pick] --> PA[Pack] --> INV[Tax invoice] --> DS[Dispatch] --> ST
  INV --> AR[Receivables] --> RC[Receipt]
  GRN --> SI[Supplier invoice, matched to order and receipt] --> AP[Payables] --> PY[Payment]
```

## Rules the server enforces

1. Stock changes only through a posted movement in the stock ledger. The ledger cannot be edited or deleted.
2. Purchase and suppliers never change stock. Only a posted goods receipt does.
3. Two orders cannot reserve the same unit; the balance row is locked while it changes.
4. Salespeople cannot change balances. Receipts are recorded by Accounts.
5. Except for the owner, nobody approves their own request.
6. A supplier sees only its own requests, orders, invoices, returns and payments.
7. Every change is written to the audit trail with the person and time.

## Where modules meet

| From | Event | To | Effect |
|---|---|---|---|
| Sales | Order confirmed | Inventory | Stock reserved |
| Sales | Order short | Purchase | Requisition for the missing quantity |
| Purchase | RFQ or order sent | Portal | Appears to that supplier |
| Portal | Order confirmed, shipment sent | Inventory | Expected goods |
| Inventory | Receipt posted | Sales | Waiting orders get their stock |
| Inventory | Receipt posted | Accounts | Stock value and goods-received entry |
| Inventory | Packed | Accounts | Ready to invoice |
| Accounts | Invoice posted | Inventory | Dispatch allowed |
| Purchase | Supplier invoice verified | Accounts | Ready for payables |
| Accounts | Receipt recorded | Sales | Outstanding and credit block updated |

## Wireframes

Staff screens:

```
┌──┬───────────┬──────────────────────────────────────────┐
│  │ Department│ Search (Ctrl K)          theme  bell  me │
│D │ ───────── ├──────────────────────────────────────────┤
│E │ Overview  │ Title                    period  [action]│
│P │ Lists     │ ┌─────────┐ ┌────┬────┬────┬────┐        │
│T │ by stage  │ │ Main    │ │KPI │KPI │KPI │KPI │  each  │
│S │ of work   │ │ figure  │ ├────┼────┼────┼────┤  opens │
│  │           │ └─────────┘ └────┴────┴────┴────┘  list  │
│  │ Approvals │ ┌──────────────────┐ ┌─────────┐         │
│  │ Reports   │ │ Chart            │ │ To act on│         │
└──┴───────────┴──────────────────────────────────────────┘
```

Document:

```
 Back   Title, number, status                 [actions allowed now]
 ●────●────◉────○────○   progress
 ┌ Lines ────────────────────────┐ ┌ Facts ─────────┐
 │ product   qty   rate   amount │ │ Linked records │
 └───────────────────────────────┘ │ Files          │
   History, messages               └────────────────┘
```

Every dashboard has its own sidebar of sections that open and close. `frontend/src/shell/sections.ts` lists them, one line for each item: its name and the page, record list, report or dashboard panel it opens. `shell/Side.tsx` draws them and leaves out what a person may not open. The owner and the administrator see the sidebar of the dashboard they are in, with a link back to their own.

On phones the menu becomes a bottom bar and table rows become cards.
