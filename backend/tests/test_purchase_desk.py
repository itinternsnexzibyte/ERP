"""Dashboard D6: agreed rates, guidance, the supplier's ledger, reports, and who may do what."""
from datetime import date

from app import models as m
from app.db import SessionLocal
from tests.test_rules import SOON, make_po, receive


def agree(w, pid, rate, sup=None):
    with SessionLocal() as db:
        db.add(m.SupplierProduct(company_id=w.a, supplier_id=sup or w.s1, product_id=pid, rate=rate))
        db.commit()


def test_rate_deviation_needs_reason_and_approval(w):
    b, pid = w.purchase_executive, w.product("DEV-1")
    agree(w, pid, 100)
    ok = make_po(w, pid, 1, 100)
    assert b.doc("po", ok)["status"] == "sent"  # at the agreed rate, within the limit
    po = make_po(w, pid, 1, 101, send=False)
    assert "Say why" in str(b.post(f"/purchase-orders/{po}/submit", want=400))
    b.post(f"/purchase-orders/{po}/submit", reason="New price list from Monday")
    d = b.doc("po", po)
    assert d["status"] == "pending_approval" and "New price list" in str(d["facts"]) and not any(a["key"] == "approve" for a in d["actions"])
    said = [n for n in w.purchase_manager.get("/notifications")["items"] if n["title"].startswith("Rate deviation")]
    assert len(said) == 1 and "agreed 100.00" in said[0]["body"] and said[0]["link"].endswith(f"/po/{po}")
    w.purchase_manager.approve("po", po)
    assert b.doc("po", po)["status"] == "sent"
    assert any(x["reason"] == "New price list from Monday" for x in w.purchase_manager.get("/reports/price_variance")["items"])
    line = b.doc("po", ok)["lines"][0]["id"]
    b.post(f"/purchase-orders/{ok}/amend", lines=[dict(id=line, qty=1, unit_price=120)], reason="They asked for more", expected_on=SOON)
    assert b.doc("po", ok)["status"] == "pending_approval"


def test_order_from_requisition_keeps_its_link(w):
    b, pid = w.purchase_executive, w.product("LINK-1")
    r = b.post("/requisitions", warehouse_id=w.wh, justification="For stock", items=[dict(product_id=pid, qty=5)])["id"]
    b.post(f"/requisitions/{r}/submit")
    w.purchase_manager.approve("requisition", r)
    agree(w, pid, 90)
    po = b.post(f"/requisitions/{r}/order", supplier_id=w.s1)["id"]
    body = dict(supplier_id=w.s1, warehouse_id=w.wh, expected_on=SOON, freight=250, terms="Unload at gate 2")
    b.call("PUT", f"/purchase-orders/{po}", 400, json=body | {"items": [dict(product_id=pid, qty=9, unit_price=90)]})
    b.put(f"/purchase-orders/{po}", body | {"items": [dict(product_id=pid, qty=5, unit_price=90)]})
    with SessionLocal() as db:
        o = db.get(m.PurchaseOrder, po)
        assert o.freight == 250 and o.items[0].requisition_item_id and o.requisition_id == r


def test_guidance_shows_stock_and_waits_for_three_purchases(w):
    pid = w.product("GUI-3")
    w.stock(pid, 12, 50)
    w.stock_controller.post("/reorder/rules", product_id=pid, warehouse_id=w.wh, reorder_level=20, max_stock=40, min_stock=15, preferred_supplier_id=w.s1)
    w.order(pid, 2)
    ask = lambda: w.purchase_executive.get("/price-guide", product_id=pid, warehouse_id=w.wh, supplier_id=w.s1)
    for n in range(3):
        g = ask()
        assert g["guide"]["expect"] is None
        make_po(w, pid, 1, 60)
    g = ask()
    assert g["guide"]["expect"] is not None and float(g["guide"]["last_qty"]) == 1 and float(g["guide"]["last_value"]) == 60
    assert (float(g["on_hand"]), float(g["reserved"]), float(g["incoming"]), float(g["min_stock"]), float(g["max_stock"]), float(g["stock_value"])) == (12, 2, 3, 15, 40, 600)
    x = next(x for x in w.owner.get("/reorder")["items"] if x["product_id"] == pid)
    assert float(x["min_stock"]) == 15 and float(g["to_buy"]) == float(x["suggested"])


