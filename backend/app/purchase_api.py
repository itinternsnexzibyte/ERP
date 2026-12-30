"""Purchase: requisitions, RFQs, comparison, orders, invoice matching, returns, suppliers."""
import re
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Body, Depends
from pydantic import BaseModel, Field
from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.orm import aliased

from . import models as m, stock
from .core import (C, D, J, ZERO, Ctx, ListQ, decision, email, emit, expect, fail, listing, need, next_no, notify, now, on_day, plain, price_lines, r2, set_status, submit, withdraw_approvals)
from .ledger import AP, CLEAR, FREIGHT, IN_TAX, INV, VAR, journal

api = APIRouter(tags=["Purchase"])
Buyer = aliased(m.User)
P, S, W, O, I = m.Product, m.Supplier, m.Warehouse, m.PurchaseOrder, m.PurchaseOrderItem
PR, PRI = m.PurchaseRequisition, m.PurchaseRequisitionItem
Q, V = m.SupplierQuotation, m.SupplierInvoice


def mine(ctx, *cols):
    return ctx.mine(*cols) if ctx.role.scope != "all" else []


# ---------------------------------------------------------------- suppliers
class SupplierIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    gstin: str | None = Field(None, pattern=r"^$|^[0-9]{2}[A-Z0-9]{13}$")
    pan: str | None = Field(None, pattern=r"^$|^[A-Z]{5}[0-9]{4}[A-Z]$")
    categories: str | None = Field(None, max_length=300)
    contact: str | None = None
    phone: str | None = None
    email: str | None = Field(None, pattern=r"^$|^[^@\s]+@[^@\s]+\.[^@\s]+$")
    address: str | None = None
    state_code: str = Field("36", pattern=r"^\d{2}$")
    payment_days: int = Field(30, ge=0, le=365)
    credit_limit: Decimal = Field(Decimal(0), ge=0)
    preferred: bool = False
    active: bool = True


def performance(ctx, ids=None):
    """On-time, quality and response percentages from posted receipts and RFQ answers."""
    db, G, GI, X, R = ctx.db, m.GoodsReceipt, m.GoodsReceiptItem, m.RFQSupplier, m.RFQ
    due = func.coalesce(O.promised_on, O.expected_on)
    pick = [G.supplier_id.in_(ids)] if ids else []
    time = db.execute(select(G.supplier_id, func.count().filter(due.is_not(None)), func.count().filter(G.received_on <= due)).join(O, O.id == G.po_id).where(G.company_id == ctx.cid, G.status == "posted", *pick).group_by(G.supplier_id)).all()
    qual = db.execute(select(G.supplier_id, func.sum(GI.received), func.sum(GI.accepted)).join(GI, GI.grn_id == G.id).where(G.company_id == ctx.cid, G.status == "posted", *pick).group_by(G.supplier_id)).all()
    resp = db.execute(select(X.supplier_id, func.count(), func.count().filter(X.status == "quoted")).join(R, R.id == X.rfq_id).where(R.company_id == ctx.cid, R.status != "draft", *([X.supplier_id.in_(ids)] if ids else [])).group_by(X.supplier_id)).all()
    out = {}
    for key, rows in (("on_time", time), ("quality", qual), ("response", resp)):
        for sid, n, good in rows:
            if n:
                out.setdefault(sid, {})[key] = round(float(good) / float(n) * 100, 1)
    for p in out.values():
        parts = [(p[k], w) for k, w in (("on_time", .4), ("quality", .4), ("response", .2)) if k in p]
        p["score"] = round(sum(v * w for v, w in parts) / sum(w for _, w in parts), 1)
    return out


@api.get("/suppliers")
def suppliers(q: ListQ = Depends(), ctx: Ctx = need("supplier.view", "rfq.view", "po.view")):
    spend = select(func.coalesce(func.sum(V.total), 0)).where(V.supplier_id == S.id, V.status.in_(("posted", "part_paid", "paid"))).correlate(S).scalar_subquery()
    owed = select(func.coalesce(func.sum(V.total - V.paid - V.debited), 0)).where(V.supplier_id == S.id, V.status.in_(("posted", "part_paid"))).correlate(S).scalar_subquery()
    E = m.SupplierEvaluation
    score = select(E.score).where(E.supplier_id == S.id).order_by(E.on_day.desc()).limit(1).correlate(S).scalar_subquery()
    state = case((~S.active, "inactive"), (S.approved, "approved"), else_="pending")
    return listing(ctx, q, "Suppliers", [C("id", "", S.id, show=False), C("code", "Code", S.code), C("name", "Supplier", S.name), C("contact", "Contact", S.contact), C("phone", "Phone", S.phone), C("payment_days", "Credit days", S.payment_days, "qty"), C("spend", "Invoiced", spend, "money", total=True),
                   C("owed", "Payable", owed, "money", total=True), C("score", "Score", score, "pct"), C("preferred", "Preferred", S.preferred, "bool"), C("state", "Status", state, "status")], S,
                   [S.company_id == ctx.cid], [S.code, S.name, S.contact, S.gstin, S.phone], {"active": S.active, "approved": S.approved, "preferred": S.preferred}, sort="name")


def supplier_twin(ctx, d, id=0):
    tel = re.sub(r"\D", "", d.phone or "")[-10:]
    tests = [func.lower(S.name) == d.name.strip().lower()] + ([S.gstin == d.gstin] if d.gstin else [])
    if len(tel) >= 10:
        tests.append(func.right(func.regexp_replace(S.phone, r"\D", "", "g"), 10) == tel)
    if d.email:
        tests.append(func.lower(S.email) == d.email.lower())
    if x := ctx.db.scalar(select(S).where(S.company_id == ctx.cid, S.id != id, or_(*tests))):
        fail(f"{x.name} ({x.code}) already has this name, GSTIN, phone or e-mail.", 409)


@api.post("/suppliers")
def create_supplier(d: SupplierIn, ctx: Ctx = need("supplier.edit")):
    supplier_twin(ctx, d)
    s = S(company_id=ctx.cid, code=next_no(ctx, "SUP"), approved=False, **d.model_dump())
    ctx.db.add(s)
    ctx.db.flush()
    emit(ctx.db, ctx.cid, "supplier", s.id)
    return {"id": s.id}


@api.put("/suppliers/{id}")
def edit_supplier(id: int, d: SupplierIn, ctx: Ctx = need("supplier.edit")):
    s = ctx.get(S, id, lock=True)
    supplier_twin(ctx, d, id)
    for k, v in d.model_dump().items():
        setattr(s, k, v)
    emit(ctx.db, ctx.cid, "supplier", id)
    return {"id": id}


@api.post("/suppliers/{id}/approve")
def approve_supplier(id: int, ctx: Ctx = need("supplier.edit")):
    s = ctx.get(S, id, lock=True)
    s.approved = not s.approved
    emit(ctx.db, ctx.cid, "supplier", id)
    return {"message": "Supplier approved." if s.approved else "Approval removed. No new orders can be sent."}


@api.get("/suppliers/{id}")
def supplier_detail(id: int, ctx: Ctx = need("supplier.view", "rfq.view", "po.view")):
    db = ctx.db
    s = ctx.get(S, id)
    X = m.SupplierProduct
    bank = ctx.can("payment.post", "accounts.view", "supplier.edit")
    data = {c.key: getattr(s, c.key) for c in S.__table__.columns if bank or not c.key.startswith("bank")}
    if data.get("bank_account"):
        data["bank_account"] = "•••• " + data["bank_account"][-4:]
    rates = db.execute(select(X.id, X.product_id, P.sku, P.name, X.supplier_sku, X.rate, X.min_order, X.lead_days).join(P, P.id == X.product_id).where(X.supplier_id == id, X.company_id == ctx.cid).order_by(P.name)).all()
    hist = db.execute(select(O.order_on, O.no, O.id, P.name, I.qty, (I.amount / func.nullif(I.qty, 0)).label("rate")).join(I, I.po_id == O.id).join(P, P.id == I.product_id).where(O.supplier_id == id, O.company_id == ctx.cid, O.status.not_in(("draft", "cancelled"))).order_by(O.id.desc()).limit(40)).all()
    A, G, GR, RT, MS = m.Attachment, m.SupplierChange, m.GoodsReceipt, m.PurchaseReturn, m.SupplierMessage
    own = lambda M: [M.supplier_id == id, M.company_id == ctx.cid]
    talk = db.execute(select(MS.id, MS.created_at, MS.from_supplier, MS.body, MS.doc_type, MS.doc_id, m.User.name.label("by")).outerjoin(m.User, m.User.id == MS.created_by).where(*own(MS)).order_by(MS.id.desc()).limit(50)).all()
    users = db.execute(select(m.User.id, m.User.name, m.User.email, m.User.last_login_at).join(m.EmployeeProfile, m.EmployeeProfile.user_id == m.User.id).where(m.EmployeeProfile.supplier_id == id, m.EmployeeProfile.company_id == ctx.cid, m.EmployeeProfile.active)).all()
    return {**data, "rates": [dict(r._mapping) for r in rates], "history": [dict(r._mapping) for r in hist], "performance": performance(ctx, [id]).get(id, {}),
            "receipts": [dict(id=g.id, no=g.no, received_on=g.received_on, accepted=sum((i.accepted for i in g.items), ZERO), bad=sum((i.damaged + i.rejected for i in g.items), ZERO), status=g.status) for g in db.scalars(select(GR).where(*own(GR)).order_by(GR.id.desc()).limit(30))],
            "returns": [dict(id=x.id, no=x.no, debit_note_no=x.debit_note_no, reason=x.reason, amount=x.amount, status=x.status) for x in db.scalars(select(RT).where(*own(RT)).order_by(RT.id.desc()).limit(30))],
            "messages": [dict(x._mapping) for x in talk],
            "orders": [dict(id=o.id, no=o.no, total=o.total, status=o.status, order_on=o.order_on) for o in db.scalars(select(O).where(O.supplier_id == id, O.company_id == ctx.cid).order_by(O.id.desc()).limit(30))],
            "invoices": [dict(id=v.id, no=v.no, invoice_no=v.invoice_no, total=v.total, paid=v.paid, status=v.status, due_on=v.due_on) for v in db.scalars(select(V).where(V.supplier_id == id, V.company_id == ctx.cid).order_by(V.id.desc()).limit(30))],
            "documents": [dict(id=a.id, filename=a.filename, kind=a.kind, size=a.size, expires_on=a.expires_on, created_at=a.created_at) for a in db.scalars(select(A).where(A.entity == "supplier", A.entity_id == id, A.company_id == ctx.cid))],
            "changes": [dict(id=g.id, changes={k: ("•••• " + str(v)[-4:] if k == "bank_account" and v else v) for k, v in g.changes.items()}, created_at=g.created_at) for g in db.scalars(select(G).where(G.supplier_id == id, G.status == "pending"))],
            "users": [dict(u._mapping) for u in users], "can": {"edit": ctx.can("supplier.edit")}}


