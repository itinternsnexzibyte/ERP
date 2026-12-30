"""D11, production: bills of materials in several levels, material by work order, stages in order, quality, rework, scrap and cost."""
from datetime import date, timedelta

from sqlalchemy import select

from . import models as m, stock
from .books import LABOUR, WIP, ref
from .core import D, ZERO, col, fail, notify, now, r2, r3, set_status
from .engine import R, find, make
from .flows import add, pname
from .ledger import ADJ, INV, journal

RUN = ("released", "in_progress")
n = lambda v: D(str(v or 0))


# ---------------------------------------------------------------- bills of materials
def bom_for(ctx, product_id, day=None):
    """The approved bill that counts on this day."""
    day = day or date.today()
    return next((b for b in find(ctx, "bom", R.product_id == product_id, R.status == "approved") if (not b.on_date or b.on_date <= day) and (not b.due_on or b.due_on >= day)), None)


def bom_check(ctx, x):
    lines, seen = [dict(l) for l in x.data.get("lines") or []], set()
    if x.qty is None or x.qty <= 0:
        fail("Say how many units the bill makes.")
    if x.due_on and x.on_date and x.due_on < x.on_date:
        fail("The last day is before the first.")
    for l in lines:
        if l["product_id"] in seen:
            fail(f"{pname(ctx, l['product_id'])} is there twice. Put the whole quantity on one line.")
        seen.add(l["product_id"])
        if n(l["qty"]) <= 0:
            fail("Every material needs a quantity.")
        l["stock_qty"] = float(stock.to_stock(ctx, l["product_id"], n(l["qty"]), l.get("unit")))
    x.data = {**x.data, "lines": lines}
    if not x.data.get("version"):
        x.data = {**x.data, "version": 1 + max([int(b.data.get("version") or 1) for b in find(ctx, "bom", R.product_id == x.product_id, R.id != (x.id or 0))], default=0)}
    circle(ctx, x)


def circle(ctx, x):
    """A product can never be needed to make itself, on whatever level."""
    boms = {}
    for b in find(ctx, "bom", R.status.in_(("draft", "approved")), R.id != (x.id or 0)):
        boms.setdefault(b.product_id, set()).update(l["product_id"] for l in b.data.get("lines") or [])
    todo, seen = [(l["product_id"], [x.product_id]) for l in x.data.get("lines") or []], set()
    while todo:
        p, way = todo.pop()
        if p == x.product_id:
            fail("This goes round in a circle: " + " needs ".join(pname(ctx, i) for i in [*way, p]) + ".")
        if p not in seen:
            seen.add(p)
            todo += [(c, [*way, p]) for c in boms.get(p, ())]


def bom_approve(ctx, x, _):
    bom_check(ctx, x)
    start = x.on_date or date.today()
    for b in find(ctx, "bom", R.product_id == x.product_id, R.status == "approved", R.id != x.id):
        if not b.due_on or b.due_on >= start:
            if (b.on_date or date.min) >= start:
                set_status(ctx, b, "retired", f"Replaced by {x.no}")
            else:
                b.due_on = start - timedelta(days=1)


def bom_next(ctx, x, _):
    b = make(ctx, "bom", title=x.title, product_id=x.product_id, qty=x.qty, on_date=date.today(), lines=x.data.get("lines"), route=x.data.get("route"))
    return {"open": f"/app/doc/bom/{b.id}"}


def needs(ctx, bom, qty):
    """Material for a quantity of the finished product, with the scrap allowance."""
    out, base = {}, n(bom.qty or 1)
    for l in bom.data.get("lines") or []:
        out[l["product_id"]] = out.get(l["product_id"], ZERO) + r3(n(l.get("stock_qty") or l["qty"]) * D(qty) / base * (1 + n(l.get("scrap")) / 100))
    return out


def levels(ctx, bom, qty, depth=0):
    out = []
    for p, q in needs(ctx, bom, qty).items():
        b = bom_for(ctx, p) if depth < 12 else None
        out.append(dict(name="\u2003" * depth + pname(ctx, p), need=float(q), how="Made here" if b else "Bought"))
        if b:
            out += levels(ctx, b, q, depth + 1)
    return out


