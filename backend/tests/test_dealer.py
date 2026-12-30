"""Dashboard D5 with two dealers: everything works for the one who owns it and stays shut for the other."""
import re
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from app import models as m
from app.db import SessionLocal
from app.main import app
from app.setup import add_user
from tests.conftest import PW, Api
from tests.test_workflow import ship_order

T, PDF = date.today(), b"%PDF-1.4 proof"


def dealer(w, email, customer_id):
    with SessionLocal() as db:
        add_user(db, db.get(m.Company, w.a), email.split("@")[0].title(), email, "dealer", PW, customer_id=customer_id)
        db.commit()
    c = Api.__new__(Api)
    c.c = TestClient(app, headers={"x-erp": "1"}, raise_server_exceptions=False)
    r = c.c.post("/api/auth/login", json=dict(email=email, password=PW, door="dealer"))
    assert r.status_code == 200, r.text
    c.me = r.json()
    return c


@pytest.fixture(scope="module")
def two(w):
    w.pid = w.product("DLR-1", hsn="8481")
    w.stock(w.pid, 77)
    w.k1, w.k2 = w.customer(), w.customer()
    w.d1, w.d2 = dealer(w, "one@dealer.test", w.k1), dealer(w, "two@dealer.test", w.k2)
    return w


def bill(w, k, qty=2):
    """An order of this dealer all the way to its invoice."""
    o = w.order(w.pid, qty, k, confirm=False)
    w.sales_manager.post(f"/orders/{o}/confirm", override_reason="Test order")
    return o, ship_order(w, o)[0]


def test_login_logout_and_profile(two):
    c = dealer(two, "third@dealer.test", two.k1)
    p = c.get("/dealer/profile")
    assert p["name"] == c.get("/dealer/dashboard")["name"] and p["company"]["name"] == "Alpha Test Company" and "limit" in p["credit"]
    c.post("/auth/logout")
    c.get("/dealer/dashboard", 401)


def test_order_reaches_sales_and_credit_is_said(two):
    w = two
    r = w.d1.post("/dealer/orders", items=[dict(product_id=w.pid, qty=1)])
    assert r["held"] is False and w.sales_manager.doc("order", r["id"])["status"] == "draft"
    with SessionLocal() as db:
        db.get(m.Customer, w.k1).credit_limit = 100
        db.commit()
    r = w.d1.post("/dealer/orders", items=[dict(product_id=w.pid, qty=1)])
    assert r["held"] is True and "approval" in r["message"]
    assert any("credit" in x["text"].lower() for x in w.d1.get("/dealer/dashboard")["alerts"]) or w.d1.get("/dealer/profile")["credit"]["available"] is not None
    with SessionLocal() as db:
        db.get(m.Customer, w.k1).credit_limit = 0
        db.commit()


def test_ledger_dates_and_documents(two):
    w = two
    w.o1, w.i1 = bill(w, w.k1)
    w.o2, w.i2 = bill(w, w.k2, 3)
    d = w.d1.get("/dealer/ledger")
    total = float(w.d1.get(f"/dealer/doc/invoice/{w.i1}")["total"])
    assert (d["opening"], d["closing"], d["balance"]) == (0, total, total) and d["items"][0]["ref"] == w.i1
    after = w.d1.get("/dealer/ledger", **{"from": str(T + timedelta(days=1))})
    assert after["opening"] == after["closing"] == total and after["items"] == []
    before = w.d1.get("/dealer/ledger", to=str(T - timedelta(days=1)))
    assert before["closing"] == 0 and before["items"] == []
    w.d1.get("/dealer/ledger", 400, **{"from": str(T), "to": str(T - timedelta(days=1))})
    assert abs(sum(float(x["value"] if "value" in x else x["amount"]) for x in d["ageing"]) - total) < 0.01
    assert w.d1.get("/dealer/purchases")["products"][0]["qty"] and w.d1.get(f"/dealer/purchases/{w.pid}")["items"][0]["id"] == w.i1


