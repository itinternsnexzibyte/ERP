"""Tests run on their own PostgreSQL database, through the real HTTP API."""
import os
import pathlib

from dotenv import dotenv_values

ENV = dotenv_values(pathlib.Path(__file__).resolve().parent.parent / ".env")
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL") or ENV["TEST_DATABASE_URL"]
assert os.environ["DATABASE_URL"].endswith("_test"), "Tests wipe their database, so its name must end in _test"

import logging  # noqa: E402
import tempfile  # noqa: E402

os.environ["STORAGE_DIR"] = tempfile.mkdtemp()
os.environ.update({k: "" for k in ("RAZORPAY_KEY_ID", "RAZORPAY_KEY_SECRET", "RAZORPAY_WEBHOOK_SECRET", "BREVO_API_KEY", "META_APP_SECRET")})  # tests never reach a real service

logging.getLogger("httpx").setLevel(logging.WARNING)
import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app import admin_api  # noqa: E402
from app.db import SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.setup import add_user, new_company  # noqa: E402

PW = "Test-pass-1234"
PEOPLE = ["owner", "admin", "sales_manager", "team_leader", "sales_executive", "inventory_manager", "warehouse_supervisor", "storekeeper", "stock_controller", "dispatch_executive", "purchase_manager", "purchase_executive", "accountant", "purchase_accounts"]


class Api:
    """One signed-in person."""
    def __init__(self, email, portal=False):
        self.c = TestClient(app, headers={"x-erp": "1"}, raise_server_exceptions=False)
        r = self.c.post("/api/auth/login", json={"email": email, "password": PW, "portal": portal})
        assert r.status_code == 200, r.text
        self.me = r.json()

    def call(self, method, path, code=200, json=None, **kw):
        r = self.c.request(method, "/api" + path, json=json, **kw)
        assert r.status_code == code, f"{method} {path}: {r.status_code} {r.text[:600]}"
        return r.json() if "json" in r.headers.get("content-type", "") else r

    def get(self, path, code=200, **kw):
        return self.call("GET", path, code, params=kw)

    def post(self, path, json=None, want=200, **kw):
        return self.call("POST", path, want, json={**(json or {}), **kw} if not isinstance(json, list) else json)

    def put(self, path, json, code=200):
        return self.call("PUT", path, code, json=json)

    def doc(self, kind, id, portal=False):
        return self.get(f"{'/portal' if portal else ''}/docs/{kind}/{id}")

    def approve(self, kind, id, code=200):
        d = self.doc(kind, id)
        a = next((x for x in d["actions"] if x["key"] == "approve"), None)
        assert a, f"{self.me['role']} cannot approve {kind} {id}: {d['status']}"
        return self.post(a["path"], {"approve": True}, code)


class World:
    pass


@pytest.fixture(scope="module")
def w():
    """Two empty companies with one person in each role. Every file starts from a fresh database."""
    engine.dispose()
    with engine.begin() as c:
        c.execute(text("drop schema public cascade; create schema public"))
    root = pathlib.Path(__file__).resolve().parent.parent
    cfg = Config(root / "alembic.ini")
    cfg.set_main_option("script_location", str(root / "alembic"))
    command.upgrade(cfg, "head")
    admin_api.limit = lambda *a: None  # the limiter has its own test
    x = World()
    with SessionLocal() as db:
        a, b = new_company(db, "AAA", "Alpha Test Company", gstin="36AAAAA0000A1Z5"), new_company(db, "BBB", "Beta Test Company")
        for r in PEOPLE:
            add_user(db, a, r.replace("_", " ").title(), f"{r}@alpha.test", r, PW)
        add_user(db, a, "Second Seller", "seller2@alpha.test", "sales_executive", PW)
        add_user(db, b, "Beta Owner", "owner@beta.test", "owner", PW)
        db.commit()
        for c in (a, b):  # most tests sell on credit; test_invoice_mail.py covers paying first, which is the normal rule
            c.settings = {**(c.settings or {}), "paid_before_dispatch": False}
        db.commit()
        x.a, x.b = a.id, b.id
    for r in PEOPLE:
        setattr(x, r, Api(f"{r}@alpha.test"))
    x.seller2, x.beta = Api("seller2@alpha.test"), Api("owner@beta.test")
    o = x.owner
    look = o.get("/lookups")
    unit = next(u["value"] for u in look["units"] if u["label"] == "NOS")
    x.wh = o.post("/warehouses", code="MAIN", name="Main warehouse", address="Plot 1")["id"]
    x.wh2 = o.post("/warehouses", code="EAST", name="East warehouse")["id"]
    x.product = lambda sku, **kw: o.post("/products", sku=sku, name=f"Product {sku}", unit_id=unit, **{"list_price": 1000, "standard_cost": 600, "max_discount": 20, **kw})["id"]
    x.supplier = lambda name: o.post("/suppliers", name=name, email=f"{name.lower().replace(' ', '')}@supplier.test", state_code="36")["id"]
    x.s1, x.s2, x.s3 = x.supplier("First Supply"), x.supplier("Second Supply"), x.supplier("Third Supply")
    for s in (x.s1, x.s2, x.s3):
        if not o.get(f"/suppliers/{s}")["approved"]:
            o.post(f"/suppliers/{s}/approve")
    with SessionLocal() as db:
        from app import models as m
        c = db.get(m.Company, x.a)
        for n, s in ((1, x.s1), (2, x.s2), (3, x.s3)):
            add_user(db, c, f"Supplier {n}", f"s{n}@supplier.test", "supplier", PW, supplier_id=s)
        db.commit()
    x.p1, x.p2, x.p3 = (Api(f"s{n}@supplier.test", portal=True) for n in (1, 2, 3))
    n = [0]

    def customer(owner=None, **kw):
        n[0] += 1
        return (owner or x.sales_executive).post("/customers", name=f"Customer {n[0]}", phone=f"90000{n[0]:05d}", state_code="36", **{"email": f"customer{n[0]}@buyers.test", **kw})["id"]
    x.customer = customer

    def stock(pid, qty, cost=600, wh=None, **kw):
        a = x.stock_controller.post("/adjustments", warehouse_id=wh or x.wh, kind="opening", reason="Opening stock", items=[dict(product_id=pid, qty=qty, unit_cost=cost, **kw)])["id"]
        x.inventory_manager.approve("adjustment", a)
    x.stock = stock

    def bal(pid, wh=None):
        r = o.get("/stock", product_id=pid, warehouse_id=wh or x.wh)["items"]
        return r[0] if r else dict(on_hand=0, reserved=0, free=0)
    x.bal = bal

    def order(pid, qty, cust=None, confirm=True, price=1000, disc=0, seller=None):
        s = seller or x.sales_executive
        id = s.post("/orders", customer_id=cust or customer(s), warehouse_id=x.wh, items=[dict(product_id=pid, qty=qty, unit_price=price, discount_pct=disc)])["id"]
        if confirm:
            s.post(f"/orders/{id}/confirm")
        return id
    x.order = order
    return x
