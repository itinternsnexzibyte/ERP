"""Detail view of every document: facts, lines, related records, history, and the actions this user may take now."""
import io
import logging
from datetime import date

from fastapi import APIRouter, Body, HTTPException
from sqlalchemy import select

from . import engine, models as m, photos, stock
from .core import DOCS, ZERO, Ctx, F, act, col, decide, document, expect, fact, fail, link_to, listing, names, need, ListQ, C, J, may_decide, D
from .db import settings
from .inventory_api import gate
from .ledger import credit_state
from .mobile import estimate_of, may_hand_out, shared_paper
from .nostock import tickets
from .portal_api import me, my_po, my_rfq
from .quote_mail import can_mail
from fastapi import Depends

api = APIRouter(tags=["Documents"])
log = logging.getLogger("erp.pdf")
VIEW = {"visit": ["visit.view"], "quotation": ["quotation.view"], "order": ["order.view"], "invoice": ["order.view", "accounts.view", "invoice.post"], "sales_return": ["return.edit", "stock.view", "accounts.view"],
        "incentive": ["target.view"], "grn": ["grn.edit", "stock.view", "po.view"], "pick": ["pick.do", "stock.view"], "pack": ["pick.do", "dispatch.do", "invoice.post"], "dispatch": ["dispatch.do", "stock.view", "order.view"],
        "transfer": ["transfer.edit", "stock.view"], "adjustment": ["adjust.edit", "stock.view"], "count": ["count.edit", "stock.view"], "requisition": ["pr.view"], "rfq": ["rfq.view"], "po": ["po.view"],
        "supplier_invoice": ["pinvoice.view", "accounts.view"], "purchase_return": ["preturn.edit", "po.view", "accounts.view", "dispatch.do", "grn.post"], "supplier": ["supplier.view"], "customer": ["customer.view"], "lead": ["lead.view"], "product": ["product.view"]}
BUILD = {}
REASON = [F("reason", "Reason", "textarea", required=True)]


def builds(kind):
    def wrap(fn):
        BUILD[kind] = fn
        return fn
    return wrap


def prods(ctx, items):
    ids = {i.product_id for i in items}
    return {p.id: p for p in ctx.db.scalars(select(m.Product).where(m.Product.id.in_(ids)))} if ids else {}


def pl(P, i, **kw):
    p = P[i.product_id]
    return {"id": i.id, "product_id": p.id, "sku": p.sku, "name": p.name, "photo": photos.link_of(p), **kw}


def find(ctx, M, *where):
    return ctx.db.scalars(select(M).where(M.company_id == ctx.cid, *where).order_by(M.id)).all()


def nm(ctx, M, id, attr="name"):
    return ctx.db.scalar(select(getattr(M, attr)).where(M.id == id)) if id else None


SKU = [col("sku", "SKU"), col("name", "Product")]
SALE = SKU + [col("qty", "Quantity", "qty"), col("unit_price", "Rate", "money"), col("discount_pct", "Discount", "pct"), col("tax_rate", "GST", "pct"), col("amount", "Amount", "money")]


def sale_line(P, i):
    return pl(P, i, qty=i.qty, unit_price=i.unit_price, discount_pct=i.discount_pct, tax_rate=i.tax_rate, amount=i.amount)


def sums(x, extra=()):
    rows = [("Subtotal", x.subtotal), *([("Discount given", x.discount)] if getattr(x, "discount", 0) else []), *extra, ("GST", x.tax), ("Total", x.total)]
    return [dict(label=a, value=b) for a, b in rows]


@builds("visit")
def visit(ctx, x):
    ctx.check_owner(x.user_id, x.created_by)
    own, k = x.user_id == ctx.uid, ctx.db.get(m.Customer, x.customer_id) if x.customer_id else None
    far = x.distance_m is not None and x.distance_m > ctx.setting("visit_radius_m")
    return document(ctx, x, f"Visit to {k.name if k else nm(ctx, m.Lead, x.lead_id)}", ["planned", "in_progress", "completed"], [
        fact("Salesperson", nm(ctx, m.User, x.user_id)), fact("Planned", x.planned_at, "datetime"), fact("Purpose", x.purpose), fact("Checked in", x.in_at, "datetime"), fact("Checked out", x.out_at, "datetime"), fact("Outcome", x.outcome, "status"),
        fact("Distance from customer", None if x.distance_m is None else f"{x.distance_m:,.0f} m"), fact("Notes", x.notes, "long"), fact("Customer feedback", x.feedback, "long"), fact("Why not met", x.fail_reason), fact("Next follow-up", x.next_followup_on, "date")], [], [],
        [act(ctx, "cancel", "Cancel visit", f"/visits/{x.id}/cancel", x.status == "planned", "visit.edit", "danger", REASON)],
        flags=[dict(tone="warn", text="Checked in away from the customer's address.") if far else None, dict(tone="info", text="No location was captured.") if x.in_at and x.in_lat is None else None,
               dict(tone="info", text="Use Field visits to check in.") if own and x.status == "planned" else None,
               dict(tone="bad", text="This visit was missed. Cancel it and give the reason, then plan it again if it is still needed.") if x.status == "planned" and x.planned_at and x.planned_at.date() < date.today() else None])


def mail_state(ctx, x, kind="quotation"):
    """What became of the newest e-mail with this document. The mail service says accepted, not read."""
    Z = m.OutboxMessage
    z = ctx.db.scalar(select(Z).where(Z.company_id == ctx.cid, Z.link == f"/app/doc/{kind}/{x.id}", Z.html.is_not(None)).order_by(Z.id.desc()).limit(1))
    if not z:
        return None
    return {"queued": "Waiting to be sent", "sent": "Sent"}.get(z.status, f"Not sent: {z.error or 'the address did not accept it'}"[:160])


@builds("quotation")
def quotation(ctx, x):
    ctx.check_owner(x.owner_id, x.created_by)
    P, k, s = prods(ctx, x.items), ctx.db.get(m.Customer, x.customer_id), x.status
    old = s in ("sent", "approved") and x.valid_until < date.today()
    whs = [dict(value=w.id, label=w.name) for w in find(ctx, m.Warehouse, m.Warehouse.active)]
    sibs = [q for q in find(ctx, m.Quotation, m.Quotation.no == x.no) if q.id != x.id]
    live, free, lines = s not in ("converted", "rejected", "expired", "superseded"), stock.available(ctx.db, ctx.cid, [i.product_id for i in x.items]), []
    for i in x.items:
        got = max(free[i.product_id], ZERO)
        lines.append(sale_line(P, i) | dict(in_stock=got, out_stock=max(i.qty - got, ZERO)))
    waiting = [t for t in tickets(ctx, x) if t.status != "cancelled"]
    return document(ctx, x, f"Quotation for {k.name}", ["draft", "pending_approval", "approved", "sent", "accepted", "converted"], [
        fact("Customer", k.name, link=f"/app/sales/customers/{k.id}"), fact("Customer's e-mail", k.email), fact("Salesperson", nm(ctx, m.User, x.owner_id)), fact("Date", x.quote_on, "date"), fact("Valid until", x.valid_until, "date"), fact("Revision", x.revision), fact("Largest discount", x.max_discount_pct, "pct"),
        fact("Payment terms", x.payment_terms), fact("Delivery terms", x.delivery_terms), fact("Notes", x.notes, "long"), fact("Declined because", x.reject_reason), fact("E-mail to the customer", mail_state(ctx, x))], [col("photo", "Photo", "photo"), *SALE[:3], *([col("in_stock", "In stock", "qty"), col("out_stock", "Out of stock", "qty")] if live else []), *SALE[3:]], lines, [
        act(ctx, "submit", "Submit for approval", f"/quotations/{x.id}/submit", s == "draft", "quotation.edit", "primary", icon="send"),
        act(ctx, "edit", "Edit", f"goto:/app/sales/quotations/{x.id}/edit", s == "draft", "quotation.edit"),
        act(ctx, "send", "E-mail to the customer" if can_mail(k.email) else "Mark as sent", f"/quotations/{x.id}/send", s == "approved" and not old, "quotation.edit", "primary", icon="send"),
        act(ctx, "mail", "E-mail again", f"/quotations/{x.id}/mail", s == "sent" and not old and settings.mail_ready, "quotation.edit", fields=[F("email", "Customer's e-mail", "email", value=k.email, required=True)], icon="mail"),
        act(ctx, "accept", "Customer accepted", f"/quotations/{x.id}/accept", s == "sent" and not old, "quotation.edit", "primary", icon="check"),
        act(ctx, "decline", "Customer declined", f"/quotations/{x.id}/decline", s == "sent", "quotation.edit", "danger", REASON),
        act(ctx, "convert", "Create sales order", f"/quotations/{x.id}/convert", s == "accepted", "order.edit", "primary", [F("warehouse_id", "Send from", "select", options=whs, required=True, value=whs[0]["value"] if len(whs) == 1 else None), F("deliver_by", "Deliver by", "date"), F("delivery_address", "Delivery address", "textarea", value=next((a.line for a in k.addresses if a.kind == "shipping"), None)), F("customer_ref", "Customer's order number")], icon="shopping-cart"),
        act(ctx, "revise", "Revise", f"/quotations/{x.id}/revise", s in ("approved", "sent", "rejected", "expired"), "quotation.edit", icon="copy")],
        [*[link_to(t, "No-stock ticket") for t in waiting], *[link_to(q, f"Revision {q.revision}") for q in sibs], *[link_to(e, "Estimate") for e in estimate_of(ctx, x.id, *[q.id for q in sibs])], *[link_to(o, "Sales order") for o in find(ctx, m.SalesOrder, m.SalesOrder.quotation_id == x.id)]], sums(x), pdf=True, flags=[dict(tone="warn", text="The validity date has passed. Revise it to continue.") if old else None])


