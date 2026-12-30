# Developer report: D5 Dealer Portal

Date: 30 December 2026. States used: working, partial, broken, missing, blocked.

## 1. Audit

| Requirement | Before | Now | Evidence |
|---|---|---|---|
| Sign-in and session | working | working | `dealer_api.py`, `test_login_logout_and_profile` |
| Own orders and new order | partial | working | `POST /dealer/orders`; the credit position is said before sending |
| Ledger with dates, ageing, documents | partial | working | `/dealer/ledger`, `/dealer/documents`; `test_ledger_dates_and_documents` |
| PDF download | broken (error 503) | working | `/dealer/pdf/{kind}/{id}` |
| Payment submission | working | working, with proof | Waits for Accounts; `test_payment_waits_for_accounts` |
| Price list, catalogue, purchases, schemes | working | working | `/dealer/price-list`, `/dealer/catalogue`, `/dealer/purchases`, `/dealer/schemes` |
| Stock shown without numbers | working | working | `test_stock_is_never_a_number` |
| Own details page, warnings about credit | missing | working | `/dealer/profile`, `/dealer/dashboard` |
| Online payment gateway | missing | partial | Built with Razorpay and paid with test keys: `pay_online.py`, `test_pay_online.py`. Real money needs the company's live keys |

## 2. Already working

Sign-in, orders, purchases, price list, catalogue, schemes, payments that wait for Accounts, order approval by Sales, credit block.

## 3. Fixed

The PDF download answered 503 on the live site. The time to fill an order was counted by a rule nobody had chosen; now no time is shown until the company chooses one.

## 4. Newly built

My details page, credit left and overdue with warnings, ledger between two dates with opening and closing balance, ageing up to 90 days and over, proof of payment, credit notes under Documents, record of every download.

## 5. Blocked by configuration

Real online payments (live Razorpay keys). E-mail to dealers (mail service, see D13 and the quotation e-mail).

## 6. Frontend files

`pages/dealer.tsx`, `App.tsx`, `shell/nav.ts`, `ui/form.tsx`, `lib/offline.ts`.

## 7. Backend files

`dealer_api.py`, `docs_api.py`, `sales_api.py`, `main.py`.

## 8. Database changes

None of its own. It uses customers, orders, invoices, receipts and the register `dealer_payment`.

## 9. APIs

Reused under `/api/dealer`: `dashboard`, `ledger`, `orders`, `payments`, `purchases`, `documents`, `price-list`, `catalogue`, `schemes`, `products`, `doc/{kind}/{id}`, `pdf/{kind}/{id}`. Added: `profile`, `payments/{id}/proof`.

## 10. Security and isolation

A dealer reads only the records of the own customer number; another dealer's number answers "not found". A dealer login is refused on every staff address. Tests: `test_nothing_of_the_other_dealer`, `test_a_dealer_opens_no_staff_address`.

## 11. Build, lint and tests

8 dealer tests. All 210 server tests pass, run through the real API on their own PostgreSQL database. TypeScript has no errors and the site builds. There is no lint set-up in this project, so none was run. Every link on each of the ten home pages was opened in a real browser with throwaway sample records, on a desktop and at phone width (390 px).

## 12. Remaining

How the time to fill a dealer order is counted has to be chosen in Rules and company. Uploaded proofs are files on the server's disk; on the free Render plan that disk is emptied at every deploy. Signed-in checks on the live site were not done: that needs a real password, which only the user may type.
