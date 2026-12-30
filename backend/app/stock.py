"""The stock engine. Nothing else in the application may write stock balances, lots or the ledger."""
from collections import defaultdict
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from . import models as m
from .core import D, ZERO, emit, fail, notify, now, r2, r3, set_status

B, L, R = m.StockBalance, m.StockLedger, m.StockReservation


def balance(ctx, warehouse_id, product_id):
    """The balance row, created if needed and locked until this transaction ends."""
    db = ctx.db
    db.execute(insert(B).values(company_id=ctx.cid, warehouse_id=warehouse_id, product_id=product_id, on_hand=0, reserved=0, blocked=0,
                                damaged=0, in_transit=0, value=0).on_conflict_do_nothing())
    return db.scalar(select(B).where(B.warehouse_id == warehouse_id, B.product_id == product_id, B.company_id == ctx.cid)
                     .with_for_update().execution_options(populate_existing=True))


def batch(ctx, product_id, batch_no, made_on=None, expires_on=None):
    if not batch_no:
        return None
    X = m.StockBatch
    b = ctx.db.scalar(select(X).where(X.company_id == ctx.cid, X.product_id == product_id, X.batch_no == batch_no))
    if not b:
        b = X(company_id=ctx.cid, product_id=product_id, batch_no=batch_no, made_on=made_on, expires_on=expires_on)
        ctx.db.add(b)
        ctx.db.flush()
    return b.id


def _lots_in(ctx, wh, product_id, qty, location_id, batch_id):
    X = m.StockLot
    s = insert(X).values(company_id=ctx.cid, warehouse_id=wh, product_id=product_id, location_id=location_id, batch_id=batch_id, qty=qty)
    ctx.db.execute(s.on_conflict_do_update(index_elements=["warehouse_id", "location_id", "product_id", "batch_id"], set_={"qty": X.qty + s.excluded.qty}))


def _lots_out(ctx, wh, product_id, qty, location_id=None):
    """Take from lots: earliest expiry first, then oldest. Returns (location, batch, quantity) for the ledger."""
    X, Y = m.StockLot, m.StockBatch
    q = (select(X, Y.expires_on).outerjoin(Y, Y.id == X.batch_id).where(X.warehouse_id == wh, X.product_id == product_id, X.qty > 0)
         .order_by(Y.expires_on.nulls_last(), X.id).with_for_update(of=X).execution_options(populate_existing=True))
    if location_id:
        q = q.where(X.location_id == location_id)
    left, taken = qty, []
    for lot, _ in ctx.db.execute(q).all():
        t = min(left, lot.qty)
        lot.qty -= t
        left -= t
        taken.append((lot.location_id, lot.batch_id, t))
        if left <= 0:
            break
    if left > 0:
        fail("There is not enough stock in that bin." if location_id else "Bin stock does not cover this quantity.")
    return taken