@builds("order")
def order(ctx, x):
    if ctx.role.scope != "all":
        ctx.check_owner(x.owner_id, x.created_by)
    P, k, s, db = prods(ctx, x.items), ctx.db.get(m.Customer, x.customer_id), x.status, ctx.db
    live = s in stock.OPEN_ORDER
    free = stock.available(db, ctx.cid, [i.product_id for i in x.items], x.warehouse_id)
    lines = [pl(P, i, qty=i.qty, unit_price=i.unit_price, discount=i.discount_pct, tax=i.tax_rate, amount=i.amount, free=free[i.product_id], reserved=i.reserved, dispatched=i.dispatched, to_go=i.qty - i.dispatched if s != "cancelled" else ZERO, waiting=(i.qty - i.reserved - i.dispatched) if live else ZERO) for i in x.items]
    R = m.StockReservation
    held = db.scalars(select(R).where(R.order_id == x.id, R.status == "active", R.qty > R.picked)).all()
    cr = credit_state(ctx, k)
    from .controls import dispatch_stop, released
    from .sales_api import credit_stop
    stop = credit_stop(ctx, x, k) if s == "draft" else None
    free_go = released(ctx, x) if stop else None
    late = dispatch_stop(ctx, x) if live else None
    from .invoice_mail import pay_state, pays_first
    bills, to_pay = pay_state(ctx, x.id) if s != "cancelled" and pays_first(ctx, k) else ([], ZERO)
    short, part = any(l["waiting"] > 0 for l in lines), (float(sum(i.dispatched for i in x.items)), float(sum(i.qty for i in x.items)))
    q = db.get(m.Quotation, x.quotation_id) if x.quotation_id else None
    prs = find(ctx, m.PurchaseRequisition, m.PurchaseRequisition.sales_order_id == x.id)
    pos = find(ctx, m.PurchaseOrder, m.PurchaseOrder.requisition_id.in_([p.id for p in prs])) if prs else []
    team = db.execute(select(m.User.id, m.User.name).join(m.EmployeeProfile, m.EmployeeProfile.user_id == m.User.id).join(m.RolePermission, m.RolePermission.role_id == m.EmployeeProfile.role_id).join(m.Permission, m.Permission.id == m.RolePermission.permission_id)
                      .join(m.Role, m.Role.id == m.EmployeeProfile.role_id).where(m.EmployeeProfile.company_id == ctx.cid, m.EmployeeProfile.active, m.Permission.key == "pick.do", m.Role.key.not_in(("owner", "admin")))).all()
    return document(ctx, x, f"Order for {k.name}", ["draft", "confirmed", "processing", "partially_dispatched", "dispatched", "completed"], [
        fact("Customer", k.name, link=f"/app/sales/customers/{k.id}"), fact("Phone", k.phone), fact("E-mail", k.email), fact("GSTIN", k.gstin), fact("From quotation", q and q.no, link=q and f"/app/doc/quotation/{q.id}"), fact("Salesperson", nm(ctx, m.User, x.owner_id)), fact("Date", x.order_on, "date"), fact("Deliver by", x.deliver_by, "date"), fact("Warehouse", nm(ctx, m.Warehouse, x.warehouse_id)), fact("Customer's order number", x.customer_ref),
        fact("Delivery address", x.delivery_address, "long"), fact("Payment terms", x.payment_terms), fact("Customer owes", cr["outstanding"], "money"), fact("Overdue", cr["overdue"], "money"), fact("Credit released because", x.credit_override_reason), fact("Notes", x.notes, "long"), fact("Cancelled because", x.cancel_reason)],
        SKU + [col("qty", "Ordered", "qty"), col("dispatched", "Delivered", "qty"), col("to_go", "Pending", "qty"), col("unit_price", "Rate", "money"), col("discount", "Disc.", "pct"), col("tax", "GST", "pct"), col("amount", "Amount", "money"), col("reserved", "Held", "qty"), col("waiting", "Waiting for stock", "qty"), col("free", "Free now", "qty")], lines, [
        act(ctx, "confirm", "Confirm order", f"/orders/{x.id}/confirm", s == "draft", "order.confirm", "primary", [F("override_reason", "Reason for releasing the credit block", "textarea", required=True)] if stop and not free_go and ctx.can("credit.override") else None, confirm="Stock will be held and any shortage sent to Purchase.", icon="check"),
        act(ctx, "release", "Ask for credit release", f"/orders/{x.id}/credit-release", (s == "draft" and not ctx.can("credit.override") and bool(stop)) or bool(late), "order.edit", fields=[F("reason", "Why should this order go anyway?", "textarea", required=True)], icon="unlock"),
        act(ctx, "edit", "Edit", f"goto:/app/sales/orders/{x.id}/edit", s == "draft" and not x.quotation_id, "order.edit"),
        act(ctx, "delivery", "Delivery details", f"/quotations/{x.quotation_id}/convert", s == "draft" and bool(x.quotation_id), "order.edit", fields=[F("warehouse_id", "Send from", "select", options=[dict(value=w.id, label=w.name) for w in find(ctx, m.Warehouse, m.Warehouse.active)], required=True, value=x.warehouse_id), F("deliver_by", "Deliver by", "date", value=x.deliver_by), F("delivery_address", "Delivery address", "textarea", value=x.delivery_address), F("customer_ref", "Customer's order number", value=x.customer_ref)], icon="truck"),
        act(ctx, "pick", "Start picking", f"/orders/{x.id}/pick", live and bool(held), "pick.do", "primary", [F("assigned_to", "Give to", "select", options=[dict(value=a, label=b) for a, b in team])], icon="package-search"),
        act(ctx, "allocate", "Check stock again", f"/orders/{x.id}/allocate", live and short, ["reserve.manage", "order.confirm"], icon="refresh-cw"),
        act(ctx, "amend", "Change quantities", f"/orders/{x.id}/amend", live, "order.cancel", fields=[F("lines", "Quantities", "lines", columns=[col("name", "Product"), F("qty", "New quantity", "number")], rows=[dict(id=l["id"], name=l["name"], qty=l["qty"]) for l in lines]), *REASON]),
        act(ctx, "schedule", "Set delivery day", f"/orders/{x.id}/schedule", s == "draft" or live, "order.edit", fields=[F("deliver_by", "Deliver on", "date", required=True), F("delivery_slot", "Time of day", hint="For example 10 to 12"), *REASON], icon="calendar-clock"),
        act(ctx, "cancel", "Cancel order", f"/orders/{x.id}/cancel", s == "draft" or (s in ("confirmed", "processing") and ctx.can("order.cancel")), ["order.cancel", "order.edit"], "danger", REASON)],
        [link_to(q, "Quotation") if q else None, *[link_to(p, "Purchase requisition") for p in prs], *[link_to(p, "Purchase order") for p in pos], *[link_to(t, "Pick") for t in find(ctx, m.PickingTask, m.PickingTask.order_id == x.id)], *[link_to(t, "Packing slip") for t in find(ctx, m.PackingRecord, m.PackingRecord.order_id == x.id)],
         *[link_to(t, "Tax invoice") for t in find(ctx, m.SalesInvoice, m.SalesInvoice.order_id == x.id)], *[link_to(t, "Dispatch") for t in find(ctx, m.DispatchRecord, m.DispatchRecord.order_id == x.id)]], sums(x), pdf=True,
        flags=[dict(tone="warn", text=f"Waiting for payment of {to_pay:,.2f} on {', '.join(i.no for i in bills if i.total > i.paid + i.credited)}. Once it is paid, the order is confirmed and the customer gets the invoice by e-mail.") if to_pay > 0 else dict(tone="good", text="Payment received. The order is confirmed.") if any(i.paid for i in bills) else None, dict(tone="good", text=f"Released from the credit block by {free_go.no}.") if free_go else dict(tone="bad", text=f"Credit block: {stop}") if stop else None, dict(tone="bad", text=f"Dispatch is held back: {late}") if late else None, dict(tone="warn", text=f"Part delivered: {part[0]:g} of {part[1]:g} units sent, {part[1] - part[0]:g} pending.") if s == "partially_dispatched" else None, dict(tone="warn", text="Some lines are waiting for stock.") if short else None])


