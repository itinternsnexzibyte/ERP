"""Dealer portal. Every query is tied to the signed-in dealer's own customer record. A dealer asks; the company confirms."""
from dataclasses import replace
from datetime import date
from types import SimpleNamespace

from fastapi import APIRouter, Body, Depends
from sqlalchemy import func, or_, select

from . import docs_api, flows, models as m, photos
from .core import C, Ctx, ListQ, fail, listing, need, notify
from .dash_api import kpi
from .engine import R, find, make
from .ledger import OWED
from .sales_api import LineIn, OrderIn, create_order, price_for

api = APIRouter(prefix="/dealer", tags=["Dealer portal"])
use = need("dealer.use")
O, I = m.SalesOrder, m.SalesInvoice


def me(ctx):
    return ctx.get(m.Customer, ctx.profile.customer_id or fail("This login is not linked to a dealer.", 403))


@api.get("/dashboard")
def dashboard(ctx: Ctx = use):
    db, k = ctx.db, me(ctx)
    mine = [I.company_id == ctx.cid, I.customer_id == k.id]
    owed, late = db.execute(select(func.coalesce(func.sum(OWED), 0), func.coalesce(func.sum(OWED).filter(I.due_on < date.today()), 0)).where(*mine)).one()
    busy = O.status.in_(("draft", "pending_approval", "confirmed", "processing"))
    n, worth = db.execute(select(func.count(), func.coalesce(func.sum(O.total), 0)).where(O.company_id == ctx.cid, O.customer_id == k.id, busy)).one()
    held = sum((float(x.data.get("left") or 0) for x in find(ctx, "advance", R.status == "active", R.customer_id == k.id)), 0.0)
    month = func.to_char(I.invoice_on, "YYYY-MM")
    t = find(ctx, "dealer_target", R.status == "active", R.customer_id == k.id, R.on_date <= date.today(), R.due_on >= date.today())
    goals = [dict(title=x.title or "Target", target=x.amount, ends=x.due_on, done=db.scalar(select(func.coalesce(func.sum(I.subtotal), 0)).where(*mine, I.invoice_on.between(x.on_date, x.due_on)))) for x in t]
    kpis = [kpi("owed", "You owe", owed, "/dealer/invoices?open=1", "wallet", "money"), kpi("late", "Past due", late, "/dealer/invoices?overdue=1", "alarm-clock", "money", tone="bad" if late else None), kpi("orders", "Orders under way", n, "/dealer/orders", "shopping-cart"),
            kpi("room", "Credit left", max(float(k.credit_limit - owed - worth), 0) if k.credit_limit else None, "/dealer/invoices", "gauge", "money", hint=None if k.credit_limit else "No limit is set"), kpi("held", "Advance with us", held, "/dealer/payments", "hand-coins", "money"), kpi("tickets", "Open questions", len(find(ctx, "ticket", R.customer_id == k.id, R.status == "open")), "/dealer/tickets", "message-square")]
    return dict(name=k.name, person=ctx.user.name, kpis=kpis, targets=goals, schemes=schemes(ctx)["items"], bought=[dict(label=a, value=b) for a, b in db.execute(select(month, func.sum(I.subtotal)).where(*mine).group_by(month).order_by(month.desc()).limit(12)).all()][::-1])


@api.get("/schemes")
def schemes(ctx: Ctx = use):
    k, t, out = me(ctx), date.today(), []
    for x in find(ctx, "scheme", R.status == "active", R.on_date <= t, R.due_on >= t, or_(R.customer_id.is_(None), R.customer_id == k.id)):
        if x.data.get("category") and x.data["category"].lower() != (k.category or "").lower():
            continue
        r = next(iter(flows.scheme_rows(ctx, x, k.id)), None)
        out.append(dict(id=x.id, title=x.title, ends=x.due_on, terms=x.data.get("terms"), slabs=x.data["lines"], bought=r["sold"] if r else 0, rate=r["pct"] if r else 0, earned=r["earned"] if r else 0, more=r["more"] if r else (min(s["from_amount"] for s in x.data["lines"]) if x.data["lines"] else None)))
    return {"items": out}


