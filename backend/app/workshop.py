"""D12, workshop and service: from the complaint to the bill. A technician works on their own jobs; every part leaves stock through the ledger."""
from datetime import date, timedelta

from sqlalchemy import or_, select

from . import models as m, stock
from .books import PARTS, customer, make_bill, ref
from .core import D, ZERO, col, emit, fail, notify, r2, set_status
from .engine import R, find, make
from .flows import add, may_message, pname
from .ledger import INV, journal

n = lambda v: D(str(v or 0))
ALL = "service.manage"


def request_check(ctx, x):
    if x.data.get("another"):
        return
    same = [R.product_id == x.product_id] if x.product_id else [R.title == x.title]
    o = next((o for o in find(ctx, "service_request", R.customer_id == x.customer_id, R.id != (x.id or 0), R.status.in_(("open", "assigned")), *same) if (o.data.get("serial") or "") == (x.data.get("serial") or "")), None)
    if o:
        fail(f"{o.no} is already open for this customer and product. Tick Another problem if this one is different.", 409)


def job_total(ctx, x):
    lines = [dict(l) for l in x.data.get("lines") or []]
    parts = sum((r2(n(l["qty"]) * n(l.get("price"))) for l in lines if not l.get("free")), ZERO)
    work = x.data.get("work") or []
    if work:
        x.data = {**x.data, "labour": float(sum((r2(n(w["hours"]) * n(w.get("rate"))) for w in work), ZERO))}
    x.amount = ZERO if x.data.get("under_warranty") else parts + r2(x.data.get("labour")) + r2(x.data.get("visit_charge"))
    for l in lines:
        if n(l["qty"]) < n((x.data.get("given") or {}).get(str(l["product_id"]), {}).get("qty")):
            fail(f"More {pname(ctx, l['product_id'])} was already taken than this. Bring it back first.")


def open_job(ctx, x, given):
    if o := next(iter(find(ctx, "job_card", R.parent_id == x.id, R.status.not_in(("cancelled",)), limit=1)), None):
        fail(f"{o.no} is already open for this.", 409)
    under = bool(find(ctx, "warranty", R.customer_id == x.customer_id, R.product_id == x.product_id, R.status == "active", R.on_date <= date.today(), R.due_on >= date.today(), or_(R.data["serial"].astext.is_(None), R.data["serial"].astext == (x.data.get("serial") or "")), limit=1)) if x.product_id and x.customer_id else False
    j = make(ctx, "job_card", title=x.title, customer_id=x.customer_id, product_id=x.product_id, parent_id=x.id, user_id=given.get("technician"), on_date=date.today(), due_on=x.due_on, serial=x.data.get("serial"), under_warranty=under, problem=x.data.get("problem"), tax_rate=ctx.setting("service_gst") or None)
    notify(ctx, f"New job {j.no}", x.title or "", f"/app/doc/job_card/{j.id}", users=[j.user_id])
    return {"open": f"/app/doc/job_card/{j.id}"}


def give(ctx, x, given):
    old = x.user_id
    x.user_id = given["technician"]
    x.data = {k: v for k, v in x.data.items() if k != "technician"}
    set_status(ctx, x, x.status, f"Given to {ctx.db.get(m.User, x.user_id).name}" + (f": {given['why']}" if given.get("why") else ""))
    notify(ctx, f"Job {x.no} is yours", x.title or "", f"/app/doc/job_card/{x.id}", users=[x.user_id])
    if old and old != x.user_id:
        notify(ctx, f"Job {x.no} went to somebody else", "", None, users=[old])


def serial_add(ctx, x, given):
    """A serial number that was missing is written with who found it and how."""
    was = x.data.get("serial")
    add(x, serial=given["number"])
    set_status(ctx, x, x.status, f"Serial number {was or 'missing'} is now {given['number']}: {given['how']}"[:500])


def estimate(ctx, x, _):
    if not x.amount:
        fail("Add parts, labour or a visit charge first.")
    x.user_id or fail("Give the job to a technician first.")
    e = [*(x.data.get("estimates") or [])]
    e.append(dict(version=len(e) + 1, on=date.today().isoformat(), parts=float(x.amount - r2(x.data.get("labour")) - r2(x.data.get("visit_charge"))), labour=float(r2(x.data.get("labour"))), visit=float(r2(x.data.get("visit_charge"))), total=float(x.amount), answer="", by=ctx.user.name))
    add(x, estimates=e)


