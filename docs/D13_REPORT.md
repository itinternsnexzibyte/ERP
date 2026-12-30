# Developer report: D13 Marketing and CRM

Date: 30 December 2026. States used: working, partial, broken, missing, blocked.

## 1. Existing D13 found

Leads with assignment and timeline, campaigns, spend, connectors, consent, call log, call campaigns, templates, marketplace registers, the website address for leads.

## 2. Fully working

- Lead inbox, details, duplicate check, bulk assignment, conversion without a second customer
- Urgency to priority (days are settings), telecaller, campaign and quantity on a lead
- Assignment rules with preview and queue of leads without a person
- Lead source mapping, channel events, retries
- Campaign to lead, quotation, order, invoice, collection and margin, each with its document
- Spend with approval; the same bill or import twice is refused
- Call log, outcomes that become follow-ups, promises, do-not-contact, consent, call campaigns with hours and tries, escalations
- Website leads

Code: `crm.py`, `sales_api.py`, `modules.py`, `reports_more.py`. Tests: `test_crm.py`.

## 3. Partial

- Facebook, Instagram and WhatsApp: the receiving side is complete and tested with stand-ins for the provider. No real channel has been reached.
- YouTube, IndiaMART, JustDial and Google: by file import only.
- Return of a campaign: cost of a lead is shown; the percentage appears once its basis is chosen.

## 4. Missing

A calling service, an AI voice and automatic transcripts. Calls are written down by people and transcripts are typed or pasted.

## 5. Files changed

`sales_api.py`, `flows.py`, `modules.py`, `models.py`, `db.py`, `core.py`, `access.py`, `ops_api.py`, `boards_api.py`, `jobs.py`, `main.py`, `admin_api.py`; `pages/lists.tsx`, `pages/sales/screens.tsx`, `pages/misc.tsx`, `shell/nav.ts`.

## 6. New files

`backend/app/crm.py`, `backend/tests/test_crm.py`.

## 7. Models reused

`leads`, `lead_assignments`, `activities`, `opportunities`, `quotations`, `sales_orders`, `sales_invoices`, `receipt_allocations`, `records`.

## 8. Database

`0009_desks`: `leads.qty`, `campaign_id`, `telecaller_id`, `external_id`. A channel that was marked connected by hand goes back to "not connected".

## 9. APIs

`GET` and `POST /api/hooks/meta`, `POST /api/hooks/lead`, `/leads` with new filters, `/leads/assign` with a telecaller, `/boards/marketing`, the registers under `/m/`, 18 reports.

## 10. Integrations completed

Website form, with a key. Import by file.

## 11. Integrations awaiting credentials

Facebook, Instagram, WhatsApp: the company's Meta app (`META_APP_SECRET`, `META_VERIFY_TOKEN`, `META_ACCESS_TOKEN` in Render). Calling service. A channel is shown as connected only after a real, signed event came in.

## 12. Tests

7 tests: signature, refusal of a wrong one, the same event twice, provider busy, access expired, retry, WhatsApp, urgency, telecaller, calls, consent, escalation, attribution to the rupee, reports. The provider's answers in these tests are stand-ins. All 210 server tests pass, run through the real API on their own PostgreSQL database. TypeScript has no errors and the site builds. There is no lint set-up in this project, so none was run. Every link on each of the ten home pages was opened in a real browser with throwaway sample records, on a desktop and at phone width (390 px).

## 13. Security

A telecaller sees the given leads only and no spend or connector. Keys are read from the server's environment and never sent to the browser. Another company sees nothing. No call outcome can change a price, a credit limit, a receipt or an order.

## 14. Blockers

Meta app and its review, a calling provider, and the client's choices: basis of the return, consent wording, calling hours.

## 15. Evidence

![Marketing and CRM](images/d13.png)

Signed-in checks on the live site were not done: that needs a real password, which only the user may type.

## 16. Other dashboards

Their tests pass unchanged except where this work changed a rule on purpose. Leads are shared with Sales, so the lead form there shows the new fields too.
