"""Inventory and warehouse: products, bins, receipts, pick-pack-dispatch, transfers, adjustments, counts, reorder."""
from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace
from typing import Literal

from fastapi import APIRouter, Body, Depends, File, Form, HTTPException, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import and_, case, func, or_, select, true
from sqlalchemy.orm import aliased

from . import models as m, photos, product_file, stock
from .core import (C, D, J, ZERO, Ctx, ListQ, ask, decision, emit, expect, fail, listing, need, next_no, notify, now, r2, r3, set_status, submit)
from .ledger import ADJ, AR, CLEAR, COGS, INV, OUT_TAX, RET, journal, make_invoice

api = APIRouter(tags=["Inventory & Warehouse"])
User2, W2 = aliased(m.User), aliased(m.Warehouse)
P, W, B = m.Product, m.Warehouse, m.StockBalance
FREE = B.on_hand - B.reserved - B.blocked


def cost_col(ctx, *cols):
    return list(cols) if ctx.can("stock.cost") else []


# ---------------------------------------------------------------- products
class ProductIn(BaseModel):
    sku: str = Field(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9._/-]+$")
    name: str = Field(min_length=2, max_length=200)
    description: str | None = None
    category_id: int | None = None
    brand: str | None = None
    model: str | None = None
    unit_id: int
    purchase_unit_id: int | None = None
    purchase_factor: Decimal = Field(Decimal(1), gt=0)
    barcode: str | None = None
    hsn: str | None = Field(None, pattern=r"^$|^\d{4,8}$")
    tax_rate: Decimal = Field(Decimal(18), ge=0, le=100)
    list_price: Decimal = Field(Decimal(0), ge=0)
    max_discount: Decimal = Field(Decimal(10), ge=0, le=100)
    standard_cost: Decimal = Field(Decimal(0), ge=0)
    track_batch: bool = False
    track_serial: bool = False
    track_expiry: bool = False
    active: bool = True
    attributes: dict[str, str] = {}
    parent_id: int | None = None
    variant: str | None = Field(None, max_length=80)
    warehouse_id: int | None = None


def brand_name(ctx, name):
    """The spelling in the brand list. A new brand joins the list."""
    from .engine import R, find, make
    if not name:
        return None
    if x := next(iter(find(ctx, "brand", func.lower(R.title) == name.lower(), limit=1)), None):
        return x.title
    make(ctx, "brand", title=name)
    return name


def sums(ctx, column):
    return select(func.coalesce(func.sum(column), 0)).where(B.product_id == P.id, B.company_id == ctx.cid, *ctx.in_wh(B.warehouse_id)).correlate(P).scalar_subquery()


@api.get("/products")
def products(q: ListQ = Depends(), ctx: Ctx = need("product.view")):
    G, U = m.ProductCategory, m.ProductUnit
    return listing(ctx, q, "Products", [
        C("id", "", P.id, show=False), C("photo", "Photo", photos.link(), "photo"), C("sku", "SKU", P.sku), C("name", "Product", P.name), C("category", "Category", G.name), C("brand", "Brand", P.brand), C("unit", "Unit", U.code),
        C("list_price", "List price", P.list_price, "money"), *cost_col(ctx, C("standard_cost", "Standard cost", P.standard_cost, "money")), C("on_hand", "On hand", sums(ctx, B.on_hand), "qty"),
        C("free", "Free", sums(ctx, FREE), "qty"), C("tax_rate", "GST", P.tax_rate, "pct", show=False), C("hsn", "HSN", P.hsn, show=False), C("description", "", P.description, show=False), C("active", "Active", P.active, "bool")],
        J(P, (G, G.id == P.category_id), (U, U.id == P.unit_id)), [], [P.sku, P.name, P.brand, P.barcode], {"active": P.active, "category_id": P.category_id, "brand": P.brand}, sort="name", file=product_file.exporter(ctx))


def save_product(ctx, p, d):
    data = {k: (v.strip() or None) if isinstance(v, str) else v for k, v in d.model_dump().items()}
    data["sku"] = data["sku"].upper()
    clash = ctx.db.scalar(select(P).where(P.id != (p.id or 0), or_(P.sku == data["sku"], and_(P.barcode == data["barcode"], P.barcode.is_not(None)))))
    if clash:
        fail(f"{clash.name} already uses this SKU or barcode.", 409)
    if p.id and (p.track_batch, p.track_serial, p.unit_id) != (d.track_batch, d.track_serial, d.unit_id) and ctx.db.scalar(select(m.StockLedger.id).where(m.StockLedger.product_id == p.id).limit(1)):
        fail("Unit, batch and serial settings cannot change once the product has stock movements.", 409)
    data["brand"] = brand_name(ctx, data["brand"])
    if data["parent_id"]:
        top = ctx.get(P, data["parent_id"], missing="The main product was not found.")
        if top.id == p.id or top.parent_id or (p.id and ctx.db.scalar(select(P.id).where(P.parent_id == p.id).limit(1))):
            fail("Choose a main product. A variant cannot have variants of its own.")
        if not data["variant"]:
            fail("Say what makes this variant different, such as its size or colour.", fields={"variant": "This is needed."})
    if data["warehouse_id"]:
        ctx.get(W, data["warehouse_id"])
    for k, v in data.items():
        setattr(p, k, v)
    ctx.db.add(p)
    ctx.db.flush()
    emit(ctx.db, ctx.cid, "product", p.id)
    return {"id": p.id}


@api.get("/products/template")
def product_template(ctx: Ctx = need("product.edit")):
    return product_file.template(ctx)


@api.post("/products/import")
def import_products(file: UploadFile = File(), ctx: Ctx = need("product.edit")):
    """New products from Excel or CSV, photos included. Good rows are saved; the others come back with the reason."""
    raw = file.file.read(20 * 1024 * 1024 + 1)
    if len(raw) > 20 * 1024 * 1024:
        fail("The file is larger than 20 MB.")
    return product_file.load(ctx, file.filename or "", raw, lambda r: ctx.db.get(P, save_product(ctx, P(), ProductIn(**r))["id"]))


@api.post("/products")
def create_product(d: ProductIn, ctx: Ctx = need("product.edit")):
    return save_product(ctx, P(), d)


@api.put("/products/{id}")
def edit_product(id: int, d: ProductIn, ctx: Ctx = need("product.edit")):
    return save_product(ctx, ctx.get(P, id, lock=True), d)


@api.get("/products/scan/{code}")
def scan(code: str, ctx: Ctx = need("product.view")):
    p = ctx.db.scalar(select(P).where(or_(P.barcode == code, P.sku == code.upper())))
    if not p:
        s = ctx.db.scalar(select(m.StockSerial).where(m.StockSerial.company_id == ctx.cid, m.StockSerial.serial_no == code))
        p = ctx.db.get(P, s.product_id) if s else fail(f"Nothing matches the code {code}.", 404)
    return {"id": p.id, "sku": p.sku, "name": p.name}


@api.get("/products/{id}/photo")
def photo(id: int, ctx: Ctx = need("product.view", "portal.use", "dealer.use")):
    X = m.SupplierProduct
    if ctx.supplier_id and not ctx.db.scalar(select(X.id).where(X.company_id == ctx.cid, X.supplier_id == ctx.supplier_id, X.product_id == id)):
        fail("Not found", 404)
    data = ctx.db.scalar(select(m.ProductPhoto.data).where(m.ProductPhoto.product_id == id)) or fail("Not found", 404)
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=31536000, immutable", "X-Content-Type-Options": "nosniff"})


@api.post("/products/{id}/photo")
def save_photo(id: int, file: UploadFile = File(), ctx: Ctx = need("product.edit")):
    p = ctx.get(P, id, lock=True)
    data = file.file.read(10 * 1024 * 1024 + 1)
    if len(data) > 10 * 1024 * 1024:
        fail("The photo is larger than 10 MB.")
    if not photos.put(ctx.db, p, data):
        fail("This is not a photo the app can read. Use JPG, PNG or WebP.")
    emit(ctx.db, ctx.cid, "product", id)
    return {"message": "Photo saved."}


@api.get("/products/{id}")
def product_detail(id: int, ctx: Ctx = need("product.view")):
    db = ctx.db
    p = ctx.get(P, id)
    see = ctx.can("stock.cost")
    bal = db.execute(select(W.id, W.name.label("warehouse"), B.on_hand, B.reserved, B.blocked, B.damaged, B.in_transit, FREE.label("free"), B.value).join(W, W.id == B.warehouse_id)
                     .where(B.company_id == ctx.cid, B.product_id == id, *ctx.in_wh(B.warehouse_id)).order_by(W.name)).all()
    X, Y, Z = m.StockLot, m.StockBatch, m.WarehouseLocation
    lots = db.execute(select(W.name.label("warehouse"), Z.code.label("bin"), Y.batch_no, Y.expires_on, X.qty).join(W, W.id == X.warehouse_id).outerjoin(Z, Z.id == X.location_id)
                      .outerjoin(Y, Y.id == X.batch_id).where(X.company_id == ctx.cid, X.product_id == id, X.qty > 0, *ctx.in_wh(X.warehouse_id)).order_by(Y.expires_on.nulls_last(), W.name)).all()
    L = m.StockLedger
    moves = db.execute(select(L.at, W.name.label("warehouse"), L.kind, L.bucket, L.qty, L.balance_after, L.ref_type, L.ref_id, L.ref_no).join(W, W.id == L.warehouse_id)
                       .where(L.company_id == ctx.cid, L.product_id == id, *ctx.in_wh(L.warehouse_id)).order_by(L.id.desc()).limit(40)).all()
    trend = db.execute(select(func.date(L.at).label("d"), func.sum(L.qty)).where(L.company_id == ctx.cid, L.product_id == id, L.bucket == "good", *ctx.in_wh(L.warehouse_id)).group_by("d").order_by("d")).all()
    run, series = ZERO, []
    for d, q in trend:
        run += q
        series.append({"label": d.isoformat(), "value": run})
    S = m.StockSerial
    serials = db.execute(select(S.serial_no, S.status, W.name.label("warehouse")).outerjoin(W, W.id == S.warehouse_id).where(S.company_id == ctx.cid, S.product_id == id).order_by(S.id.desc()).limit(100)).all()
    data = {c.key: getattr(p, c.key) for c in P.__table__.columns if see or c.key != "standard_cost"}
    top = db.get(P, p.parent_id) if p.parent_id else None
    data |= {"parent": top and top.name, "warehouse": p.warehouse_id and db.scalar(select(W.name).where(W.id == p.warehouse_id)),
             "variants": [dict(id=v.id, sku=v.sku, name=v.name, variant=v.variant, list_price=v.list_price, free=stock.available(db, ctx.cid, [v.id])[v.id]) for v in db.scalars(select(P).where(P.parent_id == (p.parent_id or p.id), P.id != p.id).order_by(P.variant))]}
    return {**data, "photo": photos.link_of(p), "unit": db.scalar(select(m.ProductUnit.code).where(m.ProductUnit.id == p.unit_id)), "category": db.scalar(select(m.ProductCategory.name).where(m.ProductCategory.id == p.category_id)),
            "balances": [{k: v for k, v in b._mapping.items() if see or k != "value"} for b in bal], "lots": [dict(x._mapping) for x in lots], "moves": [dict(x._mapping) for x in moves],
            "series": series, "serials": [dict(x._mapping) for x in serials], "incoming": stock.incoming(db, ctx.cid, [id], include_draft=False)[id], "can": {"edit": ctx.can("product.edit")}}


# ---------------------------------------------------------------- warehouses
class WarehouseIn(BaseModel):
    code: str = Field(min_length=1, max_length=12)
    name: str = Field(min_length=2, max_length=100)
    address: str | None = None
    contact: str | None = None
    manager_id: int | None = None
    branch_id: int | None = None
    capacity: Decimal | None = Field(None, ge=0)
    active: bool = True


class LocationIn(BaseModel):
    parent_id: int | None = None
    kind: Literal["zone", "rack", "shelf", "bin"]
    code: str = Field(min_length=1, max_length=40)
    capacity: Decimal | None = Field(None, ge=0)


