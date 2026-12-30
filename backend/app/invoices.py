"""Customer invoices the way people read them: a draft that is written by hand and confirmed, the printed page, and the talk about each invoice.

Confirming a draft takes the normal road: an order, its stock, the packing slip and the tax invoice. Nothing is posted by another way."""
from dataclasses import replace
from datetime import date
from types import SimpleNamespace

from fastapi import APIRouter, Body, Depends
from sqlalchemy import and_, case, func, select

from . import models as m
from .engine import CLS
from .core import C, Ctx, D, J, ListQ, ZERO, emit, fail, listing, need, notify, now, r2, set_status

api = APIRouter()
I, T = m.SalesInvoice, m.InvoiceMessage


# ---------------------------------------------------------------- the draft
def work_out(ctx, x):
    """Rates and GST come from the product when they are not typed."""
    from .sales_api import price_for
    k, total, lines = ctx.get(m.Customer, x.customer_id) if x.customer_id else None, ZERO, []
    for l in x.data.get("lines") or []:
        p = ctx.db.get(m.Product, int(l["product_id"])) if l.get("product_id") else None
        if not p:
            fail("Choose a product on every line.")
        qty = D(str(l.get("qty") or 0))
        if qty <= 0:
            fail(f"{p.name}: enter a quantity.")
        rate = r2(D(str(l["unit_price"]))) if l.get("unit_price") not in (None, "") else r2(price_for(ctx, p, k, qty) or 0)
        off = D(str(l.get("discount_pct") or 0))
        if rate < 0 or not 0 <= off <= 100:
            fail(f"{p.name}: check the rate and the discount.")
        amount = r2(qty * rate * (1 - off / 100))
        lines.append({**l, "description": l.get("description") or p.name, "qty": float(qty), "unit_price": float(rate), "discount_pct": float(off), "tax_rate": float(p.tax_rate), "amount": float(amount)})
        total += amount + r2(amount * p.tax_rate / 100)
    x.data = {**x.data, "lines": lines}
    x.amount = total


def confirm_draft(ctx, x, given):
    """The goods are held, picked and packed, and the tax invoice is posted. Dispatch then hands them over as usual."""
    from . import inventory_api as inv, sales_api as sales, stock  # noqa: they load the registers first
    k, wh = ctx.get(m.Customer, x.customer_id), ctx.get(m.Warehouse, x.warehouse_id)
    k.email or fail(f"{k.name} has no e-mail address. Add it to the customer first.")
    want, names = {}, {}
    for l in x.data["lines"]:
        want[int(l["product_id"])] = want.get(int(l["product_id"]), ZERO) + D(str(l["qty"]))
    free = stock.available(ctx.db, ctx.cid, list(want), wh.id)
    for p in ctx.db.scalars(select(m.Product).where(m.Product.id.in_(want))):
        names[p.id] = p.name
        if p.track_serial:
            fail(f"{p.name} is sold by serial number. Make a sales order, so the warehouse can scan the numbers.")
        if free[p.id] < want[p.id]:
            fail(f"{wh.name} has {max(free[p.id], ZERO).normalize():f} of {p.name} free, and this invoice needs {want[p.id].normalize():f}.", 409)
    if x.due_on and x.due_on < date.today():
        fail("The due date is in the past.")
    # The steps check rights one by one. Whoever may post invoices may take this one straight road through them.
    c = replace(ctx, perms=ctx.perms | {"order.edit", "order.confirm", "pick.do", "invoice.post"}, role=SimpleNamespace(id=ctx.role.id, key=ctx.role.key, name=ctx.role.name, scope="all"))
    items = [sales.LineIn(product_id=int(l["product_id"]), qty=D(str(l["qty"])), unit_price=D(str(l["unit_price"])), discount_pct=D(str(l["discount_pct"]))) for l in x.data["lines"]]
    made = sales.create_order(sales.OrderIn(customer_id=k.id, warehouse_id=wh.id, customer_ref=x.data.get("customer_ref") or None, delivery_address=x.data.get("delivery_address"), notes=x.data.get("notes"), items=items, email=k.email), c)
    o = ctx.db.get(m.SalesOrder, made["id"])
    o.owner_id = k.owner_id or ctx.uid
    if why := sales.credit_stop(c, o, k):
        fail(f"{why} Make a sales order, so it can be released.", 409)
    sales.confirm(o.id, None, c)
    if o.status != "confirmed":
        fail("A discount on this invoice needs approval. Make a sales order with it, and post its invoice after the approval.", 409)
    pick = ctx.db.get(m.PickingTask, inv.create_pick(o.id, None, c)["id"])
    inv.confirm_pick(pick.id, [inv.PickLine(id=i.id, picked=i.qty) for i in pick.items], c)
    slip = inv.pack(pick.id, 1, None, x.no, c)
    i = ctx.db.get(I, inv.invoice_pack(slip["id"], None, c)["id"])
    if x.due_on:
        i.due_on = x.due_on
    x.invoice_id = i.id
    return {"message": f"Invoice {i.no} is posted. The goods wait at dispatch.", "open": f"/app/doc/invoice/{i.id}"}


