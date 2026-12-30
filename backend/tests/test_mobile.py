"""D4 Employee and Field Sales: estimates, sharing, conflicts, phones, proof of attendance and one's own results."""
import uuid
from datetime import date, datetime, timedelta

from tests.conftest import PW, Api
from tests.test_field import PIC, mark

T = date.today()


def draft(what, minutes=30, key=None, id=None, **data):
    return dict(key=key or str(uuid.uuid4()), what=what, id=id, data=data, at=(datetime.now().astimezone() - timedelta(minutes=minutes)).isoformat(), label="Sample")


def ink():
    from io import BytesIO

    from PIL import Image, ImageDraw
    pic, out = Image.new("RGB", (400, 150), "white"), BytesIO()
    ImageDraw.Draw(pic).line([(20, 120), (120, 30), (220, 110), (380, 40)], fill="navy", width=5)
    pic.save(out, "PNG")
    return ("sign.png", out.getvalue(), "image/png")


def pdf(who, path, want=200):
    r = who.c.get("/api" + path)
    assert r.status_code == want, r.text[:300]
    assert want != 200 or r.content[:5] == b"%PDF-"
    return r


def phone(email, device, want=200):
    a = object.__new__(Api)
    from fastapi.testclient import TestClient
    from app.main import app
    a.c = TestClient(app, headers={"x-erp": "1", "x-device": device, "user-agent": "Mozilla/5.0 (Linux; Android 14; SM-A146B) Chrome/140"}, raise_server_exceptions=False)
    r = a.c.post("/api/auth/login", json={"email": email, "password": PW})
    assert r.status_code == want, r.text
    a.me = r.json()
    return a


def test_estimate_becomes_one_quotation(w):  # M04, M05, M06, M17
    s, pid, k = w.sales_executive, w.product("MB-1", list_price=100), w.customer()
    e = s.post("/estimates", customer_id=k, notes="Two shades", items=[dict(product_id=pid, qty=10, discount_pct=4)])
    d = s.doc("estimate", e["id"])
    assert d["status"] == "draft" and float(d["totals"][0]["value"]) == 960 and w.bal(pid)["reserved"] == 0
    s.put(f"/estimates/{e['id']}", dict(customer_id=k, items=[dict(product_id=pid, qty=20, discount_pct=4)]))
    assert float(s.doc("estimate", e["id"])["totals"][0]["value"]) == 1920
    assert s.get(f"/estimates/{e['id']}")["edit"]["items"][0]["qty"] == 20
    pdf(s, f"/pdf/estimate/{e['id']}")
    for path in (f"/docs/estimate/{e['id']}", f"/estimates/{e['id']}", f"/pdf/estimate/{e['id']}"):
        w.seller2.get(path, 404)  # someone else's
    w.beta.get(f"/docs/estimate/{e['id']}", 404)
    r = s.post(f"/m/estimate/{e['id']}/do/quote")
    q = s.doc("quotation", r["id"])
    assert any(x["type"] == "estimate" and x["id"] == e["id"] for x in q["related"]) and any(x["type"] == "quotation" for x in s.doc("estimate", e["id"])["related"])
    assert float(q["lines"][0]["qty"]) == 20 and s.doc("estimate", e["id"])["status"] == "converted"
    s.post(f"/m/estimate/{e['id']}/do/quote", want=409)  # only once
    s.call("PUT", f"/estimates/{e['id']}", 409, json=dict(customer_id=k, items=[dict(product_id=pid, qty=1)]))


