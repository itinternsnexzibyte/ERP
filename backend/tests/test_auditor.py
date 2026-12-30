"""Dashboard D14: read-only on the server, only the given years and parts, statements that agree, and packs."""
import io
import zipfile
from datetime import date

import pytest

from app.auditor import year_of
from tests.test_factory_and_workshop import fresh
from tests.test_registers import T, do, new
from tests.test_workflow import ship_order

Y = year_of(date.today())
OLD = f"{int(Y[:4]) - 2}-{(int(Y[:4]) - 1) % 100:02d}"


@pytest.fixture(scope="module")
def s(w):
    w.au, w.ext = fresh(w, "auditor"), fresh(w, "auditor")
    w.au.get("/boards/audit", 403)  # nothing before an access is given
    pid = w.product("AU-1")
    w.stock(pid, 10)
    w.k = w.customer()
    w.order1 = w.order(pid, 2, cust=w.k)
    w.inv = ship_order(w, w.order1)[0]
    w.owner.post("/receipts", customer_id=w.k, received_on=T, method="cash", amount=500)
    w.owner.post("/m/audit_grant", dict(user_id=w.accountant.me["id"], access="internal", years=[Y], parts=["books"]), 400)
    w.owner.post("/m/audit_grant", dict(user_id=w.ext.me["id"], access="external", years=[Y], parts=["gst"]), 400)  # no last day
    new(w, "audit_grant", user_id=w.au.me["id"], access="internal", years=[Y], parts=["books", "gst", "tds", "sales", "trail"])
    w.g = new(w, "audit_grant", user_id=w.ext.me["id"], access="external", years=[OLD], parts=["gst"], due_on=T)
    return w


def test_every_write_is_refused(s):
    a = s.au
    for path, body in (("/customers", dict(name="X", phone="9800000001")), ("/m/voucher", dict(type="journal", on_date=T)), (f"/orders/{s.order1}/confirm", {}), ("/m/audit_grant", {}), ("/receipts", dict(customer_id=s.k)), ("/m/period", {}), ("/leads", {}), ("/m/tds", {}), ("/products", {})):
        assert a.c.post("/api" + path, json=body).status_code == 403, path
    for call in (a.c.put, a.c.patch):
        assert call(f"/api/customers/{s.k}", json=dict(name="Changed")).status_code in (403, 405)
    assert a.c.delete(f"/api/customers/{s.k}").status_code in (403, 405)
    assert all(x["key"] not in ("edit", "cancel", "approve", "submit") for x in a.doc("invoice", s.inv)["actions"])
    a.post("/m/finding", dict(title="Please explain", area="Sales"))


def test_years_and_parts(s):
    day = f"{Y[:4]}-04-01"
    s.au.get("/reports/day_book", **{"from": day, "to": T})
    s.au.get("/reports/day_book", 403, **{"from": "2021-01-01", "to": T})
    s.au.get("/reports/stock_valuation", 403)
    s.au.get("/m/bank_account", 403)
    e = s.ext
    e.get("/reports/day_book", 403)
    assert e.get("/reports/gst_sales")["items"] == []  # their year, not today's
    e.get("/reports/gst_sales", 403, **{"from": day, "to": T})
    e.get(f"/docs/invoice/{s.inv}", 403)
    e.get("/admin/audit", 403)
    e.get("/accounts/summary", 403)
    d = e.get("/boards/audit")
    assert "500" not in str(d["kpis"])
    do(s, "audit_grant", s.g, "end", reason="Finished")
    e.get("/reports/gst_sales", 403)


def test_statements_agree(s):
    span = {"from": f"{Y[:4]}-04-01", "to": T}
    t = s.au.get("/reports/trial_balance_full", **span)["items"]
    add = lambda k: round(sum(float(r[k]) for r in t), 2)
    assert t and add("pd") == add("pc") and add("cd") == add("cc") and add("od") == add("oc")
    pl = {r["account"]: float(r["low"]) for r in s.au.get("/reports/profit_loss", **span)["items"]}
    cmp_ = {r["account"]: float(r["low"]) for r in s.au.get("/reports/profit_compare", **span)["items"]}
    assert pl["Net profit"] == cmp_["Net profit"]
    b = s.au.get("/reports/balance_sheet", **span)["items"]
    a, z = (float(next(r["low"] for r in b if r["part"] == p and r["account"] == "Total")) for p in ("What we have", "Where it came from"))
    assert a == z
    assert float(next(r["low"] for r in b if r["account"] == "Profit so far")) == pl["Net profit"]
    g = s.au.get("/reports/gst_sales", **span)["items"]
    assert g and "irn" in g[0]