def move(ctx, *, warehouse_id, product_id, qty, kind, ref, key, bucket="good", unit_cost=None, location_id=None, batch_id=None, reason=None, use_reserved=False):
    """Post one movement. qty is signed. Returns the value moved (always positive).

    The ledger key is unique, so repeating a posting fails instead of moving stock twice."""
    qty = r3(qty)
    if qty == 0:
        return ZERO
    b = balance(ctx, warehouse_id, product_id)
    ref_type, ref_id, ref_no = ref
    avg = b.value / b.on_hand if b.on_hand else D(unit_cost or 0)
    rows = [(location_id, batch_id, qty)]
    if bucket == "good":
        if qty > 0:
            cost = D(unit_cost) if unit_cost is not None else avg
            value = r2(cost * qty)
            b.on_hand += qty
            b.value += value
            _lots_in(ctx, warehouse_id, product_id, qty, location_id, batch_id)
        else:
            free = b.on_hand - b.blocked - (ZERO if use_reserved else b.reserved)
            if -qty > free:
                name = ctx.db.scalar(select(m.Product.name).where(m.Product.id == product_id))
                fail(f"Not enough stock of {name}: {free.normalize():f} free, {(-qty).normalize():f} needed.", 409)
            cost = avg
            value = b.value if -qty == b.on_hand else r2(avg * -qty)
            if use_reserved:
                b.reserved += qty
            b.on_hand += qty
            b.value -= value
            rows = [(loc, bat, -t) for loc, bat, t in _lots_out(ctx, warehouse_id, product_id, -qty, location_id)]
        after = b.on_hand
    else:
        column = "damaged" if bucket == "damaged" else "in_transit"
        after = getattr(b, column) + qty
        if after < 0:
            fail(f"Not enough {column.replace('_', ' ')} stock.", 409)
        setattr(b, column, after)
        cost, value = D(unit_cost or 0), r2(D(unit_cost or 0) * abs(qty))
    ctx.db.flush()
    left = value
    for n, (loc, bat, q) in enumerate(rows):
        part = left if n == len(rows) - 1 else r2(value * abs(q) / abs(qty))
        left -= part
        ctx.db.execute(insert(L).values(company_id=ctx.cid, warehouse_id=warehouse_id, location_id=loc, product_id=product_id, batch_id=bat, bucket=bucket,
                                        kind=kind, qty=q, unit_cost=cost, value=part if qty > 0 else -part, balance_after=after, ref_type=ref_type,
                                        ref_id=ref_id, ref_no=ref_no, reason=reason, user_id=ctx.uid, key=f"{key}:{n}"))
    emit(ctx.db, ctx.cid, "stock", product_id)
    if bucket == "good" and qty < 0:
        warn_low(ctx, warehouse_id, product_id)
    return value


def to_stock(ctx, product_id, qty, unit=None):
    """A quantity in another unit, turned into the product's own. Without a conversion for this product nothing is assumed."""
    if not unit:
        return qty
    p = ctx.db.get(m.Product, product_id) or fail("Unknown product.")
    u = unit.strip().lower()
    names = {x.id: {x.code.lower(), x.name.lower()} for x in ctx.db.scalars(select(m.ProductUnit).where(m.ProductUnit.id.in_([p.unit_id, p.purchase_unit_id or 0])))}
    if u in names.get(p.unit_id, ()):
        return qty
    if u in names.get(p.purchase_unit_id, ()):
        return r3(qty * p.purchase_factor)
    X = m.Record
    k = ctx.db.scalar(select(X.data["factor"].astext).where(X.company_id == ctx.cid, X.kind == "unit_rule", X.status == "active", X.product_id == product_id, func.lower(X.data["unit"].astext) == u))
    if not k or not D(k):
        fail(f"{p.name} has no conversion for {unit}. Add it under Unit conversions first.", 409)
    return r3(qty * D(k))


# ---------------------------------------------------------------- reservations
def reserve_item(ctx, order, item, limit=None):
    """Hold as much as is free for one order line. The locked balance row makes double booking impossible."""
    b = balance(ctx, order.warehouse_id, item.product_id)
    want = item.qty - item.dispatched - item.reserved
    take = r3(min(want, b.on_hand - b.reserved - b.blocked, limit if limit is not None else want))
    if take <= 0:
        return ZERO
    b.reserved += take
    item.reserved += take
    days = int(ctx.setting("reservation_days") or 0)
    ctx.db.add(R(company_id=ctx.cid, order_id=order.id, order_item_id=item.id, warehouse_id=order.warehouse_id, product_id=item.product_id,
                 qty=take, expires_at=now() + timedelta(days=days) if days else None))
    ctx.db.flush()
    emit(ctx.db, ctx.cid, "stock", item.product_id)
    warn_low(ctx, order.warehouse_id, item.product_id)
    return take


def release(ctx, res, reason):
    """Give back the part of a reservation that is not on a picking task."""
    free = res.qty - res.picked
    if free > 0:
        ctx.db.flush()
        b = balance(ctx, res.warehouse_id, res.product_id)
        item = ctx.db.get(m.SalesOrderItem, res.order_item_id, with_for_update=True)
        b.reserved -= free
        item.reserved -= free
        res.qty -= free
    res.release_reason = reason
    if res.qty == res.consumed:
        res.status = "released" if res.consumed == 0 else "consumed"
    ctx.db.flush()
    emit(ctx.db, ctx.cid, "stock", res.product_id)
    return free