@api.post("/supplier-changes/{id}/decide")
def decide_change(id: int, approve: bool = Body(), reason: str | None = Body(None), ctx: Ctx = need("supplier.edit", "payment.post")):
    g = ctx.get(m.SupplierChange, id, lock=True)
    expect(g, "pending")
    if any(k.startswith("bank") for k in g.changes):
        ctx.require("payment.post")
    s = ctx.get(S, g.supplier_id, lock=True)
    if approve:
        for k, v in g.changes.items():
            setattr(s, k, v)
    elif not reason:
        fail("Give a reason for refusing.")
    g.status, g.decided_by, g.reason = "approved" if approve else "rejected", ctx.uid, reason
    if any(k.startswith("bank") for k in g.changes) and approve:
        notify(ctx, f"Bank details changed: {s.name}", f"Accepted by {ctx.user.name}", f"/app/purchase/suppliers/{s.id}", "warn", users=ctx.db.scalars(select(m.EmployeeProfile.user_id).join(m.Role, m.Role.id == m.EmployeeProfile.role_id).where(m.Role.key == "owner", m.EmployeeProfile.company_id == ctx.cid)).all())
    notify(ctx, f"Profile change {g.status}", reason or "", "/supplier/profile", "good" if approve else "bad", supplier_id=s.id)
    emit(ctx.db, ctx.cid, "supplier", s.id, supplier_id=s.id)
    return {"ok": True}


@api.post("/suppliers/{id}/rates")
def save_rate(id: int, product_id: int = Body(), rate: Decimal = Body(gt=0), supplier_sku: str | None = Body(None), min_order: Decimal = Body(Decimal(0), ge=0), lead_days: int = Body(7, ge=0), ctx: Ctx = need("supplier.edit")):
    ctx.get(S, id), ctx.get(P, product_id)
    X = m.SupplierProduct
    x = ctx.db.scalar(select(X).where(X.supplier_id == id, X.product_id == product_id)) or X(company_id=ctx.cid, supplier_id=id, product_id=product_id)
    x.rate, x.supplier_sku, x.min_order, x.lead_days = rate, supplier_sku, min_order, lead_days
    ctx.db.add(x)
    emit(ctx.db, ctx.cid, "supplier", id)
    return {"ok": True}


# ---------------------------------------------------------------- requisitions
class ReqLine(BaseModel):
    product_id: int
    qty: Decimal = Field(gt=0)


class ReqIn(BaseModel):
    warehouse_id: int
    department_id: int | None = None
    preferred_supplier_id: int | None = None
    required_on: date | None = None
    priority: Literal["low", "medium", "high"] = "medium"
    justification: str = Field(min_length=3, max_length=500)
    items: list[ReqLine] = Field(min_length=1)


@api.get("/requisitions")
def requisitions(q: ListQ = Depends(), ctx: Ctx = need("pr.view")):
    X = m.SalesOrder
    return listing(ctx, q, "Purchase requisitions", [C("id", "", PR.id, show=False), C("no", "Requisition", PR.no, "doc:requisition"), C("source", "From", PR.source, "status"), C("order", "For order", X.no), C("customer", "Customer", m.Customer.name), C("warehouse", "Warehouse", W.name), C("by", "Asked by", Buyer.name, "person"), C("required_on", "Needed by", PR.required_on, "date"),
                   C("priority", "Priority", PR.priority, "status"), C("amount", "Estimate", PR.amount, "money", total=True), C("status", "Status", PR.status, "status")], J(PR, (W, W.id == PR.warehouse_id), (X, X.id == PR.sales_order_id), (m.Customer, m.Customer.id == X.customer_id), (Buyer, Buyer.id == PR.requested_by)),
                   [PR.company_id == ctx.cid], [PR.no, PR.justification, X.no], {"status": PR.status, "source": PR.source, "department_id": PR.department_id, "assigned_to": PR.assigned_to, "mine": lambda v: or_(PR.requested_by == ctx.uid, PR.assigned_to == ctx.uid), "open": lambda v: PR.status.in_(("pending_approval", "approved", "in_rfq"))}, PR.created_at)


def req_items(ctx, lines):
    merged = {}
    for l in lines:
        merged[l.product_id] = merged.get(l.product_id, ZERO) + l.qty
    out = []
    for pid, n in merged.items():
        p = ctx.get(P, pid)
        X = m.SupplierProduct
        rate = ctx.db.scalar(select(func.min(X.rate)).where(X.company_id == ctx.cid, X.product_id == pid)) or p.standard_cost
        out.append(PRI(product_id=pid, qty=n, est_rate=rate))
    return out


@api.post("/requisitions")
def create_req(d: ReqIn, ctx: Ctx = need("pr.edit")):
    ctx.get(W, d.warehouse_id)
    r = PR(company_id=ctx.cid, no=next_no(ctx, "PR"), source="manual", requested_by=ctx.uid, status="draft", items=req_items(ctx, d.items), **d.model_dump(exclude={"items"}))
    r.amount = sum((r2(i.qty * i.est_rate) for i in r.items), ZERO)
    ctx.db.add(r)
    set_status(ctx, r, "draft")
    return {"id": r.id, "no": r.no}


@api.put("/requisitions/{id}")
def edit_req(id: int, d: ReqIn, ctx: Ctx = need("pr.edit")):
    r = ctx.get(PR, id, lock=True)
    expect(r, "draft")
    for k, v in d.model_dump(exclude={"items"}).items():
        setattr(r, k, v)
    if r.source == "manual":
        r.items = req_items(ctx, d.items)
    r.amount = sum((r2(i.qty * i.est_rate) for i in r.items), ZERO)
    emit(ctx.db, ctx.cid, "requisition", id)
    return {"id": id}


@api.post("/requisitions/{id}/submit")
def submit_req(id: int, ctx: Ctx = need("pr.edit")):
    r = ctx.get(PR, id, lock=True)
    expect(r, "draft")
    auto = submit(ctx, r, r.amount, r.justification or "Purchase requisition")
    return {"message": "Approved." if auto else "Sent for approval."}


@decision("requisition")
def req_decided(ctx, r, ok, reason):
    r.reject_reason = None if ok else reason
    set_status(ctx, r, "approved" if ok else "rejected", reason)
    if ok:
        notify(ctx, f"{r.no} is approved", "Send RFQs or create the order.", f"/app/doc/requisition/{r.id}", "good", perm="rfq.edit")
    elif r.sales_order_id:
        o = ctx.db.get(m.SalesOrder, r.sales_order_id)
        notify(ctx, f"Purchase refused for {o.no}", reason, f"/app/doc/order/{o.id}", "bad", users=[o.owner_id])


@api.post("/requisitions/{id}/reopen")
def reopen_req(id: int, ctx: Ctx = need("pr.edit")):
    r = ctx.get(PR, id, lock=True)
    expect(r, "rejected")
    if lines := [i.sales_order_item_id for i in r.items if i.sales_order_item_id]:
        if other := ctx.db.scalar(select(PR.no).join(PRI, PRI.requisition_id == PR.id).where(PRI.sales_order_item_id.in_(lines), PR.id != id, PR.status.not_in(("rejected", "cancelled"))).limit(1)):
            fail(f"{other} already asks for this shortage.", 409)
    set_status(ctx, r, "draft", "Reopened for correction")
    return {"ok": True}


@api.post("/requisitions/{id}/cancel")
def cancel_req(id: int, reason: str = Body(embed=True, min_length=3), ctx: Ctx = need("pr.edit")):
    r = ctx.get(PR, id, lock=True)
    expect(r, "draft", "pending_approval", "approved")
    withdraw_approvals(ctx, r, reason)
    set_status(ctx, r, "cancelled", reason)
    return {"ok": True}


