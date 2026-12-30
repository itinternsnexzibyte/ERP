"""Dealer portal. Every query is tied to the signed-in dealer's own customer record. A dealer asks; the company confirms."""
from dataclasses import replace
from datetime import date, timedelta
from types import SimpleNamespace
from typing import Literal

from fastapi import APIRouter, Body, Depends, File, Query, UploadFile
from sqlalchemy import func, or_, select

from . import docs_api, flows, invoices, models as m, pay_online, photos
from .core import C, Ctx, ListQ, ON_STATUS, fail, listing, need, notify
from .dash_api import span
from .engine import R, find, make
from .export import table_file
from .ledger import OWED, credit_state
from .sales_api import LineIn, OrderIn, create_order, price_for

api = APIRouter(prefix="/dealer", tags=["Dealer portal"])
use = need("dealer.use")
O, I = m.SalesOrder, m.SalesInvoice


def me(ctx):
    return ctx.get(m.Customer, ctx.profile.customer_id or fail("This login is not linked to a dealer.", 403))


def ageing(ctx, k):
    age = date.today() - I.invoice_on
    parts = (("0 to 15 days", age <= 15), ("16 to 30 days", age.between(16, 30)), ("31 to 60 days", age.between(31, 60)), ("61 to 90 days", age.between(61, 90)), ("Over 90 days", age > 90))  # the steps Accounts uses
    x = ctx.db.execute(select(*[func.coalesce(func.sum(OWED).filter(c), 0) for _, c in parts]).where(I.company_id == ctx.cid, I.customer_id == k.id, OWED > 0)).one()
    return [dict(label=a, value=v) for (a, _), v in zip(parts, x)]


def standing(ctx, k):
    """What is overdue and how much credit is left, by the rules that decide whether an order is released."""
    c = credit_state(ctx, k)
    late, bills = ctx.db.execute(select(func.coalesce(func.sum(OWED), 0), func.count()).where(I.company_id == ctx.cid, I.customer_id == k.id, OWED > 0, I.due_on < date.today())).one()
    left, say = c["available"], []
    if c["blocked"]:
        say.append(dict(tone="bad", text=f"New orders wait for our approval: {c['overdue']:,.2f} is unpaid for more than {c['block_days']} days.", link="/dealer/ledger"))
    elif late:
        say.append(dict(tone="warn", text=f"{late:,.2f} on {bills} invoice{'s' if bills > 1 else ''} is past its due date.", link="/dealer/documents?kind=invoice&late=1"))
    if left is not None and left < 0:
        say.append(dict(tone="bad", text=f"You are {-left:,.2f} past your credit limit. New orders wait for our approval.", link="/dealer/ledger"))
    if not k.active:
        say.append(dict(tone="bad", text="Your account is on hold. Please call us.", link="/dealer/profile"))
    return dict(overdue=late, late_bills=bills, limit=c["limit"] or None, open_orders=c["open_orders"], available=left, blocked=c["blocked"]), say


def order_times(ctx, k, limit=200):
    """My orders, each with the time it took to fill. The clock follows the rule the company chose; until it chooses, no time is shown."""
    H, rule = m.StatusHistory, ctx.setting("dealer_fill_rule")
    ends = "completed" if rule == "received_delivered" else "dispatched"
    done = select(func.min(H.at)).where(H.company_id == O.company_id, H.doc_type == "order", H.doc_id == O.id, H.to_status == ends).correlate(O).scalar_subquery()
    start = O.confirmed_at if rule == "confirmed_dispatched" else O.created_at
    return [dict(id=a, no=b, on=c, total=d, status=e, hours=round((f - g).total_seconds() / 3600, 1) if rule and f and g else None) for a, b, c, d, e, f, g in
            ctx.db.execute(select(O.id, O.no, O.created_at, O.total, O.status, done, start).where(O.company_id == ctx.cid, O.customer_id == k.id).order_by(O.id.desc()).limit(limit))]


