"""Invoices written by hand, the printed page, the talk about an invoice, and the stock ledger as a book."""
from datetime import date, timedelta

import pytest

from tests.test_dealer import dealer


@pytest.fixture(scope="module")
def i(w):
    w.pid = w.product("INV-1")
    w.stock(w.pid, 50)
    w.k = w.customer(payment_days=30)
    w.other = w.customer()
    w.d = dealer(w, "buyer@dealer.test", w.k)
    w.d2 = dealer(w, "stranger@dealer.test", w.other)
    return w


def draft(w, qty=3, **kw):
    return w.accountant.post("/m/invoice_draft", {"customer_id": w.k, "warehouse_id": w.wh, "customer_ref": "PO 77", "lines": [dict(product_id=w.pid, qty=qty)], **kw})["id"]


def test_a_draft_counts_nothing_until_it_is_confirmed(i):
    id = draft(i)
    d = i.accountant.get(f"/invoice-drafts/{id}")
    assert d["edit"]["lines"][0]["unit_price"] == 1000 and d["total"] == pytest.approx(3000 * (1 + d["edit"]["lines"][0]["tax_rate"] / 100))
    assert i.accountant.get("/invoices")["total"] == 0 and i.bal(i.pid)["reserved"] == 0
    r = i.accountant.post(f"/m/invoice_draft/{id}/do/post")
    inv = i.accountant.get("/invoices")["items"][0]
    assert r["open"] == f"/app/doc/invoice/{inv['id']}" and (inv["status"], inv["payment"]) == ("posted", "not_paid") and inv["total"] == pytest.approx(d["total"])
    assert i.accountant.get(f"/invoice-drafts/{id}")["invoice"]["no"] == inv["no"]
    i.accountant.post(f"/m/invoice_draft/{id}/do/post", want=409)
    assert i.accountant.get("/invoices")["total"] == 1
    i.inv = inv["id"]
    # the goods leave by the normal dispatch, and only then does stock go down
    assert i.bal(i.pid)["on_hand"] == 50 and i.bal(i.pid)["reserved"] == 3
    pack = i.dispatch_executive.get("/packs")["items"][0]
    i.dispatch_executive.post(f"/packs/{pack['id']}/dispatch", transporter="Own van")
    assert i.bal(i.pid)["on_hand"] == 47


def test_refusals_leave_nothing_behind(i):
    before = i.owner.get("/orders")["total"]
    for body, code in ((dict(qty=500), 409), (dict(due_on=str(date.today() - timedelta(days=1))), 400)):
        id = draft(i, **body)
        i.accountant.post(f"/m/invoice_draft/{id}/do/post", want=code)
        assert i.accountant.get(f"/invoice-drafts/{id}")["status"] == "draft"
    assert i.owner.get("/orders")["total"] == before
    i.accountant.post("/m/invoice_draft", {"customer_id": i.k, "warehouse_id": i.wh, "lines": [dict(product_id=i.pid, qty=-1)]}, want=400)
    i.sales_executive.post("/m/invoice_draft", {"customer_id": i.k, "warehouse_id": i.wh, "lines": [dict(product_id=i.pid, qty=1)]}, want=403)


def test_the_page_and_the_pdf(i):
    p = i.accountant.get(f"/invoices/{i.inv}/page")
    assert p["title"] == "TAX INVOICE" and p["terms"] == "30 days" and p["order_no"] == "PO 77" and p["ship_via"] == "Own van" and p["lines"][0]["sku"] == "INV-1"
    assert sum(t["value"] for t in p["taxes"]) + p["subtotal"] == pytest.approx(p["total"])
    r = i.accountant.get(f"/pdf/invoice/{i.inv}")
    assert r.content[:4] == b"%PDF" and len(r.content) > 3000
    assert i.d.get(f"/dealer/pdf/invoice/{i.inv}").content[:4] == b"%PDF"


def test_customer_and_company_talk(i):
    i.d.post(f"/dealer/doc/invoice/{i.inv}/messages", body="When will it come?")
    row = i.accountant.get("/invoice-conversations")["items"][0]
    assert row["status"] == "to_answer" and row["fresh"] == 1
    assert [x["body"] for x in i.accountant.get(f"/invoices/{i.inv}/messages")["items"]] == ["When will it come?"]
    assert i.accountant.get("/invoice-conversations")["items"][0]["fresh"] == 0
    i.accountant.post(f"/invoices/{i.inv}/messages", body="Tomorrow.")
    i.accountant.post(f"/invoices/{i.inv}/messages", body="They pay late.", internal=True)
    seen = i.d.get(f"/dealer/doc/invoice/{i.inv}")
    assert [x["body"] for x in seen["messages"]] == ["When will it come?", "Tomorrow."], "a note stays inside"
    assert [x["body"] for x in i.d.get("/dealer/conversations")["items"]] == ["Tomorrow."]
    assert any("invoice" in n["title"].lower() for n in i.d.get("/notifications")["items"])
    # nobody else gets in
    i.d2.get(f"/dealer/doc/invoice/{i.inv}", 404)
    i.d2.post(f"/dealer/doc/invoice/{i.inv}/messages", body="Hello", want=404)
    assert i.d2.get("/dealer/conversations")["items"] == []
    i.beta.get(f"/invoices/{i.inv}/messages", 404)
    i.beta.post(f"/invoices/{i.inv}/messages", body="Hello", want=404)
    i.admin.post(f"/invoices/{i.inv}/messages", body="Hello", want=403)
    i.seller2.get(f"/invoices/{i.inv}/messages", 404)


