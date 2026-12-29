"""Loading a supplier's price list from Excel."""
import pytest
from openpyxl import Workbook

from app.catalogue import load
from app.db import SessionLocal

HEAD = ["SKU", "Name", "Category", "HSN", "GST %", "MRP with GST", "Supplier rate"]


def book(path, rows, name="Loaded Supply", mail="loaded@supplier.test"):
    b = Workbook()
    b.active.title = "Supplier"
    for r in (("Name", name), ("Login e-mail", mail)):
        b.active.append(r)
    s = b.create_sheet("Products")
    for r in [HEAD, *rows]:
        s.append(r)
    b.save(path)
    return path


def run(path):
    with SessionLocal() as db:
        load(db, path)
        db.commit()


def test_supplier_file(w, tmp_path):
    f = tmp_path / "a.xlsx"
    row = ["CAT-1", "Loaded tap", "Loaded taps", "84818020", 18, 1180, 700]
    run(book(f, [row]))
    run(book(f, [row[:-1] + [750], ["CAT-2", "Loaded basin", None, "69109000", 18, 2725, 2016.94]]))
    got = {p["sku"]: p for p in w.owner.get("/products", search="Loaded")["items"]}
    assert float(got["CAT-1"]["list_price"]) == 1000 and float(got["CAT-2"]["list_price"]) == 2309.32
    found = w.owner.get("/suppliers", search="Loaded Supply")["items"]
    assert len(found) == 1 and found[0]["state"] == "approved"
    d = w.owner.get(f"/suppliers/{found[0]['id']}")
    assert {r["sku"]: float(r["rate"]) for r in d["rates"]} == {"CAT-1": 750, "CAT-2": 2016.94}
    assert [u["email"] for u in d["users"]] == ["loaded@supplier.test"]
    assert not [p for p in w.p1.get("/portal/products")["items"] if p["sku"].startswith("CAT-")]  # other suppliers see nothing of it


def test_bad_files_save_nothing(w, tmp_path):
    good = ["BAD-1", "Bad tap", None, "84818020", 18, 118, 70]
    for rows, mail in (([good, good], "x@supplier.test"), ([good[:-1] + ["abc"]], "x@supplier.test"), ([good], "storekeeper@alpha.test")):
        with pytest.raises(SystemExit):
            run(book(tmp_path / "b.xlsx", rows, "Bad Supply", mail))
    assert not w.owner.get("/products", search="BAD-1")["items"] and not w.owner.get("/suppliers", search="Bad Supply")["items"]


def test_product_photos(w):
    import io
    from PIL import Image
    pid = w.product("PHOTO-1")

    def send(who, data, code=200):
        return who.call("POST", f"/products/{pid}/photo", code, files={"file": ("a.png", data, "image/png")})
    buf = io.BytesIO()
    Image.new("RGBA", (1600, 800), (0, 0, 0, 0)).save(buf, "PNG")
    w.storekeeper.call("GET", f"/products/{pid}/photo", 404)
    send(w.sales_executive, buf.getvalue(), 403)
    send(w.owner, b"<script>not a picture</script>", 400)
    send(w.owner, buf.getvalue())
    row = next(p for p in w.owner.get("/products", search="PHOTO-1")["items"])
    r = w.storekeeper.call("GET", f"/products/{row['photo']}")
    assert r.headers["content-type"] == "image/jpeg" and Image.open(io.BytesIO(r.content)).size == (900, 450)
    w.p1.call("GET", f"/products/{pid}/photo", 404)  # a supplier sees only what it supplies
    w.owner.post(f"/suppliers/{w.s1}/rates", product_id=pid, rate=10)
    w.p1.call("GET", f"/products/{pid}/photo")
    q = w.sales_executive.post("/quotations", customer_id=w.customer(), items=[dict(product_id=pid, qty=3, unit_price=1000, discount_pct=5)])["id"]
    assert w.sales_executive.call("GET", f"/pdf/quotation/{q}").content.startswith(b"%PDF")
    w.owner.call("PUT", "/admin/settings", json={"values": {}, "company": {"quotation_terms": "Goods once sold are not taken back."}})
    assert w.owner.get("/admin/settings")["company"]["quotation_terms"].startswith("Goods")


def test_products_by_excel_and_downloads(w):
    import io
    import re
    from openpyxl import load_workbook
    from openpyxl.drawing.image import Image as Pic
    from PIL import Image
    empty = w.owner.call("GET", "/products/template").content
    b = load_workbook(io.BytesIO(empty))
    s, buf = b["Products"], io.BytesIO()
    assert s.max_row == 1  # no made-up rows
    s.append(["xl-1", "Excel Tap", "Excel Taps", "Maker", 84818020, None, 18, "1,250.50", 900])
    s.append(["XL-2", "Excel Pipe", None, None, None, "NOPE"])
    s.append(["XL-1", "Excel Tap again"])
    s.append(["XL-3", "Excel Rate", None, None, None, None, 0.18])
    s.append(["XL-4", "Excel Plain", "excel taps"])
    s.append(["XL-5", "Excel HSN", "Lost Category", None, "12"])
    Image.new("RGB", (300, 200), "red").save(buf, "PNG")
    s.add_image(Pic(buf), "K2")
    out = io.BytesIO()
    b.save(out)

    def send(who, code=200):
        return who.call("POST", "/products/import", code, files={"file": ("p.xlsx", out.getvalue())})
    send(w.sales_executive, 403)
    r = send(w.owner)
    assert r["created"] == 2 and [e["row"] for e in r["errors"]] == [3, 4, 5, 7], r
    assert "HSN" in r["errors"][3]["reason"]
    row = w.owner.get("/products", search="XL-1")["items"][0]
    assert row["photo"] and row["list_price"] == 1250.5 and row["category"] == "Excel Taps"
    assert w.owner.get("/products", search="XL-4")["items"][0]["category"] == "Excel Taps"
    assert send(w.owner)["created"] == 0

    pdf = w.owner.call("GET", "/products?export=pdf&search=XL-").content
    assert pdf.startswith(b"%PDF") and len(re.findall(rb"/Subtype /Image", pdf)) >= 2  # the photo and the logo
    ws = load_workbook(io.BytesIO(w.owner.call("GET", "/products?export=xlsx&search=XL-").content)).active
    assert ws["A1"].value == "Photo" and ws["B1"].value == "SKU" and len(ws._images) == 1
    assert w.owner.call("GET", "/products?export=pdf&search=nothing-like-this").content.startswith(b"%PDF")
    w.owner.post(f"/suppliers/{w.s1}/rates", product_id=row["id"], rate=10)
    assert w.p1.call("GET", "/portal/products?export=pdf").content.startswith(b"%PDF")


def test_customer_place(w):
    k = w.customer()
    w.owner.put(f"/customers/{k}/place", {"lat": 95, "lng": 78}, 422)
    w.storekeeper.put(f"/customers/{k}/place", {"lat": 17.4, "lng": 78.4}, 403)
    w.owner.put(f"/customers/{k}/place", {"lat": 17.4, "lng": 78.4})
    c = w.owner.get(f"/customers/{k}")
    assert (c["lat"], c["lng"]) == (17.4, 78.4)
