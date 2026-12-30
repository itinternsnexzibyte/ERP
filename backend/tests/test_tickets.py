"""A support ticket raised anywhere arrives in Sales, and the answer goes back to whoever asked."""
from app import models as m
from app.db import SessionLocal
from tests.test_dealer import PW, add_user, dealer
from tests.conftest import Api


def seen(who, id):
    return next((x for x in who.get("/m/ticket", size=100)["items"] if x["id"] == id), None)


def told(who, text):
    return [n for n in who.get("/notifications")["items"] if text in n["title"]]


def test_staff_ticket_arrives_and_is_answered(w):
    with SessionLocal() as db:
        add_user(db, db.get(m.Company, w.a), "Help Hr", "helphr@alpha.test", "hr_manager", PW)
        db.commit()
    hr = Api("helphr@alpha.test")
    for name in ("hr", "accountant", "inventory_manager", "purchase_manager", "sales_executive"):
        who = hr if name == "hr" else getattr(w, name)
        names = {f["name"] for f in who.get("/m/ticket/form")["fields"]}
        assert "title" in names and not names & {"user_id", "raised"}
        t = who.post("/m/ticket", title=f"Help {name}", type="question", raised="Somebody else")
        row = seen(w.sales_manager, t["id"])
        assert row and row["status"] == "open" and "Somebody else" not in row["raised"] and not row["user_id"]
        assert told(w.sales_manager, t["no"]) and seen(who, t["id"])
        w.sales_manager.post(f"/m/ticket/{t['id']}/do/resolve", answer="Here it is")
        assert told(who, f"Answer to {t['no']}")
    assert seen(hr, t["id"]) is None  # another person's ticket stays private


def test_dealer_ticket_arrives(w):
    d = dealer(w, "helpdealer@alpha.test", w.customer())
    t = d.post("/dealer/tickets", title="Two panels are broken", type="complaint", details="Corner damage")
    row = seen(w.sales_manager, t["id"])
    assert row["customer_id"] and "dealer" in row["raised"] and row["priority"] == "high"
    assert told(w.sales_manager, t["no"])
    w.sales_manager.post(f"/m/ticket/{t['id']}/do/resolve", answer="New ones leave today")
    mine = d.get("/dealer/tickets")["items"][0]
    assert mine["answer"] == "New ones leave today" and mine["status"] == "resolved" and told(d, t["no"])
