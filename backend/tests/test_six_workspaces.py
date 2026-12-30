"""The six connected workspaces: requests that somebody else decides, the three supplier roles, and what the portal may show."""
import re
from datetime import date

import pytest

from app import models as m
from app.db import SessionLocal
from app.setup import add_user
from tests.conftest import PW, Api
from tests.test_rules import SOON, make_po, receive

T = date.today()


@pytest.fixture(scope="module", autouse=True)
def field_and_marketing(w):
    for role in ("field_executive", "marketing_manager"):
        setattr(w, role, login(w, role, role))


def login(w, name, role, **more):
    with SessionLocal() as db:
        add_user(db, db.get(m.Company, w.a), name.title(), f"{name}@alpha.test", role, PW, **more)
        db.commit()
    return Api(f"{name}@alpha.test", portal=role.startswith("supplier"))


def edit(api, id, **more):
    k = api.get(f"/customers/{id}")
    keep = ("name", "category", "gstin", "phone", "email", "state_code", "city", "credit_limit", "payment_days", "owner_id", "notes", "contacts", "addresses")
    return api.put(f"/customers/{id}", {**{f: k[f] for f in keep}, "force": True, **more})


def test_credit_terms_wait_for_the_owner(w):
    k = w.customer(owner=w.sales_manager, credit_limit=1000)
    r = edit(w.sales_manager, k, credit_limit=9000, city="Warangal")
    now = w.sales_manager.get(f"/customers/{k}")
    assert "wait for approval" in r["message"] and float(now["credit_limit"]) == 1000 and now["city"] == "Warangal"
    x = w.sales_manager.get("/m/credit_change")["items"][0]
    w.sales_manager.post(f"/customers/{k}/credit", want=409, credit_limit=5000, payment_days=30, reason="Again")
    assert not any(a["key"] == "approve" for a in w.sales_manager.doc("credit_change", x["id"])["actions"])
    w.owner.approve("credit_change", x["id"])
    assert float(w.sales_manager.get(f"/customers/{k}")["credit_limit"]) == 9000
    edit(w.owner, k, credit_limit=50)  # the owner needs nobody
    assert float(w.owner.get(f"/customers/{k}")["credit_limit"]) == 50


def test_salesperson_asks_for_a_credit_release(w):
    pid = w.product("REL-1")
    w.stock(pid, 20)
    k = w.customer(owner=w.sales_manager, credit_limit=500, owner_id=w.sales_executive.me["id"])
    s = w.sales_executive
    o = w.order(pid, 2, k, confirm=False)
    s.post(f"/orders/{o}/confirm", want=409)
    assert any(a["key"] == "release" for a in s.doc("order", o)["actions"])
    s.post(f"/orders/{o}/credit-release", reason="Cheque comes on Monday")
    s.post(f"/orders/{o}/credit-release", want=409, reason="Twice")
    r = w.sales_manager.get("/m/credit_release")["items"][0]
    s.post(f"/orders/{o}/confirm", want=409)
    w.sales_manager.approve("credit_release", r["id"])
    s.post(f"/orders/{o}/confirm")
    d = s.doc("order", o)
    assert d["status"] == "confirmed" and "Cheque comes on Monday" in str(d["facts"])
    with SessionLocal() as db:
        assert db.get(m.SalesOrder, o).credit_override_by == w.sales_manager.me["id"]


def test_cancelling_a_sent_order_needs_approval(w):
    b, pid = w.purchase_executive, w.product("CAN-1")
    po = make_po(w, pid, 3, 100)
    assert "sent for approval" in b.post(f"/purchase-orders/{po}/cancel", reason="Not needed any more")["message"]
    assert b.doc("po", po)["status"] != "cancelled"
    x = b.get("/m/po_cancel")["items"][0]
    w.purchase_manager.approve("po_cancel", x["id"])
    assert b.doc("po", po)["status"] == "cancelled"
    draft = make_po(w, pid, 1, 100, send=False)
    b.post(f"/purchase-orders/{draft}/cancel", reason="Typed twice")
    assert b.doc("po", draft)["status"] == "cancelled"


