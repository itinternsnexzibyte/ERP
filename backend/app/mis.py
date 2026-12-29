"""The owner's daily figures: thirty indicators from posted records, and the alerts that need attention."""
import re
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import delete, func, select, text
from sqlalchemy.dialects.postgresql import insert

from . import models as m
from .books import ACC_SQL
from .core import Ctx, fail, now, notify
from .engine import R, find, make

IST = timezone(timedelta(hours=5, minutes=30))
SEG = "coalesce(c.name,'No segment') segment, coalesce(sum(x.qty) filter (where u.code='MTR'),0) metres, coalesce(sum(x.qty) filter (where u.code<>'MTR'),0) numbers"
PJ = "join products p on p.id=x.product_id join product_units u on u.id=p.unit_id left join product_categories c on c.id=p.category_id"
LIVE_BILL = "v.status in ('posted','part_paid','paid')"
AGES = [("Up to 7 days", 0, 7), ("8 to 15", 8, 15), ("16 to 30", 16, 30), ("31 to 45", 31, 45), ("46 to 60", 46, 60), ("61 to 90", 61, 90), ("91 to 120", 91, 120), ("121 to 180", 121, 180), ("Over 180", 181, 99999)]


def q(ctx, sql, **kw):
    return [dict(r._mapping) for r in ctx.db.execute(text(sql), {"cid": ctx.cid, **kw})]


def one(ctx, sql, **kw):
    return float(ctx.db.scalar(text(sql), {"cid": ctx.cid, **kw}) or 0)


def balance(ctx, group, until, before=False):
    return one(ctx, f"with {ACC_SQL} select sum(l.debit-l.credit) from journal_lines l join journal_entries e on e.id=l.entry_id join acc on acc.name=l.account where e.company_id=:cid and acc.grp=:g and e.entry_on{'<' if before else '<='}:d", g=group, d=until)


def ledger(ctx, account, until, before=False):
    return one(ctx, f"select sum(l.debit-l.credit) from journal_lines l join journal_entries e on e.id=l.entry_id where e.company_id=:cid and l.account=:a and e.entry_on{'<' if before else '<='}:d", a=account, d=until)


def stock_on(ctx, until, before=False):
    return q(ctx, f"select {SEG}, coalesce(sum(x.value),0) as value from stock_ledger x {PJ} where x.company_id=:cid and x.bucket in ('good','transit') and (x.at at time zone 'Asia/Kolkata')::date{'<' if before else '<='}:d group by 1 having abs(sum(x.qty))>0 or abs(sum(x.value))>0 order by 4 desc", d=until)


def sold(ctx, a, b, extra=""):
    return q(ctx, f"select {SEG}, coalesce(sum(x.amount),0) as value from sales_invoice_items x join sales_invoices i on i.id=x.invoice_id join customers k on k.id=i.customer_id join companies co on co.id=i.company_id {PJ} where i.company_id=:cid and i.invoice_on between :a and :b {extra} group by 1"
                  f" union all select 'Service and other', 0, 0, sum(i.subtotal) from sales_invoices i join customers k on k.id=i.customer_id join companies co on co.id=i.company_id where i.company_id=:cid and i.kind='service' and i.invoice_on between :a and :b {extra} having sum(i.subtotal)>0 order by 4 desc", a=a, b=b)


def bought(ctx, day, extra=""):
    return q(ctx, f"select {SEG}, coalesce(sum(x.amount),0) as value from supplier_invoice_items x join supplier_invoices v on v.id=x.invoice_id join suppliers s on s.id=v.supplier_id join companies co on co.id=v.company_id {PJ} where v.company_id=:cid and v.invoice_on=:d and {LIVE_BILL} {extra} group by 1 order by 4 desc", d=day)


def paid_as(ctx, day, buying=False):
    """How the day's bills were settled on the day itself. What was not settled is credit."""
    if buying:
        total = one(ctx, f"select sum(v.total) from supplier_invoices v where v.company_id=:cid and v.invoice_on=:d and {LIVE_BILL}", d=day)
        got = q(ctx, "select p.method, sum(p.amount) amount from supplier_payments p join supplier_invoices v on v.id=p.invoice_id where p.company_id=:cid and v.invoice_on=:d and p.paid_on=:d group by 1", d=day)
    else:
        total = one(ctx, "select sum(total) from sales_invoices where company_id=:cid and kind<>'debit_note' and invoice_on=:d", d=day)
        got = q(ctx, "select r.method, sum(a.amount) amount from receipt_allocations a join receipts r on r.id=a.receipt_id join sales_invoices i on i.id=a.invoice_id where r.company_id=:cid and r.status='posted' and i.invoice_on=:d and r.received_on=:d group by 1", d=day)
    by = {g["method"]: float(g["amount"]) for g in got}
    cash, card = by.get("cash", 0), by.get("upi", 0) + by.get("card", 0)
    return total, cash, card, total - cash - card