def bought(ctx, k, a, b, limit=100):
    II, P = m.SalesInvoiceItem, m.Product
    return [dict(id=x, label=y, qty=q, value=v) for x, y, q, v in ctx.db.execute(select(P.id, P.name, func.sum(II.qty), func.sum(II.amount)).join(II, II.product_id == P.id).join(I, I.id == II.invoice_id)
            .where(I.company_id == ctx.cid, I.customer_id == k.id, I.invoice_on.between(a, b)).group_by(P.id, P.name).order_by(func.sum(II.amount).desc()).limit(limit))]


def goals(ctx, k):
    out = []
    for x in find(ctx, "dealer_target", R.status == "active", R.customer_id == k.id, R.on_date <= date.today(), R.due_on >= date.today()):
        done = ctx.db.scalar(select(func.coalesce(func.sum(I.subtotal), 0)).where(I.company_id == ctx.cid, I.customer_id == k.id, I.invoice_on.between(x.on_date, x.due_on)))
        out.append(dict(id=x.id, title=x.title or "Target", target=x.amount, done=done, left=max(x.amount - done, 0), starts=x.on_date, ends=x.due_on, link=f"/dealer/documents?kind=invoice&from={x.on_date}&to={x.due_on}"))
    return out


def credit_notes(ctx, k):
    """Goods sent back and other credits, each with its reason."""
    X = m.SalesReturn
    a = [dict(id=x.id, kind="sales_return", no=x.no, on=x.posted_at.date(), reason=x.reason, amount=x.amount) for x in ctx.db.scalars(select(X).where(X.company_id == ctx.cid, X.customer_id == k.id, X.posted_at.is_not(None)))]
    b = [dict(id=x.id, kind="note", no=x.no, on=x.on_date, reason=x.data.get("reason"), amount=round(float(x.amount) * (1 + float(x.data.get("tax_rate") or 0) / 100), 2)) for x in find(ctx, "note", R.customer_id == k.id, R.status == "posted", limit=500) if x.data.get("type") == "customer_credit"]
    return sorted(a + b, key=lambda x: x["on"], reverse=True)


@api.get("/dashboard")
def dashboard(period: str = "month", ctx: Ctx = use):
    """D5 of the specification: nine blocks, each only about the signed-in dealer."""
    k, (a, b, _, _) = me(ctx), span(period)
    d, times = ledger_of(ctx, k.id), order_times(ctx, k)
    done = [x["hours"] for x in times if x["hours"] is not None]
    credit, say = standing(ctx, k)
    return dict(name=k.name, code=k.code, alerts=say, phone=ctx.company.phone, voice=False, gateway=pay_online.state(),
                account=dict(balance=d["balance"], ageing=ageing(ctx, k), last=d["items"][:3], **credit),  # M18, M11, M07
                orders=dict(rows=times[:4], timed=bool(ctx.setting("dealer_fill_rule")), hours=round(sum(done) / len(done), 1) if done else None),  # M18
                payments=payments(ctx)["items"][:3],  # M18, M12
                notes=credit_notes(ctx, k)[:3],  # M06
                targets=goals(ctx, k), schemes=schemes(ctx)["items"], products=bought(ctx, k, a, b, 6))  # M18


@api.get("/profile")
def profile(ctx: Ctx = use):
    """What the company has on file about this dealer. Only the company changes it."""
    k, c = me(ctx), ctx.company
    seller = ctx.db.get(m.User, k.owner_id) if k.owner_id else None
    return dict(name=k.name, code=k.code, category=k.category, gstin=k.gstin, phone=k.phone, email=k.email, city=k.city, state_code=k.state_code, active=k.active, payment_days=k.payment_days, credit=standing(ctx, k)[0],
                contacts=[dict(name=x.name, title=x.title, phone=x.phone, email=x.email) for x in k.contacts], addresses=[dict(kind=x.kind, line=x.line, city=x.city, state_code=x.state_code, pincode=x.pincode) for x in k.addresses],
                salesperson=seller and seller.name, company=dict(name=c.name, gstin=c.gstin, address=c.address, phone=c.phone, email=c.email))


