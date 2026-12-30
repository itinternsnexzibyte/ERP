"""Dashboard D7 of the specification, for store and warehouse staff. Each block names the module it reads:
M06 orders, M08 receipts, M10 stock, M13 invoice, IRN and e-way bill."""
from datetime import date, timedelta

from fastapi import APIRouter, Body
from sqlalchemy import and_, func, or_, select

from . import models as m, stock
from .core import Ctx, build_ctx, expect, fail, need, now, notify, set_status
from .dash_api import rows
from .inventory_api import gate
from .sales_desk import waiting_lines

api = APIRouter(tags=["Inventory dashboard"])
P, W, B, T, X, Z, U, O, K, G = m.Product, m.Warehouse, m.StockBalance, m.StockLedger, m.StockLot, m.WarehouseLocation, m.ProductUnit, m.SalesOrder, m.Customer, m.GoodsReceipt
PK, PA = m.PickingTask, m.PackingRecord
FREE = B.on_hand - B.reserved - B.blocked
A = "/app/inventory"
floor = need("inventory.dashboard", "grn.edit", "pick.do", "dispatch.do")


def tot(c):
    return func.coalesce(func.sum(c), 0)


# ---------------------------------------------------------------- stock by location (M10)
def by_warehouse(ctx):
    PO, PI = m.PurchaseOrder, m.PurchaseOrderItem
    come = dict(ctx.db.execute(select(PO.warehouse_id, tot(func.greatest(PI.qty - PI.received, 0))).join(PO, PO.id == PI.po_id).where(PO.company_id == ctx.cid, PO.status.in_(("sent", "clarification", "confirmed", "partially_received"))).group_by(PO.warehouse_id)).all())
    held = {x.warehouse_id: x for x in ctx.db.execute(select(B.warehouse_id, tot(B.on_hand).label("hand"), tot(B.reserved).label("reserved"), tot(FREE).label("free")).where(B.company_id == ctx.cid).group_by(B.warehouse_id))}
    return [dict(id=i, label=name, hand=h.hand if (h := held.get(i)) else 0, reserved=h.reserved if h else 0, incoming=come.get(i, 0), free=h.free if h else 0, link=f"{A}/stock?warehouse_id={i}")
            for i, name in ctx.db.execute(select(W.id, W.name).where(W.company_id == ctx.cid, W.active, *ctx.in_wh(W.id)).order_by(W.name))]


def by_place(ctx):
    houses = by_warehouse(ctx)
    line = lambda name, xs, link: dict(id=name, label=name, link=link, **{k: sum(x[k] for x in xs) for k in ("hand", "reserved", "incoming", "free")})
    companies = [line(ctx.company.name, houses, f"{A}/stock")]
    E, C, was = m.EmployeeProfile, m.Company, dict(ctx.db.info)
    for cid, name in ctx.db.execute(select(C.id, C.name).join(E, E.company_id == C.id).where(E.user_id == ctx.uid, E.active, C.active, C.id != ctx.cid).order_by(C.name)).all():
        there = build_ctx(ctx.db, ctx.uid, cid)
        if there.can("stock.view"):
            companies.append(line(name, by_warehouse(there), None))  # to open its records, change the company first
    ctx.db.info.update(was)
    bins = rows(ctx.db, select(X.warehouse_id, X.location_id, W.name.label("warehouse"), Z.code, tot(X.qty).label("hand")).join(W, W.id == X.warehouse_id).outerjoin(Z, Z.id == X.location_id)
                .where(X.company_id == ctx.cid, X.qty > 0, *ctx.in_wh(X.warehouse_id)).group_by(X.warehouse_id, X.location_id, W.name, Z.code).order_by(W.name, Z.code.nulls_first()).limit(200))
    PO, PI = m.PurchaseOrder, m.PurchaseOrderItem
    come = dict(ctx.db.execute(select(U.code, tot(func.greatest(PI.qty - PI.received, 0))).join(P, P.id == PI.product_id).join(U, U.id == P.unit_id).join(PO, PO.id == PI.po_id).where(PO.company_id == ctx.cid, PO.status.in_(("sent", "clarification", "confirmed", "partially_received")), *ctx.in_wh(PO.warehouse_id)).group_by(U.code)).all())
    units = rows(ctx.db, select(U.code.label("label"), tot(B.on_hand).label("hand"), tot(B.reserved).label("reserved"), tot(FREE).label("free")).select_from(B).join(P, P.id == B.product_id).join(U, U.id == P.unit_id).where(B.company_id == ctx.cid, *ctx.in_wh(B.warehouse_id)).group_by(U.code).order_by(U.code))
    return dict(company=companies, warehouse=houses, unit=[x | {"id": x["label"], "incoming": come.get(x["label"], 0), "link": f"{A}/stock"} for x in units],
                bin=[dict(id=f"{x['warehouse_id']}-{x['location_id']}", label=f"{x['warehouse']}, {x['code'] or 'not placed yet'}", hand=x["hand"], reserved=None, incoming=None, free=None, link=f"{A}/stock?warehouse_id={x['warehouse_id']}") for x in bins])


