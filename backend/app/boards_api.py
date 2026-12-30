"""Department dashboards added on top of the core ones. A board is a row of figures and some panels; each links to the records behind it."""
from datetime import date

from fastapi import APIRouter
from sqlalchemy import func, select

from . import books, mis, models as m
from .core import Ctx, fail, need
from .dash_api import kpi, span
from .engine import DONE, R, REG
from .mis import one, q

api = APIRouter(tags=["Dashboards"])
LIVE = "r.status not in ('cancelled','rejected','inactive')"
JOINS = "left join users u on u.id=r.user_id left join customers k on k.id=r.customer_id left join products p on p.id=r.product_id left join suppliers s on s.id=r.supplier_id"


def rec(ctx, kind, where="true", value="count(*)", **kw):
    return one(ctx, f"select {value} from records r where r.company_id=:cid and r.kind='{kind}' and {where}", **kw)


def tally(ctx, kind, by="r.status", where="true", value="count(*)", **kw):
    return q(ctx, f"select coalesce({by}::text,'Not set') as label, {value} as value from records r {JOINS} where r.company_id=:cid and r.kind='{kind}' and {where} group by 1 order by 2 desc limit 12", **kw)


def latest(ctx, kind, title, cols, where="true", order="r.id desc", link=None, limit=8, **kw):
    """A short table of records. cols: key|Label|kind|SQL"""
    cs = [c.split("|") for c in cols]
    rows = q(ctx, f"select r.id, r.no, {', '.join(f'{c[3]} as {c[0]}' for c in cs)} from records r {JOINS} where r.company_id=:cid and r.kind='{kind}' and {where} order by {order} limit {limit}", **kw)
    return dict(kind="table", title=title, link=link or f"/app/m/{kind}", columns=[dict(key=c[0], label=c[1], kind=c[2]) for c in cs], rows=[{**r, "link": f"/app/doc/{kind}/{r['id']}"} for r in rows])


def table(title, cols, rows, link=None, wide=False):
    return dict(kind="table", title=title, link=link, wide=wide, columns=[dict(key=a, label=b, kind=c) for a, b, c in (x.split("|") for x in cols)], rows=rows)


def bars(title, rows, link=None, unit="number", kind="bars", help=None):
    return dict(kind=kind, title=title, link=link, unit=unit, rows=rows, help=help)


def months(ctx, title, sql, unit="money", link=None):
    """Twelve months, with the empty ones kept as zero so the line does not lie."""
    return bars(title, q(ctx, f"with x as ({sql}) select to_char(g.m,'YYYY-MM') as label, coalesce(sum(x.v),0) as value from generate_series(date_trunc('month',current_date)-interval '11 months', date_trunc('month',current_date), '1 month') g(m) left join x on date_trunc('month',x.d)=g.m group by g.m order by g.m"), link, unit, "trend")


KIND, NAME, TITLE, DUE, STATE, WHO, AMOUNT = "about|What|text|coalesce(r.title,r.no)", "customer|Customer|text|k.name", "title|Name|text|r.title", "due|Due|date|r.due_on", "status|Status|status|r.status", "who|Person|person|u.name", "amount|Amount|money|r.amount"
OPEN = "r.status not in ('" + "','".join(sorted(DONE)) + "')"


