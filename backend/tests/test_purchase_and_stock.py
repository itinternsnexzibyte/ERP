"""Dashboards D6 (Purchase) and D7 (Inventory and Warehouse): only the listed blocks, each with the right figures, and their alerts."""
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import text

from app import jobs, stock_desk
from app.db import engine
from tests.test_rules import make_po, receive

T = date.today()


def heard(who):
    return " | ".join(n["title"] for n in who.get("/notifications", size=100)["items"])


def buy(w, pid, rate, days_ago, qty=10, supplier=None):
    po = make_po(w, pid, qty, rate, supplier)
    with engine.begin() as c:
        c.execute(text("update purchase_orders set order_on=:d where id=:i"), {"d": T - timedelta(days=days_ago), "i": po})
    return po


def test_only_the_listed_blocks(w):
    d = w.purchase_manager.get("/dashboards/purchase")
    assert set(d) == {"from", "to", "requisitions", "orders", "prices", "goods", "matching", "payables", "reorder", "activity"}
    d = w.warehouse_supervisor.get("/dashboards/inventory")
    assert set(d) == {"totals", "places", "receipts", "dispatch", "moves", "counts", "health", "backorders", "can"}
    w.purchase_executive.get("/dashboards/purchase")
    w.storekeeper.get("/dashboards/inventory")
    for path in ("/dashboards/purchase", "/dashboards/inventory", "/purchase/prices", "/warehouse/gate"):
        w.sales_executive.get(path, 403)
    w.storekeeper.get("/dashboards/purchase", 403)
    w.purchase_executive.get("/dashboards/inventory", 403)


def test_price_guidance_and_rate_alert(w):
    pid = w.product("GUIDE-1")
    for rate, ago in ((100, 150), (102, 120), (104, 90), (106, 60), (108, 30), (110, 0)):
        buy(w, pid, rate, ago)
    x = next(x for x in w.purchase_manager.get("/purchase/prices", search="GUIDE-1")["items"])
    assert float(x["last"]) == 110 and x["trend"] == "up" and x["confidence"] == "high" and 111 <= float(x["expect"]) <= 113
    h = w.purchase_manager.get(f"/purchase/prices/{pid}")
    assert len(h["items"]) == 6 and float(h["suppliers"][0]["qty"]) == 60
    assert "Rate deviation" not in heard(w.purchase_manager)  # every step was under 10 %
    po = make_po(w, pid, 10, 140, send=False)
    w.purchase_executive.post(f"/purchase-orders/{po}/submit", want=400)
    w.purchase_executive.post(f"/purchase-orders/{po}/submit", reason="Copper went up")
    assert w.purchase_executive.doc("po", po)["status"] == "pending_approval"
    w.purchase_manager.approve("po", po)
    assert w.purchase_executive.doc("po", po)["status"] == "sent"
    assert "Rate deviation" in heard(w.purchase_manager)
    one = w.product("GUIDE-2")
    buy(w, one, 50, 0)
    x = w.purchase_manager.get("/purchase/prices", search="GUIDE-2")["items"][0]
    assert x["confidence"] is None and x["expect"] is None and float(x["last"]) == 50 and x["trend"] is None


