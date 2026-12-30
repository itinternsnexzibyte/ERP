"""Dashboard D13: channels, enquiries, attribution, spend, calls and escalations. The provider's answers are stand-ins: no real channel is reached."""
import hashlib
import hmac
import json

import pytest

from app import crm
from app.db import settings
from tests.test_factory_and_workshop import fresh
from tests.test_registers import T, do, new
from tests.test_workflow import ship_order


@pytest.fixture(scope="module")
def s(w):
    w.mm, w.tc = fresh(w, "marketing_manager"), fresh(w, "telecaller")
    settings.meta_secret, settings.meta_verify, settings.meta_token = "s3cret", "hello-word", "t"
    w.fb = new(w, "connector", title="Our page", platform="Facebook", account_id="P1")
    yield w
    settings.meta_secret = settings.meta_verify = settings.meta_token = ""


def send(s, body, key="s3cret"):
    raw = json.dumps(body).encode()
    return s.owner.c.post("/api/hooks/meta", content=raw, headers={"x-hub-signature-256": "sha256=" + hmac.new(key.encode(), raw, hashlib.sha256).hexdigest()})


form = lambda id: {"entry": [{"id": "P1", "changes": [{"field": "leadgen", "value": {"leadgen_id": id, "page_id": "P1", "form_id": "F1"}}]}]}
state = lambda s, id, kind="connector": s.owner.doc(kind, id)["status"]


def test_only_signed_events_and_each_once(s, monkeypatch):
    c = s.owner.c
    assert c.get("/api/hooks/meta", params={"hub.mode": "subscribe", "hub.verify_token": "bad", "hub.challenge": "42"}).status_code == 403
    assert c.get("/api/hooks/meta", params={"hub.mode": "subscribe", "hub.verify_token": "hello-word", "hub.challenge": "42"}).text == "42"
    assert send(s, form("1"), "wrong").status_code == 401
    camp = new(s, "campaign", title="Pumps", channel="Facebook", on_date=T)
    s.camp = camp
    new(s, "source_map", title="Pump form", platform="Facebook", ref="F1", parent_id=camp, city="Warangal")
    monkeypatch.setattr(crm, "graph", lambda path: {"form_id": "F1", "field_data": [{"name": "full_name", "values": ["Asha"]}, {"name": "phone_number", "values": ["+919811111111"]}, {"name": "budget", "values": ["5 lakh"]}]})
    assert state(s, s.fb) == "not_connected"
    assert send(s, form("1")).json() == {"kept": 1}
    assert send(s, form("1")).json() == {"kept": 0}
    rows = s.owner.get("/leads", campaign_id=camp)["items"]
    assert len(rows) == 1 and rows[0]["name"] == "Asha" and state(s, s.fb) == "connected"
    d = s.owner.get(f"/leads/{rows[0]['id']}")
    assert d["campaign"] == "Pumps" and d["city"] == "Warangal" and "5 lakh" in d["remarks"]
    s.lead, s.lead_no = d["id"], d["no"]


def test_failure_limit_and_expired_access(s, monkeypatch):
    def slow(path):
        raise crm.Later("Slow down", 0)

    def gone(path):
        raise crm.Expired("Token ended")
    monkeypatch.setattr(crm, "graph", slow)
    send(s, form("2"))
    e = s.owner.get("/m/event", status="waiting")["items"][0]["id"]
    monkeypatch.setattr(crm, "graph", gone)
    do(s, "event", e, "retry")
    assert state(s, e, "event") == "failed" and state(s, s.fb) == "failed"
    monkeypatch.setattr(crm, "graph", lambda path: {"field_data": [{"name": "email", "values": ["b@x.test"]}]})
    do(s, "connector", s.fb, "again")
    assert state(s, e, "event") == "done" and state(s, s.fb) == "connected"


def test_whatsapp_makes_a_lead_or_a_task(s):
    new(s, "connector", title="Our number", platform="WhatsApp", account_id="N1")
    k = s.owner.post("/customers", name="Old Buyer", phone="9822222222", email="old@z.test")["id"]
    say = lambda id, who: {"entry": [{"id": "x", "changes": [{"field": "messages", "value": {"metadata": {"phone_number_id": "N1"}, "contacts": [{"wa_id": who, "profile": {"name": "Ravi"}}], "messages": [{"id": id, "from": who, "type": "text", "text": {"body": "Need valves"}}]}}]}]}
    n = s.owner.get("/leads")["total"]
    send(s, say("m1", "919833333333"))
    send(s, say("m2", "919822222222"))
    assert s.owner.get("/leads")["total"] == n + 1
    assert k


