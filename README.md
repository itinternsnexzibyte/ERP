<p align="center"><img src="docs/images/hero.svg" width="100%" alt="Bhavya Sales Corporation ERP. Every order. Every rupee. Under control. One order travels from lead to quotation, order, purchase, stock, dispatch and paid."></p>

<p align="center">
  <b>Sales, inventory, purchase and suppliers on the same records.</b><br>
  When one team finishes, the next one already has the work.
</p>

<p align="center">
  <a href="#first-start-windows">Install</a> &nbsp;·&nbsp;
  <a href="#workspaces">Workspaces</a> &nbsp;·&nbsp;
  <a href="docs/ARCHITECTURE.md">Architecture</a> &nbsp;·&nbsp;
  <a href="docs/TRACKER.md">What is built</a>
</p>

## New

<img src="docs/images/new.svg" width="100%" alt="Three new parts. Work without internet: visits are saved on the phone and sent when it is back. One-time code: needed for attendance in the field, it works once. Your own workflows: drag the steps into order, and records wait for the yes.">

- **Field sales without internet.** Check-ins, check-outs, finished follow-ups and new leads are saved on the phone and sent by themselves later, with the time they were done. Pages opened earlier can still be read. The first opening on a phone needs internet. New orders, attendance and photos do too.
- **One-time code for attendance in the field.** It goes to the person's e-mail once outgoing e-mail is set up, and is shown in the app until then. The owner can switch it off under Rules and company.
- **Your own workflows.** Under Administration, Workflows: choose what starts it and drag approvals, tasks, messages and waiting days into order. The record waits until the approval is given.
- **Stock on the quotation.** Each product shows what is in stock and what is out of stock. If something is missing, saving the quotation raises a ticket to Inventory, who can ask Purchase to buy it. The salesperson is told when it arrives. The customer's copy shows none of this.
- **Supplier Portal** has its own ready login and Autofill bar.

## How an order moves

<img src="docs/images/story.svg" width="100%" alt="Six steps. Sales: an order needs more than there is in stock. Purchase: the shortage goes out to suppliers. Supplier: they quote and confirm in their portal. Warehouse: goods are inspected and posted to stock. Dispatch: the waiting order is sent. Accounts: invoice, receipt and payment.">

## Workspaces

<img src="docs/images/dashboards.svg" width="100%" alt="Fifteen dashboards in five rows of three, and the Supplier Portal.">

The Dashboards page (`/dashboards`) shows all fifteen, five rows of three. Each has its own sign-in in the same colour as the dashboard. Three blues (navy, royal blue and light blue) alternate across the page.

Each dashboard stands alone: it shows only its own pages, and an invoice opens inside the dashboard it was opened from. Only the owner can open them all.

| Dashboard | What people do there |
|---|---|
| **Owner Command Centre** | The whole company, a daily report of thirty figures, alerts, every other dashboard |
| **Accounts** | Invoices, receipts, payments, vouchers, expenses, GST, TDS, budgets, assets, final accounts |
| **Sales Manager** | Pipeline board, quotations, orders, backorder tracker, team performance, dealer order desk |
| **Employee and Field Sales** | My day, customers with ledger and ageing, quick order, PDF share centre, attendance, my targets |
| **Dealer Portal** | Home, ledger and ageing, orders, payment submission, targets and purchases, documents |
| **Purchase** | Requisition review, purchase order entry with price guidance, goods receipts, supplier view |
| **Inventory and Warehouse** | Receive goods, pick and pack, dispatch, count, stock ledger, stock by location |
| **HR and Payroll** | Employees, attendance, leave, shifts, hiring, payroll, payslips |
| **Employee Performance** | Scorecards, targets reached, reviews, training |
| **Banking and Treasury** | Accounts, statement matching, cheques, settlements, loans, cash ahead |
| **Manufacturing** | Bills of material, work orders, stages, downtime, quality, cost |
| **Workshop and Service** | Requests, job cards, warranty, claims, maintenance contracts |
| **Marketing and CRM** | Campaigns, leads by source, messages, calls, marketplaces |
| **Auditor** | Read-only books, unusual entries, remarks, audit pack |
| **System Administrator** | Users, roles, rules, access keys, devices, health, backups |

Suppliers have a portal of their own as well. Every figure opens the records behind it. 207 reports download as PDF, Excel or CSV.

**Letting people in:** a person the administrator adds under Users signs in directly. The first time, they choose a password and confirm a code sent to their e-mail. Only the Owner and System Administrator pages have a sign-up, and a new account there waits for approval.

**Ready logins:** set `DEMO_PASSWORD` on the server to switch on one login for each dashboard and the supplier portal, with an Autofill bar on its sign-in page. While it is set, anyone who opens the site can see these logins and enter as the owner. Remove it before real work: the logins stop at once.

