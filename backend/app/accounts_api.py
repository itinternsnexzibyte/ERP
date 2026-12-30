"""Accounts desk: receipts, supplier payments, payables, journals. Records money that moved at the bank; it never moves money."""
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Body, Depends
from pydantic import BaseModel, Field
from sqlalchemy import case, func, select

from . import models as m
from .core import C, D, J, ZERO, Ctx, ListQ, emit, expect, fail, listing, need, next_no, notify, r2, set_status
from .ledger import AP, AR, DISC, INV, OWED, journal
from .books import ADVANCE, money_account
from .engine import make
from .flows import tell
from .purchase_api import post_supplier_invoice

api = APIRouter(tags=["Accounts"])
SI, V, K, S = m.SalesInvoice, m.SupplierInvoice, m.Customer, m.Supplier


@api.get("/invoices")
def invoices(q: ListQ = Depends(), ctx: Ctx = need("accounts.view", "order.view", "invoice.post")):
    O, X = m.SalesOrder, m.SalesInvoiceItem
    Z = m.InvoiceMessage
    said = select(func.nullif(func.count(), 0)).where(Z.invoice_id == SI.id).correlate(SI).scalar_subquery()
    pay = case((OWED <= 0, "paid"), (SI.paid + SI.credited > 0, "part_paid"), (SI.due_on < date.today(), "overdue"), else_="not_paid")
    sold = lambda w: select(X.id).where(X.invoice_id == SI.id, w).correlate(SI).exists()
    return listing(ctx, q, "Sales invoices", [C("id", "", SI.id, show=False), C("no", "Invoice", SI.no, "doc:invoice"), C("customer", "Customer", K.name), C("order", "Order", O.no), C("invoice_on", "Invoice date", SI.invoice_on, "date"), C("due_on", "Due date", SI.due_on, "due"), C("messages", "Messages", said, "talk"), C("subtotal", "Tax excluded", SI.subtotal, "money", total=True), C("total", "Total", SI.total, "money", total=True),
                   C("balance", "Balance", OWED, "money", total=True), C("payment", "Payment", pay, "status"), C("status", "Status", case((SI.status.in_(("part_paid", "paid")), "posted"), else_=SI.status), "status")], J(SI, (K, K.id == SI.customer_id), (O, O.id == SI.order_id)), [SI.company_id == ctx.cid, *ctx.mine(SI.owner_id)], [SI.no, K.name, O.no],
                   {"status": SI.status, "payment": lambda v: pay.in_(v.split(",")), "customer_id": SI.customer_id, "owner_id": SI.owner_id, "product_id": lambda v: sold(X.product_id == int(v)), "segment_id": lambda v: sold(X.product_id.in_(select(m.Product.id).where(m.Product.category_id == int(v)))), "unpaid": lambda v: OWED > 0, "past_credit": lambda v: (OWED > 0) & (SI.invoice_on < date.today() - timedelta(days=int(ctx.setting("credit_block_days") or 0))), "overdue": lambda v: (OWED > 0) & (SI.due_on < date.today())}, SI.invoice_on)


class Alloc(BaseModel):
    invoice_id: int
    amount: Decimal = Field(gt=0)


class ReceiptIn(BaseModel):
    customer_id: int
    received_on: date
    method: Literal["bank", "cash", "upi", "card", "cheque"] = "bank"
    reference: str | None = None
    amount: Decimal = Field(gt=0)
    discount: Decimal = Field(Decimal(0), ge=0)
    account: str | None = None  # the cash or bank account it went into
    keep_rest: bool = False  # hold what is not owed as an advance
    allocations: list[Alloc] = []


@api.get("/receipts")
def receipts(q: ListQ = Depends(), ctx: Ctx = need("accounts.view", "collection.view")):
    R = m.Receipt
    return listing(ctx, q, "Receipts", [C("id", "", R.id, show=False), C("no", "Receipt", R.no), C("received_on", "Date", R.received_on, "date"), C("customer", "Customer", K.name), C("method", "Method", R.method, "status"), C("reference", "Reference", R.reference), C("discount", "Cash discount", R.discount, "money", total=True), C("amount", "Amount", R.amount, "money", total=True)],
                   J(R, (K, K.id == R.customer_id)), [R.company_id == ctx.cid, *ctx.mine(K.owner_id)], [R.no, K.name, R.reference], {"customer_id": R.customer_id}, R.received_on)


