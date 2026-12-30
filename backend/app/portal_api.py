"""Supplier portal. Every query is tied to the signed-in supplier; nothing here can change stock."""
from datetime import date, timedelta
from decimal import Decimal

from fastapi import APIRouter, Body, Depends
from pydantic import BaseModel, Field
from sqlalchemy import case, func, select

from . import models as m
from . import photos, product_file
from .core import C, J, ZERO, Ctx, ListQ, col, emit, expect, fact, fail, listing, need, next_no, notify, now, set_status
from .purchase_api import InvIn, SupplierQuoteIn, performance, save_quote, submit_invoice

api = APIRouter(prefix="/portal", tags=["Supplier portal"])
O, I, V, R, X = m.PurchaseOrder, m.PurchaseOrderItem, m.SupplierInvoice, m.RFQ, m.RFQSupplier
SEEN = ("sent", "clarification", "declined", "confirmed", "partially_received", "fully_received", "closed", "cancelled")
use, orders_desk, money_desk, head = need("portal.use"), need("portal.orders"), need("portal.money"), need("portal.profile")
N, NI = m.GoodsReceipt, m.GoodsReceiptItem


def me(ctx):
    return ctx.supplier_id or fail("This login is not linked to a supplier.", 403)


def my_po(ctx, id, lock=False):
    o = ctx.get(O, id, lock=lock)
    if o.supplier_id != me(ctx) or o.sent_at is None:
        fail("Not found", 404)
    return o


def my_rfq(ctx, id, lock=False):
    r = ctx.get(R, id, lock=lock)
    link = next((x for x in r.suppliers if x.supplier_id == me(ctx)), None)
    if not link or r.sent_at is None:
        fail("Not found", 404)
    return r, link


@api.get("/dashboard")
def dashboard(ctx: Ctx = use):
    db, sid = ctx.db, me(ctx)
    due = func.coalesce(O.promised_on, O.expected_on)
    live = O.status.in_(("sent", "clarification", "confirmed", "partially_received"))
    mine = [O.company_id == ctx.cid, O.supplier_id == sid, O.sent_at.is_not(None)]

    def n(*w):
        return db.scalar(select(func.count()).select_from(O).where(*mine, *w))
    bal = V.total - V.paid - V.debited
    owed, late, paid = db.execute(select(func.coalesce(func.sum(bal).filter(V.status.in_(("verified", "posted", "part_paid"))), 0), func.coalesce(func.sum(bal).filter(V.status.in_(("posted", "part_paid")), V.due_on < date.today()), 0), func.coalesce(func.sum(V.paid), 0)).where(V.company_id == ctx.cid, V.supplier_id == sid)).one()
    rfqs = db.scalar(select(func.count()).select_from(R).join(X, X.rfq_id == R.id).where(X.supplier_id == sid, R.company_id == ctx.cid, R.status == "sent", X.status.in_(("invited", "viewed")), R.respond_by >= date.today()))
    month = func.to_char(O.order_on, "YYYY-MM")
    trend = db.execute(select(month, func.sum(O.total)).where(*mine, O.status != "cancelled", O.order_on > date.today() - timedelta(days=365)).group_by(month).order_by(month)).all()
    nxt = db.execute(select(O.id, O.no, O.total, due.label("due"), O.status).where(*mine, live).order_by(due).limit(6)).all()
    s = db.get(m.Supplier, sid)
    soon = db.execute(select(m.Attachment.filename, m.Attachment.expires_on).where(m.Attachment.company_id == ctx.cid, m.Attachment.entity == "supplier", m.Attachment.entity_id == sid, m.Attachment.expires_on <= date.today() + timedelta(days=30)).order_by(m.Attachment.expires_on)).all()
    back = n(O.status == "clarification"), db.scalar(select(func.count()).select_from(V).where(V.company_id == ctx.cid, V.supplier_id == sid, V.status.in_(("mismatch", "rejected"))))
    score = performance(ctx, [sid]).get(sid, {}) if ctx.setting("supplier_score") else None
    cards = [
        dict(key="rfqs", label="Requests to answer", value=rfqs, link="/supplier/rfqs?status=sent", icon="file-question"), dict(key="confirm", label="Orders to confirm", value=n(O.status.in_(("sent", "clarification"))), link="/supplier/orders?status=sent,clarification", icon="clipboard-check"),
        dict(key="ship", label="Orders to deliver", value=n(O.status.in_(("confirmed", "partially_received"))), link="/supplier/orders?status=confirmed,partially_received", icon="truck"), dict(key="late", label="Late deliveries", value=n(live, due < date.today()), link="/supplier/orders?late=1", icon="alarm-clock", tone="bad"),
        dict(key="owed", label="Payment to come", value=owed, kind="money", link="/supplier/invoices?status=verified,posted,part_paid", icon="indian-rupee"), dict(key="overdue", label="Past due", value=late, kind="money", link="/supplier/invoices?overdue=1", icon="hourglass", tone="bad"),
        dict(key="back", label="Invoices returned or that differ", value=back[1], link="/supplier/invoices?status=mismatch,rejected", icon="file-text", tone="bad")]
    area = {"rfqs": "portal.orders", "confirm": "portal.orders", "ship": "portal.orders", "late": "portal.orders", "owed": "portal.money", "overdue": "portal.money", "back": "portal.money"}
    return {"supplier": s.name, "approved": s.approved, "kpis": [c for c in cards if ctx.can(area[c["key"]])], "papers": [dict(name=a, expires_on=b, gone=b < date.today()) for a, b in soon],
            "paid": paid if ctx.can("portal.money") else None, "trend": [dict(label=a, value=b) for a, b in trend], "next": [dict(x._mapping) for x in nxt], "performance": score}