def hr(ctx, a, b):
    t = "r.on_date=current_date"
    staff, here, wait = rec(ctx, "employee", "r.status='active'"), rec(ctx, "attendance", f"{t} and r.status<>'rejected'"), rec(ctx, "attendance", "r.status='pending'")
    field = rec(ctx, "attendance", f"{t} and r.data->>'place'='field' and r.status<>'rejected'")
    off = rec(ctx, "leave", "r.status='approved' and current_date between r.on_date and r.due_on")
    pay = rec(ctx, "payroll", "r.status in ('approved','paid') and r.on_date>=date_trunc('year',current_date)", "sum(r.amount)")
    return [kpi("staff", "Employees", staff, "/app/m/employee?status=active", "users"), kpi("here", "At work today", here, "/app/m/attendance", "user-check", hint=f"{field:.0f} in the field"), kpi("leave", "On leave today", off, "/app/m/leave?status=approved", "palmtree"),
            kpi("absent", "Not marked today", max(staff - here - off, 0), "/app/m/attendance", "user-x", tone="warn" if staff > here + off else None), kpi("wait", "Attendance to approve", wait, "/app/m/attendance?status=pending", "clock-alert", tone="bad" if wait else None),
            kpi("leaves", "Leave requests", rec(ctx, "leave", "r.status='pending_approval'"), "/app/m/leave?status=pending_approval", "calendar-clock"), kpi("hiring", "Open positions", rec(ctx, "opening", "r.status='open'", "sum(coalesce((r.data->>'places')::numeric,1))"), "/app/m/opening?status=open", "briefcase"),
            kpi("pay", "Net pay this year", pay, "/app/m/payroll", "indian-rupee", "money")], [
        bars("Employees by department", tally(ctx, "employee", "r.data->>'department'", "r.status='active'"), "/app/m/employee"),
        months(ctx, "Net pay by month", "select r.on_date d, r.amount v from records r where r.company_id=:cid and r.kind='payroll' and r.status in ('approved','paid')", link="/app/m/payroll"),
        latest(ctx, "attendance", "Marked today", [WHO, "place|Where|status|r.data->>'place'", "came|In|text|r.data->>'in_at'", "went|Out|text|r.data->>'out_at'", "flag|Note|text|r.data->>'flag'", STATE], t, "r.id", limit=30),
        latest(ctx, "leave", "Leave coming up", [WHO, "type|Type|status|r.data->>'type'", "a|From|date|r.on_date", "b|To|date|r.due_on", STATE], "r.due_on>=current_date and " + LIVE, "r.on_date"),
        bars("Candidates by stage", tally(ctx, "candidate"), "/app/m/candidate"), latest(ctx, "onboarding", "Joining tasks", [TITLE, WHO, DUE, STATE], OPEN, "r.due_on nulls last"),
        latest(ctx, "staff_doc", "Documents that end soon", [TITLE, DUE], "r.due_on<=current_date+60", "r.due_on"), latest(ctx, "holiday", "Next holidays", [TITLE, "day|Date|date|r.on_date"], "r.on_date>=current_date and r.status='active'", "r.on_date")]