@api.get("/warehouses")
def warehouses(q: ListQ = Depends(), ctx: Ctx = need("stock.view", "warehouse.manage")):
    def total(c):
        return select(func.coalesce(func.sum(c), 0)).where(B.warehouse_id == W.id).correlate(W).scalar_subquery()
    return listing(ctx, q, "Warehouses", [
        C("id", "", W.id, show=False), C("code", "Code", W.code), C("name", "Warehouse", W.name), C("address", "Address", W.address), C("contact", "", W.contact, show=False), C("manager_id", "", W.manager_id, show=False),
        C("manager", "Manager", User2.name, "person"), C("skus", "Products", total(case((B.on_hand > 0, 1), else_=0)), "qty"), C("on_hand", "Units", total(B.on_hand), "qty", total=True), C("capacity", "Capacity", W.capacity, "qty"),
        *cost_col(ctx, C("value", "Value", total(B.value), "money", total=True)), C("active", "Active", W.active, "bool")],
        J(W, (User2, User2.id == W.manager_id)), [W.company_id == ctx.cid, *ctx.in_wh(W.id)], [W.code, W.name], {"active": W.active}, sort="name")


@api.post("/warehouses")
def create_warehouse(d: WarehouseIn, ctx: Ctx = need("warehouse.manage")):
    if ctx.db.scalar(select(W.id).where(W.company_id == ctx.cid, W.code == d.code.upper())):
        fail("This warehouse code is already used.", 409)
    w = W(company_id=ctx.cid, **{**d.model_dump(), "code": d.code.upper()})
    ctx.db.add(w)
    ctx.db.flush()
    return {"id": w.id}


@api.put("/warehouses/{id}")
def edit_warehouse(id: int, d: WarehouseIn, ctx: Ctx = need("warehouse.manage")):
    w = ctx.get(W, id, lock=True)
    if not d.active and ctx.db.scalar(select(func.sum(B.on_hand + B.in_transit)).where(B.warehouse_id == id)):
        fail("Move the stock out before closing this warehouse.", 409)
    for k, v in d.model_dump().items():
        setattr(w, k, v.upper() if k == "code" else v)
    return {"id": id}


@api.get("/warehouses/{id}/locations")
def locations(id: int, ctx: Ctx = need("stock.view", "grn.edit", "warehouse.manage")):
    ctx.get(W, id)
    ctx.check_wh(id)
    Z, X = m.WarehouseLocation, m.StockLot
    held = select(func.coalesce(func.sum(X.qty), 0)).where(X.location_id == Z.id).correlate(Z).scalar_subquery()
    kinds = select(func.count(func.distinct(X.product_id))).where(X.location_id == Z.id, X.qty > 0).correlate(Z).scalar_subquery()
    loose = ctx.db.scalar(select(func.coalesce(func.sum(X.qty), 0)).where(X.warehouse_id == id, X.location_id.is_(None)))
    return {"items": [dict(r._mapping) for r in ctx.db.execute(select(Z.id, Z.parent_id, Z.kind, Z.code, Z.capacity, held.label("qty"), kinds.label("skus")).where(Z.warehouse_id == id, Z.active).order_by(Z.code))], "unplaced": loose}


@api.post("/warehouses/{id}/locations")
def add_location(id: int, d: LocationIn, ctx: Ctx = need("warehouse.manage")):
    ctx.get(W, id)
    order, Z = ["zone", "rack", "shelf", "bin"], m.WarehouseLocation
    if d.parent_id:
        parent = ctx.get(Z, d.parent_id)
        if parent.warehouse_id != id or order.index(parent.kind) >= order.index(d.kind):
            fail(f"A {d.kind} cannot sit inside that {parent.kind}.")
    if ctx.db.scalar(select(Z.id).where(Z.warehouse_id == id, Z.code == d.code)):
        fail("This location code is already used here.", 409)
    ctx.db.add(Z(company_id=ctx.cid, warehouse_id=id, **d.model_dump()))
    return {"ok": True}


@api.post("/stock/putaway")
def putaway(warehouse_id: int = Body(), product_id: int = Body(), from_location_id: int | None = Body(None), to_location_id: int = Body(), qty: Decimal = Body(gt=0), ctx: Ctx = need("grn.edit", "transfer.edit")):
    """Move stock between bins of one warehouse. Total stock and value do not change."""
    ctx.check_wh(warehouse_id)
    ctx.get(W, warehouse_id)
    to = ctx.get(m.WarehouseLocation, to_location_id)
    if to.warehouse_id != warehouse_id or from_location_id == to_location_id:
        fail("Choose a different bin in the same warehouse.")
    b = stock.balance(ctx, warehouse_id, product_id)
    X, L = m.StockLot, m.StockLedger
    left = r3(qty)
    came = None if from_location_id else ctx.db.scalar(select(m.GoodsReceipt.no).join(m.GoodsReceiptItem, m.GoodsReceiptItem.grn_id == m.GoodsReceipt.id).where(m.GoodsReceipt.company_id == ctx.cid, m.GoodsReceipt.warehouse_id == warehouse_id, m.GoodsReceipt.status == "posted", m.GoodsReceiptItem.product_id == product_id).order_by(m.GoodsReceipt.id.desc()).limit(1))
    n = ctx.db.scalar(select(func.count()).select_from(L).where(L.ref_type == "putaway", L.warehouse_id == warehouse_id, L.product_id == product_id))
    src = X.location_id == from_location_id if from_location_id else X.location_id.is_(None)
    for lot in ctx.db.scalars(select(X).where(X.warehouse_id == warehouse_id, X.product_id == product_id, X.qty > 0, src).order_by(X.id).with_for_update().execution_options(populate_existing=True)).all():
        t = min(left, lot.qty)
        lot.qty -= t
        left -= t
        ctx.db.flush()
        stock._lots_in(ctx, warehouse_id, product_id, t, to_location_id, lot.batch_id)
        for loc, sign in ((from_location_id, -1), (to_location_id, 1)):
            ctx.db.add(L(company_id=ctx.cid, warehouse_id=warehouse_id, location_id=loc, product_id=product_id, batch_id=lot.batch_id, bucket="good", kind="putaway", qty=sign * t, unit_cost=0, value=0, balance_after=b.on_hand,
                         ref_type="putaway", ref_id=to_location_id, ref_no=to.code, reason=f"Put away after {came}" if came else None, user_id=ctx.uid, key=f"putaway:{warehouse_id}:{product_id}:{n}:{sign}"))
        n += 2
        if left <= 0:
            break
    if left > 0:
        fail("There is not that much stock in the starting place.", 409)
    emit(ctx.db, ctx.cid, "stock", product_id)
    return {"message": f"Moved to {to.code}."}


# ---------------------------------------------------------------- stock views
@api.get("/stock")
def stock_list(q: ListQ = Depends(), ctx: Ctx = need("stock.view")):
    G, X, U, PO, PI, Lot = m.ProductCategory, m.ReorderRule, m.ProductUnit, m.PurchaseOrder, m.PurchaseOrderItem, m.StockLot
    way = select(PO.warehouse_id, PI.product_id, func.sum(func.greatest(PI.qty - PI.received, 0)).label("n")).join(PO, PO.id == PI.po_id).where(PO.company_id == ctx.cid, PO.status.in_(("sent", "clarification", "confirmed", "partially_received"))).group_by(PO.warehouse_id, PI.product_id).subquery()
    has = lambda *c: select(Lot.id).where(Lot.product_id == B.product_id, Lot.warehouse_id == B.warehouse_id, Lot.qty > 0, *c).correlate(B).exists()
    level = func.coalesce(X.reorder_level, 0)
    state = case((FREE <= 0, "out"), (FREE <= level, "low"), else_="ok")
    return listing(ctx, q, "Stock", [
        C("id", "", B.id, show=False), C("product_id", "", P.id, show=False), C("warehouse_id", "", W.id, show=False), C("sku", "SKU", P.sku), C("name", "Product", P.name), C("category", "Segment", G.name), C("brand", "Brand", P.brand), C("warehouse", "Warehouse", W.name), C("unit", "Unit", U.code),
        C("on_hand", "On hand", B.on_hand, "qty", total=True), C("reserved", "Reserved", B.reserved, "qty", total=True), C("blocked", "Blocked", B.blocked, "qty", total=True), C("free", "Available", FREE, "qty", total=True), C("incoming", "Incoming", func.coalesce(way.c.n, 0), "qty", total=True), C("in_transit", "In transit", B.in_transit, "qty", total=True),
        C("damaged", "Damaged", B.damaged, "qty", total=True), C("reorder_level", "Reorder at", X.reorder_level, "qty"), *cost_col(ctx, C("value", "Value", B.value, "money", total=True)), C("state", "Level", state, "status")],
        J(B, (P, P.id == B.product_id), (W, W.id == B.warehouse_id), (G, G.id == P.category_id), (U, U.id == P.unit_id), (way, and_(way.c.warehouse_id == B.warehouse_id, way.c.product_id == B.product_id)), (X, and_(X.product_id == P.id, X.warehouse_id == W.id, X.active))), [B.company_id == ctx.cid, *ctx.in_wh(B.warehouse_id)], [P.sku, P.name, P.brand],
        {"warehouse_id": B.warehouse_id, "category_id": P.category_id, "product_id": P.id, "state": lambda v: state.in_(v.split(",")), "brand": P.brand, "unit_id": P.unit_id, "location_id": lambda v: has(Lot.location_id == int(v)), "held": lambda v: B.on_hand > 0, "coming": lambda v: way.c.n > 0, "negative": lambda v: or_(B.on_hand < 0, FREE < 0),
         "batch": lambda v: has(Lot.batch_id.in_(select(m.StockBatch.id).where(m.StockBatch.company_id == ctx.cid, m.StockBatch.batch_no.ilike(f"%{v}%")))), "serial": lambda v: select(m.StockSerial.id).where(m.StockSerial.product_id == B.product_id, m.StockSerial.warehouse_id == B.warehouse_id, m.StockSerial.status == "in_stock", m.StockSerial.serial_no.ilike(f"%{v}%")).correlate(B).exists(), "damaged": lambda v: B.damaged > 0, "reserved": lambda v: B.reserved > 0, "transit": lambda v: B.in_transit > 0}, sort="name")


@api.get("/stock/ledger")
def ledger(q: ListQ = Depends(), ctx: Ctx = need("stock.view")):
    L, Y, Z = m.StockLedger, m.StockBatch, m.WarehouseLocation
    return listing(ctx, q, "Stock ledger", [
        C("id", "", L.id, show=False), C("at", "Time", L.at, "datetime"), C("sku", "SKU", P.sku), C("name", "Product", P.name), C("warehouse", "Warehouse", W.name), C("bin", "Bin", Z.code), C("batch", "Batch", Y.batch_no), C("kind", "Movement", L.kind, "status"),
        C("bucket", "Stock type", L.bucket, "status"), C("qty", "Quantity", L.qty, "qty"), C("balance_after", "Balance", L.balance_after, "qty"), *cost_col(ctx, C("value", "Value", L.value, "money")), C("ref_no", "Reference", L.ref_no), C("ref_type", "", L.ref_type, show=False),
        C("ref_id", "", L.ref_id, show=False), C("by", "By", User2.name, "person"), C("reason", "Reason", L.reason)],
        J(L, (P, P.id == L.product_id), (W, W.id == L.warehouse_id), (Y, Y.id == L.batch_id), (Z, Z.id == L.location_id), (User2, User2.id == L.user_id)), [L.company_id == ctx.cid, *ctx.in_wh(L.warehouse_id)], [P.sku, P.name, L.ref_no],
        {"warehouse_id": L.warehouse_id, "product_id": L.product_id, "kind": L.kind, "bucket": L.bucket}, L.at)


