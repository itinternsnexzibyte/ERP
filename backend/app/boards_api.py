"""Department dashboards added on top of the core ones. A board is a row of figures and some panels; each links to the records behind it."""
from datetime import date

from fastapi import APIRouter, Request
from sqlalchemy import func, select

from . import auditor, crm, factory, mis, models as m, perf, treasury, workshop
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
    t, M = "r.on_date=current_date", "/app/m"
    staff, here, wait = rec(ctx, "employee", "r.status='active'"), rec(ctx, "attendance", f"{t} and r.status<>'rejected'"), rec(ctx, "attendance", "r.status='pending'")
    field = rec(ctx, "attendance", f"{t} and r.data->>'place'='field' and r.status<>'rejected'")
    off = rec(ctx, "leave", "r.status='approved' and current_date between r.on_date and r.due_on")
    new = rec(ctx, "employee", "r.on_date>=date_trunc('month',current_date) and r.on_date<=current_date")
    late = rec(ctx, "attendance", f"{t} and r.data->>'flag' like '%Late by%'")
    noout = rec(ctx, "attendance", "r.status='pending' and r.on_date<current_date and r.data->>'in_at' is not null and r.data->>'out_at' is null")
    fixes = rec(ctx, "attendance", "r.status='pending' and (r.data->>'fix_in' is not null or r.data->>'fix_out' is not null)")
    weak = rec(ctx, "attendance", "r.on_date>current_date-7 and r.data->>'flag' like '%Weak location%'")
    pay = q(ctx, "select r.id, r.title, r.status, r.amount, jsonb_array_length(coalesce(r.data->'lines','[]')) people from records r where r.company_id=:cid and r.kind='payroll' and r.status not in ('rejected','cancelled') order by r.on_date desc limit 1")
    last = pay[0] if pay else None
    law = q(ctx, "select coalesce(sum((l->>'pf')::numeric+(l->>'pf_employer')::numeric),0) pf, coalesce(sum((l->>'esi')::numeric+(l->>'esi_employer')::numeric),0) esi, coalesce(sum((l->>'pt')::numeric),0) pt, coalesce(sum((l->>'tds')::numeric),0) tds from records r, jsonb_array_elements(r.data->'lines') l where r.id=:i", i=last["id"])[0] if last else dict(pf=0, esi=0, pt=0, tds=0)
    count = lambda kind, st: rec(ctx, kind, f"r.status in ({','.join(repr(x) for x in st.split())})")
    hold = lambda label, n, link, tone=None: dict(label=label, value=float(n or 0), link=link)
    return [kpi("staff", "Employees", staff, f"{M}/employee?status=active", "users", hint=f"{new:.0f} joined this month"), kpi("here", "At work today", here, f"{M}/attendance", "user-check", hint=f"{field:.0f} in the field"), kpi("leave", "On leave today", off, f"{M}/leave?status=approved", "palmtree"),
            kpi("absent", "Not marked today", max(staff - here - off, 0), "/app/hr/week", "user-x", tone="warn" if staff > here + off else None), kpi("late", "Late today", late, f"{M}/attendance", "alarm-clock", tone="warn" if late else None),
            kpi("wait", "Attendance to approve", wait, f"{M}/attendance?status=pending", "clock-alert", tone="bad" if wait else None, hint=f"Due before {int(ctx.setting('attendance_hour'))}:00"), kpi("fix", "Corrections asked", fixes, f"{M}/attendance?status=pending", "history", tone="warn" if fixes else None),
            kpi("noout", "Out time missing", noout, f"{M}/attendance?status=pending", "triangle-alert", tone="warn" if noout else None), kpi("leaves", "Leave to decide", count("leave", "pending_approval"), f"{M}/leave?status=pending_approval", "calendar-clock"),
            kpi("hiring", "Open positions", rec(ctx, "opening", "r.status='open'", "sum(coalesce((r.data->>'places')::numeric,1))"), f"{M}/opening?status=open", "briefcase"), kpi("out", "Left this year", rec(ctx, "employee", "r.status='exited' and r.data->>'last_day_on'>=to_char(date_trunc('year',current_date),'YYYY-MM-DD')"), f"{M}/employee?status=exited", "user-x"),
            kpi("pay", "Net pay this year", rec(ctx, "payroll", "r.status in ('approved','paid') and r.on_date>=date_trunc('year',current_date)", "sum(r.amount)"), f"{M}/payroll", "indian-rupee", "money")], [
        bars("Payroll" + (f": {last['title'].replace('Payroll ', '')}, {last['status'].replace('_', ' ')}" if last else ""), [dict(label=l, value=float(v or 0)) for l, v in (("Net pay", last["amount"]), ("PF with the company's part", law["pf"]), ("ESI with the company's part", law["esi"]), ("Professional tax", law["pt"]), ("TDS", law["tds"]))] if last else [], f"/app/doc/payroll/{last['id']}" if last else f"{M}/payroll", "money"),
        table("Waiting in payroll", ["label|What|text", "value|How many|qty"], [hold("Payrolls to finish", count("payroll", "draft rejected"), f"{M}/payroll?status=draft,rejected"), hold("Payrolls waiting for approval", count("payroll", "pending_approval"), f"{M}/payroll?status=pending_approval"), hold("Payrolls approved, not paid", count("payroll", "approved"), f"{M}/payroll?status=approved"), hold("Additions and deductions to approve", count("pay_item", "pending_approval"), f"{M}/pay_item?status=pending_approval"), hold("Advances running", count("staff_loan", "running"), f"{M}/staff_loan?status=running"), hold("Payslips given this year", rec(ctx, "payslip", "r.on_date>=date_trunc('year',current_date)"), f"{M}/payslip")]),
        bars("Employees by department", tally(ctx, "employee", "r.data->>'department'", "r.status='active'"), f"{M}/employee"),
        latest(ctx, "employee", "New joiners", [TITLE, "department|Department|text|r.data->>'department'", "joined|Joined|date|r.on_date"], "r.status='active' and r.on_date>current_date-60", "r.on_date desc"),
        latest(ctx, "attendance", "Marked today", [WHO, "place|Where|status|r.data->>'place'", "came|In|text|r.data->>'in_at'", "went|Out|text|r.data->>'out_at'", "flag|Note|text|r.data->>'flag'", STATE], t, "r.id", limit=30),
        latest(ctx, "attendance", f"Late, incomplete or unsure, last 7 days ({weak:.0f} weak locations)", [WHO, "day|Day|date|r.on_date", "flag|Note|text|coalesce(r.data->>'flag','No out time')", STATE], "r.on_date>current_date-7 and (r.data->>'flag' is not null or (r.on_date<current_date and r.data->>'out_at' is null))", "r.on_date desc", limit=10),
        latest(ctx, "leave", "Leave coming up", [WHO, "type|Type|status|r.data->>'type'", "a|From|date|r.on_date", "b|To|date|r.due_on", STATE], "r.due_on>=current_date and " + LIVE, "r.on_date"),
        bars("Leave requests this year", tally(ctx, "leave", where="r.on_date>=date_trunc('year',current_date) and r.status<>'draft'"), f"{M}/leave"),
        table("Shifts this week", ["label|Shift|text", "value|Planned days|qty", "people|People|qty"], q(ctx, "select s.title as label, count(*) as value, count(distinct r.user_id) people from records r join records s on s.id=r.parent_id where r.company_id=:cid and r.kind='roster' and r.status='active' and r.on_date>=date_trunc('week',current_date) and r.on_date<date_trunc('week',current_date)+interval '7 days' group by 1 order by 1"), "/app/hr/week"),
        bars("Candidates by stage", tally(ctx, "candidate"), f"{M}/candidate"),
        latest(ctx, "interview", "Interviews planned", [TITLE, "day|On|date|r.on_date", WHO], "r.status='planned'", "r.on_date nulls last"), latest(ctx, "offer", "Offers waiting for an answer", [TITLE, "until|Until|date|r.due_on", STATE], "r.status in ('draft','sent')", "r.due_on nulls last"),
        table("Joining and leaving tasks", ["label|Employee|text", "done|Done|qty", "value|All|qty", "next|Next due|date"], [x | {"link": f"/app/doc/employee/{x['id']}"} for x in q(ctx, "select e.id, e.title as label, count(*) filter (where r.status='done') done, count(*) as value, min(r.due_on) filter (where r.status='open') as next from records r join records e on e.id=r.parent_id where r.company_id=:cid and r.kind='onboarding' group by e.id, e.title having bool_or(r.status='open') order by 5 nulls last limit 10")], f"{M}/onboarding?status=open"),
        bars("Assets", tally(ctx, "asset"), f"{M}/asset"), latest(ctx, "asset", "With people who left", [TITLE, WHO, STATE], "r.status='assigned' and exists (select 1 from records e where e.company_id=r.company_id and e.kind='employee' and e.status='exited' and e.user_id=r.user_id)"),
        latest(ctx, "asset_care", "Maintenance due", [TITLE, DUE], "r.status='planned' and r.due_on<=current_date+30", "r.due_on"), latest(ctx, "asset", "Warranty or insurance ends soon", [TITLE, DUE], "r.status<>'disposed' and r.due_on between current_date and current_date+60", "r.due_on"),
        months(ctx, "Net pay by month", "select r.on_date d, r.amount v from records r where r.company_id=:cid and r.kind='payroll' and r.status in ('approved','paid')", link=f"{M}/payroll"),
        latest(ctx, "staff_doc", "Documents that end soon", [TITLE, DUE], "r.due_on<=current_date+60", "r.due_on"), latest(ctx, "holiday", "Next holidays", [TITLE, "day|Date|date|r.on_date"], "r.on_date>=current_date and r.status='active'", "r.on_date")]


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