def answer(ctx, x, given, yes):
    e = [dict(l) for l in x.data.get("estimates") or []]
    if e:
        e[-1].update(answer=f"Agreed by {given['agreed_by']}" if yes else f"Refused: {given['reason']}")
    add(x, estimates=e)
    notify(ctx, f"{x.no}: the customer {'agreed' if yes else 'refused'}", x.title or "", f"/app/doc/job_card/{x.id}", "good" if yes else "bad", users=[x.user_id], perm=ALL)


def left(x):
    """Parts of the job that have not left stock yet."""
    g, out = x.data.get("given") or {}, {}
    for l in x.data.get("lines") or []:
        out[l["product_id"]] = out.get(l["product_id"], ZERO) + n(l["qty"])
    return {p: q - n((g.get(str(p)) or {}).get("qty")) for p, q in out.items() if q > n((g.get(str(p)) or {}).get("qty"))}


def hand(ctx, x, p, q):
    k, g = int(x.data.get("moves") or 0) + 1, {**(x.data.get("given") or {})}
    v = stock.move(ctx, warehouse_id=x.warehouse_id or fail("Choose the warehouse the parts come from."), product_id=p, qty=-q, kind="service_part", ref=ref(x), key=f"job:{x.id}:{k}")
    journal(ctx, ref(x), f"job:{x.id}:{k}", [(PARTS, v, 0, None), (INV, 0, v, None)], f"Parts for {x.no}")
    o = g.get(str(p)) or {"qty": 0, "value": 0}
    g[str(p)] = {"qty": o["qty"] + float(q), "value": round(o["value"] + float(v), 2), "name": pname(ctx, p)}
    add(x, given=g, moves=k, parts_cost_amount=r2(n(x.data.get("parts_cost_amount")) + v))


def issue(ctx, x, given):
    open_ = left(x)
    p = given.get("part")
    if p and p not in open_:
        fail("This part is not waiting on the job. Add it to the parts first.")
    todo = {p: given.get("quantity") or open_[p]} if p else open_
    todo or fail("Every part was already taken.")
    for k, q in todo.items():
        if q <= 0 or q > open_[k]:
            fail(f"Only {open_[k].normalize():f} of {pname(ctx, k)} is still to take.")
        hand(ctx, x, k, q)


def bring_back(ctx, x, given):
    g = {**(x.data.get("given") or {})}
    o = g.get(str(given["part"])) or fail("This part was not taken for this job.")
    q = given["quantity"]
    if q <= 0 or q > n(o["qty"]):
        fail(f"Only {o['qty']:g} was taken.")
    k, cost = int(x.data.get("moves") or 0) + 1, n(o["value"]) / n(o["qty"])
    v = r2(cost * q)
    posted = stock.move(ctx, warehouse_id=x.warehouse_id, product_id=given["part"], qty=q, kind="service_back", ref=ref(x), key=f"job:{x.id}:{k}", unit_cost=cost)
    from .ledger import ADJ
    journal(ctx, ref(x), f"job:{x.id}:{k}", [(INV, posted, 0, None), (ADJ, max(v - posted, ZERO), max(posted - v, ZERO), None), (PARTS, 0, v, None)], f"Part back from {x.no}")
    g[str(given["part"])] = {**o, "qty": o["qty"] - float(q), "value": round(o["value"] - float(v), 2)}
    lines = [dict(l) for l in x.data.get("lines") or []]
    for l in lines:  # what came back is not charged
        if l["product_id"] == given["part"] and q > 0:
            t = min(q, n(l["qty"]))
            l["qty"], q = float(n(l["qty"]) - t), q - t
    add(x, given=g, moves=k, lines=[l for l in lines if l["qty"]], parts_cost_amount=r2(n(x.data.get("parts_cost_amount")) - v))
    job_total(ctx, x)


def short(ctx, x):
    open_ = left(x)
    if not open_ or not x.warehouse_id:
        return []
    free, inc = stock.available(ctx.db, ctx.cid, list(open_), x.warehouse_id), stock.incoming(ctx.db, ctx.cid, list(open_), x.warehouse_id)
    return [dict(id=p, name=pname(ctx, p), need=float(q), free=float(free[p]), coming=float(inc[p]), short=float(max(q - max(free[p], ZERO) - inc[p], ZERO))) for p, q in open_.items()]