def totals(ctx):
    """The figures at the top. Value is the weighted average cost that Accounts uses."""
    n = ctx.db.execute(select(func.count(func.distinct(B.product_id)).filter(B.on_hand > 0), tot(B.on_hand), tot(FREE), tot(B.reserved), tot(B.value)).where(B.company_id == ctx.cid, *ctx.in_wh(B.warehouse_id))).one()
    out = [("skus", "Products in stock", n[0], "qty", f"{A}/stock?held=1"), ("hand", "On hand", n[1], "qty", f"{A}/stock?held=1"), ("free", "Available", n[2], "qty", f"{A}/stock"), ("reserved", "Reserved", n[3], "qty", f"{A}/reservations?status=active"),
           ("incoming", "Incoming", sum(x["incoming"] for x in by_warehouse(ctx)), "qty", f"{A}/receive")]
    if ctx.can("stock.cost"):
        out.insert(2, ("value", "Stock value", n[4], "money", "/app/reports?key=stock_valuation" if ctx.can("report.inventory") else f"{A}/stock"))
    return [dict(zip(("key", "label", "value", "kind", "link"), x)) for x in out]


# ---------------------------------------------------------------- receipts and put-away (M10, M08)
def receipts(ctx, limit=5):
    S = m.Supplier
    open_ = [G.company_id == ctx.cid, G.status.in_(("draft", "inspected", "approved")), *ctx.in_wh(G.warehouse_id)]
    loose = [X.company_id == ctx.cid, X.location_id.is_(None), X.qty > 0, X.warehouse_id.in_(select(Z.warehouse_id).where(Z.kind == "bin", Z.active)), *ctx.in_wh(X.warehouse_id)]
    place = rows(ctx.db, select(X.product_id, X.warehouse_id, P.name, P.sku, W.name.label("warehouse"), tot(X.qty).label("qty")).join(P, P.id == X.product_id).join(W, W.id == X.warehouse_id).where(*loose).group_by(X.product_id, X.warehouse_id, P.name, P.sku, W.name).order_by(tot(X.qty).desc()).limit(200))
    bins = {}
    for i, wh, code in ctx.db.execute(select(Z.id, Z.warehouse_id, Z.code).where(Z.warehouse_id.in_({x["warehouse_id"] for x in place} or {0}), Z.kind == "bin", Z.active).order_by(Z.code)):
        bins.setdefault(wh, []).append(dict(value=i, label=code))
    return dict(open=ctx.db.scalar(select(func.count()).select_from(G).where(*open_)), loose=len(place), units=sum(x["qty"] for x in place), bins=bins, place=place[:limit],
                rows=[x | {"link": f"/app/doc/grn/{x['id']}"} for x in rows(ctx.db, select(G.id, G.no, G.received_on, G.status, S.name.label("supplier")).join(S, S.id == G.supplier_id).where(*open_).order_by(G.id).limit(limit))])


# ---------------------------------------------------------------- picking and the dispatch gate (M06, M13)
def to_pick(ctx, limit=200):
    H = m.StockReservation
    return [x | {"link": f"/app/doc/order/{x['id']}"} for x in rows(ctx.db, select(O.id, O.no, K.name.label("customer"), O.deliver_by, O.status, tot(H.qty - H.picked).label("qty")).join(K, K.id == O.customer_id).join(H, and_(H.order_id == O.id, H.status == "active", H.qty > H.picked))
                                                                    .where(O.company_id == ctx.cid, O.status.in_(stock.OPEN_ORDER), *ctx.in_wh(O.warehouse_id)).group_by(O.id, K.name).order_by(O.deliver_by.nulls_last(), O.id).limit(limit))]