@api.get("/stock/batches")
def batches(q: ListQ = Depends(), ctx: Ctx = need("stock.view")):
    X, Y, Z = m.StockLot, m.StockBatch, m.WarehouseLocation
    left = Y.expires_on - date.today()
    soon = int(ctx.setting("expiry_alert_days"))
    state = case((Y.expires_on.is_(None), "no_expiry"), (left < 0, "expired"), (left <= soon, "expiring"), else_="ok")
    return listing(ctx, q, "Batches", [C("id", "", X.id, show=False), C("batch_no", "Batch", Y.batch_no), C("sku", "SKU", P.sku), C("name", "Product", P.name), C("warehouse", "Warehouse", W.name), C("bin", "Bin", Z.code), C("made_on", "Made", Y.made_on, "date"),
                   C("expires_on", "Expires", Y.expires_on, "date"), C("days", "Days left", left, "qty"), C("qty", "Quantity", X.qty, "qty", total=True), C("state", "State", state, "status")],
                   J(X, (Y, Y.id == X.batch_id), (P, P.id == X.product_id), (W, W.id == X.warehouse_id), (Z, Z.id == X.location_id)), [X.company_id == ctx.cid, X.qty > 0, X.batch_id.is_not(None), *ctx.in_wh(X.warehouse_id)], [Y.batch_no, P.sku, P.name],
                   {"warehouse_id": X.warehouse_id, "state": lambda v: state.in_(v.split(","))}, sort="expires_on")


@api.get("/stock/serials")
def serials(q: ListQ = Depends(), ctx: Ctx = need("stock.view")):
    S, G, X = m.StockSerial, m.GoodsReceipt, m.DispatchRecord
    return listing(ctx, q, "Serial numbers", [C("id", "", S.id, show=False), C("serial_no", "Serial number", S.serial_no), C("sku", "SKU", P.sku), C("name", "Product", P.name), C("warehouse", "Warehouse", W.name), C("grn", "Received on", G.no), C("dispatch", "Sent on", X.no), C("status", "Status", S.status, "status")],
                   J(S, (P, P.id == S.product_id), (W, W.id == S.warehouse_id), (G, G.id == S.grn_id), (X, X.id == S.dispatch_id)), [S.company_id == ctx.cid, or_(S.warehouse_id.is_(None), *(ctx.in_wh(S.warehouse_id) or [true()]))], [S.serial_no, P.sku, P.name], {"status": S.status})


@api.post("/stock/block")
def block(warehouse_id: int = Body(), product_id: int = Body(), qty: Decimal = Body(), reason: str = Body(min_length=3), ctx: Ctx = need("adjust.edit")):
    ctx.check_wh(warehouse_id)
    ctx.get(W, warehouse_id)
    stock.block(ctx, warehouse_id, product_id, r3(qty), reason)
    return {"message": "Stock blocked." if qty > 0 else "Stock freed."}


@api.get("/reservations")
def reservations(q: ListQ = Depends(), ctx: Ctx = need("stock.view")):
    R, O, K = m.StockReservation, m.SalesOrder, m.Customer
    return listing(ctx, q, "Reservations", [C("id", "", R.id, show=False), C("no", "Order", O.no), C("order_id", "", O.id, show=False), C("customer", "Customer", K.name), C("sku", "SKU", P.sku), C("name", "Product", P.name), C("warehouse", "Warehouse", W.name),
                   C("qty", "Held", R.qty, "qty", total=True), C("picked", "Picked", R.picked, "qty"), C("consumed", "Dispatched", R.consumed, "qty"), C("expires_at", "Expires", R.expires_at, "date"), C("status", "Status", R.status, "status")],
                   J(R, (O, O.id == R.order_id), (K, K.id == O.customer_id), (P, P.id == R.product_id), (W, W.id == R.warehouse_id)), [R.company_id == ctx.cid, *ctx.in_wh(R.warehouse_id)], [O.no, K.name, P.sku, P.name], {"status": R.status, "warehouse_id": R.warehouse_id, "order_id": R.order_id})


@api.post("/reservations/{id}/release")
def release(id: int, reason: str = Body(embed=True, min_length=3), ctx: Ctx = need("reserve.manage")):
    r = ctx.get(m.StockReservation, id, lock=True)
    ctx.check_wh(r.warehouse_id)
    expect(r, "active")
    freed = stock.release(ctx, r, reason)
    if not freed:
        fail("All of this is already picked.", 409)
    o = ctx.db.get(m.SalesOrder, r.order_id)
    notify(ctx, f"Reservation released on {o.no}", reason, f"/app/doc/order/{o.id}", "warn", users=[o.owner_id])
    emit(ctx.db, ctx.cid, "order", o.id)
    return {"message": f"{freed.normalize():f} units released."}


# ---------------------------------------------------------------- goods receipts
class GrnLine(BaseModel):
    po_item_id: int
    received: Decimal = Field(ge=0)
    accepted: Decimal | None = Field(None, ge=0)
    rejected: Decimal = Field(Decimal(0), ge=0)
    damaged: Decimal = Field(Decimal(0), ge=0)
    location_id: int | None = None
    batch_no: str | None = None
    made_on: date | None = None
    expires_on: date | None = None
    serials: list[str] = []
    remarks: str | None = None


class GrnIn(BaseModel):
    po_id: int
    delivery_id: int | None = None
    challan_no: str | None = None
    vehicle_no: str | None = None
    notes: str | None = None
    items: list[GrnLine]


@api.get("/grns")
def grns(q: ListQ = Depends(), ctx: Ctx = need("grn.edit", "stock.view", "po.view")):
    G, S, O = m.GoodsReceipt, m.Supplier, m.PurchaseOrder
    I = m.GoodsReceiptItem

    def total(c):
        return select(func.coalesce(func.sum(c), 0)).where(I.grn_id == G.id).correlate(G).scalar_subquery()
    return listing(ctx, q, "Goods receipts", [C("id", "", G.id, show=False), C("no", "GRN", G.no, "doc:grn"), C("po", "Purchase order", O.no), C("supplier", "Supplier", S.name), C("warehouse", "Warehouse", W.name), C("received_on", "Received", G.received_on, "date"),
                   C("received", "Units in", total(I.received), "qty"), C("accepted", "Accepted", total(I.accepted), "qty"), C("bad", "Rejected or damaged", total(I.rejected + I.damaged), "qty"), C("status", "Status", G.status, "status")],
                   J(G, (S, S.id == G.supplier_id), (O, O.id == G.po_id), (W, W.id == G.warehouse_id)), [G.company_id == ctx.cid, *ctx.in_wh(G.warehouse_id)], [G.no, O.no, S.name, G.challan_no], {"status": G.status, "warehouse_id": G.warehouse_id, "supplier_id": G.supplier_id, "po_id": G.po_id, "buyer_id": O.buyer_id}, G.received_on)


@api.get("/expected-receipts")
def expected(q: ListQ = Depends(), ctx: Ctx = need("grn.edit", "stock.view", "po.view")):
    O, S, I, V = m.PurchaseOrder, m.Supplier, m.PurchaseOrderItem, m.PurchaseDelivery
    left = select(func.coalesce(func.sum(func.greatest(I.qty - I.received, 0)), 0)).where(I.po_id == O.id).correlate(O).scalar_subquery()
    ship = select(func.max(V.tracking_no)).where(V.po_id == O.id, V.status.in_(("shipped", "delayed", "arrived"))).correlate(O).scalar_subquery()
    shipped = select(func.count(V.id)).where(V.po_id == O.id, V.status.in_(("shipped", "delayed", "arrived"))).correlate(O).scalar_subquery()
    due = func.coalesce(O.promised_on, O.expected_on)
    return listing(ctx, q, "Expected receipts", [C("id", "", O.id, show=False), C("no", "Purchase order", O.no, "doc:po"), C("supplier", "Supplier", S.name), C("warehouse", "Warehouse", W.name), C("due", "Expected", due, "date"), C("pending", "Units to come", left, "qty", total=True),
                   C("shipments", "On the road", shipped, "qty"), C("tracking", "Tracking", ship), C("late", "Late", due < date.today(), "bool"), C("status", "Status", O.status, "status")],
                   J(O, (S, S.id == O.supplier_id), (W, W.id == O.warehouse_id)), [O.company_id == ctx.cid, O.status.in_(("sent", "clarification", "confirmed", "partially_received")), *ctx.in_wh(O.warehouse_id)], [O.no, S.name], {"warehouse_id": O.warehouse_id, "late": lambda v: due < date.today()}, sort="due")


@api.get("/purchase-orders/{id}/receivable")
def receivable(id: int, ctx: Ctx = need("grn.edit")):
    o = ctx.get(m.PurchaseOrder, id)
    ctx.check_wh(o.warehouse_id)
    names = {p.id: p for p in ctx.db.scalars(select(P).where(P.id.in_([i.product_id for i in o.items])))}
    V = m.PurchaseDelivery
    return {"po_id": o.id, "no": o.no, "supplier": ctx.db.get(m.Supplier, o.supplier_id).name, "warehouse_id": o.warehouse_id, "status": o.status,
            "deliveries": [dict(id=v.id, no=v.no, tracking_no=v.tracking_no, vehicle_no=v.vehicle_no, expected_on=v.expected_on, status=v.status) for v in ctx.db.scalars(select(V).where(V.po_id == id, V.status.in_(("shipped", "delayed", "arrived"))))],
            "lines": [dict(po_item_id=i.id, product_id=i.product_id, sku=names[i.product_id].sku, name=names[i.product_id].name, barcode=names[i.product_id].barcode, ordered=i.qty, pending=max(i.qty - i.received, ZERO), batch=names[i.product_id].track_batch,
                           serial=names[i.product_id].track_serial, expiry=names[i.product_id].track_expiry) for i in o.items if i.qty > i.received]}


def grn_lines(ctx, g, po, lines, final):
    """final: the inspection result, where the split must add up and batch and serial details are required."""
    by, out, seen = {i.id: i for i in po.items}, [], set()
    slack = 1 + D(ctx.setting("over_receipt_pct") or 0) / 100
    for l in lines:
        i = by.get(l.po_item_id) or fail("A line does not belong to this purchase order.")
        if l.received == 0:
            continue
        p = ctx.db.get(P, i.product_id)
        ok = l.received - l.rejected - l.damaged if l.accepted is None else l.accepted
        if ok < 0 or (final and ok + l.rejected + l.damaged != l.received) or ok + l.rejected + l.damaged > l.received:
            fail(f"{p.name}: accepted, rejected and damaged must add up to the {l.received.normalize():f} received.")
        if i.id not in seen and ok + i.received > r3(i.qty * slack):
            fail(f"{p.name}: only {max(i.qty - i.received, ZERO).normalize():f} are still due on this order.")
        seen.add(i.id)
        if final and ok > 0:
            if p.track_batch and not l.batch_no:
                fail(f"{p.name}: enter the batch number.")
            if p.track_expiry and not l.expires_on:
                fail(f"{p.name}: enter the expiry date.")
            codes = [s.strip() for s in l.serials if s.strip()]
            if p.track_serial and (len(codes) != ok or len(set(codes)) != len(codes)):
                fail(f"{p.name}: enter {ok.normalize():f} different serial numbers.")
        if l.location_id and ctx.get(m.WarehouseLocation, l.location_id).warehouse_id != g.warehouse_id:
            fail("That bin is in another warehouse.")
        out.append(m.GoodsReceiptItem(po_item_id=i.id, product_id=i.product_id, ordered=i.qty, received=l.received, accepted=ok, rejected=l.rejected, damaged=l.damaged, returned=0, unit_cost=(i.amount / i.qty).quantize(D("0.0001")),
                                      location_id=l.location_id, batch_no=(l.batch_no or "").strip() or None, made_on=l.made_on, expires_on=l.expires_on, serials=[s.strip() for s in l.serials if s.strip()], remarks=l.remarks))
    if not out:
        fail("Enter at least one received quantity.")
    if len(seen) != len(out):
        fail("Each product line can appear once per receipt. Use a second receipt for another batch.")
    g.items = out


