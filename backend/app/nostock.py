"""When a quotation asks for more than is in stock, Inventory gets a ticket for each missing product."""
from datetime import date

from sqlalchemy import select

from . import models as m, stock
from .core import D, ON_STATUS, ZERO, next_no, notify, r2, set_status, submit
from .engine import R, find, make

KIND = "stock_ticket"
LIVE = ("open", "buying")
num = lambda v: f"{D(str(v)).normalize():f}"


def tickets(ctx, quote):
    return find(ctx, KIND, R.dedupe.like(f"{quote.no}:%"))


def raise_tickets(ctx, quote):
    """Called whenever a quotation is saved. One ticket for each product, kept up to date when the quotation changes."""
    ctx.db.flush()
    need = {}
    for i in quote.items:
        need[i.product_id] = need.get(i.product_id, ZERO) + D(str(i.qty))
    free, have = stock.available(ctx.db, ctx.cid, list(need)), {x.product_id: x for x in tickets(ctx, quote)}
    P = {p.id: p for p in ctx.db.scalars(select(m.Product).where(m.Product.id.in_(list(need))))}
    fresh, out = [], []
    for pid, want in need.items():
        got = max(D(str(free[pid])), ZERO)
        short, x = want - got, have.pop(pid, None)
        if short <= 0:
            if x and x.status == "open":
                set_status(ctx, x, "cancelled", "The quotation no longer needs it")
            continue
        title = f"{P[pid].name}: {num(short)} out of stock"[:300]
        if not x:
            x = make(ctx, KIND, title=title, product_id=pid, customer_id=quote.customer_id, user_id=quote.owner_id, qty=short, needed=float(want), free=float(got), quotation=quote.no, on_date=date.today(), dedupe_on=f"{quote.no}:{pid}")
            fresh.append(x)
        else:
            more = short > (x.qty or ZERO) or x.status not in LIVE
            x.title, x.qty, x.data = title, short, {**x.data, "needed": float(want), "free": float(got)}
            if x.status not in LIVE:
                set_status(ctx, x, "open", "Needed again")
            if more:
                fresh.append(x)
        out.append(x)
    for x in have.values():  # products taken off the quotation
        if x.status == "open":
            set_status(ctx, x, "cancelled", "Taken off the quotation")
    if fresh:
        lines = "; ".join(f"{P[x.product_id].name}: {num(x.data['needed'])} asked, {num(x.data['free'])} in stock, {num(x.qty)} missing" for x in fresh)
        notify(ctx, f"No stock for {quote.no}", lines, f"/app/doc/{KIND}/{fresh[0].id}" if len(fresh) == 1 else f"/app/m/{KIND}?status=open", "bad", perm="inventory.dashboard")
    return [dict(id=x.id, no=x.no) for x in out]


def tell_sales(ctx, x, title, body, tone):
    q = ctx.db.scalar(select(m.Quotation).where(m.Quotation.company_id == ctx.cid, m.Quotation.no == x.data.get("quotation")).order_by(m.Quotation.revision.desc()).limit(1))
    notify(ctx, title, body, f"/app/doc/quotation/{q.id}" if q else None, tone, users=[x.user_id])


def buy(ctx, x, given):
    """Inventory asks Purchase for the missing quantity."""
    from .purchase_api import ReqLine, req_items
    wh = ctx.get(m.Warehouse, int(given["warehouse"]))
    r = m.PurchaseRequisition(company_id=ctx.cid, no=next_no(ctx, "PR"), source="shortage", requested_by=ctx.uid, warehouse_id=wh.id, status="draft", priority="high", justification=f"{x.no}: out of stock on {x.data.get('quotation')}",
                              items=req_items(ctx, [ReqLine(product_id=x.product_id, qty=x.qty)]))
    r.amount = sum((r2(i.qty * i.est_rate) for i in r.items), ZERO)
    ctx.db.add(r)
    ctx.db.flush()
    submit(ctx, r, r.amount, "No stock for a quotation")
    notify(ctx, f"New shortage requisition {r.no}", x.title, f"/app/doc/requisition/{r.id}", "warn", perm="rfq.edit")
    x.data = {**x.data, "request": r.no}
    tell_sales(ctx, x, x.title, f"Inventory has asked Purchase to buy it. Request {r.no}.", "info")
    return {"message": f"Request {r.no} went to Purchase."}


def ready(ctx, x, _):
    tell_sales(ctx, x, f"Now in stock for {x.data.get('quotation')}", f"{x.title.rsplit(':', 1)[0]} is available.", "good")


def cannot(ctx, x, given):
    tell_sales(ctx, x, f"No stock for {x.data.get('quotation')}", f"{x.title}. Inventory cannot get it: {given.get('reason') or given.get('note') or ''}", "bad")


def arrived(ctx, product_ids):
    """New stock closes the tickets that it covers, oldest first."""
    rows = find(ctx, KIND, R.product_id.in_(list(product_ids)), R.status.in_(LIVE), order=R.id)
    if not rows:
        return
    left = {k: D(str(v)) for k, v in stock.available(ctx.db, ctx.cid, list(product_ids)).items()}
    for x in rows:
        want = D(str(x.data["needed"]))
        if left.get(x.product_id, ZERO) >= want:
            left[x.product_id] -= want
            set_status(ctx, x, "available", "Stock has arrived")
            ready(ctx, x, {})


def quote_ended(ctx, kind, doc, to):
    if kind == "quotation" and to in ("rejected", "expired"):
        for x in tickets(ctx, doc):
            if x.status == "open":
                set_status(ctx, x, "cancelled", f"{doc.no} is {to}")


ON_STATUS.append(quote_ended)