def available(db, company_id, product_ids, warehouse_id=None):
    q = select(B.product_id, func.sum(B.on_hand - B.reserved - B.blocked)).where(B.company_id == company_id, B.product_id.in_(product_ids)).group_by(B.product_id)
    if warehouse_id:
        q = q.where(B.warehouse_id == warehouse_id)
    return defaultdict(lambda: ZERO, db.execute(q).all())


OPEN_PO = ("draft", "pending_approval", "approved", "sent", "clarification", "confirmed", "partially_received")


def incoming(db, company_id, product_ids, warehouse_id=None, include_draft=True):
    """Stock still to come on open purchase orders."""
    I, O = m.PurchaseOrderItem, m.PurchaseOrder
    q = (select(I.product_id, func.sum(func.greatest(I.qty - I.received, 0))).join(O, O.id == I.po_id)
         .where(O.company_id == company_id, O.status.in_(OPEN_PO if include_draft else OPEN_PO[2:]), I.product_id.in_(product_ids)).group_by(I.product_id))
    if warehouse_id:
        q = q.where(O.warehouse_id == warehouse_id)
    return defaultdict(lambda: ZERO, db.execute(q).all())


def requested(db, company_id, product_ids, warehouse_id=None):
    """Quantity on open requisitions that is not yet on a purchase order."""
    I, H = m.PurchaseRequisitionItem, m.PurchaseRequisition
    q = (select(I.product_id, func.sum(func.greatest(I.qty - I.ordered, 0))).join(H, H.id == I.requisition_id)
         .where(H.company_id == company_id, H.status.in_(("draft", "pending_approval", "approved", "in_rfq")), I.product_id.in_(product_ids)).group_by(I.product_id))
    if warehouse_id:
        q = q.where(H.warehouse_id == warehouse_id)
    return defaultdict(lambda: ZERO, db.execute(q).all())


OPEN_ORDER = ("confirmed", "processing", "partially_dispatched")


def backlog(db, company_id, product_ids, warehouse_id=None):
    """Confirmed demand that has no stock held for it."""
    I, O = m.SalesOrderItem, m.SalesOrder
    q = (select(I.product_id, func.sum(I.qty - I.dispatched - I.reserved)).join(O, O.id == I.order_id)
         .where(O.company_id == company_id, O.status.in_(OPEN_ORDER), I.product_id.in_(product_ids)).group_by(I.product_id))
    if warehouse_id:
        q = q.where(O.warehouse_id == warehouse_id)
    return defaultdict(lambda: ZERO, db.execute(q).all())


def allocate_backorders(ctx, warehouse_id, product_ids):
    """New stock goes to the oldest waiting orders first, and their salespeople are told."""
    I, O = m.SalesOrderItem, m.SalesOrder
    rows = ctx.db.execute(select(I, O).join(O, O.id == I.order_id).where(O.company_id == ctx.cid, O.warehouse_id == warehouse_id, O.status.in_(OPEN_ORDER),
                          I.product_id.in_(sorted(product_ids)), I.qty > I.dispatched + I.reserved).order_by(O.confirmed_at, I.id)).all()
    helped = {}
    for item, order in rows:
        if got := reserve_item(ctx, order, item):
            helped.setdefault(order.id, [order, ZERO])[1] += got
    for order, got in helped.values():
        notify(ctx, f"Stock arrived for {order.no}", f"{got.normalize():f} units are now held for this order.", f"/app/doc/order/{order.id}", "good", users=[order.owner_id], perm="sales.dashboard")
        notify(ctx, f"{order.no} is ready to pick", "Backordered stock has arrived.", f"/app/doc/order/{order.id}", perm="pick.do", warehouse_id=warehouse_id)
        emit(ctx.db, ctx.cid, "order", order.id)
    from .nostock import arrived
    arrived(ctx, product_ids)
    return len(helped)