def at_gate(ctx):
    """Packed orders with the three papers they need: the tax invoice, its IRN and the e-way bill."""
    H, out, limit = m.StatusHistory, [], float(ctx.setting("eway_limit") or 0)
    for k, no, customer, due in ctx.db.execute(select(PA, O.no, K.name, O.deliver_by).join(O, O.id == PA.order_id).join(K, K.id == O.customer_id).where(PA.company_id == ctx.cid, PA.status.in_(("packed", "held")), *ctx.in_wh(PA.warehouse_id)).order_by(O.deliver_by.nulls_last(), PA.id).limit(200)).all():
        inv, why = gate(ctx, k)
        need_eway = bool(limit and inv and inv.total >= limit)
        held = ctx.db.scalar(select(H.note).where(H.doc_type == "pack", H.doc_id == k.id, H.to_status == "held").order_by(H.id.desc()).limit(1)) if k.status == "held" else None
        out.append(dict(id=k.id, no=k.no, order=no, customer=customer, deliver_by=due, packages=k.packages, invoice=inv.no if inv else None, invoice_id=inv.id if inv else None,
                        irn=(inv and inv.irn) or ("missing" if ctx.setting("einvoice") else "not_needed"), eway=(inv and inv.eway_no) or ("missing" if need_eway else "not_known" if limit and not inv else "not_needed"),
                        held=k.status == "held", state="on_hold" if k.status == "held" else "blocked" if why else "ready", why=([f"On hold: {str(held or '').rstrip('.')}."] if k.status == "held" else []) + why, link=f"/app/doc/pack/{k.id}"))
    return out


@api.get("/warehouse/gate")
def gate_list(ctx: Ctx = floor):
    return {"items": at_gate(ctx), "can": {"dispatch": ctx.can("dispatch.do")}}


@api.get("/warehouse/pick")
def pick_list(ctx: Ctx = floor):
    who = m.User.name.label("who")
    tasks = rows(ctx.db, select(PK.id, PK.no, O.no.label("order"), K.name.label("customer"), O.deliver_by, PK.status, who).join(O, O.id == PK.order_id).join(K, K.id == O.customer_id).outerjoin(m.User, m.User.id == PK.assigned_to).where(PK.company_id == ctx.cid, PK.status.in_(("open", "picked")), *ctx.in_wh(PK.warehouse_id)).order_by(PK.id))
    return {"orders": to_pick(ctx), "tasks": [x | {"link": f"/app/doc/pick/{x['id']}"} for x in tasks], "can": {"pick": ctx.can("pick.do")}}


@api.get("/warehouse/receive")
def receive_list(ctx: Ctx = floor):
    return receipts(ctx, 200) | {"can": {"receive": ctx.can("grn.edit")}}


@api.post("/packs/{id}/hold")
def hold(id: int, reason: str = Body(min_length=3, embed=True), ctx: Ctx = need("dispatch.do")):
    k = ctx.get(PA, id, lock=True)
    ctx.check_wh(k.warehouse_id)
    expect(k, "packed")
    set_status(ctx, k, "held", reason)
    notify(ctx, f"Dispatch blocked: {k.no}", f"On hold: {reason}", f"/app/doc/pack/{k.id}", "bad", perm="dispatch.do", warehouse_id=k.warehouse_id)
    return {"message": f"{k.no} is on hold."}


@api.post("/packs/{id}/release")
def release(id: int, ctx: Ctx = need("dispatch.do")):
    k = ctx.get(PA, id, lock=True)
    ctx.check_wh(k.warehouse_id)
    expect(k, "held")
    set_status(ctx, k, "packed", "Released")
    return {"message": f"{k.no} may go once its papers are complete."}


# ---------------------------------------------------------------- transfers, adjustments, counts (M10)
def moves(ctx):
    Y, J, W2 = m.StockTransfer, m.StockAdjustment, W.__table__.alias("w2")
    way = [Y.company_id == ctx.cid, Y.status.in_(("pending_approval", "approved", "in_transit", "partially_received")), *ctx.in_wh(Y.from_warehouse_id, Y.to_warehouse_id)]
    ask = [J.company_id == ctx.cid, J.status == "pending_approval", *ctx.in_wh(J.warehouse_id)]
    count = lambda M, w: ctx.db.scalar(select(func.count()).select_from(M).where(*w))
    a = rows(ctx.db, select(Y.id, Y.no, (W.name + " to " + W2.c.name).label("what"), Y.status).join(W, W.id == Y.from_warehouse_id).join(W2, W2.c.id == Y.to_warehouse_id).where(*way).order_by(Y.status != "pending_approval", Y.id).limit(4))
    b = rows(ctx.db, select(J.id, J.no, J.reason.label("what"), J.kind, J.status).where(*ask).order_by(J.id).limit(4))
    return dict(transfers=count(Y, way), adjustments=count(J, ask), rows=[*(x | {"link": f"/app/doc/adjustment/{x['id']}"} for x in b), *(x | {"link": f"/app/doc/transfer/{x['id']}"} for x in a)][:6])


