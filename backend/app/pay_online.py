"""Dealers pay online through Razorpay's checkout.

The browser is never believed. A payment counts only after its signature is right and Razorpay itself, asked by this server,
says the money was taken for the order and the amount we made. With test keys nothing reaches the books: no receipt is posted."""
import logging
from datetime import date
from decimal import Decimal, InvalidOperation

import razorpay
import requests
from fastapi import APIRouter, Request
from sqlalchemy import select

from . import models as m
from .core import Ctx, fail, notify, set_status
from .db import SessionLocal, settings
from .engine import R, find, make

api = APIRouter()
log = logging.getLogger("erp")
WAIT = 20  # seconds for an answer from Razorpay


def on():
    return bool(settings.rzp_id and settings.rzp_secret)


def test_mode():
    return not settings.rzp_id.startswith("rzp_live_")


def state():
    """What the dealer's pages need to know."""
    return dict(on=on(), test=on() and test_mode())


def client():
    on() or fail("Online payment is not set up yet. Pay by bank or UPI, then send the reference.", 409)
    return razorpay.Client(auth=(settings.rzp_id, settings.rzp_secret))


def ask(what, *a):
    """One question to Razorpay. Its keys and its raw answers never reach the browser."""
    try:
        return what(*a, timeout=WAIT)
    except (razorpay.errors.BadRequestError, razorpay.errors.GatewayError, razorpay.errors.ServerError) as e:
        log.warning("Razorpay refused: %s", e)
        if "authentication" in str(e).lower():
            fail("The payment service refused our keys. Please tell the company.", 502)
        fail("The payment service could not do this. Please try again.", 502)
    except (requests.RequestException, ValueError) as e:
        log.warning("Razorpay did not answer: %s", type(e).__name__)
        fail("The payment service is not answering. Please try again in a minute.", 502)


def start(ctx, k, amount):
    try:
        a = Decimal(str(amount)).quantize(Decimal("0.01"))
    except InvalidOperation:
        fail("Enter the amount to pay.")
    if not a.is_finite() or a < 1:
        fail("The least you can pay online is 1 rupee.")
    c, paise = client(), int(a * 100)
    x = make(ctx, "online_payment", customer_id=k.id, on_date=date.today(), amount=a, mode="test" if test_mode() else "live")
    o = ask(c.order.create, dict(amount=paise, currency="INR", receipt=x.no, payment={"capture": "automatic", "capture_options": {"automatic_expiry_period": 12, "manual_expiry_period": 7200, "refund_speed": "normal"}}))
    x.data = {**x.data, "order_id": o["id"]}
    return dict(id=x.id, key=settings.rzp_id, order_id=o["id"], amount=paise, currency="INR", name=ctx.company.name, about=f"Payment {x.no}", test=test_mode(), who=dict(name=k.name, email=k.email or "", contact=k.phone or ""))


def by_order(ctx, order_id):
    return next(iter(find(ctx, "online_payment", R.data["order_id"].astext == str(order_id), limit=1)), None)


