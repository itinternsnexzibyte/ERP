"""The first live demonstration, end to end: shortage, RFQ, quotations, approval, PO, receipt, dispatch, collection, payment."""
from datetime import date, timedelta

TODAY = date.today()
SOON = str(TODAY + timedelta(days=5))


def ship_order(w, oid):
    pick = w.storekeeper.post(f"/orders/{oid}/pick")["id"]
    d = w.storekeeper.doc("pick", pick)
    w.storekeeper.post(f"/picks/{pick}/confirm", lines=[dict(id=l["id"], picked=l["qty"]) for l in d["lines"]])
    pack = w.storekeeper.post(f"/picks/{pick}/pack", packages=1)["id"]
    w.dispatch_executive.post(f"/packs/{pack}/dispatch", want=409, transporter="Road Lines")  # no invoice, no dispatch
    inv = w.accountant.post(f"/packs/{pack}/invoice", eway_no="123456789012")["id"]
    out = w.dispatch_executive.post(f"/packs/{pack}/dispatch", transporter="Road Lines", vehicle_no="TS09AB1234")["id"]
    return inv, out


def test_full_demonstration(w):
    pid = w.product("DEMO-1")
    w.stock(pid, 10)
    s = w.sales_executive
    # lead, customer, quotation, order
    lead = s.post("/leads", name="Asha Rao", company_name="Rao Interiors", phone="9811111111", expected_value=50000, priority="high")["id"]
    s.post(f"/leads/{lead}/status", status="contacted")
    s.post(f"/leads/{lead}/status", status="qualified")
    got = s.post(f"/leads/{lead}/convert", title="Showroom panels", value=50000)
    cust = got["customer_id"]
    q = s.post("/quotations", customer_id=cust, opportunity_id=got.get("opportunity_id"), valid_until=SOON, items=[dict(product_id=pid, qty=25, unit_price=1000, discount_pct=10)])["id"]
    s.post(f"/quotations/{q}/submit")
    assert s.doc("quotation", q)["status"] == "pending_approval"
    assert not any(a["key"] == "approve" for a in s.doc("quotation", q)["actions"])
    w.sales_manager.approve("quotation", q)
    s.post(f"/quotations/{q}/send")
    s.post(f"/quotations/{q}/accept")
    oid = s.post(f"/quotations/{q}/convert", warehouse_id=w.wh, deliver_by=SOON)["id"]
    s.post(f"/orders/{oid}/confirm")
    assert s.get(f"/leads/{lead}")["status"] == "won"
    b = w.bal(pid)
    assert (b["on_hand"], b["reserved"], b["free"]) == (10, 10, 0)
    # the shortage became a requisition for exactly what is missing
    d = s.doc("order", oid)
    pr = next(r for r in d["related"] if r["type"] == "requisition")["id"]
    d = w.purchase_executive.doc("requisition", pr)
    assert d["lines"][0]["qty"] == 15 and d["status"] == "pending_approval"
    w.purchase_manager.approve("requisition", pr)
    # RFQ to three suppliers; two answer, one declines
    buyer = w.purchase_executive
    rfq = buyer.post("/rfqs", requisition_id=pr, supplier_ids=[w.s1, w.s2, w.s3], respond_by=SOON)["id"]
    w.p1.get(f"/portal/docs/rfq/{rfq}", 404)  # not sent yet
    buyer.post(f"/rfqs/{rfq}/send")
    ask = dict(delivery_days=5, payment_days=30, valid_until=SOON)
    w.p1.post(f"/portal/rfqs/{rfq}/quote", **ask, freight=100, items=[dict(product_id=pid, unit_price=500, tax_rate=18)])
    w.p2.post(f"/portal/rfqs/{rfq}/quote", **ask, items=[dict(product_id=pid, unit_price=650, tax_rate=18)])
    w.p3.post(f"/portal/rfqs/{rfq}/decline", reason="No capacity")
    cmp = buyer.get(f"/rfqs/{rfq}/comparison")
    assert len(cmp["quotes"]) == 2 and cmp["quotes"][0]["supplier_id"] == w.s1
    text = str(w.p2.get(f"/portal/docs/rfq/{rfq}"))
    assert "First Supply" not in text and "500" not in text.replace("6500", "")  # no competitor's name or price
    best = cmp["quotes"][0]["id"]
    buyer.post(f"/rfqs/{rfq}/select", quotation_id=best, reason="Lowest landed cost")
    w.purchase_manager.approve("rfq", rfq)
    po = buyer.post(f"/rfqs/{rfq}/order")["id"]
    w.p1.get(f"/portal/docs/po/{po}", 404)
    buyer.post(f"/purchase-orders/{po}/submit")
    assert buyer.doc("po", po)["status"] == "sent"  # under the approval limit
    # supplier side
    w.p2.get(f"/portal/docs/po/{po}", 404)
    before = w.bal(pid)["on_hand"]
    w.p1.post(f"/portal/orders/{po}/confirm", promised_on=SOON)
    line = w.p1.doc("po", po, portal=True)["lines"][0]
    w.p1.post(f"/portal/orders/{po}/ship", shipped_on=str(TODAY), expected_on=SOON, transporter="Fast Freight", lines=[dict(po_item_id=line["id"], qty=15)])
    assert w.bal(pid)["on_hand"] == before  # a supplier update never moves stock
    # receipt in two parts, second part completes the order
    g = w.storekeeper.post("/grns", po_id=po, challan_no="CH-1", items=[dict(po_item_id=line["id"], received=10, accepted=9, damaged=1)])["id"]
    assert w.bal(pid)["on_hand"] == before
    w.storekeeper.post(f"/grns/{g}/post", want=403)
    w.warehouse_supervisor.post(f"/grns/{g}/inspect", items=[dict(po_item_id=line["id"], received=10, accepted=9, damaged=1)])
    w.stock_controller.post(f"/grns/{g}/approve")
    w.stock_controller.post(f"/grns/{g}/post")
    w.stock_controller.post(f"/grns/{g}/post", want=409)  # posting twice changes nothing
    b = w.bal(pid)
    assert (b["on_hand"], b["reserved"], b["damaged"]) == (19, 19, 1)  # went straight to the waiting order
    g2 = w.storekeeper.post("/grns", po_id=po, items=[dict(po_item_id=line["id"], received=6, accepted=6)])["id"]
    w.warehouse_supervisor.post(f"/grns/{g2}/inspect", items=[dict(po_item_id=line["id"], received=6, accepted=6)])
    w.stock_controller.post(f"/grns/{g2}/approve")
    w.stock_controller.post(f"/grns/{g2}/post")
    assert w.bal(pid)["reserved"] == 25
    assert buyer.doc("po", po)["status"] == "fully_received"
    # supplier invoice, matched, verified, posted, paid
    inv = w.p1.post("/portal/invoices", po_id=po, invoice_no="FS-101", invoice_on=str(TODAY), charges=100, items=[dict(po_item_id=line["id"], qty=15, unit_price=500, tax_amount=1350)])["id"]
    assert buyer.doc("supplier_invoice", inv)["status"] == "matched"
    w.p1.post("/portal/invoices", want=409, po_id=po, invoice_no="fs 101", invoice_on=str(TODAY), items=[dict(po_item_id=line["id"], qty=1, unit_price=500, tax_amount=90)])
    buyer.post(f"/supplier-invoices/{inv}/verify")
    w.accountant.post(f"/supplier-invoices/{inv}/post")
    total = w.accountant.doc("supplier_invoice", inv)["totals"][-1]["value"]
    assert total == 15 * 500 * 1.18 + 100
    w.accountant.post(f"/supplier-invoices/{inv}/pay", amount=total, paid_on=str(TODAY), method="bank", reference="UTR1")
    assert w.p1.doc("supplier_invoice", inv, portal=True)["status"] == "paid"
    # dispatch, delivery and collection
    sale, out = ship_order(w, oid)
    b = w.bal(pid)
    assert (b["on_hand"], b["reserved"]) == (0, 0)
    w.dispatch_executive.post(f"/dispatches/{out}/deliver", received_by="Asha Rao")
    x = w.accountant.doc("invoice", sale)
    assert x["totals"][-1]["value"] == 25 * 900 * 1.18
    w.accountant.post("/receipts", customer_id=cust, received_on=str(TODAY), method="upi", reference="U1", amount=25 * 900 * 1.18)
    assert w.accountant.doc("invoice", sale)["status"] == "paid"
    assert s.doc("order", oid)["status"] in ("completed", "dispatched")
    books(w)