def test_stock_ledger_adds_up(i):
    all_ = i.stock_controller.get("/stock/book")
    row = next(r for r in all_["items"] if r["id"] == i.pid)
    assert (row["opening"], row["came"], row["went"], row["closing"]) == (0, 50, 3, 47)
    one = i.stock_controller.get("/stock/book", product_id=i.pid)
    assert [r["left"] for r in one["items"]] == [50, 47] and one["figures"]["closing"] == i.bal(i.pid)["on_hand"]
    if "closing_value" in row:
        assert row["closing_value"] == pytest.approx(47 * 600)
    later = i.stock_controller.get("/stock/book", product_id=i.pid, start=str(date.today() + timedelta(days=1)), end=str(date.today() + timedelta(days=2)))
    assert later["figures"]["opening"] == 47 and later["items"] == []
    assert i.stock_controller.get("/stock/book", product_id=i.pid, export="pdf").content[:4] == b"%PDF"
    assert "opening_value" not in i.storekeeper.get("/stock/book", product_id=i.pid)["figures"], "cost is hidden from those who may not see it"
    i.stock_controller.get("/stock/book", 400, start="2026-02-02", end="2026-01-01")


def test_the_inventory_ledger_sheet(i):
    d = i.stock_controller.get("/stock/inventory-ledger")
    assert {"Sale"} <= {x["type"] for x in d["items"]} and all(float(x["qty"]) > 0 for x in d["items"])
    assert d["total"] is not None and d["company"]["name"] and d["contact"]["email"] == "stock_controller@alpha.test"
    assert i.stock_controller.get("/stock/inventory-ledger", export="pdf").content[:4] == b"%PDF"
    less = i.storekeeper.get("/stock/inventory-ledger")
    assert less["total"] is None and all("value" not in x for x in less["items"]), "cost is hidden from those who may not see it"


def test_an_order_from_an_accepted_quotation_copies_everything(w):
    pid, two, s = w.product("QO-1"), w.product("QO-2"), w.sales_executive
    w.stock(pid, 50), w.stock(two, 50)
    k = w.customer(addresses=[dict(kind="shipping", line="Plot 9, Test Nagar")])
    q = s.post("/quotations", customer_id=k, payment_terms="15 days", notes="Call before delivery", items=[dict(product_id=pid, qty=3, unit_price=1000, discount_pct=2), dict(product_id=two, qty=2, unit_price=995.5)])["id"]
    wh = w.wh
    s.post(f"/quotations/{q}/convert", want=409, warehouse_id=wh)  # not accepted yet
    s.post(f"/quotations/{q}/submit")
    s.post(f"/quotations/{q}/send")
    s.post(f"/quotations/{q}/accept")
    row = next(x for x in s.get("/orders", from_quote=1)["items"] if x["quotation"] == s.doc("quotation", q)["no"])  # there at once
    o = row["id"]
    assert (float(row["ordered"]), float(row["sent"]), float(row["to_go"])) == (5, 0, 5) and row["phone"]
    assert s.post(f"/quotations/{q}/convert", warehouse_id=wh, deliver_by=str(date.today() + timedelta(days=3)))["id"] == o  # one order, never two
    from app import models as m
    from app.db import SessionLocal
    with SessionLocal() as db:
        a, b = db.get(m.Quotation, q), db.get(m.SalesOrder, o)
        for f in ("customer_id", "owner_id", "payment_terms", "notes", "subtotal", "discount", "tax", "total"):
            assert getattr(a, f) == getattr(b, f), f
        assert b.delivery_address == "Plot 9, Test Nagar" and b.quotation_id == q
        row = lambda i: [getattr(i, f) for f in ("product_id", "qty", "unit_price", "discount_pct", "tax_rate", "amount", "tax_amount")]
        assert [row(x) for x in a.items] == [row(x) for x in b.items] and len(b.items) == 2
    # Part of it goes first: 1 of the 3 and both of the other product.
    s.post(f"/orders/{o}/confirm")
    s.post(f"/quotations/{q}/convert", want=409, warehouse_id=wh)
    pick = w.inventory_manager.post(f"/orders/{o}/pick")["id"]
    w.inventory_manager.post(f"/picks/{pick}/confirm", lines=[dict(id=l["id"], picked=1 if float(l["qty"]) == 3 else l["qty"]) for l in w.inventory_manager.doc("pick", pick)["lines"]])
    pack = w.inventory_manager.post(f"/picks/{pick}/pack", packages=1)["id"]
    w.accountant.post(f"/packs/{pack}/invoice")
    w.inventory_manager.post(f"/packs/{pack}/dispatch", transporter="Own van")
    row = next(x for x in s.get("/orders", status="partially_dispatched")["items"] if x["id"] == o)
    assert (float(row["sent"]), float(row["to_go"])) == (3, 2)
    assert any("3 of 5 units sent, 2 pending" in (f or {}).get("text", "") for f in s.doc("order", o)["flags"])
