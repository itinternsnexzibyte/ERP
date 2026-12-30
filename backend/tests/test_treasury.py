"""Dashboard D10: accounts, statement import, matching with evidence, reconciliation, cheques and settlements."""
from datetime import date, timedelta

import pytest

from tests.test_registers import T, balance, books_ok, do, new

DAY = date.today()


@pytest.fixture(scope="module")
def s(w):
    w.bank = new(w, "bank_account", title="HDFC Current", bank="HDFC Bank", account_no="50100012345678", ifsc="hdfc0001234", type="current")
    return w


def line(s, amount, title="NEFT", ref=None, day=T):
    return new(s, "bank_txn", bank=s.bank, on_date=day, title=title, reference=ref, **({"money_in": amount} if amount > 0 else {"money_out": -amount}))


def voucher(s, amount, **kw):
    v = new(s, "voucher", type="receipt", on_date=T, title="Money in", lines=[dict(account="HDFC Current", debit=amount), dict(account="Capital", credit=amount)])
    do(s, "voucher", v, "submit")
    if s.owner.doc("voucher", v)["status"] == "pending_approval":
        s.owner.approve("voucher", v)
    return s.owner.doc("voucher", v)["no"]


def test_accounts_are_masked_and_changes_need_two(s):
    d = s.owner.get("/m/bank_account")["items"][0]
    assert d["account_no"] == "XXXXXXXXXX5678"
    assert "50100012345678" not in str(s.owner.doc("bank_account", s.bank))
    assert b"50100012345678" not in s.owner.c.get("/api/m/bank_account", params=dict(export="csv")).content
    s.owner.post("/m/bank_account", dict(title="Copy", bank="HDFC", account_no="50100012345678", ifsc="HDFC0001234"), 409)
    s.owner.post("/m/bank_account", dict(title="Bad", bank="HDFC", ifsc="12"), 400)
    s.accountant.put(f"/m/bank_account/{s.bank}", dict(account_no="50100099999999"))
    assert s.owner.get("/m/bank_account")["items"][0]["account_no"].endswith("5678")
    do(s, "bank_account", s.bank, "agree")
    assert s.owner.get("/m/bank_account")["items"][0]["account_no"].endswith("9999")
    do(s, "bank_account", s.bank, "open", opening=1000, side="in_credit", opened_on=str(DAY - timedelta(days=40)))
    do(s, "bank_account", s.bank, "open", want=409, opening=1000, side="in_credit", opened_on=T)
    assert balance(s, "HDFC Current") == 1000
    s.beta.get(f"/docs/bank_account/{s.bank}", 404)


def test_an_amount_alone_is_never_enough(s):
    a, b = voucher(s, 500), voucher(s, 500)
    t = line(s, 500)
    d = s.owner.doc("bank_txn", t)
    assert d["status"] == "unmatched" and len(d["panels"][0]["rows"]) == 2
    u = line(s, 500, title=f"IMPS {a}")
    assert s.owner.doc("bank_txn", u)["status"] == "suggested"
    do(s, "bank_txn", u, "refuse")
    d = {f["label"]: f["value"] for f in s.owner.doc("bank_txn", u)["facts"]}
    assert d.get("Suggestion") == b  # the only one left near that day; still not confirmed
    do(s, "bank_txn", u, "match", match_no=a)
    do(s, "bank_txn", t, "match", want=400, match_no=a)
    do(s, "bank_txn", t, "match", match_no=b)
    c = voucher(s, 70)
    x = line(s, 90)
    do(s, "bank_txn", x, "match", want=400, match_no=c)  # another amount
    e = voucher(s, 20)
    do(s, "bank_txn", x, "match", match_no=f"{c}, {e}")
    do(s, "bank_txn", x, "undo", reason="Check")
    do(s, "bank_txn", x, "match", match_no=f"{c}, {e}")