@api.post("/grns")
def create_grn(d: GrnIn, ctx: Ctx = need("grn.edit")):
    po = ctx.get(m.PurchaseOrder, d.po_id, lock=True)
    ctx.check_wh(po.warehouse_id)
    expect(po, "sent", "clarification", "confirmed", "partially_received")
    G = m.GoodsReceipt
    if other := ctx.db.scalar(select(G.no).where(G.po_id == po.id, G.status.in_(("draft", "inspected", "approved")))):
        fail(f"{other} for this order is still open. Post or cancel it first.", 409)
    g = G(company_id=ctx.cid, no=next_no(ctx, "GRN"), po_id=po.id, delivery_id=d.delivery_id, supplier_id=po.supplier_id, warehouse_id=po.warehouse_id, received_on=date.today(), challan_no=d.challan_no, vehicle_no=d.vehicle_no, notes=d.notes, status="draft")
    grn_lines(ctx, g, po, d.items, False)
    ctx.db.add(g)
    set_status(ctx, g, "draft")
    if d.delivery_id:
        v = ctx.get(m.PurchaseDelivery, d.delivery_id)
        if v.po_id != po.id:
            fail("That shipment is for another order.")
        set_status(ctx, v, "arrived")
    notify(ctx, f"{g.no} needs inspection", f"Goods for {po.no} have arrived.", f"/app/doc/grn/{g.id}", perm="grn.approve", warehouse_id=g.warehouse_id)
    return {"id": g.id, "no": g.no}


def one_grn(ctx, id):
    g = ctx.get(m.GoodsReceipt, id, lock=True)
    ctx.check_wh(g.warehouse_id)
    return g


@api.post("/grns/{id}/inspect")
def inspect_grn(id: int, items: list[GrnLine] = Body(embed=True), ctx: Ctx = need("grn.approve")):
    g = one_grn(ctx, id)
    expect(g, "draft", "inspected")
    g.items.clear()
    ctx.db.flush()
    grn_lines(ctx, g, ctx.db.get(m.PurchaseOrder, g.po_id), items, True)
    g.inspected_by = ctx.uid
    set_status(ctx, g, "inspected")
    return {"message": "Inspection saved. It still has to be approved and posted."}


@api.post("/grns/{id}/approve")
def approve_grn(id: int, ctx: Ctx = need("grn.approve")):
    g = one_grn(ctx, id)
    expect(g, "inspected")
    if g.created_by == ctx.uid and not ctx.boss:
        fail("Someone other than the person who received the goods must approve this.", 403)
    g.approved_by = ctx.uid
    set_status(ctx, g, "approved")
    notify(ctx, f"{g.no} is ready to post", "Inspection is approved.", f"/app/doc/grn/{g.id}", perm="grn.post", warehouse_id=g.warehouse_id)
    return {"message": "Approved. Stock changes only when it is posted."}


@api.post("/grns/{id}/cancel")
def cancel_grn(id: int, reason: str = Body(embed=True, min_length=3), ctx: Ctx = need("grn.edit")):
    g = one_grn(ctx, id)
    expect(g, "draft", "inspected", "approved")
    set_status(ctx, g, "cancelled", reason)
    return {"ok": True}


@api.post("/grns/{id}/post")
def post_grn(id: int, ctx: Ctx = need("grn.post")):
    """The only way purchased goods enter stock."""
    db = ctx.db
    g = one_grn(ctx, id)
    expect(g, "approved")
    po = ctx.get(m.PurchaseOrder, g.po_id, lock=True)
    by, value = {i.id: i for i in po.items}, ZERO
    slack = 1 + D(ctx.setting("over_receipt_pct") or 0) / 100
    for i in sorted(g.items, key=lambda i: i.product_id):
        line = by[i.po_item_id]
        if line.received + i.accepted > r3(line.qty * slack):
            fail("Another receipt has already filled this order line.", 409)
        ref = ("grn", g.id, g.no)
        if i.accepted:
            b = stock.batch(ctx, i.product_id, i.batch_no, i.made_on, i.expires_on)
            value += stock.move(ctx, warehouse_id=g.warehouse_id, product_id=i.product_id, qty=i.accepted, kind="receipt", ref=ref, key=f"grn:{i.id}", unit_cost=i.unit_cost, location_id=i.location_id, batch_id=b)
            for s in i.serials:
                if db.scalar(select(m.StockSerial.id).where(m.StockSerial.company_id == ctx.cid, m.StockSerial.product_id == i.product_id, m.StockSerial.serial_no == s)):
                    fail(f"Serial number {s} is already in the system.", 409)
                db.add(m.StockSerial(company_id=ctx.cid, product_id=i.product_id, serial_no=s, warehouse_id=g.warehouse_id, grn_id=g.id, status="in_stock"))
        if i.damaged:
            stock.move(ctx, warehouse_id=g.warehouse_id, product_id=i.product_id, qty=i.damaged, kind="receipt", ref=ref, key=f"grn-damaged:{i.id}", bucket="damaged", unit_cost=0, reason=i.remarks or "Damaged on arrival")
        line.received += i.accepted
        line.rejected += i.rejected + i.damaged
    g.posted_by, g.posted_at = ctx.uid, now()
    set_status(ctx, g, "posted")
    supplier = db.get(m.Supplier, g.supplier_id)
    journal(ctx, ("grn", g.id, g.no), f"grn:{g.id}", [(INV, value, 0, None), (CLEAR, 0, value, supplier.name)], f"Goods received {g.no}")
    full = all(i.received >= i.qty for i in po.items)
    set_status(ctx, po, "fully_received" if full else "partially_received", g.no)
    if g.delivery_id:
        set_status(ctx, db.get(m.PurchaseDelivery, g.delivery_id), "received", g.no)
    if full and po.requisition_id:
        pr = ctx.get(m.PurchaseRequisition, po.requisition_id, lock=True)
        still = db.scalar(select(func.count()).select_from(m.PurchaseOrder).where(m.PurchaseOrder.requisition_id == pr.id, m.PurchaseOrder.status.in_(stock.OPEN_PO)))
        if pr.status == "ordered" and not still:
            set_status(ctx, pr, "closed", f"Received on {g.no}")
    db.flush()
    from .purchase_api import rematch_open
    rematch_open(ctx, po.id)
    served = stock.allocate_backorders(ctx, g.warehouse_id, {i.product_id for i in g.items})
    notify(ctx, f"{g.no} posted for {po.no}", "All goods received." if full else "Part of the order has arrived.", f"/app/doc/po/{po.id}", "good", users=[po.buyer_id])
    notify(ctx, f"Goods received against {po.no}", f"Receipt {g.no}. You can now submit your invoice.", f"/supplier/doc/po/{po.id}", "good", supplier_id=po.supplier_id)
    return {"message": f"Stock updated." + (f" {served} waiting order(s) now have stock." if served else "")}


# ---------------------------------------------------------------- pick, pack, invoice, dispatch
@api.get("/picks")
def picks(q: ListQ = Depends(), ctx: Ctx = need("pick.do", "stock.view")):
    T, O, K, I = m.PickingTask, m.SalesOrder, m.Customer, m.PickingItem
    units = select(func.coalesce(func.sum(I.qty), 0)).where(I.task_id == T.id).correlate(T).scalar_subquery()
    return listing(ctx, q, "Picking tasks", [C("id", "", T.id, show=False), C("no", "Pick", T.no, "doc:pick"), C("order", "Order", O.no), C("customer", "Customer", K.name), C("warehouse", "Warehouse", W.name), C("assigned", "Assigned to", User2.name, "person"), C("units", "Units", units, "qty"),
                   C("deliver_by", "Deliver by", O.deliver_by, "date"), C("created_at", "Created", T.created_at, "datetime"), C("status", "Status", T.status, "status")],
                   J(T, (O, O.id == T.order_id), (K, K.id == O.customer_id), (W, W.id == T.warehouse_id), (User2, User2.id == T.assigned_to)), [T.company_id == ctx.cid, *ctx.in_wh(T.warehouse_id)], [T.no, O.no, K.name], {"status": T.status, "warehouse_id": T.warehouse_id, "assigned_to": T.assigned_to}, T.created_at)


@api.post("/orders/{id}/pick")
def create_pick(id: int, assigned_to: int | None = Body(None, embed=True), ctx: Ctx = need("pick.do")):
    x = ctx.get(m.SalesOrder, id, lock=True)
    ctx.check_wh(x.warehouse_id)
    expect(x, *stock.OPEN_ORDER)
    R = m.StockReservation
    held = ctx.db.scalars(select(R).where(R.order_id == id, R.status == "active", R.qty > R.picked).with_for_update()).all()
    if not held:
        fail("No reserved stock is waiting to be picked for this order.", 409)
    if assigned_to:
        prof = ctx.db.scalar(select(m.EmployeeProfile).where(m.EmployeeProfile.company_id == ctx.cid, m.EmployeeProfile.user_id == assigned_to, m.EmployeeProfile.active))
        if not prof or (prof.warehouse_ids and x.warehouse_id not in prof.warehouse_ids):
            fail("Choose someone who works in this warehouse.")
    t = m.PickingTask(company_id=ctx.cid, no=next_no(ctx, "PK"), order_id=id, warehouse_id=x.warehouse_id, assigned_to=assigned_to, status="open")
    for r in held:
        t.items.append(m.PickingItem(reservation_id=r.id, order_item_id=r.order_item_id, product_id=r.product_id, qty=r.qty - r.picked, picked=0, serials=[]))
        r.picked = r.qty
        r.expires_at = None
    ctx.db.add(t)
    set_status(ctx, t, "open")
    if x.status == "confirmed":
        set_status(ctx, x, "processing", t.no)
    if assigned_to and assigned_to != ctx.uid:
        notify(ctx, f"Pick {t.no}", f"For order {x.no}", f"/app/doc/pick/{t.id}", users=[assigned_to])
    return {"id": t.id, "open": f"/app/doc/pick/{t.id}"}


class PickLine(BaseModel):
    id: int
    picked: Decimal = Field(ge=0)
    serials: list[str] | str = []


@api.post("/picks/{id}/confirm")
def confirm_pick(id: int, lines: list[PickLine] = Body(embed=True), ctx: Ctx = need("pick.do")):
    t = ctx.get(m.PickingTask, id, lock=True)
    ctx.check_wh(t.warehouse_id)
    expect(t, "open")
    got = {l.id: l for l in lines}
    for i in t.items:
        l = got.get(i.id) or fail("Enter a quantity for every line.")
        if l.picked > i.qty:
            fail(f"You can pick at most {i.qty.normalize():f} on this line.")
        p = ctx.db.get(P, i.product_id)
        codes = [s.strip() for s in (l.serials.replace("\n", ",").split(",") if isinstance(l.serials, str) else l.serials) if s.strip()]
        if p.track_serial and l.picked:
            S = m.StockSerial
            found = ctx.db.scalars(select(S.serial_no).where(S.company_id == ctx.cid, S.product_id == p.id, S.warehouse_id == t.warehouse_id, S.status == "in_stock", S.serial_no.in_(codes))).all()
            if len(set(codes)) != l.picked or len(found) != l.picked:
                fail(f"{p.name}: scan {l.picked.normalize():f} serial numbers that are in this warehouse.")
        i.picked, i.serials = l.picked, codes
        ctx.db.get(m.StockReservation, i.reservation_id, with_for_update=True).picked -= i.qty - l.picked
    if not any(i.picked for i in t.items):
        fail("Nothing was picked. Cancel the task instead.")
    t.picked_at = now()
    set_status(ctx, t, "picked", None if all(i.picked == i.qty for i in t.items) else "Picked short. The rest stays reserved.")
    return {"message": "Picked. Pack it next."}


@api.post("/picks/{id}/cancel")
def cancel_pick(id: int, reason: str = Body(embed=True, min_length=3), ctx: Ctx = need("pick.do")):
    t = ctx.get(m.PickingTask, id, lock=True)
    ctx.check_wh(t.warehouse_id)
    expect(t, "open", "picked")
    for i in t.items:
        ctx.db.get(m.StockReservation, i.reservation_id, with_for_update=True).picked -= i.qty if t.status == "open" else i.picked
    set_status(ctx, t, "cancelled", reason)
    return {"message": "Pick cancelled. The stock is still reserved for the order."}