@builds("invoice")
def invoice(ctx, x):
    if ctx.role.scope != "all":
        ctx.check_owner(x.owner_id)
    P, k = prods(ctx, x.items), ctx.db.get(m.Customer, x.customer_id)
    sent = ctx.db.scalar(select(m.DispatchRecord).where(m.DispatchRecord.invoice_id == x.id))
    tax = [("CGST", x.cgst), ("SGST", x.sgst), ("IGST", x.igst)]
    rec = ctx.db.execute(select(m.Receipt.no, m.Receipt.received_on, m.Receipt.method, m.ReceiptAllocation.amount).join(m.Receipt, m.Receipt.id == m.ReceiptAllocation.receipt_id).where(m.ReceiptAllocation.invoice_id == x.id)).all()
    whs = [dict(value=w.id, label=w.name) for w in find(ctx, m.Warehouse, m.Warehouse.active)]
    left, mailed = x.total - x.paid - x.credited, mail_state(ctx, x, "invoice")
    return document(ctx, x, f"{'Debit note' if x.kind == 'debit_note' else 'Tax invoice'} for {k.name}", ["posted", "part_paid", "paid"], [fact("Customer", k.name, link=f"/app/sales/customers/{k.id}"), fact("GSTIN", k.gstin), fact("Date", x.invoice_on, "date"), fact("Due", x.due_on, "date"), fact("E-way bill", x.eway_no), fact("Paid", x.paid, "money"), fact("Credited", x.credited, "money"), fact("Balance", left, "money"), fact("E-mail to the customer", mailed), fact("IRN", x.irn, "long")],
        SALE if x.items else [col("name", "Description"), col("rate", "GST %", "pct"), col("amount", "Amount", "money")], [sale_line(P, i) for i in x.items] or [dict(id=1, name=x.memo, rate=x.tax_rate, amount=x.subtotal)], [
        act(ctx, "paid", "Confirm payment", f"/invoices/{x.id}/paid", left > 0, "receipt.post", "primary", [F("amount", "Amount received", "number", required=True, value=left), F("received_on", "Received on", "date", required=True, value=date.today()), F("method", "How", "select", options=[dict(value=a, label=b) for a, b in (("bank", "Bank"), ("upi", "UPI"), ("cash", "Cash"), ("card", "Card"), ("cheque", "Cheque"))], required=True, value="bank"), F("reference", "Bank or UPI reference")], icon="check"),
        act(ctx, "mail", "E-mail again" if mailed else "E-mail to the customer", f"/invoices/{x.id}/mail", settings.mail_ready, "invoice.post", fields=[F("email", "Customer's e-mail", "email", value=k.email, required=True)], icon="mail"),
        act(ctx, "receipt", "Record receipt", f"goto:/app/accounts/receivables?customer={k.id}", left > 0, "receipt.post", icon="banknote"),
        act(ctx, "eway", "Add e-way bill number", f"/invoices/{x.id}/eway", not sent and x.kind == "goods", "invoice.post", fields=[F("eway_no", "12-digit number from the GST e-way portal", required=True, value=x.eway_no)]),
        act(ctx, "return", "Customer return", f"/invoices/{x.id}/return", bool(sent), "return.edit", fields=[F("warehouse_id", "Return to", "select", options=whs, required=True), F("lines", "What came back", "lines", key="invoice_item_id", columns=[col("name", "Product"), col("qty", "Sold", "qty"), F("good_qty", "Good", "number"), F("damaged_qty", "Damaged", "number")], rows=[dict(id=i.id, name=P[i.product_id].name, qty=i.qty, good_qty=0, damaged_qty=0) for i in x.items]), *REASON])],
        [link_to(ctx.db.get(m.SalesOrder, x.order_id), "Sales order") if x.order_id else None, link_to(sent, "Dispatch") if sent else None, *[link_to(r, "Return") for r in find(ctx, m.SalesReturn, m.SalesReturn.invoice_id == x.id)]],
        [dict(label="Before tax", value=x.subtotal), *[dict(label=a, value=b) for a, b in tax if b], dict(label="Total", value=x.total)], [dict(title="Receipts", columns=[col("no", "Receipt"), col("received_on", "Date", "date"), col("method", "Method", "status"), col("amount", "Amount", "money")], rows=[dict(r._mapping) for r in rec])] if rec else [], True,
        [dict(tone="bad", text=f"{(date.today() - x.due_on).days} days overdue.") if left > 0 and x.due_on < date.today() else None])


@builds("sales_return")
def sales_return(ctx, x):
    P = prods(ctx, x.items)
    return document(ctx, x, f"Return from {nm(ctx, m.Customer, x.customer_id)}", ["pending_approval", "approved", "posted"], [fact("Warehouse", nm(ctx, m.Warehouse, x.warehouse_id)), fact("Reason", x.reason, "long"), fact("Posted", x.posted_at, "datetime")], SKU + [col("good_qty", "Good", "qty"), col("damaged_qty", "Damaged", "qty"), col("amount", "Credit", "money")],
        [pl(P, i, good_qty=i.good_qty, damaged_qty=i.damaged_qty, amount=i.amount) for i in x.items], [act(ctx, "post", "Post return", f"/sales-returns/{x.id}/post", x.status == "approved", "grn.post", "primary", confirm="Good units go back into stock and the customer is credited.", icon="check")],
        [link_to(ctx.db.get(m.SalesInvoice, x.invoice_id), "Tax invoice")], [dict(label="Credit note", value=x.amount)], pdf=True)


@builds("incentive")
def incentive(ctx, x):
    ctx.check_owner(x.user_id)
    r, t, w, s = ctx.db.get(m.IncentiveRule, x.rule_id), ctx.db.get(m.SalesTarget, x.target_id), x.work or {}, x.status
    pay = ctx.db.get(m.Record, x.payroll_id) if x.payroll_id else None
    rows = [dict(id=i, name=e["what"], why=e["why"], value=e["value"]) for i, e in enumerate(w.get("not_counted") or [])] + [dict(id=100 + i, name=e["rule"], why=e["why"], value=None) for i, e in enumerate(w.get("left_out") or [])]
    return document(ctx, x, f"Incentive for {nm(ctx, m.User, x.user_id)}", ["draft", "pending_approval", "approved", "in_payroll", "paid"], [fact("From", t.starts_on, "date"), fact("To", t.ends_on, "date"), fact("Target", t.target, "money"), fact("Reached", x.achieved, "money"), fact("Of target", x.achievement_pct, "pct"),
        fact("Rule", w.get("rule") or r.name), fact("Counted on", (w.get("basis") or "revenue").capitalize()), fact("Amount counted", w.get("counted", x.achieved), "money"), fact("Rate", w.get("rate", r.rate_pct), "pct"), fact("Fixed amount", w.get("fixed", r.fixed_amount), "money"), fact("Taken over by payroll", pay.no if pay and ctx.can("hr.view") else "Yes" if pay else None)],
        [col("name", "Looked at"), col("why", "Why it does not count"), col("value", "Amount", "money")] if rows else [], rows, [act(ctx, "again", "Work out again", f"/targets/{x.target_id}/incentive", s == "rejected", "target.manage", "primary", confirm="The figures are taken again and the incentive goes for approval once more.", icon="refresh-cw")], totals=[dict(label="Incentive", value=x.amount)], pdf=True)


@builds("grn")
def grn(ctx, x):
    P, s, po = prods(ctx, x.items), x.status, ctx.db.get(m.PurchaseOrder, x.po_id)
    by = names(ctx.db, [x.created_by, x.inspected_by, x.approved_by, x.posted_by])
    bins = [dict(value=b.id, label=b.code) for b in find(ctx, m.WarehouseLocation, m.WarehouseLocation.warehouse_id == x.warehouse_id, m.WarehouseLocation.active)]
    track = [P[i.product_id] for i in x.items]
    cols = [col("name", "Product"), col("ordered", "Ordered", "qty"), F("received", "Received", "number"), F("accepted", "Accepted", "number"), F("rejected", "Rejected", "number"), F("damaged", "Damaged", "number"), F("location_id", "Bin", "select", options=bins)]
    if any(p.track_batch for p in track):
        cols.append(F("batch_no", "Batch"))
    if any(p.track_expiry for p in track):
        cols.append(F("expires_on", "Expires", "date"))
    if any(p.track_serial for p in track):
        cols.append(F("serials", "Serial numbers", "tags"))
    cols.append(F("remarks", "Remarks"))
    rows = [dict(id=i.po_item_id, name=P[i.product_id].name, ordered=i.ordered, received=i.received, accepted=i.accepted, rejected=i.rejected, damaged=i.damaged, location_id=i.location_id, batch_no=i.batch_no, expires_on=i.expires_on, serials=i.serials, remarks=i.remarks) for i in x.items]
    return document(ctx, x, f"Goods from {nm(ctx, m.Supplier, x.supplier_id)}", ["draft", "inspected", "approved", "posted"], [fact("Purchase order", po.no, link=f"/app/doc/po/{po.id}"), fact("Warehouse", nm(ctx, m.Warehouse, x.warehouse_id)), fact("Received", x.received_on, "date"), fact("Delivery note", x.challan_no), fact("Vehicle", x.vehicle_no), fact("Received by", by.get(x.created_by)), fact("Inspected by", by.get(x.inspected_by)),
        fact("Approved by", by.get(x.approved_by)), fact("Posted by", by.get(x.posted_by)), fact("Notes", x.notes, "long")], SKU + [col("ordered", "Ordered", "qty"), col("received", "Received", "qty"), col("accepted", "Accepted", "qty"), col("rejected", "Rejected", "qty"), col("damaged", "Damaged", "qty"), col("batch_no", "Batch"), col("expires_on", "Expires", "date"), col("remarks", "Remarks")],
        [pl(P, i, ordered=i.ordered, received=i.received, accepted=i.accepted, rejected=i.rejected, damaged=i.damaged, batch_no=i.batch_no, expires_on=i.expires_on, remarks=i.remarks) for i in x.items], [
        act(ctx, "inspect", "Record inspection", f"/grns/{x.id}/inspect", s in ("draft", "inspected"), "grn.approve", "primary" if s == "draft" else "default", [F("items", "Quantity and quality", "lines", key="po_item_id", columns=cols, rows=rows)], icon="clipboard-check"),
        act(ctx, "approve", "Approve receipt", f"/grns/{x.id}/approve", s == "inspected" and (x.created_by != ctx.uid or ctx.boss), "grn.approve", "primary", icon="check"),
        act(ctx, "post", "Post to stock", f"/grns/{x.id}/post", s == "approved", "grn.post", "primary", confirm="Accepted units become available stock. This cannot be undone.", icon="package-check"),
        act(ctx, "return", "Return to supplier", f"/grns/{x.id}/return", s == "posted", "preturn.edit", fields=[F("kind", "Why", "select", required=True, options=[dict(value=v, label=l) for v, l in (("damaged", "Damaged"), ("wrong_item", "Wrong item"), ("quality", "Quality"), ("short_supply", "Short supply"), ("excess", "Too many"))]), F("lines", "What goes back", "lines", key="grn_item_id", columns=[col("name", "Product"), col("accepted", "Accepted", "qty"), col("damaged", "Damaged", "qty"), F("good_qty", "From good stock", "number"), F("damaged_qty", "From damaged", "number")],
            rows=[dict(id=i.id, name=P[i.product_id].name, accepted=i.accepted, damaged=i.damaged, good_qty=0, damaged_qty=i.damaged) for i in x.items]), *REASON]),
        act(ctx, "cancel", "Cancel receipt", f"/grns/{x.id}/cancel", s in ("draft", "inspected", "approved"), "grn.edit", "danger", REASON)], [link_to(po, "Purchase order"), *[link_to(r, "Return") for r in find(ctx, m.PurchaseReturn, m.PurchaseReturn.grn_id == x.id)]], pdf=True,
        flags=[dict(tone="info", text="Stock has not changed yet. It changes when this receipt is posted.") if s in ("draft", "inspected", "approved") else None, dict(tone="info", text="A second person has to approve this receipt.") if s == "inspected" and x.created_by == ctx.uid and not ctx.boss else None])