def bom_panel(ctx, x):
    rows = levels(ctx, x, x.qty or 1)
    return [dict(title="All levels", columns=[col("name", "Material"), col("need", "Needed", "qty"), col("how", "Comes from")], rows=[dict(id=i, **r) for i, r in enumerate(rows)])] if any(r["how"] == "Made here" for r in rows) else []


def bom_of(ctx, x):
    b = ctx.db.get(R, x.parent_id) if x.parent_id else None
    return (b if b and b.kind == "bom" else bom_for(ctx, x.product_id)) or fail("This product has no approved bill of materials.")


# ---------------------------------------------------------------- material
def open_needs(ctx, x):
    """What a work order still has to take, after issues and substitutes."""
    done = n(x.data.get("issued_for"))
    out = needs(ctx, bom_of(ctx, x), max(x.qty - done, ZERO)) if x.qty > done else {}
    for s in x.data.get("swaps") or []:
        if not s.get("used") and s["product_id"] in out:
            out[s["product_id"]] = max(out[s["product_id"]] - n(s["qty"]), ZERO)
    return out


def held(ctx, warehouse_id, but=0):
    """Material that other released work orders still need. It is kept for them before a new one counts it as free."""
    out = {}
    for w in find(ctx, "work_order", R.status.in_(RUN), R.warehouse_id == warehouse_id, R.id != but):
        try:
            for p, q in open_needs(ctx, w).items():
                out[p] = out.get(p, ZERO) + q
        except Exception:
            continue
    return out


def shortage(ctx, x):
    need_ = open_needs(ctx, x) if x.kind == "work_order" else needs(ctx, bom_of(ctx, x), x.qty)
    ids = list(need_) or [0]
    free, inc, kept = stock.available(ctx.db, ctx.cid, ids, x.warehouse_id), stock.incoming(ctx.db, ctx.cid, ids, x.warehouse_id), held(ctx, x.warehouse_id, x.id)
    names = dict(ctx.db.execute(select(m.Product.id, m.Product.name).where(m.Product.id.in_(ids))).all())
    out = []
    for p, q in need_.items():
        left = max(free[p] - kept.get(p, ZERO), ZERO)
        out.append(dict(id=p, product_id=p, name=names[p], need=float(q), stock=float(free[p]), kept=float(kept.get(p, ZERO)), free=float(left), incoming=float(inc[p]), short=float(max(q - left - inc[p], ZERO)), how="Made here" if bom_for(ctx, p) else "Bought"))
    return out


def material_panel(ctx, x):
    if x.status in ("completed", "cancelled", "closed") or not x.qty:
        return []
    try:
        rows = shortage(ctx, x)
    except Exception:
        return []
    return [dict(title="Material still needed", columns=[col("name", "Material"), col("need", "Needed", "qty"), col("stock", "In stock", "qty"), col("kept", "Kept for other orders", "qty"), col("incoming", "Coming", "qty"), col("short", "Short", "qty"), col("how", "Comes from")], rows=rows)] if rows else []


def short_rows(ctx, x):
    try:
        return [r for r in shortage(ctx, x) if r["short"] > 0]
    except Exception:  # no approved bill yet
        return []


def is_short(ctx, x):
    return any(r["how"] == "Bought" for r in short_rows(ctx, x))


def raise_requisition(ctx, x, _):
    from .purchase_api import next_no
    Q = m.PurchaseRequisition
    if old := ctx.db.scalar(select(Q).where(Q.company_id == ctx.cid, Q.no == (x.data.get("requisition") or ""), Q.status.not_in(("rejected", "cancelled")))):
        fail(f"{old.no} already asks for this material.", 409)
    rows = [r for r in shortage(ctx, x) if r["short"] > 0]
    asked = stock.requested(ctx.db, ctx.cid, [r["product_id"] for r in rows] or [0], x.warehouse_id)
    short = [r | {"short": r["short"] - float(asked[r["product_id"]])} for r in rows if r["how"] == "Bought" and r["short"] > float(asked[r["product_id"]])]
    if not short:
        fail("Everything that is bought and short is already on a requisition. Parts made here need their own plan." if rows else "Nothing is short.")
    q = Q(company_id=ctx.cid, no=next_no(ctx, "PR"), source="production", requested_by=ctx.uid, warehouse_id=x.warehouse_id, required_on=x.due_on, status="draft", justification=f"Material for {x.no}", amount=ZERO, priority="high")
    for r in short:
        cost = ctx.db.scalar(select(m.Product.standard_cost).where(m.Product.id == r["product_id"])) or ZERO
        q.items.append(m.PurchaseRequisitionItem(product_id=r["product_id"], qty=n(r["short"]), ordered=ZERO, est_rate=cost))
        q.amount += r2(cost * n(r["short"]))
    ctx.db.add(q)
    ctx.db.flush()
    set_status(ctx, q, "draft")
    add(x, requisition=q.no)
    notify(ctx, f"Material short for {x.no}", f"{len(short)} item(s) on {q.no}", f"/app/doc/requisition/{q.id}", "warn", perm="pr.edit")