@api.get("/products")
def products(search: str = "", category_id: int | None = None, page: int = 1, ctx: Ctx = use):
    """The catalogue at this dealer's own price. Stock is shown as available or not, never as a count."""
    k, P, B, G = me(ctx), m.Product, m.StockBalance, m.ProductCategory
    where = [P.active, *([P.category_id == category_id] if category_id else []), *[or_(P.name.ilike(f"%{w}%"), P.sku.ilike(f"%{w}%"), P.brand.ilike(f"%{w}%")) for w in search.split()[:5]]]
    free = select(func.coalesce(func.sum(B.on_hand - B.reserved - B.blocked), 0)).where(B.product_id == P.id, B.company_id == ctx.cid).correlate(P).scalar_subquery()
    rows = ctx.db.execute(select(P, m.ProductUnit.code, free).join(m.ProductUnit, m.ProductUnit.id == P.unit_id).where(*where).order_by(P.name).offset((max(page, 1) - 1) * 24).limit(24)).all()
    return {"total": ctx.db.scalar(select(func.count()).select_from(P).where(*where)), "categories": [dict(value=a, label=b) for a, b in ctx.db.execute(select(G.id, G.name).where(G.id.in_(select(P.category_id).where(P.active))).order_by(G.name))],
            "items": [dict(id=p.id, sku=p.sku, name=p.name, brand=p.brand, unit=u, tax=p.tax_rate, photo=photos.link_of(p), price=price_for(ctx, p, k, 1) or None, stock="available" if f > 0 else "to_order") for p, u, f in rows]}


@api.post("/orders")
def place(items: list[LineIn] = Body(min_length=1), deliver_by: date | None = Body(None), delivery_address: str | None = Body(None, max_length=600), customer_ref: str | None = Body(None, max_length=80), notes: str | None = Body(None, max_length=1000), ctx: Ctx = use):
    k = me(ctx)
    if deliver_by and deliver_by < date.today():
        fail("The delivery date is in the past.")
    w = ctx.db.scalar(select(m.Warehouse.id).where(m.Warehouse.company_id == ctx.cid, m.Warehouse.active).order_by(m.Warehouse.id).limit(1)) or fail("The company cannot take orders yet.", 409)
    plain = [LineIn(product_id=l.product_id, qty=l.qty) for l in items]  # the price is ours, whatever the browser sent
    for l in plain:
        p = ctx.db.get(m.Product, l.product_id)
        if p and not price_for(ctx, p, k, l.qty):
            fail(f"{p.name} has no price yet. Ask your salesperson.")
    seller = replace(ctx, perms={"order.edit"}, role=SimpleNamespace(key="dealer", scope="all"))
    o = create_order(OrderIn(customer_id=k.id, warehouse_id=w, deliver_by=deliver_by, delivery_address=delivery_address, customer_ref=customer_ref, notes=notes, items=plain), seller)
    x = ctx.db.get(O, o["id"])
    x.owner_id = k.owner_id or x.owner_id
    notify(ctx, f"Dealer order {x.no} from {k.name}", f"{x.total:,.2f}. Check it and confirm.", f"/app/doc/order/{x.id}", "warn", users=[k.owner_id] if k.owner_id else [], perm="order.confirm")
    return {"id": x.id, "message": f"Order {x.no} was sent. We will confirm it soon.", "open": f"/dealer/doc/order/{x.id}"}


@api.get("/orders")
def orders(q: ListQ = Depends(), ctx: Ctx = use):
    return listing(ctx, q, "My orders", [C("id", "", O.id, show=False), C("no", "Order", O.no, "doc:order"), C("order_on", "Date", O.order_on, "date"), C("customer_ref", "Your reference", O.customer_ref), C("deliver_by", "Deliver by", O.deliver_by, "date"), C("total", "Total", O.total, "money", total=True), C("status", "Status", O.status, "status")],
                   O, [O.company_id == ctx.cid, O.customer_id == me(ctx).id], [O.no, O.customer_ref], {"status": O.status}, O.order_on)


@api.get("/invoices")
def invoices(q: ListQ = Depends(), ctx: Ctx = use):
    return listing(ctx, q, "My invoices", [C("id", "", I.id, show=False), C("no", "Invoice", I.no, "doc:invoice"), C("invoice_on", "Date", I.invoice_on, "date"), C("due_on", "Due", I.due_on, "date"), C("total", "Total", I.total, "money", total=True), C("owed", "Still to pay", OWED, "money", total=True), C("status", "Status", I.status, "status")],
                   I, [I.company_id == ctx.cid, I.customer_id == me(ctx).id], [I.no], {"status": I.status, "open": lambda v: OWED > 0, "overdue": lambda v: (OWED > 0) & (I.due_on < date.today())}, I.invoice_on)


@api.get("/statement")
def statement(ctx: Ctx = use):
    """Bills, payments and credits in date order with the running balance."""
    from .mis import q
    rows, left = q(ctx, """select on_, what, no, billed, paid from (select invoice_on on_, case kind when 'debit_note' then 'Debit note' else 'Invoice' end what, no, total billed, 0::numeric paid, 0 s from sales_invoices where company_id=:cid and customer_id=:k
        union all select received_on, 'Payment', no, 0, amount+discount, 1 from receipts where company_id=:cid and customer_id=:k and status='posted'
        union all select posted_at::date, 'Credit note', no, 0, amount, 1 from sales_returns where company_id=:cid and customer_id=:k and posted_at is not null
        union all select on_date, 'Credit note', no, 0, amount+round(amount*coalesce((data->>'tax_rate')::numeric,0)/100,2), 1 from records where company_id=:cid and customer_id=:k and kind='note' and status='posted' and data->>'type'='customer_credit') x order by on_, s, no""", k=me(ctx).id), 0.0
    for i, r in enumerate(rows):
        left += float(r["billed"] or 0) - float(r["paid"] or 0)
        r.update(id=i, date=r.pop("on_"), balance=round(left, 2))
    return dict(items=rows[::-1][:500], balance=round(left, 2))