@api.post("/requisitions/{id}/assign")
def assign_req(id: int, assigned_to: int = Body(embed=True), ctx: Ctx = need("purchase.dashboard")):
    from .sales_api import assignee
    r = ctx.get(PR, id, lock=True)
    r.assigned_to = assignee(ctx, assigned_to)
    notify(ctx, f"{r.no} assigned to you", r.justification or "", f"/app/doc/requisition/{id}", users=[assigned_to])
    emit(ctx.db, ctx.cid, "requisition", id)
    return {"ok": True}


@api.post("/reorder/requisitions")
def reorder_reqs(items: list[dict] = Body(embed=True, min_length=1), ctx: Ctx = need("reorder.manage", "pr.edit")):
    """Turn ticked reorder suggestions into requisitions, one per warehouse."""
    live = {(s["warehouse_id"], s["product_id"]): s for s in stock.suggestions(ctx)}
    groups = {}
    for i in items:
        key = (int(i["warehouse_id"]), int(i["product_id"]))
        s = live.get(key) or fail("This product has no reorder rule.")
        if s["suggested"] <= 0:
            fail(f"{s['name']} is already covered by an open request or order.", 409)
        n = D(str(i.get("qty") or s["suggested"]))
        if n <= 0:
            fail("Quantities must be more than zero.")
        groups.setdefault(key[0], []).append((s, n))
    made = []
    for wh, rows in groups.items():
        r = PR(company_id=ctx.cid, no=next_no(ctx, "PR"), source="reorder", requested_by=ctx.uid, warehouse_id=wh, status="draft", required_on=date.today() + timedelta(days=max(s["lead_days"] for s, _ in rows)), justification="Stock at or below the reorder level",
               preferred_supplier_id=rows[0][0]["supplier_id"] if len({s["supplier_id"] for s, _ in rows}) == 1 else None, items=req_items(ctx, [ReqLine(product_id=s["product_id"], qty=n) for s, n in rows]))
        r.amount = sum((r2(i.qty * i.est_rate) for i in r.items), ZERO)
        ctx.db.add(r)
        ctx.db.flush()
        submit(ctx, r, r.amount, "Reorder request")
        made.append(r.no)
    return {"message": f"Raised {', '.join(made)}."}


# ---------------------------------------------------------------- RFQs and supplier quotations
class RfqIn(BaseModel):
    warehouse_id: int | None = None
    requisition_id: int | None = None
    supplier_ids: list[int] = Field(min_length=1)
    respond_by: date
    required_on: date | None = None
    specs: str | None = None
    items: list[ReqLine] = []


@api.get("/rfqs")
def rfqs(q: ListQ = Depends(), ctx: Ctx = need("rfq.view")):
    R, X = m.RFQ, m.RFQSupplier

    def n(*c):
        return select(func.count()).where(X.rfq_id == R.id, *c).correlate(R).scalar_subquery()
    return listing(ctx, q, "RFQs", [C("id", "", R.id, show=False), C("no", "RFQ", R.no, "doc:rfq"), C("requisition", "Requisition", PR.no), C("buyer", "Buyer", Buyer.name, "person"), C("respond_by", "Answer by", R.respond_by, "date"), C("invited", "Suppliers", n(), "qty"), C("quoted", "Quotes in", n(X.status == "quoted"), "qty"),
                   C("late", "Past deadline", and_(R.status == "sent", R.respond_by < date.today()), "bool"), C("status", "Status", R.status, "status")], J(R, (PR, PR.id == R.requisition_id), (Buyer, Buyer.id == R.buyer_id)), [R.company_id == ctx.cid, *mine(ctx, R.buyer_id, R.created_by)], [R.no, PR.no], {"status": R.status, "buyer_id": R.buyer_id}, R.created_at)


@api.post("/rfqs")
def create_rfq(d: RfqIn, ctx: Ctx = need("rfq.edit")):
    if d.respond_by < date.today():
        fail("The deadline is in the past.")
    R = m.RFQ
    r = R(company_id=ctx.cid, no=next_no(ctx, "RFQ"), buyer_id=ctx.uid, respond_by=d.respond_by, required_on=d.required_on, specs=d.specs, status="draft", revision=0)
    if d.requisition_id:
        pr = ctx.get(PR, d.requisition_id, lock=True)
        expect(pr, "approved")
        r.requisition_id, r.warehouse_id, r.required_on = pr.id, pr.warehouse_id, d.required_on or pr.required_on
        merged = {}
        for i in pr.items:
            if i.qty > i.ordered:
                merged[i.product_id] = merged.get(i.product_id, ZERO) + i.qty - i.ordered
        r.items = [m.RFQItem(product_id=k, qty=v) for k, v in merged.items()]
        set_status(ctx, pr, "in_rfq", r.no)
    else:
        if not d.items or not d.warehouse_id:
            fail("Choose a warehouse and at least one product.")
        ctx.get(W, d.warehouse_id)
        r.warehouse_id = d.warehouse_id
        r.items = [m.RFQItem(product_id=i.product_id, qty=i.qty) for i in req_items(ctx, d.items)]
    for sid in dict.fromkeys(d.supplier_ids):
        s = ctx.get(S, sid)
        if not s.active or not s.approved:
            fail(f"{s.name} is not an approved supplier.")
        r.suppliers.append(m.RFQSupplier(supplier_id=sid, status="invited"))
    ctx.db.add(r)
    set_status(ctx, r, "draft")
    return {"id": r.id, "no": r.no, "open": f"/app/doc/rfq/{r.id}"}


def own_rfq(ctx, id):
    r = ctx.get(m.RFQ, id, lock=True)
    if ctx.role.scope != "all":
        ctx.check_owner(r.buyer_id, r.created_by)
    return r


def tell_invited(ctx, r, title, body):
    for x in r.suppliers:
        s = ctx.db.get(S, x.supplier_id)
        notify(ctx, title, body, f"/supplier/doc/rfq/{r.id}", supplier_id=s.id)
        email(ctx.db, ctx.cid, s.email, f"{title} from {ctx.company.name}", f"{body}\n\nSign in to the supplier portal to answer.")
        emit(ctx.db, ctx.cid, "rfq", r.id, supplier_id=s.id)


@api.post("/rfqs/{id}/send")
def send_rfq(id: int, ctx: Ctx = need("rfq.edit")):
    r = own_rfq(ctx, id)
    expect(r, "draft")
    r.sent_at = now()
    set_status(ctx, r, "sent")
    tell_invited(ctx, r, f"New request for quotation {r.no}", f"Please answer by {r.respond_by:%d %b %Y}.")
    return {"message": f"Sent to {len(r.suppliers)} supplier(s)."}


@api.post("/rfqs/{id}/revise")
def revise_rfq(id: int, respond_by: date = Body(), specs: str | None = Body(None), note: str = Body(min_length=3), ctx: Ctx = need("rfq.edit")):
    r = own_rfq(ctx, id)
    expect(r, "sent")
    if respond_by < date.today():
        fail("The deadline is in the past.")
    r.respond_by, r.revision = respond_by, r.revision + 1
    if specs:
        r.specs = specs
    set_status(ctx, r, "sent", f"Revision {r.revision}: {note}")
    tell_invited(ctx, r, f"{r.no} was revised", f"{note} Answer by {respond_by:%d %b %Y}.")
    return {"message": "Suppliers have been told about the change."}


@api.post("/rfqs/{id}/cancel")
def cancel_rfq(id: int, reason: str = Body(embed=True, min_length=3), ctx: Ctx = need("rfq.edit")):
    r = own_rfq(ctx, id)
    expect(r, "draft", "sent", "approved")
    if r.status == "sent":
        tell_invited(ctx, r, f"{r.no} was cancelled", reason)
    set_status(ctx, r, "cancelled", reason)
    if r.requisition_id:
        set_status(ctx, ctx.get(PR, r.requisition_id, lock=True), "approved", f"{r.no} cancelled")
    return {"ok": True}


class QuoteLine(BaseModel):
    product_id: int
    unit_price: Decimal = Field(gt=0)
    discount_pct: Decimal = Field(Decimal(0), ge=0, le=100)
    tax_rate: Decimal = Field(Decimal(18), ge=0, le=100)
    min_order: Decimal = Field(Decimal(0), ge=0)


class SupplierQuoteIn(BaseModel):
    supplier_ref: str | None = Field(None, max_length=60)
    freight: Decimal = Field(Decimal(0), ge=0)
    other_charges: Decimal = Field(Decimal(0), ge=0)
    delivery_days: int = Field(ge=0, le=365)
    payment_days: int = Field(30, ge=0, le=365)
    valid_until: date
    warranty: str | None = Field(None, max_length=200)
    notes: str | None = Field(None, max_length=500)
    items: list[QuoteLine]


