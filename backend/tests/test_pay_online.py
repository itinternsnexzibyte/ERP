"""Dealers paying online. Razorpay's side is played here; the signatures are real."""
import hashlib
import hmac
import json
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app import models as m, pay_online
from app.db import SessionLocal, settings
from app.main import app
from tests.test_dealer import bill, two  # noqa: F401

public = TestClient(app, raise_server_exceptions=False)
sign = lambda text, key: hmac.new(key.encode(), text.encode(), hashlib.sha256).hexdigest()


class Shop:
    """Razorpay: remembers orders and payments."""
    def __init__(self):
        self.orders, self.pays, self.captured, self.error = {}, {}, [], None

    def request(self, client, method, path, **o):
        if self.error:
            raise self.error
        body = json.loads(o["data"]) if o.get("data") else {}
        bits = path.strip("/").split("/")[1:]
        if bits == ["orders"]:
            id = f"order_{len(self.orders) + 1}x{id_(self)}"
            self.orders[id] = body
            return {"id": id, **body}
        if bits[0] == "orders":
            return {"items": [p for p in self.pays.values() if p["order_id"] == bits[1]]}
        p = self.pays[bits[1]]
        if bits[-1] == "capture":
            assert body["amount"] == p["amount"]
            self.captured.append(p["id"])
            p["status"] = "captured"
        return dict(p)

    def pay(self, order, status="captured", **kw):
        id = f"pay_{len(self.pays) + 1}x{id_(self)}"
        self.pays[id] = dict(id=id, order_id=order, amount=self.orders[order]["amount"], currency="INR", status=status, method="upi") | kw
        return id


id_ = lambda x: format(id(x) % 10**8, "x")


@pytest.fixture
def shop(monkeypatch):
    s = Shop()
    for k, v in dict(rzp_id="rzp_live_x", rzp_secret="the-secret", rzp_hook="hook-secret").items():
        monkeypatch.setattr(settings, k, v)
    monkeypatch.setattr(pay_online.razorpay.Client, "request", lambda self, method, path, **o: s.request(self, method, path, **o))
    return s


def back(order, pay, key="the-secret"):
    return dict(razorpay_order_id=order, razorpay_payment_id=pay, razorpay_signature=sign(f"{order}|{pay}", key))


def owed(k):
    with SessionLocal() as db:
        I = m.SalesInvoice
        return db.scalar(select(func.coalesce(func.sum(I.total - I.paid - I.credited), 0)).where(I.customer_id == k)), db.scalar(select(func.count()).select_from(m.Receipt).where(m.Receipt.customer_id == k))


def report(order, pay, key="hook-secret", event="payment.captured"):
    body = json.dumps({"event": event, "payload": {"payment": {"entity": {"id": pay, "order_id": order}}}})
    return public.post("/api/hooks/razorpay", content=body, headers={"x-razorpay-signature": sign(body, key), "content-type": "application/json"})


def test_a_paid_order_posts_one_receipt(two, shop):
    w = two
    bill(w, w.k1)
    before, n = owed(w.k1)
    o = w.d1.post("/dealer/pay/order", amount=100.5)
    assert o["amount"] == 10050 and shop.orders[o["order_id"]]["amount"] == 10050 and "the-secret" not in json.dumps(o)
    assert w.d1.get("/dealer/payments")["items"][0]["status"] == "not_finished" and owed(w.k1) == (before, n)
    p = shop.pay(o["order_id"])
    r = w.d1.post("/dealer/pay/verify", **back(o["order_id"], p))
    assert r["status"] == "paid"
    assert w.d1.post("/dealer/pay/verify", **back(o["order_id"], p))["status"] == "paid" and report(o["order_id"], p).json() == {"kept": True}
    after, count = owed(w.k1)
    assert float(before - after) == 100.5 and count == n + 1
    x = w.d1.get("/dealer/payments")["items"][0]
    assert x["status"] == "paid" and x["receipt_id"] and x["reference"] == p
    assert w.accountant.get("/m/online_payment")["items"]


