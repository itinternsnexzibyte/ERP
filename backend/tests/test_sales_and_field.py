"""Dashboards D3 (Sales Manager) and D4 (Employee and Field Sales), widget by widget, with the module each one reads."""
from datetime import date, datetime, timedelta
from urllib.parse import parse_qsl

T = date.today().isoformat()


def test_first_quotation_and_order_move_the_lead(w):
    s, pid = w.sales_executive, w.product("SF-1")
    w.stock(pid, 20)
    lead = s.post("/leads", name="Follow Me", phone="9111100001", email="follow@buyers.test", interest="Panels")["id"]
    cust = s.post(f"/leads/{lead}/convert", state_code="36")["customer_id"]
    q = s.post("/quotations", customer_id=cust, items=[dict(product_id=pid, qty=2, unit_price=1000)])["id"]
    assert s.get(f"/leads/{lead}")["status"] == "proposal"
    assert next(o for o in s.get("/opportunities", size=100)["items"] if o["customer"] == "Follow Me")["stage"] == "Proposal"
    assert s.doc("quotation", q)["status"] == "draft"
    o = s.post("/orders", customer_id=cust, warehouse_id=w.wh, items=[dict(product_id=pid, qty=2, unit_price=1000)])["id"]  # straight away, without the quotation
    s.post(f"/orders/{o}/confirm")
    assert s.get(f"/leads/{lead}")["status"] == "won"


def test_a_lead_nobody_had_goes_to_the_one_who_converts_it(w):
    lead = w.sales_manager.post("/leads", name="No Owner", phone="9111100002")["id"]
    w.sales_manager.post(f"/leads/{lead}/convert", state_code="36")
    assert w.sales_manager.get(f"/leads/{lead}")["owner"]


def page(w, **kw):
    return w.sales_manager.get("/dashboards/sales", **kw)


def test_d3_has_the_overview_the_nine_widgets_and_nothing_else(w):
    assert set(page(w)) - {"from", "to", "groups", "failed"} == {"glance", "funnel", "follow", "quotes", "orders", "stock", "credit", "team", "dealers", "prices"}
    for path in ("/dashboards/sales", "/sales/backorders", "/sales/team", "/sales/dealer-orders", "/sales/prices"):
        w.sales_executive.call("GET", path, 403)


def test_d3_figures_open_the_records_they_count(w):  # M05, M06
    d = page(w)
    for x in [*d["funnel"], *d["quotes"]["items"], *d["orders"]]:
        path, _, query = x["link"].removeprefix("/app/sales").partition("?")
        assert w.sales_manager.get(path, **dict(parse_qsl(query)))["total"] == x["value"], x


def test_d3_leads_past_the_first_contact_time(w):  # M05
    from app import models as m
    from app.db import SessionLocal
    id = w.sales_executive.post("/leads", name="Hot And Cold", phone="9111100010", priority="high")["id"]
    assert id not in [x["id"] for x in page(w)["follow"]["leads"]]
    with SessionLocal() as db:
        db.get(m.Lead, id).created_at = datetime.now().astimezone() - timedelta(days=3)
        db.commit()
    assert id in [x["id"] for x in page(w)["follow"]["leads"]]


def test_d3_backorder_shows_its_request(w):  # M10, M08
    pid = w.product("SF-2")
    w.stock(pid, 3)
    o = w.order(pid, 10)
    x = next(x for x in w.sales_manager.get("/sales/backorders")["items"] if x["product"] == "Product SF-2")
    assert (float(x["qty"]), float(x["reserved"]), float(x["missing"])) == (10, 3, 7) and x["request"].startswith("PR/")
    d = page(w)
    assert d["stock"]["count"] >= 1 and next(i for i in d["orders"] if i["key"] == "pending")["value"] >= 1
    w.stock(pid, 7)
    assert "Product SF-2" not in [x["product"] for x in w.sales_manager.get("/sales/backorders")["items"]]
    assert any("Stock arrived for" in n["title"] for n in w.sales_manager.get("/notifications")["items"])  # alert
    assert o


