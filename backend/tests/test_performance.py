"""Dashboard D9: contribution, targets, dated incentive rules, the approval chain, payroll once, claims and goods that come back."""
from datetime import date, timedelta

import pytest

from tests.test_registers import T, do, new

A = date.today().replace(day=1)
Z = (A + timedelta(days=32)).replace(day=1) - timedelta(days=1)
SPAN = dict(starts_on=str(A), ends_on=str(Z))


def sell(w, who, pid, qty):
    """An order that is confirmed, picked, packed and invoiced."""
    from tests.test_workflow import ship_order
    return ship_order(w, w.order(pid, qty, seller=who))[0]


def agree(w, id):
    while w.owner.doc("incentive", id)["status"] == "pending_approval":
        w.owner.approve("incentive", id)


@pytest.fixture(scope="module")
def s(w):
    w.a_id = w.a
    w.a, w.b = w.product("PF-A"), w.product("PF-B")
    w.stock(w.a, 50, cost=400)
    w.stock(w.b, 50, cost=400)
    w.i1 = sell(w, w.sales_executive, w.a, 5)
    w.i2 = sell(w, w.seller2, w.b, 2)
    return w


def person(w, uid, **f):
    d = w.owner.get("/boards/performance", **f)
    return next((r for r in next(p for p in d["panels"] if p["title"] == "Ranking by sales")["rows"] if r["id"] == uid), None)


def test_the_performance_manager_can_choose_the_disputed_invoice(s):
    from app import models as m
    from app.setup import add_user
    from tests.conftest import PW, Api, SessionLocal
    with SessionLocal() as db:
        add_user(db, db.get(m.Company, s.a_id), "Performance", "perf@alpha.test", "performance_manager", PW)
        db.commit()
    who = Api("perf@alpha.test")
    assert s.i1 in [x["value"] for x in who.get("/pick/invoice")["items"]]
    who.get("/invoices", 403)  # choosing one is not reading them


def test_contribution_and_filters(s):
    me = s.sales_executive.me["id"]
    assert float(person(s, me)["net"]) == 5000
    assert float(person(s, me, product_id=s.b)["net"]) == 0
    assert person(s, me, user_id=s.seller2.me["id"]) is None
    s.owner.get("/boards/performance", 400, user_id=999999)
    s.owner.get("/boards/performance", 400, **{"from": "2026-02-02", "to": "2026-01-01"})
    items = s.owner.get("/reports/person_contribution", owner_id=me)["items"]
    assert sum(float(i["net"]) for i in items) == 5000
    m = next(i for i in s.owner.get("/reports/margin_result")["items"] if float(i["sales"]) == 5000)
    assert float(m["margin"]) == 3000 and float(m["share"]) == 60
    s.sales_executive.get("/boards/performance", 403)
    s.sales_executive.get("/reports/margin_result", 403)


def test_targets_do_not_overlap(s):
    m, me = s.sales_manager, s.sales_executive.me["id"]
    s.t = m.post("/targets", dict(user_id=me, target=4000, **SPAN))["id"]
    m.post("/targets", dict(user_id=me, target=9000, **SPAN), 409)
    m.post("/targets", dict(user_id=me, target=9000, product_id=s.a, brand="X", **SPAN), 400)
    k = m.post("/targets", dict(user_id=me, target=9000, metric="margin", product_id=s.a, **SPAN))["id"]
    assert float(next(t for t in m.get("/targets")["items"] if t["id"] == k)["achieved"]) == 3000


def test_rules_have_versions_and_steps(s):
    m = s.sales_manager
    steps = [dict(reach=80, rate=1), dict(reach=120, rate=2, fixed=100)]
    r = m.post("/incentive-rules", dict(name="Steps", slabs=steps, starts_on=str(A - timedelta(days=90))))["id"]
    assert m.get(f"/targets/{s.t}/incentive")["amount"] is None  # nobody agreed to the rule yet
    s.owner.post(f"/incentive-rules/{r}/approve")
    p = m.get(f"/targets/{s.t}/incentive")
    assert p["amount"] == 5000 * 0.02 + 100 and p["step"] == 120
    m.post(f"/incentive-rules/{r}/version", dict(name="Steps", slabs=steps), 400)  # from which day?
    v = m.post(f"/incentive-rules/{r}/version", dict(name="Steps", slabs=[dict(reach=80, rate=3)], starts_on=str(A)))["id"]
    s.owner.post(f"/incentive-rules/{v}/approve")
    old = next(x for x in m.get("/incentive-rules")["items"] if x["id"] == r)
    assert old["ends_on"] == str(A - timedelta(days=1))
    p = m.get(f"/targets/{s.t}/incentive")
    assert p["amount"] == 150 and any("other dates" in x["why"] for x in p["left_out"])
    other = m.post("/incentive-rules", dict(name="For HR only", rate_pct=50, min_achievement=0, role_id=next(o["value"] for o in m.get("/incentive-rules")["roles"] if o["label"] == "HR Manager")))["id"]
    s.owner.post(f"/incentive-rules/{other}/approve")
    assert m.get(f"/targets/{s.t}/incentive")["amount"] == 150


