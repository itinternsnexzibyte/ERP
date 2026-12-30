"""Size and load: 20,000 products, 3,000 customers with 40,000 invoices, and 26 people working at the same moment."""
import statistics
import time
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import text

from app.db import engine
from tests.conftest import Api
from tests.test_rules import ship_order

OFFICE, FIELD = 20, 6


def clone(c, table, row, n, **new):
    """Many copies of one real row, each with its own values where `new` says so (g counts from 1)."""
    cols = [x for x in c.execute(text("select column_name from information_schema.columns where table_schema='public' and table_name=:t and column_name<>'id' and is_generated='NEVER' order by ordinal_position"), {"t": table}).scalars()]
    pick = ", ".join(new.get(x, f't."{x}"') for x in cols)
    names = ", ".join(f'"{x}"' for x in cols)
    c.execute(text(f"insert into {table} ({names}) select {pick} from {table} t cross join generate_series(1, :n) g where t.id = :id"), {"n": n, "id": row})


def test_large_company_with_everyone_at_work(w):
    pid = w.product("BASE")
    w.stock(pid, 500)
    k = w.customer()
    inv, _ = ship_order(w, w.order(pid, 1, k))
    with engine.begin() as c:
        clone(c, "products", pid, 20_000, sku="'BIG-'||lpad(g::text,5,'0')", name="'Bath fitting '||g", barcode="null", photo="null")
        bal = c.execute(text("select id from stock_balances where product_id=:p"), {"p": pid}).scalar()
        first = c.execute(text("select min(id) from products where sku like 'BIG-%'")).scalar()
        clone(c, "stock_balances", bal, 20_000, product_id=f"{first}+g-1", on_hand="100", reserved="0", blocked="0")
        clone(c, "customers", k, 3_000, code="'BC'||g", name="'Buyer '||g", phone="'8'||lpad(g::text,9,'0')", email="'b'||g||'@buyers.test'")
        who = c.execute(text("select min(id) from customers where code='BC1'")).scalar()
        cols = set(c.execute(text("select column_name from information_schema.columns where table_schema='public' and table_name='sales_invoices'")).scalars())
        new = {"no": "'BI-'||g", "customer_id": f"{who}+(g % 3000)", "invoice_on": "current_date-(g % 360)", "due_on": "current_date-(g % 360)+30"}
        clone(c, "sales_invoices", inv, 40_000, **{a: b for a, b in new.items() if a in cols})
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as c:
        c.execute(text("analyze"))

    office = [("sales_manager", ["/dashboards/sales", "/customers", "/invoices?unpaid=1", "/orders", f"/customers/{who}"]), ("inventory_manager", ["/products?q=fitting 19", "/stock", "/dashboards/inventory"]),
              ("purchase_manager", ["/dashboards/purchase", "/purchase-orders", "/pick/product?q=199"]), ("accountant", ["/invoices", "/outstanding", "/receipts"]), ("owner", ["/reports/yearly_sales", "/reports/collection_calendar", "/approvals/desk"])]
    jobs = [(Api(f"{office[i % 5][0]}@alpha.test"), office[i % 5][1]) for i in range(OFFICE)] + [(Api("sales_executive@alpha.test"), None) for _ in range(FIELD)]
    took = {}

    def ask(api, path):
        t = time.perf_counter()
        r = api.c.get(f"/api{path}")
        took.setdefault(path, []).append(time.perf_counter() - t)
        assert r.status_code == 200, (path, r.text[:200])

    def work(job):
        api, paths = job
        for n in range(3):
            for path in paths or ["/customers", "/pick/product?q=BIG-0", "/visits"]:
                ask(api, path)
            if not paths:  # the field writes orders on the same product while the office reads
                t = time.perf_counter()
                o = api.post("/orders", customer_id=k, warehouse_id=w.wh, items=[dict(product_id=pid, qty=1, unit_price=1000)])["id"]
                api.post(f"/orders/{o}/confirm")
                took.setdefault("create and confirm an order", []).append(time.perf_counter() - t)
    for path in [p for _, ps in office for p in ps]:  # one person alone
        ask(next(a for a, ps in jobs if ps and path in ps), path)
    alone = {p: v[0] for p, v in took.items()}
    took.clear()
    t = time.perf_counter()
    with ThreadPoolExecutor(OFFICE + FIELD) as pool:
        list(pool.map(work, jobs))
    total = time.perf_counter() - t
    for p, v in sorted(took.items()):
        print(f"{p:42} alone {alone.get(p, 0) * 1000:6.0f} ms   with 26 people: middle {statistics.median(v) * 1000:6.0f} ms, slowest {max(v) * 1000:6.0f} ms")
    calls = sum(map(len, took.values()))
    print(f"{calls} requests in {total:.1f} s, {calls / total:.0f} a second")
    b = w.bal(pid)
    assert b["reserved"] == FIELD * 3  # nothing was counted twice or lost
    assert max(alone.values()) < 5
    assert statistics.median([x for v in took.values() for x in v]) < 10
