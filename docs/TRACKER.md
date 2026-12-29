# Feature tracker

## Built

- [x] Landing page, a Dashboards page with a sign-in for each, sign-up for owner and administrator only, optional ready logins with autofill, password reset, sessions, optional sign-in through Neon Auth
- [x] Owner page with company setup steps, companies, roles, permissions, teams, approval limits, delegation, audit trail
- [x] **Sales:** leads, import, assignment, follow-ups, customers, pipeline board, quotations, orders, price lists, targets, incentives, collections
- [x] **Field sales:** day plan, map, check-in and check-out with location, visit results; visits, follow-ups and leads without internet, sent later; one-time code for attendance in the field
- [x] **Workflows the company draws itself:** what starts it, conditions, approvals, tasks, messages and waiting days in order
- [x] **Inventory:** products, warehouses and bins, ledger, reservations, batches, serials, receiving and inspection, picking, packing, dispatch, returns, transfers, adjustments, counts, reorder planning, tasks, barcode entry
- [x] **Purchase:** requisitions, RFQs, comparison, approval, orders, amendments, shipments, invoice matching, returns, supplier rating
- [x] **Supplier portal:** quotations, order confirmation, questions, shipments, invoices, payments, returns, documents, profile changes with approval
- [x] **Accounts:** sales invoices, receipts, receivables, payables, payments, trial balance, checks between stock and accounts
- [x] **105 registers** with forms, steps, approvals, numbering, files, import and export: accounts, banking, HR, manufacturing, service, marketing, audit and system
- [x] **Dashboards 3 to 7 to the client's list:** Sales Manager, Field Sales, Dealer, Purchase and Inventory show only the agreed blocks, screens and alerts. [Block by block](MODULES.md)
- [x] **Fifteen dashboards**, the owner's daily report of thirty figures, attendance with location, dealer portal, audit pack
- [x] 93 reports as PDF, Excel, CSV and print; notifications; files on documents; search
- [x] Light and dark, phone to desktop, reduced motion respected

## Not connected to an outside service

These have their screens and records. The outside part is done by hand or by file until an account is supplied.

- [ ] GST portal: e-invoice, e-way bill and return numbers are typed in
- [ ] WhatsApp: messages for invoices, receipts, notes and statements are prepared and open in WhatsApp for a person to send
- [ ] Banks and card machines: statements are imported from Excel or CSV
- [ ] Marketplaces and advertising channels: orders, spend and leads are imported or typed. A website form can post leads with an access key.
- [ ] Telephone and AI: calls are logged by hand; the AI screens have nothing behind them
- [ ] New orders, attendance and photos without internet. Visits, follow-ups and leads work
- [ ] A second step at sign-in, and a server in the office
- [ ] More than one server process at a time

## Needs your input

- [ ] SMTP details for outgoing e-mail
- [ ] HTTPS address and hosting
- [ ] A map tile provider for heavy use: set `VITE_MAP_TILES` before building. The default is the public OpenStreetMap server, meant for light use.
- [ ] Your accountant's check of tax and invoice layout
- [ ] Payroll percentages (PF, ESI), TDS sections, depreciation rates and interest rules, checked by your accountant
