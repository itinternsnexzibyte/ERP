"""Dashboard D7: totals that agree with the ledger, filters, write-offs, reversals, counts, opening stock, alerts and reports."""
import io
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import select

from app import models as m
from app.db import SessionLocal

NEW = "stock_warehouse stock_brand still_stock reorder_list count_variance grn_pending putaway_pending pick_pending dispatch_pending backorder_list stock_units".split()


@pytest.fixture(scope="module")
def s(w):
    w.a1 = w.product("INV-A", brand="Acme")
    w.a2 = w.product("INV-B", brand="Zen")
    w.stock(w.a1, 100, 50)
    w.stock(w.a2, 10, 20)
    w.beta_wh = w.beta.post("/warehouses", code="BW", name="Beta warehouse")["id"]
    return w


def have(w, pid, wh=None):
    return next((x for x in w.owner.get("/stock", product_id=pid, warehouse_id=wh or w.wh)["items"]), None)


def test_totals_agree_with_the_list_and_the_ledger(s):
    t = {x["key"]: x for x in s.owner.get("/dashboards/inventory")["totals"]}
    items = s.owner.get("/stock", size=100)["items"]
    assert float(t["hand"]["value"]) == sum(float(x["on_hand"]) for x in items) == 110
    assert float(t["value"]["value"]) == sum(float(x["value"]) for x in items) == 5200
    assert t["skus"]["value"] == 2 and all(x["link"].startswith("/app/") for x in t.values())
    assert all(float(x["diff"]) == 0 for x in s.owner.get("/reports/reconciliation")["items"])
    assert "value" not in {x["key"] for x in s.warehouse_supervisor.get("/dashboards/inventory")["totals"]}  # no cost for this role


def test_stock_filters(s):
    assert {x["sku"] for x in s.owner.get("/stock", brand="Acme")["items"]} == {"INV-A"}
    s.owner.post(f"/warehouses/{s.wh}/locations", code="R1", kind="bin")
    bin_ = next(x for x in s.owner.get("/warehouses")["items"] if x["id"] == s.wh)
    with SessionLocal() as db:
        bid = db.scalar(select(m.WarehouseLocation.id).where(m.WarehouseLocation.code == "R1"))
    assert bin_ and s.owner.get("/stock", location_id=bid)["total"] == 0
    s.storekeeper.post("/stock/putaway", warehouse_id=s.wh, product_id=s.a1, to_location_id=bid, qty=30)
    assert {x["sku"] for x in s.owner.get("/stock", location_id=bid)["items"]} == {"INV-A"}
    assert float(have(s, s.a1)["on_hand"]) == 100
    assert next(x for x in s.owner.get("/reports/putaway_pending")["items"] if x["sku"] == "INV-A")["units"] == 70
    s.storekeeper.post("/stock/putaway", want=409, warehouse_id=s.wh, product_id=s.a1, to_location_id=bid, qty=500)


def test_a_write_off_needs_the_owner_and_can_be_reversed(s):
    a = s.stock_controller.post("/adjustments", warehouse_id=s.wh, kind="damage", reason="Fell from the rack", items=[dict(product_id=s.a1, qty=4)])["id"]
    assert float(have(s, s.a1)["on_hand"]) == 100
    assert not any(x["key"] == "approve" for x in s.inventory_manager.doc("adjustment", a)["actions"])
    s.owner.approve("adjustment", a)
    x = have(s, s.a1)
    assert (float(x["on_hand"]), float(x["damaged"])) == (96, 4)
    b = s.stock_controller.post(f"/adjustments/{a}/reverse", reason="They were fine")["id"]
    s.stock_controller.post(f"/adjustments/{a}/reverse", want=409, reason="Again")
    s.inventory_manager.approve("adjustment", b)
    x = have(s, s.a1)
    assert (float(x["on_hand"]), float(x["damaged"]), float(x["value"])) == (100, 0, 5000)
    s.stock_controller.post(f"/adjustments/{b}/reverse", want=400, reason="Again")
    assert all(float(x["diff"]) == 0 for x in s.owner.get("/reports/reconciliation")["items"])


def test_other_units_need_a_conversion(s):
    body = dict(from_warehouse_id=s.wh, to_warehouse_id=s.wh2, reason="Refill")
    s.storekeeper.post("/transfers", body, want=409, items=[dict(product_id=s.a1, qty=2, unit="Boxes")])
    s.owner.post("/m/unit_rule", product_id=s.a1, unit="Boxes", factor=10)
    t = s.storekeeper.post("/transfers", body, items=[dict(product_id=s.a1, qty=2, unit="Boxes")])["id"]
    assert float(s.storekeeper.doc("transfer", t)["lines"][0]["qty"]) == 20
    row = next(x for x in s.owner.get("/reports/stock_units")["items"] if x["sku"] == "INV-A")
    assert float(row["other"]) == float(row["on_hand"]) / 10