def test_requisitions_orders_receipts_and_late_alert(w):
    pid = w.product("BUY-1")
    before = w.purchase_manager.get("/dashboards/purchase")
    o = w.order(pid, 4)  # nothing in stock: a requisition is raised by itself
    d = w.purchase_manager.get("/dashboards/purchase")
    row = next(x for x in d["requisitions"]["rows"] if x["order"])
    assert d["requisitions"]["auto"] == before["requisitions"]["auto"] + 1 and row["customer"] and row["source"] == "shortage"
    assert "New shortage requisition" in heard(w.purchase_manager)
    back = next(x for x in w.warehouse_supervisor.get("/warehouse/backorders")["items"] if x["order_id"] == o)
    assert float(back["missing"]) == 4 and back["customer"]
    po = make_po(w, pid, 10, 200)
    d = w.purchase_manager.get("/dashboards/purchase")["orders"]
    assert float(d["value"]) - float(before["orders"]["value"]) == 2000 and float(d["units"]) - float(before["orders"]["units"]) == 10
    with engine.begin() as c:
        c.execute(text("update purchase_orders set expected_on=current_date-2, promised_on=null where id=:p"), {"p": po})
    jobs.run_sweep()
    assert w.purchase_manager.get("/dashboards/purchase")["orders"]["late"] >= 1 and "is late" in heard(w.purchase_manager)
    receive(w, po, 10)
    assert not [x for x in w.warehouse_supervisor.get("/warehouse/backorders")["items"] if x["order_id"] == o]  # allocated on arrival
    assert "Stock arrived" in heard(w.sales_manager)


def test_places_health_and_counts(w):
    pid = w.product("PLACE-1")
    w.stock(pid, 30)
    z = w.owner.post(f"/warehouses/{w.wh}/locations", kind="bin", code="B-01")
    assert z["ok"]
    r = w.storekeeper.get("/warehouse/receive")
    loose = next(x for x in r["place"] if x["product_id"] == pid)
    bin_ = r["bins"][str(w.wh)][0]["value"]
    w.storekeeper.post("/stock/putaway", warehouse_id=w.wh, product_id=pid, to_location_id=bin_, qty=30)
    assert float(loose["qty"]) == 30 and not [x for x in w.storekeeper.get("/warehouse/receive")["place"] if x["product_id"] == pid]
    p = w.stock_controller.get("/dashboards/inventory")["places"]
    assert set(p) == {"company", "warehouse", "bin", "unit"} and any(x["label"].endswith("B-01") and float(x["hand"]) == 30 for x in p["bin"])
    main = next(x for x in p["warehouse"] if x["id"] == w.wh)
    assert float(p["company"][0]["hand"]) == sum(float(x["hand"]) for x in p["warehouse"]) == sum(float(x["hand"]) for x in p["unit"]) and float(main["free"]) == float(main["hand"]) - float(main["reserved"])
    w.stock_controller.post("/reorder/rules", product_id=pid, warehouse_id=w.wh, reorder_level=28, max_stock=29)
    w.order(pid, 5)
    find = lambda kind: [x["product_id"] for x in w.stock_controller.get("/warehouse/health", kind=kind)["items"]]
    assert pid in find("low") and pid in find("excess") and pid not in find("negative") and pid not in find("slow") and pid not in find("old")
    assert "Low stock" in heard(w.stock_controller)
    real, stock_desk.now = stock_desk.now, lambda: datetime.now(timezone.utc) + timedelta(days=100)  # look at it 100 days from today
    assert pid in find("still") and pid not in find("slow") and pid in find("old")  # never sent, so not slow but never moved
    stock_desk.now = real
    with engine.begin() as c:  # the database itself refuses this, so the rule is lifted for the test
        rule = c.execute(text("select pg_get_constraintdef(oid) from pg_constraint where conname='ck_stock_balances_held'")).scalar()
        c.execute(text("alter table stock_balances drop constraint ck_stock_balances_held"))
        c.execute(text("update stock_balances set blocked = on_hand where product_id=:p"), {"p": pid})
    jobs.run_sweep()
    assert pid in find("negative") and "Negative stock" in heard(w.stock_controller)
    with engine.begin() as c:
        c.execute(text("update stock_balances set blocked = 0 where product_id=:p"), {"p": pid})
        c.execute(text(f"alter table stock_balances add constraint ck_stock_balances_held {rule}"))
    w.stock_controller.get("/warehouse/health", 404, kind="other")