def plan_parts(ctx, x, _):
    """Parts that are short and made here get their own plan, once."""
    made = 0
    for r in shortage(ctx, x):
        if r["short"] > 0 and r["how"] == "Made here" and not find(ctx, "plan", R.product_id == r["product_id"], R.status == "planned", R.data["for_no"].astext == x.no, limit=1):
            make(ctx, "plan", title=f"Part for {x.no}", product_id=r["product_id"], qty=n(r["short"]), due_on=x.due_on, warehouse_id=x.warehouse_id, for_no=x.no)
            made += 1
    made or fail("These parts are already planned.", 409)
    return {"message": f"{made} plan(s) made."}


def plan_to_order(ctx, x, _):
    w = make(ctx, "work_order", title=x.title or pname(ctx, x.product_id), product_id=x.product_id, parent_id=bom_of(ctx, x).id, qty=x.qty, warehouse_id=x.warehouse_id, due_on=x.due_on, on_date=date.today(), plan=x.no)
    return {"open": f"/app/doc/work_order/{w.id}"}


def order_check(ctx, x):
    if x.qty is None or x.qty <= 0:
        fail("Say how many to make.")
    if x.parent_id and (b := ctx.db.get(R, x.parent_id)) and (b.product_id != x.product_id or b.status != "approved"):
        fail("Choose an approved bill of materials of this product.")


def order_new(ctx, x):
    notify(ctx, f"Work order to release: {x.no}", f"{x.title or ''}, {x.qty.normalize():f}", f"/app/doc/work_order/{x.id}", perm="make.approve")


def release(ctx, x, _):
    b = bom_of(ctx, x)
    x.parent_id = b.id
    add(x, bom_version=int(b.data.get("version") or 1))
    if short_rows(ctx, x):
        notify(ctx, f"Material is short for {x.no}", x.title or "", f"/app/doc/work_order/{x.id}", "warn", perm="make.edit", dedupe=f"short:{x.id}")


def took(x, p, q, v):
    u = {**(x.data.get("used") or {})}
    o = u.get(str(p)) or {"qty": 0, "value": 0}
    u[str(p)] = {"qty": o["qty"] + float(q), "value": round(o["value"] + float(v), 2)}
    return u


def out_of_stock(ctx, x, p, q, tag, memo):
    k = len(x.data.get("issues") or []) + 1
    v = stock.move(ctx, warehouse_id=x.warehouse_id, product_id=p, qty=-q, kind="production_out", ref=ref(x), key=f"wo:{x.id}:{k}:{p}")
    journal(ctx, ref(x), f"wo:{x.id}:issue:{k}:{p}", [(WIP, v, 0, x.no), (INV, 0, v, None)], memo)
    add(x, used=took(x, p, q, v), material_amount=r2(n(x.data.get("material_amount")) + v), issues=[*(x.data.get("issues") or []), dict(on=date.today().isoformat(), what=pname(ctx, p), qty=float(q), value=float(v), why=tag)])


def issue_material(ctx, x, given):
    qty, done = D(given.get("for_qty") or (x.qty - n(x.data.get("issued_for")))), n(x.data.get("issued_for"))
    if qty <= 0 or done + qty > x.qty:
        fail("Material for more than the ordered quantity cannot be issued. Use Issue extra material, with its reason.")
    swaps = [dict(s) for s in x.data.get("swaps") or []]
    for p, q in needs(ctx, bom_of(ctx, x), qty).items():
        for s in swaps:
            if s["product_id"] == p and not s.get("used") and q > 0:
                t = min(q, n(s["qty"]))
                q -= t
                s["qty"] = float(n(s["qty"]) - t)
                s["used"] = not s["qty"]
        if q > 0:
            out_of_stock(ctx, x, p, q, f"For {qty.normalize():f}", f"Material for {x.no}")
    add(x, issued_for=done + qty, swaps=swaps)


