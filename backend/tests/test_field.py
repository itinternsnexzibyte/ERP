"""Field attendance code, work done without internet, and workflows the company draws itself."""
import uuid
from datetime import date, datetime, timedelta

from tests.test_registers import do, new

T = date.today().isoformat()
PIC = ("me.png", bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d49444154789c6360000002000001e221bc330000000049454e44ae426082"), "image/png")


def punch(who, code, want=200):
    return who.call("POST", "/hr/punch", want, data=dict(place="field", lat=17.4, lng=78.4, accuracy=10, **({"code": code} if code else {})), files={"photo": PIC})


def mark(who, place="home", want=200):
    """A mark with everything it can ask for."""
    return who.call("POST", "/hr/punch", want, data=dict(place=place, lat=17.4, lng=78.4, accuracy=10, code=who.post("/hr/punch/code")["code"]), files={"photo": PIC})


def test_field_attendance_needs_a_code(w):
    who = w.sales_executive
    assert who.get("/hr/today")["code"] is True
    punch(who, None, 400)
    first = who.post("/hr/punch/code")
    assert first["sent"] == "app" and len(first["code"]) == 6
    c = who.post("/hr/punch/code")["code"]
    if c != first["code"]:
        punch(who, first["code"], 400)  # a new code ends the old one
    punch(w.seller2, c, 400)  # someone else's code
    punch(who, c)
    punch(who, c, 400)  # it works once
    punch(who, who.post("/hr/punch/code")["code"])
    assert who.get("/hr/today")["record"]["out_at"]
    w.owner.call("GET", "/m/punch_code", 404)


def test_wrong_codes_run_out(w):
    who = w.seller2
    c = who.post("/hr/punch/code")["code"]
    bad = "000000" if c != "000000" else "111111"
    for _ in range(5):
        punch(who, bad, 400)
    punch(who, c, 400)
    punch(who, who.post("/hr/punch/code")["code"])


def send(who, what, id=None, want=200, minutes=30, key=None, waited=True, **data):
    return who.post("/sync", dict(key=key or str(uuid.uuid4()), what=what, id=id, data=data, waited=waited, at=(datetime.now().astimezone() - timedelta(minutes=minutes)).isoformat(), label="Sample"), want)


def plan(w, who):
    lead = who.post("/leads", dict(name="Offline Lead " + uuid.uuid4().hex[:4], phone="9" + str(uuid.uuid4().int)[:9]))["id"]
    return who.post("/visits", dict(lead_id=lead, planned_at=datetime.now().astimezone().isoformat(), purpose="Show samples"))["id"]


def test_visit_done_without_internet(w):
    who = w.sales_executive
    v, k = plan(w, who), str(uuid.uuid4())
    send(who, "checkin", v, minutes=50, key=k)
    assert send(who, "checkin", v, minutes=50, key=k)["again"]  # sent twice, done once
    send(who, "checkout", v, minutes=20, outcome="interested", notes="Wants two samples", feedback="Likes the finish", next_followup_on=T)
    x = next(i for i in who.get("/visits", size=100)["items"] if i["id"] == v)
    assert x["status"] == "completed" and 29 <= float(x["minutes"]) <= 31
    assert len(w.owner.get("/m/offline_work")["items"]) == 2
    assert who.get("/m/offline_work")["items"] and not w.seller2.get("/m/offline_work")["items"]


def test_mobile_staff_prove_every_mark(w):  # M15, M17
    """Home or office is no way around the photo, the location and the code. Other staff are not asked."""
    who = w.seller2
    assert who.get("/hr/today")["proof"] is True and w.accountant.get("/hr/today")["proof"] is False
    c = who.post("/hr/punch/code")["code"]
    for place in ("home", "office", "field"):
        who.call("POST", "/hr/punch", 400, data=dict(place=place))
        who.call("POST", "/hr/punch", 400, data=dict(place=place, lat=17.4, lng=78.4, code=c))  # no photo
        who.call("POST", "/hr/punch", 400, data=dict(place=place, code=c), files={"photo": PIC})  # no location
        who.call("POST", "/hr/punch", 400, data=dict(place=place, lat=17.4, lng=78.4), files={"photo": PIC})  # no code


def test_order_and_quotation_written_without_internet(w):  # M17, M29, M06
    who, pid, k = w.sales_executive, w.product("OFF-1", list_price=10), w.customer()
    w.stock(pid, 6)
    d = who.get("/sales/pocket")
    p, c = next(x for x in d["products"] if x["id"] == pid), next(x for x in d["customers"] if x["id"] == k)
    assert sum(map(float, p["free"].values())) == 6 and float(p["price"]) == 10 and "cost" not in str(p) and float(c["owed"]) == 0
    assert k not in [x["id"] for x in w.seller2.get("/sales/pocket")["customers"]]
    w.storekeeper.call("GET", "/sales/pocket", 403)
    wh, key = next(iter(p["free"])), str(uuid.uuid4())
    o = send(who, "order", key=key, customer_id=k, warehouse_id=int(wh), items=[dict(product_id=pid, qty=2)])
    assert send(who, "order", key=key, customer_id=k, warehouse_id=int(wh), items=[dict(product_id=pid, qty=2)])["id"] == o["id"]  # sent twice, one order
    x = who.doc("order", o["id"])
    assert x["status"] == "draft" and any(o["no"] in i["title"] for i in who.get("/notifications", size=100)["items"])
    q = send(who, "quotation", customer_id=k, items=[dict(product_id=pid, qty=1)])
    assert who.doc("quotation", q["id"])["status"] == "draft"
    who.post(f"/orders/{o['id']}/confirm")
    r = send(who, "order", customer_id=k, warehouse_id=999999, items=[dict(product_id=pid, qty=3)])
    about = str(who.doc("conflict", r["conflict"]))
    assert "3 x " in about and who.get(f"/customers/{k}")["name"] in about
    assert send(w.seller2, "order", customer_id=k, warehouse_id=int(wh), items=[dict(product_id=pid, qty=1)])["conflict"]  # not their customer
    w.accountant.post("/sync", dict(key=str(uuid.uuid4()), what="order", data={}), 403)


def test_offline_change_that_no_longer_fits_is_kept(w):
    who = w.sales_executive
    v = plan(w, who)
    who.post(f"/visits/{v}/cancel", dict(reason="Shop closed"))
    r = send(who, "checkin", v)
    assert r["conflict"]
    d = who.doc("conflict", r["conflict"])
    assert d["status"] == "open"
    assert next(i for i in who.get("/visits", size=100)["items"] if i["id"] == v)["status"] == "cancelled"
    old = send(who, "lead", minutes=60 * 80, name="Very late", phone="9000000001")
    assert old["conflict"] and "72 hours" in old["message"]
    send(who, "lead", minutes=5, name="In time", phone="9000000002")
    assert send(who, "lead", minutes=5, name="In time", phone="9000000002")["conflict"]  # already there
    w.accountant.post("/sync", dict(key=str(uuid.uuid4()), what="checkin", id=v, data={}), 403)
    send(who, "lead", want=409, waited=False, name="In time", phone="9000000002")  # with internet the person sees it at once
    send(who, "lead", want=422, waited=False, name="x")


def flow(w, **kw):
    return new(w, "workflow", **{**dict(title="Check big expenses", record="ticket", becomes="open", match="all", conditions=[], steps=[]), **kw})


def note(who, title):
    return [n for n in who.get("/notifications")["items"] if n["title"] == title]


def test_workflow_runs_its_steps_in_order(w):
    o = w.owner.get("/workflows/options")
    assert {"order", "quotation", "ticket"} <= {r["key"] for r in o["records"]}
    bad = dict(title="x", record="ticket", becomes="open", match="all")
    for steps in ([], [dict(do="tell", role="nobody", text="Hi")], [dict(do="wait", days=0)], [dict(do="task", role="sales_manager")]):
        w.owner.post("/m/workflow", dict(bad, steps=steps), 400)
    w.owner.post("/m/workflow", dict(bad, becomes="flying", steps=[dict(do="wait", days=1)]), 400)
    w.owner.post("/m/workflow", dict(bad, conditions=[{"field": "nothing", "is": "equal", "value": "1"}], steps=[dict(do="wait", days=1)]), 400)
    f = flow(w, title="Complaint", conditions=[{"field": "type", "is": "equal", "value": "complaint"}, {"field": "title", "is": "contains", "value": "TAP"}],
             steps=[dict(do="tell", role="sales_manager", text="A complaint came in"), dict(do="approval", role="sales_manager", text="May we replace it?"), dict(do="task", role="team_leader", text="Call the customer", days=2), dict(do="tell", role="owner", text="Complaint handled")])
    q = new(w, "ticket", title="Leaking tap", type="question")
    t = new(w, "ticket", title="Leaking tap", type="complaint")
    runs = w.owner.get("/m/workflow_run")["items"]
    assert len(runs) == 1 and runs[0]["status"] == "waiting_approval"
    assert note(w.sales_manager, "A complaint came in")
    do(w, "ticket", q, "resolve", answer="No workflow on this one")
    do(w, "ticket", t, "resolve", want=409, answer="Too early")
    r = runs[0]["id"]
    assert w.sales_manager.doc("workflow_run", r)["status"] == "waiting_approval"  # the one who decides may read it
    w.storekeeper.call("GET", f"/docs/workflow_run/{r}", 404)
    w.sales_manager.approve("workflow_run", r)
    mine = [x for x in w.team_leader.get("/m/task")["items"] if x["title"] == "Call the customer"]
    assert len(mine) == 1 and w.owner.doc("workflow_run", r)["status"] == "waiting_task"
    do(w, "ticket", t, "resolve", answer="Replaced")
    assert not note(w.owner, "Complaint handled")
    do(w, "task", mine[0]["id"], "done", w.team_leader, note="Called")
    assert w.owner.doc("workflow_run", r)["status"] == "done" and note(w.owner, "Complaint handled")
    do(w, "workflow", f, "stop", reason="Test")
    new(w, "ticket", title="Another tap", type="complaint")
    assert len(w.owner.get("/m/workflow_run")["items"]) == 1


def test_refused_workflow_holds_until_released(w):
    f = flow(w, title="Hold", steps=[dict(do="approval", role="sales_manager")])
    t = new(w, "ticket", title="Hold me", type="complaint")
    r = w.owner.get("/m/workflow_run")["items"][0]["id"]
    a = next(x for x in w.sales_manager.doc("workflow_run", r)["actions"] if x["key"] == "approve")
    w.sales_manager.post(a["path"], dict(approve=False, reason="Not now"))
    do(w, "ticket", t, "resolve", want=409, answer="No")
    do(w, "workflow_run", r, "release", reason="Decided by phone")
    do(w, "ticket", t, "resolve", answer="Yes")
    do(w, "workflow", f, "stop", reason="Test")


def test_workflow_on_an_order_reads_its_total_and_waits(w):
    from app import mis, models as m
    from app.db import SessionLocal
    from app.jobs import system_ctx
    p = w.product("WF-BOLT")
    f = flow(w, title="Big orders", record="order", becomes="draft", conditions=[{"field": "total", "is": "at_least", "value": "1,000"}], steps=[dict(do="wait", days=2), dict(do="tell", role="owner", text="Look at this order")])
    order = lambda n: w.order(p, n, confirm=False, price=100)
    before = len(w.owner.get("/m/workflow_run")["items"])
    order(1)
    big = order(50)
    runs = w.owner.get("/m/workflow_run")["items"]
    assert len(runs) == before + 1 and runs[0]["status"] == "waiting_date"
    assert w.owner.post("/workflows/try", dict(record="order", conditions=[{"field": "total", "is": "at_least", "value": "1000"}]))["met"] == 1
    with SessionLocal() as db:
        db.get(m.Record, runs[0]["id"]).due_on = date.today()
        db.commit()
        mis.daily(system_ctx(db, db.get(m.Company, w.a)))
        db.commit()
    assert note(w.owner, "Look at this order")
    again = order(60)
    w.owner.post(f"/orders/{again}/cancel", dict(reason="Changed mind"))
    assert w.owner.get("/m/workflow_run")["items"][0]["status"] == "stopped" and big
    do(w, "workflow", f, "stop", reason="Test")
