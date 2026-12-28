"""Loads a supplier, its products and its portal login from one Excel file. Running it again updates, never doubles.

Sheet "Supplier": two columns, name and value (Name, Address, State code, Contact, Phone, GSTIN, Login e-mail).
Sheet "Company" (optional): the same two columns; Name renames your own company, as printed on quotations.
Sheet "Products": a heading row with SKU, Name, Description, Category, Brand, HSN, GST %, MRP with GST, Supplier rate.
Photos: a folder beside the file, called after it (prices.xlsx, prices-photos), with one picture per SKU."""
import pathlib
import secrets
import sys
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from types import SimpleNamespace

from openpyxl import load_workbook
from sqlalchemy import func, select

from . import models as m, photos
from .core import next_no
from .setup import add_user

NEEDED = ("SKU", "Name", "HSN", "GST %", "MRP with GST", "Supplier rate")


def cents(v):
    return Decimal(v).quantize(Decimal("0.01"), ROUND_HALF_UP)


def read(path):
    book = load_workbook(path, data_only=True, read_only=True)
    if not {"Supplier", "Products"} <= set(book.sheetnames):
        sys.exit("The file needs the sheets Supplier and Products.")
    def pairs(sheet):
        return {str(r[0]).strip(): str(r[1]).strip() for r in book[sheet].iter_rows(values_only=True) if r and r[0] and len(r) > 1 and r[1] is not None}
    about, own = pairs("Supplier"), pairs("Company") if "Company" in book.sheetnames else {}
    if not about.get("Name"):
        sys.exit("The Supplier sheet has no name.")
    head, *body = book["Products"].iter_rows(values_only=True)
    if gone := [n for n in NEEDED if n not in head]:
        sys.exit(f"The Products sheet has no column called {', '.join(gone)}.")
    rows, seen = [], set()
    for n, cells in enumerate(body, 2):
        r = {k: v for k, v in zip(head, cells) if k}
        if not any(v is not None for v in r.values()):
            continue
        r["SKU"] = str(r["SKU"] or "").strip().upper()
        try:
            for k in ("GST %", "MRP with GST", "Supplier rate"):
                r[k] = Decimal(str(r[k]))
                assert r[k] >= 0
        except (InvalidOperation, AssertionError):
            sys.exit(f"Row {n}: {k} is not a number. Nothing was saved.")
        if not r["SKU"] or not r["Name"] or r["SKU"] in seen:
            sys.exit(f"Row {n}: the SKU or name is missing, or the SKU is repeated. Nothing was saved.")
        seen.add(r["SKU"])
        rows.append(r)
    return about, rows, own.get("Name")


def load(db, path):
    about, rows, own = read(path)
    company = db.scalar(select(m.Company).where(m.Company.active, m.Company.is_demo.is_(False)).order_by(m.Company.id).limit(1)) or sys.exit("Run setup first.")
    if own:
        company.name = own
        print(f"Your company: {own}")
    S, X = m.Supplier, m.SupplierProduct
    mail = about.get("Login e-mail", "").lower()
    s = db.scalar(select(S).where(S.company_id == company.id, func.lower(S.name) == about["Name"].lower()))
    if not s:
        s = S(company_id=company.id, code=next_no(SimpleNamespace(db=db, cid=company.id), "SUP"), name=about["Name"], email=mail or None, approved=True, state_code=about.get("State code", "36"),
              address=about.get("Address"), contact=about.get("Contact"), phone=about.get("Phone"), gstin=about.get("GSTIN"))
        db.add(s)
        db.flush()
    folder, pictures = pathlib.Path(path).with_name(pathlib.Path(path).stem + "-photos"), 0
    unit = db.scalar(select(m.ProductUnit.id).where(m.ProductUnit.code == "NOS"))
    kinds, new = {c.name: c for c in db.scalars(select(m.ProductCategory).where(m.ProductCategory.parent_id.is_(None)))}, 0
    for r in rows:
        kind = str(r.get("Category") or "").strip()
        if kind and kind not in kinds:
            kinds[kind] = m.ProductCategory(name=kind)
            db.add(kinds[kind])
            db.flush()
        p = db.scalar(select(m.Product).where(m.Product.sku == r["SKU"]))
        if not p:
            p, new = m.Product(sku=r["SKU"], unit_id=unit), new + 1
            db.add(p)
        p.name, p.description, p.brand, p.hsn, p.tax_rate = str(r["Name"]).strip(), r.get("Description"), r.get("Brand"), str(r["HSN"] or "") or None, r["GST %"]
        p.category_id = kinds[kind].id if kind else None
        p.list_price = cents(r["MRP with GST"] / (1 + r["GST %"] / 100))  # the ERP adds GST on top of its prices
        p.standard_cost = r["Supplier rate"]
        db.flush()
        pic = next((f for e in (".jpg", ".jpeg", ".png", ".webp") if (f := folder / (r["SKU"].replace("/", "-") + e)).is_file()), None)
        if pic:
            if not photos.put(db, p, pic.read_bytes()):
                sys.exit(f"{pic.name} is not a picture. Nothing was saved.")
            pictures += 1
        x = db.scalar(select(X).where(X.supplier_id == s.id, X.product_id == p.id)) or X(company_id=company.id, supplier_id=s.id, product_id=p.id)
        x.rate, x.supplier_sku = r["Supplier rate"], r["SKU"]
        db.add(x)
    print(f"Supplier: {s.name} ({s.code})\nProducts: {new} added, {len(rows) - new} updated\nPhotos: {pictures}")
    if mail:
        login(db, company, s, mail)


def login(db, company, s, mail):
    E = m.EmployeeProfile
    role = db.scalar(select(m.Role).where(m.Role.key == "supplier"))
    u = db.scalar(select(m.User).where(m.User.email == mail))
    p = db.scalar(select(E).where(E.user_id == u.id, E.company_id == company.id)) if u else None
    if p and p.supplier_id != s.id:
        if p.active or u.last_login_at:
            sys.exit(f"{mail} already has another login here, so it cannot be this supplier's. Nothing was saved.")
        p.role_id, p.supplier_id, p.active = role.id, s.id, True  # signed up earlier and was waiting for a role
    elif not p:
        add_user(db, company, s.contact or s.name, mail, "supplier", secrets.token_urlsafe(24), supplier_id=s.id)
    print(f"Supplier login: {mail}")