def test_estimate_refuses_what_is_wrong(w):
    s, pid, k = w.sales_executive, w.product("MB-2"), w.customer()
    s.post("/estimates", customer_id=k, items=[], want=400)
    s.post("/estimates", customer_id=k, items=[dict(product_id=pid, qty=0)], want=422)
    s.post("/estimates", customer_id=k, valid_until=(T - timedelta(days=1)).isoformat(), items=[dict(product_id=pid, qty=1)], want=400)
    s.post("/estimates", customer_id=w.customer(w.seller2), items=[dict(product_id=pid, qty=1)], want=404)
    w.storekeeper.post("/estimates", customer_id=k, items=[dict(product_id=pid, qty=1)], want=403)
    e = s.post("/estimates", customer_id=k, items=[dict(product_id=pid, qty=1, discount_pct=60)])["id"]
    pdf(s, f"/pdf/estimate/{e}", 400)  # a discount that needs approval does not go out this way
    assert e not in [x["id"] for x in s.get("/sales/share", kind="estimate")["items"]]


def test_signature_is_printed(w):
    s, pid, k = w.sales_executive, w.product("MB-3"), w.customer()
    e = s.post("/estimates", customer_id=k, items=[dict(product_id=pid, qty=1)])["id"]
    q = s.post("/quotations", customer_id=k, items=[dict(product_id=pid, qty=1)])["id"]
    for kind, id in (("estimate", e), ("quotation", q)):
        before = len(pdf(s, f"/pdf/{kind}/{id}").content)
        s.call("POST", "/files", data=dict(entity=kind, id=id, kind="Signature"), files={"file": ink()})
        assert len(pdf(s, f"/pdf/{kind}/{id}").content) > before + 300
        w.seller2.call("POST", "/files", 404, data=dict(entity=kind, id=id, kind="Signature"), files={"file": ink()})
        s.call("POST", "/files", data=dict(entity=kind, id=id, kind="Signature"), files={"file": PIC})
        pdf(s, f"/pdf/{kind}/{id}")  # a damaged picture is left out


def test_what_is_shared_is_written_down(w):  # M06, M07, M11, M17
    s, pid, k = w.sales_executive, w.product("MB-4"), w.customer()
    w.stock(pid, 5)
    o, e = w.order(pid, 1, cust=k), s.post("/estimates", customer_id=k, items=[dict(product_id=pid, qty=1)])["id"]
    pdf(s, f"/pdf/order/{o}?via=whatsapp")
    pdf(s, f"/pdf/estimate/{e}")
    pdf(s, f"/customers/{k}/ledger?export=pdf&via=app")
    assert [x["how"] for x in s.get("/sales/shared")["items"][:3]] == ["Other app", "Download", "WhatsApp"]
    assert next(x for x in s.get("/sales/share", kind="order")["items"] if x["id"] == o)["shared_at"]
    for path in (f"/pdf/order/{o}", f"/customers/{k}/ledger?export=pdf"):
        pdf(w.seller2, path, 404)
    assert not w.seller2.get("/sales/shared")["items"]


def test_pdf_that_fails_says_so(w, monkeypatch):
    from app import pdf as maker
    o = w.order(w.product("MB-5"), 1)
    monkeypatch.setattr(maker, "document_pdf", lambda *a: 1 / 0)
    assert "could not be made" in pdf(w.sales_executive, f"/pdf/order/{o}", 503).text


def test_drafts_are_sent_together_and_once(w):  # M29
    s, pid, k = w.sales_executive, w.product("MB-6"), w.customer()
    line = [dict(product_id=pid, qty=2)]
    a, b, bad = draft("order", customer_id=k, warehouse_id=w.wh, items=line), draft("estimate", customer_id=k, items=line), draft("order", customer_id=999999, warehouse_id=w.wh, items=line)
    r = s.post("/sync/drafts", drafts=[a, b, bad])["items"]
    assert [x["state"] for x in r] == ["sent", "sent", "conflict"] and s.doc("order", r[0]["answer"]["id"])["status"] == "draft"
    again = s.post("/sync/drafts", drafts=[a, b, bad])["items"]
    assert [x["state"] for x in again] == ["again"] * 3 or [x["state"] for x in again] == ["again", "again", "conflict"]
    assert again[0]["answer"]["id"] == r[0]["answer"]["id"] and s.get("/orders", customer_id=k)["total"] == 1
    known = {x["key"]: x for x in s.get("/sync/drafts")["items"]}
    assert known[a["key"]]["state"] == "sent" and known[bad["key"]]["state"] == "conflict" and not w.seller2.get("/sync/drafts")["items"]
    assert w.storekeeper.post("/sync/drafts", drafts=[draft("order")])["items"][0]["state"] == "refused"
    s.post("/sync/drafts", drafts=[], want=422)