def buy_parts(ctx, x, _):
    from .purchase_api import next_no
    Q = m.PurchaseRequisition
    if o := ctx.db.scalar(select(Q).where(Q.company_id == ctx.cid, Q.no == (x.data.get("requisition") or ""), Q.status.not_in(("rejected", "cancelled")))):
        fail(f"{o.no} already asks for these parts.", 409)
    rows = [r for r in short(ctx, x) if r["short"] > 0]
    q = Q(company_id=ctx.cid, no=next_no(ctx, "PR"), source="service", requested_by=ctx.uid, warehouse_id=x.warehouse_id, required_on=x.due_on, status="draft", justification=f"Parts for {x.no}", amount=ZERO, priority="high")
    for r in rows:
        cost = ctx.db.scalar(select(m.Product.standard_cost).where(m.Product.id == r["id"])) or ZERO
        q.items.append(m.PurchaseRequisitionItem(product_id=r["id"], qty=n(r["short"]), ordered=ZERO, est_rate=cost))
        q.amount += r2(cost * n(r["short"]))
    ctx.db.add(q)
    ctx.db.flush()
    set_status(ctx, q, "draft")
    add(x, requisition=q.no)
    notify(ctx, f"Parts short for {x.no}", f"{len(rows)} item(s) on {q.no}", f"/app/doc/requisition/{q.id}", "warn", perm="pr.edit")


def test(ctx, x, given):
    add(x, tests=[*(x.data.get("tests") or []), dict(on=date.today().isoformat(), result=given["result"], notes=given["checked"], by=ctx.user.name)])
    x.data = {k: v for k, v in x.data.items() if k not in ("result", "checked")}
    if given["result"] == "passed":
        set_status(ctx, x, "tested")
    else:
        notify(ctx, f"{x.no} did not pass the test", given["checked"][:300], f"/app/doc/job_card/{x.id}", "warn", users=[x.user_id], perm=ALL)


def finish(ctx, x, given):
    """The customer signs, and parts that were not taken yet leave stock."""
    for p, q in left(x).items():
        hand(ctx, x, p, q)
    add(x, finished_on=date.today().isoformat(), closed_after_days=(date.today() - x.created_at.date()).days)
    if x.parent_id and (p := ctx.db.get(R, x.parent_id)) and p.kind == "service_request" and p.status != "resolved":
        set_status(ctx, p, "resolved", x.no)
    notify(ctx, f"{x.no} is done", "Make the bill." if x.amount else "Nothing to charge.", f"/app/doc/job_card/{x.id}", "good", perm=ALL)


def bill(ctx, x, _):
    if x.invoice_id:
        fail("This job is already billed.", 409)
    if not x.amount:
        fail("There is nothing to charge on this job. Close it instead.")
    if x.data.get("tax_rate") is None:
        fail("Enter the GST % of this job first, with Set the GST. Use 0 when none applies.")
    i = make_bill(ctx, customer(ctx, x), x.amount, x.data["tax_rate"], f"Service job {x.no}: {x.title or ''}")
    x.invoice_id = i.id
    emit(ctx.db, ctx.cid, "jobcard.closed", x.id)
    return {"open": f"/app/doc/invoice/{i.id}"}


def close(ctx, x, _=None):
    if x.amount and not x.data.get("under_warranty"):
        fail("There is something to charge on this job. Make the bill.")
    emit(ctx.db, ctx.cid, "jobcard.closed", x.id)


def tell_customer(ctx, x, given):
    """Prepares the customer's message. It needs their consent and an approved template, and a person sends it."""
    k = ctx.db.get(m.Customer, x.customer_id)
    if why := may_message(ctx, k.id, k.phone):
        fail(why)
    t = ctx.get(R, given["template"])
    from .flows import fill_text
    g = make(ctx, "message", customer_id=k.id, template=t.id, body=fill_text(ctx, t.data["body"], k, number=x.no, amount=f"{x.amount or 0:,.2f}"), about=x.no)
    return {"open": f"/app/doc/message/{g.id}"}