def test_money_collected_in_the_field(w):
    f, pid = w.field_executive, w.product("COL-1")
    w.stock(pid, 5)
    k = w.customer(owner=f)
    entry = dict(customer_id=k, on_date=str(T), amount=750, method="cheque", reference="CHQ 0042")
    x = f.post("/m/field_receipt", **entry)["id"]
    f.post("/m/field_receipt", want=409, **entry)
    assert "Files" in str(f.post(f"/m/field_receipt/{x}/do/send", want=400))
    f.c.post("/api/files", data=dict(entity="field_receipt", id=x), files={"file": ("cheque.jpg", b"\xff\xd8\xff photo", "image/jpeg")}).raise_for_status()
    f.post(f"/m/field_receipt/{x}/do/send")
    assert not any(r["reference"] == "CHQ 0042" for r in w.accountant.get("/receipts")["items"])  # nothing is posted by the field
    f.post("/receipts", want=403, customer_id=k, received_on=str(T), amount=750)
    assert w.seller2.get("/m/field_receipt")["total"] == 0  # others do not see it
    w.accountant.approve("field_receipt", x)
    got = [r for r in w.accountant.get("/receipts")["items"] if r["reference"] == "CHQ 0042"]
    assert len(got) == 1 and float(got[0]["amount"]) == 750 and f.doc("field_receipt", x)["status"] == "posted"
    w.accountant.post("/receipts", want=409, customer_id=k, received_on=str(T), method="cheque", reference="chq 0042", amount=750, keep_rest=True)
    assert w.sales_manager.get("/reports/field_collections")["items"][0]["receipt"] == got[0]["no"]
    stranger = w.customer(owner=w.seller2)
    f.post("/m/field_receipt", want=404, **entry | dict(customer_id=stranger, reference="X-1"))


def test_two_records_of_one_customer_become_one(w):
    pid = w.product("MRG-1")
    w.stock(pid, 9)
    a, b = w.customer(), w.customer()
    o = w.order(pid, 1, b)
    w.sales_executive.post(f"/customers/{b}/merge", want=403, into_id=a, reason="Same firm")
    look = w.sales_manager.get(f"/customers/{b}/merge/{a}")
    assert any(x["label"] == "Sales orders" for x in look["moves"])
    w.sales_manager.post(f"/customers/{b}/merge", into_id=a, reason="Same firm")
    assert [x["id"] for x in w.sales_manager.get(f"/customers/{a}")["orders"]] == [o]
    old = w.owner.get(f"/customers/{b}")
    assert not old["active"] and old["merged_into_id"] == a and not old["orders"]
    w.sales_manager.post(f"/customers/{b}/merge", want=409, into_id=a, reason="Again")
    with SessionLocal() as db:
        assert db.query(m.AuditLog).filter_by(entity="customers", entity_id=b, action="merge").count() == 1
    x, y = w.customer(gstin="36AAAAA1111A1Z5"), w.customer(gstin="36BBBBB1111A1Z5")
    w.sales_manager.post(f"/customers/{x}/merge", want=409, into_id=y, reason="Different GSTINs")


def test_same_gstin_is_found_on_leads_and_suppliers(w):
    s = w.sales_executive
    s.post("/leads", name="First Lead", phone="9811111111", gstin="36CCCCC1111A1Z5")
    r = s.post("/leads", want=409, name="Other Name", phone="9822222222", gstin="36CCCCC1111A1Z5")
    assert "First Lead" in str(r)
    w.owner.post("/suppliers", name="Phone Supply", phone="98330 00001", pan="ABCDE1234F")
    w.owner.post("/suppliers", want=409, name="Another Name", phone="+91 9833000001")
    w.owner.post("/suppliers", want=422, name="Bad Pan", pan="123")


def test_lead_rules_look_at_product_segment_and_source(w):
    cat = w.owner.post("/admin/lists/categories", name="Taps")["id"]
    pid = w.product("TAP-1", category_id=cat)
    boss = w.marketing_manager
    boss.post("/m/assignment_rule", title="Taps", qty=1, segment="Taps", user_id=w.seller2.me["id"])
    x = w.sales_manager.post("/leads", name="Wants taps", phone="9844444444", product_id=pid)
    y = w.sales_manager.post("/leads", name="Wants tiles", phone="9855555555")
    assert w.sales_manager.get(f"/leads/{x['id']}")["owner_id"] == w.seller2.me["id"]
    assert w.sales_manager.get(f"/leads/{y['id']}")["owner_id"] is None