def test_conflict_can_be_sent_again_or_dropped(w):  # M29
    s, pid, k = w.sales_executive, w.product("MB-7", list_price=100), w.customer()
    off = next(p for p in w.owner.get("/products", search="MB-7")["items"])
    line = [dict(product_id=pid, qty=3, unit_price=90)]
    full = w.owner.get(f"/products/{pid}")
    from app import models as m
    from app.db import SessionLocal

    def active(v):
        with SessionLocal() as db:
            db.get(m.Product, pid).active = v
            db.commit()
    assert off and full
    active(False)
    r = s.post("/sync/drafts", drafts=[draft("order", customer_id=k, warehouse_id=w.wh, items=line) for _ in range(3)])["items"]
    one, two, three = (x["answer"]["conflict"] for x in r)
    c = next(x for x in s.get("/dashboards/sales/me")["conflicts"] if x["id"] == one)
    assert c["choices"] == ["again", "today", "drop"]
    s.post(f"/sales/conflicts/{one}", choice="again", want=409)  # the reason is still there, so nothing changes
    assert s.doc("conflict", one)["status"] == "open"
    active(True)
    w.seller2.post(f"/sales/conflicts/{one}", choice="again", want=404)
    a, b = s.post(f"/sales/conflicts/{one}", choice="again"), s.post(f"/sales/conflicts/{two}", choice="today")
    price = lambda x: float(s.doc("order", int(x["open"].split("/")[-1]))["totals"][0]["value"])
    assert price(a) == 270 and price(b) == 300
    s.post(f"/sales/conflicts/{three}", choice="drop", want=400)
    s.post(f"/sales/conflicts/{three}", choice="drop", note="Customer cancelled")
    s.post(f"/sales/conflicts/{one}", choice="again", want=409)  # not a second order
    d = s.doc("conflict", one)
    assert d["status"] == "resolved" and "3 x" in str(d["facts"]) and s.get("/orders", customer_id=k)["total"] == 2


def test_nobody_writes_their_own_attendance(w):  # M15
    s = w.sales_executive
    s.post("/m/attendance", dict(on_date=T.isoformat(), place="field", in_at="06:00"), want=403)
    s.call("POST", "/hr/punch", 400, data=dict(place="field", lat=17.4, lng=78.4))
    mark(s, "field")
    id = s.get("/hr/today")["record"]["id"]
    s.call("PUT", f"/m/attendance/{id}", 403, json={"in_at": "06:00"})
    was = s.get("/hr/today")["record"]["in_at"]
    s.post(f"/m/attendance/{id}/do/fix", dict(fix_in="25:00", fix_why="Wrong"), want=400)
    s.post(f"/m/attendance/{id}/do/fix", dict(fix_in="08:45", fix_why="The phone had no signal"))
    assert s.get("/hr/today")["record"]["in_at"] == was and "08:45" in str(s.doc("attendance", id)["facts"])
    w.seller2.post(f"/m/attendance/{id}/do/fix", dict(fix_in="08:45", fix_why="Not mine"), want=404)
    w.owner.post(f"/m/attendance/{id}/do/approve", want=400)  # the correction comes first
    w.owner.post(f"/m/attendance/{id}/do/accept_fix")
    w.owner.post(f"/m/attendance/{id}/do/approve")
    assert s.get("/hr/today")["record"]["in_at"] == "08:45"


