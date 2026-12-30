"""Dashboard D8: employees, team approvals, corrections, leave balance, the week plan, hiring, assets and payroll."""
from datetime import date, timedelta

import pytest

from tests.test_registers import T, do, new

DAY = date.today()
NEW = "headcount late_arrival missing_punch corrections shift_plan shift_summary statutory_pay hiring_pipeline joining_tasks staff_assets asset_moves asset_maintenance asset_worth".split()


@pytest.fixture(scope="module")
def s(w):
    """team_leader leads sales_executive. The other people report to nobody."""
    w.boss, w.man = w.team_leader, w.sales_executive
    w.emp = new(w, "employee", title="Ravi", code="E1", user_id=w.man.me["id"], on_date="2020-01-01", basic=20000, hra=5000, manager=w.boss.me["id"], department="Sales")
    return w


def test_one_record_each_and_a_history(s):
    s.owner.post("/m/employee", dict(title="Copy", code="e1", on_date=T), 409)
    s.owner.post("/m/employee", dict(title="Copy", user_id=s.man.me["id"], on_date=T), 409)
    s.owner.post("/m/employee", dict(title="Loop", user_id=s.admin.me["id"], manager=s.admin.me["id"], on_date=T), 400)
    do(s, "employee", s.emp, "change", basic=22000, designation="Senior", reason="Yearly review")
    h = next(p for p in s.owner.doc("employee", s.emp)["panels"] if p["title"] == "What changed")["rows"]
    assert {(x["what"], x["old"], x["new"], x["why"]) for x in h} == {("Basic pay", "20000.0", "22000.0", "Yearly review"), ("Designation", "", "Senior", "Yearly review")}
    s.man.get(f"/docs/employee/{s.emp}", 403)
    s.beta.get(f"/docs/employee/{s.emp}", 404)


def test_a_manager_decides_for_the_team_only(s):
    yes = DAY - timedelta(days=1)
    a = new(s, "attendance", user_id=s.man.me["id"], on_date=str(yes), place="office", in_at="09:30")
    b = new(s, "attendance", user_id=s.seller2.me["id"], on_date=str(yes), place="office", in_at="09:30", out_at="18:00")
    assert {x["id"] for x in s.boss.get("/m/attendance")["items"]} == {a}
    s.boss.get(f"/docs/attendance/{b}", 404)
    do(s, "attendance", a, "approve", who=s.man, want=403)
    do(s, "attendance", a, "fix", who=s.man, fix_out="18:45", fix_why="Forgot to mark out")
    do(s, "attendance", a, "approve", who=s.boss, want=400)  # the correction comes first
    do(s, "attendance", a, "accept_fix", who=s.boss)
    facts = {f["label"]: f["value"] for f in s.boss.doc("attendance", a)["facts"]}
    assert facts["Out"] == "18:45" and facts["Marked out"] == "not marked" and float(facts["Hours"]) == 9.25
    do(s, "attendance", a, "approve", who=s.boss)
    assert s.owner.get("/reports/corrections")["items"][0]["why"] == "Forgot to mark out"
    assert s.boss.get("/m/payslip")["items"] == []
    s.boss.get("/m/employee", 403)
    # leave goes to the same manager
    l = new(s, "leave", who=s.man, type="casual", on_date=str(DAY + timedelta(days=3)), due_on=str(DAY + timedelta(days=4)), title="Family")
    do(s, "leave", l, "submit", who=s.man)
    assert any(x["id"] == l for x in s.boss.get("/hr/me")["team"])
    s.sales_manager.get(f"/docs/leave/{l}", 404)
    s.boss.approve("leave", l)
    assert s.man.doc("leave", l)["status"] == "approved"


