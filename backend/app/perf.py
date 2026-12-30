"""D9, employee performance: what each person sold, collected and earned, always worked out from posted records.

Sales      invoices before tax, without debit notes.
Returned   goods of those invoices that came back, at the invoice price before tax, whenever they came back.
Margin     sales less returns less the cost of the goods sent, only for lines whose cost is known.
Discount   quantity x price less the amount invoiced.
Collected  posted receipts set against the person's invoices, by the day the money came in.
"""
from datetime import date, timedelta

from sqlalchemy import func, select

from . import models as m
from .core import D, ZERO, expect, fail, next_no, notify, r2, set_status, submit, withdraw_approvals
from .dash_api import kpi
from .engine import R, find, make
from .mis import q

SOLD = """sold as (select i.id inv, i.no, i.owner_id, i.customer_id, i.invoice_on, l.product_id, l.qty, case when l.id is null then i.subtotal else l.amount end amount,
    case when l.id is null then 0 else l.qty*l.unit_price-l.amount end cut, coalesce(b.back,0) back, c.cost, coalesce(b.good,0) good
  from sales_invoices i left join sales_invoice_items l on l.invoice_id=i.id
  left join (select t.invoice_item_id, sum((t.good_qty+t.damaged_qty)/nullif(x.qty,0)*x.amount) back, sum(t.good_qty) good from sales_return_items t join sales_returns s on s.id=t.return_id join sales_invoice_items x on x.id=t.invoice_item_id where s.company_id=:cid and s.status='posted' group by 1) b on b.invoice_item_id=l.id
  left join (select di.order_item_id, d.invoice_id, sum(di.cost) cost from dispatch_items di join dispatch_records d on d.id=di.dispatch_id group by 1,2) c on c.order_item_id=l.order_item_id and c.invoice_id=i.id
  where i.company_id=:cid and i.kind<>'debit_note' and i.invoice_on between :a and :b)"""
MARGIN = "coalesce(sum(s.amount-s.back-s.cost*(1-s.good/nullif(s.qty,0))) filter (where s.cost is not null),0)"  # goods back in stock take their cost with them
PART = {"user_id": "s.owner_id=:user_id", "customer_id": "s.customer_id=:customer_id", "product_id": "s.product_id=:product_id", "category_id": "p.category_id=:category_id", "brand": "p.brand=:brand",
        "team_id": "s.owner_id in (select user_id from employee_profiles where company_id=:cid and team_id=:team_id)", "department_id": "s.owner_id in (select user_id from employee_profiles where company_id=:cid and department_id=:department_id)", "users": "s.owner_id=any(:users)"}
FROM = "from sold s left join products p on p.id=s.product_id"


def narrow(f):
    f = {k: v for k, v in f.items() if k in PART and v not in (None, "")}
    return "where true" + "".join(f" and {PART[k]}" for k in f), f


def measure(ctx, basis, a, b, **f):
    """One figure for a target or an incentive: revenue, margin or collection."""
    if basis == "collection":
        w, f = narrow({k: v for k, v in f.items() if k in ("user_id", "customer_id", "team_id", "users")})
        return D(q(ctx, f"select coalesce(sum(al.amount),0) v from receipt_allocations al join receipts r on r.id=al.receipt_id join sales_invoices s on s.id=al.invoice_id {w} and r.company_id=:cid and r.status='posted' and r.received_on between :a and :b", a=a, b=b, **f)[0]["v"])
    w, f = narrow(f)
    what = MARGIN if basis == "margin" else "coalesce(sum(s.amount-s.back),0)" if ctx.setting("returns_reduce_sales") else "coalesce(sum(s.amount),0)"
    return D(q(ctx, f"with {SOLD} select {what} v {FROM} {w}", a=a, b=b, **f)[0]["v"])


def scope(t):
    return dict(user_id=t.user_id, team_id=t.team_id, product_id=t.product_id, category_id=t.category_id, brand=t.brand, customer_id=t.customer_id)