def test_reconciliation(s):
    v = voucher(s, 40)  # in the books, not at the bank
    fee = line(s, -15, title="CHARGES")
    body = dict(bank=s.bank, on_date=str(DAY - timedelta(days=30)), due_on=T)
    r = new(s, "bank_recon", **body, amount=2075)
    s.owner.post("/m/bank_recon", body | dict(amount=1), 409)
    do(s, "bank_recon", r, "submit", want=400)  # the fee has no entry yet
    do(s, "bank_txn", fee, "post", account="Bank charges")
    d = s.accountant.doc("bank_recon", r)
    do(s, "bank_recon", r, "again")
    f = {f["label"]: f["value"] for f in s.owner.doc("bank_recon", r)["facts"]}
    assert float(f["Balance in the books"]) == 1000 + 500 + 500 + 90 + 40 - 15 and float(f["Not explained"]) == 0
    s.owner.put(f"/m/bank_recon/{r}", dict(amount=2070))
    do(s, "bank_recon", r, "submit", want=400)  # five are not explained
    s.owner.put(f"/m/bank_recon/{r}", dict(amount=2075))
    do(s, "bank_recon", r, "submit", who=s.accountant)
    s.owner.approve("bank_recon", r)
    assert s.owner.doc("bank_recon", r)["status"] == "reconciled"
    s.owner.post("/m/bank_txn", dict(bank=s.bank, on_date=T, title="Late", money_in=5), 409)
    do(s, "bank_recon", r, "reopen", who=s.accountant, want=403, reason="x")
    do(s, "bank_recon", r, "reopen", reason="A line was missing")
    assert s.owner.get("/reports/recon_open")["items"][0]["no"] == v
    books_ok(s)


def test_import_keeps_its_history(s):
    csv = f"Date,Narration,Withdrawal Amt,Deposit Amt,Closing Balance\n{T},UPI A,,11,2086\n{T},UPI B,,x1,\n".encode()
    up = lambda **kw: s.owner.call("POST", "/m/bank_txn/import", files={"file": ("july.csv", csv, "text/csv")}, data=dict(bank=s.bank, **kw))
    up()
    assert s.owner.get("/m/bank_import")["items"] == []
    up(save="true")
    up(save="true")
    rows = s.owner.get("/m/bank_import")["items"]
    assert [(float(r["new"] or 0), float(r["already"] or 0)) for r in rows] == [(0, 1), (1, 0)]


def test_cheques(s):
    k = s.customer()
    c = new(s, "cheque", direction="received", customer_id=k, cheque_no="000123", on_date=T, amount=300)
    s.owner.post("/m/cheque", dict(direction="received", customer_id=k, cheque_no="000123", on_date=T, amount=300), 409)
    s.owner.post("/m/cheque", dict(direction="issued", customer_id=k, cheque_no="1", on_date=T, amount=300), 400)
    do(s, "cheque", c, "deposit")
    do(s, "cheque", c, "bounce", reason="Funds", charge=100)
    r = do(s, "cheque", c, "tell")
    assert "waiting" in r["message"]
    do(s, "cheque", c, "tell", want=409)
    d = new(s, "cheque", direction="received", customer_id=k, cheque_no="000124", on_date=T, amount=300)
    do(s, "cheque", d, "cancel", reason="Wrong date")


def test_settlement_reaches_the_bank(s):
    a, b = voucher(s, 600), voucher(s, 400)
    s.owner.post("/m/settlement", dict(title="Pay", on_date=T, batch="B1", gross=1000, refunds=50), 400)
    x = new(s, "settlement", title="Pay", on_date=T, batch="BATCH77", gross=1000, charges=20, charge_gst=3.6, account="HDFC Current", receipts=f"{a}, {b}")
    do(s, "settlement", x, "post")
    line(s, 900, title="PG", ref="BATCH77")
    assert "900.00" in str(s.owner.get("/reports/settlement_gaps")["items"])
    t = line(s, 976.4, title="PG SETTLEMENT BATCH77")
    assert s.owner.doc("bank_txn", t)["status"] == "suggested"
    do(s, "bank_txn", t, "accept")
    assert s.owner.doc("settlement", x)["status"] == "received"
    books_ok(s)


def test_board_and_reports(s):
    from app.reports_api import REPORTS
    d = s.owner.get("/boards/bank", account=s.bank)
    row = d["panels"][0]["rows"]
    assert len(row) == 1 and row[0]["number"].startswith("XXX")
    s.sales_executive.get("/boards/bank", 403)
    keys = [k for k, r in REPORTS.items() if r["area"] == "bank"]
    assert len(keys) >= 15
    for k in keys:
        s.owner.get(f"/reports/{k}")
        if k != "bank_vs_books":
            assert s.beta.get(f"/reports/{k}")["items"] == [], k
    from app.jobs import run_sweep
    run_sweep()