def test_refused_worked_out_again_and_paid_once(s):
    m, me = s.sales_manager, s.sales_executive
    n = s.owner.post(f"/targets/{s.t}/incentive")["id"]
    m.post(f"/targets/{s.t}/incentive", want=409)
    me.get(f"/docs/incentive/{n}")
    s.seller2.get(f"/docs/incentive/{n}", 404)
    s.beta.get(f"/docs/incentive/{n}", 404)
    no = next(a for a in m.doc("incentive", n)["actions"] if a["key"] == "reject")["path"]
    m.post(no, dict(approve=False, reason="Check the target"))
    assert s.owner.post(f"/targets/{s.t}/incentive")["id"] == n  # the same number again
    m.approve("incentive", n)
    assert m.doc("incentive", n)["status"] == "pending_approval"  # HR and Accounts are still to come
    agree(s, n)
    assert me.c.get(f"/api/pdf/incentive/{n}").content[:4] == b"%PDF"
    s.n = n
    new(s, "employee", title="Seller", user_id=me.me["id"], on_date="2020-01-01", basic=10000)
    p = new(s, "payroll", on_date=T)
    do(s, "payroll", p, "submit")
    if s.owner.doc("payroll", p)["status"] == "pending_approval":
        s.owner.approve("payroll", p)
    assert s.owner.doc("incentive", n)["status"] == "in_payroll"
    q = new(s, "payroll", on_date=str(A + timedelta(days=40)))
    assert float(s.owner.doc("payroll", q)["panels"][0]["rows"][0]["incentive"]) == 0
    do(s, "payroll", p, "paid", account="Bank", paid_on=T)
    assert s.owner.doc("incentive", n)["status"] == "paid"


def test_goods_that_come_back_are_only_proposed(s):
    from app.jobs import run_sweep
    line = s.accountant.doc("invoice", s.i1)["lines"][0]["id"]
    back = s.warehouse_supervisor.post(f"/invoices/{s.i1}/return", warehouse_id=s.wh, reason="Wrong colour", lines=[dict(invoice_item_id=line, good_qty=1)])["id"]
    s.sales_manager.approve("sales_return", back)
    s.stock_controller.post(f"/sales-returns/{back}/post")
    run_sweep()
    run_sweep()
    c = s.owner.get("/m/clawback")["items"]
    assert len(c) == 1 and float(c[0]["amount"]) == 30 and c[0]["status"] == "draft"
    assert s.owner.doc("incentive", s.n)["status"] == "paid" and s.owner.get("/m/pay_item")["items"] == []
    do(s, "clawback", c[0]["id"], "submit")
    while s.owner.doc("clawback", c[0]["id"])["status"] == "pending_approval":
        s.owner.approve("clawback", c[0]["id"])
    d = s.owner.get("/m/pay_item")["items"]
    assert len(d) == 1 and d[0]["status"] == "draft" and float(d[0]["amount"]) == 30


def test_a_claimed_sale_moves_after_approval(s):
    me = s.sales_executive.me["id"]
    s.owner.post("/m/attribution", dict(invoice=s.i1, user_id=me, notes="Mine"), 400)
    c = new(s, "attribution", who=s.sales_executive, invoice=s.i2, user_id=me, notes="I brought this customer")
    before = float(person(s, me)["net"])
    do(s, "attribution", c, "submit", who=s.sales_executive)
    assert float(person(s, me)["net"]) == before
    s.sales_manager.approve("attribution", c)
    assert float(person(s, me)["net"]) == before + 2000
    from tests.test_registers import books_ok
    books_ok(s)


def test_every_report_opens(s):
    from app.reports_api import REPORTS
    keys = [k for k, r in REPORTS.items() if r["area"] == "perf"]
    assert len(keys) >= 15
    for k in keys:
        s.owner.get(f"/reports/{k}")
        assert s.beta.get(f"/reports/{k}")["items"] == [], k
