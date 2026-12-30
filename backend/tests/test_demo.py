"""DEMO: every business workflow of the specification, from its first step to its last, through the API the screens use.

Run it with:  .venv/Scripts/python -m pytest tests/test_demo.py -v
It uses the test database, which is wiped first, so nothing reaches the real one. """
from datetime import date, timedelta

from sqlalchemy import text

from app.db import SessionLocal, engine
from tests.test_registers import balance, books_ok, do, new
from tests.test_rules import make_po, receive
from tests.test_workflow import SOON, books, ship_order

T = date.today().isoformat()
YEAR_END = (date.today() + timedelta(days=364)).isoformat()


def related(who, kind, id, of):
    return [r["id"] for r in who.doc(kind, id)["related"] if r["type"] == of]


def submit(w, kind, id):
    """Send for approval, and approve it as somebody else when a second person is needed."""
    do(w, kind, id, "submit")
    if w.owner.doc(kind, id)["status"] == "pending_approval":
        for who in (w.owner, w.accountant):
            if any(a["key"] == "approve" for a in who.doc(kind, id)["actions"]):
                who.approve(kind, id)
                break


def owed(w, inv):
    return w.accountant.doc("invoice", inv)["totals"][-1]["value"]


def test_demo_lead_to_cash_and_procure_to_pay(w):
    """Enquiry, quotation, order, shortage, supplier quotations, purchase, receipt, invoice, dispatch, delivery, payment."""
    from tests.test_workflow import test_full_demonstration
    test_full_demonstration(w)


def test_demo_w1_w9_shortage_to_purchase_and_backorder(w):
    pid = w.product("DEMO-W1")
    w.stock(pid, 3)
    first, second = w.order(pid, 5), w.order(pid, 4)
    prs = related(w.sales_executive, "order", first, "requisition") + related(w.sales_executive, "order", second, "requisition")
    assert [w.purchase_executive.doc("requisition", p)["lines"][0]["qty"] for p in prs] == [2, 4]
    receive(w, make_po(w, pid, 6), 4)  # part of it arrives: the older order is filled first
    waiting = lambda o: w.owner.doc("order", o)["lines"][0]
    b = w.bal(pid)
    assert (b["on_hand"], b["reserved"], b["free"]) == (7, 7, 0)
    ship_order(w, first)
    assert w.bal(pid)["on_hand"] == 2 and waiting(second)


def test_demo_w2_field_attendance_with_a_code(w):
    from tests.test_field import test_field_attendance_needs_a_code
    test_field_attendance_needs_a_code(w)
    do(w, "attendance", w.sales_executive.get("/hr/today")["record"]["id"], "approve")  # payroll waits for this


def test_demo_own_workflow(w):
    from tests.test_field import test_workflow_runs_its_steps_in_order
    test_workflow_runs_its_steps_in_order(w)


def test_demo_w2_attendance_before_ten(w):
    who = w.team_leader
    r = who.call("POST", "/hr/punch", data=dict(place="home"))
    who.call("POST", "/hr/punch", data=dict(place="home"))
    who.call("POST", "/hr/punch", 409, data=dict(place="home"))
    do(w, "attendance", r["id"], "approve")
    assert w.owner.doc("attendance", r["id"])["status"] == "approved"
    from app.core import SETTINGS
    assert SETTINGS["attendance_hour"][0] == 10  # after this hour managers are alerted


def test_demo_w3_no_dispatch_without_invoice_and_eway(w):
    from tests.test_rules import test_eway_bill_gate
    test_eway_bill_gate(w)


def test_demo_w4_cash_discount_and_credit_block(w):
    from tests.test_rules import test_cash_discount_inside_the_window, test_old_debt_blocks_new_orders_until_paid
    test_cash_discount_inside_the_window(w)
    test_old_debt_blocks_new_orders_until_paid(w)


def test_demo_w5_w6_w10_whatsapp_messages(w):
    """Invoice, receipt, credit note and statement messages are prepared with the balance before and after. A person sends them."""
    pid, k = w.product("DEMO-WA"), w.customer()
    w.stock(pid, 5)
    for event in ("invoice", "receipt", "note", "statement"):
        t = new(w, "template", title=f"Demo {event}", event=event, body="{customer}: {number} for {amount}. Before {previous}, now {outstanding}." if event != "statement" else "You owe {outstanding}.")
        do(w, "template", t, "approve")
    new(w, "consent", customer_id=k, channel="whatsapp", on_date=T)
    said = lambda: [str(w.owner.doc("message", i["id"])) for i in w.owner.get("/m/message", customer_id=k)["items"]]
    inv, _ = ship_order(w, w.order(pid, 1, cust=k))
    n = new(w, "note", type="customer_credit", customer_id=k, against=inv, reason="Rate difference", on_date=T, amount=100, tax_rate=18)
    submit(w, "note", n)
    assert w.owner.doc("note", n)["status"] == "posted"
    w.accountant.post("/receipts", customer_id=k, received_on=T, method="cash", amount=62)
    r = w.owner.post("/messages/statements", template=t)
    assert r["message"].startswith("1 message")
    all_ = " | ".join(said())
    assert "Before 0.00, now 1,180.00" in all_ and "Before 1,180.00, now 1,062.00" in all_ and "Before 1,062.00, now 1,000.00" in all_ and "You owe 1,000.00" in all_, all_
    x = w.owner.get("/m/message", customer_id=k)["items"][0]["id"]
    assert do(w, "message", x, "open")["open_url"].startswith("https://wa.me/91")
    do(w, "message", x, "sent")
    quiet = w.customer()  # no consent, so nothing is prepared and the sale is not held up
    ship_order(w, w.order(pid, 1, cust=quiet))
    assert w.owner.get("/m/message", customer_id=quiet)["total"] == 0
    books(w)