def performance(ctx, a, b):
    rows = q(ctx, """select u.id, u.name, coalesce(ro.name,'') as role,
        (select count(*) from leads l where l.company_id=:cid and l.owner_id=u.id and l.created_at::date between :a and :b) leads,
        (select count(*) from field_visits v where v.company_id=:cid and v.user_id=u.id and v.in_at::date between :a and :b) visits,
        (select count(*) from quotations x where x.company_id=:cid and x.owner_id=u.id and x.quote_on between :a and :b) quotes,
        (select count(*) from sales_orders o where o.company_id=:cid and o.owner_id=u.id and o.confirmed_at::date between :a and :b) orders,
        (select coalesce(sum(i.subtotal),0) from sales_invoices i where i.company_id=:cid and i.kind<>'debit_note' and i.owner_id=u.id and i.invoice_on between :a and :b) sales,
        (select coalesce(sum(al.amount),0) from receipt_allocations al join receipts r on r.id=al.receipt_id join sales_invoices i on i.id=al.invoice_id where r.company_id=:cid and r.status='posted' and i.owner_id=u.id and r.received_on between :a and :b) collected,
        (select count(*) from activities x where x.company_id=:cid and x.owner_id=u.id and x.status='open' and x.due_at<now()) late,
        (select count(*) from records r where r.company_id=:cid and r.kind='attendance' and r.user_id=u.id and r.status='approved' and r.on_date between :a and :b) days,
        (select coalesce(sum(t.target),0) from sales_targets t where t.company_id=:cid and t.user_id=u.id and t.metric='revenue' and t.product_id is null and t.category_id is null and t.starts_on<=:b and t.ends_on>=:b) target,
        (select round(avg((l->>'score')::numeric),1) from records r, jsonb_array_elements(r.data->'lines') l where r.company_id=:cid and r.kind='review' and r.status in ('shared','acknowledged') and r.user_id=u.id) score
        from employee_profiles e join users u on u.id=e.user_id left join roles ro on ro.id=e.role_id where e.company_id=:cid and e.active and e.supplier_id is null and e.customer_id is null order by sales desc, u.name""", a=a, b=b)
    for r in rows:
        r["reached"] = round(float(r["sales"]) / float(r["target"]) * 100, 1) if r["target"] else None
        r["link"] = f"/app/reports?key=salesperson_sales&from={a}&to={b}"
    s = lambda k: sum(float(r[k] or 0) for r in rows)
    hit = [r for r in rows if (r["reached"] or 0) >= 100]
    return [kpi("people", "People", len(rows), "/app/m/employee" if ctx.can("hr.view") else "/app/performance", "users"), kpi("sales", "Sales before tax", s("sales"), "/app/reports?key=salesperson_sales", "trending-up", "money"), kpi("got", "Collected", s("collected"), "/app/reports?key=salesperson_sales", "wallet", "money"),
            kpi("orders", "Orders confirmed", s("orders"), "/app/performance", "shopping-cart"), kpi("visits", "Visits made", s("visits"), "/app/performance", "map-pin"), kpi("hit", "Reached the target", len(hit), "/app/sales/targets", "trophy", tone="good" if hit else None),
            kpi("late", "Late follow-ups", s("late"), "/app/performance", "alarm-clock", tone="bad" if s("late") else None), kpi("review", "Reviews in progress", rec(ctx, "review", "r.status in ('draft','shared')"), "/app/m/review", "star")], [
        table("Scorecard", ["name|Employee|person", "role|Role|text", "days|Days worked|qty", "leads|Leads|qty", "visits|Visits|qty", "quotes|Quotations|qty", "orders|Orders|qty", "sales|Sales|money", "target|Target|money", "reached|Reached|pct", "collected|Collected|money", "late|Late tasks|qty", "score|Review score|qty"], rows, wide=True),
        bars("Sales by person", [dict(label=r["name"], value=r["sales"]) for r in rows if r["sales"]][:10], unit="money"), bars("Collected by person", sorted([dict(label=r["name"], value=r["collected"]) for r in rows if r["collected"]], key=lambda r: -r["value"])[:10], unit="money"),
        latest(ctx, "review", "Latest reviews", [WHO, "a|From|date|r.on_date", "b|To|date|r.due_on", STATE]), latest(ctx, "training", "Trainings", [TITLE, "day|Date|date|r.on_date", STATE], order="r.on_date desc")]