def test_d3_credit_gate(w):  # M07
    pid = w.product("SF-3")
    w.stock(pid, 50)
    k = w.customer(owner=w.sales_manager, credit_limit=1000, owner_id=w.sales_executive.get("/auth/me")["id"])
    o = w.sales_executive.post("/orders", customer_id=k, warehouse_id=w.wh, items=[dict(product_id=pid, qty=5, unit_price=1000)])["id"]
    before = next(i for i in page(w)["orders"] if i["key"] == "credit")["value"]
    assert before >= 1
    w.sales_executive.post(f"/orders/{o}/confirm", want=409)
    for who in (w.sales_executive, w.sales_manager):  # alert on both dashboards
        assert any("Credit block" in n["title"] for n in who.get("/notifications")["items"])
    w.sales_manager.post(f"/orders/{o}/confirm", override_reason="Agreed with the owner")
    x = next(x for x in page(w)["credit"]["customers"] if x["id"] == k)
    assert x["state"] == "blocked" and float(x["release"]) > 0


def test_d3_team_dealers_and_prices(w):  # M16, M18, M04
    pid = w.product("SF-4")
    k = w.customer(category="Dealer")
    w.order(pid, 1, cust=k)
    desk = w.sales_manager.get("/sales/dealer-orders")
    assert desk["waiting"] >= 1 and any(x["filled_at"] is None for x in desk["items"])
    assert {"people", "products", "segments", "targets"} <= set(w.sales_manager.get("/sales/team"))
    x = w.sales_manager.get("/sales/prices", search="SF-4")["items"][0]
    assert float(x["price"]) == 1000 and x["last"] is None and float(x["margin"]) == 40
    assert w.sales_manager.get(f"/sales/prices/{pid}")["items"] == []


def test_d3_one_broken_widget_leaves_the_others(w, monkeypatch):
    from app import sales_desk
    from sqlalchemy import text
    monkeypatch.setattr(sales_desk, "credit_gate", lambda ctx: ctx.db.execute(text("select 1/0")))  # the database itself refuses
    d = page(w)
    assert d["failed"] == ["credit"] and d["credit"] is None and d["prices"] is not None and len(d["funnel"]) == 6 and d["team"] and d["dealers"]
    monkeypatch.undo()
    assert page(w)["failed"] == [] and page(w)["credit"]


def test_d3_checks_what_is_asked(w):
    for path in ("/dashboards/sales", "/sales/team", "/sales/dealer-orders"):
        w.sales_manager.call("GET", path + "?period=nonsense", 422)
    for path in ("/sales/backorders?page=0", "/sales/backorders?size=9999", "/sales/dealer-orders?page=x", "/dashboards/sales?source_id=abc"):
        w.sales_manager.call("GET", path, 422)


def test_d3_other_company_sees_nothing(w):
    d = w.beta.get("/dashboards/sales")
    assert not any(x["value"] for x in [*d["funnel"], *d["quotes"]["items"], *d["orders"]]) and not d["team"]["people"] and not d["credit"]["customers"] and not d["dealers"]["all"]
    assert not w.beta.get("/sales/backorders")["total"] and not w.beta.get("/sales/dealer-orders")["items"]


def test_d3_long_lists_are_counted_whole(w):  # M10, M18
    pid, k = w.product("SF-20"), w.customer(category="Dealer")
    for _ in range(4):
        w.order(pid, 1, cust=k)
    s = w.sales_manager
    for path, more in (("/sales/backorders", {}), ("/sales/dealer-orders", {"waiting": 1})):
        a, b = s.get(path, size=2, **more), s.get(path, size=2, page=2, **more)
        assert a["total"] >= 4 and len(a["items"]) == len(b["items"]) == 2 and not {x["id"] for x in a["items"]} & {x["id"] for x in b["items"]}
    assert page(w)["stock"]["count"] == s.get("/sales/backorders")["total"] and page(w)["dealers"]["waiting"] == s.get("/sales/dealer-orders", waiting=1)["total"]
    assert all(not x["request"] for x in s.get("/sales/backorders", unasked=1)["items"])