# ---------------------------------------------------------------- the printed page
def place(customer, kind):
    a = next((a for a in customer.addresses if a.kind == kind), None) or next(iter(customer.addresses), None)
    return ", ".join(str(v) for v in (a.line, a.city, a.pincode) if v) if a else customer.city


def page(ctx, x):
    """Everything on the invoice sheet. The screen, the PDF and the customer's portal all show this."""
    c, k = ctx.company, ctx.db.get(m.Customer, x.customer_id)
    o = ctx.db.get(m.SalesOrder, x.order_id) if x.order_id else None
    d = ctx.db.scalar(select(m.DispatchRecord).where(m.DispatchRecord.company_id == ctx.cid, m.DispatchRecord.invoice_id == x.id).order_by(m.DispatchRecord.id).limit(1))
    P = {p.id: p for p in ctx.db.scalars(select(m.Product).where(m.Product.id.in_([i.product_id for i in x.items])))}
    units = dict(ctx.db.execute(select(m.ProductUnit.id, m.ProductUnit.code)).all())
    who = ctx.db.get(m.User, x.owner_id)
    lines = [dict(id=i.id, sku=P[i.product_id].sku, hsn=P[i.product_id].hsn, name=P[i.product_id].name, qty=i.qty, unit=units.get(P[i.product_id].unit_id), rate=i.unit_price, discount=i.discount_pct, tax=i.tax_rate, amount=i.amount) for i in x.items] \
        or [dict(id=0, sku=None, hsn=None, name=x.memo or "Charges", qty=1, unit=None, rate=x.subtotal, discount=0, tax=x.tax_rate, amount=x.subtotal)]
    days = (x.due_on - x.invoice_on).days if x.due_on else 0
    A = m.ReceiptAllocation
    modes = ctx.db.scalars(select(m.Receipt.method).join(A, A.receipt_id == m.Receipt.id).where(A.invoice_id == x.id, m.Receipt.company_id == ctx.cid).distinct()).all()
    return dict(title="DEBIT NOTE" if x.kind == "debit_note" else "TAX INVOICE", no=x.no, date=x.invoice_on, due=x.due_on, customer_no=k.code, status=x.status,
                company=dict(name=c.name, address=c.address, phone=c.phone, email=c.email, gstin=c.gstin),
                bill_to=dict(name=k.name, address=place(k, "billing"), phone=k.phone, gstin=k.gstin), ship_to=dict(name=k.name, address=(o and o.delivery_address) or place(k, "shipping"), phone=k.phone, gstin=k.gstin),
                payment_mode=", ".join("UPI" if v == "upi" else v.replace("_", " ").capitalize() for v in sorted(modes)), bank=c.settings.get("bank_details"),
                salesperson=who and who.name, order_no=(o and (o.customer_ref or o.no)), ship_date=d and d.dispatched_at, ship_via=d and d.transporter, eway=x.eway_no, terms=f"{days} days" if days > 0 else "On receipt",
                lines=lines, subtotal=x.subtotal, taxes=[dict(label=a, value=b) for a, b in (("CGST", x.cgst), ("SGST", x.sgst), ("IGST", x.igst)) if b], total=x.total, paid=x.paid, credited=x.credited, owed=x.total - x.paid - x.credited,
                notes=[n for n in (f"Please pay within {days} days, by {x.due_on:%d %b %Y}." if days > 0 else None, f"Write {x.no} with your payment.", x.memo if x.items else None) if n])


