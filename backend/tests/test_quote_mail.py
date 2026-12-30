"""The customer's e-mail address is asked for, the quotation goes there with its PDF, and the customer confirms it."""
import base64
from datetime import date, timedelta
from types import SimpleNamespace

import pytest
from conftest import SessionLocal
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from app import jobs, models as m
from app.db import settings
from app.main import app

public = TestClient(app, headers={"x-erp": "1"}, raise_server_exceptions=False)


@pytest.fixture
def post_office(monkeypatch):
    """Brevo's side: keeps what it was asked to send."""
    got = []
    for k, v in dict(brevo_key="test-key", mail_from="sales@alpha.test", mail_ready=True).items():
        monkeypatch.setattr(settings, k, v)
    monkeypatch.setattr(jobs.httpx, "post", lambda url, json, headers, timeout: got.append(json) or SimpleNamespace(status_code=got_code[0], text="no"))
    got_code[0] = 201
    return got


got_code = [201]


def quote(who, pid, cust, disc=0, **kw):
    return who.post("/quotations", dict(customer_id=cust, items=[dict(product_id=pid, qty=2, unit_price=1000, discount_pct=disc)]) | kw)["id"]


def key_of(id):
    with SessionLocal() as db:
        return db.scalar(select(m.Quotation.confirm_key).where(m.Quotation.id == id))


def no_mail(cust):
    with SessionLocal() as db:
        db.execute(update(m.Customer).where(m.Customer.id == cust).values(email=None))
        db.commit()


def test_the_address_is_asked_for(w):
    s, p, k = w.sales_executive, w.product("QM-1"), w.customer()
    s.post("/customers", name="No Mail Traders", phone="9822222222", want=422)
    s.post("/customers", name="Bad Mail Traders", phone="9822222223", email="nobody", want=422)
    no_mail(k)
    line = [dict(product_id=p, qty=1, unit_price=1000)]
    for path, more in (("/quotations", {}), ("/orders", {"warehouse_id": w.wh}), ("/estimates", {})):
        r = s.post(path, dict(customer_id=k, items=line) | more, 422)
        assert "email" in r["fields"], path
        assert "email" in s.post(path, dict(customer_id=k, items=line, email="wrong") | more, 422)["fields"]
    assert s.post("/price-check", customer_id=k, lines=[])["customer"] == {"id": k, "email": None}
    s.post("/orders", customer_id=k, warehouse_id=w.wh, items=line, email=" buyer@shop.test ")
    assert s.get(f"/customers/{k}")["email"] == "buyer@shop.test"
    quote(s, p, k)  # known now, so it is not asked for again


def test_without_a_mail_service_nothing_pretends_to_be_sent(w):
    s = w.sales_executive
    q = quote(s, w.product("QM-2"), w.customer())
    assert "not set up" in s.post(f"/quotations/{q}/submit")["message"]
    assert s.doc("quotation", q)["status"] == "approved" and not key_of(q)