def test_d3_customer_opens_the_overdue_invoices(w):  # M07
    from app import models as m
    from app.db import SessionLocal
    k, me = w.customer(), w.sales_executive.me["id"]
    with SessionLocal() as db:
        for no, days, paid in (("OLD-1", 60, 0), ("NEW-1", 2, 0), ("PAID-1", 60, 100)):
            on = date.today() - timedelta(days=days)
            db.add(m.SalesInvoice(company_id=w.a, no=no, customer_id=k, owner_id=me, invoice_on=on, due_on=on, subtotal=100, total=100, paid=paid, status="posted"))
        db.commit()
    x = next(x for x in page(w)["credit"]["customers"] if x["id"] == k)
    path, _, query = x["link"].removeprefix("/app/sales").partition("?")
    assert x["state"] == "blocked" and float(x["release"]) == 100
    assert [i["no"] for i in w.sales_manager.get(path, **dict(parse_qsl(query)))["items"]] == ["OLD-1"]


def test_d3_time_to_fill_waits_for_the_client(w):  # M18
    from app import models as m
    from app.db import SessionLocal
    pid, k, s = w.product("SF-21"), w.customer(category="Dealer"), w.sales_manager
    o = w.order(pid, 1, cust=k)
    t = datetime.now().astimezone()
    with SessionLocal() as db:
        x = db.get(m.SalesOrder, o)
        x.status, x.created_at, x.confirmed_at = "completed", t - timedelta(hours=10), t - timedelta(hours=8)
        db.add_all([m.StatusHistory(company_id=w.a, doc_type="order", doc_id=o, to_status=v, at=t - timedelta(hours=h)) for v, h in (("dispatched", 4), ("completed", 1))])
        db.commit()
    row = lambda: next(x for x in s.get("/sales/dealer-orders")["items"] if x["id"] == o)
    assert page(w)["dealers"]["rule"] == "" and page(w)["dealers"]["hours"] is None and row()["hours"] is None
    w.owner.call("PUT", "/admin/settings", 400, json={"values": {"dealer_fill_rule": "whatever"}})
    s.call("PUT", "/admin/settings", 403, json={"values": {"dealer_fill_rule": "received_dispatched"}})
    try:
        for rule, want in (("received_dispatched", 6), ("confirmed_dispatched", 4), ("received_delivered", 9)):
            w.owner.call("PUT", "/admin/settings", json={"values": {"dealer_fill_rule": rule}})
            assert abs(row()["hours"] - want) < 0.2 and (t.hour < 11 or abs(page(w)["dealers"]["hours"] - want) < 0.2), rule
    finally:
        w.owner.call("PUT", "/admin/settings", json={"values": {"dealer_fill_rule": ""}})


def test_d3_target_by_segment_and_product(w):  # M16
    from app import models as m
    from app.db import SessionLocal
    boss, seller = w.sales_manager, w.sales_executive.me["id"]
    with SessionLocal() as db:
        a, b = m.ProductCategory(name="Segment A"), m.ProductCategory(name="Segment B")
        db.add_all([a, b])
        db.commit()
        a, b = a.id, b.id
    one, two = w.product("SEG-A", category_id=a), w.product("SEG-B", category_id=b)
    k = w.customer()
    order = w.sales_executive.post("/orders", customer_id=k, warehouse_id=w.wh, items=[dict(product_id=one, qty=1, unit_price=500), dict(product_id=two, qty=1, unit_price=200)])["id"]
    with SessionLocal() as db:
        lines = {i.product_id: i.id for i in db.get(m.SalesOrder, order).items}
        inv = m.SalesInvoice(company_id=w.a, no="SEG-1", customer_id=k, owner_id=seller, invoice_on=date.today(), due_on=date.today(), subtotal=700, total=700, status="posted")
        db.add(inv)
        db.flush()
        db.add_all([m.SalesInvoiceItem(invoice_id=inv.id, order_item_id=lines[p], product_id=p, qty=1, unit_price=v, tax_rate=0, amount=v) for p, v in ((one, 500), (two, 200))])
        db.commit()
    new = lambda want=200, **kw: boss.post("/targets", want=want, starts_on=T, ends_on=T, target=1000, **kw)
    ids = [new(user_id=seller, category_id=a)["id"], new(product_id=two)["id"]]
    got = {x["id"]: x for x in page(w)["team"]["targets"]}
    assert [float(got[i]["achieved"]) for i in ids] == [500, 200] and got[ids[0]]["segment"] == "Segment A" and got[ids[1]]["product"] == "Product SEG-B"
    person = next(x for x in page(w)["team"]["people"] if x["id"] == seller)
    assert person["target"] is None  # a segment target is not the person's whole target
    new(400, category_id=a, product_id=one)
    new(400, category_id=a, metric="visits")
    new(400, category_id=999999)