@api.get("/ledger")
def ledger(export: str = "", start: date | None = Query(None, alias="from"), end: date | None = Query(None, alias="to"), ctx: Ctx = use):
    k = me(ctx)
    if start and end and start > end:
        fail("The first date is after the last date.")
    d = ledger_of(ctx, k.id, start, end)
    if export:
        kept(ctx, "statement")
        lines = [dict(date=start, what="Opening balance", no="", billed=None, paid=None, balance=d["opening"]), *d["items"][::-1], dict(date=end or date.today(), what="Closing balance", no="", billed=None, paid=None, balance=d["closing"])]
        return table_file(f"Statement of {k.name}", cols(("date", "Date", "date"), ("what", "Entry", "text"), ("no", "Number", "text"), ("billed", "Billed", "money"), ("paid", "Paid", "money"), ("balance", "Balance", "money")), lines, "pdf", ctx.company.name)
    return d | {"items": d["items"][:500], "ageing": ageing(ctx, k), "notes": credit_notes(ctx, k), "credit": standing(ctx, k)[0]}


@api.get("/purchases")
def purchases(period: str = "month", ctx: Ctx = use):
    k, (a, b, _, _) = me(ctx), span(period)
    return dict(targets=goals(ctx, k), schemes=schemes(ctx)["items"], products=bought(ctx, k, a, b))


@api.get("/purchases/{id}")
def product_invoices(id: int, ctx: Ctx = use):
    II = m.SalesInvoiceItem
    return {"items": [dict(id=a, no=b, on=c, qty=q, rate=r) for a, b, c, q, r in ctx.db.execute(select(I.id, I.no, I.invoice_on, II.qty, II.unit_price).join(II, II.invoice_id == I.id).where(I.company_id == ctx.cid, I.customer_id == me(ctx).id, II.product_id == id).order_by(I.invoice_on.desc(), I.id.desc()).limit(100))]}


# ---------------------------------------------------------------- downloads
def cols(*x):
    return [SimpleNamespace(key=a, label=b, kind=c) for a, b, c in x]


def kept(ctx, what, id=None, no=None):
    """Every download is written to the audit trail."""
    ctx.db.add(m.AuditLog(company_id=ctx.cid, user_id=ctx.uid, action="download", entity=f"dealer_{what}", entity_id=id, changes={"file": no or what, "dealer": me(ctx).name}))


@api.get("/documents")
def documents(kind: str = "invoice", ctx: Ctx = use):
    k = me(ctx)
    if kind == "credit_note":
        return {"items": credit_notes(ctx, k)}
    if kind == "log":
        X = m.AuditLog
        return {"items": [dict(id=x.id, on=x.at, no=x.changes.get("file")) for x in ctx.db.scalars(select(X).where(X.company_id == ctx.cid, X.user_id == ctx.uid, X.action == "download").order_by(X.id.desc()).limit(50))]}
    return {"items": [dict(id=x.id, kind="invoice", no=x.no, on=x.invoice_on, due=x.due_on, amount=x.total, owed=x.total - x.paid - x.credited, status=x.status) for x in ctx.db.scalars(select(I).where(I.company_id == ctx.cid, I.customer_id == k.id).order_by(I.invoice_on.desc(), I.id.desc()).limit(500))]}


@api.get("/price-list")
def price_list(ctx: Ctx = use):
    k, P = me(ctx), m.Product
    found = ctx.db.execute(select(P, m.ProductUnit.code).join(m.ProductUnit, m.ProductUnit.id == P.unit_id).where(P.active).order_by(P.name)).all()
    lines = [dict(sku=p.sku, name=p.name, unit=u, price=v, tax=p.tax_rate) for p, u in found if (v := price_for(ctx, p, k, 1))]
    if not lines:
        fail("No product has a price yet.", 404)
    kept(ctx, "price list")
    return table_file(f"Price list for {k.name}", cols(("sku", "Code", "text"), ("name", "Product", "text"), ("unit", "Unit", "text"), ("price", "Your price before GST", "money"), ("tax", "GST %", "pct")), lines, "pdf", ctx.company.name)


