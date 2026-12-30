# Developer report: D10 Banking and Treasury

Date: 30 December 2026. States used: working, partial, broken, missing, blocked.

## 1. Audit

| Requirement | Before | Now | Evidence |
|---|---|---|---|
| Bank accounts | partial | working | Number masked; a change needs a second person |
| Statement import | partial | working | By file, with history and no line twice |
| Matching | partial | working | Suggestions with the reason; an amount alone is never enough |
| Reconciliation | partial | working | Prepared by one person, approved by another |
| Cheques | partial | working | Received, deposited, cleared, returned |
| Card and UPI settlements | partial | working | Fee and tax posted; reaches the bank account |
| Expected cash | missing | working | From due invoices and bills |
| Live bank connection, starting payments | missing | blocked | No bank interface is connected and none is claimed |

## 2. What was built

New `treasury.py` and 15 reports. Changed: `modules.py`, `books.py`, `flows.py`, `ops_api.py`, `setup.py`, `nav.ts`. No new tables: registers `bank_account`, `bank_import`, `bank_txn`, `bank_recon`, `cheque`, `settlement`. Setting: days to match a bank line.

## 3. Verification

7 treasury tests: masking, two people, matching, reconciliation, import history, cheques, settlement. All 210 server tests pass, run through the real API on their own PostgreSQL database. TypeScript has no errors and the site builds. There is no lint set-up in this project, so none was run. Every link on each of the ten home pages was opened in a real browser with throwaway sample records, on a desktop and at phone width (390 px).

## 4. Pending

- Bank interface or account aggregator: needs a contract with the bank.
- A cheque we issued that comes back needs a journal voucher to put the supplier's bill back; this is not done by itself.
- Bank passwords and secrets are nowhere in the system.
