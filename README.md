# NexziByte ERP Suite, first phase

Sales and field sales, inventory and warehouse, purchase, and a separate supplier portal, on one database. Accounts receives what they post. The owner sees all of it on one page.

- **Frontend:** React 19 (TypeScript), Tailwind, Motion
- **Backend:** Python 3.11, FastAPI, SQLAlchemy
- **Database:** PostgreSQL 15 or newer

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

Open http://localhost:8210. Staff sign in at `/login`, suppliers at `/supplier/login`.

While changing the frontend, also run `npm run dev` in `frontend` and open http://localhost:5210.

## After signing in

The owner's page lists what to enter, in order: company details, your team, warehouses, products, suppliers, customers, opening stock. The list disappears when all are done. Leads can be imported from Excel or CSV.

Look through **Administration, Rules and company** before real use. Approval limits, credit block days, discounts and tolerances start with sensible values, and they are yours to set.

## Before others use it over the internet

1. Serve it over HTTPS and set `HTTPS=1` and `PUBLIC_URL` in `backend/.env`.
2. Fill in the `SMTP_*` values, so invitations and password links are sent.
3. Back up the database and `backend/storage` every day.
4. Run one server process. Reminders and e-mail run inside it.

All settings are listed in `backend/.env.example`.

## Tests

```powershell
cd backend
.venv\Scripts\python -m pytest
```

## Documents

| File | Contents |
|---|---|
| [docs/BUILD_PROMPT.md](docs/BUILD_PROMPT.md) | The full prompt, to have a system like this built again |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Structure, module flow, wireframes, integration points |
| [docs/DATABASE.md](docs/DATABASE.md) | Every table and column |
| [docs/API.md](docs/API.md) | Every API call |
| [docs/REPORTS_AND_ROLES.md](docs/REPORTS_AND_ROLES.md) | Reports, and what each role sees |
| [docs/TESTING.md](docs/TESTING.md) | Test scenarios |
| [docs/TRACKER.md](docs/TRACKER.md) | Feature checklist and what is not built |