BOARDS = {"hr": ("HR and payroll", "hr.view", hr, False), "performance": ("Employee performance", "perf.view", perf.performance, True), "bank": ("Banking and treasury", "bank.view", treasury.board, True), "make": ("Manufacturing", "make.view", factory.board, True), "service": ("Workshop and service", "service.view", workshop.board, True),
          "marketing": ("Marketing and CRM", "marketing.view", crm.board, True), "audit": ("Audit", "audit.view", auditor.board, True), "system": ("System", "it.view", system, False)}


FILTERS = {"performance": perf.options, "bank": treasury.options, "make": factory.options, "marketing": crm.options, "audit": auditor.options}


@api.get("/boards/{key}")
def board(key: str, request: Request, period: str = "month", ctx: Ctx = need()):
    title, perm, fn, periods = BOARDS.get(key) or fail("Not found", 404)
    ctx.require(perm)
    a, b, _, _ = span(period)
    s, extra, offered = request.query_params, (), None
    if s.get("from") and s.get("to"):
        try:
            a, b = date.fromisoformat(s["from"]), date.fromisoformat(s["to"])
        except ValueError:
            fail("Choose two dates.")
        a <= b or fail("The first day is after the last.")
    if key in FILTERS:
        offered, chosen = FILTERS[key](ctx), {}
        for f in offered:
            if v := s.get(f["key"]):
                chosen[f["key"]] = next((o["value"] for o in f["options"] if str(o["value"]) == v), None) or fail("Choose a filter from the list.")
        extra = (chosen,)
    a, b = ctx.window(a, b)
    kpis, panels = fn(ctx, a, b, *extra)
    return dict(title=title, periods=periods, filters=offered or [], kpis=kpis, panels=panels, **{"from": a, "to": b})


@api.get("/registers")
def registers(ctx: Ctx = need()):
    """Every register this person may open, with how many records are still open. The menus and dashboards list them."""
    if ctx.supplier_id:
        return {"items": []}
    may = {k: s for k, s in REG.items() if ctx.can(s.view, s.edit) or s.own}
    open_ = dict(ctx.db.execute(select(R.kind, func.count()).where(R.company_id == ctx.cid, R.kind.in_(may), R.status.not_in({*DONE, "active"})).group_by(R.kind)).all())
    return {"items": [dict(key=k, many=s.many, one=s.one, area=s.area, icon=s.icon, help=s.help, mine=bool(s.own), full=ctx.can(s.view, s.edit), open=open_.get(k, 0) if ctx.can(s.view, s.edit) else 0) for k, s in may.items()]}