@builds("pick")
def pick(ctx, x):
    P, s, o = prods(ctx, x.items), x.status, ctx.db.get(m.SalesOrder, x.order_id)
    ctx.check_wh(x.warehouse_id)
    X, Y, Z = m.StockLot, m.StockBatch, m.WarehouseLocation
    where = {}
    for pid, code, bat, n in ctx.db.execute(select(X.product_id, Z.code, Y.batch_no, X.qty).outerjoin(Z, Z.id == X.location_id).outerjoin(Y, Y.id == X.batch_id).where(X.warehouse_id == x.warehouse_id, X.product_id.in_(list(P)), X.qty > 0).order_by(Y.expires_on.nulls_last(), X.id)):
        where.setdefault(pid, []).append(f"{code or 'No bin'}{' / ' + bat if bat else ''} ({n.normalize():f})")
    cols = [col("name", "Product"), col("bins", "Where"), col("qty", "To pick", "qty"), F("picked", "Picked", "number")] + ([F("serials", "Serial numbers", "tags")] if any(p.track_serial for p in P.values()) else [])
    return document(ctx, x, f"Pick for {o.no}", ["open", "picked", "packed", "done"], [fact("Customer", nm(ctx, m.Customer, o.customer_id)), fact("Warehouse", nm(ctx, m.Warehouse, x.warehouse_id)), fact("Assigned to", nm(ctx, m.User, x.assigned_to)), fact("Deliver by", o.deliver_by, "date"), fact("Picked at", x.picked_at, "datetime")],
        SKU + [col("bins", "Where"), col("qty", "To pick", "qty"), col("picked", "Picked", "qty")], [pl(P, i, bins=", ".join(where.get(i.product_id, [])[:3]) or "-", qty=i.qty, picked=i.picked) for i in x.items], [
        act(ctx, "confirm", "Confirm picked", f"/picks/{x.id}/confirm", s == "open", "pick.do", "primary", [F("lines", "Quantities picked", "lines", columns=cols, rows=[dict(id=i.id, name=P[i.product_id].name, bins=", ".join(where.get(i.product_id, [])[:2]) or "-", qty=i.qty, picked=i.qty, serials=i.serials, scan=P[i.product_id].barcode or P[i.product_id].sku) for i in x.items], scan=True)], icon="scan-barcode"),
        act(ctx, "pack", "Pack", f"/picks/{x.id}/pack", s == "picked", "pick.do", "primary", [F("packages", "Number of packages", "number", required=True, value=1), F("weight_kg", "Weight in kg", "number"), F("notes", "Notes")], icon="package"),
        act(ctx, "cancel", "Cancel pick", f"/picks/{x.id}/cancel", s in ("open", "picked"), "pick.do", "danger", REASON)], [link_to(o, "Sales order"), *[link_to(k, "Packing slip") for k in find(ctx, m.PackingRecord, m.PackingRecord.task_id == x.id)]], pdf=True)


@builds("pack")
def pack(ctx, x):
    t, o = ctx.db.get(m.PickingTask, x.task_id), ctx.db.get(m.SalesOrder, x.order_id)
    P, k = prods(ctx, t.items), ctx.db.get(m.Customer, o.customer_id)
    inv, why = gate(ctx, x)
    done = x.status == "dispatched"
    return document(ctx, x, f"Packed for {o.no}", ["packed", "dispatched"], [fact("Customer", k.name), fact("Send to", o.delivery_address or next((a.line for a in k.addresses), None), "long"), fact("Warehouse", nm(ctx, m.Warehouse, x.warehouse_id)), fact("Packages", x.packages), fact("Weight, kg", x.weight_kg, "qty"), fact("Invoice", inv.no if inv else None), fact("E-way bill", inv.eway_no if inv else None), fact("Notes", x.notes, "long")],
        SKU + [col("qty", "Packed", "qty")], [pl(P, i, qty=i.picked) for i in t.items if i.picked], [
        act(ctx, "invoice", "Post tax invoice", f"/packs/{x.id}/invoice", not inv and not done, "invoice.post", "primary", [F("eway_no", "E-way bill number, if you have it", hint="12 digits from the GST e-way portal")], icon="receipt-text"),
        act(ctx, "eway", "Add e-way bill number", f"/invoices/{inv.id if inv else 0}/eway", bool(inv) and not inv.eway_no and not done, "invoice.post", "primary" if why else "default", [F("eway_no", "12-digit number from the GST e-way portal", required=True)]),
        act(ctx, "hold", "Hold", f"/packs/{x.id}/hold", x.status == "packed", "dispatch.do", "default", [F("reason", "Why must it wait?", required=True)], icon="lock"),
        act(ctx, "release", "Release", f"/packs/{x.id}/release", x.status == "held", "dispatch.do", "primary", icon="check"),
        act(ctx, "dispatch", "Dispatch", f"/packs/{x.id}/dispatch", x.status == "packed" and not why, "dispatch.do", "primary", [F("transporter", "Transporter", required=True), F("vehicle_no", "Vehicle number"), F("driver", "Driver"), F("tracking_no", "Tracking number")], icon="truck")],
        [link_to(o, "Sales order"), link_to(t, "Pick"), link_to(inv, "Tax invoice") if inv else None, *[link_to(d, "Dispatch") for d in find(ctx, m.DispatchRecord, m.DispatchRecord.pack_id == x.id)]], pdf=True, flags=[dict(tone="warn", text=f"Gate closed: {w}") for w in ([*why, "It is on hold."] if x.status == "held" else why)] if not done else [])


@builds("dispatch")
def dispatch(ctx, x):
    P, o = prods(ctx, x.items), ctx.db.get(m.SalesOrder, x.order_id)
    if ctx.role.scope != "all":
        ctx.check_owner(o.owner_id)
    return document(ctx, x, f"Delivery for {nm(ctx, m.Customer, o.customer_id)}", ["dispatched", "delivered"], [fact("Order", o.no, link=f"/app/doc/order/{o.id}"), fact("From", nm(ctx, m.Warehouse, x.warehouse_id)), fact("Deliver to", o.delivery_address, "long"), fact("Transporter", x.transporter), fact("Vehicle", x.vehicle_no), fact("Driver", x.driver), fact("Tracking", x.tracking_no), fact("Sent", x.dispatched_at, "datetime"), fact("Delivered", x.delivered_at, "datetime"), fact("Received by", x.received_by)],
        SKU + [col("qty", "Quantity", "qty")], [pl(P, i, qty=i.qty) for i in x.items], [act(ctx, "deliver", "Record delivery", f"/dispatches/{x.id}/deliver", x.status == "dispatched", "dispatch.do", "primary", [F("received_by", "Received by", required=True, hint="Attach the signed copy under Files.")], icon="check")],
        [link_to(o, "Sales order"), link_to(ctx.db.get(m.SalesInvoice, x.invoice_id), "Tax invoice") if x.invoice_id else None], pdf=True)


@builds("transfer")
def transfer(ctx, x):
    P, s = prods(ctx, x.items), x.status
    def left(i): return i.qty - i.received - i.damaged - i.short
    wh = ctx.warehouses()
    return document(ctx, x, f"{nm(ctx, m.Warehouse, x.from_warehouse_id)} to {nm(ctx, m.Warehouse, x.to_warehouse_id)}", ["draft", "pending_approval", "approved", "in_transit", "completed"], [fact("Reason", x.reason, "long"), fact("Asked by", nm(ctx, m.User, x.created_by)), fact("Sent", x.dispatched_at, "datetime"), fact("Received", x.received_at, "datetime")],
        SKU + [col("qty", "Quantity", "qty"), col("received", "Received", "qty"), col("damaged", "Damaged", "qty"), col("short", "Missing", "qty"), col("left", "In transit", "qty")], [pl(P, i, qty=i.qty, received=i.received, damaged=i.damaged, short=i.short, left=left(i) if s in ("in_transit", "partially_received") else ZERO) for i in x.items], [
        act(ctx, "send", "Send goods", f"/transfers/{x.id}/send", s == "approved" and (wh is None or x.from_warehouse_id in wh), "transfer.edit", "primary", confirm="Stock leaves the first warehouse and shows as in transit.", icon="truck"),
        act(ctx, "receive", "Receive goods", f"/transfers/{x.id}/receive", s in ("in_transit", "partially_received") and (wh is None or x.to_warehouse_id in wh), "transfer.edit", "primary", [F("lines", "What arrived", "lines", columns=[col("name", "Product"), col("left", "On the way", "qty"), F("received", "Good", "number"), F("damaged", "Damaged", "number"), F("short", "Missing", "number")], rows=[dict(id=i.id, name=P[i.product_id].name, left=left(i), received=left(i), damaged=0, short=0) for i in x.items if left(i) > 0])], icon="package-check")], pdf=True)


@builds("adjustment")
def adjustment(ctx, x):
    P = prods(ctx, x.items)
    cost = ctx.can("stock.cost")
    back = ctx.db.scalar(select(m.StockAdjustment).where(m.StockAdjustment.reverses_id == x.id, m.StockAdjustment.status != "rejected"))
    return document(ctx, x, f"{x.kind.capitalize()} at {nm(ctx, m.Warehouse, x.warehouse_id)}", ["draft", "pending_approval", "posted"], [fact("Reason", x.reason, "long"), fact("Asked by", nm(ctx, m.User, x.created_by)), fact("Posted", x.posted_at, "datetime")], SKU + [col("qty", "Change", "qty"), col("batch_no", "Batch")] + ([col("unit_cost", "Unit cost", "money"), col("value", "Value", "money")] if cost else []),
        [pl(P, i, qty=i.qty, batch_no=i.batch_no, **(dict(unit_cost=i.unit_cost, value=i.qty * i.unit_cost) if cost else {})) for i in x.items],
        [act(ctx, "reverse", "Reverse", f"/adjustments/{x.id}/reverse", x.status == "posted" and not x.reverses_id and not back, "adjust.edit", "danger", [F("reason", "Reason", "textarea", required=True)], confirm="The opposite movement is asked for. It needs an approval too.", icon="undo-2")],
        [*([link_to(ctx.db.get(m.StockAudit, x.audit_id), "Stock count")] if x.audit_id else []), *([link_to(ctx.db.get(m.StockAdjustment, x.reverses_id), "Takes back")] if x.reverses_id else []), *([link_to(back, "Reversal")] if back else [])], flags=[dict(tone="info", text="Stock changes only after approval.") if x.status == "pending_approval" else None])