@api.post("/receipts")
def create_receipt(d: ReceiptIn, ctx: Ctx = need("receipt.post")):
    """Post money received and settle invoices, oldest first unless allocations are given."""
    k = ctx.get(K, d.customer_id, lock=True)
    if d.received_on > date.today():
        fail("The receipt date is in the future.")
    X = m.Receipt
    if (ref := (d.reference or "").strip()) and (twin := ctx.db.scalar(select(X.no).where(X.company_id == ctx.cid, X.customer_id == k.id, func.lower(X.reference) == ref.lower(), X.amount == r2(d.amount), X.received_on == d.received_on, X.status == "posted").limit(1))):
        fail(f"{twin} already has this reference, amount and date.", 409)
    open_ = ctx.db.scalars(select(SI).where(SI.company_id == ctx.cid, SI.customer_id == k.id, OWED > 0).order_by(SI.invoice_on, SI.id).with_for_update().execution_options(populate_existing=True)).all()
    due = {i.id: i.total - i.paid - i.credited for i in open_}
    total, plan = r2(d.amount + d.discount), {}
    if d.allocations:
        for a in d.allocations:
            if a.invoice_id not in due or a.amount + plan.get(a.invoice_id, ZERO) > due[a.invoice_id]:
                fail("An amount is more than the invoice balance.")
            plan[a.invoice_id] = plan.get(a.invoice_id, ZERO) + a.amount
        if sum(plan.values()) != total:
            fail("The amounts set against invoices must add up to the receipt.")
    else:
        left = total
        for i in open_:
            if t := min(left, due[i.id]):
                plan[i.id] = t
                left -= t
        if left and not d.keep_rest:
            fail(f"This is {left:,.2f} more than {k.name} owes. Tick 'Keep the rest as an advance' if that is right.")
    if d.discount:
        days, pct = int(ctx.setting("cash_discount_days")), D(str(ctx.setting("cash_discount_pct")))
        base = sum((amount for i in open_ if (amount := plan.get(i.id, ZERO)) and (d.received_on - i.invoice_on).days <= days), ZERO)
        if d.discount > r2(base * pct / 100):
            fail(f"The cash discount can be at most {r2(base * pct / 100):,.2f}: {pct}% on invoices paid within {days} days.")
    r = m.Receipt(company_id=ctx.cid, no=next_no(ctx, "RC"), status="posted", **d.model_dump(exclude={"allocations", "account", "keep_rest"}))
    rest = total - sum(plan.values(), ZERO)
    r.allocations = [m.ReceiptAllocation(invoice_id=i, amount=a) for i, a in plan.items()]
    ctx.db.add(r)
    ctx.db.flush()
    owners = set()
    for i in open_:
        if i.id in plan:
            i.paid += plan[i.id]
            owners.add(i.owner_id)
            set_status(ctx, i, "paid" if i.total == i.paid + i.credited else "part_paid", r.no)
    journal(ctx, ("receipt", r.id, r.no), f"receipt:{r.id}", [(money_account(ctx, d.account, d.method), d.amount, 0, None), (DISC, d.discount, 0, None), (AR, 0, total - rest, k.name), (ADVANCE, 0, rest, k.name)], f"Received from {k.name}", d.received_on)
    if rest:
        make(ctx, "advance", customer_id=k.id, on_date=d.received_on, amount=rest, left=rest, receipt_no=r.no)
    tell(ctx, "receipt", k, r.no, d.amount, rest - total)
    X = m.CollectionFollowup
    for x in ctx.db.scalars(select(X).where(X.customer_id == k.id, X.status == "open", X.company_id == ctx.cid)):
        if x.invoice_id is None or ctx.db.get(SI, x.invoice_id).status == "paid":
            x.status = "done"
    notify(ctx, f"Payment received from {k.name}", f"{d.amount:,.2f} on {r.no}", f"/app/sales/customers/{k.id}", "good", users=owners)
    emit(ctx.db, ctx.cid, "receipt", r.id)
    return {"id": r.id, "message": f"Receipt {r.no} posted against {len(plan)} invoice(s)."}


@api.post("/supplier-invoices/{id}/post")
def post_invoice(id: int, ctx: Ctx = need("payment.post")):
    v = ctx.get(V, id, lock=True)
    post_supplier_invoice(ctx, v)
    return {"message": "Posted to payables."}


@api.post("/supplier-invoices/{id}/pay")
def pay(id: int, amount: Decimal = Body(gt=0), paid_on: date = Body(), method: Literal["bank", "cheque", "upi", "cash"] = Body("bank"), reference: str = Body(min_length=2, max_length=80), account: str | None = Body(None), ctx: Ctx = need("payment.post")):
    """Record a payment already made through the bank."""
    v = ctx.get(V, id, lock=True)
    expect(v, "posted", "part_paid")
    if v.decided_by == ctx.uid and not ctx.boss:
        fail("The person who verified an invoice cannot also record its payment.", 403)
    Y = m.SupplierPayment
    if twin := ctx.db.scalar(select(Y.no).where(Y.company_id == ctx.cid, Y.supplier_id == v.supplier_id, Y.invoice_id == id, func.lower(Y.reference) == reference.strip().lower(), Y.amount == r2(amount), Y.paid_on == paid_on).limit(1)):
        fail(f"{twin} already has this reference, amount and date.", 409)
    left = v.total - v.paid - v.debited
    if r2(amount) > left:
        fail(f"Only {left:,.2f} is still owed.")
    if paid_on > date.today():
        fail("The payment date is in the future.")
    p = m.SupplierPayment(company_id=ctx.cid, no=next_no(ctx, "PY"), supplier_id=v.supplier_id, invoice_id=id, paid_on=paid_on, method=method, reference=reference, amount=r2(amount))
    ctx.db.add(p)
    ctx.db.flush()
    v.paid += p.amount
    set_status(ctx, v, "paid" if v.total == v.paid + v.debited else "part_paid", p.no)
    s = ctx.db.get(S, v.supplier_id)
    journal(ctx, ("payment", p.id, p.no), f"payment:{p.id}", [(AP, p.amount, 0, s.name), (money_account(ctx, account, method), 0, p.amount, None)], f"Paid {s.name}", paid_on)
    notify(ctx, f"Payment for invoice {v.invoice_no}", f"{p.amount:,.2f}, reference {reference}", "/supplier/payments", "good", supplier_id=v.supplier_id)
    notify(ctx, f"{s.name} was paid", f"{p.amount:,.2f} for {v.invoice_no}", f"/app/doc/supplier_invoice/{v.id}", "good", users=[ctx.db.get(m.PurchaseOrder, v.po_id).buyer_id])
    return {"message": f"Payment {p.no} recorded."}