def bank(ctx, a, b):
    t = date.today()
    banks = q(ctx, f"with {books.ACC_SQL} select acc.name as label, coalesce(sum(l.debit-l.credit),0) as value from acc left join journal_lines l on l.account=acc.name and l.entry_id in (select id from journal_entries where company_id=:cid) where acc.grp in ('bank','cash') group by 1 order by 2 desc")
    pay = one(ctx, "select sum(total-paid-debited) from supplier_invoices where company_id=:cid and status in ('posted','part_paid') and coalesce(due_on,invoice_on)<=current_date+30") + rec(ctx, "commitment", "r.status='planned' and r.data->>'direction'='to_pay' and r.due_on<=current_date+30", "sum(r.amount)")
    get = one(ctx, "select sum(total-paid-credited) from sales_invoices where company_id=:cid and due_on<=current_date+30") + rec(ctx, "commitment", "r.status='planned' and r.data->>'direction'='to_receive' and r.due_on<=current_date+30", "sum(r.amount)")
    loose = rec(ctx, "bank_txn", "r.status in ('unmatched','suggested')")
    weeks = q(ctx, """with x as (select greatest(due_on,current_date) d, total-paid-credited v from sales_invoices where company_id=:cid and total>paid+credited union all select greatest(coalesce(due_on,invoice_on),current_date), -(total-paid-debited) from supplier_invoices where company_id=:cid and status in ('posted','part_paid')
        union all select greatest(due_on,current_date), case when data->>'direction'='to_pay' then -amount else amount end from records where company_id=:cid and kind='commitment' and status='planned') select w, sum(v) filter (where v>0) as inn, -sum(v) filter (where v<0) as outt from generate_series(0,7) w left join x on (x.d-current_date)/7=w group by 1 order by 1""")
    held, out = sum(float(x["value"]) for x in banks), []
    for w in weeks:
        i, o = float(w["inn"] or 0), float(w["outt"] or 0)
        held += i - o
        out.append(dict(week="This week" if not w["w"] else f"In {w['w']} week{'s' if w['w'] > 1 else ''}", inn=i, outt=o, left=held))
    return [kpi("cash", "Cash and bank", sum(float(x["value"]) for x in banks), "/app/reports?key=bank_book", "landmark", "money"), kpi("get", "Due in, 30 days", get, "/app/sales/collections", "arrow-down-left", "money"), kpi("pay", "Due out, 30 days", pay, "/app/accounts/payables", "arrow-up-right", "money"),
            kpi("loose", "Bank lines to match", loose, "/app/m/bank_txn?status=unmatched,suggested", "link", tone="warn" if loose else None), kpi("hand", "Cheques in hand", rec(ctx, "cheque", "r.status='in_hand'", "sum(r.amount)"), "/app/m/cheque?status=in_hand", "banknote", "money"), kpi("bounce", "Cheques bounced", rec(ctx, "cheque", "r.status='bounced' and r.on_date>current_date-90"), "/app/m/cheque?status=bounced", "triangle-alert", hint="Last 90 days"),
            kpi("loans", "Loans and limits", rec(ctx, "loan", "r.status='active' and r.data->>'type'<>'Fixed deposit'", "sum(r.amount)"), "/app/m/loan", "hand-coins", "money"), kpi("settle", "Settlements to post", rec(ctx, "settlement", "r.status='draft'"), "/app/m/settlement?status=draft", "credit-card")], [
        bars("Balance of each account", banks, "/app/reports?key=bank_book", "money"), table("Cash expected, eight weeks", ["week|Week|text", "inn|Coming in|money", "outt|Going out|money", "left|Left after|money"], out),
        latest(ctx, "bank_txn", "Bank lines to match", ["day|Date|date|r.on_date", TITLE, AMOUNT, STATE], "r.status in ('unmatched','suggested')", "r.on_date desc"), latest(ctx, "cheque", "Cheques to deposit or clear", ["no_|Cheque|text|r.data->>'cheque_no'", "party|Party|text|coalesce(k.name,s.name)", "day|Date|date|r.on_date", AMOUNT, STATE], "r.status in ('in_hand','deposited')", "r.on_date"),
        latest(ctx, "commitment", "Payment calendar", [TITLE, DUE, AMOUNT, "way|Direction|status|r.data->>'direction'"], "r.status='planned'", "r.due_on"), latest(ctx, "loan", "Loans and deposits", [TITLE, "type|Type|text|r.data->>'type'", AMOUNT, "ends|Ends|date|r.due_on"], "r.status='active'", "r.due_on nulls last")]


