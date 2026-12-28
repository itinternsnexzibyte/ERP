"""Dashboards. Every number is a query over posted records, and every card links to the records behind it."""
from datetime import date, datetime, timedelta

from fastapi import APIRouter
from sqlalchemy import and_, case, func, or_, select

from . import models as m, stock
from .core import Ctx, ZERO, may_decide, need, now
from .ledger import OWED
from .purchase_api import performance
from .sales_api import targets

api = APIRouter(prefix="/dashboards", tags=["Dashboards"])
L, K, Q, O, I, A, V = m.Lead, m.Customer, m.Quotation, m.SalesOrder, m.SalesInvoice, m.Activity, m.FieldVisit
PO, POI, PR, SI, S, G, GI = m.PurchaseOrder, m.PurchaseOrderItem, m.PurchaseRequisition, m.SupplierInvoice, m.Supplier, m.GoodsReceipt, m.GoodsReceiptItem
P, W, B, T = m.Product, m.Warehouse, m.StockBalance, m.StockLedger
BILLED = ("posted", "part_paid", "paid")


def inr(v):
    """Whole rupees with Indian digit grouping: 1234567 becomes 12,34,567."""
    head, tail = divmod(abs(int(v or 0)), 1000)
    if not head:
        return ("-" if (v or 0) < 0 else "") + str(tail)
    parts = [f"{tail:03d}"]
    while head:
        head, two = divmod(head, 100)
        parts.append(f"{two:02d}" if head else str(two))
    return ("-" if v < 0 else "") + ",".join(reversed(parts))


