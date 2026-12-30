"""After the goods are packed and invoiced, one of two ways:

- pays first: the payment is confirmed, one e-mail confirms the order and brings the invoice, and then the goods may leave;
- buys on credit (a credit limit is set on the customer): the invoice is mailed at once, the goods leave, and the money comes by the due date.

An e-mail never holds up a posting. Without an address, or before outgoing e-mail is set up, the payment is confirmed and the screen says that nothing was mailed."""
import html
from datetime import date
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Body
from sqlalchemy import select

from . import models as m, shared
from .core import ON_STATUS, Ctx, email, fail, need, notify
from .db import settings
from .quote_mail import can_mail
from .quote_pdf import inr

api = APIRouter(tags=["Invoices"])
I = m.SalesInvoice


def pays_first(ctx, k):
    return bool(ctx.setting("paid_before_dispatch")) and not (k.credit_limit > 0 and k.payment_days > 0)


def owed(i):
    return i.total - i.paid - i.credited


def invoice_file(ctx, x, qr=None):
    from .invoice_pdf import invoice_pdf
    from .invoices import page
    return invoice_pdf(ctx.company, page(ctx, x), qr, x.irn)


def send(ctx, x, subject, lines, **more):
    k, seller, us = ctx.db.get(m.Customer, x.customer_id), ctx.db.get(m.User, x.owner_id), ctx.company.name
    if not can_mail(k.email):
        return False
    said, e = [f"Dear {k.name},", *lines, "For any question, reply to this e-mail."], html.escape
    page = "".join(f"<p>{e(v)}</p>" for v in said)
    email(ctx.db, ctx.cid, k.email.strip(), f"{subject} from {us}", "\n\n".join([*said, f"{seller.name}\n{us}"]),
          html=f'<div style="font-family:Arial,Helvetica,sans-serif;font-size:16px;line-height:1.55;color:#2a1f25;max-width:560px">{page}<p>{e(seller.name)}<br>{e(us)}</p></div>',
          reply_to=None if seller.email.lower() in shared.ADDRESSES else seller.email, tell_id=x.owner_id, **more)
    return True


def mail_invoice(ctx, x):
    o = ctx.db.get(m.SalesOrder, x.order_id) if x.order_id else None
    what = "Debit note" if x.kind == "debit_note" else "Invoice"
    left, due = owed(x), f" Please pay by {x.due_on:%d %b %Y} and write {x.no} with your payment." if x.due_on else ""
    ask = [f"To pay: Rs. {inr(left)}.{due}"] if left > 0 else ["It is already paid. Thank you."]
    return send(ctx, x, f"{what} {x.no}", [f"{what} {x.no} for Rs. {inr(x.total)}{f', for your order {o.no},' if o else ''} is attached.", *ask, *(["We confirm your order as soon as the payment has reached us."] if o and left > 0 and pays_first(ctx, ctx.db.get(m.Customer, x.customer_id)) else [])],
                file_name=f"{x.no.replace('/', '-')}.pdf", file=invoice_file(ctx, x), link=f"/app/doc/invoice/{x.id}")


def after_posting(ctx, x):
    """What the person who posted the invoice reads."""
    k = ctx.db.get(m.Customer, x.customer_id)
    if pays_first(ctx, k):
        return "Waiting for the payment. The customer gets the invoice by e-mail once it is confirmed."
    if ctx.setting("einvoice") and not x.irn:
        return "Record the e-invoice number, then e-mail it to the customer."
    return f"It is on its way to {k.email}." if mail_invoice(ctx, x) else not_mailed()


def not_mailed():
    return "The invoice was not e-mailed: " + ("the customer has no working e-mail address." if settings.mail_ready else "outgoing e-mail is not set up yet.")


def pay_state(ctx, order_id):
    """(invoices of this order, what is still to be paid on them)"""
    got = ctx.db.scalars(select(I).where(I.company_id == ctx.cid, I.order_id == order_id).order_by(I.id)).all()
    return got, sum((owed(i) for i in got), Decimal(0))


