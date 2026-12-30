"""Changes that one person asks for and another decides: credit limits, credit releases, cancelled purchase orders and money collected in the field.
Also the merging of two customers, and the list of everything that waits for a decision outside the approval rules."""
from fastapi import APIRouter, Body
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import array
from sqlalchemy.exc import IntegrityError

from . import models as m
from .core import Ctx, D, emit, expect, fail, need, notify, set_status, submit
from .engine import R, find, make

api = APIRouter(tags=["Controls"])
LIVE = ("draft", "pending_approval")


def one_waiting(ctx, kind, what, **where):
    """Only one open request for the same thing."""
    if x := next(iter(find(ctx, kind, R.status.in_(LIVE), *[getattr(R, k) == v if hasattr(R, k) else R.data[k].astext == str(v) for k, v in where.items()], limit=1)), None):
        fail(f"{x.no} already asks for {what}. It has to be decided first.", 409)


def send(ctx, x, title, always=True):
    return submit(ctx, x, x.amount or 0, title[:300], always=always)


# ---------------------------------------------------------------- credit
def ask_credit(ctx, k, limit, days, why=None):
    """A new limit or new credit days wait for the approver. The old ones stay in use until then."""
    one_waiting(ctx, "credit_change", f"new credit terms for {k.name}", customer_id=k.id)
    x = make(ctx, "credit_change", customer_id=k.id, amount=limit, days=days, old_limit=k.credit_limit, old_days=k.payment_days, title=why or "Changed on the customer")
    done = send(ctx, x, f"{k.name}: credit limit {D(k.credit_limit):,.2f} to {D(limit):,.2f}, {k.payment_days} to {days} days")
    return None if done else x


def credit_apply(ctx, x, _):
    k = ctx.get(m.Customer, x.customer_id, lock=True)
    k.credit_limit, k.payment_days = x.amount, int(x.data["days"])
    emit(ctx.db, ctx.cid, "customer", k.id)
    notify(ctx, f"New credit terms for {k.name}", f"Limit {k.credit_limit:,.2f}, {k.payment_days} days", f"/app/sales/customers/{k.id}", "good", users=[k.owner_id])


class CreditIn(BaseModel):
    credit_limit: float = Field(ge=0)
    payment_days: int = Field(ge=0, le=365)
    reason: str = Field(min_length=3, max_length=300)


@api.post("/customers/{id}/credit")
def credit_request(id: int, d: CreditIn, ctx: Ctx = need("customer.edit", "accounts.view")):
    """Anyone who looks after the customer may ask. The approver decides."""
    k = ctx.get(m.Customer, id, lock=True)
    ctx.check_owner(k.owner_id, k.created_by)
    limit = D(str(d.credit_limit))
    if limit == k.credit_limit and d.payment_days == k.payment_days:
        fail("These are the terms the customer already has.")
    x = ask_credit(ctx, k, limit, d.payment_days, d.reason)
    return {"message": f"{x.no} was sent for approval. The present limit stays until then." if x else "The new credit terms are in use."}


@api.post("/orders/{id}/credit-release")
def release_request(id: int, reason: str = Body(embed=True, min_length=3, max_length=300), ctx: Ctx = need("order.edit", "order.confirm")):
    """A salesperson asks for an order that the credit rule stopped."""
    from .sales_api import credit_stop, own_order
    x = own_order(ctx, id)
    expect(x, "draft", "confirmed", "processing", "partially_dispatched")
    why = credit_stop(ctx, x, ctx.db.get(m.Customer, x.customer_id)) if x.status == "draft" else dispatch_stop(ctx, x)
    if not why:
        fail("No credit rule stops this order.")
    one_waiting(ctx, "credit_release", f"the release of {x.no}", order_id=x.id)
    r = make(ctx, "credit_release", customer_id=x.customer_id, amount=x.total, order_id=x.id, order_no=x.no, title=reason, why=why)
    done = send(ctx, r, f"Release {x.no} from the credit block: {reason}")
    return {"message": "The order is released." if done else f"{r.no} was sent for approval."}


def released(ctx, x):
    """The approved release of this order, as long as the order did not grow after it."""
    return next((r for r in find(ctx, "credit_release", R.status == "approved", R.data["order_id"].astext == str(x.id), order=R.id.desc()) if r.amount >= x.total), None)


def dispatch_stop(ctx, x):
    """Why a confirmed order may not leave: its customer is late, and nobody with the right to do so let this order go."""
    from .ledger import credit_state
    if not ctx.setting("credit_block_dispatch") or x.credit_override_by or released(ctx, x):
        return None
    k = ctx.db.get(m.Customer, x.customer_id)
    cr = credit_state(ctx, k)
    return f"{k.name} has {cr['overdue']:,.2f} older than {cr['block_days']} days. Collect it, or get a credit release for {x.no}." if cr["blocked"] else None