def span(period):
    """Start and end of the period, and of the one before it for comparison."""
    t = date.today()
    if period == "today":
        a, b = t, t - timedelta(days=1)
    elif period == "week":
        a = t - timedelta(days=t.weekday())
        b = a - timedelta(days=7)
    elif period == "quarter":
        a = date(t.year, (t.month - 1) // 3 * 3 + 1, 1)
        b = date(a.year - (a.month == 1), 10 if a.month == 1 else a.month - 3, 1)
    elif period == "year":
        a = date(t.year if t.month >= 4 else t.year - 1, 4, 1)
        b = date(a.year - 1, 4, 1)
    else:
        a = t.replace(day=1)
        b = (a - timedelta(days=1)).replace(day=1)
    return a, t, b, min(b + (t - a), a - timedelta(days=1))


def kpi(key, label, value, link, icon, kind="number", tone=None, before=None, hint=None):
    delta = round(float((value - before) / before * 100), 1) if before else None
    return dict(key=key, label=label, value=value, link=link, icon=icon, kind=kind, tone=tone, delta=delta, hint=hint)


def rows(db, stmt):
    return [dict(r._mapping) for r in db.execute(stmt)]


def one(db, *cols, where=(), frm=None):
    q = select(*cols).where(*where)
    return db.execute(q.select_from(frm) if frm is not None else q).one()


def n(cond=None):
    return func.count().filter(cond) if cond is not None else func.count()


def total(col, cond=None):
    f = func.sum(col)
    return func.coalesce(f.filter(cond) if cond is not None else f, 0)


def monthly(db, col, value, where, months=12):
    start = (date.today().replace(day=1) - timedelta(days=31 * (months - 1))).replace(day=1)
    k = func.to_char(col, "YYYY-MM")
    got = dict(db.execute(select(k, func.sum(value)).where(*where, col >= start).group_by(k)).all())
    out, y, mo = [], start.year, start.month
    while (y, mo) <= (date.today().year, date.today().month):
        key = f"{y}-{mo:02d}"
        out.append(dict(label=key, value=got.get(key, 0)))
        y, mo = (y + 1, 1) if mo == 12 else (y, mo + 1)
    return out


def rng(a, b):
    return f"&from={a}&to={b}"


# ---------------------------------------------------------------- sales
def sales_kpis(ctx, a, b, pa, pb, own):
    """own(column) gives the ownership filter for this user."""
    db, C, r = ctx.db, ctx.cid, rng(a, b)
    lead_in = func.date(L.created_at)
    leads, before, qual, conv, conv0, lost, cold = one(db, n(lead_in.between(a, b)), n(lead_in.between(pa, pb)), n(and_(lead_in.between(a, b), L.status.in_(("qualified", "proposal", "negotiation", "won")))), n(func.date(L.converted_at).between(a, b)), n(func.date(L.converted_at).between(pa, pb)),
                                                       n(and_(lead_in.between(a, b), L.status == "lost")), n(L.status.in_(("new", "assigned"))), where=[L.company_id == C, *own(L.owner_id, L.created_by)], frm=L)
    sale, sale0 = one(db, total(I.subtotal, I.invoice_on.between(a, b)), total(I.subtotal, I.invoice_on.between(pa, pb)), where=[I.company_id == C, *own(I.owner_id)])
    orders, orders0, openv = one(db, n(func.date(O.confirmed_at).between(a, b)), n(func.date(O.confirmed_at).between(pa, pb)), total(O.total, O.status.in_(stock.OPEN_ORDER)), where=[O.company_id == C, O.status != "cancelled", *own(O.owner_id)], frm=O)
    quotes = db.scalar(select(func.count()).select_from(Q).where(Q.company_id == C, Q.status.in_(("draft", "pending_approval", "approved", "sent")), *own(Q.owner_id)))
    due, late = one(db, n(func.date(A.due_at) <= date.today()), n(A.due_at < now()), where=[A.company_id == C, A.status == "open", *own(A.owner_id)], frm=A)
    owed, over = one(db, total(OWED), total(OWED, I.due_on < date.today()), where=[I.company_id == C, OWED > 0, *own(I.owner_id)])
    cust = db.scalar(select(func.count()).select_from(K).where(K.company_id == C, K.active, *own(K.owner_id, K.created_by)))
    return [kpi("sales", "Sales invoiced", sale, "/app/accounts/invoices?x=1" + r if ctx.can("accounts.view") else "/app/sales/invoices?x=1" + r, "indian-rupee", "money", before=sale0, hint="Before tax"), kpi("orders", "Orders confirmed", orders, f"/app/sales/orders?confirmed_from={a}&confirmed_to={b}", "shopping-cart", before=orders0),
            kpi("open", "Open order value", openv, "/app/sales/orders?open=1", "package", "money"), kpi("leads", "Leads received", leads, "/app/sales/leads?x=1" + r, "user-plus", before=before), kpi("untouched", "Not yet contacted", cold, "/app/sales/leads?status=new,assigned", "phone-missed", tone="warn" if cold else None),
            kpi("qualified", "Qualified leads", qual, "/app/sales/leads?status=qualified,proposal,negotiation,won" + r, "badge-check"), kpi("converted", "Leads converted", conv, f"/app/sales/leads?converted_from={a}&converted_to={b}", "repeat", before=conv0), kpi("lost", "Leads lost", lost, "/app/sales/leads?status=lost" + r, "user-x"),
            kpi("customers", "Active customers", cust, "/app/sales/customers?active=1", "users"), kpi("quotes", "Quotations waiting", quotes, "/app/sales/quotations?status=draft,pending_approval,approved,sent", "file-text"),
            kpi("due", "Follow-ups due", due, "/app/sales/followups?today=1", "bell-ring", tone="bad" if late else None, hint=f"{late} overdue" if late else None), kpi("owed", "To collect", owed, "/app/sales/collections", "wallet", "money", tone="bad" if over else None, hint=f"₹{inr(over)} overdue" if over else None)]


def funnel(ctx, own):
    order = ["new", "contacted", "qualified", "proposal", "negotiation", "won"]
    got = dict(ctx.db.execute(select(L.status, func.count()).where(L.company_id == ctx.cid, *own(L.owner_id, L.created_by)).group_by(L.status)).all())
    got["new"] = got.get("new", 0) + got.get("assigned", 0)
    # each step counts every lead that reached it or went further
    return [dict(label=s, value=sum(got.get(x, 0) for x in order[i:]), link=f"/app/sales/leads?status={s if s != 'new' else 'new,assigned'}") for i, s in enumerate(order)]


@api.get("/sales")
def sales(period: str = "month", ctx: Ctx = need("sales.dashboard")):
    db, C, (a, b, pa, pb) = ctx.db, ctx.cid, span(period)
    own = ctx.mine
    II, U, H = m.SalesInvoiceItem, m.User, m.StatusHistory
    sold = [I.company_id == C, I.invoice_on.between(a, b), *own(I.owner_id)]
    src = rows(db, select(func.coalesce(m.LeadSource.name, "Not set").label("label"), func.count().label("value")).select_from(L).outerjoin(m.LeadSource, m.LeadSource.id == L.source_id).where(L.company_id == C, *own(L.owner_id, L.created_by)).group_by("label").order_by(func.count().desc()).limit(8))
    people = rows(db, select(U.id, U.name.label("label"), func.sum(I.subtotal).label("value"), func.count(I.id).label("count")).join(U, U.id == I.owner_id).where(*sold).group_by(U.id, U.name).order_by(func.sum(I.subtotal).desc()).limit(8))
    prods = rows(db, select(P.name.label("label"), func.sum(II.amount).label("value")).join(I, I.id == II.invoice_id).join(P, P.id == II.product_id).where(*sold).group_by(P.name).order_by(func.sum(II.amount).desc()).limit(7))
    custs = rows(db, select(K.id, K.name.label("label"), func.sum(I.subtotal).label("value")).join(K, K.id == I.customer_id).where(*sold).group_by(K.id, K.name).order_by(func.sum(I.subtotal).desc()).limit(7))
    wait = rows(db, select(Q.id, Q.no, K.name.label("customer"), Q.total, Q.valid_until, Q.status).join(K, K.id == Q.customer_id).where(Q.company_id == C, Q.status.in_(("pending_approval", "approved", "sent")), *own(Q.owner_id)).order_by(Q.valid_until).limit(6))
    last = rows(db, select(O.id, O.no, K.name.label("customer"), O.total, O.status, O.order_on).join(K, K.id == O.customer_id).where(O.company_id == C, *own(O.owner_id)).order_by(O.id.desc()).limit(6))
    feed = rows(db, select(H.at, H.doc_type, H.doc_id, H.to_status, H.note, U.name.label("by")).join(U, U.id == H.user_id).where(H.company_id == C, H.doc_type.in_(("lead", "quotation", "order", "visit", "opportunity")), *(own(H.user_id))).order_by(H.id.desc()).limit(14))
    late = rows(db, select(A.id, A.subject, A.kind, A.due_at, U.name.label("owner")).join(U, U.id == A.owner_id).where(A.company_id == C, A.status == "open", A.due_at < now(), *own(A.owner_id)).order_by(A.due_at).limit(6))
    return {"from": a, "to": b, "kpis": sales_kpis(ctx, a, b, pa, pb, own), "trend": monthly(db, I.invoice_on, I.subtotal, [I.company_id == C, *own(I.owner_id)]), "funnel": funnel(ctx, own), "sources": src, "people": people, "products": prods, "customers": custs, "waiting": wait, "recent": last, "feed": feed, "late": late, "targets": targets("current", ctx)["items"][:6]}


@api.get("/sales/me")
def sales_me(period: str = "month", ctx: Ctx = need("lead.view")):
    db, C, (a, b, pa, pb) = ctx.db, ctx.cid, span(period)

    def own(*cols):
        return [or_(*[c == ctx.uid for c in cols])]
    today = date.today()
    visits = rows(db, select(V.id, V.no, V.planned_at, V.status, V.purpose, V.in_at, func.coalesce(K.name, L.name).label("party"), func.coalesce(K.city, L.city).label("city"), K.lat, K.lng).outerjoin(K, K.id == V.customer_id).outerjoin(L, L.id == V.lead_id)
                  .where(V.company_id == C, V.user_id == ctx.uid, or_(func.date(V.planned_at) == today, V.status == "in_progress")).order_by(V.route_order, V.planned_at))
    todo = rows(db, select(A.id, A.kind, A.subject, A.due_at, A.priority, A.lead_id, A.customer_id, func.coalesce(K.name, L.name).label("party")).outerjoin(K, K.id == A.customer_id).outerjoin(L, L.id == A.lead_id).where(A.company_id == C, A.owner_id == ctx.uid, A.status == "open", A.due_at < datetime.combine(today + timedelta(days=1), datetime.min.time()).astimezone()).order_by(A.due_at).limit(12))
    fresh = rows(db, select(L.id, L.no, L.name, L.company_name, L.priority, L.status, L.expected_value, L.created_at).where(L.company_id == C, L.owner_id == ctx.uid, L.status.in_(("new", "assigned", "contacted"))).order_by(case((L.priority == "high", 0), (L.priority == "medium", 1), else_=2), L.id.desc()).limit(6))
    orders = rows(db, select(O.id, O.no, K.name.label("customer"), O.total, O.status).join(K, K.id == O.customer_id).where(O.company_id == C, O.owner_id == ctx.uid).order_by(O.id.desc()).limit(6))
    mine = [t for t in targets("current", ctx)["items"] if t["user_id"] == ctx.uid]
    return {"from": a, "to": b, "name": ctx.user.name, "kpis": sales_kpis(ctx, a, b, pa, pb, own), "trend": monthly(db, I.invoice_on, I.subtotal, [I.company_id == C, I.owner_id == ctx.uid], 6), "funnel": funnel(ctx, own), "visits": visits, "todo": todo, "leads": fresh, "orders": orders, "targets": mine,
            "consent": ctx.profile.location_consent_at is not None, "can": {"visit": ctx.can("visit.edit")}}


# ---------------------------------------------------------------- inventory
FREE = B.on_hand - B.reserved - B.blocked


def stock_kpis(ctx):
    db, C, R = ctx.db, ctx.cid, m.ReorderRule
    wh = ctx.in_wh(B.warehouse_id)
    hand, free, res, tran, bad, val = one(db, total(B.on_hand), total(FREE), total(B.reserved), total(B.in_transit), total(B.damaged), total(B.value), where=[B.company_id == C, *wh])
    low, out = one(db, n(and_(FREE > 0, FREE <= func.coalesce(R.reorder_level, 0))), n(FREE <= 0), where=[B.company_id == C, *wh], frm=B.__table__.outerjoin(R.__table__, and_(R.product_id == B.product_id, R.warehouse_id == B.warehouse_id, R.active)))
    skus = db.scalar(select(func.count()).select_from(P).where(P.active))
    grn = db.scalar(select(func.count()).select_from(G).where(G.company_id == C, G.status.in_(("draft", "inspected", "approved")), *ctx.in_wh(G.warehouse_id)))
    X, Y = m.PackingRecord, m.StockTransfer
    ship = db.scalar(select(func.count()).select_from(X).where(X.company_id == C, X.status == "packed", *ctx.in_wh(X.warehouse_id)))
    move = db.scalar(select(func.count()).select_from(Y).where(Y.company_id == C, Y.status.in_(("approved", "in_transit", "partially_received")), *ctx.in_wh(Y.from_warehouse_id, Y.to_warehouse_id)))
    s = "/app/inventory/stock"
    return [*([kpi("value", "Stock value", val, s + "?sort=-value", "indian-rupee", "money", hint="Weighted average cost")] if ctx.can("stock.cost") else []), kpi("free", "Available units", free, s, "package-check", "qty"), kpi("hand", "Units on hand", hand, s, "boxes", "qty"), kpi("reserved", "Reserved for orders", res, "/app/inventory/reservations?status=active", "lock", "qty"),
            kpi("transit", "In transit", tran, s + "?transit=1", "truck", "qty"), kpi("low", "Low stock", low, s + "?state=low", "trending-down", tone="warn" if low else None), kpi("out", "Out of stock", out, s + "?state=out", "package-x", tone="bad" if out else None), kpi("damaged", "Damaged units", bad, s + "?damaged=1", "triangle-alert", "qty"),
            kpi("grn", "Receipts to finish", grn, "/app/inventory/receipts?status=draft,inspected,approved", "clipboard-list"), kpi("dispatch", "Ready to dispatch", ship, "/app/inventory/packing?status=packed", "send"), kpi("transfers", "Open transfers", move, "/app/inventory/transfers?open=1", "arrow-left-right"), kpi("skus", "Active products", skus, "/app/inventory/products?active=1", "tags")]


@api.get("/inventory")
def inventory(ctx: Ctx = need("inventory.dashboard")):
    db, C, today = ctx.db, ctx.cid, date.today()
    wh, cost = ctx.in_wh(B.warehouse_id), ctx.can("stock.cost")
    by_wh = rows(db, select(W.id, W.name.label("label"), total(FREE).label("free"), total(B.reserved).label("reserved"), total(B.blocked).label("blocked"), total(B.damaged).label("damaged"), *([total(B.value).label("value")] if cost else [])).join(W, W.id == B.warehouse_id).where(B.company_id == C, *wh).group_by(W.id, W.name).order_by(W.name))
    CAT = m.ProductCategory
    by_cat = rows(db, select(func.coalesce(CAT.name, "Other").label("label"), total(B.value if cost else B.on_hand).label("value")).select_from(B).join(P, P.id == B.product_id).outerjoin(CAT, CAT.id == P.category_id).where(B.company_id == C, *wh).group_by("label").order_by(total(B.value if cost else B.on_hand).desc()).limit(6))
    d = func.date(T.at)
    flow = db.execute(select(d, total(T.qty, T.qty > 0), total(-T.qty, T.qty < 0)).where(T.company_id == C, T.bucket == "good", T.kind.not_in(("putaway", "opening")), d > today - timedelta(days=30), *ctx.in_wh(T.warehouse_id)).group_by(d)).all()
    got = {x: (i, o) for x, i, o in flow}
    days = [today - timedelta(days=29 - i) for i in range(30)]
    last_out = select(func.max(T.at)).where(T.product_id == B.product_id, T.warehouse_id == B.warehouse_id, T.kind == "dispatch").correlate(B).scalar_subquery()
    slow_cut = now() - timedelta(days=int(ctx.setting("slow_days")))
    first_in = select(func.min(T.at)).where(T.product_id == B.product_id, T.warehouse_id == B.warehouse_id, T.bucket == "good").correlate(B).scalar_subquery()
    slow = rows(db, select(P.id, P.sku, P.name, W.name.label("warehouse"), B.on_hand, last_out.label("last"), *([B.value] if cost else [])).join(P, P.id == B.product_id).join(W, W.id == B.warehouse_id).where(B.company_id == C, B.on_hand > 0, func.coalesce(last_out, first_in) < slow_cut, *wh).order_by(B.value.desc()).limit(6))
    top = rows(db, select(P.id, P.name.label("label"), func.sum(-T.qty).label("value")).join(P, P.id == T.product_id).where(T.company_id == C, T.kind == "dispatch", T.at > now() - timedelta(days=30), *ctx.in_wh(T.warehouse_id)).group_by(P.id, P.name).order_by(func.sum(-T.qty).desc()).limit(6))
    Y, X = m.StockBatch, m.StockLot
    soon = rows(db, select(Y.batch_no, P.name, W.name.label("warehouse"), Y.expires_on, X.qty).join(Y, Y.id == X.batch_id).join(P, P.id == X.product_id).join(W, W.id == X.warehouse_id).where(X.company_id == C, X.qty > 0, Y.expires_on <= today + timedelta(days=int(ctx.setting("expiry_alert_days"))), *ctx.in_wh(X.warehouse_id)).order_by(Y.expires_on).limit(6))
    due = func.coalesce(PO.promised_on, PO.expected_on)
    coming = rows(db, select(PO.id, PO.no, S.name.label("supplier"), due.label("due"), PO.status).join(S, S.id == PO.supplier_id).where(PO.company_id == C, PO.status.in_(("sent", "clarification", "confirmed", "partially_received")), *ctx.in_wh(PO.warehouse_id)).order_by(due).limit(6))
    buy = [x for x in stock.suggestions(ctx) if x["suggested"] > 0]
    return {"kpis": stock_kpis(ctx), "warehouses": by_wh, "categories": by_cat, "category_kind": "money" if cost else "qty", "flow": [dict(label=x.isoformat(), inward=got.get(x, (0, 0))[0], outward=got.get(x, (0, 0))[1]) for x in days], "slow": slow, "fast": top, "expiring": soon, "coming": coming,
            "reorder": [{k: x[k] for k in ("product_id", "sku", "name", "warehouse", "free", "incoming", "reorder_level", "max_stock", "suggested")} for x in buy[:6]], "reorder_count": len(buy)}


@api.get("/warehouse")
def warehouse(ctx: Ctx = need("pick.do", "grn.edit")):
    """Work queue for warehouse staff, in the order the work happens."""
    db, C = ctx.db, ctx.cid
    K1, PK, TR, SC, WT, R = m.PickingTask, m.PackingRecord, m.StockTransfer, m.StockAudit, m.WarehouseTask, m.StockReservation
    due = func.coalesce(PO.promised_on, PO.expected_on)
    arrive = rows(db, select(PO.id, PO.no, S.name.label("party"), due.label("due"), PO.status).join(S, S.id == PO.supplier_id).where(PO.company_id == C, PO.status.in_(("sent", "confirmed", "partially_received")), *ctx.in_wh(PO.warehouse_id)).order_by(due).limit(20)) if ctx.can("grn.edit") else []
    grns = rows(db, select(G.id, G.no, S.name.label("party"), G.received_on.label("due"), G.status).join(S, S.id == G.supplier_id).where(G.company_id == C, G.status.in_(("draft", "inspected", "approved")), *ctx.in_wh(G.warehouse_id)).order_by(G.id)) if ctx.can("grn.edit") else []
    X = m.StockLot
    place = rows(db, select(P.id, P.sku.label("no"), P.name.label("party"), X.qty, X.warehouse_id).join(P, P.id == X.product_id).where(X.company_id == C, X.location_id.is_(None), X.qty > 0, X.warehouse_id.in_(select(m.WarehouseLocation.warehouse_id)), *ctx.in_wh(X.warehouse_id)).order_by(X.id.desc()).limit(20)) if ctx.can("grn.edit") else []
    ready = rows(db, select(O.id, O.no, K.name.label("party"), O.deliver_by.label("due"), O.status).join(K, K.id == O.customer_id).where(O.company_id == C, O.status.in_(stock.OPEN_ORDER), O.id.in_(select(R.order_id).where(R.status == "active", R.qty > R.picked)), *ctx.in_wh(O.warehouse_id)).order_by(O.deliver_by.nulls_last(), O.id).limit(20))
    only = [] if ctx.can("task.manage") else [or_(K1.assigned_to.is_(None), K1.assigned_to == ctx.uid)]
    picks = rows(db, select(K1.id, K1.no, K.name.label("party"), O.deliver_by.label("due"), K1.status, m.User.name.label("who")).join(O, O.id == K1.order_id).join(K, K.id == O.customer_id).outerjoin(m.User, m.User.id == K1.assigned_to).where(K1.company_id == C, K1.status.in_(("open", "picked")), *ctx.in_wh(K1.warehouse_id), *only).order_by(K1.id))
    packs = rows(db, select(PK.id, PK.no, K.name.label("party"), O.deliver_by.label("due"), PK.status, I.no.label("invoice")).join(O, O.id == PK.order_id).join(K, K.id == O.customer_id).outerjoin(I, I.pack_id == PK.id).where(PK.company_id == C, PK.status == "packed", *ctx.in_wh(PK.warehouse_id)).order_by(PK.id))
    W2 = W.__table__.alias("w2")
    moves = rows(db, select(TR.id, TR.no, (W.name + " to " + W2.c.name).label("party"), TR.status).join(W, W.id == TR.from_warehouse_id).join(W2, W2.c.id == TR.to_warehouse_id).where(TR.company_id == C, TR.status.in_(("approved", "in_transit", "partially_received")), *ctx.in_wh(TR.from_warehouse_id, TR.to_warehouse_id)).order_by(TR.id)) if ctx.can("transfer.edit") else []
    counts = rows(db, select(SC.id, SC.no, W.name.label("party"), SC.status).join(W, W.id == SC.warehouse_id).where(SC.company_id == C, SC.status == "counting", *ctx.in_wh(SC.warehouse_id), *([] if ctx.can("task.manage") else [SC.assigned_to == ctx.uid]))) if ctx.can("count.edit") else []
    tasks = rows(db, select(WT.id, WT.title, WT.kind, WT.due_at, WT.priority, m.User.name.label("who")).outerjoin(m.User, m.User.id == WT.assigned_to).where(WT.company_id == C, WT.status == "open", *ctx.in_wh(WT.warehouse_id), *([] if ctx.can("task.manage") else [WT.assigned_to == ctx.uid])).order_by(WT.due_at.nulls_last()).limit(20))
    H = m.StatusHistory
    kinds = ("grn", "pick", "pack", "dispatch", "transfer", "count")
    done = rows(db, select(H.at, H.doc_type, H.doc_id, H.to_status, H.note, m.User.name.label("by")).join(m.User, m.User.id == H.user_id).where(H.company_id == C, H.doc_type.in_(kinds), func.date(H.at) == date.today(), *([] if ctx.can("task.manage") else [H.user_id == ctx.uid])).order_by(H.id.desc()).limit(15))
    crew = rows(db, select(m.User.name.label("label"), func.count().label("value")).select_from(H).join(m.User, m.User.id == H.user_id).where(H.company_id == C, H.doc_type.in_(kinds), H.at > now() - timedelta(days=7)).group_by(m.User.name).order_by(func.count().desc()).limit(8)) if ctx.can("task.manage") else []
    mine = rows(db, select(W.id, W.name).where(W.company_id == C, W.active, *ctx.in_wh(W.id)).order_by(W.name))
    return {"warehouses": mine, "lanes": [dict(key="arrive", label="Arriving", type="po", items=arrive), dict(key="grn", label="Receive", type="grn", items=grns), dict(key="place", label="Put away", type="product", items=place), dict(key="ready", label="To pick", type="order", items=ready), dict(key="pick", label="Picking", type="pick", items=picks), dict(key="pack", label="Dispatch", type="pack", items=packs)],
            "transfers": moves, "counts": counts, "tasks": tasks, "done": done, "crew": crew, "can": {"manage": ctx.can("task.manage"), "receive": ctx.can("grn.edit")}}


# ---------------------------------------------------------------- purchase
def purchase_data(ctx, period, only_me):
    db, C, (a, b, pa, pb) = ctx.db, ctx.cid, span(period)
    own = [PO.buyer_id == ctx.uid] if only_me else []
    due, today, r = func.coalesce(PO.promised_on, PO.expected_on), date.today(), rng(a, b)
    live = PO.status.in_(("sent", "clarification", "confirmed", "partially_received"))
    good = PO.status.not_in(("draft", "pending_approval", "cancelled"))
    me, my = (f"&buyer_id={ctx.uid}", "&mine=1") if only_me else ("", "")
    spent, spent0, openv, openn, late, waitc = one(db, total(PO.total, and_(good, PO.order_on.between(a, b))), total(PO.total, and_(good, PO.order_on.between(pa, pb))), total(PO.total, live), n(live), n(and_(live, due < today)), n(PO.status.in_(("sent", "clarification"))), where=[PO.company_id == C, *own], frm=PO)
    pend = db.scalar(select(total(func.greatest(POI.qty - POI.received, 0))).join(PO, PO.id == POI.po_id).where(PO.company_id == C, live, *own))
    mine_pr = [or_(PR.requested_by == ctx.uid, PR.assigned_to == ctx.uid)] if only_me else []
    reqs, waiting, ready = one(db, n(func.date(PR.created_at).between(a, b)), n(PR.status == "pending_approval"), n(PR.status == "approved"), where=[PR.company_id == C, *mine_pr], frm=PR)
    got = db.scalar(select(total(GI.accepted)).join(G, G.id == GI.grn_id).join(PO, PO.id == G.po_id).where(G.company_id == C, G.status == "posted", G.received_on.between(a, b), *own))
    grn = db.scalar(select(func.count()).select_from(G).join(PO, PO.id == G.po_id).where(G.company_id == C, G.status.in_(("draft", "inspected", "approved")), *own))
    inv, bad = one(db, n(SI.status.in_(("submitted", "matched", "mismatch"))), n(SI.status == "mismatch"), where=[SI.company_id == C, *own], frm=SI.__table__.join(PO.__table__, PO.id == SI.po_id))
    RT = m.PurchaseReturn
    ret = db.scalar(select(total(RT.amount)).where(RT.company_id == C, RT.status.in_(("sent", "acknowledged")), func.date(RT.dispatched_at).between(a, b), *([RT.po_id.in_(select(PO.id).where(PO.buyer_id == ctx.uid))] if only_me else [])))
    R, X = m.RFQ, m.RFQSupplier
    rfq_own = [R.buyer_id == ctx.uid] if only_me else []
    asked = lambda *c: select(func.count()).where(X.rfq_id == R.id, *c).correlate(R).scalar_subquery()
    rfqs = rows(db, select(R.id, R.no, R.respond_by, R.status, asked().label("asked"), asked(X.status == "quoted").label("quoted")).where(R.company_id == C, R.status.in_(("sent", "pending_approval", "approved")), *rfq_own).order_by(R.respond_by).limit(6))
    p = "/app/purchase"
    ks = [kpi("spend", "Purchase value", spent, f"{p}/orders?x=1{r}{me}", "indian-rupee", "money", before=spent0), kpi("requests", "Requisitions raised", reqs, f"{p}/requisitions?x=1{r}{my}", "clipboard-list"), kpi("approvals", "Waiting for approval", waiting, f"{p}/requisitions?status=pending_approval{my}", "hourglass", tone="warn" if waiting else None), kpi("ready", "Approved, to order", ready, f"{p}/requisitions?status=approved{my}", "clipboard-check"),
          kpi("active", "Open orders", openn, f"{p}/orders?open=1{me}", "shopping-cart", hint=f"₹{inr(openv)} in value"), kpi("confirm", "Supplier to confirm", waitc, f"{p}/orders?status=sent,clarification{me}", "message-circle-question"), kpi("pending", "Units to come", pend, f"{p}/orders?open=1{me}", "truck", "qty"), kpi("late", "Late deliveries", late, f"{p}/orders?late=1{me}", "alarm-clock", tone="bad" if late else None),
          kpi("received", "Units accepted", got, "/app/purchase/receipts?status=posted" + r + me, "package-check", "qty"), kpi("grn", "Receipts to finish", grn, "/app/purchase/receipts?status=draft,inspected,approved" + me, "scan-line"), kpi("invoices", "Invoices to match", inv, f"{p}/invoices?status=submitted,matched,mismatch", "receipt-text", tone="bad" if bad else None, hint=f"{bad} with differences" if bad else None), kpi("returns", "Returned to suppliers", ret, f"{p}/returns?status=sent,acknowledged{r}{me}", "undo-2", "money")]
    trend = monthly(db, PO.order_on, PO.total, [PO.company_id == C, good, *own])
    status = rows(db, select(PO.status.label("label"), func.count().label("value")).where(PO.company_id == C, PO.status.in_(("draft", "pending_approval", "sent", "clarification", "confirmed", "partially_received", "fully_received")), *own).group_by(PO.status).order_by(func.count().desc()))
    orders = rows(db, select(PO.id, PO.no, S.name.label("supplier"), PO.order_on, due.label("due"), PO.total, PO.status).join(S, S.id == PO.supplier_id).where(PO.company_id == C, *own).order_by(PO.id.desc()).limit(7))
    lates = rows(db, select(PO.id, PO.no, S.name.label("supplier"), due.label("due"), PO.status).join(S, S.id == PO.supplier_id).where(PO.company_id == C, live, due < today, *own).order_by(due).limit(6))
    prs = rows(db, select(PR.id, PR.no, PR.source, PR.justification, PR.amount, PR.priority, PR.status).where(PR.company_id == C, PR.status.in_(("pending_approval", "approved")), *mine_pr).order_by(case((PR.priority == "high", 0), else_=1), PR.id).limit(6))
    return {"from": a, "to": b, "kpis": ks, "trend": trend, "status": status, "orders": orders, "late": lates, "requisitions": prs, "rfqs": rfqs}


@api.get("/purchase")
def purchase(period: str = "month", ctx: Ctx = need("purchase.dashboard")):
    db, C, (a, b, _, _) = ctx.db, ctx.cid, span(period)
    d = purchase_data(ctx, period, False)
    good = [PO.company_id == C, PO.status.not_in(("draft", "pending_approval", "cancelled")), PO.order_on.between(a, b)]
    sup = rows(db, select(S.id, S.name.label("label"), func.sum(PO.total).label("value"), func.count().label("count")).join(S, S.id == PO.supplier_id).where(*good).group_by(S.id, S.name).order_by(func.sum(PO.total).desc()).limit(7))
    prods = rows(db, select(P.id, P.name.label("label"), func.sum(POI.amount).label("value"), func.sum(POI.qty).label("count")).join(PO, PO.id == POI.po_id).join(P, P.id == POI.product_id).where(*good).group_by(P.id, P.name).order_by(func.sum(POI.amount).desc()).limit(7))
    perf = performance(ctx)
    who = dict(db.execute(select(S.id, S.name).where(S.id.in_(list(perf) or [0]))).all())
    team = rows(db, select(m.User.name.label("label"), func.count().label("count"), func.sum(PO.total).label("value")).join(m.User, m.User.id == PO.buyer_id).where(*good).group_by(m.User.name).order_by(func.sum(PO.total).desc()).limit(6))
    todo = rows(db, select(m.ApprovalRequest.id, m.ApprovalRequest.doc_type, m.ApprovalRequest.doc_id, m.ApprovalRequest.doc_no, m.ApprovalRequest.title, m.ApprovalRequest.amount).where(may_decide(ctx), m.ApprovalRequest.status == "pending").order_by(m.ApprovalRequest.id).limit(6))
    return {**d, "suppliers": sup, "products": prods, "performance": sorted([dict(id=i, label=who[i], **p) for i, p in perf.items() if i in who], key=lambda x: -x["score"])[:8], "team": team, "approvals": todo}


@api.get("/purchase/me")
def purchase_me(period: str = "month", ctx: Ctx = need("po.edit")):
    return {**purchase_data(ctx, period, True), "name": ctx.user.name}


# ---------------------------------------------------------------- accounts and owner
@api.get("/accounts")
def accounts(ctx: Ctx = need("accounts.view")):
    db, C, today = ctx.db, ctx.cid, date.today()
    age, bal = today - I.invoice_on, SI.total - SI.paid - SI.debited
    b = [("0-15", age <= 15), ("16-30", age.between(16, 30)), ("31-60", age.between(31, 60)), ("61-90", age.between(61, 90)), ("90+", age > 90)]
    ages = one(db, *[total(OWED, c) for _, c in b], where=[I.company_id == C, OWED > 0])
    owed, late = one(db, total(OWED), total(OWED, I.due_on < today), where=[I.company_id == C])
    live = SI.status.in_(("posted", "part_paid"))
    pay, plate, soon, ver = one(db, total(bal, live), total(bal, and_(live, SI.due_on < today)), total(bal, and_(live, SI.due_on <= today + timedelta(days=30))), n(SI.status == "verified"), where=[SI.company_id == C])
    first = today.replace(day=1)
    rec = db.scalar(select(total(m.Receipt.amount)).where(m.Receipt.company_id == C, m.Receipt.received_on >= first))
    paid = db.scalar(select(total(m.SupplierPayment.amount)).where(m.SupplierPayment.company_id == C, m.SupplierPayment.paid_on >= first))
    X, IV = m.PackingRecord, I
    bill = db.scalar(select(func.count()).select_from(X).outerjoin(IV, IV.pack_id == X.id).where(X.company_id == C, X.status == "packed", IV.id.is_(None)))
    a = "/app/accounts"
    return {"kpis": [kpi("owed", "Customers owe", owed, f"{a}/receivables", "wallet", "money"), kpi("late", "Overdue from customers", late, f"{a}/receivables?overdue=1", "alarm-clock", "money", tone="bad" if late else None), kpi("received", "Received this month", rec, f"{a}/receipts?from={first}", "banknote", "money"), kpi("bill", "Packed, not invoiced", bill, f"{a}/to-invoice?status=packed", "receipt-text", tone="warn" if bill else None),
                     kpi("pay", "Owed to suppliers", pay, f"{a}/payables?status=posted,part_paid", "landmark", "money"), kpi("plate", "Overdue to suppliers", plate, f"{a}/payables?overdue=1", "hourglass", "money", tone="bad" if plate else None), kpi("soon", "Due within 30 days", soon, f"{a}/payables?status=posted,part_paid&due_by={today + timedelta(days=30)}", "calendar-clock", "money"), kpi("post", "Invoices to post", ver, f"{a}/payables?status=verified", "stamp", tone="warn" if ver else None)],
            "ageing": [dict(label=k, value=v, link=f"{a}/receivables?bucket={k.replace('+', '%2B')}") for (k, _), v in zip(b, ages)], "paid": paid, "receipts": monthly(db, m.Receipt.received_on, m.Receipt.amount, [m.Receipt.company_id == C], 6), "payments": monthly(db, m.SupplierPayment.paid_on, m.SupplierPayment.amount, [m.SupplierPayment.company_id == C], 6)}


def first_steps(ctx):
    """What a new company still has to enter. Empty once everything is in place."""
    def has(M, *w):
        return ctx.db.scalar(select(select(M.id).where(M.company_id == ctx.cid, *w).exists())) if hasattr(M, "company_id") else ctx.db.scalar(select(select(M.id).exists()))
    people = ctx.db.scalar(select(func.count()).select_from(m.EmployeeProfile).where(m.EmployeeProfile.company_id == ctx.cid, m.EmployeeProfile.supplier_id.is_(None)))
    steps = [("Company address and GSTIN", "Printed on every invoice and order.", "/app/admin/settings", bool(ctx.company.gstin and ctx.company.address)),
             ("Your team", "Give each person a role. Apart from you, nobody can approve their own request.", "/app/admin/users", people > 1),
             ("Warehouses", "Where stock is kept. Zones and bins are optional.", "/app/inventory/warehouses", has(W)),
             ("Products", "One list for sales, stock and purchase.", "/app/inventory/products", has(P)),
             ("Suppliers", "Then invite them to the supplier portal.", "/app/purchase/suppliers", has(S)),
             ("Customers", "Or let salespeople add them from leads.", "/app/sales/customers", has(K)),
             ("Opening stock", "Add a stock adjustment of the type Opening stock, then approve it.", "/app/inventory/adjustments", has(T))]
    return [] if all(x[3] for x in steps) else [dict(label=a, help=h, link=l, done=d) for a, h, l, d in steps]


@api.get("/owner")
def owner(period: str = "month", ctx: Ctx = need("owner.dashboard")):
    """The whole business on one page: demand, stock, purchasing and money."""
    db, C, (a, b, pa, pb) = ctx.db, ctx.cid, span(period)
    r = rng(a, b)
    s = {k["key"]: k for k in sales_kpis(ctx, a, b, pa, pb, ctx.mine)}
    inv, pur, acc = {k["key"]: k for k in stock_kpis(ctx)}, purchase_data(ctx, period, False), accounts(ctx)
    pk, ak = {k["key"]: k for k in pur["kpis"]}, {k["key"]: k for k in acc["kpis"]}
    DI, DR = m.DispatchItem, m.DispatchRecord
    cost = db.scalar(select(total(DI.cost)).join(DR, DR.id == DI.dispatch_id).where(DR.company_id == C, func.date(DR.dispatched_at).between(a, b)))
    AR = m.ApprovalRequest
    todo = rows(db, select(AR.id, AR.doc_type, AR.doc_id, AR.doc_no, AR.title, AR.amount, AR.created_at).where(may_decide(ctx), AR.status == "pending").order_by(AR.amount.desc()).limit(8))
    H = m.StatusHistory
    feed = rows(db, select(H.at, H.doc_type, H.doc_id, H.to_status, H.note, m.User.name.label("by")).outerjoin(m.User, m.User.id == H.user_id).where(H.company_id == C).order_by(H.id.desc()).limit(16))
    dep = rows(db, select(func.coalesce(m.Department.name, "No department").label("label"), func.sum(PR.amount).label("value")).select_from(PR).outerjoin(m.Department, m.Department.id == PR.department_id).where(PR.company_id == C, PR.status.not_in(("draft", "rejected", "cancelled"))).group_by("label").order_by(func.sum(PR.amount).desc()).limit(6))
    chain = [dict(key="leads", label="Leads", value=s["leads"]["value"], link=s["leads"]["link"]), dict(key="quotes", label="Quotations open", value=s["quotes"]["value"], link=s["quotes"]["link"]), dict(key="orders", label="Orders open", value=db.scalar(select(func.count()).select_from(O).where(O.company_id == C, O.status.in_(stock.OPEN_ORDER))), link="/app/sales/orders?open=1"),
             dict(key="short", label="Orders short of stock", value=db.scalar(select(func.count(func.distinct(O.id))).join(m.SalesOrderItem, m.SalesOrderItem.order_id == O.id).where(O.company_id == C, O.status.in_(stock.OPEN_ORDER), m.SalesOrderItem.qty > m.SalesOrderItem.reserved + m.SalesOrderItem.dispatched)), link="/app/sales/orders?backorder=1"),
             dict(key="po", label="Purchase orders open", value=pk["active"]["value"], link=pk["active"]["link"]), dict(key="grn", label="Receipts to finish", value=inv["grn"]["value"], link=inv["grn"]["link"]), dict(key="ship", label="Ready to dispatch", value=inv["dispatch"]["value"], link=inv["dispatch"]["link"])]
    margin = kpi("margin", "Sales less goods cost", s["sales"]["value"] - cost, "/app/reports?key=product_sales", "trending-up", "money", hint="Dispatched goods at average cost")
    return {"start": first_steps(ctx), "from": a, "to": b, "kpis": [s["sales"], margin, s["open"], ak["owed"], ak["pay"], inv["value"], pk["spend"], pk["late"]], "chain": chain, "sales": monthly(db, I.invoice_on, I.subtotal, [I.company_id == C]), "purchases": pur["trend"], "ageing": acc["ageing"], "approvals": todo, "feed": feed, "departments": dep,
            "stock": [inv[k] for k in ("free", "reserved", "low", "out", "damaged")], "warehouses": rows(db, select(W.name.label("label"), total(B.value).label("value")).join(W, W.id == B.warehouse_id).where(B.company_id == C).group_by(W.name).order_by(total(B.value).desc()))}