def make(ctx, a, b):
    run = "r.status in ('released','in_progress')"
    late = rec(ctx, "work_order", f"{run} and r.due_on<current_date")
    good, bad = rec(ctx, "quality", "r.on_date between :a and :b", "sum(coalesce((r.data->>'passed')::numeric,0))", a=a, b=b), rec(ctx, "quality", "r.on_date between :a and :b", "sum(coalesce((r.data->>'rejected')::numeric,0))", a=a, b=b)
    return [kpi("plan", "Planned", rec(ctx, "plan", "r.status='planned'"), "/app/m/plan?status=planned", "calendar-range"), kpi("run", "Work orders running", rec(ctx, "work_order", run), "/app/m/work_order?status=released,in_progress", "factory"), kpi("late", "Behind schedule", late, "/app/m/work_order?status=released,in_progress", "alarm-clock", tone="bad" if late else None),
            kpi("made", "Units finished", rec(ctx, "work_order", "true", "sum((select sum((x->>'qty')::numeric) from jsonb_array_elements(coalesce(r.data->'receipts','[]')) x where (x->>'on')::date between :a and :b))", a=a, b=b), "/app/m/work_order?status=completed", "package-check", "qty"), kpi("wip", "Work in progress", mis.ledger(ctx, books.WIP, date.today()), "/app/reports?key=wip_register", "layers", "money"),
            kpi("rate", "Passed quality", round(good / (good + bad) * 100, 1) if good + bad else None, "/app/m/quality", "badge-check", "pct", hint=None if good + bad else "No checks in this period"), kpi("down", "Minutes lost", rec(ctx, "downtime", "r.on_date between :a and :b", "sum((r.data->>'minutes')::numeric)", a=a, b=b), "/app/m/downtime", "timer-off", "qty"),
            kpi("check", "Quality checks open", rec(ctx, "quality", "r.status='open'"), "/app/m/quality?status=open", "microscope")], [
        latest(ctx, "work_order", "Work orders", ["product|Product|text|p.name", "qty|To make|qty|r.qty", "got|Finished|qty|coalesce((r.data->>'received')::numeric,0)", "stage|Stage|text|r.data->>'stage'", DUE, STATE], "r.status in ('planned','released','in_progress')", "r.due_on nulls last", limit=12),
        bars("Work orders by status", tally(ctx, "work_order"), "/app/m/work_order"), months(ctx, "Units finished by month", "select (x->>'on')::date d, (x->>'qty')::numeric v from records r, jsonb_array_elements(coalesce(r.data->'receipts','[]')) x where r.company_id=:cid and r.kind='work_order'", "qty", "/app/m/work_order"),
        bars("Minutes lost by reason", tally(ctx, "downtime", "r.title", "r.on_date between :a and :b", "sum((r.data->>'minutes')::numeric)", a=a, b=b), "/app/m/downtime"), latest(ctx, "quality", "Latest quality checks", [TITLE, "product|Product|text|p.name", "ok|Passed|qty|r.data->>'passed'", "bad|Rejected|qty|r.data->>'rejected'", STATE]), latest(ctx, "plan", "Plan", ["product|Product|text|p.name", "qty|Quantity|qty|r.qty", DUE, STATE], "r.status='planned'", "r.due_on")]


def service(ctx, a, b):
    late = rec(ctx, "service_request", f"{OPEN} and r.due_on<current_date")
    return [kpi("open", "Open requests", rec(ctx, "service_request", "r.status in ('open','assigned')"), "/app/m/service_request?status=open,assigned", "wrench"), kpi("late", "Past the promised day", late, "/app/m/service_request?status=open,assigned", "alarm-clock", tone="bad" if late else None),
            kpi("jobs", "Jobs in progress", rec(ctx, "job_card", "r.status in ('estimated','approved','in_progress')"), "/app/m/job_card?status=estimated,approved,in_progress", "hammer"), kpi("bill", "Finished, not billed", rec(ctx, "job_card", "r.status='done'"), "/app/m/job_card?status=done", "receipt-text"), kpi("claims", "Warranty claims open", rec(ctx, "claim", "r.status='open'"), "/app/m/claim?status=open", "shield-alert"),
            kpi("amc", "Contracts running", rec(ctx, "amc", "r.status='active'"), "/app/m/amc?status=active", "calendar-check"), kpi("ending", "Contracts ending in 30 days", rec(ctx, "amc", "r.status='active' and r.due_on<=current_date+30"), "/app/m/amc?status=active", "hourglass"),
            kpi("income", "Service income", one(ctx, "select sum(subtotal) from sales_invoices where company_id=:cid and kind='service' and invoice_on between :a and :b", a=a, b=b), "/app/reports?key=service_income", "indian-rupee", "money")], [
        latest(ctx, "service_request", "Requests to handle", [TITLE, NAME, "pri|Priority|status|r.data->>'priority'", DUE, STATE], "r.status in ('open','assigned')", "r.due_on nulls last", limit=12), bars("Jobs by status", tally(ctx, "job_card"), "/app/m/job_card"),
        bars("Open jobs by technician", tally(ctx, "job_card", "u.name", "r.status not in ('invoiced','closed','cancelled')"), "/app/m/job_card"), latest(ctx, "amc_visit", "Maintenance visits due", [TITLE, NAME, WHO, DUE], "r.status='planned'", "r.due_on"),
        months(ctx, "Service income by month", "select invoice_on d, subtotal v from sales_invoices where company_id=:cid and kind='service'", link="/app/reports?key=service_income"), latest(ctx, "claim", "Warranty claims", [TITLE, NAME, "product|Product|text|p.name", STATE], "r.status in ('open','accepted')")]