def extra(ctx, x, given):
    if given.get("instead_of"):
        given["instead_of"] in open_needs(ctx, x) or fail(f"{pname(ctx, given['instead_of'])} is not needed any more on this order.")
        n(given.get("instead_qty")) > 0 or fail("Say how much of the planned material it replaces.")
        add(x, swaps=[*(x.data.get("swaps") or []), dict(product_id=given["instead_of"], qty=float(given["instead_qty"]), by=given["material"], why=given["reason"])])
    out_of_stock(ctx, x, given["material"], given["quantity"], ("Instead of " + pname(ctx, given["instead_of"]) + ": " if given.get("instead_of") else "Extra: ") + given["reason"], f"Extra material for {x.no}")


def give_back(ctx, x, given):
    """Material that was not used goes back at the cost it left with."""
    u = (x.data.get("used") or {}).get(str(given["material"])) or fail("This material was not issued to this order.")
    q = given["quantity"]
    if q > n(u["qty"]):
        fail(f"Only {u['qty']:g} was issued.")
    cost, k = n(u["value"]) / n(u["qty"]), len(x.data.get("issues") or []) + 1
    v = r2(cost * q)
    posted = stock.move(ctx, warehouse_id=x.warehouse_id, product_id=given["material"], qty=q, kind="production_back", ref=ref(x), key=f"wo:{x.id}:{k}:back", unit_cost=cost)
    journal(ctx, ref(x), f"wo:{x.id}:back:{k}", [(INV, posted, 0, None), (ADJ, max(v - posted, ZERO), max(posted - v, ZERO), None), (WIP, 0, v, x.no)], f"Material back from {x.no}")
    add(x, used=took(x, given["material"], -q, -v), material_amount=r2(n(x.data.get("material_amount")) - v), issues=[*(x.data.get("issues") or []), dict(on=date.today().isoformat(), what=pname(ctx, given["material"]), qty=-float(q), value=-float(v), why=f"Came back: {given['reason']}")])


def scrap(ctx, x, given):
    """Material lost while working. Its cost leaves the order and shows as a loss."""
    u = (x.data.get("used") or {}).get(str(given["material"])) or fail("This material was not issued to this order.")
    q = given["quantity"]
    gone = sum((n(s["qty"]) for s in x.data.get("scrap") or [] if s["product_id"] == given["material"]), ZERO)
    if gone + q > n(u["qty"]):
        fail("This is more than was issued.")
    v = r2(n(u["value"]) / n(u["qty"]) * q)
    journal(ctx, ref(x), f"wo:{x.id}:scrap:{len(x.data.get('scrap') or []) + 1}", [(ADJ, v, 0, None), (WIP, 0, v, x.no)], f"Scrap on {x.no}: {given['reason']}")
    add(x, scrap_amount=r2(n(x.data.get("scrap_amount")) + v), scrap=[*(x.data.get("scrap") or []), dict(on=date.today().isoformat(), product_id=given["material"], what=pname(ctx, given["material"]), qty=float(q), value=float(v), why=given["reason"], by=ctx.user.name)])


# ---------------------------------------------------------------- stages and quality
def route_of(ctx, x):
    b = ctx.db.get(R, x.parent_id) if x.parent_id else None
    return (b.data.get("route") or []) if b and b.kind == "bom" else []


def tallied(x, stage):
    log = [l for l in x.data.get("log") or [] if l["stage"].lower() == stage.lower()]
    s = lambda k: sum((n(l.get(k)) for l in log), ZERO)
    return dict(good=s("good"), rejected=s("rejected"), rework=s("rework") - s("reworked"))


def waiting_checks(ctx, x, stage=None):
    return [c for c in find(ctx, "quality", R.parent_id == x.id, R.status.in_(("open", "nonconforming"))) if not stage or (c.data.get("at_stage") or "").lower() == stage.lower()]