def test_variants_brands_and_the_usual_warehouse(w):
    o = w.owner
    a = w.product("VAR-1", brand="Aqua Line")
    b = w.product("VAR-1-RED", brand="aqua line", parent_id=a, variant="Red", warehouse_id=w.wh2)
    d = o.get(f"/products/{b}")
    assert (d["brand"], d["parent"], d["warehouse"]) == ("Aqua Line", "Product VAR-1", "East warehouse")
    assert [v["variant"] for v in o.get(f"/products/{a}")["variants"]] == ["Red"]
    unit = d["unit_id"]
    o.post("/products", want=400, sku="VAR-2", name="No word", unit_id=unit, parent_id=a)
    o.post("/products", want=400, sku="VAR-3", name="Too deep", unit_id=unit, parent_id=b, variant="Small")
    assert len([x for x in o.get("/m/brand")["items"] if x["title"].lower() == "aqua line"]) == 1


def test_three_supplier_roles_and_isolation(w):
    sell, books = login(w, "supsell", "supplier_sales", supplier_id=w.s1), login(w, "supbooks", "supplier_accounts", supplier_id=w.s1)
    pid = w.product("SUP-1")
    po = make_po(w, pid, 10, 100)
    line = w.p1.doc("po", po, True)["lines"][0]["id"]
    books.post(f"/portal/orders/{po}/confirm", want=403, promised_on=SOON)
    for path in ("/portal/invoices", "/portal/payments"):
        sell.get(path, 403), books.get(path)
    books.get("/portal/rfqs", 403)
    for who in (sell, books):
        who.post("/portal/profile", want=403, changes={"phone": "1"})
    keys = lambda who: {a["key"] for a in who.doc("po", po, True)["actions"] if a}
    assert {"confirm", "change", "refuse"} <= keys(sell) and not keys(books) & {"confirm", "change", "refuse"}
    assert {k["key"] for k in books.get("/portal/dashboard")["kpis"]} == {"owed", "overdue", "back"}
    # another supplier sees nothing of it, whatever is tried
    for path in ("confirm", "decline", "change", "ship"):
        w.p2.post(f"/portal/orders/{po}/{path}", want=404, promised_on=SOON, reason="Not mine", what="Not mine", shipped_on=str(T), expected_on=SOON, transporter="XX", lines=[])
    w.p2.get(f"/portal/docs/po/{po}", 404)
    # smaller quantity, then a change asked for, then refused and amended
    sell.post(f"/portal/orders/{po}/confirm", want=400, promised_on=SOON, lines=[dict(po_item_id=line, qty=11)])
    sell.post(f"/portal/orders/{po}/confirm", promised_on=SOON, lines=[dict(po_item_id=line, qty=6)])
    d = w.purchase_executive.doc("po", po)
    assert d["status"] == "confirmed" and "6 of 10" in str(d["flags"])
    sell.post(f"/portal/orders/{po}/change", what="Rate should be 105")
    assert "105" in str(w.purchase_executive.doc("po", po)["chat"])
    w.purchase_executive.post(f"/purchase-orders/{po}/amend", lines=[dict(id=line, qty=6)], reason="They have only six")
    d = w.purchase_executive.doc("po", po)
    if d["status"] == "pending_approval":
        w.purchase_manager.approve("po", po)
    sell.post(f"/portal/orders/{po}/decline", reason="Out of production")
    d = w.purchase_executive.doc("po", po)
    assert d["status"] == "declined" and any(a["key"] == "amend" for a in d["actions"]) and "refused" in str(d["flags"])


def test_receipt_acknowledgement_payment_advice_and_score(w):
    pid = w.product("ACK-1")
    po = make_po(w, pid, 4, 100)
    g = receive(w, po, 4)
    rows = w.p1.get("/portal/receipts")["items"]
    assert float(next(x for x in rows if x["id"] == g)["accepted"]) == 4 and not any(x["id"] == g for x in w.p2.get("/portal/receipts")["items"])
    assert w.p1.c.get(f"/api/pdf/grn/{g}").content[:4] == b"%PDF"
    w.p2.get(f"/pdf/grn/{g}", 404)
    line = w.p1.doc("po", po, True)["lines"][0]["id"]
    v = w.p1.post("/portal/invoices", po_id=po, invoice_no="ACK/1", invoice_on=str(T), charges=0, items=[dict(po_item_id=line, qty=4, unit_price=100, tax_amount=72)])["id"]
    w.purchase_executive.post(f"/supplier-invoices/{v}/verify")
    a = w.accountant
    a.post(f"/supplier-invoices/{v}/post")
    pay = dict(amount=200, paid_on=str(T), reference="UTR 77")
    a.post(f"/supplier-invoices/{v}/pay", **pay)
    a.post(f"/supplier-invoices/{v}/pay", want=409, **pay)
    y = w.p1.get("/portal/payments")["items"][0]
    assert w.p1.c.get(f"/api/portal/payments/{y['id']}/advice").content[:4] == b"%PDF" == a.c.get(f"/api/payments/{y['id']}/advice").content[:4]
    w.p2.get(f"/portal/payments/{y['id']}/advice", 404)
    assert w.p1.get("/portal/dashboard")["performance"]
    with SessionLocal() as db:
        c = db.get(m.Company, w.a)
        c.settings = {**c.settings, "supplier_score": False}
        db.commit()
    assert w.p1.get("/portal/dashboard")["performance"] is None