def job_panels(ctx, x):
    d, out = x.data, []
    see, t = ctx.can("stock.cost"), lambda title, cols, rows: out.append(dict(title=title, columns=cols, rows=[dict(id=i, **{k: v for k, v in r.items() if k != "id"}) for i, r in enumerate(rows)])) if rows else None
    if x.status not in ("invoiced", "closed", "cancelled"):
        t("Parts still to take", [col("name", "Part"), col("need", "Needed", "qty"), col("free", "In stock", "qty"), col("coming", "Coming", "qty"), col("short", "Short", "qty")], short(ctx, x))
    t("Parts taken", [col("name", "Part"), col("qty", "Quantity", "qty"), *([col("value", "Cost", "money")] if see else [])], [v for v in (d.get("given") or {}).values() if v["qty"]])
    t("Estimates", [col("version", "Version", "qty"), col("on", "Date", "date"), col("parts", "Parts", "money"), col("labour", "Labour", "money"), col("visit", "Visit", "money"), col("total", "Total", "money"), col("answer", "Answer")], d.get("estimates"))
    t("Tests", [col("on", "Date", "date"), col("result", "Result", "status"), col("notes", "What was checked"), col("by", "By", "person")], d.get("tests"))
    if x.customer_id and x.product_id:
        t("Earlier jobs on this product", [col("no", "Job"), col("on", "Date", "date"), col("title", "Work"), col("status", "Status", "status")], [dict(no=j.no, on=j.on_date, title=j.title, status=j.status) for j in find(ctx, "job_card", R.customer_id == x.customer_id, R.product_id == x.product_id, R.id < x.id, limit=10) if not d.get("serial") or j.data.get("serial") in (None, d["serial"])])
    k = [dict(no=m_.no, on=m_.created_at.date(), status=m_.status) for m_ in find(ctx, "message", R.data["about"].astext == x.no)]
    t("Messages to the customer", [col("no", "Message"), col("on", "Date", "date"), col("status", "Status", "status")], k)
    return out


def remind(ctx):
    t = date.today()
    for x in find(ctx, "service_request", R.status == "open", R.due_on < t):
        notify(ctx, f"Service request past its day: {x.title}", f"{x.no}, {x.due_on:%d %b}", f"/app/doc/service_request/{x.id}", "bad", perm=ALL, dedupe=f"sr-late:{x.id}:{t:%G%V}")
    for x in find(ctx, "amc", R.status == "active", R.due_on.between(t, t + timedelta(days=30))):
        notify(ctx, f"Contract ends on {x.due_on:%d %b}: {x.title}", x.no, f"/app/doc/amc/{x.id}", "warn", perm=ALL, dedupe=f"amc-end:{x.id}")
    for x in find(ctx, "amc_visit", R.status == "planned", R.due_on <= t + timedelta(days=3)):
        notify(ctx, f"Visit due: {x.title}", f"{x.due_on:%d %b}", f"/app/doc/amc_visit/{x.id}", users=[x.user_id], perm=None if x.user_id else ALL, dedupe=f"visit-due:{x.id}")
    for x in find(ctx, "job_card", R.status == "done", R.updated_at < t - timedelta(days=2) if hasattr(R, "updated_at") else R.on_date < t - timedelta(days=2)):
        if x.amount:
            notify(ctx, f"{x.no} is not billed yet", x.title or "", f"/app/doc/job_card/{x.id}", "warn", perm=ALL, dedupe=f"job-bill:{x.id}")