@builds("count")
def count(ctx, x):
    P, s = prods(ctx, x.items), x.status
    ctx.check_wh(x.warehouse_id)
    show = s != "counting"  # counters do not see the system figure while counting
    cols = SKU + ([col("system_qty", "System", "qty")] if show else []) + [col("counted", "Counted", "qty")] + ([col("diff", "Difference", "qty"), col("pct", "Variance", "pct"), col("reason", "Reason")] if show else []) + ([col("first_count", "First count", "qty")] if x.round_no > 1 else [])
    todo = [i for i in x.items if x.round_no == 1 or i.first_count is not None]
    rows = [dict(id=i.id, name=P[i.product_id].name, sku=P[i.product_id].sku, counted=i.counted, scan=P[i.product_id].barcode or P[i.product_id].sku) for i in todo]
    grid = F("lines", "Counted quantities", "lines", columns=[col("sku", "SKU"), col("name", "Product"), F("counted", "Counted", "number")], rows=rows, scan=True, key="id")
    return document(ctx, x, f"Count at {nm(ctx, m.Warehouse, x.warehouse_id)}", ["counting", "review", "approval", "closed"], [fact("Covers", x.scope), fact("Counted by", nm(ctx, m.User, x.assigned_to)), fact("Round", x.round_no), fact("Lines", len(x.items)), fact("Counted so far", sum(1 for i in x.items if i.counted is not None))], cols,
        [pl(P, i, counted=i.counted, first_count=i.first_count, **(dict(system_qty=i.system_qty, diff=None if i.counted is None else i.counted - i.system_qty, pct=None if i.counted is None or not i.system_qty else round((i.counted - i.system_qty) / i.system_qty * 100, 2), reason=i.reason) if show else {})) for i in x.items], [
        act(ctx, "save", "Enter counts", f"/counts/{x.id}/save", s == "counting", "count.edit", "primary", [grid, F("finish", "This count is finished", "bool")], icon="list-checks"),
        act(ctx, "adjust", "Correct the stock", f"/counts/{x.id}/adjust", s == "review" and (x.assigned_to != ctx.uid or ctx.boss), "adjust.edit", "primary", [F("lines", "Why does each one differ?", "lines", columns=[col("sku", "SKU"), col("name", "Product"), col("system", "System", "qty"), col("found", "Counted", "qty"), F("reason", "Reason", "text")], rows=[dict(id=i.id, name=P[i.product_id].name, sku=P[i.product_id].sku, system=i.system_qty, found=i.counted) for i in x.items if i.counted is not None and i.counted != i.system_qty], key="id"), F("reason", "The same reason for the others", hint="An adjustment is created and waits for approval.")], icon="check"),
        act(ctx, "recount", "Count again", f"/counts/{x.id}/recount", s == "review", "adjust.edit", icon="refresh-cw")], [link_to(a, "Adjustment") for a in find(ctx, m.StockAdjustment, m.StockAdjustment.audit_id == x.id)], pdf=show)


@builds("requisition")
def requisition(ctx, x):
    P, s, db = prods(ctx, x.items), x.status, ctx.db
    sup = [dict(value=v.id, label=v.name + (" (preferred)" if v.preferred else "")) for v in find(ctx, m.Supplier, m.Supplier.active, m.Supplier.approved)]
    ids = list(P)
    free, inc = stock.available(db, ctx.cid, ids, x.warehouse_id), stock.incoming(db, ctx.cid, ids, x.warehouse_id)
    o = db.get(m.SalesOrder, x.sales_order_id) if x.sales_order_id else None
    return document(ctx, x, x.justification or "Purchase requisition", ["draft", "pending_approval", "approved", "in_rfq", "ordered", "closed"], [fact("From", x.source, "status"), fact("Asked by", nm(ctx, m.User, x.requested_by)), fact("Department", nm(ctx, m.Department, x.department_id)), fact("Buyer", nm(ctx, m.User, x.assigned_to)), fact("Warehouse", nm(ctx, m.Warehouse, x.warehouse_id)), fact("Needed by", x.required_on, "date"), fact("Priority", x.priority, "status"), fact("Preferred supplier", nm(ctx, m.Supplier, x.preferred_supplier_id)), fact("Refused because", x.reject_reason)],
        SKU + [col("qty", "Needed", "qty"), col("ordered", "Ordered", "qty"), col("free", "Free stock", "qty"), col("incoming", "On order", "qty"), col("est_rate", "Est. rate", "money"), col("amount", "Estimate", "money")], [pl(P, i, qty=i.qty, ordered=i.ordered, free=free[i.product_id], incoming=inc[i.product_id], est_rate=i.est_rate, amount=i.qty * i.est_rate) for i in x.items], [
        act(ctx, "submit", "Submit for approval", f"/requisitions/{x.id}/submit", s == "draft", "pr.edit", "primary", icon="send"),
        act(ctx, "rfq", "Ask suppliers to quote", "/rfqs", s == "approved", "rfq.edit", "primary", [F("supplier_ids", "Suppliers", "multi", options=sup, required=True, value=[x.preferred_supplier_id] if x.preferred_supplier_id else []), F("respond_by", "Answer by", "date", required=True), F("specs", "Specifications", "textarea")], icon="file-question", body={"requisition_id": x.id}),
        act(ctx, "order", "Order directly", f"/requisitions/{x.id}/order", s == "approved", "po.edit", fields=[F("supplier_id", "Supplier", "select", options=sup, required=True, value=x.preferred_supplier_id, hint="Uses the rates agreed with this supplier."), F("expected_on", "Expected on", "date")], icon="shopping-cart"),
        act(ctx, "reopen", "Correct and resend", f"/requisitions/{x.id}/reopen", s == "rejected", "pr.edit"),
        act(ctx, "cancel", "Cancel", f"/requisitions/{x.id}/cancel", s in ("draft", "pending_approval", "approved"), "pr.edit", "danger", REASON)],
        [link_to(o, "Sales order") if o else None, *[link_to(r, "RFQ") for r in find(ctx, m.RFQ, m.RFQ.requisition_id == x.id)], *[link_to(r, "Purchase order") for r in find(ctx, m.PurchaseOrder, m.PurchaseOrder.requisition_id == x.id)]], [dict(label="Estimate", value=x.amount)], pdf=True)


def messages(ctx, kind, id, supplier_id=None):
    M = m.SupplierMessage
    rows = ctx.db.execute(select(M.id, M.body, M.from_supplier, M.created_at, M.supplier_id, m.Supplier.name.label("supplier"), m.User.name.label("by")).join(m.Supplier, m.Supplier.id == M.supplier_id).outerjoin(m.User, m.User.id == M.created_by)
                           .where(M.company_id == ctx.cid, M.doc_type == kind, M.doc_id == id, *([M.supplier_id == supplier_id] if supplier_id else [])).order_by(M.id)).all()
    return [dict(r._mapping) for r in rows]


@builds("rfq")
def rfq(ctx, x):
    if ctx.role.scope != "all":
        ctx.check_owner(x.buyer_id, x.created_by)
    P, s, db = prods(ctx, x.items), x.status, ctx.db
    Q = m.SupplierQuotation
    qs = {q.supplier_id: q for q in find(ctx, Q, Q.rfq_id == x.id)}
    sup = {v.id: v for v in find(ctx, m.Supplier, m.Supplier.id.in_([i.supplier_id for i in x.suppliers]))}
    rows = [dict(supplier=sup[i.supplier_id].name, status=i.status, total=qs[i.supplier_id].total if i.supplier_id in qs else None, days=qs[i.supplier_id].delivery_days if i.supplier_id in qs else None, valid=qs[i.supplier_id].valid_until if i.supplier_id in qs else None) for i in x.suppliers]
    d = document(ctx, x, "Request for quotation", ["draft", "sent", "pending_approval", "approved", "ordered"], [fact("Buyer", nm(ctx, m.User, x.buyer_id)), fact("Deliver to", nm(ctx, m.Warehouse, x.warehouse_id)), fact("Answer by", x.respond_by, "date"), fact("Goods needed", x.required_on, "date"), fact("Revision", x.revision), fact("Specifications", x.specs, "long"), fact("Chosen because", x.selection_reason, "long")],
        SKU + [col("qty", "Quantity", "qty")], [pl(P, i, qty=i.qty) for i in x.items], [
        act(ctx, "send", "Send to suppliers", f"/rfqs/{x.id}/send", s == "draft", "rfq.edit", "primary", icon="send"),
        act(ctx, "compare", "Compare quotations", f"goto:/app/purchase/compare/{x.id}", bool(qs), None, "primary" if s in ("sent", "pending_approval") else "default", icon="scale"),
        act(ctx, "order", "Create purchase order", f"/rfqs/{x.id}/order", s == "approved", "po.edit", "primary", icon="shopping-cart"),
        act(ctx, "revise", "Extend or revise", f"/rfqs/{x.id}/revise", s == "sent", "rfq.edit", fields=[F("respond_by", "New deadline", "date", required=True, value=x.respond_by), F("specs", "Specifications", "textarea", value=x.specs), F("note", "What changed", "textarea", required=True)]),
        act(ctx, "enter", "Enter a quotation", f"goto:/app/purchase/rfqs/{x.id}/enter", s == "sent", "rfq.edit"),
        act(ctx, "cancel", "Cancel RFQ", f"/rfqs/{x.id}/cancel", s in ("draft", "sent", "approved"), "rfq.edit", "danger", REASON)],
        [link_to(db.get(m.PurchaseRequisition, x.requisition_id), "Requisition") if x.requisition_id else None, *[link_to(o, "Purchase order") for o in find(ctx, m.PurchaseOrder, m.PurchaseOrder.rfq_id == x.id)]],
        panels=[dict(title="Suppliers", columns=[col("supplier", "Supplier"), col("status", "Answer", "status"), col("total", "Landed total", "money"), col("days", "Delivery days", "qty"), col("valid", "Valid until", "date")], rows=rows)], pdf=True)
    return {**d, "chat": {"post": "/messages", "suppliers": [dict(id=v.id, name=v.name) for v in sup.values()] if s != "draft" else [], "messages": messages(ctx, "rfq", x.id)}}