def save_quote(ctx, rfq, supplier_id, d):
    expect(rfq, "sent")
    if rfq.respond_by < date.today():
        fail("The deadline for this request has passed. Ask the buyer to extend it.", 409)
    link = next((x for x in rfq.suppliers if x.supplier_id == supplier_id), None) or fail("This supplier was not invited.", 404)
    if d.valid_until < date.today():
        fail("The validity date is in the past.")
    need_, given = {i.product_id: i.qty for i in rfq.items}, {i.product_id: i for i in d.items}
    if set(need_) != set(given):
        fail("Give a price for every product in the request.")
    q = ctx.db.scalar(select(Q).where(Q.rfq_id == rfq.id, Q.supplier_id == supplier_id).with_for_update())
    if q:
        q.revision += 1
    else:
        q = Q(company_id=ctx.cid, no=next_no(ctx, "SQ"), rfq_id=rfq.id, supplier_id=supplier_id, revision=0, status="submitted")
        ctx.db.add(q)
    for k, v in d.model_dump(exclude={"items"}).items():
        setattr(q, k, v)
    q.items = [m.SupplierQuotationItem(product_id=pid, qty=n, unit_price=given[pid].unit_price, discount_pct=given[pid].discount_pct, tax_rate=given[pid].tax_rate, min_order=given[pid].min_order) for pid, n in need_.items()]
    t = price_lines(q.items, d.freight + d.other_charges)
    q.subtotal, q.tax, q.total = t["subtotal"], t["tax"], t["total"]
    link.status = "quoted"
    set_status(ctx, q, "submitted", f"Revision {q.revision}" if q.revision else None)
    name = ctx.db.get(S, supplier_id).name
    notify(ctx, f"{name} answered {rfq.no}", f"Landed total {q.total:,.2f}, {q.delivery_days} days", f"/app/purchase/compare/{rfq.id}", "good", users=[rfq.buyer_id])
    emit(ctx.db, ctx.cid, "rfq", rfq.id)
    return q


@api.post("/rfqs/{id}/quotes/{supplier_id}")
def quote_for_supplier(id: int, supplier_id: int, d: SupplierQuoteIn, ctx: Ctx = need("rfq.edit")):
    """Enter a quotation that arrived by e-mail or phone."""
    q = save_quote(ctx, own_rfq(ctx, id), supplier_id, d)
    return {"id": q.id}


WEIGHTS = {"price": 50, "delivery": 20, "quality": 20, "terms": 10}


def compare(ctx, rfq, weights=None):
    w = {**WEIGHTS, **{k: float(v) for k, v in (weights or {}).items() if k in WEIGHTS and float(v) >= 0}}
    total_w = sum(w.values()) or 1
    quotes = ctx.db.scalars(select(Q).where(Q.rfq_id == rfq.id).order_by(Q.total)).all()
    if not quotes:
        return [], w
    perf = performance(ctx, [q.supplier_id for q in quotes])
    low, fast, long_ = min(q.total for q in quotes), min(q.delivery_days for q in quotes), max(q.payment_days for q in quotes)
    out = []
    for q in quotes:
        s, pf = ctx.db.get(S, q.supplier_id), perf.get(q.supplier_id, {})
        marks = {"price": float(low / q.total * 100) if q.total else 0, "delivery": (fast + 1) / (q.delivery_days + 1) * 100, "terms": (q.payment_days / long_ * 100) if long_ else 100, "quality": pf.get("quality")}
        used = {k: v for k, v in marks.items() if v is not None}
        score = sum(v * w[k] for k, v in used.items()) / (sum(w[k] for k in used) or total_w)
        out.append(dict(id=q.id, no=q.no, revision=q.revision, supplier_id=s.id, supplier=s.name, preferred=s.preferred, supplier_ref=q.supplier_ref, subtotal=q.subtotal, tax=q.tax, freight=q.freight, other_charges=q.other_charges, total=q.total, delivery_days=q.delivery_days,
                        payment_days=q.payment_days, valid_until=q.valid_until, warranty=q.warranty, notes=q.notes, status=q.status, performance=pf, marks={k: None if v is None else round(v, 1) for k, v in marks.items()}, score=round(score, 1),
                        items=[dict(product_id=i.product_id, qty=i.qty, unit_price=i.unit_price, discount_pct=i.discount_pct, tax_rate=i.tax_rate, amount=i.amount, net=r2(i.amount / i.qty), min_order=i.min_order) for i in q.items]))
    return sorted(out, key=lambda x: -x["score"]), w


@api.get("/rfqs/{id}/comparison")
def comparison(id: int, price: float = 50, delivery: float = 20, quality: float = 20, terms: float = 10, ctx: Ctx = need("rfq.view")):
    r = ctx.get(m.RFQ, id)
    if ctx.role.scope != "all":
        ctx.check_owner(r.buyer_id, r.created_by)
    rows, w = compare(ctx, r, dict(price=price, delivery=delivery, quality=quality, terms=terms))
    items = ctx.db.execute(select(m.RFQItem.product_id, P.sku, P.name, m.RFQItem.qty).join(P, P.id == m.RFQItem.product_id).where(m.RFQItem.rfq_id == id)).all()
    last = {}
    for i in items:
        last[i.product_id] = ctx.db.scalar(select(I.amount / I.qty).join(O, O.id == I.po_id).where(O.company_id == ctx.cid, I.product_id == i.product_id, O.status.not_in(("draft", "pending_approval", "cancelled"))).order_by(O.id.desc()).limit(1))
    waiting = ctx.db.execute(select(S.name, m.RFQSupplier.status).join(S, S.id == m.RFQSupplier.supplier_id).where(m.RFQSupplier.rfq_id == id, m.RFQSupplier.status != "quoted")).all()
    return {"id": r.id, "no": r.no, "status": r.status, "respond_by": r.respond_by, "selected": r.selected_quote_id, "reason": r.selection_reason, "weights": w, "quotes": rows, "items": [{**i._mapping, "last_rate": last[i.product_id]} for i in items],
            "waiting": [dict(x._mapping) for x in waiting], "can": {"select": r.status == "sent" and ctx.can("rfq.edit")}}


@api.post("/rfqs/{id}/select")
def select_quote(id: int, quotation_id: int = Body(), reason: str = Body(min_length=5, max_length=500), weights: dict = Body({}), ctx: Ctx = need("rfq.edit")):
    r = own_rfq(ctx, id)
    expect(r, "sent")
    rows, w = compare(ctx, r, weights)
    q = next((x for x in rows if x["id"] == quotation_id), None) or fail("That quotation is not for this request.")
    if q["valid_until"] and q["valid_until"] < date.today():
        fail("That quotation has expired.", 409)
    r.selected_quote_id, r.selection_reason = quotation_id, reason
    keep = [{k: plain(x[k]) for k in ("supplier", "total", "delivery_days", "payment_days", "score")} for x in rows]
    ctx.db.add(m.QuotationComparison(company_id=ctx.cid, rfq_id=id, quotation_id=quotation_id, weights=w, result=keep, reason=reason))
    auto = submit(ctx, r, q["total"], f"Choose {q['supplier']}: {reason}"[:300])
    return {"message": "Supplier selected." if auto else "Selection sent for approval."}


@decision("rfq")
def rfq_decided(ctx, r, ok, reason):
    if not ok:
        r.selected_quote_id = None
        return set_status(ctx, r, "sent", f"Selection rejected: {reason}")
    set_status(ctx, r, "approved", reason)
    for q in ctx.db.scalars(select(Q).where(Q.rfq_id == r.id)):
        set_status(ctx, q, "selected" if q.id == r.selected_quote_id else "not_selected")
    notify(ctx, f"Supplier approved for {r.no}", "Create the purchase order.", f"/app/doc/rfq/{r.id}", "good", users=[r.buyer_id])


@api.post("/messages")
def buyer_message(supplier_id: int = Body(), doc_type: Literal["rfq", "po"] = Body(), doc_id: int = Body(), body: str = Body(min_length=1, max_length=1000), ctx: Ctx = need("rfq.edit", "po.edit")):
    doc = ctx.get(m.RFQ if doc_type == "rfq" else O, doc_id)
    allowed = [x.supplier_id for x in doc.suppliers] if doc_type == "rfq" else [doc.supplier_id]
    if supplier_id not in allowed or doc.status == "draft":
        fail("This supplier is not part of that document.")
    ctx.db.add(m.SupplierMessage(company_id=ctx.cid, supplier_id=supplier_id, doc_type=doc_type, doc_id=doc_id, from_supplier=False, body=body))
    notify(ctx, f"Message about {doc.no}", body, f"/supplier/doc/{doc_type}/{doc_id}", supplier_id=supplier_id)
    emit(ctx.db, ctx.cid, doc_type, doc_id, supplier_id=supplier_id)
    return {"ok": True}


# ---------------------------------------------------------------- purchase orders
class PoLine(BaseModel):
    product_id: int
    qty: Decimal = Field(gt=0)
    unit_price: Decimal = Field(gt=0)
    discount_pct: Decimal = Field(Decimal(0), ge=0, le=100)
    tax_rate: Decimal | None = Field(None, ge=0, le=100)


class PoIn(BaseModel):
    supplier_id: int
    warehouse_id: int
    expected_on: date | None = None
    payment_days: int = Field(30, ge=0, le=365)
    terms: str | None = None
    freight: Decimal = Field(Decimal(0), ge=0)
    other_charges: Decimal = Field(Decimal(0), ge=0)
    rate_reason: str | None = Field(None, max_length=500)
    items: list[PoLine] = Field(min_length=1)