def test_desk_decisions_are_listed_for_those_who_take_them(w):
    w.p2.post("/portal/profile", changes={"bank_account": "998877665544", "bank_name": "Test Bank"})
    w.p3.post("/portal/profile", changes={"phone": "9000012345"})
    kinds = lambda who: {x["kind"] for x in who.get("/approvals/desk")["items"]}
    assert "supplier_bank" in kinds(w.accountant) and "supplier_bank" not in kinds(w.purchase_manager)
    assert "supplier_profile" in kinds(w.purchase_manager) and not kinds(w.sales_executive)
    w.p1.get("/approvals/desk", 404)


def test_sales_overview_agrees_with_the_reports(w):
    g = w.sales_manager.get("/dashboards/sales", period="year")
    assert not g["failed"]
    card = {c["key"]: c for c in g["glance"]["cards"]}
    for key in card:
        assert card[key]["link"]
    year = w.sales_manager.get("/reports/yearly_sales")["items"]
    assert float(card["year"]["value"]) == sum(float(x["value"]) for x in year[:1])
    for r in ("lost_sales", "lost_list", "sales_returns", "collection_calendar"):
        w.sales_manager.get(f"/reports/{r}")
    w.purchase_manager.get("/reports/payment_calendar")
    w.field_executive.get("/dashboards/sales", 403)  # the field has its own dashboard


def test_missed_visit_is_told_and_listed(w):
    from datetime import timedelta
    from app.jobs import run_sweep
    f = w.field_executive
    v = f.post("/visits", customer_id=w.customer(owner=f), planned_at=f"{T + timedelta(days=1)}T10:00:00+05:30", purpose="Show samples")["id"]
    with SessionLocal() as db:
        x = db.get(m.FieldVisit, v)
        x.planned_at -= timedelta(days=3)
        db.commit()
    run_sweep()
    run_sweep()
    said = [n for n in f.get("/notifications")["items"] if n["title"] == "A planned visit did not take place"]
    assert len(said) == 1 and [x["id"] for x in f.get("/visits", missed="1")["items"]] == [v]
    assert "missed" in str(f.doc("visit", v)["flags"])
    f.post(f"/visits/{v}/cancel", reason="Shop was closed")
    assert f.get("/visits", missed="1")["total"] == 0


def test_invoice_shows_its_irn_and_qr(w):
    from app.pdf import document_pdf
    from tests.test_rules import ship_order
    pid = w.product("QR-1")
    w.stock(pid, 3)
    inv, _ = ship_order(w, w.order(pid, 1))
    with SessionLocal() as db:
        db.get(m.SalesInvoice, inv).irn = "a" * 64
        db.commit()
        d = w.accountant.doc("invoice", inv)
        assert "a" * 64 in str(d["facts"])
        c, k = db.get(m.Company, w.a), db.query(m.Customer).first()
        plain, with_qr = document_pdf(c, dict(d), k), document_pdf(c, d | {"qr": "signed.qr.text"}, k)
        assert len(with_qr) > len(plain)