@api.get("/catalogue")
def catalogue(ctx: Ctx = use):
    """The product list with photos, at this dealer's own prices. Stock is not in it."""
    from .export import attach
    from .product_pdf import MOST, product_pdf
    k, P, G = me(ctx), m.Product, m.ProductCategory
    found = ctx.db.execute(select(P, m.ProductUnit.code, G.name).join(m.ProductUnit, m.ProductUnit.id == P.unit_id).outerjoin(G, G.id == P.category_id).where(P.active).order_by(P.name)).all()
    if not found:
        fail("There is no product yet.", 404)
    lines = [dict(id=p.id, sku=p.sku, name=p.name, brand=p.brand, hsn=p.hsn, description=p.description, category=g, unit=u, tax_rate=p.tax_rate, price=price_for(ctx, p, k, 1)) for p, u, g in found]
    pics = photos.small(ctx.db, [p.id for p, _, _ in found[:MOST] if p.photo])
    kept(ctx, "catalogue")
    return attach(product_pdf(ctx.company, lines, pics, "price", buyer=k.name), f"catalogue-{date.today()}.pdf", "application/pdf")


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
    seller = replace(ctx, perms={"order.edit"}, role=SimpleNamespace(id=ctx.role.id, key="dealer", scope="all"))
    o = create_order(OrderIn(customer_id=k.id, warehouse_id=w, deliver_by=deliver_by, delivery_address=delivery_address, customer_ref=customer_ref, notes=notes, items=plain, email=None if k.email else ctx.user.email), seller)
    x = ctx.db.get(O, o["id"])
    x.owner_id = k.owner_id or x.owner_id
    c = credit_state(ctx, k)
    wait = c["blocked"] or (c["available"] is not None and x.total > c["available"])
    notify(ctx, f"Dealer order {x.no} from {k.name}", f"{x.total:,.2f}. Check it and confirm." + (" It is past the credit rules." if wait else ""), f"/app/doc/order/{x.id}", "warn", users=[k.owner_id] if k.owner_id else [], perm="order.confirm")
    return {"id": x.id, "message": f"Order {x.no} was sent. " + ("It is past your credit terms, so it waits for our approval." if wait else "We will confirm it soon."), "held": bool(wait), "open": f"/dealer/doc/order/{x.id}"}


@api.get("/orders")
def orders(q: ListQ = Depends(), ctx: Ctx = use):
    return listing(ctx, q, "My orders", [C("id", "", O.id, show=False), C("no", "Order", O.no, "doc:order"), C("order_on", "Date", O.order_on, "date"), C("customer_ref", "Your reference", O.customer_ref), C("deliver_by", "Deliver by", O.deliver_by, "date"), C("total", "Total", O.total, "money", total=True), C("status", "Status", O.status, "status")],
                   O, [O.company_id == ctx.cid, O.customer_id == me(ctx).id], [O.no, O.customer_ref], {"status": O.status}, O.order_on)


def ledger_of(ctx, customer_id, start=None, end=None):
    """Bills, payments and credits in date order with the running balance, and the balance before and after the chosen days."""
    from .mis import q
    rows, left = q(ctx, """select on_, what, no, billed, paid, kind, ref from (select invoice_on on_, case kind when 'debit_note' then 'Debit note' else 'Invoice' end what, no, total billed, 0::numeric paid, 0 s, 'invoice' kind, id ref from sales_invoices where company_id=:cid and customer_id=:k
        union all select received_on, 'Payment', no, 0, amount+discount, 1, 'receipt', id from receipts where company_id=:cid and customer_id=:k and status='posted'
        union all select posted_at::date, 'Credit note', no, 0, amount, 1, 'sales_return', id from sales_returns where company_id=:cid and customer_id=:k and posted_at is not null
        union all select on_date, 'Credit note', no, 0, amount+round(amount*coalesce((data->>'tax_rate')::numeric,0)/100,2), 1, 'note', id from records where company_id=:cid and customer_id=:k and kind='note' and status='posted' and data->>'type'='customer_credit') x order by on_, s, no""", k=customer_id), 0.0
    opening, closing, shown = 0.0, 0.0, []
    for i, r in enumerate(rows):
        left = round(left + float(r["billed"] or 0) - float(r["paid"] or 0), 2)
        on = r.pop("on_")
        r.update(id=i, date=on, balance=left)
        if start and on < start:
            opening = left
        if not end or on <= end:
            closing = left
            if not start or on >= start:
                shown.append(r)
    return dict(items=shown[::-1], balance=left, opening=opening, closing=closing)