def test_short_and_damaged_reports_and_renamed_supplier(w):
    pid = w.product("SHORT-1", brand="Acme")
    po = make_po(w, pid, 10, 100, w.s2)
    g = receive(w, po, 6, damaged=1)
    row = next(x for x in w.purchase_manager.get("/reports/grn_short")["items"] if x["product"] == "Product SHORT-1")
    assert (float(row["came"]), float(row["accepted"]), float(row["short"]), float(row["damaged"])) == (7, 6, 4, 1)
    assert any(x["brand"] == "Acme" and float(x["value"]) == 1000 for x in w.purchase_manager.get("/reports/brand_purchase")["items"])
    value = lambda k: sum(float(x["value"]) for x in w.purchase_manager.get(f"/reports/{k}")["items"])
    assert abs(value("brand_purchase") - value("segment_purchase")) < 0.01 and abs(value("brand_purchase") - value("product_purchase")) < 0.01
    line = w.purchase_accounts.doc("po", po)["lines"][0]["id"]
    v = w.purchase_accounts.post("/supplier-invoices", supplier_id=w.s2, po_id=po, invoice_no="SS-1", invoice_on=str(date.today()), items=[dict(po_item_id=line, qty=6, unit_price=100, tax_rate=18)])["id"]
    w.purchase_manager.post(f"/supplier-invoices/{v}/verify", reason="Rate confirmed by the supplier")
    w.accountant.post(f"/supplier-invoices/{v}/post")
    before = w.accountant.get(f"/suppliers/{w.s2}/ledger")
    assert float(before["balance"]) == 600
    with SessionLocal() as db:
        db.get(m.Supplier, w.s2).name = "Second Supply Renamed"
        db.commit()
    after = w.accountant.get(f"/suppliers/{w.s2}/ledger")
    assert after["balance"] == before["balance"] and len(after["items"]) == len(before["items"]) == 1
    due = next(x for x in w.purchase_manager.get("/reports/supplier_payables")["items"] if x["supplier"] == "Second Supply Renamed")
    assert float(due["total"]) == 600
    assert w.accountant.c.get(f"/api/suppliers/{w.s2}/ledger?export=pdf").content[:4] == b"%PDF"
    s = w.purchase_manager.get(f"/suppliers/{w.s2}")
    assert s["receipts"][0]["id"] == g and s["messages"] == [] and s["returns"] == []
    assert w.purchase_manager.get("/dashboards/purchase")["activity"]


def test_a_shortage_is_asked_for_once(w):
    pid = w.product("ONCE-1")
    o = w.order(pid, 4)
    r = next(x for x in w.sales_manager.doc("order", o)["related"] if x["type"] == "requisition")["id"]
    w.purchase_manager.post(f"/approvals/{next(a['path'] for a in w.purchase_manager.doc('requisition', r)['actions'] if a['key'] == 'reject').split('/')[2]}/decide", approve=False, reason="Buy later")
    assert w.purchase_manager.doc("requisition", r)["status"] == "rejected"


def test_roles_and_the_other_company(w):
    pid = w.product("ISO-1")
    po = make_po(w, pid, 1)
    for path in (f"/docs/po/{po}", f"/suppliers/{w.s1}", f"/suppliers/{w.s1}/ledger"):
        w.beta.get(path, 404)
    w.beta.post(f"/purchase-orders/{po}/cancel", want=404, reason="Not mine")
    assert w.beta.get("/purchase-orders")["total"] == 0 and w.beta.get("/dashboards/purchase")["activity"] == []
    assert w.beta.get("/reports/product_purchase")["items"] == []
    for who in (w.sales_executive, w.storekeeper):
        assert who.c.post("/api/purchase-orders", json={}).status_code == 403
        who.get("/dashboards/purchase", 403)
    assert w.purchase_executive.c.post("/api/grns", json=dict(po_id=po, items=[])).status_code == 403