def warn_low(ctx, warehouse_id, product_id):
    X = m.ReorderRule
    rule = ctx.db.scalar(select(X).where(X.warehouse_id == warehouse_id, X.product_id == product_id, X.active))
    if not rule:
        return
    b = ctx.db.scalar(select(B).where(B.warehouse_id == warehouse_id, B.product_id == product_id))
    free = b.on_hand - b.reserved - b.blocked if b else ZERO
    if free <= rule.reorder_level:
        name, sku = ctx.db.execute(select(m.Product.name, m.Product.sku).where(m.Product.id == product_id)).one()
        house = ctx.db.scalar(select(m.Warehouse.name).where(m.Warehouse.id == warehouse_id))
        notify(ctx, f"Low stock: {name}", f"{sku} at {house}: {free.normalize():f} free, reorder level {rule.reorder_level.normalize():f}.", "/app/inventory/health?kind=low", "warn",
               perm="inventory.dashboard", warehouse_id=warehouse_id, dedupe=f"low:{warehouse_id}:{product_id}:{now():%Y-%m-%d}")


def suggestions(ctx, warehouse_id=None):
    """What to buy: target + safety + unmet demand, less free stock, stock on order and stock already requested."""
    X, P, W = m.ReorderRule, m.Product, m.Warehouse
    q = (select(X, P.sku, P.name, P.standard_cost, W.name.label("warehouse"), m.Supplier.name.label("supplier")).join(P, P.id == X.product_id)
         .join(W, W.id == X.warehouse_id).outerjoin(m.Supplier, m.Supplier.id == X.preferred_supplier_id)
         .where(X.company_id == ctx.cid, X.active, P.active, *ctx.in_wh(X.warehouse_id)))
    if warehouse_id:
        q = q.where(X.warehouse_id == warehouse_id)
    rows, by_wh, out = ctx.db.execute(q).all(), defaultdict(list), []
    for row in rows:
        by_wh[row[0].warehouse_id].append(row)
    for wh, group in by_wh.items():
        ids = [r[0].product_id for r in group]
        free, inc, req, short = (f(ctx.db, ctx.cid, ids, wh) for f in (available, incoming, requested, backlog))
        for rule, sku, name, cost, warehouse, supplier in group:
            p = rule.product_id
            position = free[p] - short[p] + (inc[p] + req[p] if ctx.setting("count_incoming") else ZERO)
            need = ZERO
            if position <= rule.reorder_level:
                need = max(rule.max_stock + rule.safety_stock - position, rule.reorder_qty)
            out.append(dict(rule_id=rule.id, product_id=p, sku=sku, name=name, warehouse_id=wh, warehouse=warehouse, free=free[p], unmet=short[p], incoming=inc[p],
                            requested=req[p], position=position, min_stock=rule.min_stock, reorder_level=rule.reorder_level, max_stock=rule.max_stock, safety_stock=rule.safety_stock,
                            suggested=r3(need), supplier_id=rule.preferred_supplier_id, supplier=supplier, cost=cost, value=r2(need * cost), lead_days=rule.lead_days))
    return sorted(out, key=lambda x: (x["suggested"] <= 0, -float(x["value"])))


def block(ctx, warehouse_id, product_id, qty, reason):
    """Hold (or free, when negative) good stock for quality or legal reasons. It stays on hand but cannot be sold."""
    b = balance(ctx, warehouse_id, product_id)
    if qty > 0 and qty > b.on_hand - b.reserved - b.blocked:
        fail("Only free stock can be blocked.", 409)
    if b.blocked + qty < 0:
        fail("That is more than is blocked.", 409)
    b.blocked += qty
    ctx.db.flush()
    n = ctx.db.scalar(select(func.count()).select_from(L).where(L.ref_type == "block", L.warehouse_id == warehouse_id, L.product_id == product_id))
    ctx.db.execute(insert(L).values(company_id=ctx.cid, warehouse_id=warehouse_id, product_id=product_id, bucket="blocked", kind="block" if qty > 0 else "unblock", qty=qty, unit_cost=0, value=0,
                                    balance_after=b.blocked, ref_type="block", ref_id=b.id, ref_no="Hold", reason=reason, user_id=ctx.uid, key=f"block:{warehouse_id}:{product_id}:{n}"))
    emit(ctx.db, ctx.cid, "stock", product_id)