def marketing(ctx, a, b):
    spent = rec(ctx, "spend", "r.on_date between :a and :b", "sum(r.amount)", a=a, b=b)
    leads = one(ctx, "select count(*) from leads where company_id=:cid and created_at::date between :a and :b", a=a, b=b)
    roi = q(ctx, """select r.id, r.title, r.data->>'channel' channel, r.amount budget, (select coalesce(sum(x.amount),0) from records x where x.kind='spend' and x.parent_id=r.id) spent,
        (select count(*) from leads l join lead_sources s on s.id=l.source_id where l.company_id=:cid and lower(s.name)=lower(coalesce(r.data->>'source',r.data->>'channel')) and l.created_at::date between r.on_date and coalesce(r.due_on,current_date)) leads,
        (select count(*) from leads l join lead_sources s on s.id=l.source_id where l.company_id=:cid and l.converted_at is not null and lower(s.name)=lower(coalesce(r.data->>'source',r.data->>'channel')) and l.created_at::date between r.on_date and coalesce(r.due_on,current_date)) won, r.status from records r where r.company_id=:cid and r.kind='campaign' order by r.id desc limit 10""")
    for r in roi:
        r["each"], r["link"] = round(float(r["spent"]) / r["leads"], 2) if r["leads"] else None, f"/app/doc/campaign/{r['id']}"
    return [kpi("leads", "New leads", leads, "/app/sales/leads", "user-plus"), kpi("spent", "Spent", spent, "/app/m/spend", "coins", "money"), kpi("each", "Cost of each lead", round(spent / leads, 2) if leads and spent else None, "/app/reports?key=campaign_result", "calculator", "money", hint="All leads of the period"), kpi("run", "Campaigns running", rec(ctx, "campaign", "r.status='running'"), "/app/m/campaign?status=running", "megaphone"),
            kpi("msg", "Messages to send", rec(ctx, "message", "r.status='queued'"), "/app/m/message?status=queued", "message-circle"), kpi("calls", "Calls made", rec(ctx, "call", "r.on_date between :a and :b", a=a, b=b), "/app/m/call", "phone"), kpi("market", "Marketplace orders to ship", rec(ctx, "market_order", "r.status in ('on_hold','ready')"), "/app/m/market_order?status=on_hold,ready", "store"), kpi("voice", "Orders by voice or message", rec(ctx, "voice_order", "r.status in ('needs_review','draft')"), "/app/m/voice_order", "mic")], [
        table("Campaign results", ["title|Campaign|text", "channel|Channel|text", "budget|Budget|money", "spent|Spent|money", "leads|Leads|qty", "won|Customers|qty", "each|Cost of a lead|money", "status|Status|status"], roi, "/app/m/campaign", True),
        bars("Leads by source", q(ctx, "select coalesce(s.name,'Not set') as label, count(*) as value from leads l left join lead_sources s on s.id=l.source_id where l.company_id=:cid and l.created_at::date between :a and :b group by 1 order by 2 desc limit 10", a=a, b=b), "/app/reports?key=lead_source"),
        bars("Calls by outcome", tally(ctx, "call", "initcap(replace(r.data->>'outcome','_',' '))", "r.on_date between :a and :b", a=a, b=b), "/app/m/call"), bars("Messages by status", tally(ctx, "message", "initcap(r.status)"), "/app/m/message"),
        latest(ctx, "voice_order", "Voice and message orders", [NAME, "how|Came by|status|r.data->>'channel'", STATE], "r.status in ('needs_review','draft','confirmed')"), bars("Marketplace sales", tally(ctx, "market_order", "r.data->>'marketplace'", "r.status in ('shipped','settled') and r.on_date between :a and :b", "sum(r.amount)", a=a, b=b), "/app/m/market_order", "money"),
        latest(ctx, "connector", "Channels", [TITLE, "where_|Platform|text|r.data->>'platform'", STATE])]