def progress(ctx, x, given):
    """Stages of the bill go in their order: a stage never has more pieces than the one before passed on."""
    route, stage = route_of(ctx, x), given["stage"].strip()
    names, minutes = [r["stage"] for r in route], n(given.get("minutes"))
    good, bad, again, fixed = (n(given.get(k)) for k in ("good", "rejected", "rework", "reworked"))
    if good + bad + again + fixed + minutes <= 0:
        fail("Enter a quantity or minutes.")
    centre, check = given.get("centre"), False
    if route:
        i = next((i for i, s in enumerate(names) if s.lower() == stage.lower()), None)
        if i is None:
            fail(f"The stages of this product are {', '.join(names)}.")
        stage, centre, check = names[i], centre or route[i].get("centre"), route[i].get("check")
        so_far, limit = tallied(x, stage), n(x.data.get("issued_for"))
        if i:
            if waiting_checks(ctx, x, names[i - 1]):
                fail(f"The quality check after {names[i - 1]} is still open.")
            limit = tallied(x, names[i - 1])["good"]
        if so_far["good"] + so_far["rejected"] + so_far["rework"] + good + bad + again - fixed > limit:
            fail(f"Only {limit.normalize():f} came from {names[i - 1]}." if i else f"Material was issued for {limit.normalize():f} only.")
    if fixed and fixed > tallied(x, stage)["rework"]:
        fail("More was reworked than waits for rework at this stage.")
    if fixed and good + bad < fixed:
        fail("Reworked pieces are good or rejected in the end. Enter them there too.")
    c = ctx.db.get(R, centre) if centre else None
    if c and c.status != "active":
        fail(f"{c.title} is switched off.")
    cost = r2(n((c.data if c else {}).get("rate")) * minutes / 60)
    more = r2(cost * n(ctx.setting("overhead_pct")) / 100)
    log = [*(x.data.get("log") or []), dict(on=date.today().isoformat(), stage=stage, by=ctx.user.name, centre=c.title if c else None, good=float(good), rejected=float(bad), rework=float(again), reworked=float(fixed), minutes=float(minutes), cost=float(cost), overhead=float(more), note=given.get("note"))]
    if cost:
        journal(ctx, ref(x), f"wo:{x.id}:labour:{len(log)}", [(WIP, cost + more, 0, x.no), (LABOUR, 0, cost + more, None)], f"Labour{' and overhead' if more else ''} on {x.no}")
    add(x, log=log, labour_amount=r2(n(x.data.get("labour_amount")) + cost), overhead_amount=r2(n(x.data.get("overhead_amount")) + more), stage=stage)
    if check and good:
        q = make(ctx, "quality", title=f"{x.no}: {stage}", stage="in_process", product_id=x.product_id, parent_id=x.id, on_date=date.today(), qty=good, at_stage=stage)
        notify(ctx, f"Quality check: {x.no}, {stage}", f"{good.normalize():f} pieces", f"/app/doc/quality/{q.id}", perm="make.edit")
    if again:
        notify(ctx, f"Rework on {x.no}", f"{again.normalize():f} at {stage}", f"/app/doc/work_order/{x.id}", "warn", perm="make.edit")


def quality_check(ctx, x):
    if n(x.data.get("passed")) + n(x.data.get("rejected")) > n(x.qty if x.qty is not None else x.data.get("qty")) > 0:
        fail("Passed and rejected are more than was checked.")


def spent(x):
    return sum((n(x.data.get(k)) for k in ("material_amount", "labour_amount", "overhead_amount")), ZERO) - n(x.data.get("scrap_amount")) - n(x.data.get("finished_amount"))


