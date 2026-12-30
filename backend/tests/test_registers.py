"""The registers, books, boards and portals added on top of the core documents."""
from datetime import date, timedelta

import pytest

from app import engine
from app.reports_api import REPORTS

T = date.today().isoformat()
LATER = (date.today() + timedelta(days=60)).isoformat()


def do(w, kind, id, step, who=None, want=200, **kw):
    return (who or w.owner).post(f"/m/{kind}/{id}/do/{step}", kw, want)


def new(w, kind, who=None, **kw):
    return (who or w.owner).post(f"/m/{kind}", kw)["id"]


def books_ok(w):
    r = w.owner.get("/reports/trial_balance")["items"]
    assert abs(sum(float(x["debit"]) - float(x["credit"]) for x in r)) < 0.01


def balance(w, account):
    x = next((x for x in w.owner.get("/reports/trial_balance")["items"] if x["account"] == account), None)
    return float(x["debit"]) - float(x["credit"]) if x else 0


@pytest.fixture(scope="module")
def pid(w):
    p = w.product("REG-1", hsn="8481")
    w.stock(p, 200)
    return p


def test_every_register_opens(w):
    for k in engine.REG:
        d = w.owner.get(f"/m/{k}")
        assert d["module"]["many"] and d["columns"], k
        w.owner.get(f"/m/{k}/form")
        if d["module"]["can_add"]:
            assert w.owner.get(f"/m/{k}/template").status_code == 200
    assert len(w.owner.get("/registers")["items"]) == len(engine.REG)


def test_registers_follow_the_role(w):
    w.sales_executive.get("/m/voucher", 403)
    w.sales_executive.get("/m/payroll", 403)
    w.p1.get("/m/scheme", 404)
    assert w.p1.get("/registers")["items"] == []


def test_every_board_and_report(w, pid):
    w.order(pid, 2)
    for k in ("hr", "performance", "bank", "make", "service", "marketing", "audit", "system"):
        for period in ("month", "year"):
            d = w.owner.get(f"/boards/{k}", period=period)
            assert d["kpis"] and d["panels"], k
        w.storekeeper.get(f"/boards/{k}", 403)
    for k in REPORTS:
        w.owner.get(f"/reports/{k}")
    for x in ("xlsx", "csv", "pdf"):
        w.owner.get("/reports/profit_loss", export=x)
    d = w.owner.get("/owner/day")
    assert [i["no"] for i in d["items"]][:3] == ["1", "2", "3"] and len(d["items"]) >= 30
    assert all(abs(c["gap"]) < 1 for c in d["checks"]), d["checks"]
    w.owner.get("/owner/day", export="xlsx")
    w.owner.get("/owner/day", companies="all")
    w.sales_executive.get("/owner/day", 403)
    w.owner.get("/owner/day", 400, day=LATER)
    assert w.owner.get("/audit/pack").content[:2] == b"PK" and w.owner.get("/system/export").content[:2] == b"PK"
    w.admin.get("/system/export", 403)


def test_voucher_posts_once_and_reverses(w):
    line = lambda a, d, c: dict(account=a, debit=d, credit=c)
    bad = new(w, "voucher", type="journal", on_date=T, title="Wrong", lines=[line("Rent", 100, 0), line("Cash", 0, 90)])
    do(w, "voucher", bad, "submit", want=400)
    before = balance(w, "Rent")
    v = new(w, "voucher", type="payment", on_date=T, title="Office rent", lines=[line("Rent", 1000, 0), line("Cash", 0, 1000)])
    do(w, "voucher", v, "submit")
    assert balance(w, "Rent") == before + 1000
    do(w, "voucher", v, "submit", want=409)
    do(w, "voucher", v, "reverse", reason="Entered twice")
    assert balance(w, "Rent") == before
    books_ok(w)


def test_locked_period_refuses_entries(w):
    p = new(w, "period", title="Old year", on_date="2020-04-01", due_on="2021-03-31")
    do(w, "period", p, "lock")
    line = [dict(account="Rent", debit=5), dict(account="Cash", credit=5)]
    v = w.owner.post("/m/voucher", dict(type="journal", on_date="2020-06-01", title="Late", lines=line))["id"]
    do(w, "voucher", v, "submit", want=409)


def test_expense_needs_approval_and_payment(w):
    e = new(w, "expense", title="Train ticket", account="Travel", on_date=T, amount=750)
    do(w, "expense", e, "submit")
    x = w.owner.doc("expense", e)
    if x["status"] == "pending_approval":
        w.accountant.approve("expense", e)
    before = balance(w, "Travel")
    do(w, "expense", e, "pay", paid_from="Cash")
    assert balance(w, "Travel") == before + 750
    books_ok(w)