@api.get("/payments")
def payments(ctx: Ctx = use):
    return {"items": [dict(id=x.id, no=x.no, on=x.on_date, amount=x.amount, method=x.data["method"], reference=x.data["reference"], status=x.status, reason=x.data.get("reason")) for x in find(ctx, "dealer_payment", R.customer_id == me(ctx).id, order=R.id.desc(), limit=200)]}


@api.post("/payments")
def pay(values: dict = Body(), ctx: Ctx = use):
    k = me(ctx)
    ref = str(values.get("reference") or "").strip()
    if ref and find(ctx, "dealer_payment", R.customer_id == k.id, R.data["reference"].astext == ref, R.status != "rejected"):
        fail("You have already sent this reference.", 409)
    x = make(ctx, "dealer_payment", customer_id=k.id, **{f: values.get(f) for f in ("on_date", "amount", "method", "reference", "title")})
    if x.on_date > date.today():
        fail("The date is in the future.")
    if x.amount <= 0:
        fail("Enter the amount you paid.")
    notify(ctx, f"{k.name} says {x.amount:,.2f} was paid", f"Reference {ref}. Check the bank, then verify it.", f"/app/doc/dealer_payment/{x.id}", "warn", perm="receipt.post")
    return {"message": "Sent. It counts once our accounts team has found it in the bank."}


@api.get("/tickets")
def tickets(ctx: Ctx = use):
    return {"items": [dict(id=x.id, no=x.no, title=x.title, type=x.data.get("type"), details=x.data.get("details"), answer=x.data.get("answer") or x.data.get("note"), status=x.status, on=x.created_at) for x in find(ctx, "ticket", R.customer_id == me(ctx).id, order=R.id.desc(), limit=200)]}


@api.post("/tickets")
def ask(title: str = Body(min_length=3, max_length=300), type: str = Body("question"), details: str | None = Body(None, max_length=4000), ctx: Ctx = use):
    k = me(ctx)
    x = make(ctx, "ticket", title=title, customer_id=k.id, type=type, details=details, user_id=k.owner_id)
    notify(ctx, f"{k.name}: {title}", details or "", f"/app/doc/ticket/{x.id}", "warn", users=[k.owner_id] if k.owner_id else [], perm=None if k.owner_id else "crm.edit")
    return {"message": "Sent. We will answer here."}


def own(ctx, kind, id):
    M = {"order": O, "invoice": I}.get(kind) or fail("Not found", 404)
    x = ctx.get(M, id)
    return x if x.customer_id == me(ctx).id else fail("Not found", 404)


@api.get("/doc/{kind}/{id}")
def doc(kind: str, id: int, ctx: Ctx = use):
    x = own(ctx, kind, id)
    P = docs_api.prods(ctx, x.items)
    lines = [dict(id=i.id, product_id=i.product_id, sku=P[i.product_id].sku, name=P[i.product_id].name, photo=photos.link_of(P[i.product_id]), qty=i.qty, rate=i.unit_price, tax=i.tax_rate, amount=i.amount, sent=getattr(i, "dispatched", None)) for i in x.items]
    D = m.DispatchRecord
    sent = [dict(no=d.no, on=d.dispatched_at, transporter=d.transporter, tracking=d.tracking_no, status=d.status) for d in ctx.db.scalars(select(D).where(D.company_id == ctx.cid, D.order_id == x.id if kind == "order" else D.invoice_id == x.id))]
    return dict(kind=kind, no=x.no, status=x.status, on=x.order_on if kind == "order" else x.invoice_on, due=x.deliver_by if kind == "order" else x.due_on, lines=lines, memo=getattr(x, "memo", None), subtotal=x.subtotal, tax=x.total - x.subtotal, total=x.total, owed=x.total - x.paid - x.credited if kind == "invoice" else None, sent=sent, pdf=kind == "invoice")


@api.get("/pdf/invoice/{id}")
def invoice_pdf(id: int, ctx: Ctx = use):
    own(ctx, "invoice", id)
    return docs_api.pdf("invoice", id, replace(ctx, perms={"order.view", "accounts.view", "invoice.post"}, role=SimpleNamespace(key="dealer", scope="all")))