def receive_finished(ctx, x, given):
    got, good, route = n(x.data.get("received")), given["good"], route_of(ctx, x)
    if good <= 0 or got + good > x.qty:
        fail("This is more than was ordered.")
    if not x.data.get("issued_for"):
        fail("Issue the material first.")
    if route:
        done = tallied(x, route[-1]["stage"])["good"]
        if got + good > done:
            fail(f"Only {(done - got).normalize():f} have passed the last stage, {route[-1]['stage']}.")
    if c := waiting_checks(ctx, x):
        fail(f"Quality check {c[0].no} is not finished yet.")
    left = x.qty - got
    last = good == left
    if last and any(tallied(x, s["stage"])["rework"] > 0 for s in route):
        fail("Some pieces still wait for rework.")
    cost, k = spent(x), len(x.data.get("receipts") or []) + 1
    value = cost if last else r2(cost * good / left)
    posted = stock.move(ctx, warehouse_id=x.warehouse_id, product_id=x.product_id, qty=good, kind="production_in", ref=ref(x), key=f"wo:{x.id}:in:{k}", unit_cost=value / good)
    journal(ctx, ref(x), f"wo:{x.id}:in:{k}", [(INV, posted, 0, None), (ADJ, max(value - posted, ZERO), max(posted - value, ZERO), None), (WIP, 0, value, x.no)], f"Finished goods from {x.no}")
    add(x, received=got + good, finished_amount=n(x.data.get("finished_amount")) + value, receipts=[*(x.data.get("receipts") or []), dict(on=date.today().isoformat(), qty=float(good), value=float(value))])
    if last:
        x.posted_at = now()
        set_status(ctx, x, "completed")
        notify(ctx, f"{x.no} is finished", f"{x.qty.normalize():f} {x.title or ''}", f"/app/doc/work_order/{x.id}", "good", perm="make.edit")


def close_short(ctx, x, given):
    """Stop early. What is still in progress and not turned into goods is written off, not hidden."""
    if (left := r2(spent(x))) > 0:
        journal(ctx, ref(x), f"wo:{x.id}:loss", [(ADJ, left, 0, None), (WIP, 0, left, x.no)], f"Written off on {x.no}: {given['reason']}")
        add(x, written_off_amount=left)


def work_panels(ctx, x):
    d, log, see = x.data, x.data.get("log") or [], ctx.can("stock.cost")
    out, route = [*material_panel(ctx, x)], route_of(ctx, x)
    if route:
        out.append(dict(title="Way through the workshop", columns=[col("stage", "Stage"), col("good", "Good", "qty"), col("rejected", "Rejected", "qty"), col("rework", "Waits for rework", "qty"), col("check", "Quality check")], rows=[dict(id=i, stage=s["stage"], **tallied(x, s["stage"]), check="Open" if waiting_checks(ctx, x, s["stage"]) else "Yes" if s.get("check") else "") for i, s in enumerate(route)]))
    if see:
        cost = [("Material", d.get("material_amount")), ("Labour", d.get("labour_amount")), ("Overhead", d.get("overhead_amount")), ("Scrap taken out", d.get("scrap_amount")), ("Moved to finished goods", d.get("finished_amount"))]
        b = ctx.db.get(R, x.parent_id) if x.parent_id else None
        if b and b.kind == "bom" and x.qty:
            P = dict(ctx.db.execute(select(m.Product.id, m.Product.standard_cost).where(m.Product.id.in_([l["product_id"] for l in b.data.get("lines") or []]))).all())
            std = float(sum((q * (P.get(p) or 0) for p, q in needs(ctx, b, x.qty).items()), ZERO))
            work = sum(float(n((c.data if (c := ctx.db.get(R, s["centre"])) else {}).get("rate")) * n(s.get("minutes")) * x.qty / 60) for s in route if s.get("centre"))
            cost += [("Planned material", round(std, 2)), ("Difference in material", round((d.get("material_amount") or 0) - std, 2)), *([("Planned labour", round(work, 2)), ("Difference in labour", round((d.get("labour_amount") or 0) - work, 2))] if work else [])]
        out.append(dict(title="Cost sheet", columns=[col("name", "Cost"), col("value", "Amount", "money")], rows=[dict(id=i, name=a, value=b or 0) for i, (a, b) in enumerate(cost)]))
    money = [col("value", "Cost", "money")] if see else []
    if d.get("issues"):
        out.append(dict(title="Material taken and given back", columns=[col("on", "Date", "date"), col("what", "Material"), col("qty", "Quantity", "qty"), col("why", "Why"), *money], rows=[dict(id=i, **{"what": "All material", "why": ""} | l) for i, l in enumerate(d["issues"])]))
    if d.get("scrap"):
        out.append(dict(title="Scrap", columns=[col("on", "Date", "date"), col("what", "Material"), col("qty", "Quantity", "qty"), col("why", "Why"), col("by", "By", "person"), *money], rows=[dict(id=i, **l) for i, l in enumerate(d["scrap"])]))
    if log:
        out.append(dict(title="Stages", columns=[col("on", "Date", "date"), col("stage", "Stage"), col("by", "By", "person"), col("good", "Good", "qty"), col("rejected", "Rejected", "qty"), col("rework", "Rework", "qty"), col("reworked", "Reworked", "qty"), col("minutes", "Minutes", "qty"), *([col("cost", "Cost", "money")] if see else [])], rows=[dict(id=i, **l) for i, l in enumerate(log)]))
    return out


