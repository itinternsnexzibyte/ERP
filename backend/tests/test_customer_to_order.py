"""The whole way from a new customer to quotation, order, dispatch and delivery, in ten tests."""
from datetime import date, timedelta

from tests.test_six_workspaces import edit

T = date.today()
SOON = T + timedelta(days=5)


def quote(w, pid, k, qty=2, disc=0, who=None, send=True):
    s = who or w.sales_executive
    q = s.post("/quotations", customer_id=k, items=[dict(product_id=pid, qty=qty, unit_price=1000, discount_pct=disc)])["id"]
    if send:
        s.post(f"/quotations/{q}/submit")
    return q


def status(w, kind, id):
    return w.sales_manager.doc(kind, id)["status"]


def pack(w, o, lines=None):
    s = w.inventory_manager
    p = s.post(f"/orders/{o}/pick")["id"]
    s.post(f"/picks/{p}/confirm", lines=[dict(id=x["id"], picked=x["qty"]) for x in s.doc("pick", p)["lines"]])
    k = s.post(f"/picks/{p}/pack", packages=1)["id"]
    return k, w.accountant.post(f"/packs/{k}/invoice")["id"]


def test_01_customer_with_people_addresses_and_no_double(w):
    s = w.sales_executive
    k = s.post("/customers", name="Lotus Interiors", phone="9444400001", email="buy@lotus.test", state_code="36", gstin="36AAACL1234C1Z5", pan="AAACL1234C",
               contacts=[dict(name="Anu", phone="9444400002"), dict(name="Ravi")], addresses=[dict(kind="billing", line="1 Main Road"), dict(kind="shipping", line="Site A"), dict(kind="shipping", line="Site B")])["id"]
    d = s.get(f"/customers/{k}")
    assert len(d["contacts"]) == 2 and [a["kind"] for a in d["addresses"]] == ["billing", "shipping", "shipping"] and d["pan"] == "AAACL1234C"
    s.post("/customers", want=409, name="Lotus Again", phone="9444400009", email="x@lotus.test", state_code="36", gstin="36AAACL1234C1Z5")
    s.post("/customers", want=422, name="Bad Number", email="y@lotus.test", state_code="36", gstin="12345")
    s.post("/customers", want=422, name="No Mail", state_code="36")


def test_02_customers_stay_with_their_seller(w):
    k = w.customer()
    w.seller2.get(f"/customers/{k}", 404)
    edit(w.sales_executive, k, city="Nizamabad")
    assert w.sales_manager.get(f"/customers/{k}")["city"] == "Nizamabad"


def test_03_quotation_adds_up(w):
    pid = w.product("CTO-1")
    q = quote(w, pid, w.customer(), qty=3, disc=10, send=False)
    x = next(r for r in w.sales_executive.get("/quotations")["items"] if r["id"] == q)
    assert float(x["total"]) == 3186  # 3 x 1000 less 10 %, and 18 % GST
    w.sales_executive.post("/quotations", want=422, customer_id=w.customer(), items=[dict(product_id=pid, qty=0)])


def test_04_large_discount_waits_for_manager_and_owner(w):
    q = quote(w, w.product("CTO-2", max_discount=5), w.customer(), disc=20)
    assert status(w, "quotation", q) == "pending_approval"
    w.sales_executive.post(f"/quotations/{q}/accept", want=409)
    w.sales_manager.approve("quotation", q)
    assert status(w, "quotation", q) == "pending_approval"  # 20 % also needs the owner
    w.owner.approve("quotation", q)
    assert status(w, "quotation", q) in ("approved", "sent")


def test_05_revision_replaces_the_old_quotation(w):
    s = w.sales_executive
    q = quote(w, w.product("CTO-3"), w.customer())
    new = s.post(f"/quotations/{q}/revise")["id"]
    a, b = w.sales_manager.doc("quotation", q), w.sales_manager.doc("quotation", new)
    assert new != q and b["status"] == "draft" and a["no"] == b["no"]
    s.post(f"/quotations/{new}/submit")
    assert status(w, "quotation", q) == "superseded"
    s.post(f"/quotations/{q}/convert", want=409, warehouse_id=w.wh)