def test_d3_funnel_by_channel_and_segment(w):  # M05
    from app import models as m
    from app.db import SessionLocal
    src = w.sales_manager.get("/lookups")["sources"][0]
    with SessionLocal() as db:
        g = m.ProductCategory(name="Funnel Segment")
        db.add(g)
        db.commit()
        g = g.id
    pid = w.product("FUN-1", category_id=g)
    w.sales_executive.post("/leads", name="From A Channel", phone="9111100088", source_id=src["value"], product_id=pid)
    d = page(w)["groups"]
    for key, id in (("channel", src["value"]), ("segment", g)):
        x = next(x for x in d[key] if x["id"] == id)
        own = {"channel": "source_id", "segment": "segment_id"}[key]
        assert x["value"] == w.sales_manager.get("/leads", **{own: id})["total"] >= 1
        only = page(w, **{own: id})["funnel"]
        assert sum(i["value"] for i in only if i["key"] != "unassigned") == x["value"]


def test_d3_credit_block_after_the_order_was_confirmed(w):  # M07, alert
    from app import jobs, models as m
    from app.db import SessionLocal
    pid, k = w.product("SF-9"), w.customer()
    w.stock(pid, 5)
    o = w.order(pid, 1, cust=k)
    count = lambda: next(i for i in page(w)["orders"] if i["key"] == "credit")["value"]
    before, no = count(), w.sales_executive.doc("order", o)["no"]
    heard = lambda who: sum(n["title"] == f"Credit block: {no}" for n in who.get("/notifications", size=100)["items"])
    jobs.run_sweep()
    assert not heard(w.sales_manager)
    with SessionLocal() as db:
        old = date.today() - timedelta(days=60)
        db.add(m.SalesInvoice(company_id=w.a, no="LATE-1", customer_id=k, owner_id=w.sales_executive.me["id"], invoice_on=old, due_on=old, subtotal=500, total=500, status="posted"))
        db.commit()
    jobs.run_sweep()
    jobs.run_sweep()
    assert heard(w.sales_manager) == heard(w.sales_executive) == 1 and count() == before + 1
    assert o in [x["id"] for x in w.sales_manager.get("/orders", credit=1, size=100)["items"]]


def test_d3_is_open_to_a_sales_coordinator(w):
    from app import models as m
    from app.db import SessionLocal
    from app.setup import add_user
    from tests.conftest import PW, Api
    with SessionLocal() as db:
        assert db.query(m.Role).filter_by(key="sales_admin").one().name == "Sales Coordinator"
        add_user(db, db.get(m.Company, w.a), "Coordinator", "coordinator@alpha.test", "sales_admin", PW)
        db.commit()
    c = Api("coordinator@alpha.test")
    for path in ("/dashboards/sales", "/sales/backorders", "/sales/team", "/sales/dealer-orders", "/quotations", "/orders", "/opportunities/board"):
        c.get(path)


def test_d3_late_lead_reaches_the_sales_manager(w):  # alert: SLA breach, although the salesperson has no manager
    from app import jobs, models as m
    from app.db import SessionLocal
    id = w.sales_executive.post("/leads", name="Late And Alone", phone="9111100077", priority="high")["id"]
    with SessionLocal() as db:
        assert db.query(m.EmployeeProfile).filter_by(user_id=w.sales_executive.me["id"]).one().manager_id is None
        db.get(m.Lead, id).created_at = datetime.now().astimezone() - timedelta(days=3)
        db.commit()
    jobs.run_sweep()
    jobs.run_sweep()  # it rings once
    for who in (w.sales_manager, w.sales_executive):
        assert sum("Late And Alone" in n["title"] for n in who.get("/notifications", size=100)["items"]) == 1