def test_tds_with_and_without_pan(s):
    x = new(s, "tds", supplier_id=s.s1, section="194C", on_date=T, base=10000, rate=2)
    s.owner.post("/m/tds", dict(supplier_id=s.s1, section="194C", on_date=T, base=1, rate=2, pan="12"), 400)
    row = s.au.get("/reports/tds_register")["items"][0]
    assert row["pan"] == "PAN missing"
    new(s, "tds", supplier_id=s.s2, section="194C", on_date=T, base=100, rate=2, pan="ABCDE1234F")
    assert x and {r["what"]: float(r["gap"]) for r in s.au.get("/reports/tds_books")["items"]} == {"Deducted": 0, "Paid by challan": 0}


def test_trail(s):
    s.owner.put(f"/customers/{s.k}", s.owner.get(f"/customers/{s.k}") | dict(name="Renamed Buyer"))
    rows = s.au.get("/admin/audit", category="master")["items"]
    hit = next(r for r in rows if "Renamed Buyer" in str(r["changes"]))
    assert hit["changes"]["name"][1] == "Renamed Buyer" and hit["role"] == "Owner"
    ids = [r["id"] for r in s.au.get("/admin/audit")["items"]]
    assert ids == sorted(ids, reverse=True)
    assert s.au.get("/admin/audit", category="financial")["total"] and s.au.get("/admin/audit", category="approval")["total"]
    from sqlalchemy import text

    from app.db import SessionLocal
    for change in ("update audit_logs set action='x'", "delete from audit_logs"):
        with SessionLocal() as db, pytest.raises(Exception):
            db.execute(text(change))


def test_packs(s):
    ask = lambda who, want=200, **kw: who.post("/audit/packs", dict(year=Y, parts=["financial", "gst", "tds", "evidence"], format="xlsx") | kw, want)
    ask(s.au, 403, year=OLD)
    ask(s.au, 400, year=Y, **{"from": "2021-01-01"})
    ask(s.sales_executive, 403)
    p = ask(s.au)["id"]
    d = s.au.doc("audit_pack", p)
    assert d["status"] == "ready", d
    z = zipfile.ZipFile(io.BytesIO(s.au.get(f"/audit/packs/{p}/file").content))
    names = z.namelist()
    assert "financial/trial_balance_full.xlsx" in names and "gst/gst_sales.xlsx" in names and "tds/tds_section.xlsx" in names and "evidence/trail_register.xlsx" in names
    assert z.read("gst/gst_sales.xlsx")[:2] == b"PK" and b"Alpha Test Company" in z.read("ABOUT.txt")
    f = ask(s.au, parts=["tds"], format="pdf")["id"]
    z = zipfile.ZipFile(io.BytesIO(s.au.get(f"/audit/packs/{f}/file").content))
    assert z.read("tds/tds_register.pdf")[:4] == b"%PDF"
    s.beta.get(f"/audit/packs/{p}/file", 404)
    s.accountant.get(f"/audit/packs/{p}/file", 403)
    assert any("packs" in r["path"] for r in s.owner.get("/reports/access_register")["items"])
    from app import models as m
    from app.db import SessionLocal
    with SessionLocal() as db:
        x = db.get(m.Record, p)
        x.data = {**x.data, "until": "2020-01-01"}
        db.commit()
    s.au.get(f"/audit/packs/{p}/file", 410)
    from app.jobs import run_sweep
    run_sweep()
    assert s.owner.doc("audit_pack", p)["status"] == "ended"


def test_reports_and_board(s):
    from app.reports_api import REPORTS
    assert s.au.get("/boards/audit", year=Y)["kpis"] and s.owner.get("/boards/audit")["kpis"]
    for k in [k for k, r in REPORTS.items() if r["area"] == "audit"] + ["trial_balance_full", "gst_gaps", "itc_register", "einvoice_register", "eway_register", "gst_return_register", "tds_party", "tds_section", "tds_challans"]:
        s.owner.get(f"/reports/{k}")
        seen = s.beta.get(f"/reports/{k}")["items"]
        assert "Alpha" not in str(seen) and "@alpha.test" not in str(seen), k
