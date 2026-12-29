# Test scenarios

Automated tests are in `backend/tests` and use their own database. They create what they need and never touch company records.

## Automatic

| Scenario | Expected |
|---|---|
| Shortage to payment, whole chain | Stock, reservations and accounts agree at every step |
| DEMO: every workflow, in `tests/test_demo.py` | Each runs from first step to last |
| Two orders want the last unit at once | One gets it, the other waits |
| Receipt posted twice at once | Counted once |
| Receipt above the ordered quantity | Refused |
| Salesperson opens another person's lead | Not found |
| Supplier opens another supplier's order | Not found |
| Person approves their own request | Refused, except the owner |
| Discount above the limits | One or two levels of approval |
| Old unpaid invoice | New orders blocked until paid |
| Invoice above the e-way limit | No dispatch without the number |
| Transfer with damage and loss | Both recorded, totals agree |
| Count with a difference | Recount, then an approved adjustment |
| Supplier invoice differs from order or receipt | Held |
| Batches, serial numbers, expiry | Earliest expiry picked first |
| Editing the stock ledger or journal | Refused by the database |
| Password reset link used twice | Refused |
| Every screen and report | Answers without an error |

## By hand, before going live

1. Add two people with different roles. Sign in as each: menus and figures differ.
2. Order more than you have. Follow the shortage through to dispatch.
3. Invite a supplier. Sign in at `/enter/supplier/login` in a private window and quote.
4. On a phone, plan a visit, check in at the customer, check out.
5. Print an invoice and compare the tax with your accountant.
6. Restore a backup on another computer.