def span(t):
    """A day, a week, a month, a quarter or a year. A target for the day may stand inside the one for the month."""
    n = (t.ends_on - t.starts_on).days + 1
    return sum(n > k for k in (1, 7, 31, 92))


def overlaps(ctx, t):
    """Another target of the same length that counts the same thing for the same person in the same days."""
    T = m.SalesTarget
    same = [getattr(T, k) == v if v is not None else getattr(T, k).is_(None) for k, v in scope(t).items()]
    return next((x for x in ctx.db.scalars(select(T).where(T.company_id == ctx.cid, T.metric == t.metric, T.starts_on <= t.ends_on, T.ends_on >= t.starts_on, *same)) if x is not t and span(x) == span(t)), None)


# ---------------------------------------------------------------- incentives
def slab(rule, pct):
    """The highest step the person reached. None when even the first was missed."""
    steps = rule.slabs or [dict(rate=rule.rate_pct, fixed=rule.fixed_amount, **{"from": rule.min_achievement})]
    return max((s for s in steps if D(str(s["from"])) <= pct), key=lambda s: D(str(s["from"])), default=None)


def workings(ctx, t):
    """Everything behind one incentive, before anything is saved: what was reached, which rule counts and which do not, and why."""
    from .sales_api import achieved
    if not t.user_id or t.metric not in ("revenue", "collection", "margin"):
        fail("Incentives are worked out for one person's target in money.")
    a = achieved(ctx, t)
    pct = r2(a / t.target * 100)
    who = ctx.db.scalar(select(m.EmployeeProfile).where(m.EmployeeProfile.company_id == ctx.cid, m.EmployeeProfile.user_id == t.user_id))
    fits, out = [], []
    for r in ctx.db.scalars(select(m.IncentiveRule).where(m.IncentiveRule.company_id == ctx.cid).order_by(m.IncentiveRule.id)):
        step = slab(r, pct)
        why = ("Switched off" if not r.active else "Not approved yet" if not r.approved_by else "Counts for other dates" if (r.starts_on and r.starts_on > t.ends_on) or (r.ends_on and r.ends_on < t.ends_on)
               else "For another role" if r.role_id and r.role_id != who.role_id else "For another team" if r.team_id and r.team_id != who.team_id else f"{pct}% does not reach the first step" if not step else None)
        out.append(dict(rule=f"{r.name}, version {r.version}", why=why)) if why else fits.append((D(str(step["from"])), r.id, r, step))
    base = dict(achieved=a, pct=pct, person=ctx.db.get(m.User, t.user_id).name, target=t.target, left_out=out)
    if not fits:
        return base | dict(amount=None, message=f"No incentive rule applies at {pct}% of target.")
    _, _, rule, step = max(fits, key=lambda f: f[:2])
    out += [dict(rule=f"{r.name}, version {r.version}", why="A higher step of another rule counts") for _, _, r, _ in fits if r.id != rule.id]
    counted = a if rule.basis == t.metric else measure(ctx, rule.basis, t.starts_on, t.ends_on, **scope(t))
    amount = max(r2(counted * D(str(step["rate"])) / 100 + D(str(step.get("fixed") or 0))), ZERO)
    w, f = narrow(scope(t))
    gone = q(ctx, f"with {SOLD} select s.no invoice, sum(s.back) as value {FROM} {w} and s.back>0 group by 1 order by 1", a=t.starts_on, b=t.ends_on, **f)
    notes = q(ctx, "select i.no invoice, i.subtotal as value from sales_invoices i where i.company_id=:cid and i.kind='debit_note' and i.owner_id=:u and i.invoice_on between :a and :b", u=t.user_id, a=t.starts_on, b=t.ends_on)
    less = rule.basis == "margin" or ctx.setting("returns_reduce_sales")
    left = [dict(what=x["invoice"], value=float(x["value"]), why="Goods came back" if less else "Goods came back, but the settings still count them", counted=not less) for x in gone] if rule.basis != "collection" else []
    left += [dict(what=x["invoice"], value=float(x["value"]), why="A debit note is not a sale", counted=False) for x in notes]
    return base | dict(amount=amount, rule=rule, basis=rule.basis, counted=counted, rate=D(str(step["rate"])), fixed=D(str(step.get("fixed") or 0)), step=D(str(step["from"])), not_counted=left)