def ageing(ctx, buying=False, basis="invoice_on"):
    if buying:
        rows = q(ctx, f"select current_date - v.{basis} age, sum(v.total-v.paid-v.debited) owed from supplier_invoices v where v.company_id=:cid and v.status in ('posted','part_paid') group by 1")
    else:
        rows = q(ctx, f"select current_date - i.{basis} age, sum(i.total-i.paid-i.credited) owed from sales_invoices i where i.company_id=:cid and i.total>i.paid+i.credited group by 1")
    return [dict(name=n, value=float(sum(r["owed"] for r in rows if (a <= (r["age"] or 0) <= b) or (a == 0 and (r["age"] or 0) < 0)))) for n, a, b in AGES]


def margin(ctx, a, b):
    """Sales less the average cost of the goods that left. Lines not dispatched yet have no cost and are counted apart."""
    return q(ctx, f"""with cost as (select di.order_item_id, d.invoice_id, sum(di.cost) cost from dispatch_items di join dispatch_records d on d.id=di.dispatch_id group by 1,2)
        select coalesce(c.name,'No segment') segment, coalesce(sum(x.amount) filter (where k.cost is not null),0) sales, coalesce(sum(k.cost),0) cost, coalesce(sum(x.amount) filter (where k.cost is not null),0)-coalesce(sum(k.cost),0) as value, coalesce(sum(x.amount) filter (where k.cost is null),0) uncosted
        from sales_invoice_items x join sales_invoices i on i.id=x.invoice_id {PJ} left join cost k on k.order_item_id=x.order_item_id and k.invoice_id=i.id where i.company_id=:cid and i.invoice_on between :a and :b group by 1 order by 4 desc""", a=a, b=b)


def year_start(d):
    return date(d.year if d.month >= 4 else d.year - 1, 4, 1)


SEGMENT = [("segment", "Segment", "text"), ("metres", "Metres", "qty"), ("numbers", "Numbers", "qty"), ("value", "Value", "money")]
NAMED = [("name", "Name", "text"), ("value", "Amount", "money")]