@api.post("/picks/{id}/pack")
def pack(id: int, packages: int = Body(ge=1, le=10000), weight_kg: Decimal | None = Body(None, gt=0), notes: str | None = Body(None), ctx: Ctx = need("pick.do")):
    t = ctx.get(m.PickingTask, id, lock=True)
    ctx.check_wh(t.warehouse_id)
    expect(t, "picked")
    k = m.PackingRecord(company_id=ctx.cid, no=next_no(ctx, "PA"), task_id=id, order_id=t.order_id, warehouse_id=t.warehouse_id, packages=packages, weight_kg=weight_kg, notes=notes, status="packed")
    ctx.db.add(k)
    set_status(ctx, k, "packed")
    set_status(ctx, t, "packed", k.no)
    o = ctx.db.get(m.SalesOrder, t.order_id)
    notify(ctx, f"{o.no} is packed", "Prepare the tax invoice, then dispatch.", f"/app/doc/pack/{k.id}", perm="invoice.post", warehouse_id=t.warehouse_id)
    blocked(ctx, k)
    return {"id": k.id, "open": f"/app/doc/pack/{k.id}"}


@api.get("/packs")
def packs(q: ListQ = Depends(), ctx: Ctx = need("pick.do", "dispatch.do", "invoice.post", "stock.view")):
    K, O, X, I = m.PackingRecord, m.SalesOrder, m.Customer, m.SalesInvoice
    return listing(ctx, q, "Packed orders", [C("id", "", K.id, show=False), C("no", "Packing slip", K.no, "doc:pack"), C("order", "Order", O.no), C("customer", "Customer", X.name), C("warehouse", "Warehouse", W.name), C("packages", "Packages", K.packages, "qty"), C("weight_kg", "Weight, kg", K.weight_kg, "qty"),
                   C("invoice", "Invoice", I.no), C("payment", "Payment", case((I.id.is_(None), None), (I.total - I.paid - I.credited <= 0, "paid"), (I.paid > 0, "part_paid"), else_="not_paid"), "status"), C("status", "Status", K.status, "status")], J(K, (O, O.id == K.order_id), (X, X.id == O.customer_id), (W, W.id == K.warehouse_id), (I, I.pack_id == K.id)),
                   [K.company_id == ctx.cid, *ctx.in_wh(K.warehouse_id)], [K.no, O.no, X.name, I.no], {"status": K.status, "warehouse_id": K.warehouse_id}, K.created_at)


def packed_quantities(ctx, k):
    out = {}
    for i in ctx.db.get(m.PickingTask, k.task_id).items:
        out[i.order_item_id] = out.get(i.order_item_id, ZERO) + i.picked
    return out


@api.post("/packs/{id}/invoice")
def invoice_pack(id: int, eway_no: str | None = Body(None, embed=True, pattern=r"^$|^\d{12}$"), ctx: Ctx = need("invoice.post")):
    k = ctx.get(m.PackingRecord, id, lock=True)
    ctx.check_wh(k.warehouse_id)
    expect(k, "packed")
    if ctx.db.scalar(select(m.SalesInvoice.id).where(m.SalesInvoice.pack_id == id)):
        fail("This packing slip already has an invoice.", 409)
    order = ctx.get(m.SalesOrder, k.order_id, lock=True)
    inv = make_invoice(ctx, order, k, packed_quantities(ctx, k), eway_no or None)
    set_status(ctx, inv, "posted")
    from .invoice_mail import after_posting
    next_ = after_posting(ctx, inv)
    notify(ctx, f"Invoice {inv.no} posted", f"{inv.total:,.2f} for {order.no}", f"/app/doc/invoice/{inv.id}", users=[order.owner_id])
    blocked(ctx, k)
    return {"id": inv.id, "message": f"Invoice {inv.no} posted. {next_}"}


@api.post("/invoices/{id}/eway")
def set_eway(id: int, eway_no: str = Body(embed=True, pattern=r"^\d{12}$"), ctx: Ctx = need("invoice.post")):
    """The number comes from the government portal. The ERP does not create it."""
    inv = ctx.get(m.SalesInvoice, id, lock=True)
    inv.eway_no = eway_no
    emit(ctx.db, ctx.cid, "invoice", id)
    return {"message": "E-way bill number saved."}


def gate(ctx, k):
    """Reasons this packing slip may not leave the building yet."""
    inv, why = ctx.db.scalar(select(m.SalesInvoice).where(m.SalesInvoice.pack_id == k.id)), []
    if ctx.setting("invoice_before_dispatch") and not inv:
        why.append("Post the tax invoice first.")
    limit = D(str(ctx.setting("eway_limit") or 0))
    if inv and limit and inv.total >= limit and not inv.eway_no:
        why.append(f"Invoices of {limit:,.0f} or more need an e-way bill number.")
    if inv and ctx.setting("einvoice") and not inv.irn:
        why.append("Record the e-invoice number (IRN) first.")
    from .invoice_mail import pays_first
    if inv and (left := inv.total - inv.paid - inv.credited) > 0 and pays_first(ctx, ctx.db.get(m.Customer, inv.customer_id)):
        why.append(f"Waiting for the customer's payment of {left:,.2f} on {inv.no}.")
    from .controls import dispatch_stop
    if k.status in ("packed", "held") and (late := dispatch_stop(ctx, ctx.db.get(m.SalesOrder, k.order_id))):
        why.append(late)
    return inv, why


def blocked(ctx, k):
    """Tell the people at the gate what a packed order still lacks."""
    if why := gate(ctx, k)[1]:
        notify(ctx, f"Dispatch blocked: {k.no}", " ".join(why), f"/app/doc/pack/{k.id}", "warn", perm="dispatch.do", warehouse_id=k.warehouse_id)


class DispatchIn(BaseModel):
    transporter: str = Field(min_length=2)
    vehicle_no: str | None = None
    driver: str | None = None
    tracking_no: str | None = None


@api.post("/packs/{id}/dispatch")
def dispatch(id: int, d: DispatchIn, ctx: Ctx = need("dispatch.do")):
    """Goods leave. This is where physical stock goes down, exactly once."""
    db = ctx.db
    k = ctx.get(m.PackingRecord, id, lock=True)
    ctx.check_wh(k.warehouse_id)
    expect(k, "packed")
    inv, why = gate(ctx, k)
    if why:
        fail(" ".join(why), 409)
    order, task = ctx.get(m.SalesOrder, k.order_id, lock=True), db.get(m.PickingTask, k.task_id)
    x = m.DispatchRecord(company_id=ctx.cid, no=next_no(ctx, "DC"), order_id=order.id, pack_id=id, invoice_id=inv.id if inv else None, warehouse_id=k.warehouse_id, dispatched_at=now(), status="dispatched", **d.model_dump())
    db.add(x)
    db.flush()
    lines, cost = {i.id: i for i in order.items}, ZERO
    for i in sorted(task.items, key=lambda i: i.product_id):
        if not i.picked:
            continue
        value = stock.move(ctx, warehouse_id=k.warehouse_id, product_id=i.product_id, qty=-i.picked, kind="dispatch", ref=("dispatch", x.id, x.no), key=f"dispatch:{i.id}", use_reserved=True)
        r = db.get(m.StockReservation, i.reservation_id, with_for_update=True)
        r.consumed += i.picked
        if r.consumed == r.qty:
            r.status = "consumed"
        line = lines[i.order_item_id]
        line.reserved -= i.picked
        line.dispatched += i.picked
        x.items.append(m.DispatchItem(order_item_id=line.id, product_id=i.product_id, qty=i.picked, cost=value))
        cost += value
        if i.serials:
            for s in db.scalars(select(m.StockSerial).where(m.StockSerial.company_id == ctx.cid, m.StockSerial.product_id == i.product_id, m.StockSerial.serial_no.in_(i.serials))):
                s.status, s.dispatch_id, s.warehouse_id = "sold", x.id, None
    set_status(ctx, x, "dispatched")
    set_status(ctx, k, "dispatched", x.no)
    set_status(ctx, task, "done", x.no)
    set_status(ctx, order, "dispatched" if all(i.dispatched == i.qty for i in order.items) else "partially_dispatched", x.no)
    journal(ctx, ("dispatch", x.id, x.no), f"dispatch:{x.id}", [(COGS, cost, 0, None), (INV, 0, cost, None)], f"Goods sent {x.no}")
    notify(ctx, f"{order.no} dispatched", f"{d.transporter} {d.vehicle_no or ''}".strip(), f"/app/doc/order/{order.id}", "good", users=[order.owner_id])
    return {"id": x.id, "open": f"/app/doc/dispatch/{x.id}"}


@api.get("/dispatches")
def dispatches(q: ListQ = Depends(), ctx: Ctx = need("dispatch.do", "stock.view", "order.view")):
    X, O, K = m.DispatchRecord, m.SalesOrder, m.Customer
    return listing(ctx, q, "Dispatches", [C("id", "", X.id, show=False), C("no", "Dispatch", X.no, "doc:dispatch"), C("order", "Order", O.no), C("customer", "Customer", K.name), C("warehouse", "Warehouse", W.name), C("transporter", "Transporter", X.transporter), C("vehicle_no", "Vehicle", X.vehicle_no),
                   C("dispatched_at", "Sent", X.dispatched_at, "datetime"), C("delivered_at", "Delivered", X.delivered_at, "datetime"), C("status", "Status", X.status, "status")],
                   J(X, (O, O.id == X.order_id), (K, K.id == O.customer_id), (W, W.id == X.warehouse_id)), [X.company_id == ctx.cid, *ctx.in_wh(X.warehouse_id), *(ctx.mine(O.owner_id) if ctx.role.scope != "all" else [])], [X.no, O.no, K.name, X.tracking_no], {"status": X.status, "warehouse_id": X.warehouse_id}, X.dispatched_at)


@api.post("/dispatches/{id}/deliver")
def deliver(id: int, received_by: str = Body(embed=True, min_length=2), ctx: Ctx = need("dispatch.do")):
    x = ctx.get(m.DispatchRecord, id, lock=True)
    ctx.check_wh(x.warehouse_id)
    expect(x, "dispatched")
    x.delivered_at, x.received_by = now(), received_by
    set_status(ctx, x, "delivered", f"Received by {received_by}")
    order = ctx.get(m.SalesOrder, x.order_id, lock=True)
    left = ctx.db.scalar(select(func.count()).select_from(m.DispatchRecord).where(m.DispatchRecord.order_id == order.id, m.DispatchRecord.status == "dispatched"))
    if order.status == "dispatched" and not left:
        order.completed_at = now()
        set_status(ctx, order, "completed", "Everything was delivered")
    notify(ctx, f"{order.no} delivered", f"Received by {received_by}", f"/app/doc/order/{order.id}", "good", users=[order.owner_id])
    return {"message": "Delivery recorded."}


# ---------------------------------------------------------------- customer returns
class ReturnLine(BaseModel):
    invoice_item_id: int
    good_qty: Decimal = Field(Decimal(0), ge=0)
    damaged_qty: Decimal = Field(Decimal(0), ge=0)


@api.get("/sales-returns")
def sales_returns(q: ListQ = Depends(), ctx: Ctx = need("return.edit", "stock.view", "accounts.view")):
    R, K, I = m.SalesReturn, m.Customer, m.SalesInvoice
    return listing(ctx, q, "Customer returns", [C("id", "", R.id, show=False), C("no", "Return", R.no, "doc:sales_return"), C("invoice", "Invoice", I.no), C("customer", "Customer", K.name), C("warehouse", "Warehouse", W.name), C("reason", "Reason", R.reason), C("amount", "Credit", R.amount, "money", total=True), C("status", "Status", R.status, "status")],
                   J(R, (I, I.id == R.invoice_id), (K, K.id == R.customer_id), (W, W.id == R.warehouse_id)), [R.company_id == ctx.cid, *ctx.in_wh(R.warehouse_id)], [R.no, I.no, K.name], {"status": R.status}, R.created_at)