def test_administrator_looks_at_everything_and_changes_only_admin_things(w):
    a = w.admin
    pid = w.product("ADM-1")
    k = w.customer()
    po = make_po(w, pid, 1)
    draft = make_po(w, pid, 1, send=False)
    for path in ("/users", "/admin/users", "/admin/roles", "/admin/settings", "/customers", "/products", "/purchase-orders", "/stock", "/invoices", "/receipts", "/m/brand", "/m/leave", "/m/voucher", f"/docs/po/{po}", f"/customers/{k}", "/dashboards/sales", "/dashboards/purchase", "/reports/yearly_sales", "/system/sessions"):
        r = a.c.get(f"/api{path}")
        assert r.status_code in ((200, 404) if path == "/users" else (200,)), (path, r.text[:200])
    # every address of the application that changes something refuses, whatever is sent
    from app.core import ADMIN_WORK
    n, other = 0, []
    for path, item in a.c.app.openapi()["paths"].items():
        for method in {"post", "put", "patch", "delete"} & set(item):
            if path.startswith(("/api/auth/", "/api/hooks/", "/api/quote/")) or path == "/api/notifications/read" or "/pay-online" in path or ADMIN_WORK.fullmatch(re.sub(r"\{[^}]+\}", "1", path)):
                continue
            r = a.c.request(method.upper(), re.sub(r"\{[^}]+\}", "1", path), json={})
            n += r.status_code == 403
            if r.status_code != 403:
                other.append((method, path, r.status_code))
    assert n > 150 and not other, other
    assert not a.doc("po", draft)["actions"] and w.owner.doc("po", draft)["actions"]
    me = a.get("/auth/me")
    assert me["looking"] and not any(p.endswith((".edit", ".approve", ".post")) for p in me["permissions"])
    assert not a.get("/m/brand")["module"]["can_add"] and w.owner.get("/m/brand")["module"]["can_add"]
    assert w.owner.doc("po", draft)["status"] == "draft"
    # their own work: people, roles, teams, rules and lists
    roles = {r["key"]: r for r in a.get("/admin/roles")["roles"]}
    new = dict(name="New Person", email="new.person@alpha.test", role_id=roles["sales_executive"]["id"])
    u = a.post("/admin/users", new)["id"]
    a.put(f"/admin/users/{u}", {**new, "name": "Renamed Person"})
    a.post("/admin/teams", name="North team", member_ids=[u])
    a.post("/admin/lists/departments", name="Projects")
    a.put("/admin/settings", {"values": {"lead_sla_hours": 5}, "company": {}})
    assert next(x for x in w.owner.get("/admin/settings")["settings"] if x["key"] == "lead_sla_hours")["value"] == 5
    r = roles["sales_executive"]
    a.put(f"/admin/roles/{r['id']}", {"permissions": [*r["permissions"], "return.edit"], "scope": r["scope"]})
    a.put(f"/admin/roles/{r['id']}", {"permissions": r["permissions"], "scope": r["scope"]})
    # but never more power than the owner gave
    a.put(f"/admin/roles/{r['id']}", {"permissions": [*r["permissions"], "user.manage"], "scope": r["scope"]}, 403)
    for key in ("owner", "admin"):
        a.put(f"/admin/users/{u}", {**new, "role_id": roles[key]["id"]}, 403)
    boss = w.owner.me["id"]
    a.put(f"/admin/users/{boss}", {**new, "email": "owner@alpha.test"}, 403)
    a.post(f"/admin/users/{boss}/reset", want=403)
    a.post("/admin/price-lists", want=403, name="Cheap", items=[])  # prices belong to Sales


def test_a_price_agreed_with_one_customer_comes_first(w):
    pid = w.product("PRC-1", list_price=1000)
    a, b = w.customer(owner=w.sales_manager, category="Dealer"), w.customer(owner=w.sales_manager, category="Dealer")
    price = lambda k: float(w.sales_manager.post("/price-check", customer_id=k, warehouse_id=w.wh, lines=[dict(product_id=pid, qty=5)])["lines"][0]["price"])
    w.owner.post("/admin/price-lists", name="Dealers", customer_category="Dealer", items=[dict(product_id=pid, min_qty=1, price=900)])
    w.owner.post("/admin/price-lists", name="Agreed", customer_id=a, items=[dict(product_id=pid, min_qty=1, price=850), dict(product_id=pid, min_qty=50, price=800)])
    assert price(a) == 850 and price(b) == 900 and price(None) == 1000
    assert [float(x["price"]) for x in w.sales_manager.get(f"/customers/{a}")["prices"]] == [850, 800] and not w.sales_manager.get(f"/customers/{b}")["prices"]
    one = w.sales_manager.get(f"/sales/stock/{pid}", customer_id=a)
    assert float(one["price"]) == 850 and float(w.sales_manager.get(f"/sales/stock/{pid}")["price"]) == 1000
    assert "Agreed" not in [x["name"] for x in one["prices"]]  # nobody sees another customer's deal
    assert float(next(x for x in w.sales_manager.get("/sales/pocket")["products"] if x["id"] == pid)["price"]) == 1000