def day_figures(ctx, day=None):
    """All thirty indicators for one day. A figure that cannot be worked out says so; it is never a silent zero."""
    today = datetime.now(IST).date()
    day = day or today
    if day > today:
        fail("Choose today or an earlier day.")
    d = day.isoformat()
    on, out = f"&from={d}&to={d}", []

    def put(no, label, value, kind="money", rows=None, cols=None, link=None, pending=None, note=None):
        out.append(dict(no=no, label=label, value=None if pending else value, kind=kind, rows=rows or [], columns=[dict(key=k, label=l, kind=t) for k, l, t in cols or []], link=link, pending=pending, note=note))
    val = lambda rows: float(sum(r["value"] or 0 for r in rows))
    seg = lambda no, label, rows, link: put(no, label, val(rows), "money", rows, SEGMENT, link)
    seg("1", "Opening stock", stock_on(ctx, day, True), "/app/inventory/stock")
    seg("2", "IGST purchases", bought(ctx, day, "and s.state_code<>co.state_code"), "/app/accounts/payables?x=1" + on)
    seg("3", "Local purchases", bought(ctx, day, "and s.state_code=co.state_code"), "/app/accounts/payables?x=1" + on)
    seg("4", "IGST sales", sold(ctx, day, day, "and k.state_code<>co.state_code"), "/app/accounts/invoices?x=1" + on)
    seg("5", "Local sales", sold(ctx, day, day, "and k.state_code=co.state_code"), "/app/accounts/invoices?x=1" + on)
    seg("6", "Closing stock", stock_on(ctx, day), "/app/inventory/stock")
    put("7", "Opening cash", balance(ctx, "cash", day, True), link=f"/app/reports?key=cash_book&from={d}&to={d}")
    put("8", "Debtors, opening", ledger(ctx, "Receivables", day, True), link="/app/accounts/receivables")
    put("9", "Debtors, closing", ledger(ctx, "Receivables", day), link="/app/accounts/receivables")
    put("10", "Creditors, opening", -ledger(ctx, "Payables", day, True), link="/app/accounts/payables")
    put("11", "Creditors, closing", -ledger(ctx, "Payables", day), link="/app/accounts/payables")
    total, cash, card, credit = paid_as(ctx, day)
    for no, label, v in (("12", "Credit sales", credit), ("13", "Cash sales", cash), ("14", "UPI and card sales", card)):
        put(no, label, v, link="/app/accounts/invoices?x=1" + on, note="With GST")
    seg("14.a", "Sales by segment", sold(ctx, day, day), f"/app/reports?key=product_sales{on}")
    total, cash, card, credit = paid_as(ctx, day, True)
    for no, label, v in (("14 (2)", "Credit purchases", credit), ("15", "Cash purchases", cash), ("16", "UPI and card purchases", card)):
        put(no, label, v, link="/app/accounts/payables?x=1" + on, note="With GST")
    seg("16.a", "Purchases by segment", bought(ctx, day), f"/app/accounts/payables?x=1{on}")
    old = "Kept from the day this report began; not recorded for this day." if day != today else None
    for no, label, buying, link in (("17", "Debtors by age", False, "/app/accounts/receivables"), ("18", "Creditors by age", True, "/app/accounts/payables")):
        rows = [] if old else ageing(ctx, buying)
        put(no, label, val(rows), rows=rows, cols=[("name", "Age from the bill date", "text"), ("value", "Owed", "money")], link=link, pending=old)
    banks = q(ctx, f"with {ACC_SQL} select l.account as name, sum(l.debit-l.credit) as value from journal_lines l join journal_entries e on e.id=l.entry_id join acc on acc.name=l.account where e.company_id=:cid and acc.grp='bank' and e.entry_on<=:d group by 1 order by 2 desc", d=day)
    put("19", "Bank balances", val(banks), rows=banks, cols=NAMED, link=f"/app/reports?key=bank_book{on}")
    staff = one(ctx, "select count(*) from records where company_id=:cid and kind='employee' and status='active'")
    marks = q(ctx, "select u.name, r.status, r.data->>'place' place, r.data->>'in_at' in_at from records r join users u on u.id=r.user_id where r.company_id=:cid and r.kind='attendance' and r.on_date=:d and r.status<>'rejected' order by 1", d=day)
    waiting = sum(x["status"] == "pending" for x in marks)
    put("20", "Employees working and absent", len(marks), "number", marks, [("name", "Employee", "person"), ("place", "Where", "status"), ("in_at", "In", "text"), ("status", "Status", "status")], f"/app/m/attendance?x=1{on}", None if staff else "Add employees first.", f"{max(int(staff) - len(marks), 0)} absent of {int(staff)}" + (f", {waiting} waiting for approval" if waiting else ""))
    people = q(ctx, "select u.name, sum(i.subtotal) as value from sales_invoices i join users u on u.id=i.owner_id where i.company_id=:cid and i.kind<>'debit_note' and i.invoice_on=:d group by 1 order by 2 desc", d=day)
    whole = val(people)
    for p in people:
        p["share"] = round(float(p["value"]) / whole * 100, 1) if whole else 0
    put("21", "Share of the day's sales by employee", whole, rows=people, cols=[("name", "Employee", "person"), ("value", "Sales", "money"), ("share", "Share", "pct")], link=f"/app/reports?key=salesperson_sales{on}")
    pay = q(ctx, "select s.name, coalesce(v.due_on,v.invoice_on) due, v.total-v.paid-v.debited as value from supplier_invoices v join suppliers s on s.id=v.supplier_id where v.company_id=:cid and v.status in ('posted','part_paid') and coalesce(v.due_on,v.invoice_on)<=:e union all select title, due_on, amount from records where company_id=:cid and kind='commitment' and status='planned' and data->>'direction'='to_pay' and due_on<=:e order by 2", e=day + timedelta(days=45))
    due_cols = [("due", "Due", "date"), ("name", "Name", "text"), ("value", "Amount", "money")]
    put("22", "To pay in the next 45 days", val(pay), rows=pay[:60], cols=due_cols, link="/app/m/commitment", note="Includes what is already late")
    get = q(ctx, "select k.name, i.due_on due, i.total-i.paid-i.credited as value from sales_invoices i join customers k on k.id=i.customer_id where i.company_id=:cid and i.total>i.paid+i.credited and i.due_on<=:e union all select title, due_on, amount from records where company_id=:cid and kind='commitment' and status='planned' and data->>'direction'='to_receive' and due_on<=:e order by 2", e=day + timedelta(days=30))
    put("23", "To collect in the next 30 days", val(get), rows=get[:60], cols=due_cols, link="/app/sales/collections", note="Includes what is already late")
    mcols = [("segment", "Segment", "text"), ("sales", "Sales", "money"), ("cost", "Cost", "money"), ("value", "Margin", "money")]
    for no, label, a in (("24", "Margin today by segment", day), ("25", "Margin this month", day.replace(day=1))):
        rows = margin(ctx, a, day)
        un = float(sum(r["uncosted"] for r in rows))
        costed = any(r["sales"] for r in rows)
        put(no, label, val(rows), rows=rows, cols=mcols, link=f"/app/reports?key=product_sales&from={a}&to={d}", pending="Not calculated: the goods have not been dispatched, so there is no cost yet." if un and not costed else None, note=f"₹{un:,.0f} of sales not dispatched yet is left out" if un and costed else "Before overheads")
    spent = lambda a, b: q(ctx, f"with {ACC_SQL} select l.account as name, sum(l.debit-l.credit) as value from journal_lines l join journal_entries e on e.id=l.entry_id join acc on acc.name=l.account where e.company_id=:cid and acc.grp='expense' and e.entry_on between :a and :b group by 1 order by 2 desc", a=a, b=b)
    first = day.replace(day=1)
    rows, before = spent(first, day), val(spent(first, day - timedelta(days=1))) if day > first else 0
    put("26", "Expenses this month", val(rows), rows=rows, cols=NAMED, link=f"/app/reports?key=expense_summary&from={first}&to={d}", note=f"₹{before:,.0f} at the start of the day")
    for no, label, how in (("27", "Bank receipts", "<>"), ("28", "Cash receipts", "=")):
        s = lambda a: one(ctx, f"select sum(amount) from receipts where company_id=:cid and status='posted' and method{how}'cash' and received_on between :a and :b", a=a, b=day)
        put(no, f"{label}, month and year", s(first), rows=[dict(name="This month", value=s(first)), dict(name="This financial year", value=s(year_start(day)))], cols=NAMED, link=f"/app/accounts/receipts?from={first}&to={d}")
    put("29", "Pending sales orders", one(ctx, "select sum((i.qty-i.dispatched)*i.amount/nullif(i.qty,0)) from sales_order_items i join sales_orders o on o.id=i.order_id where o.company_id=:cid and o.status in ('confirmed','processing')"), link="/app/sales/orders?open=1", note="Before GST, as it stands now")
    put("30", "Pending purchase orders", one(ctx, "select sum(greatest(i.qty-i.received,0)*i.amount/nullif(i.qty,0)) from purchase_order_items i join purchase_orders o on o.id=i.po_id where o.company_id=:cid and o.status in ('sent','clarification','confirmed','partially_received')"), link="/app/purchase/orders", note="Before GST, as it stands now")
    return dict(company=ctx.company.name, day=d, made_at=now().isoformat(), items=out, checks=checks(ctx))


