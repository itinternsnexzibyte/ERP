"""A quotation for more than is in stock raises a ticket, and Inventory is told."""


def quote(w, pid, qty, **kw):
    return w.sales_executive.post("/quotations", customer_id=w.customer(), items=[dict(product_id=pid, qty=qty, unit_price=1000, **kw)])


def told(who, text):
    return [n for n in who.get("/notifications")["items"] if text in n["title"] + (n["body"] or "")]


def test_short_quotation_raises_a_ticket(w):
    pid, full = w.product("NS-1"), w.product("NS-2")
    w.stock(pid, 4), w.stock(full, 50)
    q = w.sales_executive.post("/quotations", customer_id=w.customer(), items=[dict(product_id=pid, qty=10, unit_price=1000), dict(product_id=full, qty=5, unit_price=1000)])
    assert len(q["tickets"]) == 1  # only the product that is missing
    t = w.inventory_manager.doc("stock_ticket", q["tickets"][0]["id"])
    assert t["status"] == "open"
    row = next(x for x in w.inventory_manager.get("/m/stock_ticket")["items"] if x["id"] == t["id"])
    assert (float(row["needed"]), float(row["free"]), float(row["qty"])) == (10, 4, 6)
    n = told(w.inventory_manager, q["no"])
    assert len(n) == 1 and "10 asked, 4 in stock, 6 missing" in n[0]["body"] and n[0]["link"].endswith(f"/stock_ticket/{t['id']}")
    assert not told(w.purchase_manager, q["no"])
    d = w.sales_executive.doc("quotation", q["id"])
    a, b = d["lines"]
    assert (float(a["in_stock"]), float(a["out_stock"]), float(b["in_stock"]), float(b["out_stock"])) == (4, 6, 50, 0)
    assert [r["type"] for r in d["related"]] == ["stock_ticket"]
    assert w.sales_executive.call("GET", f"/pdf/quotation/{q['id']}") is not None

    # saved again without a change: no second ticket and no second message
    body = lambda n_: dict(customer_id=w.customer(), items=[dict(product_id=pid, qty=n_, unit_price=1000)])
    assert w.sales_executive.put(f"/quotations/{q['id']}", body(10))["tickets"] == q["tickets"]
    assert len(told(w.inventory_manager, q["no"])) == 1
    # asked for more: the same ticket grows and Inventory hears it
    assert w.sales_executive.put(f"/quotations/{q['id']}", body(12))["tickets"] == q["tickets"]
    assert len(told(w.inventory_manager, q["no"])) == 2
    # asked for what is there: the ticket closes
    assert w.sales_executive.put(f"/quotations/{q['id']}", body(3))["tickets"] == []
    assert w.inventory_manager.doc("stock_ticket", t["id"])["status"] == "cancelled"


def test_enough_stock_raises_nothing(w):
    pid = w.product("NS-3")
    w.stock(pid, 10)
    assert quote(w, pid, 10)["tickets"] == []


def test_ticket_goes_to_purchase_and_closes_when_stock_arrives(w):
    pid = w.product("NS-4")
    q = quote(w, pid, 7)
    t = q["tickets"][0]["id"]
    w.sales_executive.call("POST", f"/m/stock_ticket/{t}/do/buy", 403, json=dict(warehouse=w.wh))
    w.inventory_manager.post(f"/m/stock_ticket/{t}/do/buy", warehouse=w.wh)
    r = [x for x in w.purchase_manager.get("/requisitions", size=100)["items"] if x["no"] in str(w.inventory_manager.doc("stock_ticket", t))]
    assert len(r) == 1
    assert told(w.sales_executive, "asked Purchase")
    w.stock(pid, 5)
    assert w.inventory_manager.doc("stock_ticket", t)["status"] == "buying"  # not enough yet
    w.stock(pid, 2)
    assert w.inventory_manager.doc("stock_ticket", t)["status"] == "available"
    assert told(w.sales_executive, f"Now in stock for {q['no']}")


def test_cannot_get_it(w):
    t = quote(w, w.product("NS-5"), 2)["tickets"][0]["id"]
    w.inventory_manager.post(f"/m/stock_ticket/{t}/do/cannot", reason="No longer made")
    assert told(w.sales_executive, "No longer made")