def shown(w):
    return {k: float(v) if isinstance(v, type(ZERO)) else v for k, v in w.items() if k != "rule"} | ({"rule": f"{w['rule'].name}, version {w['rule'].version}"} if w.get("rule") else {})


def run_incentive(ctx, t):
    """A refused one may be worked out again: the same number, with its history. Anything else exists only once."""
    N = m.IncentiveRun
    n = ctx.db.scalar(select(N).where(N.target_id == t.id, N.user_id == t.user_id).with_for_update())
    if n and n.status != "rejected":
        fail(f"This target already has an incentive: {n.no}.", 409)
    w = workings(ctx, t)
    if w["amount"] is None:
        fail(w["message"])
    if n:
        set_status(ctx, n, "draft", "Worked out again")
    else:
        n = N(company_id=ctx.cid, no=next_no(ctx, "IC"), user_id=t.user_id, target_id=t.id, rule_id=w["rule"].id, status="draft")
        ctx.db.add(n)
    n.rule_id, n.achieved, n.achievement_pct, n.amount, n.work = w["rule"].id, w["achieved"], w["pct"], w["amount"], shown(w)
    ctx.db.flush()
    submit(ctx, n, n.amount, f"Incentive of {w['person']} at {w['pct']}% of target")
    return n


# ---------------------------------------------------------------- after the incentive: goods that come back, and sales claimed by somebody else
def look_back(ctx):
    """Goods returned after an incentive was approved. This only proposes: a person decides, and nothing is taken by itself."""
    N, T = m.IncentiveRun, m.SalesTarget
    for n, t in ctx.db.execute(select(N, T).join(T, T.id == N.target_id).where(N.company_id == ctx.cid, N.status.in_(("approved", "in_payroll", "paid")), N.work.is_not(None))).all():
        if n.work.get("basis") == "collection":
            continue
        w, f = narrow(scope(t))
        back = q(ctx, f"with {SOLD} select coalesce(sum(s.back),0) v {FROM} {w}", a=t.starts_on, b=t.ends_on, **f)[0]["v"]
        known = D(str(sum(x["value"] for x in n.work.get("not_counted") or [] if x["why"].startswith("Goods"))))
        if back - known < 1:
            continue
        old = next(iter(find(ctx, "clawback", R.data["run"].astext == n.no, order=R.id.desc(), limit=1)), None)
        if old and abs(D(str(old.data.get("returned") or 0)) - (back - known)) < 1:
            continue
        part = r2((back - known) * D(str(n.work["rate"])) / 100)
        x = make(ctx, "clawback", title=f"Returned after {n.no}", user_id=n.user_id, on_date=date.today(), amount=part, run=n.no, returned=float(back - known), rate=float(n.work["rate"]), paid=float(n.amount))
        notify(ctx, f"Goods came back after incentive {n.no}", f"{back - known:,.2f} was returned. Decide whether {part:,.2f} is recovered.", f"/app/doc/clawback/{x.id}", "warn", perm="target.manage")


def clawback_ok(ctx, x, _=None):
    """Approved: the amount becomes a deduction that payroll still has to send for approval."""
    e = next(iter(find(ctx, "employee", R.user_id == x.user_id, limit=1)), None) or fail("This person has no employee record, so payroll cannot recover it.")
    p = make(ctx, "pay_item", title="Deduction", parent_id=e.id, type="deduction", on_date=date.today(), amount=x.amount, account="Incentives", notes=f"{x.no}: goods returned after incentive {x.data['run']}")
    x.data = {**x.data, "pay_item": p.no}