@api.post("/invoices/{id}/return")
def create_return(id: int, warehouse_id: int = Body(), reason: str = Body(min_length=3), lines: list[ReturnLine] = Body(), ctx: Ctx = need("return.edit")):
    inv = ctx.get(m.SalesInvoice, id, lock=True)
    ctx.get(W, warehouse_id)
    ctx.check_wh(warehouse_id)
    if not ctx.db.scalar(select(m.DispatchRecord.id).where(m.DispatchRecord.invoice_id == id)):
        fail("These goods have not been dispatched yet.", 409)
    by, X, H = {i.id: i for i in inv.items}, m.SalesReturnItem, m.SalesReturn
    r = H(company_id=ctx.cid, no=next_no(ctx, "SR"), invoice_id=id, customer_id=inv.customer_id, warehouse_id=warehouse_id, reason=reason, status="draft", amount=ZERO)
    for l in lines:
        n = l.good_qty + l.damaged_qty
        if not n:
            continue
        i = by.get(l.invoice_item_id) or fail("A line does not belong to this invoice.")
        before = ctx.db.scalar(select(func.coalesce(func.sum(X.good_qty + X.damaged_qty), 0)).join(H, H.id == X.return_id).where(X.invoice_item_id == i.id, H.status.not_in(("cancelled", "rejected"))))
        if before + n > i.qty:
            fail(f"Only {(i.qty - before).normalize():f} can still be returned on that line.", 409)
        r.items.append(X(invoice_item_id=i.id, product_id=i.product_id, good_qty=l.good_qty, damaged_qty=l.damaged_qty, amount=r2((i.amount + i.tax_amount) * n / i.qty)))
    if not r.items:
        fail("Enter what was returned.")
    r.amount = sum((i.amount for i in r.items), ZERO)
    ctx.db.add(r)
    set_status(ctx, r, "draft")
    ok = submit(ctx, r, r.amount, f"Return on {inv.no}: {reason}"[:300], always=True)
    return {"id": r.id, "open": f"/app/doc/sales_return/{r.id}", "message": "The return can be posted." if ok else "The return and its credit note wait for approval."}


@decision("sales_return")
def return_decided(ctx, r, ok, reason):
    set_status(ctx, r, "approved" if ok else "rejected", reason)
    if ok:
        notify(ctx, f"{r.no} is approved", "Post it when the goods are in the warehouse.", f"/app/doc/sales_return/{r.id}", perm="grn.post", warehouse_id=r.warehouse_id)


@api.post("/sales-returns/{id}/post")
def post_return(id: int, ctx: Ctx = need("grn.post")):
    r = ctx.get(m.SalesReturn, id, lock=True)
    ctx.check_wh(r.warehouse_id)
    expect(r, "approved")
    inv = ctx.get(m.SalesInvoice, r.invoice_id, lock=True)
    ref, back, tax = ("sales_return", r.id, r.no), ZERO, ZERO
    for i in sorted(r.items, key=lambda i: i.product_id):
        src = ctx.db.get(m.SalesInvoiceItem, i.invoice_item_id)
        sent = ctx.db.execute(select(func.sum(m.DispatchItem.cost), func.sum(m.DispatchItem.qty)).join(m.DispatchRecord, m.DispatchRecord.id == m.DispatchItem.dispatch_id).where(m.DispatchItem.order_item_id == src.order_item_id, m.DispatchRecord.invoice_id == inv.id)).one()
        unit = (sent[0] / sent[1]) if sent[1] else ZERO
        if i.good_qty:
            back += stock.move(ctx, warehouse_id=r.warehouse_id, product_id=i.product_id, qty=i.good_qty, kind="customer_return", ref=ref, key=f"return:{i.id}", unit_cost=unit)
        if i.damaged_qty:
            stock.move(ctx, warehouse_id=r.warehouse_id, product_id=i.product_id, qty=i.damaged_qty, kind="customer_return", ref=ref, key=f"return-damaged:{i.id}", bucket="damaged", unit_cost=0, reason=r.reason)
        ctx.db.get(m.SalesOrderItem, src.order_item_id).returned += i.good_qty + i.damaged_qty
        tax += r2(src.tax_amount * (i.good_qty + i.damaged_qty) / src.qty)
    owed = inv.total - inv.paid - inv.credited
    if r.amount > owed:
        fail(f"This invoice has only {owed:,.2f} left to credit. Refunds of paid amounts are handled in Accounts.", 409)
    inv.credited += r.amount
    r.posted_at = now()
    set_status(ctx, r, "posted")
    who = ctx.db.scalar(select(m.Customer.name).where(m.Customer.id == r.customer_id))
    journal(ctx, ref, f"sales_return:{r.id}", [(RET, r.amount - tax, 0, None), (OUT_TAX, tax, 0, None), (AR, 0, r.amount, who)], f"Credit note {r.no}")
    journal(ctx, ref, f"sales_return_stock:{r.id}", [(INV, back, 0, None), (COGS, 0, back, None)], f"Goods back {r.no}")
    stock.allocate_backorders(ctx, r.warehouse_id, {i.product_id for i in r.items})
    emit(ctx.db, ctx.cid, "invoice", inv.id)
    return {"message": f"Posted. {r.amount:,.2f} credited to {who}."}


# ---------------------------------------------------------------- transfers
class QtyLine(BaseModel):
    product_id: int
    qty: Decimal = Field(gt=0)
    unit: str | None = None  # another unit than the product's own needs a conversion for this product


def in_stock_units(ctx, items):
    for i in items:
        i.qty = stock.to_stock(ctx, i.product_id, i.qty, i.unit)


@api.get("/transfers")
def transfers(q: ListQ = Depends(), ctx: Ctx = need("transfer.edit", "stock.view")):
    T, I = m.StockTransfer, m.StockTransferItem
    units = select(func.coalesce(func.sum(I.qty), 0)).where(I.transfer_id == T.id).correlate(T).scalar_subquery()
    return listing(ctx, q, "Stock transfers", [C("id", "", T.id, show=False), C("no", "Transfer", T.no, "doc:transfer"), C("source", "From", W.name), C("dest", "To", W2.name), C("units", "Units", units, "qty", total=True), C("reason", "Reason", T.reason), C("dispatched_at", "Sent", T.dispatched_at, "datetime"),
                   C("received_at", "Received", T.received_at, "datetime"), C("status", "Status", T.status, "status")], J(T, (W, W.id == T.from_warehouse_id), (W2, W2.id == T.to_warehouse_id)),
                   [T.company_id == ctx.cid, *ctx.in_wh(T.from_warehouse_id, T.to_warehouse_id)], [T.no, T.reason], {"status": T.status, "open": lambda v: T.status.in_(("approved", "in_transit", "partially_received"))}, T.created_at)


@api.post("/transfers")
def create_transfer(from_warehouse_id: int = Body(), to_warehouse_id: int = Body(), reason: str | None = Body(None), items: list[QtyLine] = Body(min_length=1), ctx: Ctx = need("transfer.edit")):
    if from_warehouse_id == to_warehouse_id:
        fail("Choose two different warehouses.")
    ctx.get(W, from_warehouse_id), ctx.get(W, to_warehouse_id)
    ctx.check_wh(from_warehouse_id, to_warehouse_id)
    if len({i.product_id for i in items}) != len(items):
        fail("List each product once.")
    in_stock_units(ctx, items)
    t = m.StockTransfer(company_id=ctx.cid, no=next_no(ctx, "ST"), from_warehouse_id=from_warehouse_id, to_warehouse_id=to_warehouse_id, reason=reason, status="draft", items=[m.StockTransferItem(product_id=i.product_id, qty=i.qty) for i in items])
    ctx.db.add(t)
    ctx.db.flush()
    costs = dict(ctx.db.execute(select(P.id, P.standard_cost).where(P.id.in_([i.product_id for i in items]))).all())
    submit(ctx, t, sum((r2(i.qty * costs[i.product_id]) for i in items), ZERO), "Stock transfer")
    return {"id": t.id, "open": f"/app/doc/transfer/{t.id}"}


@decision("transfer")
def transfer_decided(ctx, t, ok, reason):
    set_status(ctx, t, "approved" if ok else "rejected", reason)
    if ok:
        notify(ctx, f"Send transfer {t.no}", "It is approved.", f"/app/doc/transfer/{t.id}", perm="transfer.edit", warehouse_id=t.from_warehouse_id)


@api.post("/transfers/{id}/send")
def send_transfer(id: int, ctx: Ctx = need("transfer.edit")):
    t = ctx.get(m.StockTransfer, id, lock=True)
    ctx.check_wh(t.from_warehouse_id)
    expect(t, "approved")
    ref = ("transfer", t.id, t.no)
    for i in sorted(t.items, key=lambda i: i.product_id):
        if ctx.db.get(P, i.product_id).track_serial and i.qty != int(i.qty):
            fail("Serial-tracked products move in whole units.")
        value = stock.move(ctx, warehouse_id=t.from_warehouse_id, product_id=i.product_id, qty=-i.qty, kind="transfer_out", ref=ref, key=f"transfer-out:{i.id}")
        i.unit_cost = (value / i.qty).quantize(D("0.0001"))
        stock.move(ctx, warehouse_id=t.to_warehouse_id, product_id=i.product_id, qty=i.qty, kind="transfer_out", ref=ref, key=f"transfer-transit:{i.id}", bucket="transit", unit_cost=i.unit_cost)
    t.dispatched_at = now()
    set_status(ctx, t, "in_transit")
    notify(ctx, f"Transfer {t.no} is on its way", "Check the quantities when it arrives.", f"/app/doc/transfer/{t.id}", perm="transfer.edit", warehouse_id=t.to_warehouse_id)
    return {"message": "Sent. Stock is now in transit."}


class TransferLine(BaseModel):
    id: int
    received: Decimal = Field(Decimal(0), ge=0)
    damaged: Decimal = Field(Decimal(0), ge=0)
    short: Decimal = Field(Decimal(0), ge=0)


@api.post("/transfers/{id}/receive")
def receive_transfer(id: int, lines: list[TransferLine] = Body(embed=True), ctx: Ctx = need("transfer.edit")):
    t = ctx.get(m.StockTransfer, id, lock=True)
    ctx.check_wh(t.to_warehouse_id)
    expect(t, "in_transit", "partially_received")
    by, ref, loss, any_ = {i.id: i for i in t.items}, ("transfer", t.id, t.no), ZERO, False
    for l in sorted(lines, key=lambda l: by[l.id].product_id if l.id in by else 0):
        i = by.get(l.id) or fail("A line does not belong to this transfer.")
        n = l.received + l.damaged + l.short
        if not n:
            continue
        any_, done = True, i.received + i.damaged + i.short
        if done + n > i.qty:
            fail(f"Only {(i.qty - done).normalize():f} are still in transit on a line.")
        key = f"{i.id}:{done.normalize():f}"
        common = dict(warehouse_id=t.to_warehouse_id, product_id=i.product_id, kind="transfer_in", ref=ref)
        stock.move(ctx, **common, qty=-n, key=f"transfer-arrive:{key}", bucket="transit", unit_cost=i.unit_cost)
        if l.received:
            stock.move(ctx, **common, qty=l.received, key=f"transfer-in:{key}", unit_cost=i.unit_cost)
        if l.damaged:
            stock.move(ctx, **common, qty=l.damaged, key=f"transfer-damaged:{key}", bucket="damaged", unit_cost=0, reason="Damaged in transit")
        loss += r2((l.damaged + l.short) * i.unit_cost)
        i.received, i.damaged, i.short = i.received + l.received, i.damaged + l.damaged, i.short + l.short
    if not any_:
        fail("Enter what arrived.")
    full = all(i.received + i.damaged + i.short == i.qty for i in t.items)
    t.received_at = now()
    set_status(ctx, t, "completed" if full else "partially_received")
    if loss:
        n = ctx.db.scalar(select(func.count()).select_from(m.JournalEntry).where(m.JournalEntry.ref_type == "transfer", m.JournalEntry.ref_id == t.id))
        journal(ctx, ref, f"transfer-loss:{t.id}:{n}", [(ADJ, loss, 0, None), (INV, 0, loss, None)], f"Damaged or missing on {t.no}")
    stock.allocate_backorders(ctx, t.to_warehouse_id, {i.product_id for i in t.items})
    return {"message": "Transfer complete." if full else "Saved. The rest is still in transit."}