def checks(ctx):
    """Do the registers and the books say the same? Any gap is shown, not hidden."""
    t = date.today()
    pairs = [("Customers' open bills and the Receivables account", one(ctx, "select sum(total-paid-credited) from sales_invoices where company_id=:cid"), ledger(ctx, "Receivables", t) - one(ctx, "select sum(l.debit-l.credit) from journal_lines l join journal_entries e on e.id=l.entry_id where e.company_id=:cid and l.account='Receivables' and e.ref_type in ('market_order','market_return','market_settlement','voucher')")),
             ("Suppliers' open bills and the Payables account", one(ctx, "select sum(total-paid-debited) from supplier_invoices where company_id=:cid and status in ('posted','part_paid','paid')"), -ledger(ctx, "Payables", t) + one(ctx, "select sum(l.debit-l.credit) from journal_lines l join journal_entries e on e.id=l.entry_id where e.company_id=:cid and l.account='Payables' and e.ref_type='voucher'")),
             ("Stock balances and the stock ledger", one(ctx, "select sum(value) from stock_balances where company_id=:cid"), one(ctx, "select sum(value) from stock_ledger where company_id=:cid and bucket='good'"))]
    return [dict(name=n, register=round(a, 2), books=round(b, 2), gap=round(a - b, 2)) for n, a, b in pairs]