@api.get("/products")
def products(q: ListQ = Depends(), ctx: Ctx = use):
    """What this supplier sells to the company, at its own rates."""
    P, T, G, U = m.Product, m.SupplierProduct, m.ProductCategory, m.ProductUnit
    return listing(ctx, q, "Products", [C("id", "", P.id, show=False), C("photo", "Photo", photos.link(), "photo"), C("sku", "Item code", func.coalesce(T.supplier_sku, P.sku)), C("name", "Product", P.name), C("category", "Category", G.name), C("hsn", "HSN", P.hsn), C("tax_rate", "GST", P.tax_rate, "pct"), C("rate", "Your rate", T.rate, "money"), C("brand", "", P.brand, show=False), C("unit", "", U.code, show=False), C("description", "", P.description, show=False)],
                   J(T, (P, P.id == T.product_id), (G, G.id == P.category_id), (U, U.id == P.unit_id)), [T.company_id == ctx.cid, T.supplier_id == me(ctx), P.active], [P.sku, P.name, T.supplier_sku], {}, sort="name", file=product_file.exporter(ctx, "rate", ctx.db.get(m.Supplier, me(ctx)).name))


@api.get("/orders")
def orders(q: ListQ = Depends(), ctx: Ctx = use):
    def total(c):
        return select(func.coalesce(func.sum(c), 0)).where(I.po_id == O.id).correlate(O).scalar_subquery()
    due = func.coalesce(O.promised_on, O.expected_on)
    return listing(ctx, q, "Purchase orders", [C("id", "", O.id, show=False), C("no", "Order", O.no, "doc:po"), C("order_on", "Date", O.order_on, "date"), C("due", "Deliver by", due, "date"), C("ordered", "Ordered", total(I.qty), "qty"), C("received", "Accepted", total(I.received), "qty"), C("total", "Total", O.total, "money", total=True), C("status", "Status", O.status, "status")],
                   O, [O.company_id == ctx.cid, O.supplier_id == me(ctx), O.sent_at.is_not(None)], [O.no], {"status": O.status, "late": lambda v: (due < date.today()) & O.status.in_(("sent", "clarification", "confirmed", "partially_received"))}, O.order_on)


@api.get("/rfqs")
def rfqs(q: ListQ = Depends(), ctx: Ctx = orders_desk):
    return listing(ctx, q, "Requests for quotation", [C("id", "", R.id, show=False), C("no", "Request", R.no, "doc:rfq"), C("sent_at", "Received", R.sent_at, "date"), C("respond_by", "Answer by", R.respond_by, "date"), C("required_on", "Goods needed", R.required_on, "date"), C("answer", "Your answer", X.status, "status")],
                   J(R, (X, X.rfq_id == R.id)), [R.company_id == ctx.cid, X.supplier_id == me(ctx), R.sent_at.is_not(None)], [R.no], {"status": R.status, "answer": X.status}, R.sent_at)


@api.post("/rfqs/{id}/quote")
def quote(id: int, d: SupplierQuoteIn, ctx: Ctx = orders_desk):
    r, _ = my_rfq(ctx, id, lock=True)
    save_quote(ctx, r, me(ctx), d)
    return {"message": "Your quotation was sent. You can change it until the deadline."}