def paid(ctx, kind, x, to):
    """The last rupee of an invoice arrived, whichever way it was recorded: the order behind it is confirmed."""
    if kind != "invoice" or to != "paid" or not x.order_id or not x.paid:
        return
    o, k = ctx.db.get(m.SalesOrder, x.order_id), ctx.db.get(m.Customer, x.customer_id)
    if not pays_first(ctx, k) or o.status == "cancelled" or pay_state(ctx, o.id)[1] > 0:
        return
    link = f"/app/doc/order/{o.id}"
    ready = x.irn or not ctx.setting("einvoice")  # an invoice that still lacks its government number is sent by hand later
    send(ctx, x, f"Order {o.no} is confirmed: invoice {x.no}", [f"Thank you. We have received your payment of Rs. {inr(x.paid)}.", f"Your order {o.no} is confirmed. " + (f"Invoice {x.no} is attached." if ready else f"Invoice {x.no} follows separately.")],
         link=f"/app/doc/invoice/{x.id}", **(dict(file_name=f"{x.no.replace('/', '-')}.pdf", file=invoice_file(ctx, x)) if ready else {}))
    notify(ctx, f"{o.no} is paid and confirmed", f"{k.name} paid {x.no}.", link, "good", users=[o.owner_id])
    pack = ctx.db.get(m.PackingRecord, x.pack_id) if x.pack_id else None
    if pack and pack.status == "packed":
        notify(ctx, f"{o.no} is paid: ready to dispatch", f"{k.name} paid {x.no}.", f"/app/doc/pack/{pack.id}", "good", perm="dispatch.do", warehouse_id=pack.warehouse_id)


ON_STATUS.append(paid)


@api.post("/invoices/{id}/mail")
def mail_again(id: int, to: str | None = Body(None, alias="email", embed=True), ctx: Ctx = need("invoice.post")):
    from .sales_api import need_mail
    x = ctx.get(I, id, lock=True)
    k = ctx.db.get(m.Customer, x.customer_id)
    need_mail(k, to)
    if not settings.mail_ready:
        fail("Outgoing e-mail is not set up yet. Download the PDF and send it yourself.", 409)
    if not mail_invoice(ctx, x):
        fail("Mail cannot be sent to this address. Enter the customer's own e-mail address.", 422, fields={"email": "Enter the customer's own address."})
    return {"message": f"On its way to {k.email}."}


@api.post("/invoices/{id}/paid")
def confirm_payment(id: int, amount: Decimal = Body(gt=0), received_on: date = Body(), method: Literal["bank", "cash", "upi", "card", "cheque"] = Body("bank"), reference: str | None = Body(None, max_length=80), ctx: Ctx = need("receipt.post")):
    """The money for this one invoice has arrived. It becomes an ordinary receipt."""
    from .accounts_api import Alloc, ReceiptIn, create_receipt
    x = ctx.get(I, id)
    got = create_receipt(ReceiptIn(customer_id=x.customer_id, received_on=received_on, method=method, reference=reference, amount=amount, allocations=[Alloc(invoice_id=id, amount=amount)]), ctx)
    ctx.db.refresh(x)
    o = ctx.db.get(m.SalesOrder, x.order_id) if x.order_id else None
    k = ctx.db.get(m.Customer, x.customer_id)
    done = o and pays_first(ctx, k) and o.status != "cancelled" and pay_state(ctx, o.id)[1] <= 0
    if done:
        mailed = f"The invoice is on its way to {k.email}." if can_mail(k.email) else not_mailed()
        if ctx.setting("einvoice") and not x.irn:
            mailed = "Record the e-invoice number, then e-mail the invoice."
    return {"message": f"Payment confirmed. Order {o.no} is confirmed. {mailed}" if done else "Payment confirmed." if owed(x) <= 0 else f"Payment confirmed. {owed(x):,.2f} is still to come."}
