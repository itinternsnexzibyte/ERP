"""Double-entry postings, sales invoices, credit position."""
from datetime import date, timedelta

from sqlalchemy import case, func, select

from . import models as m
from .core import D, ZERO, emit, fail, fiscal, next_no, r2

AR, AP, INV, CLEAR, SALES, OUT_TAX, IN_TAX, COGS, ADJ, BANK, DISC, RET, VAR, FREIGHT = (
    "Receivables", "Payables", "Inventory", "Goods received, not invoiced", "Sales", "Output GST", "Input GST", "Cost of goods sold",
    "Stock adjustments", "Bank", "Cash discount", "Sales returns", "Purchase variance", "Freight inward")


def journal(ctx, ref, key, rows, memo="", on=None):
    """rows: (account, debit, credit, party). Must balance. The key makes a repeat posting fail."""
    rows = [(a, r2(d), r2(c), p) for a, d, c, p in rows if r2(d) or r2(c)]
    rows = [(a, d - min(d, c), c - min(d, c), p) for a, d, c, p in rows]
    rows = [(a, -c if c < 0 else d, -d if d < 0 else c, p) for a, d, c, p in rows]
    if not rows:
        return
    if sum(r[1] for r in rows) != sum(r[2] for r in rows):
        fail("The accounting entry does not balance. Nothing was posted.", 500)
    day, X = on or date.today(), m.Record
    if ctx.db.scalar(select(X.id).where(X.company_id == ctx.cid, X.kind == "period", X.status == "locked", X.on_date <= day, X.due_on >= day).limit(1)):
        fail(f"The books are locked for {day:%d %b %Y}.", 409)
    e = m.JournalEntry(company_id=ctx.cid, no=next_no(ctx, "JV"), entry_on=on or date.today(), memo=memo, ref_type=ref[0], ref_id=ref[1], ref_no=ref[2], key=key)
    e.lines = [m.JournalLine(account=a, debit=d, credit=c, party=p) for a, d, c, p in rows]
    ctx.db.add(e)
    ctx.db.flush()
    emit(ctx.db, ctx.cid, "journal", e.id)


SI = m.SalesInvoice
OWED = SI.total - SI.paid - SI.credited


def credit_state(ctx, customer):
    """Live credit position. Overdue is counted from the invoice date, as the client's 30-day rule says."""
    limit_days = int(ctx.setting("credit_block_days") or 0)
    cutoff = date.today() - timedelta(days=limit_days)
    owed, late, oldest = ctx.db.execute(select(func.coalesce(func.sum(OWED), 0), func.coalesce(func.sum(case((SI.invoice_on < cutoff, OWED), else_=0)), 0),
                                               func.min(SI.invoice_on)).where(SI.company_id == ctx.cid, SI.customer_id == customer.id, OWED > 0)).one()
    O = m.SalesOrder
    open_orders = ctx.db.scalar(select(func.coalesce(func.sum(O.total), 0)).where(O.company_id == ctx.cid, O.customer_id == customer.id,
                                O.status.in_(("confirmed", "processing")))) or ZERO
    late = late if limit_days else ZERO
    return {"outstanding": owed, "overdue": late, "oldest_days": (date.today() - oldest).days if oldest else 0, "limit": customer.credit_limit,
            "open_orders": open_orders, "available": customer.credit_limit - owed - open_orders if customer.credit_limit else None,
            "blocked": late > 0, "block_days": limit_days}


def make_invoice(ctx, order, pack, quantities, eway_no=None):
    """quantities: {order item id: quantity}. Tax splits by place of supply."""
    customer = ctx.db.get(m.Customer, order.customer_id)
    inv = SI(company_id=ctx.cid, no=next_no(ctx, "INV"), order_id=order.id, pack_id=pack.id, customer_id=customer.id, owner_id=order.owner_id,
             invoice_on=date.today(), due_on=date.today() + timedelta(days=customer.payment_days), eway_no=eway_no)
    sub = tax = ZERO
    for i in order.items:
        q = quantities.get(i.id, ZERO)
        if not q:
            continue
        if i.invoiced + q > i.qty:
            fail("This would invoice more than was ordered.", 409)
        amount = r2(i.amount * q / i.qty)
        t = r2(amount * i.tax_rate / 100)
        inv.items.append(m.SalesInvoiceItem(order_item_id=i.id, product_id=i.product_id, qty=q, unit_price=i.unit_price, discount_pct=i.discount_pct,
                                            tax_rate=i.tax_rate, amount=amount, tax_amount=t))
        i.invoiced += q
        sub, tax = sub + amount, tax + t
    if not inv.items:
        fail("There is nothing to invoice.")
    inv.subtotal, inv.total = sub, sub + tax
    inv.cgst = inv.sgst = inv.igst = ZERO
    if customer.state_code == ctx.company.state_code:
        inv.cgst = r2(tax / 2)
        inv.sgst = tax - inv.cgst
    else:
        inv.igst = tax
    ctx.db.add(inv)
    ctx.db.flush()
    journal(ctx, ("invoice", inv.id, inv.no), f"invoice:{inv.id}", [(AR, inv.total, 0, customer.name), (SALES, 0, sub, None), (OUT_TAX, 0, tax, None)], f"Sales invoice {inv.no}")
    emit(ctx.db, ctx.cid, "invoice", inv.id)
    from .flows import tell
    tell(ctx, "invoice", customer, inv.no, inv.total, inv.total)
    if ctx.setting("einvoice"):
        from .engine import make
        make(ctx, "einvoice", customer_id=customer.id, amount=inv.total, title=f"IRN for {inv.no}", dedupe_on=inv.id).invoice_id = inv.id
    return inv
