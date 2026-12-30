# Developer report: D14 Auditor, read-only

Date: 30 December 2026. States used: working, partial, broken, missing, blocked.

## 1. Existing D14 found

A home with checks and remarks, read-only lists, trial balance, 20 accounting reports, audit trail protected by the database, and one Excel pack.

## 2. Screens reused

Journal, sales and supplier invoices, orders, customers, stock, trial balance and checks, reports, audit trail, document pages.

## 3. Missing found

Access limited to years and parts of the books, refusal of writes in one place, a trial balance with opening and closing, comparison with last year, GST and TDS registers and exceptions, PAN, packs with a history, a record of what auditors opened.

## 4. Frontend completed

Home with access, statements, GST, TDS, trail and packs; "Read-only" mark; pack form; audit trail with kinds, role, reference and a link to the source. Files: `boards.tsx`, `lists.tsx`, `misc.tsx`, `nav.ts`.

## 5. Backend completed

`auditor.py`: gate on every request, access grants, packs, home. `core.py`: the years are applied to every list and document. `reports_api.py`: and to every report.

## 6. Models reused

`journal_entries`, `journal_lines`, `sales_invoices`, `supplier_invoices`, `audit_logs`, `approval_requests`, `records`.

## 7. Migrations

`0009_desks`: auditors who already work here keep access to this and the last financial year. New registers `audit_grant` and `audit_pack` need no new table.

## 8. APIs

`POST /api/audit/packs`, `GET /api/audit/packs/{id}/file`, `/boards/audit`, `/admin/audit` with `category`, `/m/audit_grant`, `/m/audit_pack`, 18 new reports.

## 9. Financial reconciliation

`test_statements_agree`: opening, period and closing debits equal the credits; net profit is the same in the profit and loss, the comparison and the balance sheet; both sides of the balance sheet agree.

## 10. GST and TDS

`test_tds_with_and_without_pan`: a missing PAN is marked, a wrong one is refused, register and books agree. GST exceptions are found by comparing records. These are records, not a filing, and not a check by a tax adviser.

## 11. Read-only security

`test_every_write_is_refused`: vouchers, receipts, customers, orders, tax entries, periods, leads and products. The server refuses, whatever the screen shows. An auditor may only write remarks, ask for packs and use the own account; an internal auditor also the own leave and attendance.

## 12. Company isolation

Each access is for one company. Packs and reports of another company answer "not found" or are empty. There is no view over two companies for auditors.

## 13. Export packs

`test_packs`: Excel and PDF, wrong year refused, wrong dates refused, only for the person who asked, ends after 7 days (setting), every download written down. At most three at a time; made in the background.

## 14. Files changed

New: `auditor.py`, `test_auditor.py`. Changed: `core.py`, `reports_api.py`, `reports_more.py`, `boards_api.py`, `admin_api.py`, `books.py`, `modules.py`, `access.py`, `jobs.py`, `main.py`.

## 15. Remaining

- Old events do not hold a device or a reason, and the page says so.
- The role shown in the trail is the role of today, not of that day.
- Pack files are on the server's disk; on the free Render plan a deploy empties it and the pack has to be asked for again.
- Pages of today's position (stock, open orders) are closed to an auditor whose years do not include today.

## 16. External dependencies

GST provider for IRN and e-way numbers, GSTR-2B file from the portal, income-tax portal for challans. None is connected.

## 17. Evidence

![Audit](images/d14.png)

All 210 server tests pass, run through the real API on their own PostgreSQL database. TypeScript has no errors and the site builds. There is no lint set-up in this project, so none was run. Every link on each of the ten home pages was opened in a real browser with throwaway sample records, on a desktop and at phone width (390 px). Signed-in checks on the live site were not done: that needs a real password, which only the user may type.