def test_wrong_or_missing_signature(two, shop):
    w, now = two, owed(two.k1)
    o = w.d1.post("/dealer/pay/order", amount=50)["order_id"]
    p = shop.pay(o)
    w.d1.call("POST", "/dealer/pay/verify", 400, back(o, p, "guess"))
    w.d1.call("POST", "/dealer/pay/verify", 400, dict(razorpay_order_id=o, razorpay_payment_id=p))
    assert report(o, p, "guess").status_code == 401 and public.post("/api/hooks/razorpay", content="{}").status_code == 401
    assert owed(w.k1) == now and w.d1.get("/dealer/payments")["items"][0]["status"] == "not_finished"


def test_amount_order_and_failed_payment_are_checked(two, shop):
    w, now = two, owed(two.k1)
    for bad in (0, 0.99, -5, "x", None, "NaN", "Infinity"):
        w.d1.call("POST", "/dealer/pay/order", 400, dict(amount=bad))
    o = w.d1.post("/dealer/pay/order", amount=50)["order_id"]
    small, other, failed = shop.pay(o, amount=100), shop.pay(o, order_id="order_else"), shop.pay(o, "failed")
    for p in (small, other):
        w.d1.call("POST", "/dealer/pay/verify", 409, back(o, p))
    assert w.d1.post("/dealer/pay/verify", **back(o, failed))["status"] == "started"
    assert owed(w.k1) == now


def test_another_dealer_cannot_touch_it(two, shop):
    w = two
    o = w.d1.post("/dealer/pay/order", amount=60)
    p = shop.pay(o["order_id"])
    w.d2.call("POST", "/dealer/pay/verify", 404, back(o["order_id"], p))
    w.d2.call("POST", f"/dealer/pay/{o['id']}/check", 404, {})
    assert o["id"] not in [x["id"] for x in w.d2.get("/dealer/payments")["items"]]
    w.accountant.call("POST", "/dealer/pay/order", 403, dict(amount=5))


def test_page_closed_check_and_webhook(two, shop):
    w = two
    a, b = [w.d1.post("/dealer/pay/order", amount=70) for _ in range(2)]
    assert w.d1.post(f"/dealer/pay/{a['id']}/check")["status"] == "started"
    p = shop.pay(a["order_id"], "authorized")
    assert w.d1.post(f"/dealer/pay/{a['id']}/check")["status"] == "paid" and shop.captured == [p]
    n = owed(w.k1)[1]
    q = shop.pay(b["order_id"])
    assert report(b["order_id"], q).status_code == report(b["order_id"], q).status_code == 200
    assert owed(w.k1)[1] == n + 1 and report("order_unknown", q).json() == {"kept": False}


def test_test_keys_never_reach_the_books(two, shop, monkeypatch):
    w, now = two, owed(two.k1)
    monkeypatch.setattr(settings, "rzp_id", "rzp_test_x")
    o = w.d1.post("/dealer/pay/order", amount=80)
    p = shop.pay(o["order_id"])
    monkeypatch.setattr(settings, "rzp_id", "rzp_live_x")  # going live in between changes nothing for this one
    assert w.d1.post("/dealer/pay/verify", **back(o["order_id"], p))["status"] == "tested"
    assert owed(w.k1) == now


def test_razorpay_down_wrong_keys_or_not_set_up(two, shop, monkeypatch):
    w = two
    n = len(w.d1.get("/dealer/payments")["items"])
    shop.error = pay_online.razorpay.errors.BadRequestError("Authentication failed")
    w.d1.call("POST", "/dealer/pay/order", 502, dict(amount=5))
    shop.error = pay_online.requests.ConnectionError("no")
    w.d1.call("POST", "/dealer/pay/order", 502, dict(amount=5))
    assert len(w.d1.get("/dealer/payments")["items"]) == n
    monkeypatch.setattr(settings, "rzp_id", "")
    w.d1.call("POST", "/dealer/pay/order", 409, dict(amount=5))
    assert w.d1.get("/dealer/dashboard")["gateway"] == {"on": False, "test": False}