def dispute_check(ctx, x):
    i = ctx.db.scalar(select(m.SalesInvoice).where(m.SalesInvoice.company_id == ctx.cid, m.SalesInvoice.id == int(x.data["invoice"]))) or fail("Choose an invoice.")
    if i.owner_id == x.user_id:
        fail(f"{i.no} already counts for this person.")
    x.title, x.data = f"{i.no} for {ctx.db.get(m.User, x.user_id).name}", {**x.data, "from_id": i.owner_id, "counted_for": ctx.db.get(m.User, i.owner_id).name}


def dispute_ok(ctx, x, _=None):
    """The sale moves to the other person. Nothing in the books changes, and incentives already agreed stay as they are."""
    i = ctx.get(m.SalesInvoice, int(x.data["invoice"]), lock=True)
    if i.owner_id != x.data["from_id"]:
        fail("This sale was given to somebody else meanwhile.", 409)
    N, T = m.IncentiveRun, m.SalesTarget
    done = ctx.db.scalars(select(N.no).join(T, T.id == N.target_id).where(N.company_id == ctx.cid, N.user_id.in_((i.owner_id, x.user_id)), N.status.not_in(("rejected",)), T.starts_on <= i.invoice_on, T.ends_on >= i.invoice_on)).all()
    i.owner_id = x.user_id
    x.data = {**x.data, "already": ", ".join(done) or None}
    for u in (x.data["from_id"], x.user_id):
        notify(ctx, f"{i.no} now counts for {ctx.db.get(m.User, x.user_id).name}", x.data.get("notes") or "", f"/app/doc/attribution/{x.id}", users=[u])
    if done:
        notify(ctx, f"Check {', '.join(done)}", f"{i.no} moved to another person after the incentive was worked out.", f"/app/doc/attribution/{x.id}", "warn", perm="target.manage")


def risks(ctx):
    """Running targets that are behind the days gone by more than the number of points in Settings."""
    from .sales_api import achieved
    t, out = date.today(), []
    ids = ctx.team_ids()
    T = m.SalesTarget
    for x in ctx.db.scalars(select(T).where(T.company_id == ctx.cid, T.starts_on <= t, T.ends_on >= t, *([T.user_id.in_(ids)] if ids is not None else []))):
        a = achieved(ctx, x)
        pct, pace = r2(a / x.target * 100), r2(D((t - x.starts_on).days + 1) / ((x.ends_on - x.starts_on).days + 1) * 100)
        if pace - pct > D(str(ctx.setting("target_risk_points"))):
            out.append((x, a, pct, pace))
    return out


def remind(ctx):
    look_back(ctx)
    for x, a, pct, pace in risks(ctx):
        if x.user_id:
            notify(ctx, f"Target at risk: {pct}% reached, {pace}% of the days gone", f"{ctx.db.get(m.User, x.user_id).name}, until {x.ends_on:%d %b}", "/app/sales/targets", "warn", users=[x.user_id], perm="target.manage", dedupe=f"risk:{x.id}:{date.today():%G%V}")


# ---------------------------------------------------------------- the dashboard
def options(ctx):
    db, c = ctx.db, ctx.cid
    P = m.EmployeeProfile
    pick = lambda M, *w: [dict(value=i, label=n) for i, n in db.execute(select(M.id, M.name).where(*w).order_by(M.name).limit(1000))]
    ids = ctx.team_ids()
    return [dict(key="user_id", label="Employee", options=pick(m.User, m.User.id.in_(select(P.user_id).where(P.company_id == c, P.active, P.supplier_id.is_(None), P.customer_id.is_(None))), *([m.User.id.in_(ids)] if ids is not None else []))), dict(key="team_id", label="Team", options=pick(m.Team, m.Team.company_id == c)),
            dict(key="department_id", label="Department", options=pick(m.Department, m.Department.company_id == c)), dict(key="product_id", label="Product", options=pick(m.Product, m.Product.active)), dict(key="category_id", label="Segment", options=pick(m.ProductCategory)),
            dict(key="brand", label="Brand", options=[dict(value=x, label=x) for x in db.scalars(select(m.Product.brand).where(m.Product.brand.is_not(None), m.Product.brand != "").distinct().order_by(m.Product.brand))])]


