"""Business rules and safety, each through the API the screens use."""
import threading
from datetime import date, timedelta

import pytest
from sqlalchemy import text

from app import jobs
from app.db import SessionLocal, engine
from tests.test_workflow import SOON, TODAY, books, ship_order


def together(*jobs_):
    out, gate = [None] * len(jobs_), threading.Barrier(len(jobs_))

    def go(i, fn):
        gate.wait()
        try:
            out[i] = fn()
        except AssertionError as e:
            out[i] = e
    ts = [threading.Thread(target=go, args=(i, f)) for i, f in enumerate(jobs_)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    return out


def make_po(w, pid, qty, price=100, sup=None, send=True):
    b = w.purchase_executive
    po = b.post("/purchase-orders", supplier_id=sup or w.s1, warehouse_id=w.wh, expected_on=SOON, items=[dict(product_id=pid, qty=qty, unit_price=price)])["id"]
    if send:
        b.post(f"/purchase-orders/{po}/submit")
    return po


def receive(w, po, good, damaged=0, **kw):
    line = w.purchase_manager.doc("po", po)["lines"][0]["id"]
    items = [dict(po_item_id=line, received=good + damaged, accepted=good, damaged=damaged, **kw)]
    g = w.storekeeper.post("/grns", po_id=po, items=items)["id"]
    w.warehouse_supervisor.post(f"/grns/{g}/inspect", items=items)
    w.stock_controller.post(f"/grns/{g}/approve")
    w.stock_controller.post(f"/grns/{g}/post")
    return g


def test_two_orders_cannot_hold_the_same_stock(w):
    pid = w.product("RACE-1")
    w.stock(pid, 10)
    a, b = w.order(pid, 8, confirm=False), w.order(pid, 8, confirm=False, seller=w.seller2)
    together(lambda: w.sales_executive.post(f"/orders/{a}/confirm"), lambda: w.seller2.post(f"/orders/{b}/confirm"))
    x = w.bal(pid)
    assert x["reserved"] == 10 and x["free"] == 0
    held = [w.owner.doc("order", o)["lines"][0]["reserved"] for o in (a, b)]
    assert sorted(held) == [2, 8]
    reqs = [r for o in (a, b) for r in w.owner.doc("order", o)["related"] if r["type"] == "requisition"]
    assert sum(w.owner.doc("requisition", r["id"])["lines"][0]["qty"] for r in reqs) == 6  # one shortage, asked for once


def test_receipt_posted_twice_at_once_counts_once(w):
    pid = w.product("RACE-2")
    po = make_po(w, pid, 20)
    line = w.owner.doc("po", po)["lines"][0]["id"]
    it = [dict(po_item_id=line, received=20, accepted=20)]
    g = w.storekeeper.post("/grns", po_id=po, items=it)["id"]
    w.warehouse_supervisor.post(f"/grns/{g}/inspect", items=it)
    w.stock_controller.post(f"/grns/{g}/approve")
    r = together(*[lambda: w.stock_controller.post(f"/grns/{g}/post"), lambda: w.owner.post(f"/grns/{g}/post")])
    assert sum(isinstance(x, dict) for x in r) == 1
    assert w.bal(pid)["on_hand"] == 20


def test_receipt_cannot_exceed_the_order(w):
    pid = w.product("OVER-1")
    po = make_po(w, pid, 5)
    line = w.owner.doc("po", po)["lines"][0]["id"]
    w.storekeeper.post("/grns", want=400, po_id=po, items=[dict(po_item_id=line, received=6, accepted=6)])
    g = w.storekeeper.post("/grns", po_id=po, items=[dict(po_item_id=line, received=5)])["id"]
    w.warehouse_supervisor.post(f"/grns/{g}/inspect", want=400, items=[dict(po_item_id=line, received=5, accepted=3, damaged=1)])  # does not add up


def test_no_purchase_order_no_receipt(w):
    pid = w.product("DRAFT-1")
    po = make_po(w, pid, 5, send=False)
    line = w.owner.doc("po", po)["lines"][0]["id"]
    w.storekeeper.post("/grns", want=409, po_id=po, items=[dict(po_item_id=line, received=5, accepted=5)])


def test_order_rejects_a_receipt_while_draft_and_companies_are_separate(w):
    pid = w.product("ISO-1")
    w.stock(pid, 5)
    oid = w.order(pid, 1)
    cust = w.owner.get("/customers")["items"][0]["id"]
    b = w.beta
    for path in (f"/docs/order/{oid}", f"/customers/{cust}", f"/suppliers/{w.s1}", f"/warehouses/{w.wh}/locations", f"/pdf/order/{oid}"):
        b.get(path, 404)
    b.get("/files", 404, entity="order", id=oid)
    for path in ("customers", "orders", "stock", "suppliers", "purchase-orders", "invoices", "leads", "admin/users", "approvals", "stock/ledger"):
        items = b.get(f"/{path}")["items"]
        assert not items or path == "admin/users" and len(items) == 1, path
    b.post("/orders", want=404, customer_id=cust, warehouse_id=w.wh, items=[dict(product_id=pid, qty=1)])
    b.post(f"/orders/{oid}/cancel", want=404, reason="not mine")
    b.post(f"/auth/company/{w.a}", want=401)


def test_salespeople_see_only_their_own_records(w):
    mine = w.sales_executive.post("/leads", name="Private lead", phone="9700000001")["id"]
    w.seller2.get(f"/leads/{mine}", 404)
    w.seller2.post(f"/leads/{mine}/status", want=404, status="contacted")
    assert mine not in [x["id"] for x in w.seller2.get("/leads", size=200)["items"]]
    assert mine in [x["id"] for x in w.sales_manager.get("/leads", size=200)["items"]]
    assert not [x for x in w.seller2.get("/search", q="Private")["items"]]


def test_roles_are_enforced_by_the_server(w):
    pid = w.product("PERM-1")
    s = w.sales_executive
    s.post("/adjustments", want=403, warehouse_id=w.wh, kind="increase", reason="sneaky", items=[dict(product_id=pid, qty=5)])
    s.post("/receipts", want=403, customer_id=1, received_on=str(TODAY), amount=10)
    s.get("/purchase-orders", 403)
    s.get("/reports/stock_valuation", 403)
    s.get("/admin/users", 403)
    s.get("/dashboards/owner", 403)
    w.storekeeper.get("/customers", 403)
    w.purchase_executive.post("/grns", want=403, po_id=1, items=[])
    assert "value" not in w.storekeeper.get("/stock")["items"][0]  # no cost for people without that right
    for p in ("/orders", "/customers", "/stock", "/products", "/lookups", "/suppliers", "/dashboards/owner", "/approvals", "/reports"):
        w.p1.get(p, 403 if p not in ("/lookups", "/approvals") else 404)


def test_supplier_sees_only_its_own(w):
    pid = w.product("SUP-1")
    po = make_po(w, pid, 3)
    w.p1.doc("po", po, portal=True)
    w.p2.get(f"/portal/docs/po/{po}", 404)
    w.p2.get(f"/pdf/po/{po}", 404)
    w.p2.post(f"/portal/orders/{po}/confirm", want=404, promised_on=SOON)
    w.p2.get("/files", 404, entity="po", id=po)
    d = w.p1.doc("po", po, portal=True)
    assert d["history"] == [] and d["approvals"] == []
    # attachments of the buyer stay private
    f = w.owner.c.post("/api/files", data={"entity": "po", "id": po}, files={"file": ("note.txt", b"internal", "text/plain")}).json()
    w.p1.get(f"/files/{f['id']}", 404)
    assert w.p1.get("/files", entity="po", id=po)["items"] == []
    mine = w.p1.c.post("/api/files", data={"entity": "po", "id": po}, files={"file": ("../../evil.pdf", b"%PDF-1", "application/pdf")}).json()
    assert w.p1.get(f"/files/{mine['id']}").content == b"%PDF-1"
    assert w.p1.c.post("/api/files", data={"entity": "po", "id": po}, files={"file": ("run.exe", b"MZ", "x")}).status_code == 400


def test_nobody_approves_their_own_request(w):
    pid = w.product("SELF-1")
    m = w.purchase_manager
    r = m.post("/requisitions", warehouse_id=w.wh, justification="Spare parts", items=[dict(product_id=pid, qty=2)])["id"]
    m.post(f"/requisitions/{r}/submit")
    assert not [a for a in m.doc("requisition", r)["actions"] if a["key"] == "approve"]
    req = next(a for a in w.owner.get("/approvals")["items"] if a["doc_type"] == "requisition" and a["doc_id"] == r)
    m.post(f"/approvals/{req['id']}/decide", want=403, approve=True)
    w.owner.approve("requisition", r)
    w.owner.post(f"/approvals/{req['id']}/decide", want=409, approve=True)


def test_large_discount_needs_two_levels(w):
    pid = w.product("DISC-1", max_discount=50)
    c = w.customer()
    q = w.sales_executive.post("/quotations", customer_id=c, items=[dict(product_id=pid, qty=1, unit_price=1000, discount_pct=20)])["id"]
    w.sales_executive.post(f"/quotations/{q}/submit")
    w.sales_manager.approve("quotation", q)
    assert w.owner.doc("quotation", q)["status"] == "pending_approval"
    w.owner.approve("quotation", q)
    assert w.owner.doc("quotation", q)["status"] == "approved"


def test_old_debt_blocks_new_orders_until_paid(w):
    pid = w.product("CRED-1")
    w.stock(pid, 50)
    c = w.customer()
    inv, _ = ship_order(w, w.order(pid, 5, cust=c))
    with engine.begin() as db:  # age the invoice
        db.execute(text("update sales_invoices set invoice_on = current_date - 40, due_on = current_date - 10 where id=:i"), {"i": inv})
    o = w.order(pid, 1, cust=c, confirm=False)
    r = w.sales_executive.post(f"/orders/{o}/confirm", want=409)
    assert r["blocked"] and not r["can_override"]
    w.sales_executive.post(f"/orders/{o}/confirm", want=403, override_reason="please")
    owed = w.accountant.doc("invoice", inv)["totals"][-1]["value"]
    w.accountant.post("/receipts", want=400, customer_id=c, received_on=str(TODAY), amount=owed * 0.97, discount=owed * 0.03)  # too late for cash discount
    w.accountant.post("/receipts", customer_id=c, received_on=str(TODAY), amount=owed)
    w.sales_executive.post(f"/orders/{o}/confirm")


def test_cash_discount_inside_the_window(w):
    pid = w.product("CASH-1")
    w.stock(pid, 5)
    c = w.customer()
    inv, _ = ship_order(w, w.order(pid, 1, cust=c))
    owed = w.accountant.doc("invoice", inv)["totals"][-1]["value"]
    w.accountant.post("/receipts", want=400, customer_id=c, received_on=str(TODAY), amount=owed * 0.95, discount=owed * 0.05)
    w.accountant.post("/receipts", customer_id=c, received_on=str(TODAY), amount=round(owed * 0.97, 2), discount=round(owed * 0.03, 2))
    assert w.accountant.doc("invoice", inv)["status"] == "paid"
    books(w)


def test_eway_bill_gate(w):
    pid = w.product("EWAY-1", list_price=60000)
    w.stock(pid, 2)
    oid = w.order(pid, 1, price=60000)
    s = w.storekeeper
    pick = s.post(f"/orders/{oid}/pick")["id"]
    s.post(f"/picks/{pick}/confirm", lines=[dict(id=l["id"], picked=1) for l in s.doc("pick", pick)["lines"]])
    pack = s.post(f"/picks/{pick}/pack", packages=1)["id"]
    inv = w.accountant.post(f"/packs/{pack}/invoice")["id"]
    w.dispatch_executive.post(f"/packs/{pack}/dispatch", want=409, transporter="Road Lines")
    w.dispatch_executive.post(f"/invoices/{inv}/eway", want=422, eway_no="12")
    w.dispatch_executive.post(f"/invoices/{inv}/eway", eway_no="123456789012")
    w.dispatch_executive.post(f"/packs/{pack}/dispatch", transporter="Road Lines")


def test_transfer_with_damage_and_loss(w):
    pid = w.product("MOVE-1")
    w.stock(pid, 20, cost=50)
    t = w.warehouse_supervisor.post("/transfers", from_warehouse_id=w.wh, to_warehouse_id=w.wh2, reason="Rebalance", items=[dict(product_id=pid, qty=10)])["id"]
    d = w.owner.doc("transfer", t)
    if d["status"] == "pending_approval":
        w.inventory_manager.approve("transfer", t)
    w.warehouse_supervisor.post(f"/transfers/{t}/send")
    assert (w.bal(pid)["on_hand"], w.bal(pid, w.wh2)["on_hand"], w.bal(pid, w.wh2)["in_transit"]) == (10, 0, 10)
    line = d["lines"][0]["id"]
    w.warehouse_supervisor.post(f"/transfers/{t}/receive", want=400, lines=[dict(id=line, received=11)])
    w.warehouse_supervisor.post(f"/transfers/{t}/receive", lines=[dict(id=line, received=8, damaged=1, short=1)])
    x = w.bal(pid, w.wh2)
    assert (x["on_hand"], x["damaged"], x["in_transit"]) == (8, 1, 0)
    books(w)


def test_count_with_recount_and_adjustment(w):
    pid = w.product("CNT-1")
    w.stock(pid, 10)
    c = w.warehouse_supervisor.post("/counts", warehouse_id=w.wh, assigned_to=w.storekeeper.me["id"])["id"]
    d = w.storekeeper.doc("count", c)
    assert "system_qty" not in d["lines"][0]  # counted blind
    full = [dict(id=l["id"], counted=9 if l["sku"] == "CNT-1" else w.owner.get("/stock", search=l["sku"], warehouse_id=w.wh)["items"][0]["on_hand"]) for l in d["lines"]]
    w.storekeeper.post(f"/counts/{c}/save", lines=full, finish=True)
    off = [l for l in w.owner.doc("count", c)["lines"] if l["diff"]]
    assert [l["sku"] for l in off] == ["CNT-1"]
    w.stock_controller.post(f"/counts/{c}/recount")
    again = next(l["id"] for l in w.owner.doc("count", c)["lines"] if l["sku"] == "CNT-1")
    w.storekeeper.post(f"/counts/{c}/save", lines=[dict(id=again, counted=9)], finish=True)
    a = w.stock_controller.post(f"/counts/{c}/adjust", reason="Found behind the shelf")["id"]
    assert w.bal(pid)["on_hand"] == 10
    w.inventory_manager.approve("adjustment", a)
    assert w.bal(pid)["on_hand"] == 9
    assert w.owner.doc("count", c)["status"] == "closed"
    books(w)


def test_returns_both_ways(w):
    pid = w.product("RET-1")
    po = make_po(w, pid, 10, price=200)
    g = receive(w, po, 8, damaged=2)
    line = w.owner.doc("grn", g)["lines"][0]["id"]
    r = w.purchase_executive.post(f"/grns/{g}/return", kind="damaged", reason="Broken in transit", lines=[dict(grn_item_id=line, damaged_qty=2)])["id"]
    if w.owner.doc("purchase_return", r)["status"] == "pending_approval":
        w.purchase_manager.approve("purchase_return", r)
    w.stock_controller.post(f"/purchase-returns/{r}/send")
    assert w.bal(pid)["damaged"] == 0
    w.p1.post(f"/portal/returns/{r}/acknowledge")
    inv, _ = ship_order(w, w.order(pid, 4))
    d = w.accountant.doc("invoice", inv)
    back = w.warehouse_supervisor.post(f"/invoices/{inv}/return", warehouse_id=w.wh, reason="Wrong colour", lines=[dict(invoice_item_id=d["lines"][0]["id"], good_qty=1, damaged_qty=1)])["id"]
    w.stock_controller.post(f"/sales-returns/{back}/post", want=409)  # not before it is approved
    w.sales_manager.approve("sales_return", back)
    w.stock_controller.post(f"/sales-returns/{back}/post")
    x = w.bal(pid)
    assert (x["on_hand"], x["damaged"]) == (5, 1)
    assert w.accountant.doc("invoice", inv)["facts"][6]["value"] == 2 * 1000 * 1.18
    books(w)


def test_invoice_differences_are_held(w):
    pid = w.product("MATCH-1")
    po = make_po(w, pid, 10, price=100)
    line = w.owner.doc("po", po)["lines"][0]["id"]
    v = w.p1.post("/portal/invoices", po_id=po, invoice_no="EARLY-1", invoice_on=str(TODAY), items=[dict(po_item_id=line, qty=10, unit_price=100, tax_amount=180)])["id"]
    assert w.owner.doc("supplier_invoice", v)["status"] == "mismatch"  # nothing received yet
    receive(w, po, 10)
    assert w.owner.doc("supplier_invoice", v)["status"] == "matched"  # the receipt settled it
    po2 = make_po(w, pid, 10, price=100)
    receive(w, po2, 10)
    l2 = w.owner.doc("po", po2)["lines"][0]["id"]
    v2 = w.p1.post("/portal/invoices", po_id=po2, invoice_no="HIGH-1", invoice_on=str(TODAY), items=[dict(po_item_id=l2, qty=10, unit_price=110, tax_amount=198)])["id"]
    assert w.owner.doc("supplier_invoice", v2)["status"] == "mismatch"
    w.accountant.post(f"/supplier-invoices/{v2}/post", want=409)
    w.purchase_executive.post(f"/supplier-invoices/{v2}/verify", want=403, reason="fine")
    w.purchase_manager.post(f"/supplier-invoices/{v2}/verify", reason="Price rise agreed by phone")
    w.accountant.post(f"/supplier-invoices/{v2}/post")
    books(w)


def test_batches_and_serials(w):
    b, s = w.product("BAT-1", track_batch=True, track_expiry=True), w.product("SER-1", track_serial=True)
    po = make_po(w, b, 10)
    line = w.owner.doc("po", po)["lines"][0]["id"]
    g = w.storekeeper.post("/grns", po_id=po, items=[dict(po_item_id=line, received=10)])["id"]
    w.warehouse_supervisor.post(f"/grns/{g}/inspect", want=400, items=[dict(po_item_id=line, received=10, accepted=10)])  # batch and expiry needed
    later, sooner = str(TODAY + timedelta(days=300)), str(TODAY + timedelta(days=30))
    it = [dict(po_item_id=line, received=10, accepted=10, batch_no="L2", expires_on=later)]
    w.warehouse_supervisor.post(f"/grns/{g}/inspect", items=it)
    w.stock_controller.post(f"/grns/{g}/approve")
    w.stock_controller.post(f"/grns/{g}/post")
    receive(w, make_po(w, b, 4), 4, batch_no="L1", expires_on=sooner)
    ship_order(w, w.order(b, 5))
    left = {x["batch_no"]: x["qty"] for x in w.owner.get("/stock/batches", search="BAT-1")["items"] if x["qty"]}
    assert left == {"L2": 9}  # first to expire leaves first
    receive(w, make_po(w, s, 2), 2, serials=["SN1", "SN2"])
    oid = w.order(s, 1)
    k = w.storekeeper
    p = k.post(f"/orders/{oid}/pick")["id"]
    pl = k.doc("pick", p)["lines"][0]["id"]
    k.post(f"/picks/{p}/confirm", want=400, lines=[dict(id=pl, picked=1)])
    k.post(f"/picks/{p}/confirm", want=400, lines=[dict(id=pl, picked=1, serials=["SN9"])])
    k.post(f"/picks/{p}/confirm", lines=[dict(id=pl, picked=1, serials=["SN2"])])


def test_amend_and_cancel_release_stock(w):
    pid = w.product("AMD-1")
    w.stock(pid, 10)
    oid = w.order(pid, 10)
    other = w.order(pid, 5, seller=w.seller2)
    line = w.owner.doc("order", oid)["lines"][0]["id"]
    w.sales_manager.post(f"/orders/{oid}/amend", lines=[dict(id=line, qty=6)], reason="Customer cut the order")
    assert w.owner.doc("order", other)["lines"][0]["reserved"] == 4  # freed units go to the order that was waiting
    w.sales_manager.post(f"/orders/{oid}/cancel", reason="Customer cancelled")
    x = w.bal(pid)
    assert (x["reserved"], x["free"]) == (5, 5)


def test_incoming_stock_is_not_bought_twice(w):
    pid = w.product("INC-1")
    make_po(w, pid, 10)
    o = w.order(pid, 6)
    assert not [r for r in w.owner.doc("order", o)["related"] if r["type"] == "requisition"]
    o2 = w.order(pid, 6)
    r = next(r for r in w.owner.doc("order", o2)["related"] if r["type"] == "requisition")
    assert w.owner.doc("requisition", r["id"])["lines"][0]["qty"] == 2


def test_reorder_suggestion_and_duplicate(w):
    pid = w.product("REO-1")
    w.stock(pid, 3)
    w.stock_controller.post("/reorder/rules", product_id=pid, warehouse_id=w.wh, reorder_level=5, max_stock=20, min_stock=2, preferred_supplier_id=w.s1)
    s = next(x for x in w.owner.get("/reorder")["items"] if x["product_id"] == pid)
    assert s["suggested"] == 17
    w.stock_controller.post("/reorder/requisitions", items=[dict(product_id=pid, warehouse_id=w.wh)])
    w.stock_controller.post("/reorder/requisitions", want=409, items=[dict(product_id=pid, warehouse_id=w.wh)])


def test_po_amendment_and_supplier_question(w):
    pid = w.product("POA-1")
    po = make_po(w, pid, 10)
    w.p1.post("/portal/messages", doc_type="po", doc_id=po, body="Can you accept 12?")
    assert w.owner.doc("po", po)["status"] == "clarification"
    line = w.owner.doc("po", po)["lines"][0]["id"]
    w.purchase_executive.post(f"/purchase-orders/{po}/amend", lines=[dict(id=line, qty=12, unit_price=100)], reason="Pack size", expected_on=SOON)
    d = w.p1.doc("po", po, portal=True)
    assert d["lines"][0]["qty"] == 12
    w.p1.post(f"/portal/orders/{po}/confirm", promised_on=SOON)
    receive(w, po, 5)
    w.purchase_executive.post(f"/purchase-orders/{po}/amend", want=400, lines=[dict(id=line, qty=4, unit_price=100)], reason="Too low")
    w.purchase_executive.post(f"/purchase-orders/{po}/cancel", want=409, reason="Changed our mind")


def test_supplier_bank_change_waits_for_approval(w):
    w.p3.post("/portal/profile", changes={"bank_account": "99998888777"})
    s = w.accountant.get(f"/suppliers/{w.s3}")
    assert not s["bank_account"]
    ch = s["changes"][0]["id"]
    w.accountant.post(f"/supplier-changes/{ch}/decide", approve=True)
    assert w.accountant.get(f"/suppliers/{w.s3}")["bank_account"].endswith("8777")


def test_visits_check_in_and_out(w):
    s = w.sales_executive
    c = w.customer(lat=17.385, lng=78.4867)
    from datetime import datetime
    v = s.post("/visits", customer_id=c, planned_at=datetime.now().astimezone().isoformat(), purpose="Show samples")["id"]
    s.post(f"/visits/{v}/checkin", want=403, lat=17.385, lng=78.4867)  # no location before consent
    s.post("/me/location-consent", agree=True)
    r = s.post(f"/visits/{v}/checkin", lat=17.385, lng=78.4867)
    assert r["on_site"]
    s.post(f"/visits/{v}/checkout", want=400, outcome="follow_up", notes="Wants a price", next_followup_on=SOON)  # what the customer said is missing
    s.post(f"/visits/{v}/checkout", want=400, outcome="follow_up", notes="Wants a price", feedback="Send it today")  # no follow-up date
    s.post(f"/visits/{v}/checkout", lat=17.385, lng=78.4867, outcome="follow_up", notes="Wants a price", feedback="Send it today", next_followup_on=SOON)
    assert s.doc("visit", v)["status"] == "completed"
    assert any(a["customer_id"] == c for a in s.get("/activities", status="open", size=200)["items"])


def test_collections_targets_incentives(w):
    m, s = w.sales_manager, w.sales_executive
    first = TODAY.replace(day=1)
    end = (first + timedelta(days=32)).replace(day=1) - timedelta(days=1)
    t = m.post("/targets", user_id=s.me["id"], starts_on=str(first), ends_on=str(end), target=1000)["id"]
    x = next(i for i in m.get("/targets")["items"] if i["id"] == t)
    assert x["achieved"] > 0
    m.post("/incentive-rules", name="Two percent", min_achievement=100, rate_pct=2)
    m.post(f"/targets/{t}/incentive", want=400)  # the rule counts once somebody else agreed to it
    r = w.owner.get("/incentive-rules")["items"][0]["id"]
    m.post(f"/incentive-rules/{r}/approve", want=403)
    w.owner.post(f"/incentive-rules/{r}/approve")
    n = m.post(f"/targets/{t}/incentive")["id"]
    while w.owner.doc("incentive", n)["status"] == "pending_approval":  # the manager, HR, then Accounts
        w.owner.approve("incentive", n)
    m.post(f"/targets/{t}/incentive", want=409)


def test_ledgers_cannot_be_edited(w):
    for table in ("stock_ledger", "audit_logs", "journal_lines"):
        with pytest.raises(Exception, match="can never be changed"):
            with engine.begin() as c:
                c.execute(text(f"delete from {table}"))


def test_audit_trail_names_the_person(w):
    pid = w.product("AUD-1")
    w.purchase_manager.put(f"/products/{pid}", {"sku": "AUD-1", "name": "Renamed", "unit_id": w.owner.get(f"/products/{pid}")["unit_id"], "list_price": 1200})
    h = w.owner.get(f"/history/product/{pid}")["items"]
    assert h[0]["by"] == "Purchase Manager" and h[0]["changes"]["name"] == ["Product AUD-1", "Renamed"]


def test_sign_in_safety(w):
    from tests.conftest import Api, PW
    c = w.storekeeper.c
    assert c.post("/api/leads", json={}, headers={"x-erp": ""}).status_code == 403  # another site cannot post
    c2 = Api("s1@supplier.test", portal=True).c
    r = c2.post("/api/auth/login", json={"email": "s1@supplier.test", "password": PW, "portal": False})
    assert r.status_code == 403
    for _ in range(5):
        c2.post("/api/auth/login", json={"email": "admin@alpha.test", "password": "wrong"})
    assert c2.post("/api/auth/login", json={"email": "admin@alpha.test", "password": PW}).status_code == 423
    c2.post("/api/auth/logout")
    assert c2.get("/api/auth/me").status_code == 401


def test_reset_link_works_once(w):
    c = w.owner.c
    c.post("/api/auth/forgot", json={"email": "seller2@alpha.test"})
    c.post("/api/auth/forgot", json={"email": "nobody@nowhere.test"})
    with SessionLocal() as db:
        body = db.scalar(text("select body from outbox_messages where to_address='seller2@alpha.test' order by id desc limit 1"))
        assert not db.scalar(text("select count(*) from outbox_messages where to_address='nobody@nowhere.test'"))
    token = body.split("token=")[1].split()[0]
    from tests.conftest import PW
    assert c.post("/api/auth/reset", json={"token": token, "password": "short"}).status_code == 400
    assert c.post("/api/auth/reset", json={"token": token, "password": PW}).status_code == 200
    assert c.post("/api/auth/reset", json={"token": token, "password": PW}).status_code == 400
    assert w.seller2.c.get("/api/auth/me").status_code == 401


def test_scheduled_work(w):
    pid = w.product("JOB-1")
    w.stock(pid, 5)
    o = w.order(pid, 5)
    po = make_po(w, pid, 1)
    with engine.begin() as c:
        c.execute(text("update stock_reservations set expires_at = now() - interval '1 day' where order_id=:o"), {"o": o})
        c.execute(text("update purchase_orders set expected_on = current_date - 3, promised_on = null where id=:p"), {"p": po})
    jobs.run_sweep()
    assert w.bal(pid)["free"] == 5
    titles = [n["title"] for n in w.purchase_executive.get("/notifications")["items"]]
    assert any("is late" in t for t in titles)
    count = len(titles)
    jobs.run_sweep()
    assert len(w.purchase_executive.get("/notifications")["items"]) == count  # no repeats
    assert w.owner.get("/reports/valuation_history")["items"]


def test_live_updates_reach_only_the_right_people(w):
    from app.main import app
    from tests.conftest import PW
    from fastapi.testclient import TestClient
    with TestClient(app, headers={"x-erp": "1"}) as c:
        for mail, portal in (("s2@supplier.test", True), ("owner@alpha.test", False)):
            c.cookies.clear()
            assert c.post("/api/auth/login", json={"email": mail, "password": PW, "portal": portal}).status_code == 200
            with c.websocket_connect("/api/live", headers={"cookie": f"erp_session={c.cookies['erp_session']}"}) as ws:
                import time
                time.sleep(1.5)
                pid = w.product(f"WS-{portal}")
                po = make_po(w, pid, 1)  # for supplier 1
                ws.send_text("ping")
                got = []
                time.sleep(1)
                ws.send_text("ping")
                pongs = 0
                while pongs < 2:
                    m = ws.receive_json()
                    pongs += m["topic"] == "pong"
                    got.append((m["topic"], m.get("id")))
                assert (("po", po) in got) is (not portal), got


def test_draft_can_be_reopened_and_needs_no_discount(w):
    """A line without a discount is accepted, and a draft returns what the edit form needs."""
    pid = w.product("PLAIN-1")
    k = w.sales_executive.post("/customers", name="Plain Traders", phone="9833333333", email="plain@buyers.test")["id"]
    o = w.sales_executive.post("/orders", customer_id=k, warehouse_id=w.wh, items=[dict(product_id=pid, qty=2, unit_price=100)])["id"]
    d = w.sales_executive.doc("order", o)
    assert d["status"] == "draft" and d["edit"]["customer_id"] == k and d["edit"]["items"][0]["product_id"] == pid


def test_owner_sees_what_is_left_to_set_up(w):
    steps = {x["label"]: x["done"] for x in w.owner.get("/dashboards/owner")["start"]}
    assert not steps or steps["Your team"]


def test_database_addresses_from_hosts():
    from app.db import driver
    assert driver("postgres://u:p@h/d") == "postgresql+psycopg://u:p@h/d"
    assert driver("postgresql://u:p@ep-a-1-pooler.ap-southeast-1.aws.neon.tech/d?sslmode=require") == "postgresql+psycopg://u:p@ep-a-1.ap-southeast-1.aws.neon.tech/d?sslmode=require"
    assert driver("postgresql+psycopg://u:p@h/d") == "postgresql+psycopg://u:p@h/d"