def counts(ctx):
    Y, I = m.StockAudit, m.StockAuditItem
    off = select(func.count()).where(I.audit_id == Y.id, I.counted.is_not(None), I.counted != I.system_qty).correlate(Y).scalar_subquery()
    all_, done = select(func.count()).where(I.audit_id == Y.id).correlate(Y).scalar_subquery(), select(func.count()).where(I.audit_id == Y.id, I.counted.is_not(None)).correlate(Y).scalar_subquery()
    found = rows(ctx.db, select(Y.id, Y.no, Y.status, W.name.label("warehouse"), m.User.name.label("who"), off.label("off"), all_.label("lines"), done.label("done")).join(W, W.id == Y.warehouse_id).outerjoin(m.User, m.User.id == Y.assigned_to)
                 .where(Y.company_id == ctx.cid, Y.status.in_(("counting", "review", "approval")), *ctx.in_wh(Y.warehouse_id)).order_by(Y.id))
    see = ctx.can("adjust.edit", "grn.approve")  # whoever counts must not see the difference before the count is finished
    for x in found:
        x.update(off=x["off"] if see and x["status"] != "counting" else None, link=f"/app/doc/count/{x['id']}")
    return dict(open=sum(x["status"] == "counting" for x in found), off=sum(x["status"] == "review" for x in found), approve=sum(x["status"] == "approval" for x in found), rows=found[:5])


# ---------------------------------------------------------------- stock health (M10)
HEALTH = {"low": "Low stock", "out": "Out of stock", "reorder": "To reorder", "negative": "Negative stock", "slow": "Slow moving", "still": "Never moved", "old": "Older than 90 days", "excess": "More than the maximum", "fast": "Moving fastest"}


def health(ctx, kind, limit=500, warehouse_id=None, category_id=None, brand=None, q_=None):
    """Every limit is one the company already set: reorder rules per product, and the slow-moving days in Settings."""
    H, t = m.ReorderRule, now()
    since = t - timedelta(days=int(ctx.setting("slow_days")))
    if kind not in HEALTH:
        fail("Not found", 404)
    pick = [B.company_id == ctx.cid, P.active, *ctx.in_wh(B.warehouse_id), *([B.warehouse_id == warehouse_id] if warehouse_id else []), *([P.category_id == category_id] if category_id else []), *([P.brand == brand] if brand else []), *([or_(P.name.ilike(f"%{q_}%"), P.sku.ilike(f"%{q_}%"))] if q_ else [])]
    if kind == "reorder":
        want = {(x["product_id"], x["warehouse_id"]): x for x in stock.suggestions(ctx, warehouse_id) if x["suggested"] > 0}
        if limit is None and not (category_id or brand or q_):
            return len(want)
        ok = {i for i in ctx.db.scalars(select(P.id).where(P.id.in_([k[0] for k in want] or [0]), *([P.category_id == category_id] if category_id else []), *([P.brand == brand] if brand else []), *([or_(P.name.ilike(f"%{q_}%"), P.sku.ilike(f"%{q_}%"))] if q_ else [])))}
        out = [dict(id=x["rule_id"], product_id=x["product_id"], sku=x["sku"], name=x["name"], warehouse=x["warehouse"], on_hand=None, free=x["free"], incoming=x["incoming"], suggested=x["suggested"], supplier=x["supplier"], link=f"{A}/reorder") for x in want.values() if x["product_id"] in ok]
        return len(out) if limit is None else out[:limit]
    # one pass over the ledger for all products, instead of one look for each
    seen = select(T.product_id, T.warehouse_id, func.max(T.at).filter(T.kind == "dispatch").label("out"), func.min(T.at).filter(T.bucket == "good").label("first"), func.sum(T.qty).filter(T.bucket == "good", T.qty > 0, T.kind != "putaway", T.at > t - timedelta(days=90)).label("fresh"),
                  func.sum(-T.qty).filter(T.kind == "dispatch", T.bucket == "good", T.at > since).label("sent")).where(T.company_id == ctx.cid).group_by(T.product_id, T.warehouse_id).subquery()
    L = seen.c
    test = {"low": FREE <= H.reorder_level, "out": and_(FREE <= 0, or_(H.id.is_not(None), L.first.is_not(None))), "negative": or_(B.on_hand < 0, FREE < 0), "slow": and_(B.on_hand > 0, L.out < since), "still": and_(B.on_hand > 0, L.out.is_(None), L.first < since),
            "old": B.on_hand > func.coalesce(L.fresh, 0), "excess": and_(H.max_stock > 0, B.on_hand > H.max_stock), "fast": L.sent > 0}[kind]
    q = select(B.id, P.id.label("product_id"), P.sku, P.name, W.name.label("warehouse"), B.on_hand, FREE.label("free"), H.reorder_level, H.max_stock, L.out.label("last_out"), L.first.label("first_in"), (B.on_hand - func.coalesce(L.fresh, 0)).label("old"), func.coalesce(L.sent, 0).label("sent")).select_from(B).join(P, P.id == B.product_id).join(W, W.id == B.warehouse_id).outerjoin(H, and_(H.product_id == B.product_id, H.warehouse_id == B.warehouse_id, H.active)).outerjoin(seen, and_(L.product_id == B.product_id, L.warehouse_id == B.warehouse_id)).where(*pick, test)
    if limit is None:
        return ctx.db.scalar(select(func.count()).select_from(q.subquery()))
    return [x | {"link": f"{A}/products/{x['product_id']}"} for x in rows(ctx.db, q.order_by(*([L.sent.desc()] if kind == "fast" else []), P.name, W.name).limit(limit))]


