"""Dashboards D11 and D12."""
from datetime import timedelta

from tests.test_registers import T, balance, books_ok, do, new

from app.reports_api import REPORTS


def fresh(w, role):
    from app import models as m
    from app.db import SessionLocal
    from app.setup import add_user
    from tests.conftest import PW, Api
    mail = f"{role}{len(REPORTS)}{fresh.n}@alpha.test"
    fresh.n += 1
    with SessionLocal() as db:
        add_user(db, db.get(m.Company, w.a), f"{role} {fresh.n}", mail, role, PW)
        db.commit()
    return Api(mail)


fresh.n = 0


def bom(w, p, *lines, want=None, **kw):
    body = dict(title="Bill", product_id=p, qty=1, lines=[dict(product_id=i, qty=q) for i, q in lines], **kw)
    if want:
        return w.owner.post("/m/bom", body, want)
    b = new(w, "bom", **body)
    do(w, "bom", b, "approve")
    return b


def panel(w, kind, id, title, who=None):
    return next((p["rows"] for p in (who or w.owner).doc(kind, id)["panels"] if p["title"] == title), None)


def test_bills_never_go_in_a_circle(w):
    a, b, c = (w.product(f"FC-{i}") for i in "ABC")
    bom(w, a, (b, 2))
    bom(w, b, (c, 3))
    e = bom(w, c, (a, 1), want=400)
    assert "circle" in e["message"]
    bom(w, a, (a, 1), want=400)
    bom(w, a, (c, 1), (c, 2), want=400)
    n = bom(w, a, (b, 5))
    assert [r["need"] for r in panel(w, "bom", n, "All levels")] == [5, 15]
    rows = w.owner.get("/m/bom", product_id=a)["items"]
    assert sorted((float(r["version"]), bool(r["due_on"])) for r in rows) == [(1, True), (2, False)]  # the first one ended yesterday


def test_work_order_from_release_to_goods(w):
    raw, sub, fin = w.product("FW-RAW"), w.product("FW-SUB"), w.product("FW-FIN")
    w.stock(raw, 15, cost=10), w.stock(sub, 50, cost=12)
    centre = new(w, "work_centre", title="Lathe", rate=60)
    bom(w, fin, (raw, 2), route=[dict(stage="Cut", centre=centre, minutes=1, check=True), dict(stage="Pack")])
    o = new(w, "work_order", title="Ten", product_id=fin, qty=10, warehouse_id=w.wh, on_date=T, due_on=T)
    S = lambda k, want=None, **kw: do(w, "work_order", o, k, **({"want": want} if want else {}), **kw)
    r = panel(w, "work_order", o, "Material still needed")[0]
    assert r["short"] == 5
    S("buy")
    S("buy", 409)
    S("release")
    S("extra", material=sub, quantity=6, instead_of=raw, instead_qty=6, reason="Raw is short")
    S("issue")
    assert w.bal(raw)["on_hand"] == 1 and w.bal(sub)["on_hand"] == 44
    S("extra", material=raw, quantity=1, reason="Cut wrong")
    S("back", material=raw, quantity=99, reason="x", want=400)
    S("back", material=raw, quantity=1, reason="Not used")
    S("scrap", material=raw, quantity=1, reason="Broken")
    S("progress", 400, stage="Pack", good=1)  # nothing was cut yet
    S("progress", 400, stage="Cut", good=11)
    S("progress", stage="cut", good=8, rework=2, minutes=60)
    S("receive", 400, good=1)
    S("progress", 400, stage="Pack", good=8)  # the check is open
    q = w.owner.get("/m/quality", parent_id=o)["items"][0]["id"]
    do(w, "quality", q, "ok", passed=8)
    S("progress", stage="Pack", good=8)
    S("receive", 400, good=9)
    S("receive", good=8)
    S("progress", stage="Cut", good=2, reworked=2)
    do(w, "quality", w.owner.get("/m/quality", parent_id=o, status="open")["items"][0]["id"], "ok", passed=2)
    S("progress", stage="Pack", good=2)
    S("receive", good=2)
    assert w.owner.doc("work_order", o)["status"] == "completed" and w.bal(fin)["on_hand"] == 10
    assert abs(balance(w, "Work in progress")) < 0.01
    books_ok(w)
    w.beta.get(f"/docs/work_order/{o}", 404)


def test_job_card_from_complaint_to_bill(w):
    k, pid = w.customer(), w.product("WS-1")
    w.stock(pid, 1, cost=100)
    body = dict(title="No power", customer_id=k, product_id=pid)
    s = new(w, "service_request", **body)
    w.owner.post("/m/service_request", body, 409)
    tech, other = fresh(w, "technician"), fresh(w, "technician")
    do(w, "service_request", s, "job", technician=tech.me["id"])
    do(w, "service_request", s, "job", want=409)
    j = tech.get("/m/job_card")["items"][0]["id"]
    assert other.get("/m/job_card")["items"] == []
    other.get(f"/docs/job_card/{j}", 404)
    tech.get("/m/service_request", 403)
    J = lambda key, who=None, want=None, **kw: do(w, "job_card", j, key, who=who or tech, **({"want": want} if want else {}), **kw)
    J("diagnose", diagnosis="Fuse")
    J("serial", number="S-77", how="On the plate")
    w.owner.put(f"/m/job_card/{j}", dict(warehouse_id=w.wh, lines=[dict(product_id=pid, qty=3, price=200)], work=[dict(what="Repair", hours=2, rate=150)]))
    J("estimate", w.owner)
    J("revise", w.owner, reason="Cheaper")
    J("estimate", w.owner)
    J("yes", w.owner, agreed_by="Owner")
    J("buy", w.owner)
    J("buy", w.owner, 409)
    J("start")
    J("parts", part=pid, quantity=1)
    w.stock(pid, 5, cost=100)
    J("parts")
    J("back", part=pid, quantity=9, want=400)
    J("back", part=pid, quantity=1)
    J("test", result="failed", checked="Still off")
    J("test", result="passed", checked="Runs an hour")
    J("finish", want=400)
    J("finish", signed_by="Customer")
    d = w.owner.doc("job_card", j)
    assert d["status"] == "done" and w.bal(pid)["on_hand"] == 4
    assert len(panel(w, "job_card", j, "Estimates")) == 2
    J("bill", w.owner, 400)
    J("gst", w.owner, tax_rate=18)
    J("bill", w.owner)
    J("bill", w.owner, 409)
    assert float(w.owner.get("/invoices", customer_id=k)["items"][0]["total"]) == 826
    assert "100" not in str([p for p in tech.doc("job_card", j)["panels"] if p["title"] == "Parts taken"][0]["columns"])
    books_ok(w)


def test_boards_and_reports(w):
    for b in ("make", "service"):
        assert w.owner.get(f"/boards/{b}")["kpis"]
        w.sales_executive.get(f"/boards/{b}", 403)
    keys = [k for k, r in REPORTS.items() if r["area"] == "make"]
    assert len(keys) >= 33
    for k in keys:
        w.owner.get(f"/reports/{k}")
        if k != "centre_load":
            assert w.beta.get(f"/reports/{k}")["items"] == [], k
    from app.jobs import run_sweep
    run_sweep()