def test_leave_balance_stops_what_is_too_much(s):
    new(s, "leave_rule", title="sick", qty=2, counted_over="calendar_year")
    d = DAY + timedelta(days=5)
    body = dict(type="sick", on_date=str(d), title="Unwell")
    s.man.post("/m/leave", body | dict(due_on=str(d + timedelta(days=2))), 400)
    l = new(s, "leave", who=s.man, **body, due_on=str(d + timedelta(days=1)))
    do(s, "leave", l, "submit", who=s.man)
    assert float(next(b for b in s.man.get("/hr/me")["balance"] if b["type"] == "sick")["left"]) == 0 or d.year != DAY.year
    no = next(x for x in s.boss.doc("leave", l)["actions"] if x["key"] == "reject")["path"]
    s.boss.post(no, {"approve": False}, 400)  # a refusal needs its reason
    s.boss.post(no, {"approve": False, "reason": "Busy week"})
    assert s.man.doc("leave", l)["status"] == "rejected"


def test_the_week_plan_and_late_marks(s):
    early = new(s, "shift", title="Early", starts="00:01", ends="23:58", grace=0)
    plan = dict(users=[s.man.me["id"], s.seller2.me["id"]], shift_id=early, start=str(DAY), end=str(DAY + timedelta(days=2)))
    s.man.post("/hr/roster", plan, 403)
    s.owner.post("/hr/roster", plan)
    s.owner.post("/hr/roster", plan)  # the same plan again changes nothing
    w1 = s.owner.get("/hr/week")
    mine = next(p for p in w1["people"] if p["id"] == s.man.me["id"])
    assert next(c for c in mine["days"] if c["day"] == str(DAY))["shift"] == "Early"
    assert {p["id"] for p in s.boss.get("/hr/week")["people"]} == {s.boss.me["id"], s.man.me["id"]}
    from tests.test_field import mark
    r = mark(s.man)
    assert "Late by" in {f["label"]: f["value"] for f in s.owner.doc("attendance", r["id"])["facts"]}["Marked"]
    s.owner.post("/hr/roster", plan | dict(shift_id=None))
    assert s.man.get("/hr/me")["plan"] == []
    assert s.beta.get("/reports/shift_plan")["items"] == []


def test_from_candidate_to_employee_once(s):
    c = new(s, "candidate", title="Asha", position="Clerk", phone="9000000001", expects=30000)
    s.owner.post("/m/candidate", dict(title="Asha again", position="Clerk", phone="+91 90000 00001"), 409)
    do(s, "candidate", c, "interview", interview_on=T, interviewer=s.boss.me["id"])
    v = s.boss.get("/m/interview")["items"][0]
    assert "30000" not in str(s.boss.doc("interview", v["id"]))
    s.boss.get(f"/docs/candidate/{c}", 403)
    do(s, "interview", v["id"], "feedback", who=s.boss, score=8, advice="go_ahead", feedback="Good")
    do(s, "candidate", c, "offer", offer_amount=28000, offer_joins=T)
    o = next(x["id"] for x in s.owner.doc("candidate", c)["related"] if x["type"] == "offer")
    assert s.owner.c.get(f"/api/pdf/offer/{o}").content[:4] == b"%PDF"
    do(s, "candidate", c, "hire", want=409, joins=T)
    do(s, "offer", o, "decline", reason="Wants more")
    assert s.owner.doc("candidate", c)["status"] == "interview"
    do(s, "candidate", c, "offer", offer_amount=30000)
    o = max(x["id"] for x in s.owner.doc("candidate", c)["related"] if x["type"] == "offer")
    do(s, "offer", o, "accept")
    do(s, "candidate", c, "hire", joins=T)
    do(s, "candidate", c, "hire", want=409, joins=T)
    assert sum(x["title"] == "Asha" for x in s.owner.get("/m/employee")["items"]) == 1


def test_an_asset_is_with_one_person(s):
    a = new(s, "asset", title="Laptop", on_date=T, amount=50000, life_years=4)
    do(s, "asset", a, "assign", given_to=s.man.me["id"])
    do(s, "asset", a, "assign", want=409, given_to=s.boss.me["id"])
    assert [x["id"] for x in s.man.get("/hr/me")["assets"]] == [a]
    do(s, "asset", a, "transfer", given_to=s.boss.me["id"], condition="Good")
    do(s, "asset", a, "repair", note="Screen")
    do(s, "asset", a, "fixed")
    assert s.owner.doc("asset", a)["status"] == "assigned"
    do(s, "asset", a, "back", condition="Scratched")
    rows = s.owner.get("/reports/asset_moves")["items"]
    assert len(rows) == 2 and {r["back_as"] for r in rows} == {"Good", "Scratched"}
    assert s.man.get("/hr/me")["assets"] == []


