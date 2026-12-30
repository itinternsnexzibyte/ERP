# Developer report: D12 Workshop and Service

Date: 30 December 2026. States used: working, partial, broken, missing, blocked.

## 1. What existed

Registers for requests, job cards, warranties, claims, contracts (AMC) and visits.

## 2. Audit

| Requirement | Before | Now | Evidence |
|---|---|---|---|
| Request to job card | partial | working | A second request for the same fault is pointed out |
| Estimate and answer | partial | working | Each version is kept |
| Parts | partial | working | Issue, give back, ask to buy; through the stock ledger |
| Test and sign-off | missing | working | No finish without them |
| Bill | partial | working | Once only; GST has to be entered or set |
| Warranty, contracts, visits | working | working | `test_demo_service_to_renewal` |
| Message to the customer | missing | blocked | Written, but sending needs a mail or WhatsApp account |

## 3. Faults found

Nothing stopped a job from being finished without a test or a signature of the customer. A technician now sees the own jobs only.

## 4. Files

New `workshop.py`; `modules.py`, `engine.py`, `access.py`, `reports_more.py`, `boards_api.py`, `jobs.py`. Frontend: `nav.ts`, `own.ts`, `icons.tsx`.

## 5. Database

No new tables.

## 6. APIs

`/m/service_request`, `/m/job_card`, `/m/warranty`, `/m/claim`, `/m/amc`, `/m/amc_visit` with their steps; `/boards/service`; 19 service reports.

## 7. Integrations inside the ERP

Parts with stock (M10), bill with sales and books (M11), shortages with purchase (M08). Event `jobcard.closed`.

## 8. Permissions

`service.view`, `service.edit`, `service.manage`. The cost of parts is hidden from technicians.

## 9. Tests

`test_job_card_from_complaint_to_bill`, `test_service_job_to_bill`, `test_demo_service_to_renewal`. All 210 server tests pass, run through the real API on their own PostgreSQL database. TypeScript has no errors and the site builds. There is no lint set-up in this project, so none was run. Every link on each of the ten home pages was opened in a real browser with throwaway sample records, on a desktop and at phone width (390 px).

## 10. Confirm with the client

GST rate of service work (empty until chosen), hourly rates, warranty terms.

## 11. Limitations

Photos are files on the server's disk; on the free Render plan that disk is emptied at every deploy.

## 12. Status

Built and tested on throwaway databases. Not yet live.