def board(ctx, a, b):
    from .boards_api import DUE, NAME, OPEN, STATE, TITLE, WHO, bars, latest, months, rec, table, tally
    from .dash_api import kpi
    from .mis import one, q
    boss, M = ctx.can(ALL), "/app/m"
    own = "" if boss else f" and r.user_id={ctx.uid}"
    job = lambda st, more="true": rec(ctx, "job_card", f"r.status in ({','.join(repr(s) for s in st.split())}) and {more}{own}")
    link = lambda st: f"{M}/job_card?status={','.join(st.split())}"
    waiting = [j for j in find(ctx, "job_card", R.status.in_(("open", "estimated", "approved", "in_progress")), *([] if boss else [R.user_id == ctx.uid])) if any(r["short"] > 0 for r in short(ctx, j))]
    late = rec(ctx, "service_request", f"{OPEN} and r.due_on<current_date") if boss else 0
    K = [kpi("diag", "Waiting for diagnosis", job("open", "coalesce(r.data->>'diagnosis','')=''"), link("open"), "search-check"), kpi("yes", "Waiting for the customer", job("estimated"), link("estimated"), "hourglass"), kpi("parts", "Waiting for parts", len(waiting), "/app/reports?key=parts_short", "package-x", tone="warn" if waiting else None),
         kpi("jobs", "In repair", job("approved in_progress"), link("approved in_progress"), "hammer"), kpi("test", "Tested, to hand over", job("tested"), link("tested"), "clipboard-check"), kpi("visits", "Visits due in 7 days", rec(ctx, "amc_visit", f"r.status='planned' and r.due_on<=current_date+7{own}"), f"{M}/amc_visit?status=planned", "calendar-clock")]
    if boss:
        K = [kpi("open", "Open requests", rec(ctx, "service_request", "r.status in ('open','assigned')"), f"{M}/service_request?status=open,assigned", "wrench"), kpi("late", "Past the promised day", late, f"{M}/service_request?status=open,assigned&overdue=1", "alarm-clock", tone="bad" if late else None), *K, kpi("bill", "Finished, not billed", job("done", "coalesce(r.amount,0)>0"), link("done"), "receipt-text"),
             kpi("claims", "Warranty claims open", rec(ctx, "claim", "r.status='open'"), f"{M}/claim?status=open", "shield-alert"), kpi("cover", "Warranties ending in 30 days", rec(ctx, "warranty", "r.status='active' and r.due_on between current_date and current_date+30"), "/app/reports?key=warranty_expiry", "shield"), kpi("ending", "Contracts to renew", rec(ctx, "amc", "r.status='active' and r.due_on<=current_date+30"), "/app/reports?key=amc_due", "handshake"),
             kpi("income", "Service income", one(ctx, "select sum(subtotal) from sales_invoices where company_id=:cid and kind='service' and invoice_on between :a and :b", a=a, b=b), "/app/reports?key=service_income", "indian-rupee", "money")]
    P = [latest(ctx, "job_card", "Jobs" if boss else "Your jobs", [TITLE, NAME, WHO, "serial|Serial|text|r.data->>'serial'", DUE, STATE], f"r.status not in ('invoiced','closed','cancelled'){own}", "r.due_on nulls last, r.id", limit=12), latest(ctx, "amc_visit", "Maintenance visits due", [TITLE, NAME, WHO, DUE], f"r.status='planned'{own}", "r.due_on"),
         table("Parts that are short", ["label|Job|text", "name|Part|text", "need|Needed|qty", "free|In stock|qty", "coming|Coming|qty", "short|Short|qty"], [dict(label=j.no, link=f"/app/doc/job_card/{j.id}", **r) for j in waiting for r in short(ctx, j) if r["short"] > 0][:12])]
    if boss:
        P = [latest(ctx, "service_request", "Requests to handle", [TITLE, NAME, "pri|Priority|status|r.data->>'priority'", DUE, STATE], "r.status in ('open','assigned')", "r.due_on nulls last", limit=12), *P, bars("Jobs by status", tally(ctx, "job_card"), f"{M}/job_card"),
             table("Technicians", ["label|Technician|person", "open|Open jobs|qty", "done|Finished in the period|qty", "hours|Hours written|qty", "days|Average days|qty"], q(ctx, "select coalesce(u.name,'Nobody yet') as label, count(*) filter (where r.status not in ('done','invoiced','closed','cancelled')) as open, count(*) filter (where (r.data->>'finished_on')::date between :a and :b) done, coalesce(sum((select sum((w->>'hours')::numeric) from jsonb_array_elements(coalesce(nullif(r.data->'work','null'),'[]')) w)) filter (where (r.data->>'finished_on')::date between :a and :b),0) hours, round(avg((r.data->>'closed_after_days')::numeric),1) days from records r left join users u on u.id=r.user_id where r.company_id=:cid and r.kind='job_card' and r.status<>'cancelled' group by 1 order by 2 desc", a=a, b=b), "/app/reports?key=technician_work"),
             latest(ctx, "job_card", "Estimates with the customer", [TITLE, NAME, "amount|Amount|money|r.amount", "since|Since|date|(r.data->'estimates'->-1->>'on')::date"], "r.status='estimated'"), latest(ctx, "job_card", "Finished, not billed", [TITLE, NAME, "amount|Amount|money|r.amount"], "r.status='done' and coalesce(r.amount,0)>0"),
             latest(ctx, "claim", "Warranty claims", [TITLE, NAME, "product|Product|text|p.name", STATE], "r.status in ('open','accepted')"), latest(ctx, "amc", "Contracts to renew", [TITLE, NAME, DUE, "amount|Price|money|r.amount"], "r.status='active' and r.due_on<=current_date+60", "r.due_on"),
             months(ctx, "Service income by month", "select invoice_on d, subtotal v from sales_invoices where company_id=:cid and kind='service'", link="/app/reports?key=service_income")]
    return K, P