def people(ctx, a, b, f):
    """One line for each person. With a product, brand or segment chosen, only the sales columns follow it."""
    w, args = narrow(f)
    who = {k: v for k, v in args.items() if k in ("user_id", "team_id", "department_id", "users")}
    pw = " and ".join(["true", *[PART[k].replace("s.owner_id", "u.id") for k in who]])
    return q(ctx, f"""with {SOLD}, x as (select s.owner_id, sum(s.amount) sales, sum(s.back) back, sum(s.cut) cut, sum(s.amount) filter (where s.cost is not null) known, {MARGIN} margin, count(distinct s.inv) invoices {FROM} {w} group by 1)
      select u.id, u.name, coalesce(ro.name,'') as role, coalesce(tm.name,'') team, coalesce(de.name,'') department, coalesce(x.sales,0) sales, coalesce(x.back,0) back, coalesce(x.sales-x.back,0) net, coalesce(x.cut,0) cut, coalesce(x.known,0) known, coalesce(x.margin,0) margin, coalesce(x.invoices,0) invoices,
        (select count(*) from leads l where l.company_id=:cid and l.owner_id=u.id and l.created_at::date between :a and :b) leads,
        (select count(*) from leads l where l.company_id=:cid and l.owner_id=u.id and l.created_at::date between :a and :b and l.status in ('qualified','proposal','negotiation','won')) fit,
        (select count(*) from field_visits v where v.company_id=:cid and v.user_id=u.id and v.in_at::date between :a and :b) visits,
        (select count(*) from quotations z where z.company_id=:cid and z.owner_id=u.id and z.status<>'superseded' and z.quote_on between :a and :b) quotes,
        (select count(*) from quotations z where z.company_id=:cid and z.owner_id=u.id and z.status in ('accepted','converted') and z.quote_on between :a and :b) said_yes,
        (select count(*) from sales_orders o where o.company_id=:cid and o.owner_id=u.id and o.status<>'cancelled' and o.confirmed_at::date between :a and :b) orders,
        (select coalesce(sum(al.amount),0) from receipt_allocations al join receipts r on r.id=al.receipt_id join sales_invoices i on i.id=al.invoice_id where r.company_id=:cid and r.status='posted' and i.owner_id=u.id and r.received_on between :a and :b) collected,
        (select coalesce(sum(i.total-i.paid-i.credited),0) from sales_invoices i where i.company_id=:cid and i.owner_id=u.id) owed,
        (select count(*) from activities z where z.company_id=:cid and z.owner_id=u.id and z.status='open' and z.due_at<now()) late,
        (select count(*) from records r where r.company_id=:cid and r.kind='attendance' and r.user_id=u.id and r.status='approved' and r.on_date between :a and :b) days,
        (select coalesce(sum(t.target),0) from sales_targets t where t.company_id=:cid and t.user_id=u.id and t.metric='revenue' and t.product_id is null and t.category_id is null and t.brand is null and t.customer_id is null and t.starts_on<=:b and t.ends_on>=:b) target,
        (select n.status from incentive_runs n where n.company_id=:cid and n.user_id=u.id order by n.id desc limit 1) incentive
      from employee_profiles e join users u on u.id=e.user_id left join roles ro on ro.id=e.role_id left join teams tm on tm.id=e.team_id left join departments de on de.id=e.department_id left join x on x.owner_id=u.id
      where e.company_id=:cid and e.active and e.supplier_id is null and e.customer_id is null and {pw} order by sales desc, u.name""", a=a, b=b, **args)