# ---------------------------------------------------------------- adjustments
class AdjustLine(BaseModel):
    product_id: int
    qty: Decimal = Field(gt=0)
    unit_cost: Decimal | None = Field(None, ge=0)
    location_id: int | None = None
    batch_no: str | None = None
    expires_on: date | None = None
    unit: str | None = None


WRITE_OFF = ("decrease", "damage", "expired", "missing")  # stock that leaves the books needs the owner


class AdjustIn(BaseModel):
    warehouse_id: int
    kind: Literal["increase", "decrease", "damage", "expired", "missing", "opening"]
    reason: str = Field(min_length=3, max_length=300)
    items: list[AdjustLine] = Field(min_length=1)


@api.get("/adjustments")
def adjustments(q: ListQ = Depends(), ctx: Ctx = need("adjust.edit", "stock.view")):
    A = m.StockAdjustment
    return listing(ctx, q, "Stock adjustments", [C("id", "", A.id, show=False), C("no", "Adjustment", A.no, "doc:adjustment"), C("kind", "Type", A.kind, "status"), C("warehouse", "Warehouse", W.name), C("reason", "Reason", A.reason), *cost_col(ctx, C("amount", "Value", A.amount, "money", total=True)),
                   C("by", "Asked by", User2.name, "person"), C("posted_at", "Posted", A.posted_at, "datetime"), C("status", "Status", A.status, "status")], J(A, (W, W.id == A.warehouse_id), (User2, User2.id == A.created_by)), [A.company_id == ctx.cid, *ctx.in_wh(A.warehouse_id)], [A.no, A.reason], {"status": A.status, "kind": A.kind, "warehouse_id": A.warehouse_id}, A.created_at)


def adjustment_doc(ctx, warehouse_id, kind, reason, rows, audit_id=None, reverses_id=None):
    """rows: (product id, signed qty, unit cost or None, location, batch no, expiry)"""
    a = m.StockAdjustment(company_id=ctx.cid, no=next_no(ctx, "SA"), warehouse_id=warehouse_id, kind=kind, reason=reason, audit_id=audit_id, reverses_id=reverses_id, status="draft")
    amount = ZERO
    for pid, q, cost, loc, bat, exp in rows:
        p = ctx.db.get(P, pid) or fail("Unknown product.")
        if p.track_batch and q > 0 and not bat and kind not in ("count", "reversal"):
            fail(f"{p.name}: enter the batch number.")
        if p.track_serial and kind != "count":
            fail(f"{p.name} is tracked by serial number. Use a goods receipt or a customer return.")
        if loc and ctx.get(m.WarehouseLocation, loc).warehouse_id != warehouse_id:
            fail("That bin is in another warehouse.")
        b = ctx.db.scalar(select(B).where(B.warehouse_id == warehouse_id, B.product_id == pid))
        avg = b.value / b.on_hand if b and b.on_hand else p.standard_cost
        c = D(avg if cost is None else cost).quantize(D("0.0001"))
        a.items.append(m.StockAdjustmentItem(product_id=pid, qty=q, unit_cost=c, location_id=loc, batch_no=(bat or "").strip() or None, expires_on=exp))
        amount += r2(abs(q) * c)
    a.amount = amount
    ctx.db.add(a)
    ctx.db.flush()
    title = f"{kind.capitalize()}: {reason}"[:300]
    if kind in WRITE_OFF:
        set_status(ctx, a, "pending_approval")
        ask(ctx, a, SimpleNamespace(level=9, role_id=ctx.db.scalar(select(m.Role.id).where(m.Role.key == "owner"))), amount, title)
    else:
        submit(ctx, a, amount, title)
    return a


@api.post("/adjustments")
def create_adjustment(d: AdjustIn, ctx: Ctx = need("adjust.edit")):
    ctx.get(W, d.warehouse_id)
    ctx.check_wh(d.warehouse_id)
    sign = 1 if d.kind in ("increase", "opening") else -1
    in_stock_units(ctx, d.items)
    a = adjustment_doc(ctx, d.warehouse_id, d.kind, d.reason, [(i.product_id, sign * i.qty, i.unit_cost if sign > 0 else None, i.location_id, i.batch_no, i.expires_on) for i in d.items])
    return {"id": a.id, "open": f"/app/doc/adjustment/{a.id}"}


@api.post("/adjustments/{id}/reverse")
def reverse_adjustment(id: int, reason: str = Body(embed=True, min_length=3), ctx: Ctx = need("adjust.edit")):
    """A posted adjustment is never edited. This asks for the opposite movement, which needs its own approval."""
    A = m.StockAdjustment
    a = ctx.get(A, id, lock=True)
    ctx.check_wh(a.warehouse_id)
    expect(a, "posted")
    if a.reverses_id:
        fail("This is already a reversal. Make a new adjustment instead.")
    if ctx.db.scalar(select(A.id).where(A.reverses_id == id, A.status != "rejected")):
        fail("This adjustment was already reversed, or its reversal waits for approval.", 409)
    b = adjustment_doc(ctx, a.warehouse_id, "reversal", f"Reversal of {a.no}: {reason}"[:300], [(i.product_id, -i.qty, i.unit_cost if i.qty < 0 else None, i.location_id, i.batch_no, i.expires_on) for i in a.items], reverses_id=id)
    return {"id": b.id, "open": f"/app/doc/adjustment/{b.id}"}


# ---------------------------------------------------------------- opening stock from Excel
OPENING = [("sku", "SKU"), ("qty", "Quantity"), ("unit", "Unit"), ("unit_cost", "Unit cost"), ("bin", "Bin"), ("batch_no", "Batch"), ("expires_on", "Expiry")]


@api.get("/stock/opening/template")
def opening_template(ctx: Ctx = need("adjust.edit")):
    from .export import table_file
    return table_file("Opening stock form", [SimpleNamespace(key=k, label=l, kind="text") for k, l in OPENING], [], "xlsx", ctx.company.name)


@api.post("/stock/opening")
def opening_stock(file: UploadFile = File(), warehouse_id: int = Form(), save: bool = Form(False), ctx: Ctx = need("adjust.edit")):
    """First answers with what is wrong. Saving makes one adjustment that waits for approval; a file with a wrong row is not saved."""
    from .ops_api import day_of, plain_key, sheet
    ctx.get(W, warehouse_id)
    ctx.check_wh(warehouse_id)
    rows = sheet(file)
    known = {plain_key(l): k for k, l in OPENING} | {plain_key(k): k for k, _ in OPENING}
    head = {n: known[plain_key(c)] for n, c in enumerate(rows[0] if rows else []) if plain_key(c) in known}
    if not {"sku", "qty", "unit_cost"} <= set(head.values()):
        fail("The first row must name the columns SKU, Quantity and Unit cost.")
    if len(rows) > 5001:
        fail("Load at most 5,000 products at a time.")
    prods = {p.sku.upper(): p for p in ctx.db.scalars(select(P).where(func.upper(P.sku).in_({str(r[n]).strip().upper() for r in rows[1:] for n, k in head.items() if k == "sku" and n < len(r)})))}
    bins = {c.upper(): i for i, c in ctx.db.execute(select(m.WarehouseLocation.id, m.WarehouseLocation.code).where(m.WarehouseLocation.warehouse_id == warehouse_id, m.WarehouseLocation.active))}
    moved = set(ctx.db.scalars(select(m.StockLedger.product_id).where(m.StockLedger.warehouse_id == warehouse_id, m.StockLedger.product_id.in_([p.id for p in prods.values()] or [0])).distinct()))
    A = m.StockAdjustment
    moved |= set(ctx.db.scalars(select(m.StockAdjustmentItem.product_id).join(A, A.id == m.StockAdjustmentItem.adjustment_id).where(A.warehouse_id == warehouse_id, A.kind == "opening", A.status == "pending_approval")))
    good, out, seen = [], [], set()
    for n, r in enumerate(rows[1:], 2):
        v = {k: (r[i] if i < len(r) else None) for i, k in head.items()}
        why = None
        try:
            p = prods.get(str(v.get("sku") or "").strip().upper())
            if not p or not p.active:
                fail("No active product has this SKU.")
            if p.id in moved:
                fail("This product already has stock movements here. Count it instead.")
            key = (p.id, str(v.get("bin") or ""), str(v.get("batch_no") or ""))
            if key in seen:
                fail("This product is listed twice.")
            q, c = (Decimal(str(v.get(k) or 0).replace(",", "")) for k in ("qty", "unit_cost"))
            if q <= 0 or c < 0 or v.get("unit_cost") in (None, ""):
                fail("The quantity must be more than 0 and the unit cost must be filled.")
            if p.track_serial or (p.track_batch and not v.get("batch_no")):
                fail("This product is tracked by serial number. Use a goods receipt." if p.track_serial else "Enter the batch.")
            loc = bins.get(str(v["bin"]).strip().upper()) if v.get("bin") else None
            if v.get("bin") and not loc:
                fail(f"There is no bin {v['bin']} here.")
            factor = stock.to_stock(ctx, p.id, Decimal(1), str(v["unit"]).strip() if v.get("unit") else None)
            good.append((p.id, r3(q * factor), c / factor, loc, str(v["batch_no"]).strip() if v.get("batch_no") else None, date.fromisoformat(day_of(v["expires_on"])) if v.get("expires_on") else None))
            seen.add(key)
        except HTTPException as e:
            why = e.detail["message"] if isinstance(e.detail, dict) else str(e.detail)
        except (ArithmeticError, ValueError):
            why = "The quantity or cost is not a number."
        out.append(dict(id=n, row=n, state="problem" if why else "new", note=why or "", about=" | ".join(str(c) for c in r if c not in (None, ""))[:160]))
    bad, open_ = sum(o["state"] == "problem" for o in out), None
    if save:
        if bad or not good:
            fail("Correct the wrong rows first. Nothing was saved.")
        open_ = f"/app/doc/adjustment/{adjustment_doc(ctx, warehouse_id, 'opening', f'Opening stock from {file.filename}'[:300], good).id}"
    return dict(saved=save, new=len(good), open=open_, already=0, problems=bad, columns=[dict(OPENING)[k] for k in head.values()], rows=sorted(out, key=lambda o: o["state"] == "new")[:500], message=f"{len(good)} product(s) wait for approval." if save else None)


@decision("adjustment")
def adjustment_decided(ctx, a, ok, reason):
    if not ok:
        set_status(ctx, a, "rejected", reason)
        if a.audit_id:
            set_status(ctx, ctx.db.get(m.StockAudit, a.audit_id), "review", f"Variance rejected: {reason}")
        return
    ref, net = ("adjustment", a.id, a.no), ZERO
    for i in sorted(a.items, key=lambda i: i.product_id):
        b = stock.batch(ctx, i.product_id, i.batch_no, None, i.expires_on) if i.qty > 0 else None
        v = stock.move(ctx, warehouse_id=a.warehouse_id, product_id=i.product_id, qty=i.qty, kind="opening" if a.kind == "opening" else "adjustment", ref=ref, key=f"adjust:{i.id}", unit_cost=i.unit_cost if i.qty > 0 else None, location_id=i.location_id, batch_id=b, reason=a.reason)
        net += v if i.qty > 0 else -v
        old = ctx.db.get(m.StockAdjustment, a.reverses_id) if a.reverses_id else None
        if old and old.kind == "damage":
            stock.move(ctx, warehouse_id=a.warehouse_id, product_id=i.product_id, qty=-i.qty, kind="adjustment", ref=ref, key=f"adjust-damaged:{i.id}", bucket="damaged", unit_cost=0, reason=a.reason)
        if a.kind == "damage":
            stock.move(ctx, warehouse_id=a.warehouse_id, product_id=i.product_id, qty=-i.qty, kind="adjustment", ref=ref, key=f"adjust-damaged:{i.id}", bucket="damaged", unit_cost=0, reason=a.reason)
    a.posted_at = now()
    set_status(ctx, a, "posted", reason)
    was = ctx.db.get(m.StockAdjustment, a.reverses_id).kind if a.reverses_id else a.kind
    other = "Opening balances" if was == "opening" else ADJ
    journal(ctx, ref, f"adjustment:{a.id}", [(INV, net, 0, None), (other, 0, net, None)] if net > 0 else [(other, -net, 0, None), (INV, 0, -net, None)], a.reason)
    if a.audit_id:
        set_status(ctx, ctx.db.get(m.StockAudit, a.audit_id), "closed", a.no)
    if any(i.qty > 0 for i in a.items):
        stock.allocate_backorders(ctx, a.warehouse_id, {i.product_id for i in a.items if i.qty > 0})