def proof_of(ctx, x):
    A = m.Attachment
    return ctx.db.scalar(select(A.filename).where(A.company_id == ctx.cid, A.entity == "dealer_payment", A.entity_id == x.id, A.kind == "proof").order_by(A.id.desc()).limit(1))


@api.get("/payments")
def payments(ctx: Ctx = use):
    """What was sent to Accounts and what was paid online, newest first. An online payment left unfinished is shown for three days."""
    k = me(ctx)
    rid = lambda x: ctx.db.scalar(select(m.Receipt.id).where(m.Receipt.company_id == ctx.cid, m.Receipt.no == x.data["receipt"])) if x.data.get("receipt") else None
    both = [*find(ctx, "dealer_payment", R.customer_id == k.id, limit=200), *find(ctx, "online_payment", R.customer_id == k.id, or_(R.status != "started", R.on_date >= date.today() - timedelta(days=3)), limit=200)]
    row = lambda x, web: dict(id=x.id, no=x.no, on=x.on_date, amount=x.amount, method="online" if web else x.data["method"], reference=x.data.get("payment_id") or x.data.get("order_id") if web else x.data["reference"], online=web,
                              status={"submitted": "pending", "started": "not_finished"}.get(x.status, x.status), proof=None if web else proof_of(ctx, x), reason="Test only, no money moved" if x.status == "tested" else x.data.get("reason"), receipt=x.data.get("receipt"), receipt_id=rid(x))
    return {**pay_online.state(), "items": [row(x, x.kind == "online_payment") for x in sorted(both, key=lambda x: x.id, reverse=True)[:200]]}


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
    return {"id": x.id, "status": "pending", "message": "Sent. It is pending until our accounts team has found it in the bank."}


@api.post("/pay/order")
def pay_order(values: dict = Body(), ctx: Ctx = use):
    """Starts an online payment: an order at Razorpay for the amount, in paise."""
    return pay_online.start(ctx, me(ctx), values.get("amount"))


@api.post("/pay/verify")
def pay_verify(values: dict = Body(), ctx: Ctx = use):
    """Checks the signature that the checkout gave, then asks Razorpay about the payment before anything counts."""
    return pay_online.verify(ctx, me(ctx), values)


@api.post("/pay/{id}/check")
def pay_check(id: int, ctx: Ctx = use):
    """For a payment that was not finished on the page."""
    return pay_online.check(ctx, me(ctx), id)


def my_payment(ctx, id):
    x = ctx.get(m.Record, id, lock=True)
    return x if x.kind == "dealer_payment" and x.customer_id == me(ctx).id else fail("Not found", 404)


@api.post("/payments/{id}/proof")
def add_proof(id: int, file: UploadFile = File(), ctx: Ctx = use):
    """A picture or PDF of the transfer, for Accounts to look at while the payment is still pending."""
    from .admin_api import keep_file
    x = my_payment(ctx, id)
    if x.status != "submitted":
        fail("This payment was already checked.", 409)
    if not (file.filename or "").lower().endswith((".pdf", ".png", ".jpg", ".jpeg", ".webp")):
        fail("Send a picture or a PDF.")
    if ctx.db.scalar(select(func.count()).select_from(m.Attachment).where(m.Attachment.company_id == ctx.cid, m.Attachment.entity == "dealer_payment", m.Attachment.entity_id == x.id)) >= 5:
        fail("Five files are the most for one payment.", 409)
    keep_file(ctx, "dealer_payment", x.id, file, "proof")
    return {"message": "The proof was added."}


def own(ctx, kind, id):
    M = {"order": O, "invoice": I}.get(kind) or fail("Not found", 404)
    x = ctx.get(M, id)
    return x if x.customer_id == me(ctx).id else fail("Not found", 404)


