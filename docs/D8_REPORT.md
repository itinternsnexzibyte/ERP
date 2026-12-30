# Developer report: D8 HR

Date: 30 December 2026. States used: working, partial, broken, missing, blocked.

## 1. Audit

| Requirement | Before | Now | Evidence |
|---|---|---|---|
| Employees, attendance, leave, payroll, hiring, assets | partial | working | Registers in `modules.py`, rules in `people.py` |
| Employees sending in own leave | broken (refused, 403) | working | `test_leave_balance_stops_what_is_too_much` |
| Employee history, no duplicates | missing | working | `test_one_record_each_and_a_history` |
| Manager decides for the team only | missing | working | `test_a_manager_decides_for_the_team_only` |
| Shifts, week plan, late marks | partial | working | `/hr/week`, `/hr/roster` |
| Payroll from approved attendance, each amount once | partial | working | `test_payroll_takes_each_amount_once` |
| Offer to employee without a second record | partial | working | `test_from_candidate_to_employee_once` |
| Assets given out and taken back | partial | working | `test_an_asset_is_with_one_person` |
| Biometric device, statutory portals | missing | blocked | Needs the device or the portal account |

## 2. What was built

Home with attendance, leave, payroll, hiring and assets; week plan; own page of each employee; leave rules and balances; corrections that keep the first entry; advances, additions and deductions; 18 reports. New: `people.py`, `pages/people.tsx`. Changed: `modules.py`, `engine.py`, `books.py`, `flows.py`, `reports_more.py`. APIs: `/hr/week`, `/hr/roster`, `/hr/me`, and the registers under `/m/`.

## 3. Verification

9 HR tests: roles, own data only, balances, payroll posted once. All 210 server tests pass, run through the real API on their own PostgreSQL database. TypeScript has no errors and the site builds. There is no lint set-up in this project, so none was run. Every link on each of the ten home pages was opened in a real browser with throwaway sample records, on a desktop and at phone width (390 px).

## 4. Pending

- PF and ESI percentages in Rules and company have to be checked by the accountant. Income tax on salaries is entered, not worked out.
- Leave days per year have to be set as leave rules; none are assumed.
- Whether absent days lower the pay is off until it is switched on.
- Signed-in checks on the live site were not done: that needs a real password, which only the user may type.
