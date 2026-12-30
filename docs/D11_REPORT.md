# Developer report: D11 Manufacturing

Date: 30 December 2026. States used: working, partial, broken, missing, blocked.

## 1. What existed

Registers for work centres, bills of materials, plans, work orders, downtime and quality.

## 2. Working before

One-level bill of materials, work order from plan to goods, posting to stock and books.

## 3. Partial before

Material check, stages, quality, cost.

## 4. Missing before

Bills in several levels, versions with dates, substitutes, material given back, rework and scrap, release by a second person.

## 5. Faults found

Nothing stopped a bill of materials from containing itself. That is refused now. The same shortage is asked for once.

## 6. Frontend files

`shell/nav.ts`, `lib/own.ts`, `pages/boards.tsx`, `ui/icons.tsx`. Forms and pages come from the server's description of each register.

## 7. Backend files

New `factory.py`; `modules.py`, `boards_api.py`, `books.py`, `flows.py`, `reports_more.py`, `jobs.py`.

## 8. Database

No new tables. Work orders and bills are records in `records`.

## 9. APIs

`/m/bom`, `/m/plan`, `/m/work_order`, `/m/quality`, `/m/downtime`, `/m/work_centre` with their steps; `/boards/make`; the reports.

## 10. Stock and books

Material leaves and finished goods arrive through the stock ledger. Cost is posted to work in progress and then to stock. No other way in.

## 11. Permissions and approvals

Release needs `make.approve`. Cost is hidden without `stock.cost`. Another company sees nothing.

## 12. Tests

`test_bills_never_go_in_a_circle`, `test_work_order_from_release_to_goods`, reports and board. All 210 server tests pass, run through the real API on their own PostgreSQL database. TypeScript has no errors and the site builds. There is no lint set-up in this project, so none was run. Every link on each of the ten home pages was opened in a real browser with throwaway sample records, on a desktop and at phone width (390 px).

## 13. Confirm with the client

Factory overhead: 0% until it is set. Rates of work centres. Who releases a work order.

## 14. Limitations

No machine is connected. Capacity shows time used, it does not plan by itself. A new version of a bill ends the earlier one the day before.

## 15. Status

Built and tested on throwaway databases. Not yet live.