def total_po(o):
    t = price_lines(o.items, D(o.freight or 0) + D(o.other_charges or 0))
    o.subtotal, o.tax, o.total = t["subtotal"], t["tax"], t["total"]


def good_supplier(ctx, id):
    s = ctx.get(S, id)
    if not s.active or not s.approved:
        fail(f"{s.name} must be an approved, active supplier.")
    return s


PO_COLS_DUE = func.coalesce(O.promised_on, O.expected_on)


@api.get("/purchase-orders")
def purchase_orders(q: ListQ = Depends(), ctx: Ctx = need("po.view")):
    def total(c):
        return select(func.coalesce(func.sum(c), 0)).where(I.po_id == O.id).correlate(O).scalar_subquery()
    live = O.status.in_(("sent", "clarification", "confirmed", "partially_received"))
    late = and_(live, PO_COLS_DUE < date.today())
    return listing(ctx, q, "Purchase orders", [C("id", "", O.id, show=False), C("no", "Order", O.no, "doc:po"), C("supplier", "Supplier", S.name), C("order_on", "Date", O.order_on, "date"), C("due", "Expected", PO_COLS_DUE, "date"), C("buyer", "Buyer", Buyer.name, "person"),
                   C("ordered", "Ordered", total(I.qty), "qty"), C("received", "Received", total(I.received), "qty"), C("pending", "To come", total(func.greatest(I.qty - I.received, 0)), "qty"), C("promised_on", "Supplier promised", O.promised_on, "date"), C("late", "Late", late, "bool"), C("total", "Total", O.total, "money", total=True), C("status", "Status", O.status, "status")],
                   J(O, (S, S.id == O.supplier_id), (Buyer, Buyer.id == O.buyer_id)), [O.company_id == ctx.cid, *mine(ctx, O.buyer_id, O.created_by), *ctx.in_wh(O.warehouse_id)], [O.no, S.name],
                   {"status": O.status, "supplier_id": O.supplier_id, "buyer_id": O.buyer_id, "warehouse_id": O.warehouse_id, "late": lambda v: late, "open": lambda v: live}, O.order_on)


def add_po(ctx, o):
    ctx.db.add(o)
    set_status(ctx, o, "draft")
    return {"id": o.id, "no": o.no, "open": f"/app/doc/po/{o.id}"}


@api.post("/purchase-orders")
def create_po(d: PoIn, ctx: Ctx = need("po.edit")):
    good_supplier(ctx, d.supplier_id), ctx.get(W, d.warehouse_id)
    if len({i.product_id for i in d.items}) != len(d.items):
        fail("List each product once.")
    o = O(company_id=ctx.cid, no=next_no(ctx, "PO"), buyer_id=ctx.uid, order_on=date.today(), status="draft", revision=0, **d.model_dump(exclude={"items"}))
    o.items = [I(product_id=i.product_id, qty=i.qty, unit_price=i.unit_price, discount_pct=i.discount_pct, tax_rate=ctx.get(P, i.product_id).tax_rate if i.tax_rate is None else i.tax_rate) for i in d.items]
    total_po(o)
    return add_po(ctx, o)


def own_po(ctx, id):
    o = ctx.get(O, id, lock=True)
    if ctx.role.scope != "all":
        ctx.check_owner(o.buyer_id, o.created_by)
    return o


@api.put("/purchase-orders/{id}")
def edit_po(id: int, d: PoIn, ctx: Ctx = need("po.edit")):
    o = own_po(ctx, id)
    expect(o, "draft")
    if o.rfq_id:
        fail("This order was built from an approved quotation. Cancel it and create a direct order to change its lines.")
    asked = {i.product_id: (i.qty, i.requisition_item_id) for i in o.items}
    if o.requisition_id and {i.product_id: i.qty for i in d.items} != {k: v[0] for k, v in asked.items()}:
        fail("The products and quantities come from the approved requisition. Only rates, terms and dates can change here.")
    if len({i.product_id for i in d.items}) != len(d.items):
        fail("List each product once.")
    good_supplier(ctx, d.supplier_id), ctx.get(W, d.warehouse_id)
    for k, v in d.model_dump(exclude={"items"}).items():
        setattr(o, k, v)
    o.items = [I(product_id=i.product_id, qty=i.qty, unit_price=i.unit_price, discount_pct=i.discount_pct, tax_rate=ctx.get(P, i.product_id).tax_rate if i.tax_rate is None else i.tax_rate, requisition_item_id=asked.get(i.product_id, (0, None))[1] if o.requisition_id else None) for i in d.items]
    total_po(o)
    emit(ctx.db, ctx.cid, "po", id)
    return {"id": id}


def take_requisition(ctx, pr, wanted):
    """Mark requisition lines as ordered. Returns {product: first requisition line} for the order lines."""
    first = {}
    for i in pr.items:
        n = min(wanted.get(i.product_id, ZERO), i.qty - i.ordered)
        if n > 0:
            i.ordered += n
            wanted[i.product_id] -= n
            first.setdefault(i.product_id, i.id)
    set_status(ctx, pr, "ordered" if all(i.ordered >= i.qty for i in pr.items) else "approved")
    return first


@api.post("/requisitions/{id}/order")
def po_from_req(id: int, supplier_id: int = Body(), expected_on: date | None = Body(None), ctx: Ctx = need("po.edit")):
    """Direct order without an RFQ, at the supplier's agreed rates."""
    pr = ctx.get(PR, id, lock=True)
    expect(pr, "approved")
    s, X, items = good_supplier(ctx, supplier_id), m.SupplierProduct, {}
    rates = {x.product_id: x for x in ctx.db.scalars(select(X).where(X.supplier_id == supplier_id))}
    for i in pr.items:
        if i.qty > i.ordered:
            items[i.product_id] = items.get(i.product_id, ZERO) + i.qty - i.ordered
    missing = [ctx.db.get(P, p).name for p in items if p not in rates]
    if missing:
        fail(f"{s.name} has no agreed rate for {', '.join(missing)}. Add the rate or send an RFQ.")
    wait = max(rates[p].lead_days for p in items)
    o = O(company_id=ctx.cid, no=next_no(ctx, "PO"), supplier_id=supplier_id, requisition_id=id, warehouse_id=pr.warehouse_id, buyer_id=ctx.uid, order_on=date.today(), expected_on=expected_on or date.today() + timedelta(days=wait), payment_days=s.payment_days, status="draft", revision=0, freight=0, other_charges=0)
    first = take_requisition(ctx, pr, dict(items))
    o.items = [I(product_id=p, qty=n, unit_price=rates[p].rate, discount_pct=0, tax_rate=ctx.db.get(P, p).tax_rate, requisition_item_id=first.get(p)) for p, n in items.items()]
    total_po(o)
    return add_po(ctx, o)


@api.post("/rfqs/{id}/order")
def po_from_rfq(id: int, ctx: Ctx = need("po.edit")):
    r = own_rfq(ctx, id)
    expect(r, "approved")
    q = ctx.db.get(Q, r.selected_quote_id)
    if q.valid_until and q.valid_until < date.today():
        fail("The chosen quotation has expired. Ask the supplier to renew it.", 409)
    good_supplier(ctx, q.supplier_id)
    o = O(company_id=ctx.cid, no=next_no(ctx, "PO"), supplier_id=q.supplier_id, requisition_id=r.requisition_id, rfq_id=id, quotation_id=q.id, warehouse_id=r.warehouse_id, buyer_id=ctx.uid, order_on=date.today(), expected_on=date.today() + timedelta(days=q.delivery_days),
          payment_days=q.payment_days, freight=q.freight, other_charges=q.other_charges, terms=q.warranty, status="draft", revision=0)
    first = take_requisition(ctx, ctx.get(PR, r.requisition_id, lock=True), {i.product_id: i.qty for i in q.items}) if r.requisition_id else {}
    o.items = [I(product_id=i.product_id, qty=i.qty, unit_price=i.unit_price, discount_pct=i.discount_pct, tax_rate=i.tax_rate, requisition_item_id=first.get(i.product_id)) for i in q.items]
    total_po(o)
    set_status(ctx, r, "ordered", o.no)
    return add_po(ctx, o)


@api.post("/purchase-orders/{id}/submit")
def submit_po(id: int, reason: str | None = Body(None, embed=True, max_length=500), ctx: Ctx = need("po.edit")):
    """A rate that differs from the agreed one needs a written reason and an approval, whatever the order is worth."""
    o = own_po(ctx, id)
    expect(o, "draft")
    good_supplier(ctx, o.supplier_id)
    from .purchase_desk import rate_jumps
    jumps = rate_jumps(ctx, o)
    if (reason or "").strip():
        o.rate_reason = reason.strip()
    if jumps and not (o.rate_reason or "").strip():
        fail("Say why the rate differs. " + "; ".join(jumps), fields={"reason": "This is needed."})
    tell_rates(ctx, o, jumps, o.rate_reason)
    auto = submit(ctx, o, o.total, (f"Rate differs: {'; '.join(jumps)}. {o.rate_reason}" if jumps else f"Purchase order to {ctx.db.get(S, o.supplier_id).name}")[:300], always=bool(jumps))
    return {"message": "Approved and sent to the supplier." if auto else "Sent for approval."}