# ---------------------------------------------------------------- what the regular check tells people, and the dashboard
def remind(ctx):
    t = date.today()
    for w in find(ctx, "work_order", R.status.in_(("planned", *RUN))):
        if w.due_on and w.due_on < t:
            notify(ctx, f"{w.no} is late", f"{w.title or ''}, due {w.due_on:%d %b}", f"/app/doc/work_order/{w.id}", "bad", perm="make.edit", dedupe=f"late-wo:{w.id}:{t:%G%V}")
        if w.status == "released" and w.on_date and w.on_date < t and not w.data.get("issued_for"):
            notify(ctx, f"No material issued yet: {w.no}", w.title or "", f"/app/doc/work_order/{w.id}", "warn", perm="make.edit", dedupe=f"issue-wo:{w.id}")
    for c in find(ctx, "quality", R.status == "open", R.on_date < t):
        notify(ctx, f"Quality check waits: {c.title}", "", f"/app/doc/quality/{c.id}", "warn", perm="make.edit", dedupe=f"check:{c.id}")


def options(ctx):
    pick = lambda M, *w: [dict(value=i, label=l) for i, l in ctx.db.execute(select(M.id, M.name).where(*w).order_by(M.name).limit(1000))]
    return [dict(key="product_id", label="Product", options=pick(m.Product, m.Product.id.in_(select(R.product_id).where(R.company_id == ctx.cid, R.kind == "work_order")))), dict(key="warehouse_id", label="Warehouse", options=pick(m.Warehouse, m.Warehouse.company_id == ctx.cid))]