@api.get("/doc/{kind}/{id}")
def doc(kind: str, id: int, ctx: Ctx = use):
    x, more = own(ctx, kind, id), {}
    if kind == "invoice":
        seller = ctx.db.get(m.User, x.owner_id) if x.owner_id else None
        invoices.seen(ctx, id, False)
        more = dict(sheet=invoices.page(ctx, x), messages=[{**t, "by": "You" if t["from_customer"] else t["by"]} for t in invoices.said(ctx, id, customer=True)], gate=pay_online.state(), bank=ctx.company.settings.get("bank_details"), salesperson=seller and seller.name)
    P = docs_api.prods(ctx, x.items)
    lines = [dict(id=i.id, product_id=i.product_id, sku=P[i.product_id].sku, name=P[i.product_id].name, photo=photos.link_of(P[i.product_id]), qty=i.qty, rate=i.unit_price, tax=i.tax_rate, amount=i.amount, sent=getattr(i, "dispatched", None)) for i in x.items]
    D = m.DispatchRecord
    sent = [dict(no=d.no, on=d.dispatched_at, transporter=d.transporter, tracking=d.tracking_no, status=d.status) for d in ctx.db.scalars(select(D).where(D.company_id == ctx.cid, D.order_id == x.id if kind == "order" else D.invoice_id == x.id))]
    return dict(kind=kind, no=x.no, status=x.status, on=x.order_on if kind == "order" else x.invoice_on, due=x.deliver_by if kind == "order" else x.due_on, lines=lines, memo=getattr(x, "memo", None), subtotal=x.subtotal, tax=x.total - x.subtotal, total=x.total, owed=x.total - x.paid - x.credited if kind == "invoice" else None, sent=sent, steps=[dict(at=h.at, to=h.to_status) for h in ctx.db.scalars(select(m.StatusHistory).where(m.StatusHistory.company_id == ctx.cid, m.StatusHistory.doc_type == kind, m.StatusHistory.doc_id == x.id).order_by(m.StatusHistory.id))] if kind == "order" else [], pdf=kind == "invoice") | more


@api.post("/doc/invoice/{id}/messages")
def ask_about(id: int, body: str = Body(embed=True, min_length=1, max_length=1000), ctx: Ctx = use):
    """A question about an invoice goes to the salesperson and to Accounts."""
    x = own(ctx, "invoice", id)
    invoices.say(ctx, x, body, from_customer=True)
    notify(ctx, f"{me(ctx).name} wrote about invoice {x.no}", body[:200], f"/app/doc/invoice/{x.id}", users=[x.owner_id] if x.owner_id else [], perm="receipt.post")
    return {"message": "Sent. The answer comes here and under Notifications."}


@api.get("/conversations")
def conversations(ctx: Ctx = use):
    """The invoices this dealer and we wrote about, the newest first."""
    T, k = m.InvoiceMessage, me(ctx)
    last = select(T.invoice_id, func.max(T.id).label("id"), func.count().label("n")).where(T.company_id == ctx.cid, T.customer_id == k.id, T.internal.is_(False)).group_by(T.invoice_id).subquery()
    return {"items": [dict(id=i.id, no=i.no, body=t.body, mine=t.from_customer, at=t.created_at, n=n, fresh=not t.from_customer and t.seen_at is None, owed=i.total - i.paid - i.credited, total=i.total) for t, n, i in ctx.db.execute(select(T, last.c.n, I).join(last, last.c.id == T.id).join(I, I.id == T.invoice_id).order_by(T.id.desc()).limit(200))]}


@api.get("/tickets")
def my_tickets(ctx: Ctx = use):
    """What this dealer asked us, and our answers."""
    rows = ctx.db.scalars(select(R).where(R.company_id == ctx.cid, R.kind == "ticket", R.customer_id == me(ctx).id, R.data["dealer"].as_boolean()).order_by(R.id.desc()).limit(200))
    return {"items": [dict(id=x.id, no=x.no, title=x.title, type=x.data.get("type"), details=x.data.get("details"), answer=x.data.get("answer"), status=x.status, at=x.created_at) for x in rows]}


