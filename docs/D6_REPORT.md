# Developer report: D6 Purchase

Date: 30 December 2026. States used: working, partial, broken, missing, blocked.

## 1. Audit

| Requirement | Before | Now | Evidence |
|---|---|---|---|
| Requisition, purchase order, approval, receipt, quality, put-away | working | working | `purchase_api.py`, `test_purchase_and_stock.py` |
| Three-way match | working | working | Tolerances in Rules and company |
| Rate deviation from the agreed price | partial | working | Reason and approval; `test_rate_deviation_needs_reason_and_approval` |
| Price guidance | partial | working | `/purchase/prices`; says nothing until three purchases exist |
| Purchase home | partial | working | `/dashboards/purchase` |
| Supplier ledger and payables | partial | working | `/suppliers/{id}/ledger` |
| Shortage from a sales order | partial | working | Asked for once; `test_a_shortage_is_asked_for_once` |
| Purchase reports | partial | working | 22 reports in `reports_api.py` and `reports_more.py` |

## 2. Already working

Requisition to order to receipt to invoice, requests for quotation, purchase returns, supplier portal.

## 3. Partial, now complete

Rate check, price guidance, home, supplier ledger, link from requisition to order.

## 4. Broken, now repaired

A supplier who changed name lost the earlier ledger lines; the ledger is now found through the documents. The expected price was guessed from two purchases; now it needs three.

## 5. Missing, now built

Reason for a rate difference, damage and shortage report, savings and variance, department view.

## 6. Frontend files

`pages/purchase/desk.tsx`, `pages/purchase/screens.tsx`, `pages/Builder.tsx`, `shell/nav.ts`, `lib/own.ts`.

## 7. Backend files

`purchase_desk.py`, `purchase_api.py`, `core.py`, `stock.py`, `docs_api.py`, `reports_api.py`, `reports_more.py`.

## 8. Database

`0008_rate_reason`: `purchase_orders.rate_reason`.

## 9. APIs

No new address. Extended: `/purchase/prices`, `/suppliers/{id}/ledger` (dates, PDF), `/dashboards/purchase`, `/purchase-orders`, `/price-guide`. Reused: `/requisitions`, `/rfqs`, `/grns`, `/supplier-invoices`, `/purchase-returns`, `/reorder`.

## 10. Business rules

A purchase order never changes stock; only a posted receipt does. A rate over the agreed one needs a reason and an approval. Tolerances come from settings.

## 11. Security and isolation

`test_roles_and_the_other_company`: another company and roles without the permission are refused by the server.

## 12. Test and build results

6 purchase desk tests, besides the older purchase tests. All 210 server tests pass, run through the real API on their own PostgreSQL database. TypeScript has no errors and the site builds. There is no lint set-up in this project, so none was run. Every link on each of the ten home pages was opened in a real browser with throwaway sample records, on a desktop and at phone width (390 px).

## 13. External dependencies

Mail service for sending orders to suppliers.

## 14. Remaining

The alert for a jump in the purchase rate compares with the rate agreed with the supplier, or with the last purchase. The separate register of rate contracts is not read. Signed-in checks on the live site were not done: that needs a real password, which only the user may type.