def board(ctx, a, b, f):
    from . import books, mis
    from .boards_api import AMOUNT, DUE, STATE, TITLE, bars, latest, months, rec, table, tally
    from .dash_api import kpi
    pick = "".join(f" and r.{k}={int(v)}" for k, v in f.items())
    P = f"and r.product_id={int(f['product_id'])}" if f.get("product_id") else ""
    W, see = "/app/m/work_order", ctx.can("stock.cost")
    work = lambda st, more="true", v="count(*)": rec(ctx, "work_order", f"r.status in ({st}) and {more}{pick}", v)
    run = "'released','in_progress'"
    orders = [w for w in find(ctx, "work_order", R.status.in_(("planned", *RUN)), *[getattr(R, k) == v for k, v in f.items()], order=R.due_on)]
    mats, short, wait = {}, [], 0
    for w in orders:
        try:
            rows = shortage(ctx, w)
        except Exception:
            continue
        wait += sum(tallied(w, s)["rework"] for s in {l["stage"] for l in w.data.get("log") or []})
        if any(r["short"] > 0 for r in rows):
            short.append(w)
        for r in rows:
            o = mats.setdefault(r["product_id"], dict(name=r["name"], need=0, issued=0, stock=r["stock"], incoming=r["incoming"], short=0))
            o["need"] += r["need"]
            o["short"] = max(o["short"], r["short"])
    for w in orders:
        for p, u in (w.data.get("used") or {}).items():
            if int(p) in mats:
                mats[int(p)]["issued"] += u["qty"]
    for o in mats.values():
        o["short"] = max(o["need"] - o["stock"] - o["incoming"], 0)
    late, open_ = work("'planned'," + run, "r.due_on<current_date"), rec(ctx, "quality", f"r.status='open' {P}")
    got = lambda k: rec(ctx, "quality", f"r.on_date between :a and :b {P}", f"sum(coalesce((r.data->>'{k}')::numeric,0))", a=a, b=b)
    good, bad = got("passed"), got("rejected")
    cost = [dict(label=w.no, about=w.title, plan=next((r["value"] for p in work_panels(ctx, w) if p["title"] == "Cost sheet" for r in p["rows"] if r["name"] == "Planned material"), None), mat=w.data.get("material_amount"), lab=w.data.get("labour_amount"), wip=float(spent(w)), link=f"/app/doc/work_order/{w.id}") for w in orders if w.data.get("material_amount")][:12] if see else []
    return [kpi("plan", "Planned", rec(ctx, "plan", f"r.status='planned'{pick}"), "/app/m/plan?status=planned", "calendar-range"), kpi("ask", "Waiting for release", work("'planned'"), f"{W}?status=planned", "stamp"), kpi("run", "Running", work(run), f"{W}?status=released,in_progress", "factory"), kpi("done", "Finished in the period", work("'completed'", f"r.posted_at::date between '{a}' and '{b}'"), f"{W}?status=completed", "badge-check"),
            kpi("late", "Behind schedule", late, f"{W}?status=planned,released,in_progress&overdue=1", "alarm-clock", tone="bad" if late else None), kpi("short", "Orders short of material", len(short), "/app/reports?key=material_short", "package-x", tone="bad" if short else None), kpi("check", "Quality checks open", open_, "/app/m/quality?status=open", "microscope", tone="warn" if open_ else None), kpi("rework", "Pieces to rework", wait, "/app/reports?key=rework_scrap", "repeat", "qty"),
            kpi("made", "Units finished", rec(ctx, "work_order", f"true{pick}", "sum((select sum((x->>'qty')::numeric) from jsonb_array_elements(coalesce(r.data->'receipts','[]')) x where (x->>'on')::date between :a and :b))", a=a, b=b), "/app/reports?key=production_register", "package-check", "qty"), *([kpi("wip", "Work in progress", mis.ledger(ctx, books.WIP, date.today()), "/app/reports?key=wip_register", "layers", "money")] if see else []),
            kpi("rate", "Passed quality", round(good / (good + bad) * 100, 1) if good + bad else None, "/app/m/quality", "badge-check", "pct", hint=None if good + bad else "No checks in this period"), kpi("down", "Minutes lost", rec(ctx, "downtime", "r.on_date between :a and :b", "sum((r.data->>'minutes')::numeric)", a=a, b=b), "/app/m/downtime", "timer-off", "qty")], [
        latest(ctx, "work_order", "Work orders", ["product|Product|text|p.name", "qty|To make|qty|r.qty", "got|Finished|qty|coalesce((r.data->>'received')::numeric,0)", "stage|Stage|text|r.data->>'stage'", DUE, STATE], f"r.status in ('planned','released','in_progress'){pick}", "r.due_on nulls last", limit=12),
        table("Material for all open orders", ["name|Material|text", "need|Still needed|qty", "issued|Issued|qty", "stock|In stock|qty", "incoming|Coming|qty", "short|Short|qty"], sorted(mats.values(), key=lambda o: -o["short"])[:15], "/app/reports?key=material_use"),
        bars("Work orders by status", tally(ctx, "work_order", where=f"true{pick}"), W), latest(ctx, "plan", "Plan", ["product|Product|text|p.name", "qty|Quantity|qty|r.qty", DUE, STATE], f"r.status='planned'{pick}", "r.due_on"),
        latest(ctx, "quality", "Quality checks", [TITLE, "product|Product|text|p.name", "ok|Passed|qty|(r.data->>'passed')::numeric", "bad|Rejected|qty|(r.data->>'rejected')::numeric", STATE], f"true {P}", "(r.status='open') desc, r.id desc"), bars("Minutes lost by reason", tally(ctx, "downtime", "r.title", "r.on_date between :a and :b", "sum((r.data->>'minutes')::numeric)", a=a, b=b), "/app/m/downtime"),
        *([table("Cost of running orders", ["label|Order|text", "about|For|text", "plan|Planned material|money", "mat|Material|money", "lab|Labour|money", "wip|In progress|money"], cost, "/app/reports?key=work_cost")] if see else []), months(ctx, "Units finished by month", f"select (x->>'on')::date d, (x->>'qty')::numeric v from records r, jsonb_array_elements(coalesce(r.data->'receipts','[]')) x where r.company_id=:cid and r.kind='work_order'{pick}", "qty", W)]