@api.post("/rfqs/{id}/decline")
def decline(id: int, reason: str = Body(embed=True, min_length=3), ctx: Ctx = orders_desk):
    r, link = my_rfq(ctx, id, lock=True)
    expect(r, "sent")
    link.status = "declined"
    ctx.db.add(m.SupplierMessage(company_id=ctx.cid, supplier_id=me(ctx), doc_type="rfq", doc_id=id, from_supplier=True, body=f"Declined: {reason}"))
    notify(ctx, f"{ctx.db.get(m.Supplier, me(ctx)).name} declined {r.no}", reason, f"/app/doc/rfq/{id}", "warn", users=[r.buyer_id])
    emit(ctx.db, ctx.cid, "rfq", id, supplier_id=me(ctx))
    return {"ok": True}


class AgreeLine(BaseModel):
    po_item_id: int
    qty: Decimal = Field(ge=0)


@api.post("/orders/{id}/confirm")
def confirm(id: int, promised_on: date = Body(), note: str | None = Body(None), lines: list[AgreeLine] = Body([]), ctx: Ctx = orders_desk):
    """The supplier takes the order: when it comes, and how much of each line. A smaller quantity is told to the buyer, who changes the order."""
    o = my_po(ctx, id, True)
    expect(o, "sent", "clarification", "declined")
    by, less = {i.id: i for i in o.items}, []
    for l in lines:
        i = by.get(l.po_item_id) or fail("A line does not belong to this order.")
        if l.qty > i.qty:
            fail("You cannot confirm more than was ordered.")
        i.confirmed_qty = l.qty
        if l.qty < i.qty:
            less.append(f"{ctx.db.get(m.Product, i.product_id).name}: {l.qty.normalize():f} of {i.qty.normalize():f}")
    if lines and not any(l.qty for l in lines):
        fail("Nothing would be delivered. Refuse the order instead.")
    if promised_on < date.today():
        fail("The delivery date is in the past.")
    o.promised_on, o.supplier_note, o.confirmed_at = promised_on, note, now()
    set_status(ctx, o, "confirmed", f"Delivery on {promised_on:%d %b %Y}")
    late = o.expected_on and promised_on > o.expected_on
    name = ctx.db.get(m.Supplier, o.supplier_id).name
    notify(ctx, f"{name} confirmed {o.no}", f"Delivery on {promised_on:%d %b %Y}" + (f", later than the {o.expected_on:%d %b} you asked for" if late else ""), f"/app/doc/po/{id}", "warn" if late else "good", users=[o.buyer_id], perm="grn.approve", warehouse_id=o.warehouse_id)
    if less:
        notify(ctx, f"{name} can send less on {o.no}", ", ".join(less)[:480], f"/app/doc/po/{id}", "bad", users=[o.buyer_id], perm="purchase.dashboard")
    return {"message": "Order confirmed. The buyer was told about the smaller quantities." if less else "Order confirmed."}


@api.post("/orders/{id}/decline")
def refuse_order(id: int, reason: str = Body(embed=True, min_length=3, max_length=500), ctx: Ctx = orders_desk):
    o = my_po(ctx, id, True)
    expect(o, "sent", "clarification")
    ctx.db.add(m.SupplierMessage(company_id=ctx.cid, supplier_id=me(ctx), doc_type="po", doc_id=id, from_supplier=True, body=f"Refused: {reason}"))
    set_status(ctx, o, "declined", reason)
    notify(ctx, f"{ctx.db.get(m.Supplier, o.supplier_id).name} refused {o.no}", reason, f"/app/doc/po/{id}", "bad", users=[o.buyer_id], perm="purchase.dashboard")
    return {"message": "The buyer was told that you refuse this order."}