def settle(db, x, payment):
    """Post one payment that Razorpay reports. Safe to call twice: the browser and the webhook usually both do."""
    from .accounts_api import ReceiptIn, create_receipt
    from .flows import add, dealer_users
    from .jobs import system_ctx
    ctx = system_ctx(db, db.get(m.Company, x.company_id)) or fail("This company has no owner yet.", 409)
    x = ctx.get(m.Record, x.id, lock=True)
    if x.status != "started":
        return x
    paise = int(x.amount * 100)
    if payment.get("order_id") != x.data["order_id"] or payment.get("currency") != "INR" or payment.get("amount") != paise:
        log.error("Razorpay payment %s does not fit %s", payment.get("id"), x.no)
        fail("This payment does not fit the order. Nothing was posted. Please call us.", 409)
    if payment.get("status") == "authorized":
        payment = ask(client().payment.capture, payment["id"], paise, {"currency": "INR"})
    if payment.get("status") != "captured":
        return x
    how = payment.get("method") or ""
    add(x, payment_id=payment["id"], paid_by=how)
    if x.data["mode"] != "live":
        set_status(ctx, x, "tested", payment["id"])
        return x
    r = create_receipt(ReceiptIn(customer_id=x.customer_id, received_on=date.today(), method=how if how in ("upi", "card") else "bank", reference=payment["id"], amount=x.amount, keep_rest=True), ctx)
    add(x, receipt=db.get(m.Receipt, r["id"]).no)
    set_status(ctx, x, "paid", payment["id"])
    notify(ctx, f"Online payment of {x.amount:,.2f}", f"{x.no}, receipt {x.data['receipt']}. Razorpay sends the money to the bank later.", f"/app/doc/online_payment/{x.id}", "good", perm="receipt.post")
    notify(ctx, "Your payment was received", f"{x.amount:,.2f}", "/dealer/payments", "good", users=dealer_users(ctx, x.customer_id))
    return x


def say(x):
    return {"id": x.id, "status": x.status, "message": {
        "paid": f"Paid. Receipt {x.data.get('receipt')} is ready.", "tested": "The test payment went through. No real money moved, so your account did not change.",
    }.get(x.status, "Razorpay has not finished this payment. If money left your account, press Check in a few minutes.")}


def verify(ctx: Ctx, k, v):
    ids = {f: str(v.get(f) or "").strip() for f in ("razorpay_order_id", "razorpay_payment_id", "razorpay_signature")}
    if not all(ids.values()):
        fail("The payment details are not complete.")
    c, x = client(), by_order(ctx, ids["razorpay_order_id"])
    if not x or x.customer_id != k.id:
        fail("Not found", 404)
    try:
        c.utility.verify_payment_signature(ids)
    except razorpay.errors.SignatureVerificationError:
        log.warning("A payment signature for %s was wrong", x.no)
        fail("The payment could not be verified. Nothing was marked as paid.")
    return say(settle(ctx.db, x, ask(c.payment.fetch, ids["razorpay_payment_id"])))


def check(ctx, k, id):
    """The dealer closed the page, or the internet broke: ask Razorpay what happened to the order."""
    x = ctx.get(m.Record, id)
    if x.kind != "online_payment" or x.customer_id != k.id or not x.data.get("order_id"):
        fail("Not found", 404)
    if x.status == "started":
        got = ask(client().order.payments, x.data["order_id"]).get("items") or []
        if p := next((p for s in ("captured", "authorized") for p in got if p.get("status") == s), None):
            x = settle(ctx.db, x, p)
    return say(x)


@api.post("/hooks/razorpay", tags=["Online payment"])
async def hook(request: Request):
    """Razorpay reports a payment here, also when the dealer closed the page. Unsigned or changed requests are refused."""
    from fastapi.concurrency import run_in_threadpool
    body = await request.body()
    try:
        if not settings.rzp_hook or len(body) > 1_000_000:
            raise ValueError
        razorpay.Client(auth=("", "")).utility.verify_webhook_signature(body.decode(), request.headers.get("x-razorpay-signature", ""), settings.rzp_hook)
        d = await request.json()
        p = d["payload"]["payment"]["entity"] if d.get("event") in ("payment.captured", "payment.authorized", "order.paid") else {}
        order, payment = p.get("order_id"), p.get("id")
    except razorpay.errors.SignatureVerificationError:
        fail("The signature is not valid.", 401)
    except (ValueError, KeyError, TypeError, AttributeError):
        fail("Not allowed.", 401)
    return await run_in_threadpool(take, order, payment) if order and payment else {"kept": False}


def take(order, payment):
    with SessionLocal() as db:
        x = db.scalar(select(R).where(R.kind == "online_payment", R.data["order_id"].astext == str(order)).limit(1))
        if not x:
            return {"kept": False}  # an order that was not made here
        settle(db, x, ask(client().payment.fetch, payment))
        db.commit()
    return {"kept": True}