def test_06_quotation_pdf_and_refusal(w):
    s = w.sales_executive
    q = quote(w, w.product("CTO-4"), w.customer())
    r = s.c.get(f"/api/pdf/quotation/{q}")
    assert r.status_code == 200 and r.content[:4] == b"%PDF"
    if status(w, "quotation", q) == "approved":
        s.post(f"/quotations/{q}/send")
    s.post(f"/quotations/{q}/decline", reason="Too dear")
    assert status(w, "quotation", q) == "rejected"
    s.post(f"/quotations/{q}/convert", want=409, warehouse_id=w.wh)


def test_07_accepted_quotation_becomes_one_order_and_holds_stock(w):
    s, pid = w.sales_executive, w.product("CTO-5")
    w.stock(pid, 10)
    q = quote(w, pid, w.customer(), qty=4)
    if status(w, "quotation", q) == "approved":
        s.post(f"/quotations/{q}/send")
    s.post(f"/quotations/{q}/accept")
    o = s.post(f"/quotations/{q}/convert", warehouse_id=w.wh, deliver_by=str(SOON))["id"]
    assert s.post(f"/quotations/{q}/convert", warehouse_id=w.wh)["id"] == o  # never twice
    assert float(w.bal(pid)["reserved"]) == 0
    s.post(f"/orders/{o}/confirm")
    b = w.bal(pid)
    assert (float(b["on_hand"]), float(b["reserved"]), float(b["free"])) == (10, 4, 6)


def test_08_change_day_and_cancel_give_the_stock_back(w):
    pid = w.product("CTO-6")
    w.stock(pid, 10)
    o = w.order(pid, 8, seller=w.sales_manager)
    line = w.sales_manager.doc("order", o)["lines"][0]["id"]
    w.sales_manager.post(f"/orders/{o}/amend", lines=[dict(id=line, qty=5)], reason="Smaller site")
    assert float(w.bal(pid)["reserved"]) == 5
    w.sales_manager.post(f"/orders/{o}/schedule", deliver_by=str(SOON), reason="Site not ready")
    w.sales_manager.post(f"/orders/{o}/cancel", want=422)  # a reason is needed
    w.sales_manager.post(f"/orders/{o}/cancel", reason="Site was stopped")
    assert float(w.bal(pid)["reserved"]) == 0 and status(w, "order", o) == "cancelled"


def test_09_what_is_short_waits_as_a_backorder(w):
    pid = w.product("CTO-7")
    w.stock(pid, 3)
    o = w.order(pid, 5)
    line = w.sales_manager.doc("order", o)["lines"][0]
    assert float(line["reserved"]) == 3 and float(line["waiting"]) == 2
    k, _ = pack(w, o)
    w.dispatch_executive.post(f"/packs/{k}/dispatch", transporter="Road Lines")
    assert status(w, "order", o) == "partially_dispatched"
    w.stock(pid, 2)
    if float(w.sales_manager.doc("order", o)["lines"][0]["waiting"]):
        w.sales_manager.post(f"/orders/{o}/allocate")
    k, _ = pack(w, o)
    w.dispatch_executive.post(f"/packs/{k}/dispatch", transporter="Road Lines")
    assert status(w, "order", o) in ("dispatched", "completed") and float(w.bal(pid)["on_hand"]) == 0


def test_10_order_to_delivery(w):
    pid, cust = w.product("CTO-8"), w.customer()
    w.stock(pid, 6)
    o = w.order(pid, 2, cust)
    k, inv = pack(w, o)
    assert float(w.bal(pid)["on_hand"]) == 6  # only dispatch takes goods out
    d = w.dispatch_executive.post(f"/packs/{k}/dispatch", transporter="Road Lines", vehicle_no="TS09AB1234", driver="Kiran")["id"]
    w.dispatch_executive.post(f"/packs/{k}/dispatch", want=409, transporter="Road Lines")
    w.dispatch_executive.post(f"/dispatches/{d}/deliver", received_by="Site guard")
    assert float(w.bal(pid)["on_hand"]) == 4 and status(w, "dispatch", d) == "delivered"
    c = w.sales_executive.get(f"/customers/{cust}")
    assert [x["id"] for x in c["orders"]] == [o] and [x["id"] for x in c["invoices"]] == [inv] and float(c["credit"]["outstanding"]) == 2360
    row = next(x for x in w.sales_manager.get("/reports/dispatch_register")["items"] if x["vehicle"] == "TS09AB1234")
    assert row["driver"] == "Kiran" and row["receiver"] == "Site guard"