**TEST:** `python scripts/test.py run` runs every workflow and keeps the records in a separate database on this computer. `python scripts/test.py open` opens them. [A live run to show](docs/LIVE_RUN.md) lists the steps, login by login.

**AI:** the assistant, insight cards and AI calling are screens only. Nothing behind them is connected.

## How it is built

<img src="docs/images/system.svg" width="100%" alt="React screens talk to FastAPI, which talks to PostgreSQL.">

**Frontend:** React 19 (TypeScript), Tailwind, Motion. **Backend:** Python 3.11, FastAPI, SQLAlchemy. **Database:** PostgreSQL 15 or newer.

- Stock changes only through a ledger that cannot be edited.
- Two orders can never reserve the same unit.
- Suppliers see only their own records.
- Apart from the owner, nobody approves their own request.

It starts empty. There is no sample data.

## First start (Windows)

You need [uv](https://docs.astral.sh/uv/) (it brings Python), Node 22 or newer, and PostgreSQL installed. The project runs its own private database on port 5440 and does not touch any other one.

```powershell
python scripts/db.py start
cd backend
uv sync
.venv\Scripts\python -m app.cli setup
cd ..\frontend
npm install
npm run build
```

`setup` asks for your company, your name, e-mail and a password. That account is the owner.

## Every day

```powershell
python scripts/db.py start
cd backend
.venv\Scripts\python -m uvicorn app.main:app --port 8210
```

Open http://localhost:8210. Choose **Dashboards** to sign in.

While changing the frontend, also run `npm run dev` in `frontend` and open http://localhost:5210.

## After signing in

The owner's page lists what to enter, in order: company details, your team, warehouses, products, suppliers, customers, opening stock. The list disappears when all are done. Leads can be imported from Excel or CSV.

Look through **Administration, Rules and company** before real use. Approval limits, credit block days, discounts and tolerances start with sensible values, and they are yours to set.

## Deploy on Render with Neon

`render.yaml` creates the app and a disk for uploaded files. The database and sign-in service stay on Neon.

**In Neon**

1. Create a project in **Singapore**, the same region as the app. Copy its connection string.
2. Turn on **Auth**. Copy the Auth URL and the JWKS URL.
3. In the Auth settings, turn on **Sign-up with Email** and **Verify at Sign-up**, and choose **codes**, not links.

**In Render**

4. Choose **New, Blueprint** and pick this repository. Paste the three values when asked, then apply. The service and disk are paid.
5. Copy the service's address, and add it in Neon under Auth, **Domains**. Sign-in is refused until you do.
6. Open the service's **Shell** and run `python -m app.cli setup`. It creates your company and the owner.
7. Open the service's address, choose **Sign up**, enter the owner's e-mail address and choose a password. Neon e-mails a code to confirm it.

Anyone can sign up with an e-mail address, a password and the code Neon sends. People you added under Administration, Users get in at once. Everyone else waits there until you choose **Approve** and give them a role. After that they just sign in. If the owner is ever locked out, run `python -m app.cli access EMAIL` in the Shell.

While nobody uses the app, Neon goes to sleep; reminders and e-mail then run once an hour. To run them every minute, set `DB_SLEEPS` to `0`, which keeps Neon running all day.

For outgoing e-mail (quotations with their PDF, reminders, codes), add `BREVO_API_KEY` and `MAIL_FROM` on the service's Environment page. This uses the web and works on a free Render service, where the mail ports 25, 465 and 587 are closed. On a paid service the `SMTP_*` values work too. With your own domain, set `PUBLIC_URL` and add the domain in Neon too.

## Before others use it over the internet

1. Serve it over HTTPS and set `HTTPS=1` and `PUBLIC_URL` in `backend/.env`.
2. Fill in `BREVO_API_KEY` and `MAIL_FROM`, or the `SMTP_*` values, so quotations and reminders are sent.
3. Back up the database and `backend/storage` every day.
4. Run one server process. Reminders and e-mail run inside it.

All settings are listed in `backend/.env.example`.

## Tests

```powershell
cd backend
.venv\Scripts\python -m pytest
```

To run only **DEMO**, every workflow from start to finish:

```powershell
.venv\Scripts\python -m pytest tests/test_demo.py -v
```

## Documents

| File | Contents |
|---|---|
| [MODULES.md](docs/MODULES.md) | The 31 modules and the workflows: built, partly, not built |
| [docs/BUILD_PROMPT.md](docs/BUILD_PROMPT.md) | The full prompt, to have a system like this built again |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Structure, module flow, wireframes, integration points |
| [docs/DATABASE.md](docs/DATABASE.md) | Every table and column |
| [docs/API.md](docs/API.md) | Every API call |
| [docs/REPORTS_AND_ROLES.md](docs/REPORTS_AND_ROLES.md) | Reports, and what each role sees |
| [docs/TESTING.md](docs/TESTING.md) | Test scenarios |
| [docs/TRACKER.md](docs/TRACKER.md) | Feature checklist and what is not built |