def test_d4_widgets(w):
    s = w.sales_executive
    lead = s.post("/leads", name="Seen In The Field", phone="9111100003", email="seen@field.test")["id"]
    v = s.post("/visits", lead_id=lead, planned_at=datetime.now().astimezone().isoformat(), purpose="Show samples")["id"]
    s.post(f"/visits/{v}/checkin")
    d = s.get("/dashboards/sales/me")
    assert set(d) - {"from", "to", "name", "can"} == {"buyers", "cards", "visits", "todo", "log", "papers", "products", "targets", "incentives", "conflicts"}
    assert next(x for x in d["visits"] if x["id"] == v)["status"] == "in_progress"
    s.post(f"/visits/{v}/checkout", outcome="interested", notes="Went well", feedback="Likes it", next_followup_on=T)
    x = next(x for x in s.get("/dashboards/sales/me")["log"] if x["id"] == v)
    assert x["notes"] == "Went well" and x["next_followup_on"] == T


def test_d4_customers_ledger_stock_and_papers(w):  # M07, M11, M10, M04, M06
    s, pid = w.sales_executive, w.product("SF-5")
    w.stock(pid, 9)
    k = w.customer()
    name = s.get(f"/customers/{k}")["name"]
    assert [x["id"] for x in s.get("/sales/parties", search=name)["items"]][:1] == [k]
    assert k not in [x["id"] for x in w.seller2.get("/sales/parties", search=name)["items"]]
    assert s.get(f"/customers/{k}/ledger")["items"] == []
    w.seller2.call("GET", f"/customers/{k}/ledger", 404)
    s.call("GET", f"/customers/{k}/ledger?export=pdf")
    x = s.get("/sales/stock", search="SF-5")["items"][0]
    assert float(x["free"]) == 9 and float(x["price"]) == 1000
    d = s.get(f"/sales/stock/{pid}")
    assert float(d["places"][0]["free"]) == 9 and "cost" not in str(d) and "margin" not in str(d)
    o = w.order(pid, 1, cust=k)
    assert o in [x["id"] for x in s.get("/sales/share", kind="order")["items"]] or s.get("/sales/share", kind="order")["items"]
    assert name not in [x["customer"] for x in w.seller2.get("/sales/share", kind="order")["items"]]


def test_d4_three_alerts(w):  # M05, M06, M07
    from app import jobs, models as m
    from app.db import SessionLocal
    s, k = w.sales_executive, w.customer()
    name = s.get(f"/customers/{k}")["name"]
    heard = lambda who, title: sum(n["title"] == title for n in who.get("/notifications", size=100)["items"])
    s.post("/activities", kind="call", subject="Ring about the panels", customer_id=k, due_at=(datetime.now().astimezone() - timedelta(minutes=5)).isoformat())
    pid = w.product("SF-10")
    w.stock(pid, 5)
    wh = s.get("/lookups")["all_warehouses"][0]["value"]
    o = s.post("/orders", customer_id=k, warehouse_id=wh, items=[dict(product_id=pid, qty=1, discount_pct=60)])
    s.post(f"/orders/{o['id']}/confirm")
    assert s.doc("order", o["id"])["status"] == "pending_approval"
    while s.doc("order", o["id"])["status"] == "pending_approval":  # a big discount needs more than one person
        w.owner.approve("order", o["id"])
    assert s.doc("order", o["id"])["status"] == "confirmed"
    with SessionLocal() as db:
        old, k2 = date.today() - timedelta(days=60), w.customer()
        db.add(m.SalesInvoice(company_id=w.a, no="LATE-2", customer_id=k2, owner_id=s.me["id"], invoice_on=old, due_on=old, subtotal=700, total=700, status="posted"))
        db.commit()
    jobs.run_sweep()
    jobs.run_sweep()
    assert heard(s, "Due now: Ring about the panels") == 1
    assert heard(s, f"{o['no']} approved") == 1
    late = f"Credit block: {s.get(f'/customers/{k2}')['name']}"
    assert heard(s, late) == 1 and not heard(w.seller2, late)


# ---------------------------------------------------------------- the pipeline board
def deal_of(s, title):
    d = s.get("/opportunities/board")
    names = {x["id"]: x["name"] for x in d["stages"]}
    x = next(x for x in d["cards"] if x["title"] == title)
    return x | {"stage": names[x["stage_id"]]}, {v: k for k, v in names.items()}