def test_count_asks_a_reason_for_every_difference(s):
    c = s.stock_controller.post("/counts", warehouse_id=s.wh, how_many=1, assigned_to=None)["id"]
    lines = s.stock_controller.doc("count", c)["lines"]
    assert len(lines) == 1
    s.storekeeper.post(f"/counts/{c}/save", lines=[dict(id=lines[0]["id"], counted=90)], finish=True)
    other = s.inventory_manager
    other.post(f"/counts/{c}/adjust", want=400)
    a = other.post(f"/counts/{c}/adjust", lines=[dict(id=lines[0]["id"], reason="Sent without a paper")])["id"]
    s.owner.approve("adjustment", a)
    row = s.owner.get("/reports/count_variance")["items"][0]
    assert row["reason"] == "Sent without a paper" and row["status"] == "closed"
    d = s.owner.doc("count", c)["lines"][0]
    assert d["pct"] is not None
    # a second cycle count starts with the product that was not counted yet
    c2 = s.stock_controller.post("/counts", warehouse_id=s.wh, how_many=1)["id"]
    assert s.owner.doc("count", c2)["lines"][0]["sku"] != d["sku"]


def test_opening_stock_from_a_file(s):
    n = s.product("INV-C")
    send = lambda text, save=False, wh=s.wh, who=s.stock_controller, code=200: (r := who.c.post("/api/stock/opening", data=dict(warehouse_id=wh, **({"save": "true"} if save else {})), files={"file": ("open.csv", io.BytesIO(text.encode()), "text/csv")}), r.status_code == code or pytest.fail(r.text))[0].json()
    bad = send("SKU,Quantity,Unit cost\nINV-A,5,10\nNOPE,1,1\nINV-C,0,3\n")
    assert bad["problems"] == 3 and bad["new"] == 0
    good = "SKU,Quantity,Unit cost,Bin\nINV-C,40,12.5,R1\n"
    assert send(good)["new"] == 1 and have(s, n) is None
    r = send(good, True)
    assert have(s, n) is None  # waits for approval
    assert send(good)["problems"] == 1  # the same product cannot be opened twice
    s.inventory_manager.approve("adjustment", int(r["open"].split("/")[-1]))
    assert (float(have(s, n)["on_hand"]), float(have(s, n)["value"])) == (40, 500)
    send(good, code=404, wh=s.beta_wh)
    send(good, code=403, who=s.sales_executive)
    books = s.accountant.get("/reports/balance_sheet")["items"]
    total = [float(x["low"]) for x in books if x["account"] == "Total"]
    assert len(total) == 2 and abs(total[0] - total[1]) < 0.01


def test_health_backorders_and_reports(s):
    s.owner.post("/reorder/rules", product_id=s.a2, warehouse_id=s.wh, reorder_level=50, min_stock=20, max_stock=100)
    assert {x["sku"] for x in s.owner.get("/warehouse/health", kind="low")["items"]} == {"INV-B"}
    assert s.owner.get("/warehouse/health", kind="low", brand="Acme")["items"] == []
    assert {x["sku"] for x in s.owner.get("/warehouse/health", kind="reorder")["items"]} == {"INV-B"}
    k = s.customer()
    o = s.sales_executive.post("/orders", customer_id=k, warehouse_id=s.wh, items=[dict(product_id=s.a2, qty=500, unit_price=1000)])["id"]
    s.sales_executive.post(f"/orders/{o}/confirm")
    x = s.owner.get("/warehouse/backorders")["items"][0]
    assert float(x["qty"]) == 500 and x["status"] in ("waiting", "requested") and float(x["missing"]) > 0
    assert float(s.owner.get("/reports/backorder_list")["items"][0]["missing"]) == float(x["missing"])
    for r in NEW:
        s.owner.get(f"/reports/{r}")
        assert s.beta.get(f"/reports/{r}")["items"] == []
        assert s.owner.c.get(f"/api/reports/{r}?export=xlsx").status_code == 200
        s.sales_executive.get(f"/reports/{r}", 403)
    for kind in ("low", "out", "reorder", "negative", "slow", "still", "old", "excess", "fast"):
        s.owner.get("/warehouse/health", kind=kind)
        assert s.beta.get("/warehouse/health", kind=kind)["items"] == []
    s.owner.get("/warehouse/health", 404, kind="nonsense")


def test_two_orders_cannot_hold_the_same_stock(s):
    p = s.product("INV-D")
    s.stock(p, 10, 5)
    k = s.customer()
    ids = [s.sales_executive.post("/orders", customer_id=k, warehouse_id=s.wh, items=[dict(product_id=p, qty=8, unit_price=1000)])["id"] for _ in range(2)]
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(lambda i: s.sales_executive.c.post(f"/api/orders/{i}/confirm", json={}), ids))
    x = have(s, p)
    assert float(x["reserved"]) == 10 and float(x["free"]) == 0
    a = s.stock_controller.post("/adjustments", warehouse_id=s.wh, kind="missing", reason="Not found", items=[dict(product_id=p, qty=1)])["id"]
    d = s.owner.doc("adjustment", a)
    s.owner.post(next(x for x in d["actions"] if x["key"] == "approve")["path"], {"approve": True}, 409)  # held stock cannot vanish


def test_other_company_sees_nothing(s):
    assert s.beta.get("/stock")["total"] == 0
    a = s.owner.get("/adjustments")["items"][0]["id"]
    s.beta.get(f"/docs/adjustment/{a}", 404)
    s.beta.post(f"/adjustments/{a}/reverse", want=404, reason="No business here")
    assert all(float(x["value"] or 0) == 0 for x in s.beta.get("/dashboards/inventory")["totals"])