def test_territory_documents_and_delivery_day(w):
    w.sales_manager.post("/m/territory", title="North")
    k = w.customer(owner=w.sales_manager, territory="North")
    assert "North" in [x["value"] for x in w.sales_manager.get("/lookups")["territories"]]
    assert [x["id"] for x in w.sales_manager.get("/customers", territory="North")["items"]] == [k]
    edit(w.sales_manager, k, territory="South")
    d = w.sales_manager.get(f"/customers/{k}")
    assert d["territory"] == "South" and d["files"] == []
    pid = w.product("DLV-1")
    w.stock(pid, 5)
    o = w.order(pid, 2, k, seller=w.sales_manager)
    w.sales_manager.post(f"/orders/{o}/schedule", want=422, deliver_by="2020-01-01", reason="Too early")
    w.sales_manager.post(f"/orders/{o}/schedule", deliver_by=str(SOON), delivery_slot="10 to 12", reason="Customer asked")
    line = next(x for x in w.sales_manager.get("/reports/delivery_schedule")["items"] if x["customer"] == d["name"])
    assert line["date"] == str(SOON) and float(line["waiting"]) == 2 and float(line["ready"]) == 2
    for r in ("dispatch_register", "receipt_allocation", "territory_sales"):
        assert "items" in w.sales_manager.get(f"/reports/{r}")


def test_field_counts_and_asking_the_manager(w):
    f = w.field_executive
    before = {c["key"]: c["value"] for c in f.get("/dashboards/sales/me")["cards"]}
    pid = w.product("FLD-9")
    w.stock(pid, 5)
    k = w.customer(owner=f)
    f.post("/visits", customer_id=k, planned_at=f"{T}T11:00:00+05:30", purpose="Show samples")
    w.order(pid, 2, k, seller=f, confirm=False)
    d = f.get("/dashboards/sales/me")
    now = {c["key"]: c["value"] for c in d["cards"]}
    assert now["visits"] == before["visits"] + 1 and now["left"] == before["left"] + 1 and now["done"] == before["done"]
    assert now["orders"] == before["orders"] + 1 and "buyers" in d
    x = f.post("/leads", name="Big project", phone="9333300001", interest="Panels", force=True)["id"]
    f.post(f"/leads/{x}/escalate", reason="They want the manager to call")
    lead = w.sales_manager.get(f"/leads/{x}")
    assert lead["priority"] == "high" and any("Asked the manager" in a["title"] for a in lead["timeline"])
    assert any("Big project" in n["title"] for n in w.sales_manager.get("/notifications")["items"])
    w.purchase_manager.post(f"/leads/{x}/escalate", want=403, reason="Not mine at all")


def test_a_late_customer_gets_no_goods_until_released(w):
    pid = w.product("LAT-1")
    w.stock(pid, 20)
    k = w.customer(owner=w.sales_manager)
    s = w.sales_manager
    line = s.post("/price-check", customer_id=k, warehouse_id=w.wh, lines=[dict(product_id=pid, qty=1)])["lines"][0]
    assert float(line["reserved"]) == 0 and [float(p["free"]) for p in line["places"]] == [20]
    a, b = w.order(pid, 2, k, seller=s), w.order(pid, 3, k, seller=s)
    assert float(s.post("/price-check", customer_id=k, warehouse_id=w.wh, lines=[dict(product_id=pid, qty=1)])["lines"][0]["reserved"]) == 5
    with SessionLocal() as db:  # an old unpaid bill of the same customer
        db.add(m.SalesInvoice(company_id=w.a, no="OLD-1", customer_id=k, owner_id=s.me["id"], invoice_on=date(2026, 1, 5), due_on=date(2026, 2, 5), subtotal=100, total=118, status="posted"))
        db.commit()
    from app.controls import dispatch_stop, released
    d = s.doc("order", a)
    assert any("Dispatch is held back" in f["text"] for f in d["flags"]) and any(x["key"] == "release" for x in d["actions"])
    s.post(f"/orders/{a}/credit-release", reason="The cheque is in hand")
    w.owner.approve("credit_release", w.owner.get("/m/credit_release")["items"][0]["id"])
    assert not any("held back" in f["text"] for f in s.doc("order", a)["flags"])
    assert any("held back" in f["text"] for f in s.doc("order", b)["flags"])
    assert any(x["no"] == "OLD-1" for x in s.get("/reports/sales_register", **{"from": "2026-01-01"})["items"])