def audit(ctx, a, b):
    gaps = mis.checks(ctx)
    odd = lambda title, sql, link: dict(name=title, value=int(one(ctx, sql, a=a, b=b)), link=link)
    tests = [odd("Journals that do not balance", "select count(*) from (select e.id from journal_entries e join journal_lines l on l.entry_id=e.id where e.company_id=:cid group by 1 having abs(sum(l.debit)-sum(l.credit))>0.005) x", "/app/accounts/books"), odd("Orders released over the credit limit", "select count(*) from sales_orders where company_id=:cid and credit_override_by is not null and order_on between :a and :b", "/app/sales/orders"),
             odd("Entries dated before the day they were made by over 7 days", "select count(*) from journal_entries where company_id=:cid and entry_on<created_at::date-7 and entry_on between :a and :b", "/app/accounts/books"), odd("Customers without GSTIN billed over 50,000", "select count(distinct k.id) from sales_invoices i join customers k on k.id=i.customer_id where i.company_id=:cid and i.total>50000 and k.gstin is null and i.invoice_on between :a and :b", "/app/sales/customers"),
             odd("Supplier bills entered twice", "select count(*) from (select supplier_id, lower(invoice_no) from supplier_invoices where company_id=:cid and status<>'rejected' group by 1,2 having count(*)>1) x", "/app/accounts/payables"), odd("Negative stock", "select count(*) from stock_balances where company_id=:cid and on_hand<0", "/app/inventory/stock"), odd("Round-number expenses over 10,000", "select count(*) from records where company_id=:cid and kind='expense' and amount>=10000 and amount%1000=0 and on_date between :a and :b", "/app/m/expense")]
    A = m.AuditLog
    log = [dict(r._mapping) for r in ctx.db.execute(select(A.id, A.at, m.User.name, A.action, A.entity, A.entity_id).outerjoin(m.User, m.User.id == A.user_id).where(A.company_id == ctx.cid).order_by(A.id.desc()).limit(12))]
    for x in log:
        x["entity"] = x["entity"].replace("_", " ")
    return [kpi("find", "Remarks open", rec(ctx, "finding", "r.status='open'"), "/app/m/finding?status=open", "search-check"), kpi("answer", "Answered, to check", rec(ctx, "finding", "r.status='answered'"), "/app/m/finding?status=answered", "message-square"), kpi("gap", "Registers that differ from the books", sum(abs(g["gap"]) >= 1 for g in gaps), "/app/audit", "scale", tone="bad" if any(abs(g["gap"]) >= 1 for g in gaps) else "good"),
            kpi("odd", "Unusual entries", sum(t["value"] for t in tests), "/app/audit", "triangle-alert"), kpi("lock", "Periods locked", rec(ctx, "period", "r.status='locked'"), "/app/m/period", "lock"), kpi("change", "Changes recorded", one(ctx, "select count(*) from audit_logs where company_id=:cid and at::date between :a and :b", a=a, b=b), "/app/admin/audit", "history"),
            kpi("back", "Vouchers", rec(ctx, "voucher", "r.on_date between :a and :b", a=a, b=b), "/app/m/voucher", "notebook-pen"), kpi("hold", "Records to keep", rec(ctx, "legal_hold", "r.status='active'"), "/app/m/legal_hold", "archive")], [
        table("Registers against the books", ["name|Check|text", "register|Register|money", "books|Books|money", "gap|Difference|money"], gaps, wide=True), table("Unusual entries", ["name|Test|text", "value|Found|qty"], tests), latest(ctx, "finding", "Remarks", [TITLE, "area|Area|text|r.data->>'area'", "lv|Level|status|r.data->>'level'", DUE, STATE], "r.status in ('open','answered')", "r.due_on nulls last"),
        table("Latest changes", ["at|When|datetime", "name|Who|person", "action|Did|status", "entity|Record|text"], log, "/app/admin/audit"), bars("Changes by person", q(ctx, "select coalesce(u.name,'System') as label, count(*) as value from audit_logs a left join users u on u.id=a.user_id where a.company_id=:cid and a.at::date between :a and :b group by 1 order by 2 desc limit 8", a=a, b=b), "/app/admin/audit")]


