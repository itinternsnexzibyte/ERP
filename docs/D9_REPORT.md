# Developer report: D9 Employee Performance

Date: 30 December 2026. States used: working, partial, broken, missing, blocked.

## 1. Audit

| Requirement | Before | Now | Evidence |
|---|---|---|---|
| Targets and achievement | partial | working | `perf.py`; overlapping targets refused |
| Contribution by product, brand, segment, customer | missing | working | `test_contribution_and_filters` |
| Incentive rules with versions and steps | missing | working | `test_rules_have_versions_and_steps` |
| Approval, return for correction, payment once | partial | working | `test_refused_worked_out_again_and_paid_once` |
| Returned goods after payment | missing | working | Only proposed; a person decides |
| Disputed sales | missing | working | Moves after approval; history stays |
| Reports | partial | working | 15 reports |

## 2. What was built

Home with ranking by sales (no invented score), targets at risk, incentives by step, lead to invoice, collection and margin. Rules with dates, basis and steps; the working of each incentive is kept with it. Database, `0009`: rule versions, `incentive_runs.work` and `payroll_id`, targets for a customer or brand. New: `perf.py`. Changed: `sales_api.py`, `docs_api.py`, `modules.py`, `boards.tsx`.

How it is counted: margin is sales less returns less the cost of the goods sent, only for lines whose cost is known. Reached is achievement divided by target.

## 3. Verification

7 performance tests. All 210 server tests pass, run through the real API on their own PostgreSQL database. TypeScript has no errors and the site builds. There is no lint set-up in this project, so none was run. Every link on each of the ten home pages was opened in a real browser with throwaway sample records, on a desktop and at phone width (390 px).

## 4. Decisions for the client

- The incentive policy itself: basis, rates and steps. No rate is set.
- Whether returned goods lower a target (off).
- Whether an incentive already paid is taken back; the system proposes, a person decides.
- Whether targets need an approval. Today the manager sets them.
- The default order of approval is Sales manager, HR, Accounts, and can be changed.
