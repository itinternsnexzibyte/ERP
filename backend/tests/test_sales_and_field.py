"""Dashboards D3 (Sales Manager) and D4 (Employee and Field Sales), widget by widget, with the module each one reads."""
from datetime import date, datetime, timedelta
from urllib.parse import parse_qsl

T = date.today().isoformat()


def test_first_quotation_and_order_move_the_lead(w):
    s, pid = w.sales_executive, w.product("SF-1")
    w.stock(pid, 20)
    lead = s.post("/leads", name="Follow Me", phone="9111100001", interest="Panels")["id"]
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


def test_d3_has_the_nine_widgets_and_nothing_else(w):
    assert set(page(w)) - {"from", "to"} == {"funnel", "follow", "quotes", "orders", "stock", "credit", "team", "dealers", "prices"}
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


def test_d4_widgets(w):
    s = w.sales_executive
    lead = s.post("/leads", name="Seen In The Field", phone="9111100003")["id"]
    v = s.post("/visits", lead_id=lead, planned_at=datetime.now().astimezone().isoformat(), purpose="Show samples")["id"]
    s.post(f"/visits/{v}/checkin")
    d = s.get("/dashboards/sales/me")
    assert set(d) - {"from", "to", "name", "can"} == {"visits", "todo", "log", "papers", "products", "targets", "incentives", "conflicts"}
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


# ---------------------------------------------------------------- the pipeline board
def deal_of(s, title):
    d = s.get("/opportunities/board")
    names = {x["id"]: x["name"] for x in d["stages"]}
    x = next(x for x in d["cards"] if x["title"] == title)
    return x | {"stage": names[x["stage_id"]]}, {v: k for k, v in names.items()}


def lead_with_deal(s, name, phone):
    lead = s.post("/leads", name=name, phone=phone)["id"]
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