@api.post("/orders/{id}/change")
def ask_change(id: int, what: str = Body(min_length=3, max_length=700), deliver_on: date | None = Body(None), ctx: Ctx = orders_desk):
    """Asks for other terms. The order changes only when the buyer changes it."""
    o = my_po(ctx, id, True)
    expect(o, "sent", "clarification", "confirmed")
    if deliver_on and deliver_on < date.today():
        fail("The delivery date is in the past.")
    body = f"Asks for a change: {what}" + (f" Delivery on {deliver_on:%d %b %Y}." if deliver_on else "")
    ctx.db.add(m.SupplierMessage(company_id=ctx.cid, supplier_id=me(ctx), doc_type="po", doc_id=id, from_supplier=True, body=body[:1000]))
    if o.status == "sent":
        set_status(ctx, o, "clarification", "The supplier asks for a change")
    notify(ctx, f"{ctx.db.get(m.Supplier, o.supplier_id).name} asks to change {o.no}", body, f"/app/doc/po/{id}", "warn", users=[o.buyer_id])
    emit(ctx.db, ctx.cid, "po", id, supplier_id=o.supplier_id)
    return {"message": "Sent to the buyer. The order stays as it is until they change it."}


@api.get("/receipts")
def receipts(q: ListQ = Depends(), ctx: Ctx = use):
    """What the warehouse received. Quantities show once the receipt is posted."""
    def units(c):
        return case((N.status == "posted", select(func.coalesce(func.sum(c), 0)).where(NI.grn_id == N.id).correlate(N).scalar_subquery()))
    return listing(ctx, q, "Goods received", [C("id", "", N.id, show=False), C("no", "Receipt", N.no, "doc:grn"), C("po", "Order", O.no), C("received_on", "Received", N.received_on, "date"), C("received", "Received units", units(NI.received), "qty"), C("accepted", "Accepted", units(NI.accepted), "qty"), C("refused", "Rejected or damaged", units(NI.rejected + NI.damaged), "qty"), C("status", "Status", N.status, "status")],
                   J(N, (O, O.id == N.po_id)), [N.company_id == ctx.cid, N.supplier_id == me(ctx), N.status != "cancelled"], [N.no, O.no], {"status": N.status}, N.received_on)


@api.get("/payments/{id}/advice")
def advice(id: int, ctx: Ctx = money_desk):
    y = ctx.get(m.SupplierPayment, id)
    if y.supplier_id != me(ctx):
        fail("Not found", 404)
    return advice_pdf(ctx, y)


def advice_pdf(ctx, y):
    """What was paid, for which invoice, and what is left on it."""
    from .export import attach
    from .pdf import document_pdf
    v, s = ctx.db.get(V, y.invoice_id), ctx.db.get(m.Supplier, y.supplier_id)
    o = ctx.db.get(O, v.po_id)
    before = ctx.db.scalar(select(func.coalesce(func.sum(m.SupplierPayment.amount), 0)).where(m.SupplierPayment.invoice_id == v.id, m.SupplierPayment.id < y.id))
    d = {"type": "payment", "title": "Payment advice", "no": y.no, "status": "paid", "facts": [fact("Paid on", y.paid_on, "date"), fact("Paid by", y.method, "status"), fact("Reference", y.reference)],
         "columns": [col("no", "Invoice"), col("on", "Invoice date", "date"), col("order", "Order"), col("total", "Invoice total", "money"), col("before", "Paid before", "money"), col("off", "Debit notes", "money"), col("now", "Paid now", "money"), col("left", "Left", "money")],
         "lines": [dict(no=v.invoice_no, on=v.invoice_on, order=o.no if o else None, total=v.total, before=before, off=v.debited, now=y.amount, left=v.total - v.debited - before - y.amount)], "totals": [dict(label="Paid now", value=y.amount)]}
    return attach(document_pdf(ctx.company, d, s), f"{y.no.replace('/', '-')}.pdf", "application/pdf")


@api.post("/messages")
def message(doc_type: str = Body(pattern="^(rfq|po)$"), doc_id: int = Body(), body: str = Body(min_length=1, max_length=1000), ctx: Ctx = use):
    if doc_type == "po":
        doc = my_po(ctx, doc_id, True)
        if doc.status == "sent":
            set_status(ctx, doc, "clarification", "The supplier has a question")
    else:
        doc, _ = my_rfq(ctx, doc_id)
    ctx.db.add(m.SupplierMessage(company_id=ctx.cid, supplier_id=me(ctx), doc_type=doc_type, doc_id=doc_id, from_supplier=True, body=body))
    notify(ctx, f"Question about {doc.no}", body, f"/app/doc/{doc_type}/{doc_id}", "warn", users=[doc.buyer_id])
    emit(ctx.db, ctx.cid, doc_type, doc_id, supplier_id=me(ctx))
    return {"message": "Sent to the buyer."}


class ShipLine(BaseModel):
    po_item_id: int
    qty: Decimal = Field(ge=0)


