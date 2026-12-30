# Developer report: D7 Inventory and Warehouse

Date: 30 December 2026. States used: working, partial, broken, missing, blocked.

## 1. Audit

| Requirement | Before | Now | Evidence |
|---|---|---|---|
| Stock ledger, batches, serial numbers, reservations | working | working | `stock.py`, `test_rules.py` |
| Receive, put away, pick, pack, dispatch gate | working | working | `/warehouse/receive`, `/pick`, `/gate` |
| Warehouse home | partial | working | `/dashboards/inventory` |
| Write-off | partial | working | Needs the owner; `test_a_write_off_needs_the_owner_and_can_be_reversed` |
| Stock count | partial | working | A reason for every difference |
| Unit conversion | partial | working | No conversion, no entry; `test_other_units_need_a_conversion` |
| Stock health and backorders | partial | working | `/warehouse/health`, `/warehouse/backorders` |
| Opening stock from a file | missing | working | `test_opening_stock_from_a_file` |

## 2. Already working

Ledger, reservations, transfers, counts, picking and packing, dispatch papers.

## 3. Partial, now complete

Home figures, filters by place, segment and brand, write-off approval, counts, stock health.

## 4. Broken, now fixed

"Opening balances" was missing from the balance sheet, so it did not agree after opening stock.

## 5. Missing, now built

Opening stock from a file, reversal of an adjustment, more stock health lists (out of stock, to reorder, never moved, fast), an alert when a packed order may not leave, 11 further reports.

## 6. Frontend files

`pages/inventory/desk.tsx`, `pages/lists.tsx`, `pages/dashboards.tsx`, `pages/misc.tsx`, `ui/table.tsx`, `ui/form.tsx`.

## 7. Backend files

`stock_desk.py`, `inventory_api.py`, `stock.py`, `docs_api.py`, `books.py`, `admin_api.py`, `reports_more.py`.

## 8. Database

`0009_desks`: reason on a count line, `stock_adjustments.reverses_id`, index `ix_ledger_place`.

## 9. APIs

`/warehouse/gate`, `/pick`, `/receive`, `/health`, `/backorders`, `/packs/{id}/hold`, `/packs/{id}/release`, `/dashboards/inventory`; all extended or reused. Added: `/adjustments/{id}/reverse`.

## 10. Stock integrity and approvals

Stock changes only through the ledger, in one transaction with the document, and never below zero. Two orders cannot hold the same stock. A posted adjustment is corrected by a reversal, not by a change.

## 11. Roles and isolation

`test_other_company_sees_nothing`; people limited to a warehouse see that one only.

## 12. Reconciliation

`test_totals_agree_with_the_list_and_the_ledger`: home, list and ledger give the same totals.

## 13. Performance

Measured on this computer with 20,000 products and 40,000 ledger lines, middle of six tries, on a throwaway database:

| Page | Time | Found |
|---|---|---|
| Stock list, first page | 188 ms | 20,000 |
| Stock list, page 400 | 190 ms | 20,000 |
| Search by code | 88 ms | 1 |
| Search by name | 122 ms | 12 |
| Filter by brand | 59 ms | 500 |
| Search in the product list | 89 ms | 10 |
| Stock health, slow moving | 194 ms | none |
| Warehouse home | 782 ms | |

Lists come from the server page by page. The index `ix_ledger_place` serves the ledger by product and place. The free Render plan is slower than this computer; it was not measured there.

## 14. Test and build results

9 warehouse tests, besides the older stock tests. All 210 server tests pass, run through the real API on their own PostgreSQL database. TypeScript has no errors and the site builds. There is no lint set-up in this project, so none was run. Every link on each of the ten home pages was opened in a real browser with throwaway sample records, on a desktop and at phone width (390 px).

## 15. Remaining

Barcode scanning uses the phone camera or a keyboard scanner; no scanner hardware was tried. Signed-in checks on the live site were not done: that needs a real password, which only the user may type.