def system(ctx, a, b):
    from .ops_api import health
    P = m.EmployeeProfile
    people = ctx.db.execute(select(func.count().filter(P.active), func.count().filter(~P.active)).where(P.company_id == ctx.cid)).one()
    roles = [dict(label=x, value=y) for x, y in ctx.db.execute(select(m.Role.name, func.count()).join(P, P.role_id == m.Role.id).where(P.company_id == ctx.cid, P.active).group_by(m.Role.name).order_by(func.count().desc()))]
    works = health(ctx)["items"]
    failed = one(ctx, "select count(*) from outbox_messages where company_id=:cid and status='failed'")
    last = q(ctx, "select on_date from records where company_id=:cid and kind='backup' order by on_date desc limit 1")
    return [kpi("users", "People with access", people[0], "/app/admin/users", "users"), kpi("off", "Waiting or switched off", people[1], "/app/admin/users?active=0", "user-x"), kpi("devices", "Signed-in devices", one(ctx, "select count(*) from sessions where company_id=:cid and revoked_at is null and expires_at>now()"), "/app/system/sessions", "monitor"), kpi("mail", "E-mails that failed", failed, "/app/system", "mail-x", tone="bad" if failed else None),
            kpi("rules", "Rules switched on", rec(ctx, "automation", "r.status='active'"), "/app/m/automation", "workflow"), kpi("links", "Outside services connected", rec(ctx, "integration", "r.status='connected'"), "/app/m/integration", "plug"), kpi("inc", "Incidents open", rec(ctx, "incident", "r.status='open'"), "/app/m/incident?status=open", "siren"),
            kpi("save", "Days since the last backup", (date.today() - last[0]["on_date"]).days if last else None, "/app/m/backup", "database-backup", tone="warn" if not last or (date.today() - last[0]["on_date"]).days > 7 else None, hint=None if last else "No backup recorded yet")], [
        table("What is running", ["name|Part|text", "state|State|status", "note|Details|text"], works, wide=True), bars("People by role", roles, "/app/admin/users"), latest(ctx, "integration", "Outside services", [TITLE, "why|For|text|r.data->>'purpose'", "ends|Access ends|date|r.due_on", STATE]),
        latest(ctx, "conflict", "Offline changes to sort out", [TITLE, WHO, STATE], "r.status='open'"), latest(ctx, "backup", "Backups", [TITLE, "type|Type|status|r.data->>'type'", "day|Date|date|r.on_date", STATE], order="r.on_date desc"), latest(ctx, "access_review", "Access reviews", [WHO, "say|Decision|status|r.data->>'decision'", STATE]), latest(ctx, "incident", "Incidents", [TITLE, "day|Date|date|r.on_date", STATE])]


BOARDS = {"hr": ("HR and payroll", "hr.view", hr, False), "performance": ("Employee performance", "perf.view", performance, True), "bank": ("Banking and treasury", "bank.view", bank, False), "make": ("Manufacturing", "make.view", make, True), "service": ("Workshop and service", "service.view", service, True),
          "marketing": ("Marketing and CRM", "marketing.view", marketing, True), "audit": ("Audit", "audit.view", audit, True), "system": ("System", "it.view", system, False)}


@api.get("/boards/{key}")
def board(key: str, period: str = "month", ctx: Ctx = need()):
    title, perm, fn, periods = BOARDS.get(key) or fail("Not found", 404)
    ctx.require(perm)
    a, b, _, _ = span(period)
    kpis, panels = fn(ctx, a, b)
    return dict(title=title, periods=periods, kpis=kpis, panels=panels, **{"from": a, "to": b})


@api.get("/registers")
def registers(ctx: Ctx = need()):
    """Every register this person may open, with how many records are still open. The menus and dashboards list them."""
    if ctx.supplier_id:
        return {"items": []}
    may = {k: s for k, s in REG.items() if ctx.can(s.view, s.edit) or s.own}
    open_ = dict(ctx.db.execute(select(R.kind, func.count()).where(R.company_id == ctx.cid, R.kind.in_(may), R.status.not_in({*DONE, "active"})).group_by(R.kind)).all())
    return {"items": [dict(key=k, many=s.many, one=s.one, area=s.area, icon=s.icon, help=s.help, mine=bool(s.own), full=ctx.can(s.view, s.edit), open=open_.get(k, 0) if ctx.can(s.view, s.edit) else 0) for k, s in may.items()]}