class ShipIn(BaseModel):
    shipped_on: date
    expected_on: date
    transporter: str = Field(min_length=2)
    vehicle_no: str | None = None
    tracking_no: str | None = None
    notes: str | None = None
    lines: list[ShipLine]


@api.post("/orders/{id}/ship")
def ship(id: int, d: ShipIn, ctx: Ctx = orders_desk):
    o = my_po(ctx, id, True)
    expect(o, "confirmed", "partially_received")
    if d.expected_on < d.shipped_on:
        fail("Arrival cannot be before shipping.")
    M = m.PurchaseDelivery
    road = {}
    for v in ctx.db.scalars(select(M).where(M.po_id == id, M.status.in_(("shipped", "delayed", "arrived")))):
        for l in v.lines:
            road[l["po_item_id"]] = road.get(l["po_item_id"], ZERO) + Decimal(str(l["qty"]))
    by, lines = {i.id: i for i in o.items}, []
    for l in d.lines:
        if not l.qty:
            continue
        i = by.get(l.po_item_id) or fail("A line does not belong to this order.")
        left = i.qty - i.received - road.get(i.id, ZERO)
        if l.qty > left:
            fail(f"Only {max(left, ZERO).normalize():f} are left to ship on a line.")
        lines.append({"po_item_id": i.id, "product_id": i.product_id, "qty": float(l.qty)})
    if not lines:
        fail("Enter what you are shipping.")
    v = M(company_id=ctx.cid, no=next_no(ctx, "SH"), po_id=id, supplier_id=o.supplier_id, status="shipped", lines=lines, **d.model_dump(exclude={"lines"}))
    ctx.db.add(v)
    set_status(ctx, v, "shipped")
    emit(ctx.db, ctx.cid, "po", id, supplier_id=o.supplier_id)
    notify(ctx, f"Shipment on its way for {o.no}", f"{d.transporter} {d.vehicle_no or ''}, expected {d.expected_on:%d %b}", "/app/inventory/receipts", users=[o.buyer_id], perm="grn.edit", warehouse_id=o.warehouse_id)
    return {"message": "The warehouse can now see this shipment."}


@api.post("/deliveries/{id}/update")
def update_delivery(id: int, expected_on: date = Body(), note: str = Body(min_length=3), ctx: Ctx = orders_desk):
    v = ctx.get(m.PurchaseDelivery, id, lock=True)
    if v.supplier_id != me(ctx):
        fail("Not found", 404)
    expect(v, "shipped", "delayed")
    late = v.expected_on and expected_on > v.expected_on
    v.expected_on, v.notes = expected_on, note
    set_status(ctx, v, "delayed" if late else "shipped", note)
    o = ctx.db.get(O, v.po_id)
    notify(ctx, f"{'Delay' if late else 'Update'} on {o.no}", f"Now expected {expected_on:%d %b}. {note}", f"/app/doc/po/{o.id}", "warn" if late else "info", users=[o.buyer_id], perm="grn.edit", warehouse_id=o.warehouse_id)
    return {"ok": True}


@api.get("/invoices")
def invoices(q: ListQ = Depends(), ctx: Ctx = money_desk):
    return listing(ctx, q, "Invoices", [C("id", "", V.id, show=False), C("invoice_no", "Invoice", V.invoice_no, "doc:supplier_invoice"), C("po", "Order", O.no), C("invoice_on", "Date", V.invoice_on, "date"), C("due_on", "Due", V.due_on, "date"), C("total", "Total", V.total, "money", total=True), C("paid", "Paid", V.paid, "money", total=True), C("balance", "Balance", V.total - V.paid - V.debited, "money", total=True), C("status", "Status", V.status, "status")],
                   J(V, (O, O.id == V.po_id)), [V.company_id == ctx.cid, V.supplier_id == me(ctx)], [V.invoice_no, O.no], {"status": V.status, "overdue": lambda v: V.status.in_(("posted", "part_paid")) & (V.due_on < date.today())}, V.invoice_on)


@api.post("/invoices")
def invoice(d: InvIn, ctx: Ctx = money_desk):
    v = submit_invoice(ctx, me(ctx), d)
    return {"id": v.id, "message": "Invoice submitted. It matches the order." if v.status == "matched" else "Invoice submitted. The buyer will check some differences.", "open": f"/supplier/doc/supplier_invoice/{v.id}"}