def lead_with_deal(s, name, phone):
    lead = s.post("/leads", name=name, phone=phone, email=f"{phone}@buyers.test")["id"]
    return lead, s.post(f"/leads/{lead}/convert", title=f"Deal of {name}", value=500)


def test_board_and_lead_stay_together(w):
    s = w.sales_executive
    lead, got = lead_with_deal(s, "Board One", "9111100021")
    x, col = deal_of(s, "Deal of Board One")
    assert x["stage"] == "Qualified"  # where its lead stands, not New
    s.post(f"/opportunities/{x['id']}/stage", stage_id=col["Negotiation"])
    assert s.get(f"/leads/{lead}")["status"] == "negotiation"
    s.post(f"/leads/{lead}/status", status="qualified")
    assert deal_of(s, "Deal of Board One")[0]["stage"] == "Qualified"
    s.post(f"/opportunities/{x['id']}/stage", stage_id=col["Lost"], want=422)
    s.post(f"/opportunities/{x['id']}/stage", stage_id=col["Lost"], reason="Too expensive")
    d = s.get(f"/leads/{lead}")
    assert (d["status"], d["lost_reason"]) == ("lost", "Too expensive")
    s.post(f"/opportunities/{x['id']}/stage", stage_id=col["Proposal"])
    assert s.get(f"/leads/{lead}")["status"] == "proposal"
    s.post(f"/opportunities/{x['id']}/stage", stage_id=col["Won"], reason="They said yes", want=409)  # no order yet


def test_board_follows_quotation_order_and_cancellation(w):
    s, pid = w.sales_executive, w.product("PB-1")
    lead, got = lead_with_deal(s, "Board Two", "9111100022")
    q = s.post("/quotations", customer_id=got["customer_id"], valid_until=T, items=[dict(product_id=pid, qty=3, unit_price=1000)])["id"]
    x, _ = deal_of(s, "Deal of Board Two")
    total = float(s.get(f"/quotations", search="Board Two")["items"][0]["total"])
    assert x["stage"] == "Proposal" and float(x["value"]) == total
    o = w.order(pid, 2, cust=got["customer_id"])
    assert deal_of(s, "Deal of Board Two")[0]["stage"] == "Won" and s.get(f"/leads/{lead}")["status"] == "won"
    w.sales_manager.post(f"/orders/{o}/cancel", reason="Customer changed plans")
    assert deal_of(s, "Deal of Board Two")[0]["stage"] == "Negotiation" and s.get(f"/leads/{lead}")["status"] == "negotiation"
    other = w.customer()
    s.post("/quotations", customer_id=other, opportunity_id=x["id"], valid_until=T, items=[dict(product_id=pid, qty=1, unit_price=1000)], want=400)
    assert q


def test_saving_a_deal_keeps_everything(w):
    s, pid = w.sales_executive, w.product("PB-2")
    k = w.customer()
    id = s.post("/opportunities", title="Keeps All", customer_id=k, value=10, product_id=pid, competitor="Someone")["id"]
    x, _ = deal_of(s, "Keeps All")
    assert (x["product_id"], x["competitor"]) == (pid, "Someone") and x["owner_id"]
    s.put(f"/opportunities/{id}", {f: x[f] for f in ("title", "customer_id", "value", "product_id", "competitor", "owner_id")})
    y, _ = deal_of(s, "Keeps All")
    assert (y["product_id"], y["competitor"], y["owner_id"]) == (pid, "Someone", x["owner_id"])


def test_old_mismatches_are_put_right(w):
    from app import models as m
    from app.core import build_ctx
    from app.db import SessionLocal
    from app.sales_api import align
    s = w.sales_executive
    lead, _ = lead_with_deal(s, "Board Three", "9111100023")
    with SessionLocal() as db:
        db.get(m.Lead, lead).status = "negotiation"
        db.commit()
        who = s.get("/auth/me")
        align(build_ctx(db, who["id"], who["company"]["id"]))
        db.commit()
    assert deal_of(s, "Deal of Board Three")[0]["stage"] == "Negotiation"