def test_payroll_from_attendance_to_payslip(w):
    uid = w.sales_executive.me["id"]
    new(w, "employee", title="Test Person", user_id=uid, on_date="2020-01-01", basic=20000, hra=5000, pf=True)
    r = w.sales_executive.call("POST", "/hr/punch", data=dict(place="home"))
    w.sales_executive.call("POST", "/hr/punch", data=dict(place="home"))
    w.sales_executive.call("POST", "/hr/punch", 409, data=dict(place="home"))
    w.seller2.call("POST", "/hr/punch", 400, data=dict(place="field"))
    p = new(w, "payroll", on_date=T)
    do(w, "payroll", p, "submit", want=400)
    do(w, "attendance", r["id"], "approve")
    do(w, "payroll", p, "submit")
    d = w.owner.doc("payroll", p)
    if d["status"] == "pending_approval":
        w.owner.approve("payroll", p)
    assert balance(w, "Salaries payable") < 0
    slips = w.sales_executive.get("/m/payslip")["items"]
    assert len(slips) == 1 and float(slips[0]["amount"]) == 25000 - 1800
    assert w.seller2.get("/m/payslip")["items"] == []
    do(w, "payroll", p, "paid", account="Bank", paid_on=T)
    assert abs(balance(w, "Salaries payable")) < 0.01
    books_ok(w)


def test_production_moves_stock_and_cost(w):
    raw, fin = w.product("REG-RAW"), w.product("REG-FIN")
    w.stock(raw, 100, cost=50)
    b = new(w, "bom", title="Box", product_id=fin, qty=1, lines=[dict(product_id=raw, qty=2)])
    do(w, "bom", b, "submit")if any(a["key"] == "submit" for a in w.owner.doc("bom", b)["actions"]) else do(w, "bom", b, "approve")
    o = new(w, "work_order", title="Boxes", product_id=fin, parent_id=b, qty=10, warehouse_id=w.wh, on_date=T, due_on=LATER)
    do(w, "work_order", o, "release")
    do(w, "work_order", o, "issue", **({}))
    assert w.bal(raw)["on_hand"] == 80
    do(w, "work_order", o, "receive", good=4)
    do(w, "work_order", o, "receive", want=400, good=7)
    do(w, "work_order", o, "receive", good=6)
    assert w.bal(fin)["on_hand"] == 10 and w.owner.doc("work_order", o)["status"] == "completed"
    assert abs(balance(w, "Work in progress")) < 0.01
    books_ok(w)


def test_service_job_to_bill(w, pid):
    k = w.customer()
    j = new(w, "job_card", title="Repair", customer_id=k, warehouse_id=w.wh, product_id=pid, on_date=T, labour=500, tax_rate=18, lines=[dict(product_id=pid, qty=1, price=1000)])
    before = w.bal(pid)["on_hand"]
    for _ in range(8):
        d = w.owner.doc("job_card", j)
        a = next((a for a in d["actions"] if a["key"] not in ("edit", "cancel", "reject")), None)
        if not a:
            break
        w.owner.post(a["path"], {f["name"]: f.get("value") or ("ok" if f["kind"] in ("text", "textarea") else None) for f in a["fields"]})
    d = w.owner.doc("job_card", j)
    assert d["status"] == "invoiced", d
    assert w.bal(pid)["on_hand"] == before - 1
    inv = next(i for i in w.owner.get("/invoices", customer_id=k)["items"])
    assert float(inv["total"]) == 1770
    assert w.owner.get(f"/pdf/invoice/{inv['id']}").content[:4] == b"%PDF"
    w.accountant.post("/receipts", customer_id=k, received_on=T, method="cash", amount=2000, want=400)
    w.accountant.post("/receipts", customer_id=k, received_on=T, method="cash", amount=2000, keep_rest=True)
    assert balance(w, "Customer advances") <= -230 and balance(w, "Cash") > 0
    books_ok(w)