@api.get("/invoices/{id}/page", tags=["Invoices"])
def sheet(id: int, ctx: Ctx = need("accounts.view", "order.view", "invoice.post")):
    return page(ctx, mine(ctx, id))


@api.get("/invoice-drafts/{id}", tags=["Invoices"])
def draft(id: int, ctx: Ctx = need("accounts.view", "invoice.post")):
    """What the invoice form needs to open a draft again."""
    x = ctx.get(CLS["invoice_draft"], id)
    names = dict(ctx.db.execute(select(m.Product.id, m.Product.name).where(m.Product.id.in_([int(l["product_id"]) for l in x.data["lines"]]))).all())
    i = ctx.db.get(I, x.invoice_id) if x.invoice_id else None
    return dict(id=x.id, no=x.no, status=x.status, invoice=i and dict(id=i.id, no=i.no), total=x.amount, edit=dict(customer_id=x.customer_id, warehouse_id=x.warehouse_id, due_on=x.due_on, customer_ref=x.data.get("customer_ref"), delivery_address=x.data.get("delivery_address"), notes=x.data.get("notes"),
                lines=[{**l, "product_id": int(l["product_id"]), "name": names.get(int(l["product_id"]))} for l in x.data["lines"]]))


@api.get("/invoice-customer/{id}", tags=["Invoices"])
def who_pays(id: int, ctx: Ctx = need("accounts.view", "invoice.post")):
    """The address and the credit days under the customer's name on the invoice form."""
    from .dealer_api import standing
    k = ctx.get(m.Customer, id)
    return dict(name=k.name, code=k.code, address=place(k, "billing"), delivery=place(k, "shipping"), gstin=k.gstin, email=k.email, phone=k.phone, days=k.payment_days, credit=standing(ctx, k)[0])


# ---------------------------------------------------------------- conversations
def said(ctx, id, customer=False):
    rows = ctx.db.execute(select(T, m.User.name).outerjoin(m.User, m.User.id == T.created_by).where(T.company_id == ctx.cid, T.invoice_id == id, *([T.internal.is_(False)] if customer else [])).order_by(T.id)).all()
    return [dict(id=t.id, body=t.body, internal=t.internal, from_customer=t.from_customer, by=n, at=t.created_at, seen=t.seen_at) for t, n in rows]


def seen(ctx, id, from_customer):
    for t in ctx.db.scalars(select(T).where(T.company_id == ctx.cid, T.invoice_id == id, T.from_customer.is_(from_customer), T.internal.is_(False), T.seen_at.is_(None))):
        t.seen_at = now()


def say(ctx, x, body, internal=False, from_customer=False):
    body = body.strip() or fail("Write a message first.")
    ctx.db.add(T(company_id=ctx.cid, customer_id=x.customer_id, invoice_id=x.id, body=body, internal=internal, from_customer=from_customer))
    ctx.db.flush()
    emit(ctx.db, ctx.cid, "invoice", x.id)


def mine(ctx, id):
    x = ctx.get(I, id)
    if ctx.role.scope != "all":
        ctx.check_owner(x.owner_id)
    return x


READ = ("accounts.view", "order.view", "invoice.post")