@api.post("/tickets")
def raise_ticket(title: str = Body(min_length=3, max_length=200), type: Literal["question", "complaint", "delivery", "billing", "quality", "other"] = Body("question"), details: str = Body("", max_length=2000), ctx: Ctx = use):
    k = me(ctx)
    x = make(ctx, "ticket", title=title.strip(), type=type, details=details.strip() or None, priority="high" if type == "complaint" else "medium", customer_id=k.id, user_id=k.owner_id)
    return {"id": x.id, "no": x.no, "message": f"Ticket {x.no} is with our sales team. The answer comes here and under Notifications."}


@api.get("/pdf/{kind}/{id}")
def paper(kind: str, id: int, ctx: Ctx = use):
    k = me(ctx)
    if kind == "invoice":
        x = own(ctx, kind, id)
    else:
        x = ctx.get({"sales_return": m.SalesReturn, "note": m.Record, "receipt": m.Receipt}.get(kind) or fail("Not found", 404), id)
        if x.customer_id != k.id or (kind == "note" and (x.kind != "note" or x.status != "posted" or x.data.get("type") != "customer_credit")) or (kind == "sales_return" and not x.posted_at):
            fail("Not found", 404)
    kept(ctx, kind, id, x.no)
    if kind == "receipt":
        return table_file(f"Receipt {x.no}", cols(("a", "Detail", "text"), ("b", "Value", "text")), [dict(a=a, b=b) for a, b in (("Received from", k.name), ("Date", f"{x.received_on:%d %b %Y}"), ("Amount", f"{x.amount:,.2f}"), ("Paid by", x.method), ("Reference", x.reference or ""))], "pdf", ctx.company.name)
    return docs_api.pdf(kind, id, ctx=replace(ctx, perms={"order.view", "accounts.view", "invoice.post", "return.edit"}, role=SimpleNamespace(id=ctx.role.id, key="dealer", scope="all")))


# ---------------------------------------------------------------- alerts
SAYS = {"confirmed": "is confirmed", "partially_dispatched": "is partly on its way", "dispatched": "is on its way", "completed": "is delivered", "cancelled": "was cancelled"}


def tell(ctx, kind, doc, to):
    """Order status and scheme updates, to the dealers they concern."""
    if kind == "order" and to in SAYS and (who := flows.dealer_users(ctx, doc.customer_id)):
        notify(ctx, f"Order {doc.no} {SAYS[to]}", "", f"/dealer/doc/order/{doc.id}", "bad" if to == "cancelled" else "good", users=who)
    if kind == "scheme" and to in ("active", "ended"):
        E, K = m.EmployeeProfile, m.Customer
        group = (doc.data.get("category") or "").lower()
        who = ctx.db.scalars(select(E.user_id).join(K, K.id == E.customer_id).where(E.company_id == ctx.cid, E.active, *([K.id == doc.customer_id] if doc.customer_id else []), *([func.lower(K.category) == group] if group else []))).all()
        notify(ctx, f"Scheme {'started' if to == 'active' else 'ended'}: {doc.title}", f"Until {doc.due_on:%d %b %Y}" if to == "active" and doc.due_on else "", "/dealer/targets", users=who)


ON_STATUS.append(tell)


def statements_ready(ctx):
    """On the first days of a month every dealer with an account hears that the last month's statement can be downloaded."""
    t = date.today()
    if t.day > 5:
        return
    E, last = m.EmployeeProfile, t.replace(day=1) - timedelta(days=1)
    for u, k in ctx.db.execute(select(E.user_id, E.customer_id).where(E.company_id == ctx.cid, E.active, E.customer_id.is_not(None), select(I.id).where(I.company_id == ctx.cid, I.customer_id == E.customer_id, I.invoice_on <= last).exists())).all():
        notify(ctx, f"Your statement for {last:%B %Y} is ready", "Open it or download the PDF.", "/dealer/ledger", users=[u], dedupe=f"statement:{k}:{last:%Y%m}")
