# Feature tracker

## Built

- [x] Landing page, staff login with ten colour themes, supplier login, password reset, sessions, optional sign-in through Neon Auth with invitation codes
- [x] Owner page with company setup steps, companies, roles, permissions, teams, approval limits, delegation, audit trail
- [x] **Sales:** leads, import, assignment, follow-ups, customers, pipeline board, quotations, orders, price lists, targets, incentives, collections
- [x] **Field sales:** day plan, map, check-in and check-out with location, visit results
- [x] **Inventory:** products, warehouses and bins, ledger, reservations, batches, serials, receiving and inspection, picking, packing, dispatch, returns, transfers, adjustments, counts, reorder planning, tasks, barcode entry
- [x] **Purchase:** requisitions, RFQs, comparison, approval, orders, amendments, shipments, invoice matching, returns, supplier rating
- [x] **Supplier portal:** quotations, order confirmation, questions, shipments, invoices, payments, returns, documents, profile changes with approval
- [x] **Accounts:** sales invoices, receipts, receivables, payables, payments, trial balance, checks between stock and accounts
- [x] 45 reports as PDF, Excel, CSV and print; notifications; files on documents; search
- [x] Light and dark, phone to desktop, reduced motion respected

## Not built

- [ ] Sending invoices to the GST portal, or fetching e-way bill numbers. The number is typed in.
- [ ] WhatsApp or SMS messages
- [ ] Online payment
- [ ] Working without internet on a phone
- [ ] HR, payroll, production and full financial statements (later phases)
- [ ] More than one server process at a time

## Needs your input

- [ ] SMTP details for outgoing e-mail
- [ ] HTTPS address and hosting
- [ ] A map tile provider for heavy use: set `VITE_MAP_TILES` before building. The default is the public OpenStreetMap server, meant for light use.
- [ ] Your accountant's check of tax and invoice layout