@api.get("/payments/{id}/advice")
def payment_advice(id: int, ctx: Ctx = need("accounts.view", "pinvoice.view")):
    from .portal_api import advice_pdf
    return advice_pdf(ctx, ctx.get(m.SupplierPayment, id))


@api.get("/payments")
def payments(q: ListQ = Depends(), ctx: Ctx = need("accounts.view")):
    P = m.SupplierPayment
    return listing(ctx, q, "Supplier payments", [C("id", "", P.id, show=False), C("no", "Payment", P.no), C("paid_on", "Date", P.paid_on, "date"), C("supplier", "Supplier", S.name), C("invoice", "Invoice", V.invoice_no), C("method", "Method", P.method, "status"), C("reference", "Reference", P.reference), C("amount", "Amount", P.amount, "money", total=True)],
                   J(P, (S, S.id == P.supplier_id), (V, V.id == P.invoice_id)), [P.company_id == ctx.cid], [P.no, S.name, V.invoice_no, P.reference], {"supplier_id": P.supplier_id}, P.paid_on)


@api.get("/journals")
def journals(q: ListQ = Depends(), ctx: Ctx = need("accounts.view")):
    E, L = m.JournalEntry, m.JournalLine
    return listing(ctx, q, "Journal", [C("id", "", L.id, show=False), C("entry_on", "Date", E.entry_on, "date"), C("no", "Entry", E.no), C("account", "Account", L.account), C("party", "Party", L.party), C("memo", "Memo", E.memo), C("ref_no", "Source", E.ref_no), C("debit", "Debit", L.debit, "money", total=True), C("credit", "Credit", L.credit, "money", total=True)],
                   J(L, (E, E.id == L.entry_id)), [E.company_id == ctx.cid], [E.no, E.ref_no, L.account, L.party], {"account": L.account}, E.entry_on)


@api.get("/accounts/summary")
def summary(ctx: Ctx = need("accounts.view")):
    """Trial balance, and proof that the stock ledger agrees with the accounts."""
    db, E, L, T = ctx.db, m.JournalEntry, m.JournalLine, m.StockLedger
    tb = db.execute(select(L.account, func.sum(L.debit), func.sum(L.credit)).join(E, E.id == L.entry_id).where(E.company_id == ctx.cid).group_by(L.account).order_by(L.account)).all()
    stock_value = db.scalar(select(func.coalesce(func.sum(T.value), 0)).where(T.company_id == ctx.cid, T.bucket.in_(("good", "transit"))))
    held = db.scalar(select(func.coalesce(func.sum(m.StockBalance.value), 0)).where(m.StockBalance.company_id == ctx.cid))
    transit = db.scalar(select(func.coalesce(func.sum(T.value), 0)).where(T.company_id == ctx.cid, T.bucket == "transit"))
    book = next((a - b for n, a, b in tb if n == INV), ZERO)
    recv = db.scalar(select(func.coalesce(func.sum(OWED), 0)).where(SI.company_id == ctx.cid))
    pay_ = db.scalar(select(func.coalesce(func.sum(V.total - V.paid - V.debited), 0)).where(V.company_id == ctx.cid, V.status.in_(("posted", "part_paid", "paid"))))
    ar, ap = (next((a - b for n, a, b in tb if n == x), ZERO) for x in (AR, AP))
    return {"trial": [dict(account=n, debit=max(a - b, ZERO), credit=max(b - a, ZERO)) for n, a, b in tb],
            "checks": [dict(label="Stock balances and stock ledger", a=held + transit, b=stock_value, ok=abs(held + transit - stock_value) < 1), dict(label="Stock ledger and Inventory account", a=stock_value, b=book, ok=abs(stock_value - book) < 1),
                       dict(label="Unpaid sales invoices and Receivables account", a=recv, b=ar, ok=abs(recv - ar) < 1), dict(label="Unpaid supplier invoices and Payables account", a=pay_, b=-ap, ok=abs(pay_ + ap) < 1)]}