PO_COLS = SKU + [col("qty", "Ordered", "qty"), col("received", "Accepted", "qty"), col("pending", "To come", "qty"), col("unit_price", "Rate", "money"), col("discount_pct", "Discount", "pct"), col("tax_rate", "GST", "pct"), col("amount", "Amount", "money")]


def po_lines(P, x):
    return [pl(P, i, qty=i.qty, received=i.received, pending=max(i.qty - i.received, ZERO), unit_price=i.unit_price, discount_pct=i.discount_pct, tax_rate=i.tax_rate, amount=i.amount) for i in x.items]


def shipments(ctx, x):
    V = m.PurchaseDelivery
    rows = [dict(id=v.id, no=v.no, shipped_on=v.shipped_on, expected_on=v.expected_on, transporter=v.transporter, tracking_no=v.tracking_no, status=v.status) for v in find(ctx, V, V.po_id == x.id)]
    return dict(title="Shipments", columns=[col("no", "Shipment"), col("shipped_on", "Shipped", "date"), col("expected_on", "Expected", "date"), col("transporter", "Transporter"), col("tracking_no", "Tracking"), col("status", "Status", "status")], rows=rows) if rows else None


@builds("po")
def po(ctx, x):
    if ctx.role.scope != "all":
        ctx.check_owner(x.buyer_id, x.created_by)
    P, s, db = prods(ctx, x.items), x.status, ctx.db
    live = s in ("sent", "clarification", "confirmed", "partially_received")
    less = [i for i in x.items if i.confirmed_qty is not None and i.confirmed_qty < i.qty]
    due = x.promised_on or x.expected_on
    V = m.PurchaseOrderRevision
    from .purchase_desk import rate_jumps
    odd = rate_jumps(ctx, x) if s in ("draft", "pending_approval") else []
    revs = [dict(revision=r.revision, reason=r.reason, total=r.snapshot.get("total"), created_at=r.created_at) for r in find(ctx, V, V.po_id == x.id)]
    d = document(ctx, x, f"Order to {nm(ctx, m.Supplier, x.supplier_id)}", ["draft", "pending_approval", "sent", "confirmed", "partially_received", "fully_received", "closed"], [fact("Supplier", nm(ctx, m.Supplier, x.supplier_id), link=f"/app/purchase/suppliers/{x.supplier_id}"), fact("Buyer", nm(ctx, m.User, x.buyer_id)), fact("Deliver to", nm(ctx, m.Warehouse, x.warehouse_id)), fact("Date", x.order_on, "date"), fact("Asked for", x.expected_on, "date"),
        fact("Supplier promised", x.promised_on, "date"), fact("Revision", x.revision), fact("Credit days", x.payment_days), fact("Terms", x.terms, "long"), fact("Supplier's note", x.supplier_note, "long"), fact("Why the rate differs", x.rate_reason, "long"), fact("Cancelled because", x.cancel_reason)], PO_COLS, po_lines(P, x), [
        act(ctx, "submit", "Submit for approval", f"/purchase-orders/{x.id}/submit", s == "draft", "po.edit", "primary", [F("reason", "Why the rate differs", "textarea", required=True, value=x.rate_reason)] if odd else (), icon="send"),
        act(ctx, "edit", "Edit", f"goto:/app/purchase/orders/{x.id}/edit", s == "draft" and not x.rfq_id, "po.edit"),
        act(ctx, "receive", "Receive goods", f"goto:/app/inventory/receipts/new?po={x.id}", live, "grn.edit", "primary", icon="package-check"),
        act(ctx, "invoice", "Enter supplier invoice", f"goto:/app/purchase/invoices/new?po={x.id}", s in ("partially_received", "fully_received", "closed"), "pinvoice.match", icon="receipt-text"),
        act(ctx, "amend", "Amend", f"/purchase-orders/{x.id}/amend", live or s == "declined", "po.edit", fields=[F("lines", "New quantity and rate", "lines", columns=[col("name", "Product"), col("received", "Received", "qty"), F("qty", "Quantity", "number"), F("unit_price", "Rate", "number")], rows=[dict(id=i.id, name=P[i.product_id].name, received=i.received, qty=i.qty if i.confirmed_qty is None else max(i.confirmed_qty, i.received), unit_price=i.unit_price) for i in x.items]), F("expected_on", "Expected on", "date", value=x.expected_on), *REASON]),
        act(ctx, "close", "Close order", f"/purchase-orders/{x.id}/close", s in ("partially_received", "fully_received"), "po.edit", fields=REASON),
        act(ctx, "cancel", "Cancel order", f"/purchase-orders/{x.id}/cancel", s in ("draft", "pending_approval", "sent", "clarification", "declined", "confirmed"), "po.edit", "danger", REASON)],
        [link_to(db.get(m.PurchaseRequisition, x.requisition_id), "Requisition") if x.requisition_id else None, link_to(db.get(m.RFQ, x.rfq_id), "RFQ") if x.rfq_id else None, *[link_to(g, "Goods receipt") for g in find(ctx, m.GoodsReceipt, m.GoodsReceipt.po_id == x.id)], *[link_to(v, "Supplier invoice") for v in find(ctx, m.SupplierInvoice, m.SupplierInvoice.po_id == x.id)], *[link_to(v, "Return") for v in find(ctx, m.PurchaseReturn, m.PurchaseReturn.po_id == x.id)]],
        [dict(label="Goods", value=x.subtotal), dict(label="GST", value=x.tax), *([dict(label="Freight", value=x.freight)] if x.freight else []), *([dict(label="Other charges", value=x.other_charges)] if x.other_charges else []), dict(label="Total", value=x.total)],
        [shipments(ctx, x), dict(title="Earlier versions", columns=[col("revision", "Revision", "qty"), col("total", "Total", "money"), col("reason", "Why it changed"), col("created_at", "Changed", "datetime")], rows=revs) if revs else None], True,
        [dict(tone="bad", text=f"{(date.today() - due).days} days late.") if live and due and due < date.today() else None, dict(tone="warn", text="The supplier has a question. See messages.") if s == "clarification" else dict(tone="bad", text="The supplier refused this order. See messages. Amend it or cancel it.") if s == "declined" else None,
         dict(tone="warn", text="The supplier can send less: " + ", ".join(f"{P[i.product_id].name} {i.confirmed_qty.normalize():f} of {i.qty.normalize():f}" for i in less) + ". Amend the order to agree.") if less and live else None])
    if odd:
        d["flags"].append(dict(tone="warn", text=f"Rate differs, so a manager has to approve. {'; '.join(odd)}."))
    return {**d, "chat": {"post": "/messages", "suppliers": [dict(id=x.supplier_id, name=nm(ctx, m.Supplier, x.supplier_id))] if x.sent_at else [], "messages": messages(ctx, "po", x.id)}}


def invoice_panels(ctx, x, P, public=False):
    M, Y = m.InvoiceMatch, m.SupplierPayment
    checks = [dict(check=c.check, product=P[c.product_id].name if c.product_id in P else "Whole invoice", expected=c.expected, actual=c.actual, result="ok" if c.ok else "different") for c in find(ctx, M, M.invoice_id == x.id)]
    pays = [dict(no=y.no, paid_on=y.paid_on, method=y.method, reference=y.reference, amount=y.amount) for y in find(ctx, Y, Y.invoice_id == x.id)]
    return [None if public else dict(title="Order, receipt and invoice compared", columns=[col("product", "Product"), col("check", "Check", "status"), col("expected", "Order and receipt", "money"), col("actual", "Invoice", "money"), col("result", "Result", "status")], rows=checks),
            dict(title="Payments", columns=[col("no", "Payment"), col("paid_on", "Date", "date"), col("method", "Method", "status"), col("reference", "Reference"), col("amount", "Amount", "money")], rows=pays) if pays else None]


INV_COLS = SKU + [col("qty", "Quantity", "qty"), col("unit_price", "Rate", "money"), col("tax_amount", "GST", "money"), col("amount", "Amount", "money")]


def inv_lines(P, x):
    return [pl(P, i, qty=i.qty, unit_price=i.unit_price, tax_amount=i.tax_amount, amount=i.amount) for i in x.items]


def inv_totals(x):
    return [dict(label="Goods", value=x.subtotal), dict(label="GST", value=x.tax), *([dict(label="Charges", value=x.charges)] if x.charges else []), dict(label="Total", value=x.total)]


INV_STEPS = ["submitted", "matched", "verified", "posted", "paid"]