def tell_rates(ctx, o, jumps, reason):
    if jumps:
        notify(ctx, f"Rate deviation on {o.no}", f"{'; '.join(jumps)}. {reason}"[:500], f"/app/doc/po/{o.id}", "warn", users=[o.buyer_id], perm="purchase.dashboard", dedupe=f"rate:{o.id}:{o.revision}:{o.total}")


@decision("po")
def po_decided(ctx, o, ok, reason):
    if not ok:
        return set_status(ctx, o, "draft", f"Sent back: {reason}")
    s = ctx.db.get(S, o.supplier_id)
    set_status(ctx, o, "approved", reason)
    o.sent_at = now()
    some = any(i.received for i in o.items)
    set_status(ctx, o, "partially_received" if some else "sent", "Now visible in the supplier portal")
    word = f"revision {o.revision}" if o.revision else "a new order"
    notify(ctx, f"Purchase order {o.no}: {word}", f"Total {o.total:,.2f}. Please confirm.", f"/supplier/doc/po/{o.id}", supplier_id=s.id)
    email(ctx.db, ctx.cid, s.email, f"Purchase order {o.no} from {ctx.company.name}", f"Dear {s.contact or s.name},\n\n{ctx.company.name} has sent you {word}, {o.no}, for {o.total:,.2f}.\nPlease confirm it in the supplier portal.")
    notify(ctx, f"Goods expected on {o.no}", f"From {s.name}" + (f" by {o.expected_on:%d %b}" if o.expected_on else ""), "/app/inventory/receipts", perm="grn.approve", warehouse_id=o.warehouse_id)


@api.post("/purchase-orders/{id}/amend")
def amend_po(id: int, lines: list[dict] = Body(), reason: str = Body(min_length=3), expected_on: date | None = Body(None), ctx: Ctx = need("po.edit")):
    """Keep the old version, apply the change, and go through approval again."""
    o = own_po(ctx, id)
    expect(o, "sent", "clarification", "declined", "confirmed", "partially_received")
    if ctx.db.scalar(select(m.GoodsReceipt.id).where(m.GoodsReceipt.po_id == id, m.GoodsReceipt.status.in_(("draft", "inspected", "approved")))):
        fail("A goods receipt is open for this order. Finish it first.", 409)
    snap = {"total": plain(o.total), "expected_on": plain(o.expected_on), "items": [{"product_id": i.product_id, "qty": plain(i.qty), "unit_price": plain(i.unit_price)} for i in o.items]}
    new, changed = {int(l["id"]): l for l in lines}, set()
    for i in o.items:
        l = new.get(i.id)
        if not l:
            continue
        n, price = D(str(l.get("qty", i.qty))), D(str(l.get("unit_price", i.unit_price)))
        if n < max(i.received, i.invoiced) or n <= 0 or price <= 0:
            fail("A quantity cannot go below what was already received or invoiced.")
        if price != i.unit_price and (i.received or i.invoiced):
            fail("The rate cannot change after goods were received.")
        if i.requisition_item_id:
            ri = ctx.db.get(PRI, i.requisition_item_id)
            ri.ordered = max(ri.ordered + n - i.qty, ZERO)
        if price != i.unit_price:
            changed.add(i.id)
        i.qty, i.unit_price, i.confirmed_qty = n, price, None
    ctx.db.add(m.PurchaseOrderRevision(company_id=ctx.cid, po_id=id, revision=o.revision, reason=reason, snapshot=snap))
    o.revision += 1
    o.expected_on, o.promised_on, o.confirmed_at = expected_on or o.expected_on, None, None
    total_po(o)
    ctx.db.flush()
    from .purchase_desk import rate_jumps
    jumps = rate_jumps(ctx, o, changed)
    if jumps:
        o.rate_reason = reason[:500]
        tell_rates(ctx, o, jumps, reason)
    auto = submit(ctx, o, o.total, f"Revision {o.revision}: {reason}"[:300], always=bool(jumps))
    return {"message": "Changed and sent to the supplier." if auto else "The change is waiting for approval."}


@api.post("/purchase-orders/{id}/cancel")
def cancel_po(id: int, reason: str = Body(embed=True, min_length=3), ctx: Ctx = need("po.edit")):
    o = own_po(ctx, id)
    cancel_check(ctx, o)
    if o.status in SEEN_BY_SUPPLIER and not ctx.boss:
        from .controls import ask_cancel
        x, done = ask_cancel(ctx, o, reason)
        if not done:
            return {"message": f"{x.no} was sent for approval. The order stays open until it is approved."}
    else:
        cancel_now(ctx, o, reason)
    return {"message": "Order cancelled. The requisition can be ordered again." if o.requisition_id else "Order cancelled."}


SEEN_BY_SUPPLIER = ("sent", "clarification", "declined", "confirmed")


def cancel_check(ctx, o):
    id = o.id
    expect(o, "draft", "pending_approval", "approved", *SEEN_BY_SUPPLIER)
    if any(i.received for i in o.items) or ctx.db.scalar(select(m.GoodsReceipt.id).where(m.GoodsReceipt.po_id == id, m.GoodsReceipt.status != "cancelled")):
        fail("Goods have been received on this order. Close it instead.", 409)


def cancel_now(ctx, o, reason):
    cancel_check(ctx, o)
    told = o.status in SEEN_BY_SUPPLIER
    withdraw_approvals(ctx, o, reason)
    o.cancel_reason = reason
    set_status(ctx, o, "cancelled", reason)
    if o.requisition_id:
        pr = ctx.get(PR, o.requisition_id, lock=True)
        by = {i.product_id: i.qty for i in o.items}
        for i in pr.items:
            n = min(i.ordered, by.get(i.product_id, ZERO))
            i.ordered -= n
            by[i.product_id] = by.get(i.product_id, ZERO) - n
        set_status(ctx, pr, "approved", f"{o.no} cancelled")
    if told:
        notify(ctx, f"Purchase order {o.no} was cancelled", reason, f"/supplier/doc/po/{o.id}", "bad", supplier_id=o.supplier_id)


@api.post("/purchase-orders/{id}/close")
def close_po(id: int, reason: str = Body(embed=True, min_length=3), ctx: Ctx = need("po.edit")):
    o = own_po(ctx, id)
    expect(o, "partially_received", "fully_received")
    set_status(ctx, o, "closed", reason)
    notify(ctx, f"Purchase order {o.no} is closed", reason, f"/supplier/doc/po/{o.id}", supplier_id=o.supplier_id)
    return {"ok": True}


@api.get("/price-guide")
def price_guide(product_id: int, supplier_id: int | None = None, warehouse_id: int | None = None, ctx: Ctx = need("po.edit", "rfq.edit", "pr.edit")):
    """Facts shown beside a purchase line: stock, what is coming, and past rates."""
    db = ctx.db
    p = ctx.get(P, product_id)
    X = m.SupplierProduct
    from .purchase_desk import bought, guidance
    from .sales_api import price_for
    past = db.execute(select(O.order_on, O.no, S.name.label("supplier"), I.qty, (I.amount / I.qty).label("rate")).join(O, O.id == I.po_id).join(S, S.id == O.supplier_id).where(O.company_id == ctx.cid, I.product_id == product_id, O.status.not_in(("draft", "pending_approval", "cancelled"))).order_by(O.id.desc()).limit(8)).all()
    B, U = m.StockBalance, m.ReorderRule
    here = [B.warehouse_id == warehouse_id] if warehouse_id else []
    hand, held, worth = db.execute(select(func.coalesce(func.sum(B.on_hand), 0), func.coalesce(func.sum(B.reserved), 0), func.coalesce(func.sum(B.value), 0)).where(B.company_id == ctx.cid, B.product_id == p.id, *here)).one()
    rule = db.scalar(select(U).where(U.company_id == ctx.cid, U.product_id == p.id, U.warehouse_id == warehouse_id, U.active)) if warehouse_id else None
    need_now = next((x["suggested"] for x in stock.suggestions(ctx, warehouse_id) if x["product_id"] == p.id), ZERO) if rule else None
    return {"on_hand": hand, "reserved": held, "stock_value": worth, "min_stock": rule and rule.min_stock, "max_stock": rule and rule.max_stock, "reorder_level": rule and rule.reorder_level, "to_buy": need_now, "alert_pct": ctx.setting("rate_alert_pct"),
            "product_id": p.id, "sku": p.sku, "name": p.name, "tax_rate": p.tax_rate, "standard_cost": p.standard_cost, "free": stock.available(db, ctx.cid, [p.id], warehouse_id)[p.id], "incoming": stock.incoming(db, ctx.cid, [p.id], warehouse_id)[p.id], "unmet": stock.backlog(db, ctx.cid, [p.id], warehouse_id)[p.id],
            "agreed": db.scalar(select(X.rate).where(X.supplier_id == supplier_id, X.product_id == p.id)) if supplier_id else None, "history": [dict(x._mapping) for x in past], "guide": guidance(bought(ctx, [p.id])[p.id]), "sells": price_for(ctx, p, None, 1) or None}