def release_told(ctx, r, _):
    r.data = {**r.data, "decided_by": ctx.uid}
    x = ctx.db.get(m.SalesOrder, int(r.data["order_id"]))
    notify(ctx, f"{x.no} is released from the credit block", "It can be confirmed now." if x.status == "draft" else "It can be dispatched now.", f"/app/doc/order/{x.id}", "good", users=[x.owner_id, r.created_by])


# ---------------------------------------------------------------- purchase order cancellation
def ask_cancel(ctx, o, reason):
    one_waiting(ctx, "po_cancel", f"the cancellation of {o.no}", po_id=o.id)
    x = make(ctx, "po_cancel", supplier_id=o.supplier_id, amount=o.total, po_id=o.id, po_no=o.no, title=reason)
    return x, send(ctx, x, f"Cancel {o.no}: {reason}")


def cancel_apply(ctx, x, _):
    from .purchase_api import cancel_now
    cancel_now(ctx, ctx.get(m.PurchaseOrder, int(x.data["po_id"]), lock=True), x.title)


# ---------------------------------------------------------------- money collected in the field
def field_new(ctx, x):
    ctx.require("collection.edit", "receipt.post")
    k = ctx.get(m.Customer, x.customer_id)
    ctx.check_owner(k.owner_id, k.created_by)
    if x.amount <= 0:
        fail("Enter the amount collected.")
    x.user_id = x.user_id or ctx.uid


def field_ready(ctx, x):
    A = m.Attachment
    if not ctx.db.scalar(select(A.id).where(A.company_id == ctx.cid, A.entity == "field_receipt", A.entity_id == x.id).limit(1)):
        fail("Add a photo of the cheque, the slip or the transfer under Files first.")
    return True


def field_post(ctx, x, _):
    """Accounts agrees that the money is there. Only now does a receipt exist."""
    from .accounts_api import ReceiptIn, create_receipt
    ctx.require("receipt.post")
    r = create_receipt(ReceiptIn(customer_id=x.customer_id, received_on=x.on_date, method=x.data["method"], reference=x.data["reference"], amount=x.amount, keep_rest=True), ctx)
    x.data = {**x.data, "receipt": ctx.db.get(m.Receipt, r["id"]).no}


# ---------------------------------------------------------------- two records of one customer
def holders(ctx):
    """Every column that points at a customer."""
    for t in m.Base.metadata.sorted_tables:
        for c in t.columns:
            if c.name != "merged_into_id" and any(f.column.table.name == "customers" for f in c.foreign_keys):
                yield t, c


def tally(ctx, id):
    out = {}
    for t, c in holders(ctx):
        if n := ctx.db.scalar(select(func.count()).select_from(t).where(c == id)):
            out[t.name.replace("_", " ").capitalize()] = n
    return out


def pair(ctx, id, into):
    if id == into:
        fail("Choose the other record of this customer.")
    if ctx.role.scope != "all":
        fail("Only a manager who sees every customer can merge two of them.", 403)
    a, b = ctx.get(m.Customer, min(id, into), lock=True), ctx.get(m.Customer, max(id, into), lock=True)
    old, keep = (a, b) if a.id == id else (b, a)
    if old.merged_into_id or keep.merged_into_id:
        fail("One of these was already merged into another customer.", 409)
    if old.gstin and keep.gstin and old.gstin != keep.gstin:
        fail("They have different GSTINs, so they are two registrations and stay apart.", 409)
    return old, keep


@api.get("/customers/{id}/merge/{into}")
def merge_look(id: int, into: int, ctx: Ctx = need("lead.assign")):
    old, keep = pair(ctx, id, into)
    return {"from": old.name, "into": keep.name, "moves": [dict(label=k, value=v) for k, v in sorted(tally(ctx, id).items())]}


@api.post("/customers/{id}/merge")
def merge(id: int, into_id: int = Body(), reason: str = Body(min_length=3, max_length=300), ctx: Ctx = need("lead.assign")):
    """Everything of this customer goes to the one that stays. The emptied record stays too, switched off, and points at it."""
    db = ctx.db
    old, keep = pair(ctx, id, into_id)
    moved = tally(ctx, id)
    try:
        with db.begin_nested():
            for t, c in holders(ctx):
                db.execute(update(t).where(c == id).values({c.name: into_id}))
    except IntegrityError:
        fail("Both records hold something that may exist only once, such as a special price or a target for the same days. Remove one of them first.", 409)
    for f in ("gstin", "pan", "phone", "email", "city", "category", "territory", "lat", "lng", "owner_id"):
        if getattr(keep, f) in (None, "") and getattr(old, f) not in (None, ""):
            setattr(keep, f, getattr(old, f))
    old.active, old.merged_into_id = False, keep.id
    old.notes = f"{old.notes or ''}\nMerged into {keep.code} by {ctx.user.name}: {reason}".strip()
    db.add(m.AuditLog(company_id=ctx.cid, user_id=ctx.uid, action="merge", entity="customers", entity_id=id, changes={"into": [None, keep.code], "reason": [None, reason], "moved": [None, moved]}))
    db.flush()
    db.expire_all()
    for i in (id, into_id):
        emit(db, ctx.cid, "customer", i)
    return {"message": f"{sum(moved.values())} records moved to {keep.name}.", "open": f"/app/sales/customers/{into_id}"}