@builds("supplier_invoice")
def supplier_invoice(ctx, x):
    P, s, o = prods(ctx, x.items), x.status, ctx.db.get(m.PurchaseOrder, x.po_id)
    left = x.total - x.paid - x.debited
    return document(ctx, x, f"Invoice {x.invoice_no} from {nm(ctx, m.Supplier, x.supplier_id)}", INV_STEPS, [fact("Purchase order", o.no, link=f"/app/doc/po/{o.id}"), fact("Invoice date", x.invoice_on, "date"), fact("Due", x.due_on, "date"), fact("Paid", x.paid, "money"), fact("Debit notes", x.debited, "money"), fact("Still owed", left, "money"), fact("Decided by", nm(ctx, m.User, x.decided_by)), fact("Note", x.resolve_reason, "long")], INV_COLS, inv_lines(P, x), [
        act(ctx, "verify", "Verify and send to Accounts", f"/supplier-invoices/{x.id}/verify", s == "matched", "pinvoice.match", "primary", icon="check"),
        act(ctx, "override", "Accept the difference", f"/supplier-invoices/{x.id}/verify", s == "mismatch", "supplier.edit", "primary", [F("reason", "Why the difference is acceptable", "textarea", required=True)]),
        act(ctx, "rematch", "Check again", f"/supplier-invoices/{x.id}/match", s in ("mismatch", "submitted"), "pinvoice.match", icon="refresh-cw"),
        act(ctx, "post", "Post to payables", f"/supplier-invoices/{x.id}/post", s == "verified", "payment.post", "primary", icon="check"),
        act(ctx, "pay", "Record payment", f"/supplier-invoices/{x.id}/pay", s in ("posted", "part_paid") and (x.decided_by != ctx.uid or ctx.boss), "payment.post", "primary", [F("amount", "Amount paid", "number", required=True, value=left), F("paid_on", "Paid on", "date", required=True, value=date.today()), F("method", "Method", "select", value="bank", options=[dict(value=v, label=v.capitalize()) for v in ("bank", "upi", "cheque", "cash")]), F("reference", "Bank reference", required=True, hint="This records a payment you have already made. It does not move money.")], icon="banknote"),
        act(ctx, "refuse", "Return to supplier", f"/supplier-invoices/{x.id}/refuse", s in ("submitted", "matched", "mismatch"), "pinvoice.match", "danger", REASON)], [link_to(o, "Purchase order"), *[link_to(g, "Goods receipt") for g in find(ctx, m.GoodsReceipt, m.GoodsReceipt.po_id == o.id, m.GoodsReceipt.status == "posted")]], inv_totals(x), invoice_panels(ctx, x, P),
        flags=[dict(tone="warn", text="The invoice differs from the order or the goods received.") if s == "mismatch" else None])


@builds("purchase_return")
def purchase_return(ctx, x):
    P = prods(ctx, x.items)
    return document(ctx, x, f"Return to {nm(ctx, m.Supplier, x.supplier_id)}", ["draft", "pending_approval", "approved", "sent", "acknowledged"], [fact("Type", x.kind, "status"), fact("Reason", x.reason, "long"), fact("From", nm(ctx, m.Warehouse, x.warehouse_id)), fact("Debit note", x.debit_note_no), fact("Sent", x.dispatched_at, "datetime"), fact("Supplier acknowledged", x.acknowledged_at, "datetime")],
        SKU + [col("bucket", "Stock", "status"), col("qty", "Quantity", "qty"), col("amount", "Value", "money"), col("tax_amount", "GST", "money")], [pl(P, i, bucket=i.bucket, qty=i.qty, amount=i.amount, tax_amount=i.tax_amount) for i in x.items],
        [act(ctx, "send", "Send goods back", f"/purchase-returns/{x.id}/send", x.status == "approved", ["dispatch.do", "grn.post"], "primary", confirm="Stock goes down and a debit note is created.", icon="truck")], [link_to(ctx.db.get(m.GoodsReceipt, x.grn_id), "Goods receipt"), link_to(ctx.db.get(m.PurchaseOrder, x.po_id), "Purchase order")], [dict(label="Debit note", value=x.amount)], pdf=True)


def build(ctx, kind, id):
    if kind in engine.REG:
        s = engine.reg(ctx, kind)
        return engine.detail(ctx, ctx.get(s.cls, id))
    if kind not in BUILD:
        fail("Not found", 404)
    ctx.require(*VIEW[kind])
    x = ctx.get(DOCS[kind], id)
    d = BUILD[kind](ctx, x)
    if kind in ("quotation", "order", "po", "requisition") and x.status == "draft":
        # what the builder screen needs to reopen a draft
        d["edit"] = {**{c.key: getattr(x, c.key) for c in x.__table__.columns if c.key not in ("company_id", "created_by", "updated_by", "confirm_key")},
                     "items": [{k: getattr(i, k) for k in ("product_id", "qty", "unit_price", "discount_pct", "tax_rate") if hasattr(i, k)} for i in x.items]}
    return d


@api.get("/docs/{kind}/{id}")
def view(kind: str, id: int, ctx: Ctx = need()):
    return build(ctx, kind, id)


# ---------------------------------------------------------------- supplier's own view of the same records
def portal_doc(ctx, kind, id):
    sid = me(ctx)
    if kind == "po":
        x = my_po(ctx, id)
        P, s = prods(ctx, x.items), x.status
        can_inv = any(i.received > i.invoiced for i in x.items)
        d = document(ctx, x, f"Order from {ctx.company.name}", ["sent", "confirmed", "partially_received", "fully_received", "closed"], [fact("Date", x.order_on, "date"), fact("Asked for", x.expected_on, "date"), fact("You promised", x.promised_on, "date"), fact("Deliver to", ctx.db.scalar(select(m.Warehouse.address).where(m.Warehouse.id == x.warehouse_id)) or nm(ctx, m.Warehouse, x.warehouse_id), "long"), fact("Credit days", x.payment_days), fact("Revision", x.revision), fact("Terms", x.terms, "long"), fact("Cancelled because", x.cancel_reason)], PO_COLS, po_lines(P, x), [
            act(ctx, "confirm", "Confirm order", f"/portal/orders/{id}/confirm", s in ("sent", "clarification", "declined"), "portal.orders", "primary", [F("promised_on", "You will deliver on", "date", required=True, value=x.expected_on), F("lines", "How much you can deliver", "lines", key="po_item_id", columns=[col("name", "Product"), col("asked", "Ordered", "qty"), F("qty", "You confirm", "number")], rows=[dict(id=i.id, name=P[i.product_id].name, asked=i.qty, qty=i.qty) for i in x.items]), F("note", "Note to the buyer", "textarea")], icon="check"),
            act(ctx, "change", "Ask for a change", f"/portal/orders/{id}/change", s in ("sent", "clarification", "confirmed"), "portal.orders", fields=[F("what", "What should change", "textarea", required=True), F("deliver_on", "Another delivery date", "date")], icon="pencil"),
            act(ctx, "refuse", "Refuse order", f"/portal/orders/{id}/decline", s in ("sent", "clarification"), "portal.orders", "danger", [F("reason", "Why you cannot take it", "textarea", required=True)], icon="x"),
            act(ctx, "ship", "Send shipment details", f"/portal/orders/{id}/ship", s in ("confirmed", "partially_received"), "portal.orders", "primary", [F("shipped_on", "Shipped on", "date", required=True, value=date.today()), F("expected_on", "Arrives on", "date", required=True, value=x.promised_on), F("transporter", "Transporter", required=True), F("vehicle_no", "Vehicle number"), F("tracking_no", "Tracking number"), F("lines", "What is on it", "lines", key="po_item_id", columns=[col("name", "Product"), col("pending", "Still to come", "qty"), F("qty", "Shipping now", "number")], rows=[dict(id=i.id, name=P[i.product_id].name, pending=max(i.qty - i.received, ZERO), qty=max(i.qty - i.received, ZERO)) for i in x.items if i.qty > i.received]), F("notes", "Notes")], icon="truck"),
            act(ctx, "invoice", "Submit invoice", f"goto:/supplier/invoices/new?po={id}", can_inv, "portal.money", "primary", icon="receipt-text")],
            [dict(type="supplier_invoice", id=v.id, no=v.invoice_no, status=v.status, label="Invoice") for v in (find(ctx, m.SupplierInvoice, m.SupplierInvoice.po_id == id) if ctx.can("portal.money") else [])] + [dict(type="grn", id=g.id, no=g.no, status=g.status, label="Goods received") for g in find(ctx, m.GoodsReceipt, m.GoodsReceipt.po_id == id, m.GoodsReceipt.status != "cancelled")], [dict(label="Goods", value=x.subtotal), dict(label="GST", value=x.tax), *([dict(label="Freight and other", value=x.freight + x.other_charges)] if x.freight + x.other_charges else []), dict(label="Total", value=x.total)], [shipments(ctx, x)], True, public=True)
        V = m.PurchaseDelivery
        for v in find(ctx, V, V.po_id == id, V.status.in_(("shipped", "delayed"))) if ctx.can("portal.orders") else ():
            d["actions"].append(act(ctx, f"delay{v.id}", f"Update {v.no}", f"/portal/deliveries/{v.id}/update", fields=[F("expected_on", "New arrival date", "date", required=True, value=v.expected_on), F("note", "What changed", "textarea", required=True)]))
        return {**d, "chat": {"post": "/portal/messages", "suppliers": [], "messages": messages(ctx, "po", id, sid), "open": s != "cancelled"}}
    if kind == "grn":
        x = ctx.get(m.GoodsReceipt, id)
        if x.supplier_id != sid or x.status == "cancelled":
            fail("Not found", 404)
        P, done = prods(ctx, x.items), x.status == "posted"
        po = ctx.db.get(m.PurchaseOrder, x.po_id)
        return document(ctx, x, "Goods received from you", ["draft", "inspected", "approved", "posted"], [fact("Order", po.no, link=f"/supplier/doc/po/{po.id}"), fact("Received on", x.received_on, "date"), fact("Warehouse", nm(ctx, m.Warehouse, x.warehouse_id)), fact("Vehicle", x.vehicle_no), fact("Your challan", x.challan_no)],
            SKU + [col("received", "Received", "qty"), col("accepted", "Accepted", "qty"), col("rejected", "Rejected", "qty"), col("damaged", "Damaged", "qty"), col("remarks", "Remarks")], [pl(P, i, received=i.received, accepted=i.accepted, rejected=i.rejected, damaged=i.damaged, remarks=i.remarks) for i in x.items] if done else [],
            pdf=done, public=True, flags=[None if done else dict(tone="info", text="The warehouse is still checking these goods. The quantities appear when the receipt is final.")])
    if kind == "rfq":
        ctx.require("portal.orders")
        x, link = my_rfq(ctx, id)
        P, s = prods(ctx, x.items), x.status
        Q = m.SupplierQuotation
        q = ctx.db.scalar(select(Q).where(Q.rfq_id == id, Q.supplier_id == sid))
        open_ = s == "sent" and x.respond_by >= date.today()
        if link.status == "invited":
            from .core import now
            row = ctx.db.get(m.RFQSupplier, link.id)
            row.status, row.viewed_at = "viewed", now()
        won = q and q.status in ("selected", "not_selected")
        given = {i.product_id: i for i in q.items} if q else {}
        lines = [pl(P, i, qty=i.qty, rate=given[i.product_id].unit_price if i.product_id in given else None, discount=given[i.product_id].discount_pct if i.product_id in given else None, amount=given[i.product_id].amount if i.product_id in given else None) for i in x.items]
        d = document(ctx, x, f"Request from {ctx.company.name}", ["sent", "closed"], [fact("Answer by", x.respond_by, "date"), fact("Goods needed", x.required_on, "date"), fact("Deliver to", nm(ctx, m.Warehouse, x.warehouse_id)), fact("Specifications", x.specs, "long"), fact("Your answer", link.status, "status"), fact("Your delivery time", f"{q.delivery_days} days" if q else None), fact("Your price is valid until", q.valid_until if q else None, "date")],
            SKU + [col("qty", "Quantity", "qty"), col("rate", "Your rate", "money"), col("discount", "Discount", "pct"), col("amount", "Amount", "money")], lines, [
            act(ctx, "quote", "Change your quotation" if q else "Send a quotation", f"goto:/supplier/rfqs/{id}/quote", open_, None, "primary", icon="send"), act(ctx, "decline", "Decline", f"/portal/rfqs/{id}/decline", open_ and not q, None, "danger", REASON)],
            totals=[dict(label="Your landed total", value=q.total)] if q else [], public=True, flags=[dict(tone="good" if q.status == "selected" else "info", text="Your quotation was chosen." if q.status == "selected" else "Another quotation was chosen this time.") if won else None, dict(tone="warn", text="The deadline has passed.") if s == "sent" and not open_ else None])
        d["status"] = "sent" if s in ("sent", "pending_approval") else "closed" if s != "cancelled" else s
        d["quote"] = dict(freight=q.freight, other_charges=q.other_charges, delivery_days=q.delivery_days, payment_days=q.payment_days, valid_until=q.valid_until, warranty=q.warranty, notes=q.notes, supplier_ref=q.supplier_ref, items=[dict(product_id=i.product_id, unit_price=i.unit_price, discount_pct=i.discount_pct, tax_rate=i.tax_rate, min_order=i.min_order) for i in q.items]) if q else None
        for l in d["lines"]:
            l["tax_rate"] = P[l["product_id"]].tax_rate
        return {**d, "chat": {"post": "/portal/messages", "suppliers": [], "messages": messages(ctx, "rfq", id, sid), "open": open_}}
    if kind in ("supplier_invoice", "purchase_return"):
        if kind == "supplier_invoice":
            ctx.require("portal.money")
        x = ctx.get(DOCS[kind], id)
        if x.supplier_id != sid or (kind == "purchase_return" and x.status not in ("sent", "acknowledged")):
            fail("Not found", 404)
        P = prods(ctx, x.items)
        if kind == "supplier_invoice":
            d = document(ctx, x, f"Invoice {x.invoice_no}", INV_STEPS, [fact("Order", nm(ctx, m.PurchaseOrder, x.po_id, "no"), link=f"/supplier/doc/po/{x.po_id}"), fact("Date", x.invoice_on, "date"), fact("Due", x.due_on, "date"), fact("Paid", x.paid, "money"), fact("Debit notes", x.debited, "money"), fact("Balance", x.total - x.paid - x.debited, "money"), fact("Returned because", x.resolve_reason if x.status == "rejected" else None, "long")], INV_COLS, inv_lines(P, x), totals=inv_totals(x), panels=invoice_panels(ctx, x, P, True), public=True)
            return {**d, "no": x.invoice_no}
        return document(ctx, x, "Goods returned to you", ["sent", "acknowledged"], [fact("Type", x.kind, "status"), fact("Reason", x.reason, "long"), fact("Debit note", x.debit_note_no), fact("Sent", x.dispatched_at, "datetime")], SKU + [col("qty", "Quantity", "qty"), col("amount", "Value", "money"), col("tax_amount", "GST", "money")], [pl(P, i, qty=i.qty, amount=i.amount, tax_amount=i.tax_amount) for i in x.items],
                        [act(ctx, "ack", "Acknowledge", f"/portal/returns/{id}/acknowledge", x.status == "sent", None, "primary", icon="check")], totals=[dict(label="Debit note", value=x.amount)], pdf=True, public=True)
    fail("Not found", 404)