def plain(o):
    if isinstance(o, dict):
        return {k: plain(v) for k, v in o.items()}
    if isinstance(o, list):
        return [plain(v) for v in o]
    return o.isoformat() if isinstance(o, date) else float(o) if hasattr(o, "quantize") else o


def keep_day(ctx, day):
    """Store the day as it stood. The same day can be read again later, exactly as it was."""
    X, data = m.DayReport, plain(day_figures(ctx, day))
    ctx.db.execute(insert(X).values(company_id=ctx.cid, on_day=day, made_at=now(), data=data).on_conflict_do_update(index_elements=["company_id", "on_day"], set_={"data": data, "made_at": now()}))
    return data


def for_day(ctx, day):
    kept = ctx.db.scalar(select(m.DayReport).where(m.DayReport.company_id == ctx.cid, m.DayReport.on_day == day)) if day != datetime.now(IST).date() else None
    return {**kept.data, "kept": True} if kept else day_figures(ctx, day)


def my_companies(ctx):
    """The other companies where this person is also allowed to see the owner's page."""
    P, X = m.EmployeeProfile, m.Permission
    ids = ctx.db.scalars(select(P.company_id).join(m.RolePermission, m.RolePermission.role_id == P.role_id).join(X, X.id == m.RolePermission.permission_id).join(m.Company, m.Company.id == P.company_id).where(P.user_id == ctx.uid, P.active, m.Company.active, X.key == "owner.dashboard").order_by(P.company_id)).all()
    return list(dict.fromkeys(ids))


def all_companies(ctx, day):
    out = []
    for cid in my_companies(ctx):
        c = Ctx(ctx.db, ctx.user, ctx.db.get(m.Company, cid), ctx.profile, ctx.role, ctx.perms)
        out.append(for_day(c, day))
    ctx.db.info["company_id"] = ctx.cid
    return dict(day=day.isoformat(), companies=[dict(name=o["company"]) for o in out], items=[dict(no=i["no"], label=i["label"], kind=i["kind"], each=[o["items"][n]["value"] for o in out], value=sum(o["items"][n]["value"] or 0 for o in out)) for n, i in enumerate(out[0]["items"])] if out else [])


# ---------------------------------------------------------------- alerts and daily work, called by the background job
def raise_alert(ctx, key, title, about="", level="warning", link=None):
    if ctx.db.scalar(select(R.id).where(R.company_id == ctx.cid, R.kind == "alert", R.dedupe == key)):
        return
    make(ctx, "alert", title=title[:300], about=about, level=level, link=link, dedupe_on=key)
    notify(ctx, title, about, link, "bad" if level == "critical" else "warn", users=owners(ctx))


def owners(ctx):
    P = m.EmployeeProfile
    return ctx.db.scalars(select(P.user_id).join(m.Role, m.Role.id == P.role_id).where(P.company_id == ctx.cid, P.active, m.Role.key == "owner")).all()