@api.get("/warehouse/health")
def health_report(kind: str = "low", warehouse_id: int | None = None, category_id: int | None = None, brand: str | None = None, q: str | None = None, ctx: Ctx = floor):
    brands = ctx.db.scalars(select(P.brand).join(B, B.product_id == P.id).where(B.company_id == ctx.cid, P.brand.is_not(None), P.brand != "").distinct().order_by(P.brand).limit(200)).all()
    return {"items": health(ctx, kind, 500, warehouse_id, category_id, brand, q), "kinds": [dict(key=k, label=v) for k, v in HEALTH.items()], "brands": brands, "days": int(ctx.setting("slow_days"))}


def gate_shut(ctx):
    """Called by the regular check: a packed order that may not leave says which paper is missing."""
    for x in at_gate(ctx):
        if x["state"] == "blocked":
            notify(ctx, f"Dispatch blocked: {x['no']}", f"{x['customer']}, {x['order']}. {' '.join(x['why'])}", x["link"], "bad", perm="dispatch.do", dedupe=f"gate:{x['id']}:{'|'.join(x['why'])}"[:120])


def below_zero(ctx):
    """Called by the regular check. The system refuses to go below zero, so this rings only when something is wrong."""
    for x in health(ctx, "negative", 50):
        notify(ctx, f"Negative stock: {x['name']}", f"{x['warehouse']}: {x['on_hand'].normalize():f} on hand, {x['free'].normalize():f} free. Count it.", x["link"], "bad", perm="inventory.dashboard", dedupe=f"negative:{x['id']}:{date.today()}")


# ---------------------------------------------------------------- backorders (M06)
def backorders(ctx):
    keep = ("id", "order_id", "no", "customer", "product", "product_id", "missing", "deliver_by", "link", "qty", "incoming", "due", "request", "purchase", "confirmed_at")
    wait = [x for x in waiting_lines(ctx) if ctx.profile.warehouse_ids in (None, []) or x["warehouse_id"] in ctx.profile.warehouse_ids]
    free = {(p, w): f for p, w, f in ctx.db.execute(select(B.product_id, B.warehouse_id, FREE).where(B.company_id == ctx.cid, B.product_id.in_({x["product_id"] for x in wait} or {0})))}
    out = []
    for x in wait:
        f = free.get((x["product_id"], x["warehouse_id"]), 0)
        out.append({k: x[k] for k in keep} | {"free": f, "status": "can_allocate" if f > 0 else "on_order" if x["purchase"] else "requested" if x["request"] else "waiting"})
    return out


@api.get("/warehouse/backorders")
def backorder_list(ctx: Ctx = floor):
    return {"items": backorders(ctx), "can": {"allocate": ctx.can("reserve.manage")}}


@api.get("/dashboards/inventory")
def inventory(ctx: Ctx = floor):
    pick, gates, wait = to_pick(ctx), at_gate(ctx), backorders(ctx)
    return dict(totals=totals(ctx), places=by_place(ctx), receipts=receipts(ctx), dispatch=dict(orders=len(pick), ready=sum(x["state"] == "ready" for x in gates), stopped=sum(x["state"] != "ready" for x in gates), pick=pick[:3], gate=gates[:4]),
                moves=moves(ctx), counts=counts(ctx), health=[dict(key=k, label=v, value=health(ctx, k, None), link=f"{A}/health?kind={k}") for k, v in HEALTH.items()],
                backorders=dict(count=len(wait), rows=wait[:4]), can=dict(receive=ctx.can("grn.edit"), allocate=ctx.can("reserve.manage")))