@api.get("/invoices/{id}/messages", tags=["Invoices"])
def talk(id: int, ctx: Ctx = need(*READ)):
    from .flows import dealer_users
    x = mine(ctx, id)
    if not ctx.looking and ctx.can("invoice.post", "order.edit", "accounts.edit"):
        seen(ctx, id, True)
    return {"items": said(ctx, id), "portal": bool(dealer_users(ctx, x.customer_id)), "write": not ctx.looking and ctx.can("invoice.post", "order.edit", "accounts.edit")}


@api.post("/invoices/{id}/messages", tags=["Invoices"])
def write(id: int, body: str = Body(min_length=1, max_length=1000), internal: bool = Body(False), ctx: Ctx = need("invoice.post", "order.edit", "accounts.edit")):
    """A message the customer reads in the dealer portal, or a note that only our own people see."""
    from .flows import dealer_users
    x = mine(ctx, id)
    say(ctx, x, body, internal)
    who = [] if internal else dealer_users(ctx, x.customer_id)
    if who:
        notify(ctx, f"Message about invoice {x.no}", body[:200], f"/dealer/doc/invoice/{x.id}", users=who)
    return {"message": "Note kept. The customer does not see it." if internal else "Sent. The customer reads it in the portal." if who else "Kept with the invoice. This customer has no portal login yet."}


@api.get("/invoice-conversations", tags=["Invoices"])
def conversations(q: ListQ = Depends(), ctx: Ctx = need(*READ)):
    """One row for each invoice somebody wrote about, the newest first."""
    L, K, U = select(T.invoice_id, func.max(T.id).label("last"), func.count().label("n"), func.sum(case((and_(T.from_customer, T.seen_at.is_(None)), 1), else_=0)).label("fresh")).where(T.company_id == ctx.cid).group_by(T.invoice_id).subquery(), m.Customer, m.User
    state = case((T.internal, "note"), (T.from_customer, "to_answer"), else_="answered")
    return listing(ctx, q, "Invoice conversations", [C("id", "", I.id, show=False), C("no", "Invoice", I.no, "doc:invoice"), C("customer", "Customer", K.name), C("body", "Last message", T.body), C("by", "Written by", U.name, "person"), C("at", "When", T.created_at, "datetime"),
                   C("n", "Messages", L.c.n, "qty"), C("fresh", "Not read", L.c.fresh, "qty"), C("total", "Total", I.total, "money"), C("owed", "Balance", I.total - I.paid - I.credited, "money"), C("status", "State", state, "status")],
                   J(L, (T, T.id == L.c.last), (I, I.id == L.c.invoice_id), (K, K.id == I.customer_id), (U, U.id == T.created_by)), [I.company_id == ctx.cid, *ctx.mine(I.owner_id)], [I.no, K.name, T.body], {"status": lambda v: state.in_(v.split(","))}, T.created_at, "-at")


# ---------------------------------------------------------------- the stock ledger as a book
WAY = {"receipt": "Purchase", "dispatch": "Sale", "customer_return": "Return", "supplier_return": "Return to supplier", "opening": "Opening stock", "transfer_in": "Transfer in", "transfer_out": "Transfer out", "production_in": "Production", "production_out": "Used in production",
       "production_back": "Returned from production", "service_part": "Used in service", "service_back": "Returned from service", "marketplace": "Marketplace sale", "market_return": "Marketplace return", "interco_in": "From sister company", "interco_out": "To sister company"}


