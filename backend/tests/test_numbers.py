"""The counters were emptied once while phones and suppliers stayed. Signing in then failed with 'This already exists'."""
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app import models as m
from app.core import mend_numbers
from app.db import SessionLocal
from app.main import app
from tests.conftest import PW


def sign_in(w, phone):
    c = TestClient(app, headers={"x-erp": "1", "x-device": phone}, raise_server_exceptions=False)
    return c.post("/api/auth/login", json={"email": w.sales_executive.me["email"], "password": PW})


def test_counters_behind_the_records_are_mended(w):
    S = m.DocSequence
    w.customer()
    w.owner.post("/suppliers", name="Stays", state_code="36", email="stays@supplier.test", phone="9000000001")
    assert sign_in(w, "a" * 32).status_code == 200
    with SessionLocal() as db:
        before = {(x.company_id, x.prefix, x.year): x.next_no for x in db.scalars(select(S))}
        db.execute(delete(S))
        db.commit()
    r = sign_in(w, "b" * 32)
    assert r.status_code == 409 and "already exists" in r.json()["message"]  # what people saw
    with SessionLocal() as db:
        mend_numbers(db)
        mend_numbers(db)
        db.commit()
        after = {(x.company_id, x.prefix, x.year): x.next_no for x in db.scalars(select(S))}
    assert after[next(k for k in before if k[1] == "DV")] == before[next(k for k in before if k[1] == "DV")]
    assert all(before[k] >= n for k, n in after.items())
    assert sign_in(w, "b" * 32).status_code == 200
    w.owner.post("/suppliers", name="Next", state_code="36", email="next@supplier.test", phone="9000000002")