def test_payment_waits_for_accounts(two):
    w, owed = two, two.d1.get("/dealer/ledger")["balance"]
    p = w.d1.post("/dealer/payments", on_date=str(T), amount=500, method="upi", reference="UTR-1")
    assert p["status"] == "pending" and w.d1.get("/dealer/ledger")["balance"] == owed
    send = lambda who, name="slip.pdf": who.c.post(f"/api/dealer/payments/{p['id']}/proof", files={"file": (name, PDF)}).status_code
    assert send(w.d2) == 404 and send(w.d1, "slip.exe") == 400 and send(w.d1) == 200
    assert w.d1.get("/dealer/payments")["items"][0]["proof"] == "slip.pdf"
    files = w.accountant.get("/files", entity="dealer_payment", id=p["id"])
    files = files["items"] if isinstance(files, dict) else files
    assert files and w.accountant.c.get(f"/api/files/{files[0]['id']}").content == PDF
    for who in (w.d1, w.d2):
        assert who.c.get(f"/api/files/{files[0]['id']}").status_code == 404
    assert w.d2.get("/dealer/payments")["items"] == []
    w.accountant.post(f"/m/dealer_payment/{p['id']}/do/verify")
    x = w.d1.get("/dealer/payments")["items"][0]
    assert x["status"] == "verified" and x["receipt"] and w.d1.get("/dealer/ledger")["balance"] == owed - 500
    assert send(w.d1) == 409


def test_nothing_of_the_other_dealer(two):
    w = two
    for path in (f"/dealer/doc/order/{w.o2}", f"/dealer/doc/invoice/{w.i2}", f"/dealer/pdf/invoice/{w.i2}", "/dealer/doc/order/999999"):
        w.d1.get(path, 404)
    r = w.d1.get("/dealer/payments")["items"][0]["receipt_id"]
    assert w.d1.c.get(f"/api/dealer/pdf/receipt/{r}").status_code == 200
    w.d2.get(f"/dealer/pdf/receipt/{r}", 404)
    mine, theirs = ({x["id"] for x in d.get("/dealer/documents")["items"]} for d in (w.d1, w.d2))
    assert mine == {w.i1} and theirs == {w.i2}
    assert not {x["id"] for x in w.d1.get("/dealer/orders")["items"]} & {x["id"] for x in w.d2.get("/dealer/orders")["items"]}


def test_downloads_are_logged_for_the_one_who_asked(two):
    w = two
    assert w.d2.c.get(f"/api/dealer/pdf/invoice/{w.i2}").content[:4] == b"%PDF"
    no = w.d2.get(f"/dealer/doc/invoice/{w.i2}")["no"]
    assert no in [x["no"] for x in w.d2.get("/dealer/documents", kind="log")["items"]]
    assert no not in [x["no"] for x in w.d1.get("/dealer/documents", kind="log")["items"]]


def test_stock_is_never_a_number(two):
    x = next(x for x in two.d1.get("/dealer/products", search="DLR-1")["items"])
    assert x["stock"] == "available" and set(x) == {"id", "sku", "name", "brand", "unit", "tax", "photo", "price", "stock"}


def test_a_dealer_opens_no_staff_address(two):
    """Every address of the system, asked with a dealer's login. Only the dealer's own may answer."""
    ok, w = ("/api/dealer", "/api/auth", "/api/notifications", "/api/live", "/api/health", "/api/quote", "/api/public"), two
    leaks = []
    for path, item in app.openapi()["paths"].items():
        if path.startswith(ok) or not path.startswith("/api/") or "get" not in item:
            continue
        url = re.sub(r"\{[^}]*\}", "1", path)
        r = w.d1.c.get(url)
        if r.status_code == 200:
            leaks.append(path)
    assert leaks == []
    for path in ("/orders", "/purchase-orders", "/grns", "/receipts", "/m/scheme"):
        assert w.d1.c.post("/api" + path, json={}).status_code in (403, 404), path