def test_demo_w8_marketplace_to_cash(w):
    pid = w.product("DEMO-MK")
    w.stock(pid, 10)
    a = new(w, "market_account", title="Demo Amazon shop", marketplace="Amazon", warehouse_id=w.wh)
    o = new(w, "market_order", marketplace="Amazon", order_id="A-1", listing="L-1", on_date=T, qty=2, amount=2360)
    do(w, "market_order", o, "ship", want=409)  # the listing is not linked yet
    new(w, "sku_map", marketplace="Amazon", listing="L-1", product_id=pid)
    do(w, "market_order", o, "link")
    do(w, "market_order", o, "ship", awb="AWB1")
    assert w.bal(pid)["on_hand"] == 8
    w.owner.post("/m/market_order", dict(marketplace="Amazon", order_id="A-1", listing="L-1", on_date=T, qty=2, amount=2360), 409)
    r = new(w, "market_return", order_id="A-1", on_date=T, qty=1)
    do(w, "market_return", r, "take", good=True)
    assert w.bal(pid)["on_hand"] == 9
    s = new(w, "market_settlement", account_id=a, on_date=T, batch="S-1", amount=1000, fees=150, fee_gst=27, tcs=3, paid_into="Bank")
    do(w, "market_settlement", s, "post")
    assert balance(w, "Marketplace fees") == 150
    books_ok(w)


def test_demo_stock_to_replenishment(w):
    from tests.test_rules import test_reorder_suggestion_and_duplicate
    test_reorder_suggestion_and_duplicate(w)


def test_demo_dealer_to_order(w):
    from tests.test_registers import test_dealer_portal_shows_only_their_own
    pid = w.product("REG-1D")
    w.stock(pid, 20)
    with engine.begin() as db:
        db.execute(text("update products set name='REG-1 demo' where id=:i"), {"i": pid})
    test_dealer_portal_shows_only_their_own(w, pid)


def test_demo_call_to_collection(w):
    k = w.customer()
    c = new(w, "call_campaign", title="Demo collection", purpose="collection")
    do(w, "call_campaign", c, "run")
    new(w, "call", customer_id=k, parent_id=c, on_date=T, outcome="promised_to_pay", promise_on=SOON, promise_amount=500)
    assert float(w.owner.get("/collections", customer_id=k)["items"][0]["promise_amount"]) == 500
    assert w.owner.get("/receipts", customer_id=k)["total"] == 0  # a promise is not a payment


def test_demo_w7_hire_to_pay_with_incentive(w):
    """Candidate to employee; target met, incentive approved, and paid in the same payroll."""
    from tests.test_rules import test_collections_targets_incentives
    c = new(w, "candidate", title="Demo Joiner", position="Clerk")
    do(w, "candidate", c, "interview", interview_on=T)
    do(w, "candidate", c, "offer", offer_amount=18000)
    do(w, "candidate", c, "hire", want=409, joins=YEAR_END)  # nobody joins before saying yes
    do(w, "offer", next(x["id"] for x in w.owner.doc("candidate", c)["related"] if x["type"] == "offer"), "accept")
    do(w, "candidate", c, "hire", joins=YEAR_END)
    assert any(e["title"] == "Demo Joiner" for e in w.owner.get("/m/employee")["items"])
    s = w.sales_executive
    new(w, "employee", title="Demo Seller", user_id=s.me["id"], on_date="2020-01-01", basic=20000, hra=5000, pf=True)
    test_collections_targets_incentives(w)
    earned = sum(float(i["amount"]) for i in w.owner.get("/incentives")["items"])
    assert earned > 0
    p = new(w, "payroll", on_date=T)
    submit(w, "payroll", p)
    slip = s.get("/m/payslip")["items"]
    assert len(slip) == 1 and abs(float(slip[0]["amount"]) - (25000 - 1800 + earned)) < 0.01
    do(w, "payroll", p, "paid", account="Bank", paid_on=T)
    assert abs(balance(w, "Salaries payable")) < 0.01
    books_ok(w)