def watch(ctx):
    t, week = date.today(), f"{date.today():%G-%V}"
    block = int(ctx.setting("credit_block_days") or 0)
    if block:
        for r in q(ctx, "select k.id, k.name, sum(i.total-i.paid-i.credited) owed from sales_invoices i join customers k on k.id=i.customer_id where i.company_id=:cid and i.total>i.paid+i.credited and i.invoice_on<current_date-:n group by 1,2", n=block):
            raise_alert(ctx, f"late:{r['id']}:{week}", f"{r['name']} is past {block} days", f"₹{float(r['owed']):,.0f} is blocked for new orders.", "critical", f"/app/sales/customers/{r['id']}")
    win = int(ctx.setting("cash_discount_days") or 0)
    for r in q(ctx, "select i.id, i.no, k.name from sales_invoices i join customers k on k.id=i.customer_id where i.company_id=:cid and i.kind='goods' and i.total>i.paid+i.credited and i.invoice_on=current_date-:n", n=max(win - 2, 0)) if win > 2 else []:
        raise_alert(ctx, f"discount:{r['id']}", f"Cash discount ends in 2 days: {r['name']}", r["no"], "info", f"/app/doc/invoice/{r['id']}")
    for r in q(ctx, "select b.product_id, w.name wh, p.name, b.on_hand from stock_balances b join products p on p.id=b.product_id join warehouses w on w.id=b.warehouse_id where b.company_id=:cid and b.on_hand<0"):
        raise_alert(ctx, f"negative:{r['product_id']}:{t}", f"Negative stock: {r['name']}", r["wh"], "critical", f"/app/inventory/products/{r['product_id']}")
    n = one(ctx, "select count(*) from records where company_id=:cid and kind='bank_txn' and status in ('unmatched','suggested') and on_date<current_date-7")
    if n:
        raise_alert(ctx, f"bank:{week}", f"{n:.0f} bank lines not matched for over a week", "", "warning", "/app/m/bank_txn?status=unmatched,suggested")
    for x in find(ctx, "commitment", R.status == "planned", R.due_on < t):
        raise_alert(ctx, f"commit:{x.id}", f"Payment date passed: {x.title}", f"₹{x.amount:,.0f}, planned for {x.due_on:%d %b}", "warning", f"/app/doc/commitment/{x.id}")
    for x in [*find(ctx, "einvoice", R.status == "failed"), *find(ctx, "eway", R.status == "failed"), *find(ctx, "integration", R.status == "failed"), *find(ctx, "connector", R.status == "failed"), *find(ctx, "backup", R.status == "failed")]:
        raise_alert(ctx, f"fail:{x.id}", f"{x.title or x.no} failed", "", "critical", f"/app/doc/{x.kind}/{x.id}")
    rows = margin(ctx, t, t)
    sales, got = sum(float(r["sales"]) for r in rows), sum(float(r["value"]) for r in rows)
    if sales and got / sales * 100 < float(ctx.setting("low_margin_pct")):
        raise_alert(ctx, f"margin:{t}", f"Today's margin is {got / sales * 100:.1f}%", "Below the limit in Settings.", "warning", "/app/reports?key=product_sales")


REMIND = {"service_request", "amc_visit", "compliance", "ticket", "onboarding", "asset_care", "work_order", "finding", "dispute", "commitment", "contract", "candidate", "supplier_claim"}