def test_price_upload_is_checked_approved_and_undone(w):
    p = w.product("REG-PRICE")
    f = lambda: {"file": ("Prices.csv", b"SKU,New rate\nREG-PRICE,1100\nNOPE-1,50\n", "text/csv")}
    r = w.owner.call("POST", "/m/price_change/import", files=f(), data=dict(title="April"))
    assert not r["saved"] and r["problems"] == 1
    r = w.owner.call("POST", "/m/price_change/import", files=f(), data=dict(title="April", save="true"))
    x = int(r["open"].split("/")[-1])
    price = lambda: float(w.owner.get(f"/products/{p}")["list_price"])
    do(w, "price_change", x, "submit", want=400)  # a list with a wrong row cannot go further
    w.owner.put(f"/m/price_change/{x}", dict(lines=[dict(sku="REG-PRICE", rate=1100)]))
    do(w, "price_change", x, "submit")
    if w.owner.doc("price_change", x)["status"] == "pending_approval":
        w.owner.approve("price_change", x)
    assert price() == 1100, w.owner.doc("price_change", x)
    do(w, "price_change", x, "undo")
    assert price() == 1000


def test_bank_statement_import_and_match(w):
    b = new(w, "bank_account", title="Main account", bank="Test Bank")
    csv = f"Test Bank statement\nDate,Narration,Chq/Ref No,Withdrawal Amt,Deposit Amt,Closing Balance\n{date.today():%d/%m/%Y},CHARGES,X1,118,,900\n{date.today():%d/%m/%Y},NEFT CUSTOMER,X2,,5000,5900\n".encode()
    up = lambda **kw: w.owner.call("POST", "/m/bank_txn/import", files={"file": ("s.csv", csv, "text/csv")}, data=dict(bank=b, **kw))
    assert up()["new"] == 2 and w.owner.get("/m/bank_txn")["total"] == 0
    assert up(save="true")["new"] == 2 and up(save="true")["already"] == 2
    t = next(x for x in w.owner.get("/m/bank_txn")["items"] if x["title"] == "CHARGES")
    do(w, "bank_txn", t["id"], "post", account="Bank charges")
    assert balance(w, "Main account") == -118
    books_ok(w)


def d5(w, c, k, other, pid, order, theirs):
    """Dashboard D5, block by block, and its four alerts."""
    from datetime import timedelta
    from app import dealer_api, models as m
    from app.core import build_ctx
    from app.db import SessionLocal
    d = c.get("/dealer/dashboard")
    assert set(d) - {"name", "phone", "voice", "gateway"} == {"account", "orders", "payments", "notes", "targets", "schemes", "products"}
    assert not d["gateway"] and len(d["account"]["ageing"]) == 4 and d["payments"][0]["receipt"]
    r = c.c.get(f"/api/dealer/pdf/receipt/{d['payments'][0]['receipt_id']}")
    assert r.status_code == 200 and r.content[:4] == b"%PDF"
    for path in ("/dealer/price-list", "/dealer/catalogue", "/dealer/ledger?export=pdf"):
        assert c.c.get("/api" + path).content[:4] == b"%PDF"
    assert {"price list", "catalogue", "statement"} <= {x["no"] for x in c.get("/dealer/documents", kind="log")["items"]}
    w.stock(pid, 10)
    w.sales_manager.post(f"/orders/{order}/confirm", override_reason="Dealer order")
    g = new(w, "dealer_target", customer_id=k, on_date=T, due_on=T, amount=1000, title="This month")
    x = c.get("/dealer/purchases")["targets"][0]
    assert (float(x["target"]), float(x["done"]), float(x["left"])) == (1000, 0, 1000) and g
    s = new(w, "scheme", title="Buy more", on_date=T, due_on=T, lines=[dict(from_amount=100, pct=2)])
    do(w, "scheme", s, "start")
    with SessionLocal() as db:  # the statement alert belongs to the first days of a month
        who = w.owner.get("/auth/me")
        last = date.today().replace(day=1) - timedelta(days=1)
        inv = m.SalesInvoice(company_id=who["company"]["id"], no="OLD-1", customer_id=k, owner_id=who["id"], invoice_on=last, due_on=last, subtotal=100, total=100, status="posted")
        db.add(inv)
        db.flush()
        real, dealer_api.date = dealer_api.date, type("D", (date,), {"today": classmethod(lambda cls: date.today().replace(day=1))})
        dealer_api.statements_ready(build_ctx(db, who["id"], who["company"]["id"]))
        dealer_api.date = real
        db.flush()
        said = [t for t, in db.query(m.Notification.title).filter(m.Notification.title.like("Your statement%"))]
        db.rollback()
    assert said
    heard = " ".join(n["title"] for n in c.get("/notifications")["items"])
    for say in ("is confirmed", "Your payment was received", "Scheme started: Buy more"):
        assert say in heard
    c.get(f"/dealer/pdf/invoice/{theirs}", 404)