def test_demo_plan_to_produce(w):
    raw, fin = w.product("DEMO-RAW"), w.product("DEMO-FIN")
    w.stock(raw, 20, cost=50)
    b = new(w, "bom", title="Demo box", product_id=fin, qty=1, lines=[dict(product_id=raw, qty=2)])
    do(w, "bom", b, "approve")
    p = new(w, "plan", product_id=fin, qty=5, due_on=SOON, warehouse_id=w.wh)
    do(w, "plan", p, "order")
    o = w.owner.get("/m/work_order")["items"][0]["id"]
    do(w, "work_order", o, "release")
    do(w, "work_order", o, "issue")
    do(w, "work_order", o, "progress", stage="Cutting", good=5)
    do(w, "work_order", o, "receive", good=5)
    assert (w.bal(raw)["on_hand"], w.bal(fin)["on_hand"]) == (10, 5)
    assert w.owner.doc("work_order", o)["status"] == "completed" and abs(balance(w, "Work in progress")) < 0.01
    books_ok(w)


def test_demo_service_to_renewal(w):
    from tests.test_registers import test_service_job_to_bill
    pid, k = w.product("DEMO-SV"), w.customer()
    w.stock(pid, 5)
    s = new(w, "service_request", title="Not working", customer_id=k, product_id=pid)
    do(w, "service_request", s, "job")
    assert w.owner.get("/m/job_card", customer_id=k)["total"] == 1
    a = new(w, "amc", title="Demo care", customer_id=k, on_date=T, due_on=YEAR_END, visits=4, amount=4000, tax_rate=18)
    do(w, "amc", a, "start")
    assert w.owner.get("/m/amc_visit", customer_id=k)["total"] == 4
    do(w, "amc", a, "bill")
    assert float(w.owner.get("/invoices", customer_id=k)["items"][0]["total"]) == 4720
    do(w, "amc", a, "renew", amount=4500)
    assert w.owner.doc("amc", a)["status"] == "renewed"
    test_service_job_to_bill(w, pid)


def test_demo_warranty_claim(w):
    pid, k = w.product("DEMO-WR"), w.customer()
    w.stock(pid, 2)
    new(w, "warranty_rule", product_id=pid, months=12)
    ship_order(w, w.order(pid, 1, cust=k))
    from app import mis, models as m
    from app.jobs import system_ctx
    with SessionLocal() as db:  # the background work registers it
        mis.daily(system_ctx(db, db.get(m.Company, w.a)))
        db.commit()
    x = w.owner.get("/m/warranty", customer_id=k)["items"][0]["id"]
    do(w, "warranty", x, "claim", problem="Leaks")
    c = w.owner.get("/m/claim", customer_id=k)["items"][0]["id"]
    do(w, "claim", c, "accept")
    assert w.owner.get("/m/job_card", customer_id=k)["total"] == 1


def test_demo_inter_company(w):
    pid = w.product("DEMO-IC")
    w.stock(pid, 10)
    far = w.beta.post("/warehouses", code="BWH", name="Beta warehouse")["id"]
    s = new(w, "interco", company="BBB", on_date=T, warehouse_id=w.wh, lines=[dict(product_id=pid, qty=4, rate=700, tax=18)])
    do(w, "interco", s, "send")
    assert w.bal(pid)["on_hand"] == 6
    i = w.beta.get("/m/interco_in")["items"][0]["id"]
    do(w, "interco_in", i, "accept", who=w.beta, warehouse=far)
    do(w, "interco_in", i, "accept", who=w.beta, want=409, warehouse=far)
    assert w.owner.doc("interco", s)["status"] == "accepted"
    there = {r["account"]: float(r["debit"]) - float(r["credit"]) for r in w.beta.get("/reports/trial_balance")["items"]}
    assert balance(w, "Inter-company") == -there["Inter-company"] == 3304
    books_ok(w)


def test_demo_record_to_report(w):
    from tests.test_registers import test_bank_statement_import_and_match, test_locked_period_refuses_entries, test_voucher_posts_once_and_reverses
    test_voucher_posts_once_and_reverses(w)
    test_locked_period_refuses_entries(w)
    test_bank_statement_import_and_match(w)
    for r in ("trial_balance", "profit_loss", "balance_sheet"):
        assert w.owner.get(f"/reports/{r}")["items"], r
    g = new(w, "gst_return", type="GSTR-3B", on_date=T)
    do(w, "gst_return", g, "review")
    do(w, "gst_return", g, "file", arn="AA360000000000A", filed_on=T)
    books(w)


def test_demo_price_list(w):
    from tests.test_registers import test_price_upload_is_checked_approved_and_undone
    test_price_upload_is_checked_approved_and_undone(w)


def test_demo_offline_to_sync(w):
    from tests.test_field import test_offline_change_that_no_longer_fits_is_kept, test_visit_done_without_internet
    test_visit_done_without_internet(w)
    test_offline_change_that_no_longer_fits_is_kept(w)