def performance(ctx, a, b, f):
    from .boards_api import WHO, STATE, TITLE, bars, latest, table
    if (ids := ctx.team_ids()) is not None:
        f = f | {"users": ids}
    rows, go, cost = people(ctx, a, b, f), f"&from={a}&to={b}", ctx.can("stock.cost") or ctx.role.key in ("performance_manager", "sales_manager")
    for r in rows:
        r["reached"] = round(float(r["net" if ctx.setting("returns_reduce_sales") else "sales"]) / float(r["target"]) * 100, 1) if r["target"] else None
        r["link"] = f"/app/reports?key=person_contribution{go}&owner_id={r['id']}"
    s = lambda k: sum(float(r[k] or 0) for r in rows)
    aim, hit = [r for r in rows if r["target"]], [r for r in rows if (r["reached"] or 0) >= 100]
    w, args = narrow(f)
    by = lambda what, join="": q(ctx, f"with {SOLD} select coalesce({what},'Not set') as label, sum(s.amount-s.back) as value {FROM} {join} {w} group by 1 having sum(s.amount-s.back)<>0 order by 2 desc limit 10", a=a, b=b, **args)
    teams = {}
    for r in rows:
        t = teams.setdefault(r["team"] or "No team", dict(label=r["team"] or "No team", people=0, net=0.0, target=0.0))
        t["people"] += 1; t["net"] += float(r["net"]); t["target"] += float(r["target"])
    runs = q(ctx, "select n.status as label, count(*) as value, sum(n.amount) amount from incentive_runs n where n.company_id=:cid and (:all or n.user_id=any(:ids)) group by 1 order by 1", all=ids is None, ids=ids or [0])
    say = q(ctx, "select count(*) made, count(*) filter (where c.promise_on<current_date and c.status='open') missed, coalesce(sum(c.promise_amount),0) amount, count(*) filter (where c.status<>'open') kept from collection_followups c where c.company_id=:cid and c.promise_on between :a and :b and (:all or c.owner_id=any(:ids))", a=a, b=b, all=ids is None, ids=ids or [0])[0]
    pct = lambda x, y: round(100 * x / y, 1) if y else None
    step = lambda label, n, of, rule: dict(label=label, value=n, rate=pct(n, of), rule=rule)
    funnel = [step("Leads", s("leads"), None, "Leads created in the period"), step("Qualified", s("fit"), s("leads"), "Of those leads, now qualified or further"), step("Quotations", s("quotes"), None, "Quotations dated in the period, last revision only"),
              step("Accepted", s("said_yes"), s("quotes"), "Of those quotations, accepted or ordered"), step("Orders", s("orders"), s("quotes"), "Orders confirmed in the period, against the quotations of the period"), step("Invoices", s("invoices"), s("orders"), "Invoices of the period, against the orders of the period")]
    behind = [dict(label=ctx.db.get(m.User, x.user_id).name if x.user_id else ctx.db.get(m.Team, x.team_id).name if x.team_id else "Company", metric=x.metric, target=x.target, got=g, reached=p, gone=c, link="/app/sales/targets") for x, g, p, c in risks(ctx)]
    R_ = "/app/reports?key="
    kpis = [kpi("people", "Active people", len(rows), "/app/m/employee" if ctx.can("hr.view") else f"{R_}person_contribution{go}", "users"), kpi("aim", "With a target", len(aim), "/app/sales/targets", "target"), kpi("hit", "Reached the target", len(hit), f"{R_}target_result{go}", "trophy", tone="good" if hit else None),
            kpi("below", "Below the target", len(aim) - len(hit), f"{R_}target_result{go}", "trending-down", tone="warn" if len(aim) > len(hit) else None), kpi("sales", "Sales after returns", s("net"), f"{R_}person_contribution{go}", "trending-up", "money"), kpi("goal", "Target in total", s("target"), "/app/sales/targets", "target", "money"),
            kpi("share", "Target reached", pct(sum(float(r["net"]) for r in aim), s("target")), f"{R_}target_result{go}", "gauge", "pct"), kpi("got", "Collected", s("collected"), f"{R_}collection_result{go}", "wallet", "money"),
            kpi("late", "Late follow-ups", s("late"), f"{R_}followups{go}", "alarm-clock", tone="bad" if s("late") else None), kpi("risk", "Targets at risk", len(behind), "/app/sales/targets", "triangle-alert", tone="bad" if behind else None), kpi("wait", "Incentives to approve", next((x["value"] for x in runs if x["label"] == "pending_approval"), 0), "/app/sales/incentives?status=pending_approval", "stamp")]
    panels = [table("Ranking by sales", ["name|Employee|person", "department|Department|text", "team|Team|text", "net|Sales after returns|money", "target|Target|money", "reached|Reached|pct", "collected|Collected|money", "orders|Orders|qty", "visits|Visits|qty", "days|Days worked|qty", "incentive|Incentive|status"], rows, wide=True),
              table("Targets at risk", ["label|For|text", "metric|Counts|status", "target|Target|qty", "got|Reached|qty", "reached|Of target|pct", "gone|Days gone|pct"], behind, "/app/sales/targets"),
              table("Incentives by step", ["label|Status|status", "value|How many|qty", "amount|Amount|money"], [x | {"link": f"/app/sales/incentives?status={x['label']}"} for x in runs], "/app/sales/incentives"),
              table("Team against team", ["label|Team|text", "people|People|qty", "net|Sales after returns|money", "target|Target|money", "reached|Reached|pct"], [t | {"reached": pct(t["net"], t["target"])} for t in sorted(teams.values(), key=lambda t: -t["net"])], f"{R_}team_result{go}"),
              table("From lead to invoice", ["label|Step|text", "value|Count|qty", "rate|Share|pct", "rule|How it is counted|text"], funnel, f"{R_}conversion_result{go}"),
              bars("Sales by product", by("p.name"), f"{R_}person_product{go}", "money"), bars("Sales by brand", by("nullif(p.brand,'')"), f"{R_}person_brand{go}", "money"), bars("Sales by segment", by("g.name", "left join product_categories g on g.id=p.category_id"), f"{R_}person_segment{go}", "money"), bars("Sales by customer", by("k.name", "left join customers k on k.id=s.customer_id"), f"{R_}person_customer{go}", "money"),
              table("Collection", ["name|Employee|person", "collected|Collected|money", "owed|Still owed|money"], [{k: r[k] for k in ("name", "collected", "owed")} | {"link": f"{R_}collection_result{go}&owner_id={r['id']}"} for r in rows if r["collected"] or r["owed"]], f"{R_}collection_result{go}"),
              table("Payment promises", ["label|Promises for this period|text", "value|Value|qty"], [dict(label="Made", value=say["made"]), dict(label="Amount promised", value=say["amount"]), dict(label="Closed", value=say["kept"]), dict(label="Missed", value=say["missed"])], f"{R_}collection_followups{go}")]
    if cost:
        panels.append(table("Margin and discount", ["name|Employee|person", "net|Sales after returns|money", "margin|Margin|money", "share|Margin|pct", "cut|Discount given|money", "off|Discount|pct"], [dict(name=r["name"], net=r["net"], margin=r["margin"], share=pct(float(r["margin"]), float(r["known"])), cut=r["cut"], off=pct(float(r["cut"]), float(r["cut"]) + float(r["sales"]))) for r in rows if r["sales"]], f"{R_}margin_result{go}" if ctx.can("stock.cost", "sales.dashboard") else None))
    panels += [latest(ctx, "attribution", "Sales claimed by somebody else", [TITLE, WHO, STATE], "r.status in ('draft','pending_approval')"), latest(ctx, "clawback", "Goods returned after an incentive", [TITLE, WHO, "amount|Amount|money|r.amount", STATE], "r.status in ('open','draft','pending_approval')"),
               latest(ctx, "review", "Latest reviews", [WHO, "a|From|date|r.on_date", "b|To|date|r.due_on", STATE]), latest(ctx, "training", "Trainings", [TITLE, "day|Date|date|r.on_date", STATE], order="r.on_date desc")]
    return kpis, panels