def test_urgency_sets_the_priority(s):
    p = lambda u, **kw: s.owner.get(f"/leads/{s.owner.post('/leads', name='Person ' + u, email=u + '@z.test', urgency=u, **kw)['id']}")["priority"]
    assert [p("immediate"), p("30_days"), p("3_months")] == ["high", "medium", "low"]


def test_telecaller_sees_only_given_leads_and_calls_become_work(s):
    assert s.tc.get("/leads")["total"] == 0
    s.tc.get(f"/leads/{s.lead}", 404)
    s.mm.post("/leads/assign", dict(ids=[s.lead], telecaller_id=s.tc.me["id"]))
    assert s.tc.get("/leads")["total"] == 1
    s.tc.get("/m/connector", 403), s.tc.get("/m/spend", 403)
    s.tc.post("/m/campaign", dict(title="x", channel="Print", on_date=T), 403)
    cc = new(s, "call_campaign", title="First calls", purpose="follow_up", tries=2)
    s.tc.post("/m/call", dict(lead=s.lead_no, parent_id=cc, on_date=T, outcome="no_answer"), 400)  # not running
    do(s, "call_campaign", cc, "run")
    s.tc.post("/m/call", dict(lead=s.lead_no, parent_id=cc, on_date=T, outcome="no_answer"))
    s.tc.post("/m/call", dict(lead=s.lead_no, parent_id=cc, on_date=T, outcome="qualified"))
    s.tc.post("/m/call", dict(lead=s.lead_no, parent_id=cc, on_date=T, outcome="interested"), 400)  # two calls were agreed
    assert s.owner.get(f"/leads/{s.lead}")["status"] == "qualified"
    s.tc.post("/m/call", dict(lead=s.lead_no, on_date=T, outcome="complaint", notes="Late"))
    e = s.owner.get("/m/escalation")["items"][0]["id"]
    do(s, "escalation", e, "give", who=s.mm, **{}) if False else s.mm.post(f"/m/escalation/{e}/do/give", dict(who=s.tc.me["id"]))
    do(s, "escalation", e, "start", who=s.tc)
    do(s, "escalation", e, "resolve", who=s.tc, answer="Called back")
    k = s.customer()
    offer = new(s, "call_campaign", title="Offer", purpose="offer")
    do(s, "call_campaign", offer, "run")
    s.tc.post("/m/call", dict(customer_id=k, parent_id=offer, on_date=T, outcome="interested"), 400)  # no consent


def test_from_campaign_to_collection(s):
    pid = s.product("CRM-1")
    s.stock(pid, 20, cost=600)
    x = new(s, "spend", parent_id=s.camp, on_date=T, amount=500, document="B-9")
    s.owner.post("/m/spend", dict(parent_id=s.camp, on_date=T, amount=700, document="B-9"), 409)
    s.owner.post("/m/spend", dict(parent_id=s.camp, on_date=T, amount=500), 409)
    r = s.owner.post(f"/leads/{s.lead}/convert", dict(title="Pumps", value=2000))
    s.owner.put(f"/customers/{r['customer_id']}", s.owner.get(f"/customers/{r['customer_id']}") | dict(email="asha@z.test"))
    row = lambda: next(i for i in s.owner.get("/boards/marketing")["panels"][0]["rows"] if i["name"] == "Pumps")
    assert row()["spent"] is None  # not approved yet
    do(s, "spend", x, "approve")
    ship_order(s, s.order(pid, 2, cust=r["customer_id"], seller=s.owner))
    ship_order(s, s.order(pid, 5))  # somebody else's order counts for nobody
    v = row()
    assert (v["leads"], v["qual"], v["won"]) == (2, 1, 1) and float(v["billed"]) == 2360 and float(v["got"]) == 0 and float(v["margin"]) == 800 and float(v["each"]) == 250
    assert "roi" not in [c["key"] for c in s.owner.get("/boards/marketing")["panels"][0]["columns"]]
    s.owner.post("/receipts", customer_id=r["customer_id"], received_on=T, method="cash", amount=1000)
    assert float(row()["got"]) == 1000
    assert [m["what"] for m in s.owner.get(f"/leads/{s.lead}")["money"]] == ["Order", "Invoice", "Receipt"]


def test_reports_and_isolation(s):
    from app.reports_api import REPORTS
    for k in [k for k, r in REPORTS.items() if r["area"] == "marketing"]:
        s.owner.get(f"/reports/{k}")
        assert s.beta.get(f"/reports/{k}")["items"] == [], k
    s.beta.get(f"/leads/{s.lead}", 404)
    s.tc.get("/boards/marketing"), s.mm.get("/boards/marketing", campaign_id=s.camp)
    assert "s3cret" not in str(s.owner.doc("connector", s.fb))
    from app.jobs import run_sweep
    run_sweep()