# ---------------------------------------------------------------- physical counts
@api.get("/counts")
def counts(q: ListQ = Depends(), ctx: Ctx = need("count.edit", "stock.view")):
    A, I = m.StockAudit, m.StockAuditItem

    def n(cond):
        return select(func.count()).where(I.audit_id == A.id, cond).correlate(A).scalar_subquery()
    return listing(ctx, q, "Stock counts", [C("id", "", A.id, show=False), C("no", "Count", A.no, "doc:count"), C("warehouse", "Warehouse", W.name), C("scope", "Covers", A.scope), C("assigned", "Counted by", User2.name, "person"), C("lines", "Products", n(true()), "qty"),
                   C("counted", "Counted", n(I.counted.is_not(None)), "qty"), C("off", "Different", n(and_(I.counted.is_not(None), I.counted != I.system_qty)), "qty"), C("round_no", "Round", A.round_no, "qty"), C("status", "Status", A.status, "status")],
                   J(A, (W, W.id == A.warehouse_id), (User2, User2.id == A.assigned_to)), [A.company_id == ctx.cid, *ctx.in_wh(A.warehouse_id)], [A.no, A.scope], {"status": A.status, "assigned_to": A.assigned_to}, A.created_at)


@api.post("/counts")
def create_count(warehouse_id: int = Body(), category_id: int | None = Body(None), assigned_to: int | None = Body(None), how_many: int | None = Body(None, ge=1, le=5000), ctx: Ctx = need("count.edit")):
    w = ctx.get(W, warehouse_id)
    ctx.check_wh(warehouse_id)
    if ctx.db.scalar(select(m.StockAudit.id).where(m.StockAudit.warehouse_id == warehouse_id, m.StockAudit.status.in_(("counting", "review", "approval")))):
        fail("A count is already open in this warehouse.", 409)
    q = select(B.product_id, B.on_hand).join(P, P.id == B.product_id).where(B.warehouse_id == warehouse_id, *([P.category_id == category_id] if category_id else []))
    if how_many:  # a cycle count: the products whose last count is the longest ago, or that were never counted
        last = select(func.max(m.StockAudit.created_at)).join(m.StockAuditItem, m.StockAuditItem.audit_id == m.StockAudit.id).where(m.StockAudit.warehouse_id == warehouse_id, m.StockAudit.status == "closed", m.StockAuditItem.product_id == B.product_id).correlate(B).scalar_subquery()
        q = q.order_by(last.nulls_first(), P.name).limit(how_many)
    rows = ctx.db.execute(q if how_many else q.order_by(P.name)).all()
    if not rows:
        fail("There is no stock record to count here.")
    cat = ctx.db.scalar(select(m.ProductCategory.name).where(m.ProductCategory.id == category_id)) if category_id else "All products"
    if how_many:
        cat = f"Cycle count of {len(rows)}, {cat}"
    a = m.StockAudit(company_id=ctx.cid, no=next_no(ctx, "SC"), warehouse_id=warehouse_id, assigned_to=assigned_to or ctx.uid, scope=cat, status="counting", items=[m.StockAuditItem(product_id=p, system_qty=q) for p, q in rows])
    ctx.db.add(a)
    set_status(ctx, a, "counting")
    if a.assigned_to != ctx.uid:
        notify(ctx, f"Count stock at {w.name}", cat, f"/app/doc/count/{a.id}", users=[a.assigned_to])
    return {"id": a.id, "open": f"/app/doc/count/{a.id}"}


class CountLine(BaseModel):
    id: int
    counted: Decimal | None = Field(None, ge=0)


@api.post("/counts/{id}/save")
def save_count(id: int, lines: list[CountLine] = Body(), finish: bool = Body(False), ctx: Ctx = need("count.edit")):
    """System stock is read when each count is saved, so sales during the count do not create false differences."""
    a = ctx.get(m.StockAudit, id, lock=True)
    ctx.check_wh(a.warehouse_id)
    expect(a, "counting")
    by = {i.id: i for i in a.items}
    live = dict(ctx.db.execute(select(B.product_id, B.on_hand).where(B.warehouse_id == a.warehouse_id)).all())
    for l in lines:
        i = by.get(l.id)
        if i and l.counted is not None:
            i.counted, i.system_qty = r3(l.counted), live.get(i.product_id, ZERO)
    if finish:
        if left := sum(1 for i in a.items if i.counted is None):
            fail(f"{left} product(s) still need a count. Enter 0 if there are none.")
        off = sum(1 for i in a.items if i.counted != i.system_qty)
        set_status(ctx, a, "review" if off else "closed", f"{off} difference(s)" if off else "Everything matches")
        if off:
            notify(ctx, f"Count variance on {a.no}", f"{ctx.db.scalar(select(W.name).where(W.id == a.warehouse_id))}: {off} product(s) differ. Give the reasons and ask for the correction.", f"/app/doc/count/{a.id}", "warn", perm="grn.approve", warehouse_id=a.warehouse_id)
    emit(ctx.db, ctx.cid, "count", id)
    return {"message": "Count finished." if finish else "Saved."}


@api.post("/counts/{id}/recount")
def recount(id: int, ctx: Ctx = need("adjust.edit")):
    a = ctx.get(m.StockAudit, id, lock=True)
    expect(a, "review")
    a.round_no += 1
    for i in a.items:
        if i.counted != i.system_qty:
            i.first_count, i.counted = i.counted, None
    set_status(ctx, a, "counting", f"Round {a.round_no}")
    return {"message": "Only the lines that differed need counting again."}


class CountReason(BaseModel):
    id: int
    reason: str | None = Field(None, max_length=300)


@api.post("/counts/{id}/adjust")
def count_adjust(id: int, reason: str | None = Body(None, max_length=300), lines: list[CountReason] = Body([]), ctx: Ctx = need("adjust.edit")):
    """Every difference needs a reason: its own, or the one given for all of them."""
    a = ctx.get(m.StockAudit, id, lock=True)
    expect(a, "review")
    if a.assigned_to == ctx.uid and not ctx.boss:
        fail("Someone other than the counter must ask for the correction.", 403)
    said = {l.id: (l.reason or "").strip() for l in lines}
    for i in a.items:
        if i.counted != i.system_qty:
            i.reason = said.get(i.id) or (reason or "").strip() or fail("Give a reason for every difference.")
    set_status(ctx, a, "approval")
    d = adjustment_doc(ctx, a.warehouse_id, "count", f"Differences found in {a.no}", [(i.product_id, i.counted - i.system_qty, None, None, None, None) for i in a.items if i.counted != i.system_qty], a.id)
    return {"id": d.id, "open": f"/app/doc/adjustment/{d.id}"}


# ---------------------------------------------------------------- reorder planning
@api.get("/reorder")
def reorder(warehouse_id: int | None = None, ctx: Ctx = need("reorder.manage", "stock.view", "pr.view")):
    return {"items": stock.suggestions(ctx, warehouse_id), "can": {"raise": ctx.can("reorder.manage", "pr.edit"), "rules": ctx.can("reorder.manage")}}


class ReorderIn(BaseModel):
    product_id: int
    warehouse_id: int
    min_stock: Decimal = Field(Decimal(0), ge=0)
    max_stock: Decimal = Field(ge=0)
    reorder_level: Decimal = Field(ge=0)
    safety_stock: Decimal = Field(Decimal(0), ge=0)
    reorder_qty: Decimal = Field(Decimal(0), ge=0)
    lead_days: int = Field(7, ge=0, le=365)
    preferred_supplier_id: int | None = None


@api.post("/reorder/rules")
def save_rule(d: ReorderIn, ctx: Ctx = need("reorder.manage")):
    if d.max_stock < d.reorder_level:
        fail("Maximum stock must be at least the reorder level.")
    ctx.get(W, d.warehouse_id)
    if d.preferred_supplier_id:
        ctx.get(m.Supplier, d.preferred_supplier_id)
    X = m.ReorderRule
    r = ctx.db.scalar(select(X).where(X.product_id == d.product_id, X.warehouse_id == d.warehouse_id)) or X(company_id=ctx.cid)
    for k, v in d.model_dump().items():
        setattr(r, k, v)
    r.active = True
    ctx.db.add(r)
    emit(ctx.db, ctx.cid, "stock", d.product_id)
    return {"ok": True}


# ---------------------------------------------------------------- tasks
class TaskIn(BaseModel):
    kind: Literal["receive", "putaway", "pick", "pack", "dispatch", "count", "transfer", "other"] = "other"
    title: str = Field(min_length=3, max_length=300)
    warehouse_id: int
    assigned_to: int
    due_at: str | None = None
    priority: Literal["low", "medium", "high"] = "medium"


@api.get("/tasks")
def tasks(q: ListQ = Depends(), ctx: Ctx = need("stock.view", "pick.do")):
    T = m.WarehouseTask
    return listing(ctx, q, "Warehouse tasks", [C("id", "", T.id, show=False), C("title", "Task", T.title), C("kind", "Type", T.kind, "status"), C("warehouse", "Warehouse", W.name), C("assigned", "Assigned to", User2.name, "person"), C("assigned_to", "", T.assigned_to, show=False), C("due_at", "Due", T.due_at, "datetime"),
                   C("priority", "Priority", T.priority, "status"), C("done_at", "Done", T.done_at, "datetime"), C("status", "Status", T.status, "status")], J(T, (W, W.id == T.warehouse_id), (User2, User2.id == T.assigned_to)),
                   [T.company_id == ctx.cid, *ctx.in_wh(T.warehouse_id), *([] if ctx.can("task.manage") else [T.assigned_to == ctx.uid])], [T.title], {"status": T.status, "assigned_to": T.assigned_to, "warehouse_id": T.warehouse_id}, T.created_at)


@api.post("/tasks")
def create_task(d: TaskIn, ctx: Ctx = need("task.manage")):
    from datetime import datetime
    ctx.get(W, d.warehouse_id)
    ctx.check_wh(d.warehouse_id)
    pr = ctx.db.scalar(select(m.EmployeeProfile).where(m.EmployeeProfile.company_id == ctx.cid, m.EmployeeProfile.user_id == d.assigned_to, m.EmployeeProfile.active))
    if not pr or (pr.warehouse_ids and d.warehouse_id not in pr.warehouse_ids):
        fail("Choose someone who works in this warehouse.")
    data = d.model_dump(exclude={"due_at"})
    ctx.db.add(m.WarehouseTask(company_id=ctx.cid, status="open", due_at=datetime.fromisoformat(d.due_at).astimezone() if d.due_at else None, **data))
    notify(ctx, f"New task: {d.title}", "", "/app/warehouse", users=[d.assigned_to])
    emit(ctx.db, ctx.cid, "task")
    return {"ok": True}


@api.post("/tasks/{id}/done")
def finish_task(id: int, ctx: Ctx = need("stock.view", "pick.do")):
    t = ctx.get(m.WarehouseTask, id, lock=True)
    if t.assigned_to != ctx.uid and not ctx.can("task.manage"):
        fail("This task belongs to someone else.", 403)
    expect(t, "open")
    t.status, t.done_at, t.done_by = "done", now(), ctx.uid
    emit(ctx.db, ctx.cid, "task", id)
    return {"ok": True}