def test_phone_is_bound_released_and_wiped(w):  # M17
    a, b, mail = "a" * 32, "b" * 32, "seller2@alpha.test"
    one = phone(mail, a)
    row = w.owner.get("/m/device")["items"][0]
    assert "SM-A146B" in row["title"] and row["status"] == "active"
    w.sales_executive.get(f"/docs/device/{row['id']}", 404)
    w.owner.call("PUT", "/admin/settings", json={"values": {"device_binding": True}})
    try:
        phone(mail, b, 403)  # another phone
        one.get("/dashboards/sales/me")
        assert w.seller2.post("/sync/drafts", drafts=[draft("lead", name="From nowhere", phone="9111111111")])["items"][0]["state"] == "refused"
        w.seller2.post("/hr/punch/code")
        w.seller2.call("POST", "/hr/punch", 403, data=dict(place="field", lat=17.4, lng=78.4, code="000000"), files={"photo": PIC})  # a session that is not on the bound phone
        phone("sales_manager@alpha.test", b)  # only field sales is bound
        w.owner.post(f"/m/device/{row['id']}/do/release")
        one.get("/dashboards/sales/me", 401)
        two = phone(mail, b)
        phone(mail, a, 403)
    finally:
        w.owner.call("PUT", "/admin/settings", json={"values": {"device_binding": False}})
    x = next(r for r in w.owner.get("/m/device")["items"] if r["status"] == "active")
    ask = lambda dev, **kw: w.owner.c.post("/api/auth/device", json=kw, headers={"x-device": dev}).json()["wipe"]
    assert ask(b) is False
    w.sales_manager.post(f"/m/device/{x['id']}/do/wipe", want=404)
    w.owner.post(f"/m/device/{x['id']}/do/wipe")
    two.get("/dashboards/sales/me", 401)
    phone(mail, b, 403)
    assert ask(b) is True and ask(b, done=True) is True and ask("c" * 32) is False
    assert next(r for r in w.owner.get("/m/device")["items"] if r["id"] == x["id"])["emptied_at"]
    w.owner.post(f"/m/device/{x['id']}/do/release")
    phone(mail, b)


def test_nobody_locks_themselves_out(w):
    boss = phone("owner@alpha.test", "e" * 32)
    x = next(r for r in boss.get("/m/device")["items"] if r["title"].startswith("SM-A146B") and r["status"] == "active" and boss.doc("device", r["id"])["facts"][1]["value"] == "Owner")
    boss.post(f"/m/device/{x['id']}/do/wipe", want=409)
    boss.get("/dashboards/sales/me")


def test_only_ones_own_results(w):  # M16
    s, me = w.sales_executive, w.sales_executive.me["id"]
    end = (T.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    put = lambda **kw: w.owner.post("/targets", dict(metric="orders", target=4, starts_on=T.replace(day=1).isoformat(), ends_on=end.isoformat()) | kw)["id"]
    month, day, other, company = put(user_id=me), put(user_id=me, starts_on=T.isoformat(), ends_on=T.isoformat()), put(user_id=w.seller2.me["id"]), put()
    before = {x["key"]: x for x in s.get("/sales/me/performance")["items"]}
    w.order(w.product("MB-8"), 1)
    w.order(w.product("MB-9"), 1, seller=w.seller2)
    now = {x["key"]: x for x in s.get("/sales/me/performance")["items"]}
    assert [int(now[k]["did"]["orders"]) - int(before[k]["did"]["orders"]) for k in ("day", "month", "year")] == [1, 1, 1]
    assert [x["id"] for x in now["month"]["targets"]] == [month] and [x["id"] for x in now["day"]["targets"]] == [day] and not now["year"]["targets"]
    assert {x["id"] for x in s.get("/targets")["items"]} == {month, day} == {x["id"] for x in s.get("/dashboards/sales/me")["targets"]}
    assert {other, company} <= {x["id"] for x in w.sales_manager.get("/targets")["items"]}