@api.get("/payments")
def payments(q: ListQ = Depends(), ctx: Ctx = money_desk):
    Y = m.SupplierPayment
    return listing(ctx, q, "Payments", [C("id", "", Y.id, show=False), C("no", "Payment", Y.no), C("paid_on", "Date", Y.paid_on, "date"), C("invoice", "Invoice", V.invoice_no), C("method", "Method", Y.method, "status"), C("reference", "Reference", Y.reference), C("amount", "Amount", Y.amount, "money", total=True)],
                   J(Y, (V, V.id == Y.invoice_id)), [Y.company_id == ctx.cid, Y.supplier_id == me(ctx)], [Y.no, V.invoice_no, Y.reference], {}, Y.paid_on)


@api.get("/returns")
def returns(q: ListQ = Depends(), ctx: Ctx = use):
    Y, G = m.PurchaseReturn, m.GoodsReceipt
    return listing(ctx, q, "Returns", [C("id", "", Y.id, show=False), C("no", "Return", Y.no, "doc:purchase_return"), C("grn", "Receipt", G.no), C("kind", "Reason", Y.kind, "status"), C("debit_note_no", "Debit note", Y.debit_note_no), C("amount", "Value", Y.amount, "money", total=True), C("status", "Status", Y.status, "status")],
                   J(Y, (G, G.id == Y.grn_id)), [Y.company_id == ctx.cid, Y.supplier_id == me(ctx), Y.status.in_(("sent", "acknowledged"))], [Y.no], {"status": Y.status}, Y.dispatched_at)


@api.post("/returns/{id}/acknowledge")
def acknowledge(id: int, ctx: Ctx = use):
    y = ctx.get(m.PurchaseReturn, id, lock=True)
    if y.supplier_id != me(ctx):
        fail("Not found", 404)
    expect(y, "sent")
    y.acknowledged_at = now()
    set_status(ctx, y, "acknowledged")
    notify(ctx, f"{y.no} acknowledged by the supplier", "", f"/app/doc/purchase_return/{id}", "good", perm="preturn.edit")
    return {"message": "Thank you. The buyer has been told."}


EDITABLE = ("contact", "phone", "email", "address", "gstin", "pan", "categories", "bank_name", "bank_account", "bank_ifsc")


@api.get("/profile")
def profile(ctx: Ctx = use):
    s, G, A = ctx.db.get(m.Supplier, me(ctx)), m.SupplierChange, m.Attachment
    data = {k: getattr(s, k) for k in ("id", "code", "name", "payment_days", "approved", *EDITABLE)}
    if data["bank_account"]:
        data["bank_account"] = "•••• " + data["bank_account"][-4:]
    wait = ctx.db.scalars(select(G).where(G.supplier_id == s.id, G.company_id == ctx.cid).order_by(G.id.desc()).limit(5)).all()
    return {**data, "changes": [dict(id=g.id, fields=list(g.changes), status=g.status, reason=g.reason, created_at=g.created_at) for g in wait],
            "documents": [dict(id=a.id, filename=a.filename, kind=a.kind, size=a.size, expires_on=a.expires_on, created_at=a.created_at) for a in ctx.db.scalars(select(A).where(A.entity == "supplier", A.entity_id == s.id, A.company_id == ctx.cid))]}


@api.post("/profile")
def change_profile(changes: dict[str, str | None] = Body(embed=True), ctx: Ctx = head):
    """Edits wait for the buyer's approval, so a stolen login cannot redirect payments."""
    s = ctx.db.get(m.Supplier, me(ctx))
    clean = {k: (v or "").strip()[:400] or None for k, v in changes.items() if k in EDITABLE and "•" not in (v or "") and ((v or "").strip() or None) != getattr(s, k)}
    if not clean:
        fail("Nothing was changed.")
    G = m.SupplierChange
    if ctx.db.scalar(select(G.id).where(G.supplier_id == s.id, G.status == "pending")):
        fail("An earlier change is still waiting for approval.", 409)
    ctx.db.add(G(company_id=ctx.cid, supplier_id=s.id, changes=clean, status="pending"))
    bank = any(k.startswith("bank") for k in clean)
    notify(ctx, f"{s.name} asked to change {'bank details' if bank else 'their profile'}", ", ".join(clean).replace("_", " "), f"/app/purchase/suppliers/{s.id}", "warn", perm="payment.post" if bank else "supplier.edit")
    emit(ctx.db, ctx.cid, "supplier", s.id, supplier_id=s.id)
    return {"message": "Sent for approval. Your current details stay in use until then."}