@api.get("/stock/inventory-ledger", tags=["Stock"])
def inventory_ledger(warehouse_id: int | None = None, start: str = "", end: str = "", search: str = "", export: str = "", ctx: Ctx = need("stock.view")):
    """The printed Inventory Ledger: every purchase, sale and return in these days, and what the stock is worth at the end of them."""
    L, P = m.StockLedger, m.Product
    a, b = ctx.window(day_of(start) or date.today().replace(day=1), day_of(end) or date.today())
    if a > b:
        fail("The first date is after the last date.")
    if warehouse_id:
        ctx.check_wh(warehouse_id)
        ctx.get(m.Warehouse, warehouse_id)
    money, on = ctx.can("stock.cost"), func.date(func.timezone("Asia/Kolkata", L.at))
    base = [L.company_id == ctx.cid, L.bucket == "good", *ctx.in_wh(L.warehouse_id), *([L.warehouse_id == warehouse_id] if warehouse_id else [])]
    word = [P.name.ilike(f"%{search.strip()}%") | P.sku.ilike(f"%{search.strip()}%")] if search.strip() else []
    q = select(L, on.label("day"), P.name, P.sku, m.ProductUnit.code).join(P, P.id == L.product_id).outerjoin(m.ProductUnit, m.ProductUnit.id == P.unit_id).where(*base, *word, L.kind.not_in(("putaway", "block")), on.between(a, b))
    count, most = ctx.db.scalar(select(func.count()).select_from(q.subquery())), 3000 if export else 300
    rows = [dict(id=l.id, day=day, item=name, sku=sku, unit=unit, qty=abs(l.qty), type=WAY.get(l.kind) or ("Adjustment, added" if l.qty > 0 else "Adjustment, taken off"), no=l.ref_no, ref_type=l.ref_type, ref_id=l.ref_id, **({"value": abs(l.value)} if money else {}))
            for l, day, name, sku, unit in reversed(ctx.db.execute(q.order_by(L.at.desc(), L.id.desc()).limit(most)).all())]
    c = ctx.company
    d = {"from": a, "to": b, "items": rows, "count": count, "total": ctx.db.scalar(select(func.coalesce(func.sum(L.value), 0)).select_from(L).join(P, P.id == L.product_id).where(*base, *word, on <= b)) if money else None,
         "company": dict(name=c.name, address=c.address, phone=c.phone, email=c.email), "contact": dict(name=ctx.user.name, email=ctx.user.email)}
    if export:
        from .export import attach, table_file
        if export == "pdf":
            from .ledger_pdf import ledger_pdf
            return attach(ledger_pdf(d), f"inventory-ledger-{b}.pdf", "application/pdf")
        cols = [("day", "Date", "date"), ("sku", "SKU", "text"), ("item", "Item description", "text"), ("qty", "Quantity", "qty"), ("unit", "Unit", "text"), *([("value", "Value", "money")] if money else []), ("type", "Transaction type", "text"), ("no", "Document", "text")]
        return table_file("Inventory ledger", [SimpleNamespace(key=k, label=t, kind=v) for k, t, v in cols], rows, export if export in ("xlsx", "csv") else "xlsx", c.name)
    return d