# ---------------------------------------------------------------- decisions that belong to a desk, not to an approval rule
@api.get("/approvals/desk")
def desk(ctx: Ctx = need()):
    """What else waits for a decision this person may take. Each line opens the record where it is decided."""
    if ctx.supplier_id or ctx.profile.customer_id:
        fail("Not found", 404)
    db, C, U, out = ctx.db, ctx.cid, m.User, []

    def add(kind, label, perms, q, link):
        if ctx.can(*perms):
            for r in db.execute(q.limit(50)):
                out.append(dict(kind=kind, label=label, id=r.id, no=r.no, title=r.title, by=r.by, at=r.at, amount=getattr(r, "amount", None), link=link.format(id=r.id, sid=getattr(r, "sid", ""))))
    G, S, V, N, Q, A, K = m.SupplierChange, m.Supplier, m.SupplierInvoice, m.GoodsReceipt, m.GoodsReceiptItem, m.StockAudit, m.Customer
    bank = G.changes.has_any(array(["bank_name", "bank_account", "bank_ifsc"]))
    base = select(G.id, S.code.label("no"), S.name.label("title"), S.name.label("by"), G.created_at.label("at"), S.id.label("sid")).join(S, S.id == G.supplier_id).where(G.company_id == C, G.status == "pending").order_by(G.id)
    add("supplier_bank", "Supplier bank change", ("payment.post",), base.where(bank), "/app/purchase/suppliers/{sid}")
    add("supplier_profile", "Supplier details", ("supplier.edit",), base.where(~bank), "/app/purchase/suppliers/{sid}")
    add("invoice_mismatch", "Invoice mismatch", ("pinvoice.match",), select(V.id, V.no, func.concat(S.name, ": ", V.invoice_no).label("title"), S.name.label("by"), V.created_at.label("at"), V.total.label("amount")).join(S, S.id == V.supplier_id).where(V.company_id == C, V.status == "mismatch").order_by(V.id), "/app/doc/supplier_invoice/{id}")
    bad = select(func.coalesce(func.sum(Q.rejected + Q.damaged), 0)).where(Q.grn_id == N.id).correlate(N).scalar_subquery()
    grn = select(N.id, N.no, S.name.label("title"), U.name.label("by"), N.created_at.label("at")).join(S, S.id == N.supplier_id).outerjoin(U, U.id == N.created_by).where(N.company_id == C, N.status == "inspected", *ctx.in_wh(N.warehouse_id)).order_by(N.id)
    add("quality_rejection", "Quality rejection", ("grn.approve",), grn.where(bad > 0), "/app/doc/grn/{id}")
    add("grn", "Goods receipt", ("grn.approve",), grn.where(bad == 0), "/app/doc/grn/{id}")
    add("count", "Count variance", ("adjust.edit",), select(A.id, A.no, m.Warehouse.name.label("title"), U.name.label("by"), A.created_at.label("at")).join(m.Warehouse, m.Warehouse.id == A.warehouse_id).outerjoin(U, U.id == A.created_by).where(A.company_id == C, A.status == "review", *ctx.in_wh(A.warehouse_id)).order_by(A.id), "/app/doc/count/{id}")
    fix = select(R.id, R.no, func.concat(U.name, ", ", func.to_char(R.on_date, "DD Mon"), ": ", R.data["fix_why"].astext).label("title"), U.name.label("by"), R.updated_at.label("at")).join(U, U.id == R.user_id).where(R.company_id == C, R.kind == "attendance", func.coalesce(R.data["fix_in"].astext, R.data["fix_out"].astext).is_not(None)).order_by(R.id)
    if ctx.can("hr.approve"):
        add("attendance", "Attendance correction", ("hr.approve",), fix.where(R.user_id != ctx.uid), "/app/doc/attendance/{id}")
    else:
        P = m.EmployeeProfile
        led = select(P.user_id).where(P.company_id == C, P.manager_id == ctx.uid, P.active)
        for r in db.execute(fix.where(R.user_id.in_(led)).limit(50)):
            out.append(dict(kind="attendance", label="Attendance correction", id=r.id, no=r.no, title=r.title, by=r.by, at=r.at, amount=None, link=f"/app/doc/attendance/{r.id}"))
    add("dealer_payment", "Dealer payment", ("receipt.post",), select(R.id, R.no, K.name.label("title"), K.name.label("by"), R.created_at.label("at"), R.amount).join(K, K.id == R.customer_id).where(R.company_id == C, R.kind == "dealer_payment", R.status == "submitted").order_by(R.id), "/app/doc/dealer_payment/{id}")
    return {"items": out}