@api.get("/portal/docs/{kind}/{id}")
def portal_view(kind: str, id: int, ctx: Ctx = need("portal.use")):
    return portal_doc(ctx, kind, id)


@api.get("/pdf/{kind}/{id}")
def pdf(kind: str, id: int, via: str | None = None, ctx: Ctx = need()):
    """The paper as a PDF. With via, a phone says how it goes to the customer."""
    try:
        out = make_pdf(ctx, kind, id)
    except HTTPException:
        raise
    except Exception:
        log.exception("PDF of %s %s failed", kind, id)
        fail("The PDF could not be made. Please try again.", 503)
    x = ctx.get(DOCS[kind], id)
    shared_paper(ctx, kind, id, f"{kind.capitalize()} {x.no}", getattr(x, "customer_id", None), via)
    return out


def signature_on(ctx, kind, id):
    """What the customer signed on the phone, if it is there."""
    A = m.Attachment
    a = ctx.db.scalar(select(A).where(A.company_id == ctx.cid, A.entity == kind, A.entity_id == id, A.kind == "Signature").order_by(A.id.desc()).limit(1))
    path = settings.storage / a.path if a else None
    if not path or not path.is_file():
        return None
    data = path.read_bytes()
    try:
        from PIL import Image
        with Image.open(io.BytesIO(data)) as pic:
            pic.load()
    except Exception:
        log.warning("The signature on %s %s is not a readable picture", kind, id)
        return None  # a damaged picture must not hold back the paper
    return data, a.created_at


def quotation_file(ctx, x):
    from .quote_pdf import quotation_pdf
    units = dict(ctx.db.execute(select(m.ProductUnit.id, m.ProductUnit.code)).all())
    H = m.ProductPhoto
    pics = dict(ctx.db.execute(select(H.product_id, H.data).where(H.product_id.in_([i.product_id for i in x.items]))).all())
    return quotation_pdf(ctx.company, x, ctx.db.get(m.Customer, x.customer_id), ctx.db.get(m.User, x.owner_id), prods(ctx, x.items), units, pics, signature_on(ctx, "quotation", x.id))


def make_pdf(ctx, kind, id):
    from .export import attach
    from .pdf import document_pdf
    d = portal_doc(ctx, kind, id) if ctx.supplier_id else build(ctx, kind, id)
    if not d["pdf"]:
        fail("There is no PDF for this document.", 404)
    x = ctx.get(DOCS[kind], id)
    if kind == "estimate":
        may_hand_out(ctx, x)
    party = None
    if kind in engine.REG:
        party = ctx.db.get(m.Customer, x.customer_id) if x.customer_id else ctx.db.get(m.Supplier, x.supplier_id) if x.supplier_id else None
        if kind == "label":
            from .pdf import labels_pdf
            return attach(labels_pdf(ctx.db.get(m.Product, x.product_id), int(x.qty)), f"{d['no'].replace('/', '-')}.pdf", "application/pdf")
    elif hasattr(x, "customer_id"):
        party = ctx.db.get(m.Customer, x.customer_id)
    elif kind in ("pack", "dispatch", "pick"):
        party = ctx.db.get(m.Customer, ctx.db.get(m.SalesOrder, x.order_id).customer_id)
    elif hasattr(x, "supplier_id"):
        party = ctx.db.get(m.Supplier, x.supplier_id)
    name = d["no"].replace("/", "-")
    if kind == "invoice" and x.irn:
        E = next(iter(engine.find(ctx, "einvoice", engine.R.invoice_id == x.id, engine.R.status == "generated", limit=1)), None)
        d["qr"] = E and E.data.get("qr")
    if kind == "quotation":
        return attach(quotation_file(ctx, x), f"{name}.pdf", "application/pdf")
    if kind == "invoice":
        from .invoice_mail import invoice_file
        return attach(invoice_file(ctx, x, d.get("qr")), f"{name}.pdf", "application/pdf")
    return attach(document_pdf(ctx.company, d, party, signature_on(ctx, kind, id) if kind == "estimate" else None), f"{name}.pdf", "application/pdf")


# ---------------------------------------------------------------- approval centre
@api.get("/approvals")
def approvals(q: ListQ = Depends(), ctx: Ctx = need()):
    A, U = m.ApprovalRequest, m.User
    if ctx.supplier_id:
        fail("Not found", 404)
    seen = [A.company_id == ctx.cid, A.requested_by == ctx.uid] if q.params.get("view") == "sent" else [may_decide(ctx)] if q.params.get("view") != "decided" else [A.company_id == ctx.cid, A.decided_by == ctx.uid]
    status = q.params.get("status") or ("pending" if q.params.get("view", "mine") == "mine" else None)
    return listing(ctx, q, "Approvals", [C("id", "", A.id, show=False), C("doc_type", "Type", A.doc_type, "status"), C("doc_id", "", A.doc_id, show=False), C("doc_no", "Document", A.doc_no), C("title", "Request", A.title), C("amount", "Value", A.amount, "money"), C("level", "Level", A.level, "qty"), C("role", "Approver", m.Role.name), C("requested", "Asked by", U.name, "person"),
                   C("created_at", "Asked", A.created_at, "datetime"), C("status", "Status", A.status, "status"), C("reason", "Note", A.reason)], J(A, (U, U.id == A.requested_by), (m.Role, m.Role.id == A.role_id)), [*seen, *([A.status == status] if status else [])], [A.doc_no, A.title], {"doc_type": A.doc_type}, A.created_at)


@api.post("/approvals/{id}/decide")
def decide_one(id: int, approve: bool = Body(), reason: str | None = Body(None), ctx: Ctx = need()):
    doc = decide(ctx, id, approve, reason)
    return {"message": f"{doc.no} {'approved' if approve else 'sent back'}.", "status": doc.status}
