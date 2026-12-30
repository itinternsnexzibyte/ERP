"""Packed goods: the payment is confirmed first, then the order is, and the customer gets the invoice by e-mail."""
import base64
from datetime import date

import pytest
from conftest import SessionLocal
from test_customer_to_order import pack
from test_quote_mail import post_office  # noqa: F401

from app import jobs, models as m


@pytest.fixture(autouse=True)
def normal_rule(w):
    """What a new company starts with: the other tests switch this off."""
    with SessionLocal() as db:
        c = db.get(m.Company, w.a)
        c.settings = {k: v for k, v in c.settings.items() if k != "paid_before_dispatch"}
        db.commit()


def sell(w, sku, mail, limit=0):
    p, k = w.product(sku), w.customer(email=mail)
    if limit:
        with SessionLocal() as db:
            db.get(m.Customer, k).credit_limit = limit
            db.commit()
    w.stock(p, 5)
    o = w.order(p, 2, cust=k)
    return (o["id"] if isinstance(o, dict) else o), k


def to(post, address):
    jobs.send_mail()
    return [m for m in post if m["to"] == [{"email": address}]]


def test_payment_then_order_then_invoice_mail(w, post_office):
    o, _ = sell(w, "IM-1", "pay@shop.test")
    k, i = pack(w, o)
    no = w.accountant.doc("invoice", i)["no"]
    assert not to(post_office, "pay@shop.test")  # posting the invoice mails nothing
    d = w.sales_manager.doc("order", o)
    assert any("Waiting for payment of 2,360.00" in f["text"] for f in d["flags"])
    today = str(date.today())
    w.sales_executive.post(f"/invoices/{i}/paid", want=403, amount=2360, received_on=today)
    w.accountant.post(f"/invoices/{i}/paid", want=400, amount=9999, received_on=today)
    assert "still to come" in w.accountant.post(f"/invoices/{i}/paid", amount=1000, received_on=today)["message"]
    assert not to(post_office, "pay@shop.test")  # a part payment confirms nothing
    assert "is confirmed" in w.accountant.post(f"/invoices/{i}/paid", amount=1360, received_on=today, method="upi", reference="UPI77")["message"]
    mail = to(post_office, "pay@shop.test")
    assert len(mail) == 1 and "is confirmed" in mail[0]["subject"] and no in mail[0]["subject"] and base64.b64decode(mail[0]["attachment"][0]["content"])[:4] == b"%PDF"
    assert any(f["text"] == "Payment received. The order is confirmed." for f in w.sales_manager.doc("order", o)["flags"])
    assert any("ready to dispatch" in n["title"] for n in w.inventory_manager.get("/notifications")["items"])
    assert next(x for x in w.inventory_manager.get("/packs")["items"] if x["id"] == k)["payment"] == "paid"
    w.inventory_manager.post(f"/packs/{k}/dispatch", transporter="Own van")


def test_an_ordinary_receipt_confirms_it_too(w, post_office):
    o, k = sell(w, "IM-2", "two@shop.test")
    pack(w, o)
    w.accountant.post("/receipts", customer_id=k, received_on=str(date.today()), amount=2360)
    assert "is confirmed" in to(post_office, "two@shop.test")[-1]["subject"]


def test_mailed_again_or_not_at_all(w):
    o, _ = sell(w, "IM-3", "none@shop.test")
    _, i = pack(w, o)  # no mail service: the invoice is posted all the same
    w.accountant.post(f"/invoices/{i}/mail", want=409)
    w.sales_executive.post(f"/invoices/{i}/mail", want=403)


def test_mail_again_to_a_corrected_address(w, post_office):
    o, _ = sell(w, "IM-4", "old@shop.test")
    _, i = pack(w, o)
    assert "new@shop.test" in w.accountant.post(f"/invoices/{i}/mail", email="new@shop.test")["message"]
    assert len(to(post_office, "new@shop.test")) == 1


def test_goods_wait_for_the_money(w):
    o, _ = sell(w, "IM-5", "wait@shop.test")
    k, i = pack(w, o)
    w.inventory_manager.post(f"/packs/{k}/dispatch", want=409, transporter="Own van")
    assert any("Waiting for the customer's payment" in f["text"] for f in w.inventory_manager.doc("pack", k)["flags"])
    w.accountant.post(f"/invoices/{i}/paid", amount=2360, received_on=str(date.today()))
    w.inventory_manager.post(f"/packs/{k}/dispatch", transporter="Own van")


def test_a_credit_customer_gets_the_invoice_first_and_pays_later(w, post_office):
    o, c = sell(w, "IM-6", "credit@shop.test", limit=50000)
    k, i = pack(w, o)
    mail = to(post_office, "credit@shop.test")
    assert len(mail) == 1 and mail[0]["attachment"] and "Please pay by" in mail[0]["textContent"] and "confirm your order" not in mail[0]["textContent"]
    w.inventory_manager.post(f"/packs/{k}/dispatch", transporter="Own van")  # before any money
    assert not any("payment" in f["text"].lower() for f in w.sales_manager.doc("order", o)["flags"])
    assert w.accountant.post(f"/invoices/{i}/paid", amount=2360, received_on=str(date.today()))["message"] == "Payment confirmed."
    assert len(to(post_office, "credit@shop.test")) == 1