def test_payroll_takes_each_amount_once(s):
    from tests.test_registers import balance, books_ok
    for x in s.owner.get("/m/attendance", status="pending", size=100)["items"]:
        do(s, "attendance", x["id"], "approve")
    def agreed(kind, **kw):
        i = new(s, kind, **kw)
        do(s, kind, i, "submit")
        if s.owner.doc(kind, i)["status"] == "pending_approval":
            s.owner.approve(kind, i)
        return i
    for x in s.owner.get("/m/employee?status=active")["items"]:
        if x["title"] != "Ravi":
            do(s, "employee", x["id"], "exit", last_day_on="2020-01-02", reason="Test") if x["on_date"] < "2020-01-02" else None
    bonus = agreed("pay_item", parent_id=s.emp, type="arrears", on_date=T, amount=1000, notes="Last month")
    cut = agreed("pay_item", parent_id=s.emp, type="deduction", on_date=T, amount=300, notes="Lost card")
    loan = agreed("staff_loan", parent_id=s.emp, amount=5000, monthly=3000, on_date=T)
    s.owner.post("/m/staff_loan", dict(parent_id=s.emp, amount=100, monthly=300, on_date=T), 400)
    do(s, "staff_loan", loan, "pay", paid_on=T, account="Bank")
    p = new(s, "payroll", on_date=T)
    s.owner.post("/m/payroll", dict(on_date=T), 409)
    do(s, "payroll", p, "submit")
    if s.owner.doc("payroll", p)["status"] == "pending_approval":
        s.owner.approve("payroll", p)
    slip = s.man.get("/m/payslip")["items"]
    assert len(slip) == 1 and float(slip[0]["amount"]) == 22000 + 5000 + 1000 - 300 - 3000
    assert s.seller2.get("/m/payslip")["items"] == []
    s.seller2.get(f"/docs/payslip/{slip[0]['id']}", 404)
    assert s.man.c.get(f"/api/pdf/payslip/{slip[0]['id']}").content[:4] == b"%PDF"
    assert [s.owner.doc("pay_item", i)["status"] for i in (bonus, cut)] == ["in_payroll"] * 2
    assert float({f["label"]: f["value"] for f in s.owner.doc("staff_loan", loan)["facts"]}["Still to come back"]) == 2000
    assert abs(balance(s, "Employee advances") - 2000) < 0.01
    do(s, "payroll", p, "paid", account="Bank", paid_on=T)
    assert s.owner.doc("pay_item", bonus)["status"] == "paid"
    books_ok(s)


def test_absent_days_only_count_when_decided(s):
    s.owner.call("PUT", "/admin/settings", 200, json={"values": {"absence_unpaid": True}})
    nxt = (DAY.replace(day=1) - timedelta(days=1)).replace(day=1)
    s.owner.post("/m/payroll", dict(on_date=str(nxt)), 400)  # no weekly day off is set yet
    s.owner.call("PUT", "/admin/settings", 200, json={"values": {"weekly_off": "sunday"}})
    p = new(s, "payroll", on_date=str(nxt))
    row = next(r for r in s.owner.doc("payroll", p)["panels"][0]["rows"] if r["name"] == "Ravi")
    assert row["absent"] > 20 and row["paid_days"] < 10
    s.owner.call("PUT", "/admin/settings", 200, json={"values": {"absence_unpaid": False}})


def test_reports_and_board(s):
    s.owner.get("/boards/hr")
    for r in NEW:
        s.owner.get(f"/reports/{r}")
        assert s.beta.get(f"/reports/{r}")["items"] == []
        s.sales_executive.get(f"/reports/{r}", 403)