@api.get("/deliveries")
def deliveries(q: ListQ = Depends(), ctx: Ctx = need("po.view", "grn.edit")):
    X = m.PurchaseDelivery
    return listing(ctx, q, "Shipments", [C("id", "", X.id, show=False), C("no", "Shipment", X.no), C("po_id", "", O.id, show=False), C("po", "Order", O.no), C("supplier", "Supplier", S.name), C("shipped_on", "Shipped", X.shipped_on, "date"), C("expected_on", "Expected", X.expected_on, "date"), C("transporter", "Transporter", X.transporter),
                   C("vehicle_no", "Vehicle", X.vehicle_no), C("tracking_no", "Tracking", X.tracking_no), C("status", "Status", X.status, "status")], J(X, (O, O.id == X.po_id), (S, S.id == X.supplier_id)), [X.company_id == ctx.cid, *ctx.in_wh(O.warehouse_id)], [X.no, O.no, S.name, X.tracking_no], {"status": X.status, "supplier_id": X.supplier_id}, X.expected_on)


# ---------------------------------------------------------------- supplier invoices and matching
class InvLine(BaseModel):
    po_item_id: int
    qty: Decimal = Field(gt=0)
    unit_price: Decimal = Field(gt=0)
    tax_amount: Decimal = Field(Decimal(0), ge=0)


class InvIn(BaseModel):
    po_id: int
    invoice_no: str = Field(min_length=1, max_length=60)
    invoice_on: date
    charges: Decimal = Field(Decimal(0), ge=0)
    items: list[InvLine] = Field(min_length=1)


@api.get("/supplier-invoices")
def supplier_invoices(q: ListQ = Depends(), ctx: Ctx = need("pinvoice.view", "accounts.view")):
    return listing(ctx, q, "Supplier invoices", [C("id", "", V.id, show=False), C("no", "Record", V.no, "doc:supplier_invoice"), C("invoice_no", "Supplier's number", V.invoice_no), C("supplier", "Supplier", S.name), C("po", "Order", O.no), C("invoice_on", "Date", V.invoice_on, "date"), C("due_on", "Due", V.due_on, "date"),
                   C("total", "Total", V.total, "money", total=True), C("balance", "Unpaid", V.total - V.paid - V.debited, "money", total=True), C("status", "Status", V.status, "status")], J(V, (S, S.id == V.supplier_id), (O, O.id == V.po_id)), [V.company_id == ctx.cid, *mine(ctx, O.buyer_id)], [V.no, V.invoice_no, S.name, O.no],
                   {"status": V.status, "supplier_id": V.supplier_id, "overdue": lambda v: and_(V.status.in_(("posted", "part_paid")), V.due_on < date.today()), "due_by": lambda v: V.due_on <= on_day(v)}, V.invoice_on)


def match(ctx, v):
    """PO against goods received against invoice. Every difference is written down; none is waved through."""
    db, M, GI, G = ctx.db, m.InvoiceMatch, m.GoodsReceiptItem, m.GoodsReceipt
    po = db.get(O, v.po_id)
    by, price_tol, amt_tol = {i.id: i for i in po.items}, D(str(ctx.setting("match_price_pct"))), D(str(ctx.setting("match_tax_amount")))
    db.query(M).filter(M.invoice_id == v.id).delete()
    dead = ("rejected",)
    L, checks = m.SupplierInvoiceItem, []
    for i in v.items:
        line = by[i.po_item_id]
        got = db.scalar(select(func.coalesce(func.sum(GI.accepted - GI.returned), 0)).join(G, G.id == GI.grn_id).where(GI.po_item_id == line.id, G.status == "posted"))
        before = db.scalar(select(func.coalesce(func.sum(L.qty), 0)).join(V, V.id == L.invoice_id).where(L.po_item_id == line.id, V.id != v.id, V.status.not_in(dead)))
        net = line.amount / line.qty
        checks += [("quantity", i.product_id, got - before, i.qty, i.qty <= got - before), ("price", i.product_id, r2(net), i.unit_price, abs(i.unit_price - net) <= net * price_tol / 100),
                   ("tax", i.product_id, r2(i.amount * line.tax_rate / 100), i.tax_amount, abs(i.tax_amount - r2(i.amount * line.tax_rate / 100)) <= amt_tol)]
    used = db.scalar(select(func.coalesce(func.sum(V.charges), 0)).where(V.po_id == po.id, V.id != v.id, V.status.not_in(dead)))
    checks.append(("charges", None, po.freight + po.other_charges - used, v.charges, v.charges <= po.freight + po.other_charges - used + amt_tol))
    for c, p, want, have, ok in checks:
        db.add(M(company_id=ctx.cid, invoice_id=v.id, check=c, product_id=p, expected=want, actual=have, ok=ok))
    good = all(c[4] for c in checks)
    set_status(ctx, v, "matched" if good else "mismatch", None if good else f"{sum(1 for c in checks if not c[4])} difference(s)")
    return good


def submit_invoice(ctx, supplier_id, d):
    po = ctx.get(O, d.po_id, lock=True)
    if po.supplier_id != supplier_id:
        fail("Not found", 404)
    if po.status in ("draft", "pending_approval", "approved", "cancelled"):
        fail("This order cannot be invoiced yet.", 409)
    if d.invoice_on > date.today():
        fail("The invoice date is in the future.")
    key = re.sub(r"[^A-Z0-9]", "", d.invoice_no.upper()) or fail("Enter the invoice number.")
    if dup := ctx.db.scalar(select(V).where(V.company_id == ctx.cid, V.supplier_id == supplier_id, V.invoice_key == key)):
        fail(f"Invoice {dup.invoice_no} was already submitted ({dup.no}).", 409)
    by = {i.id: i for i in po.items}
    if len({i.po_item_id for i in d.items}) != len(d.items) or any(i.po_item_id not in by for i in d.items):
        fail("The invoice lines do not match this order.")
    v = V(company_id=ctx.cid, no=next_no(ctx, "SI"), supplier_id=supplier_id, po_id=po.id, invoice_no=d.invoice_no.strip(), invoice_key=key, invoice_on=d.invoice_on, due_on=d.invoice_on + timedelta(days=po.payment_days), charges=d.charges, status="submitted")
    v.items = [m.SupplierInvoiceItem(po_item_id=i.po_item_id, product_id=by[i.po_item_id].product_id, qty=i.qty, unit_price=i.unit_price, amount=r2(i.qty * i.unit_price), tax_amount=i.tax_amount) for i in d.items]
    v.subtotal, v.tax = sum((i.amount for i in v.items), ZERO), sum((i.tax_amount for i in v.items), ZERO)
    v.total = v.subtotal + v.tax + v.charges
    ctx.db.add(v)
    set_status(ctx, v, "submitted")
    ok = match(ctx, v)
    s = ctx.db.get(S, supplier_id)
    notify(ctx, f"Invoice {v.invoice_no} from {s.name}", "It matches the order and the goods received." if ok else "It does not match. Please review.", f"/app/doc/supplier_invoice/{v.id}", "good" if ok else "warn", users=[po.buyer_id], perm="payment.post")
    if not ok:
        notify(ctx, f"Mismatch on invoice {v.invoice_no}", f"{s.name}, order {po.no}. Compare the order, the receipt and the invoice.", f"/app/doc/supplier_invoice/{v.id}", "warn", perm="purchase.dashboard")
    return v


@api.post("/supplier-invoices")
def create_invoice(d: InvIn, ctx: Ctx = need("pinvoice.match")):
    """Enter an invoice that arrived on paper or by e-mail."""
    v = submit_invoice(ctx, ctx.get(O, d.po_id).supplier_id, d)
    return {"id": v.id, "open": f"/app/doc/supplier_invoice/{v.id}"}


@api.get("/purchase-orders/{id}/invoiceable")
def invoiceable(id: int, ctx: Ctx = need("pinvoice.match", "portal.use")):
    o = ctx.get(O, id)
    if ctx.supplier_id and o.supplier_id != ctx.supplier_id:
        fail("Not found", 404)
    L, GI, G, out = m.SupplierInvoiceItem, m.GoodsReceiptItem, m.GoodsReceipt, []
    for i in o.items:
        got = ctx.db.scalar(select(func.coalesce(func.sum(GI.accepted - GI.returned), 0)).join(G, G.id == GI.grn_id).where(GI.po_item_id == i.id, G.status == "posted"))
        used = ctx.db.scalar(select(func.coalesce(func.sum(L.qty), 0)).join(V, V.id == L.invoice_id).where(L.po_item_id == i.id, V.status != "rejected"))
        p = ctx.db.get(P, i.product_id)
        out.append(dict(po_item_id=i.id, sku=p.sku, name=p.name, ordered=i.qty, received=got, invoiced=used, open=max(got - used, ZERO), unit_price=r2(i.amount / i.qty), tax_rate=i.tax_rate))
    spent = ctx.db.scalar(select(func.coalesce(func.sum(V.charges), 0)).where(V.po_id == id, V.status != "rejected"))
    return {"po_id": id, "no": o.no, "charges": max(o.freight + o.other_charges - spent, ZERO), "lines": out}


def rematch_open(ctx, po_id):
    for v in ctx.db.scalars(select(V).where(V.po_id == po_id, V.status.in_(("submitted", "mismatch"))).with_for_update()).all():
        match(ctx, v)


@api.post("/supplier-invoices/{id}/match")
def rematch(id: int, ctx: Ctx = need("pinvoice.match")):
    v = ctx.get(V, id, lock=True)
    expect(v, "submitted", "matched", "mismatch")
    return {"message": "Everything matches." if match(ctx, v) else "Some checks still differ."}