def test_dealer_portal_shows_only_their_own(w, pid):
    k, other = w.customer(), w.customer()
    from app import models as m
    from app.db import SessionLocal
    from app.setup import add_user
    from tests.conftest import PW, Api
    with SessionLocal() as db:
        add_user(db, db.get(m.Company, w.a), "Dealer One", "dealer1@dealer.test", "dealer", PW, customer_id=k)
        db.commit()
    c = Api.__new__(Api)
    from fastapi.testclient import TestClient
    from app.main import app
    c.c = TestClient(app, headers={"x-erp": "1"}, raise_server_exceptions=False)
    assert c.c.post("/api/auth/login", json=dict(email="dealer1@dealer.test", password=PW)).status_code == 403
    assert c.c.post("/api/auth/login", json=dict(email="dealer1@dealer.test", password=PW, door="dealer")).json()["home"] == "/dealer"
    for path in ("/customers", "/orders", "/stock", "/m/scheme", "/registers", "/lookups", "/docs/order/1", "/pick/customer", "/reports"):
        c.get(path, 404)
    assert c.get("/dealer/products", search="REG-1")["items"][0]["price"]
    o = c.post("/dealer/orders", items=[dict(product_id=pid, qty=3, unit_price=1)])
    d = c.get(f"/dealer/doc/order/{o['id']}")
    assert float(d["subtotal"]) == 3000  # the price came from us
    theirs = w.order(pid, 1, other)
    c.get(f"/dealer/doc/order/{theirs}", 404)
    assert c.get("/dealer/orders")["total"] == 1
    pay = dict(on_date=T, amount=500, method="upi", reference="UTR-77")
    c.post("/dealer/payments", pay)
    c.post("/dealer/payments", pay, 409)
    assert w.owner.get("/receipts", customer_id=k)["total"] == 0  # a claim is not a receipt
    x = w.owner.get("/m/dealer_payment")["items"][0]["id"]
    do(w, "dealer_payment", x, "verify", who=w.accountant)
    assert w.owner.get("/receipts", customer_id=k)["total"] == 1
    d5(w, c, k, other, pid, o["id"], theirs)
    books_ok(w)


def test_website_lead_key(w):
    k = new(w, "api_key", title="Website", can="send_leads", source="Website")
    key = do(w, "api_key", k, "show")["secret"]
    from fastapi.testclient import TestClient
    from app.main import app
    c = TestClient(app)
    lead = dict(name="Web Person", phone="9812345670", interest="Taps")
    assert c.post("/api/hooks/lead", json=lead).status_code == 401
    h = {"Authorization": f"Bearer {key}"}
    a, b = c.post("/api/hooks/lead", json=lead, headers=h).json(), c.post("/api/hooks/lead", json=lead, headers=h).json()
    assert a["new"] and not b["new"] and a["lead"] == b["lead"]
    do(w, "api_key", k, "revoke", reason="Test") if any(x["key"] == "revoke" for x in w.owner.doc("api_key", k)["actions"]) else None


def test_background_work_and_rules(w):
    from app import mis, models as m
    from app.db import SessionLocal
    from app.jobs import system_ctx
    new(w, "automation", title="Tell sales", record="ticket", becomes="resolved", role="sales_manager", text="A ticket was answered")
    t = new(w, "ticket", title="Leaking tap", type="complaint", due_on=T)
    do(w, "ticket", t, "resolve", answer="Replaced")
    assert any(n["title"] == "A ticket was answered" for n in w.sales_manager.get("/notifications")["items"])
    with SessionLocal() as db:
        ctx = system_ctx(db, db.get(m.Company, w.a))
        mis.daily(ctx)
        mis.daily(ctx)
        db.commit()
    assert len(w.owner.get("/owner/days")["items"]) >= 1
    y = (date.today() - timedelta(days=1)).isoformat()
    assert w.owner.get("/owner/day", day=y)["kept"]


def test_access_sync_adds_what_an_update_brings(w):
    from sqlalchemy import select
    from app import models as m
    from app.db import SessionLocal
    from app.setup import sync_access
    with SessionLocal() as db:
        p = db.scalar(select(m.Permission).where(m.Permission.key == "hr.view"))
        roles = {r.key for r in db.scalars(select(m.Role)) if p in r.permissions}
        for r in db.scalars(select(m.Role)):
            r.permissions = [x for x in r.permissions if x.key != "hr.view"]
        db.flush()
        db.delete(p)
        db.flush()
        db.expire_all()
        sync_access(db)
        p = db.scalar(select(m.Permission).where(m.Permission.key == "hr.view"))
        assert {r.key for r in db.scalars(select(m.Role)) if p in r.permissions} == roles
        db.rollback()