def daily(ctx):
    """Registers' own reminders and automatic steps. Safe to run every minute: each action happens once."""
    from . import flows, workflow
    from .core import set_status
    from .engine import DONE, REG
    t, clock = datetime.now(IST).date(), datetime.now(IST)
    watch(ctx)
    workflow.due(ctx)
    ctx.db.execute(delete(R).where(R.kind.in_(("once", "punch_code")), R.created_at < now() - timedelta(days=30)))
    for x in find(ctx, "price_change", R.status == "approved", R.on_date <= t):
        flows.price_apply(ctx, x)
    for kind in ("amc", "warranty", "scheme"):
        for x in find(ctx, kind, R.status == "active", R.due_on < t):
            set_status(ctx, x, "ended" if kind == "scheme" else "expired", "The end date passed")
    for x in find(ctx, "amc", R.status == "active", R.due_on <= t + timedelta(days=30)):
        notify(ctx, f"Contract ends on {x.due_on:%d %b}: {x.title}", "Offer a renewal.", f"/app/doc/amc/{x.id}", "warn", users=[x.user_id], perm="service.edit", dedupe=f"amc:{x.id}")
    for x in ctx.db.scalars(select(R).where(R.company_id == ctx.cid, R.kind.in_(REMIND), R.status.not_in(DONE), R.due_on <= t + timedelta(days=1))):
        s = REG[x.kind]
        notify(ctx, f"{'Late' if x.due_on < t else 'Due'}: {x.title or s.one}", f"{s.one}, {x.due_on:%d %b}", f"/app/doc/{x.kind}/{x.id}", "warn", users=[x.user_id], perm=None if x.user_id else s.edit, dedupe=f"due:{x.id}:{x.due_on}")
    for kind, what in (("staff_doc", "Document"), ("vehicle", "Insurance"), ("integration", "Access"), ("connector", "Access"), ("asset", "Insurance or warranty")):
        for x in find(ctx, kind, R.due_on <= t + timedelta(days=30), R.status.not_in(DONE)):
            notify(ctx, f"{what} ends on {x.due_on:%d %b}: {x.title}", "", f"/app/doc/{kind}/{x.id}", "warn", perm=REG[kind].edit, dedupe=f"ends:{x.id}:{x.due_on}")
    rules = {r.product_id: int(r.data["months"]) for r in find(ctx, "warranty_rule", R.status == "active")}
    if rules:
        I, L = m.SalesInvoice, m.SalesInvoiceItem
        for i, l in ctx.db.execute(select(I, L).join(L, L.invoice_id == I.id).where(I.company_id == ctx.cid, L.product_id.in_(rules), I.invoice_on > t - timedelta(days=30), ~select(R.id).where(R.kind == "warranty", R.company_id == ctx.cid, R.dedupe == func.concat("line:", L.id)).exists())).all():
            make(ctx, "warranty", customer_id=i.customer_id, product_id=l.product_id, on_date=i.invoice_on, due_on=flows.months(i.invoice_on, rules[l.product_id]), qty=l.qty, bill=i.id, dedupe_on=f"line:{l.id}")
    if clock.hour >= int(ctx.setting("attendance_hour")):
        n = one(ctx, "select count(*) from records where company_id=:cid and kind='attendance' and status='pending' and on_date<=:t", t=t)
        if n:
            notify(ctx, f"{n:.0f} attendance record(s) not approved in time", "They were due before the cut-off.", "/app/m/attendance?status=pending", "bad", users=owners(ctx), perm="hr.approve", dedupe=f"attendance:{t}")
    X = m.DayReport
    for d, ready in ((t - timedelta(days=1), True), (t, clock.hour >= int(ctx.setting("mis_hour")))):
        if ready and not ctx.db.scalar(select(X.id).where(X.company_id == ctx.cid, X.on_day == d)):
            keep_day(ctx, d)
            notify(ctx, f"The daily report of {d:%d %b} is ready", "", f"/app/owner/day?day={d}", "good", users=owners(ctx), dedupe=f"day:{d}")
    send_reports(ctx, t)


def send_reports(ctx, t):
    from .core import email
    from .db import settings
    for x in find(ctx, "report_plan", R.status == "active"):
        last, gap = x.data.get("last_on"), {"day": 1, "week": 7, "month": 30}[x.data["every"]]
        if last and date.fromisoformat(last) > t - timedelta(days=gap):
            continue
        if x.data["report"] == "owner_day":
            d = for_day(ctx, t - timedelta(days=1))
            body = "\n".join(f"{i['no']}. {i['label']}: {i['pending'] or (format(i['value'] or 0, ',.2f') if i['kind'] == 'money' else i['value'])}" for i in d["items"])
            link = f"/app/owner/day?day={d['day']}"
        else:
            body, link = "The report is ready.", f"/app/reports?key={x.data['report']}"
        for a in re.split(r"[,;\s]+", x.data["emails"]):
            if "@" in a:
                email(ctx.db, ctx.cid, a, f"{x.title}, {t:%d %b %Y}", f"{ctx.company.name}\n\n{body}\n\nOpen it here: {settings.public_url}{link}")
        x.data = {**x.data, "last_on": t.isoformat()}


def automate(ctx, kind, doc, to):
    """The company's own rules: when a record reaches a status, tell a role."""
    if kind in ("alert", "automation") or not isinstance(ctx, Ctx):
        return
    for r in find(ctx, "automation", R.status == "active", R.data["record"].astext == kind, R.data["becomes"].astext == to):
        amount = getattr(doc, "total", None) or getattr(doc, "amount", None) or 0
        if float(amount) < float(r.data.get("min_amount") or 0):
            continue
        P = m.EmployeeProfile
        users = ctx.db.scalars(select(P.user_id).join(m.Role, m.Role.id == P.role_id).where(P.company_id == ctx.cid, P.active, m.Role.key == r.data["role"])).all()
        notify(ctx, r.data.get("text") or f"{r.title}: {doc.no}", f"{doc.no} is now {to.replace('_', ' ')}.", f"/app/doc/{kind}/{doc.id}", "warn", users=users)


from .core import ON_STATUS  # noqa: E402

ON_STATUS.append(automate)