@api.get("/stock/book", tags=["Stock"])
def book(product_id: int | None = None, warehouse_id: int | None = None, start: str = "", end: str = "", search: str = "", export: str = "", ctx: Ctx = need("stock.view")):
    """Opening, in, out and closing. Without a product: one line for each product. With one: every entry with its running balance."""
    from .export import table_file
    L, P, W, B = m.StockLedger, m.Product, m.Warehouse, m.StockBatch
    a, b = day_of(start) or date.today().replace(day=1), day_of(end) or date.today()
    a, b = ctx.window(a, b)
    if a > b:
        fail("The first date is after the last date.")
    if warehouse_id:
        ctx.check_wh(warehouse_id)
        ctx.get(W, warehouse_id)
    money, on = ctx.can("stock.cost"), func.date(func.timezone("Asia/Kolkata", L.at))
    base = [L.company_id == ctx.cid, L.bucket == "good", *ctx.in_wh(L.warehouse_id), *([L.warehouse_id == warehouse_id] if warehouse_id else [])]
    total = lambda col, *w: func.coalesce(func.sum(case((and_(*w), col), else_=0)), 0)
    figures = [total(L.qty, on < a).label("opening"), total(L.qty, on.between(a, b), L.qty > 0).label("came"), total(-L.qty, on.between(a, b), L.qty < 0).label("went"), total(L.qty, on <= b).label("closing"),
               total(L.value, on < a).label("opening_value"), total(L.value, on.between(a, b), L.qty > 0).label("came_value"), total(-L.value, on.between(a, b), L.qty < 0).label("went_value"), total(L.value, on <= b).label("closing_value")]
    hide = lambda r: r if money else {k: v for k, v in r.items() if not k.endswith("value") and k != "rate"}
    unit = select(m.ProductUnit.code).where(m.ProductUnit.id == P.unit_id).scalar_subquery()
    if not product_id:
        like = f"%{search.strip()}%"
        rows = [hide(dict(r._mapping)) for r in ctx.db.execute(select(P.id, P.sku, P.name, unit.label("unit"), *figures).join(P, P.id == L.product_id).where(*base, *([P.name.ilike(like) | P.sku.ilike(like)] if search.strip() else [])).group_by(P.id).order_by(P.name).limit(5000 if export else 300))]
        cols = [("sku", "SKU", "text"), ("name", "Product", "text"), ("unit", "Unit", "text"), ("opening", "Opening", "qty"), ("came", "In", "qty"), ("went", "Out", "qty"), ("closing", "Closing", "qty"), *([("closing_value", "Closing value", "money")] if money else [])]
        name, extra = "Stock ledger", {"totals": hide({k: sum((r.get(k) or ZERO for r in rows), ZERO) for k in ("opening_value", "came_value", "went_value", "closing_value")}) if money else {}}
    else:
        p = ctx.db.get(P, product_id) or fail("Not found", 404)
        f = dict(ctx.db.execute(select(*figures).where(*base, L.product_id == p.id)).one()._mapping)
        left, worth, rows = f["opening"], f["opening_value"], []
        for l, w, by, lot in ctx.db.execute(select(L, W.name, m.User.name, B.batch_no).join(W, W.id == L.warehouse_id).outerjoin(m.User, m.User.id == L.user_id).outerjoin(B, B.id == L.batch_id).where(*base, L.product_id == p.id, on.between(a, b)).order_by(L.at, L.id).limit(5000)):
            left, worth = left + l.qty, worth + l.value
            rows.append(hide(dict(id=l.id, at=l.at, kind=l.kind, no=l.ref_no, ref_type=l.ref_type, ref_id=l.ref_id, warehouse=w, batch=lot, came=l.qty if l.qty > 0 else None, went=-l.qty if l.qty < 0 else None, left=left, rate=l.unit_cost, value=l.value, left_value=worth, by=by, reason=l.reason)))
        cols = [("at", "Date", "datetime"), ("kind", "Entry", "status"), ("no", "Document", "text"), ("warehouse", "Warehouse", "text"), ("came", "In", "qty"), ("went", "Out", "qty"), ("left", "Balance", "qty"), *([("rate", "Rate", "money"), ("left_value", "Balance value", "money")] if money else [])]
        name, extra = f"Stock ledger, {p.name}", {"product": dict(id=p.id, sku=p.sku, name=p.name, unit=ctx.db.scalar(select(m.ProductUnit.code).where(m.ProductUnit.id == p.unit_id))), "figures": hide(f)}
    if export:
        if product_id:
            blank = {k: None for k, _, _ in cols}
            rows = [{**blank, "no": f"Opening balance on {a:%d %b %Y}", "left": f["opening"], "left_value": f["opening_value"]}, *rows, {**blank, "no": f"Closing balance on {b:%d %b %Y}", "left": f["closing"], "left_value": f["closing_value"]}]
        return table_file(name, [SimpleNamespace(key=k, label=t, kind=d) for k, t, d in cols], rows, export if export in ("xlsx", "csv", "pdf") else "pdf", ctx.company.name)
    return {"from": a, "to": b, "items": rows, "columns": [dict(key=k, label=t, kind=d) for k, t, d in cols], **extra}


def day_of(v):
    try:
        return date.fromisoformat(v) if v else None
    except ValueError:
        fail("That is not a date.")