def test_gate_hold_and_release(w):
    pid = w.product("GATE-1", list_price=100000)
    w.stock(pid, 5)
    o = w.order(pid, 1, price=100000)
    assert o in [x["id"] for x in w.storekeeper.get("/warehouse/pick")["orders"]]
    t = w.storekeeper.post(f"/orders/{o}/pick")["id"]
    line = w.storekeeper.doc("pick", t)["lines"][0]["id"]
    w.storekeeper.post(f"/picks/{t}/confirm", lines=[dict(id=line, picked=1)])
    k = w.storekeeper.post(f"/picks/{t}/pack", packages=1)["id"]
    see = lambda: next(x for x in w.warehouse_supervisor.get("/warehouse/gate")["items"] if x["id"] == k)
    assert see()["state"] == "blocked" and see()["invoice"] is None and "Dispatch blocked" in heard(w.warehouse_supervisor)
    w.accountant.post(f"/packs/{k}/invoice")
    x = see()
    assert x["invoice"] and x["eway"] == "missing" and x["state"] == "blocked"
    w.accountant.post(f"/invoices/{x['invoice_id']}/eway", eway_no="123456789012")
    assert see()["state"] == "ready"
    w.storekeeper.post(f"/packs/{k}/hold", want=403, reason="Not allowed")
    w.warehouse_supervisor.post(f"/packs/{k}/hold", reason="Customer asked to wait")
    assert see()["state"] == "on_hold" and "Customer asked to wait" in see()["why"][0]
    w.warehouse_supervisor.post(f"/packs/{k}/dispatch", want=409, transporter="Road line")
    w.warehouse_supervisor.post(f"/packs/{k}/release")
    w.warehouse_supervisor.post(f"/packs/{k}/dispatch", transporter="Road line")
    assert k not in [x["id"] for x in w.warehouse_supervisor.get("/warehouse/gate")["items"]]


def test_mismatch_payables_and_supplier_ledger(w):
    pid = w.product("PAY-1")
    po = make_po(w, pid, 10, 100, w.s2)
    receive(w, po, 10)
    line = w.owner.doc("po", po)["lines"][0]["id"]
    bill = lambda no, price: w.p2.post("/portal/invoices", po_id=po, invoice_no=no, invoice_on=T.isoformat(), items=[dict(po_item_id=line, qty=10, unit_price=price, tax_amount=price * 10 * 0.18)])["id"]
    v = bill("WRONG-1", 150)
    d = w.purchase_manager.get("/dashboards/purchase")["matching"]
    assert next(x for x in d["rows"] if x["id"] == v)["why"] == ["price"] and "Mismatch on invoice WRONG-1" in heard(w.purchase_manager)
    w.purchase_manager.post(f"/supplier-invoices/{v}/refuse", reason="Wrong rate")
    v = bill("RIGHT-1", 100)
    w.purchase_manager.post(f"/supplier-invoices/{v}/verify")
    w.accountant.post(f"/supplier-invoices/{v}/post")
    d = w.purchase_manager.get("/dashboards/purchase")["payables"]
    assert float(d["total"]) >= 1180 and float(d["ageing"][0]["value"]) >= 1180 and any(x["id"] == v for x in d["calendar"])
    s = w.purchase_manager.get(f"/suppliers/{w.s2}/ledger")
    assert float(s["balance"]) == 1180 and float(s["items"][0]["billed"]) == 1180


def test_count_variance_alert(w):
    c = w.warehouse_supervisor.post("/counts", warehouse_id=w.wh, assigned_to=w.storekeeper.me["id"])["id"]
    lines = [dict(id=x["id"], counted=1) for x in w.storekeeper.doc("count", c)["lines"]]
    assert next(x for x in w.storekeeper.get("/dashboards/inventory")["counts"]["rows"] if x["id"] == c)["off"] is None
    w.storekeeper.post(f"/counts/{c}/save", lines=lines, finish=True)
    d = w.stock_controller.get("/dashboards/inventory")["counts"]
    assert d["off"] == 1 and next(x for x in d["rows"] if x["id"] == c)["off"] >= 1 and "Count variance" in heard(w.stock_controller)