@api.post("/supplier-invoices/{id}/verify")
def verify(id: int, reason: str | None = Body(None, embed=True), ctx: Ctx = need("pinvoice.match")):
    """Hand the invoice to Accounts. A mismatch needs a manager and a written reason."""
    v = ctx.get(V, id, lock=True)
    expect(v, "matched", "mismatch")
    good = match(ctx, v)
    if not good:
        ctx.require("supplier.edit")
        if not (reason or "").strip():
            fail("Say why the difference is acceptable.")
    v.decided_by, v.resolve_reason = ctx.uid, reason
    for i in v.items:
        ctx.db.get(I, i.po_item_id).invoiced += i.qty
    set_status(ctx, v, "verified", reason)
    notify(ctx, f"Post invoice {v.invoice_no}", f"{v.total:,.2f}, verified by {ctx.user.name}", f"/app/doc/supplier_invoice/{v.id}", perm="payment.post")
    notify(ctx, f"Invoice {v.invoice_no} verified", "It is now with Accounts.", f"/supplier/doc/supplier_invoice/{v.id}", "good", supplier_id=v.supplier_id)
    return {"message": "Verified and passed to Accounts."}


@api.post("/supplier-invoices/{id}/refuse")
def refuse(id: int, reason: str = Body(embed=True, min_length=3), ctx: Ctx = need("pinvoice.match")):
    v = ctx.get(V, id, lock=True)
    expect(v, "submitted", "matched", "mismatch")
    v.resolve_reason, v.invoice_key = reason, f"{v.invoice_key[:48]}#R{v.id}"  # the supplier may send a corrected copy with the same number
    set_status(ctx, v, "rejected", reason)
    notify(ctx, f"Invoice {v.invoice_no} was returned", reason, f"/supplier/doc/supplier_invoice/{v.id}", "bad", supplier_id=v.supplier_id)
    return {"ok": True}


def post_supplier_invoice(ctx, v):
    expect(v, "verified")
    po, s = ctx.db.get(O, v.po_id), ctx.db.get(S, v.supplier_id)
    by = {i.id: i for i in po.items}
    clear = ZERO
    for i in v.items:
        line = by[i.po_item_id]
        rate = (line.amount / line.qty).quantize(D("0.0001"))
        clear += r2(i.qty * rate)
    var = v.subtotal - clear
    v.posted_at = now()
    set_status(ctx, v, "posted")
    journal(ctx, ("supplier_invoice", v.id, v.no), f"supplier_invoice:{v.id}", [(CLEAR, clear, 0, s.name), (IN_TAX, v.tax, 0, None), (FREIGHT, v.charges, 0, None), (VAR, max(var, ZERO), max(-var, ZERO), None), (AP, 0, v.total, s.name)], f"Supplier invoice {v.invoice_no}")
    notify(ctx, f"Invoice {v.invoice_no} accepted", f"Payment is due on {v.due_on:%d %b %Y}.", f"/supplier/doc/supplier_invoice/{v.id}", "good", supplier_id=v.supplier_id)


# ---------------------------------------------------------------- purchase returns
class PRetLine(BaseModel):
    grn_item_id: int
    good_qty: Decimal = Field(Decimal(0), ge=0)
    damaged_qty: Decimal = Field(Decimal(0), ge=0)


@api.get("/purchase-returns")
def purchase_returns(q: ListQ = Depends(), ctx: Ctx = need("preturn.edit", "po.view", "accounts.view", "dispatch.do", "grn.post")):
    R, G = m.PurchaseReturn, m.GoodsReceipt
    return listing(ctx, q, "Purchase returns", [C("id", "", R.id, show=False), C("no", "Return", R.no, "doc:purchase_return"), C("supplier", "Supplier", S.name), C("grn", "Receipt", G.no), C("kind", "Reason", R.kind, "status"), C("reason", "Details", R.reason), C("debit_note_no", "Debit note", R.debit_note_no), C("amount", "Value", R.amount, "money", total=True), C("status", "Status", R.status, "status")],
                   J(R, (S, S.id == R.supplier_id), (G, G.id == R.grn_id)), [R.company_id == ctx.cid], [R.no, S.name, G.no], {"status": R.status, "supplier_id": R.supplier_id, "buyer_id": lambda v: R.po_id.in_(select(O.id).where(O.buyer_id == int(v)))}, R.dispatched_at)


@api.post("/grns/{id}/return")
def create_return(id: int, kind: Literal["damaged", "wrong_item", "short_supply", "quality", "excess"] = Body(), reason: str = Body(min_length=3), lines: list[PRetLine] = Body(), ctx: Ctx = need("preturn.edit")):
    g = ctx.get(m.GoodsReceipt, id, lock=True)
    expect(g, "posted")
    R, X = m.PurchaseReturn, m.PurchaseReturnItem
    by, r = {i.id: i for i in g.items}, R(company_id=ctx.cid, no=next_no(ctx, "RT"), grn_id=id, po_id=g.po_id, supplier_id=g.supplier_id, warehouse_id=g.warehouse_id, kind=kind, reason=reason, status="draft")
    for l in lines:
        i = by.get(l.grn_item_id) or fail("A line does not belong to this receipt.")
        for bucket, n, have in (("good", l.good_qty, i.accepted), ("damaged", l.damaged_qty, i.damaged)):
            if not n:
                continue
            before = ctx.db.scalar(select(func.coalesce(func.sum(X.qty), 0)).join(R, R.id == X.return_id).where(X.grn_item_id == i.id, X.bucket == bucket, R.status.not_in(("rejected", "cancelled"))))
            if before + n > have:
                fail(f"Only {(have - before).normalize():f} {bucket} units can be returned on a line.", 409)
            amount = r2(n * i.unit_cost) if bucket == "good" else ZERO  # damaged goods were never accepted, so nothing is owed for them
            r.items.append(X(grn_item_id=i.id, product_id=i.product_id, bucket=bucket, qty=n, amount=amount, tax_amount=ZERO))
    if not r.items:
        fail("Enter what is going back.")
    r.amount = sum((i.amount for i in r.items), ZERO)
    ctx.db.add(r)
    ctx.db.flush()
    submit(ctx, r, r.amount, f"Return to supplier: {reason}"[:300])
    return {"id": r.id, "open": f"/app/doc/purchase_return/{r.id}"}


@decision("purchase_return")
def return_decided(ctx, r, ok, reason):
    set_status(ctx, r, "approved" if ok else "rejected", reason)
    if ok:
        notify(ctx, f"Send back {r.no}", r.reason, f"/app/doc/purchase_return/{r.id}", perm="dispatch.do", warehouse_id=r.warehouse_id)


@api.post("/purchase-returns/{id}/send")
def send_return(id: int, ctx: Ctx = need("dispatch.do", "grn.post")):
    r = ctx.get(m.PurchaseReturn, id, lock=True)
    ctx.check_wh(r.warehouse_id)
    expect(r, "approved")
    db, ref, out, owed, tax, uninvoiced = ctx.db, ("purchase_return", r.id, r.no), ZERO, ZERO, ZERO, ZERO
    inv = db.scalar(select(V).where(V.po_id == r.po_id, V.status.in_(("posted", "part_paid"))).order_by(V.id.desc()).with_for_update())
    for i in sorted(r.items, key=lambda i: i.product_id):
        v = stock.move(ctx, warehouse_id=r.warehouse_id, product_id=i.product_id, qty=-i.qty, kind="supplier_return", ref=ref, key=f"purchase-return:{i.id}", bucket=i.bucket, unit_cost=0 if i.bucket == "damaged" else None, reason=r.reason)
        if i.bucket != "good":
            continue
        out += v
        gi = db.get(m.GoodsReceiptItem, i.grn_item_id)
        gi.returned += i.qty
        line = db.get(I, gi.po_item_id)
        if inv and any(x.po_item_id == line.id for x in inv.items):
            i.tax_amount = r2(i.amount * line.tax_rate / 100)
            owed, tax = owed + i.amount, tax + i.tax_amount
        else:
            uninvoiced += i.amount
    debit = owed + tax
    if inv and debit > inv.total - inv.paid - inv.debited:
        fail("The invoice for these goods is already paid. Accounts must agree a refund with the supplier first.", 409)
    if inv and debit:
        inv.debited += debit
        if inv.total - inv.paid - inv.debited == 0:
            set_status(ctx, inv, "paid", f"Settled by {r.no}")
    s = db.get(S, r.supplier_id)
    r.amount, r.dispatched_at, r.debit_note_no = owed + uninvoiced + tax, now(), next_no(ctx, "DN")
    var = owed + uninvoiced - out
    journal(ctx, ref, f"purchase_return:{r.id}", [(AP, debit, 0, s.name), (CLEAR, uninvoiced, 0, s.name), (INV, 0, out, None), (IN_TAX, 0, tax, None), (VAR, max(-var, ZERO), max(var, ZERO), None)], f"Debit note {r.debit_note_no}")
    set_status(ctx, r, "sent", r.debit_note_no)
    notify(ctx, f"Goods returned: {r.no}", f"{r.reason}. Debit note {r.debit_note_no}.", f"/supplier/doc/purchase_return/{r.id}", "warn", supplier_id=r.supplier_id)
    return {"message": f"Sent. Debit note {r.debit_note_no} was created."}
