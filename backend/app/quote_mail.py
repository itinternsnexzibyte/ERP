"""The quotation in the customer's mailbox: its PDF, and a page of their own where they confirm it.

The link holds a long random key. Whoever has the mail can read and confirm that one quotation, and nothing else.
Opening the link changes nothing, because mail programs open links by themselves. Only the button on the page confirms."""
import html
import secrets
from datetime import date

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select

from . import models as m, shared
from .core import build_ctx, email, fail, get_db, notify, now, set_status
from .db import settings
from .export import attach
from .quote_pdf import inr

api = APIRouter(tags=["Customer's quotation"])
Q = m.Quotation


def can_mail(address):
    return bool(settings.mail_ready and address and address.strip().lower() not in shared.ADDRESSES and not address.strip().lower().endswith(".invalid"))


def mail_quote(ctx, x):
    """Queue the mail. The same link stays valid when it is sent a second time."""
    from .docs_api import quotation_file
    k, seller, us = ctx.db.get(m.Customer, x.customer_id), ctx.db.get(m.User, x.owner_id), ctx.company.name
    if not can_mail(k.email):
        return False
    x.confirm_key = x.confirm_key or secrets.token_urlsafe(32)
    link = f"{settings.public_url.rstrip('/')}/quote/{x.confirm_key}"
    until, total = f"{x.valid_until:%d %b %Y}", f"Rs. {inr(x.total)}"
    text = f"Dear {k.name},\n\nThank you for your enquiry. Quotation {x.no} for {total} is attached. It is valid until {until}.\n\nTo confirm it, open this page and press Confirm:\n{link}\n\nFor any change, reply to this e-mail.\n\n{seller.name}\n{us}"
    e = html.escape
    page = f"""<div style="font-family:Arial,Helvetica,sans-serif;font-size:16px;line-height:1.55;color:#2a1f25;max-width:560px">
<p>Dear {e(k.name)},</p><p>Thank you for your enquiry. Quotation <b>{e(x.no)}</b> for <b>{total}</b> is attached. It is valid until {until}.</p>
<p style="margin:26px 0"><a href="{e(link)}" style="background:#7a4b57;color:#ffffff;text-decoration:none;font-weight:bold;padding:13px 24px;border-radius:10px;display:inline-block">View and confirm</a></p>
<p>For any change, reply to this e-mail.</p><p>{e(seller.name)}<br>{e(us)}</p></div>"""
    email(ctx.db, ctx.cid, k.email.strip(), f"Quotation {x.no} from {us}", text, html=page, reply_to=None if seller.email.lower() in shared.ADDRESSES else seller.email,
          file_name=f"{x.no.replace('/', '-')}.pdf", file=quotation_file(ctx, x), tell_id=x.owner_id, link=f"/app/doc/quotation/{x.id}")
    return True


def of_key(db, key, lock=False):
    q = select(Q).where(Q.confirm_key == key)
    return (db.scalar(q.with_for_update() if lock else q) if 20 <= len(key) <= 64 else None) or fail("This link is not valid. Ask us for a new one.", 404)


def state(x):
    if x.status in ("accepted", "converted"):
        return "confirmed"
    if x.status == "sent":
        return "open" if x.valid_until >= date.today() else "expired"
    return {"expired": "expired", "superseded": "replaced"}.get(x.status, "closed")


def slow(request, what, most):
    from .admin_api import limit
    limit(f"quote-{what}:{request.client.host if request.client else '?'}", most, 60)


@api.get("/quote/{key}")
def read(key: str, request: Request, db=Depends(get_db, scope="function")):
    slow(request, "read", 60)
    x = of_key(db, key)
    k, c = db.get(m.Customer, x.customer_id), db.get(m.Company, x.company_id)
    names = dict(db.execute(select(m.Product.id, m.Product.name).where(m.Product.id.in_([i.product_id for i in x.items]))).all())
    return dict(company=c.name, phone=c.phone, no=x.no, customer=k.name, on=x.quote_on, valid_until=x.valid_until, state=state(x), confirmed_at=x.decided_at if state(x) == "confirmed" else None, subtotal=x.subtotal, tax=x.tax, total=x.total,
                payment_terms=x.payment_terms, delivery_terms=x.delivery_terms, items=[dict(name=names.get(i.product_id), qty=i.qty, unit_price=i.unit_price, discount_pct=i.discount_pct, amount=i.amount) for i in x.items])


def seller_of(db, x):
    """The person whose quotation it is, or the company's owner when that person has left."""
    from .jobs import system_ctx
    try:
        return build_ctx(db, x.owner_id, x.company_id)
    except Exception:
        return system_ctx(db, db.get(m.Company, x.company_id)) or fail("Please call us about this quotation.", 409)


@api.get("/quote/{key}/pdf")
def pdf(key: str, request: Request, db=Depends(get_db, scope="function")):
    from .docs_api import quotation_file
    slow(request, "pdf", 15)
    x = of_key(db, key)
    return attach(quotation_file(seller_of(db, x), x), f"{x.no.replace('/', '-')}.pdf", "application/pdf")


@api.post("/quote/{key}/confirm")
def confirm(key: str, request: Request, db=Depends(get_db, scope="function")):
    slow(request, "confirm", 15)
    x = of_key(db, key, lock=True)
    at = state(x)
    if at != "confirmed":  # pressing twice is harmless
        if at != "open":
            fail({"expired": "This quotation has expired. Ask us for a new one.", "replaced": "A newer version of this quotation was made. Please use that one."}.get(at, "This quotation is closed. Please contact us."), 409)
        ctx = seller_of(db, x)
        db.info.update(user_id=None)  # the history must not say that the salesperson did it
        x.decided_at = now()
        set_status(ctx, x, "accepted", "Confirmed by the customer from the e-mail")
        from .sales_api import order_of_quote
        o = order_of_quote(ctx, x)
        db.flush()
        k = db.get(m.Customer, x.customer_id)
        notify(ctx, f"{k.name} confirmed quotation {x.no}", f"{x.total:,.2f}. " + (f"Sales order {o.no} is ready. Check it and confirm it." if o else "You can now create the sales order."), f"/app/doc/order/{o.id}" if o else f"/app/doc/quotation/{x.id}", "good", users=[x.owner_id])
    return {"state": "confirmed", "message": "Thank you. Your confirmation has reached us."}