def books(w):
    r = w.owner.get("/accounts/summary")
    assert all(c["ok"] for c in r["checks"]), r["checks"]
    rec = w.owner.get("/reports/reconciliation")
    assert all(i["diff"] == 0 for i in rec["items"]), rec["items"]


def test_every_screen_and_report_answers(w):
    o = w.owner
    for d in ("owner", "sales", "sales/me", "inventory", "warehouse", "purchase", "purchase/me", "accounts"):
        for period in ("today", "month", "quarter", "year"):
            assert o.get(f"/dashboards/{d}", period=period)
    for r in o.get("/reports")["items"]:
        got = o.get(f"/reports/{r['key']}")
        assert got["columns"], r["key"]
    for r in ("sales_orders", "stock_valuation"):
        for f in ("csv", "xlsx", "pdf"):
            assert len(o.get(f"/reports/{r}", export=f).content) > 50
    lists = """leads customers opportunities opportunities/board activities visits quotations orders outstanding collections targets incentive-rules incentives products warehouses stock stock/ledger stock/batches stock/serials reservations grns expected-receipts
      picks packs dispatches sales-returns transfers adjustments counts reorder tasks suppliers requisitions rfqs purchase-orders deliveries supplier-invoices purchase-returns invoices receipts payments journals accounts/summary approvals notifications lookups
      admin/users admin/roles admin/settings admin/audit admin/outbox admin/teams admin/price-lists""".split()
    for path in lists:
        o.get(f"/{path}")
    for path in ("leads", "orders", "stock", "purchase-orders", "invoices"):
        assert o.get(f"/{path}", export="xlsx").content[:2] == b"PK"
    for path in ("dashboard", "orders", "rfqs", "invoices", "payments", "returns", "profile"):
        w.p1.get(f"/portal/{path}")
    seen = set()
    for path, kind in (("quotations", "quotation"), ("orders", "order"), ("invoices", "invoice"), ("requisitions", "requisition"), ("rfqs", "rfq"), ("purchase-orders", "po"), ("grns", "grn"), ("dispatches", "dispatch"), ("picks", "pick"), ("packs", "pack")):
        d = o.doc(kind, o.get(f"/{path}")["items"][0]["id"])
        assert d["pdf"], kind
        assert o.get(d["pdf"]).content[:4] == b"%PDF", kind
        seen.add(kind)
    assert len(seen) == 10
    assert o.get("/search", q="Rao")["items"]