def test_customer_gets_it_and_confirms(w, post_office):
    s, k = w.sales_executive, w.customer(email="anu@shop.test")
    q = quote(s, w.product("QM-3"), k)
    assert "anu@shop.test" in s.post(f"/quotations/{q}/submit")["message"]
    assert s.doc("quotation", q)["status"] == "sent"
    jobs.send_mail()
    mail, key = post_office[-1], key_of(q)
    assert mail["to"] == [{"email": "anu@shop.test"}] and mail["replyTo"]["email"] == s.me["email"] and f"/quote/{key}" in mail["htmlContent"] and f"/quote/{key}" in mail["textContent"]
    assert base64.b64decode(mail["attachment"][0]["content"])[:4] == b"%PDF" and mail["attachment"][0]["name"].endswith(".pdf")
    with SessionLocal() as db:
        x = db.scalar(select(m.OutboxMessage).where(m.OutboxMessage.to_address == "anu@shop.test"))
        assert x.status == "sent" and x.file is None
        assert not [a for a in db.scalars(select(m.AuditLog)) if key in str(a.changes)]
    page = public.get(f"/api/quote/{key}").json()
    assert page["state"] == "open" and page["total"] == 2360 and "margin" not in str(page) and "id" not in page
    assert public.get(f"/api/quote/{key}/pdf").content[:4] == b"%PDF"
    assert s.doc("quotation", q)["status"] == "sent"  # reading it confirms nothing
    assert public.post(f"/api/quote/{key}/confirm").status_code == 200 and public.post(f"/api/quote/{key}/confirm").status_code == 200
    d = s.doc("quotation", q)
    assert d["status"] == "converted" and str(d).count("Confirmed by the customer") == 1
    assert len([n for n in s.get("/notifications")["items"] if "confirmed quotation" in n["title"] and "/order/" in n["link"]]) == 1
    assert public.get(f"/api/quote/{key}").json()["state"] == "confirmed"
    assert public.get("/api/quote/" + "x" * 43).status_code == 404 and public.get("/api/quote/None").status_code == 404
    s.post(f"/quotations/{q}/convert", warehouse_id=w.wh)
    assert public.post(f"/api/quote/{key}/confirm").status_code == 200


def test_a_discount_waits_for_approval(w, post_office):
    s = w.sales_executive
    q = quote(s, w.product("QM-4"), w.customer(email="wait@shop.test"), disc=8)
    assert "approved" in s.post(f"/quotations/{q}/submit")["message"]
    jobs.send_mail()
    assert not post_office and not key_of(q)
    w.sales_manager.approve("quotation", q)
    jobs.send_mail()
    assert post_office[-1]["to"][0]["email"] == "wait@shop.test" and s.doc("quotation", q)["status"] == "sent"


def test_old_and_replaced_quotations_cannot_be_confirmed(w, post_office):
    s, p = w.sales_executive, w.product("QM-5")
    a, b = quote(s, p, w.customer()), quote(s, p, w.customer())
    for q in (a, b):
        s.post(f"/quotations/{q}/submit")
    with SessionLocal() as db:
        db.execute(update(m.Quotation).where(m.Quotation.id == a).values(valid_until=date.today() - timedelta(days=1)))
        db.commit()
    s.post(f"/quotations/{b}/revise")
    for q, word in ((a, "expired"), (b, "newer")):
        r = public.post(f"/api/quote/{key_of(q)}/confirm")
        assert r.status_code == 409 and word in r.json()["message"]
    assert s.doc("quotation", b)["status"] == "superseded"


def test_a_wrong_address_is_reported_and_corrected(w, post_office):
    s, k = w.sales_executive, w.customer(email="typo@shop.test")
    q = quote(s, w.product("QM-6"), k)
    s.post(f"/quotations/{q}/submit")
    got_code[0] = 400
    for _ in range(6):
        with SessionLocal() as db:
            db.execute(update(m.OutboxMessage).values(next_try_at=None))
            db.commit()
        jobs.send_mail()
    assert any("typo@shop.test could not be delivered" in n["title"] for n in s.get("/notifications")["items"])
    got_code[0], key = 201, key_of(q)
    w.seller2.post(f"/quotations/{q}/mail", email="thief@shop.test", want=404)
    s.post(f"/quotations/{q}/mail", email="right@shop.test")
    jobs.send_mail()
    assert post_office[-1]["to"][0]["email"] == "right@shop.test" and key_of(q) == key and s.get(f"/customers/{k}")["email"] == "right@shop.test"


def test_mail_from_before_the_set_up_stays_home(w, post_office):
    with SessionLocal() as db:
        db.add(m.OutboxMessage(company_id=w.a, to_address="old@shop.test", subject="Old", body="x", at=jobs.now() - timedelta(days=5)))
        db.commit()
    jobs.send_mail()
    assert "old@shop.test" not in str(post_office)
