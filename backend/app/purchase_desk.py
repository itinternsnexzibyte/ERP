"""Dashboard D6 of the specification, for the purchase manager and the buyers. Each block names the module it reads:
M04 prices, M07 credit, M08 purchase, M09 payables, M10 stock. Nothing here changes stock."""
from datetime import date, timedelta

from fastapi import APIRouter, Query
from sqlalchemy import and_, func, or_, select

from . import models as m, stock
from .core import Ctx, D, ZERO, fail, need
from .dash_api import n, one, rows, span, total
from .purchase_api import mine
from .sales_api import price_for

api = APIRouter(tags=["Purchase dashboard"])
O, OI, PR, S, G, GI, V, P, W = m.PurchaseOrder, m.PurchaseOrderItem, m.PurchaseRequisition, m.Supplier, m.GoodsReceipt, m.GoodsReceiptItem, m.SupplierInvoice, m.Product, m.Warehouse
LIVE = ("sent", "clarification", "confirmed", "partially_received")
DUE = func.coalesce(O.promised_on, O.expected_on)
A = "/app/purchase"
buyer = need("purchase.dashboard", "po.edit")


def requisition_queue(ctx):  # M08
    X, K = m.SalesOrder, m.Customer
    open_ = [PR.company_id == ctx.cid, PR.status.in_(("pending_approval", "approved", "in_rfq"))]
    auto, manual, wait = one(ctx.db, n(PR.source != "manual"), n(PR.source == "manual"), n(PR.status == "pending_approval"), where=open_, frm=PR)
    found = rows(ctx.db, select(PR.id, PR.no, PR.source, PR.status, PR.priority, PR.required_on, PR.amount, PR.justification, X.no.label("order"), K.name.label("customer")).outerjoin(X, X.id == PR.sales_order_id).outerjoin(K, K.id == X.customer_id)
                 .where(*open_).order_by(PR.status != "pending_approval", PR.priority != "high", PR.id).limit(5))
    return dict(auto=auto, manual=manual, waiting=wait, rows=[x | {"link": f"/app/doc/requisition/{x['id']}"} for x in found])


def order_book(ctx):  # M08
    own = [O.company_id == ctx.cid, O.status.in_(LIVE), *mine(ctx, O.buyer_id, O.created_by)]
    left = func.greatest(OI.qty - OI.received, 0)
    open_, ask, late = one(ctx.db, n(O.id.is_not(None)), n(O.status.in_(("sent", "clarification"))), n(DUE < date.today()), where=own, frm=O)
    units, value = ctx.db.execute(select(func.coalesce(func.sum(left), 0), func.coalesce(func.sum(left * OI.amount / func.nullif(OI.qty, 0)), 0)).join(O, O.id == OI.po_id).where(*own)).one()
    found = rows(ctx.db, select(O.id, O.no, S.name.label("supplier"), DUE.label("due"), O.status, O.total).join(S, S.id == O.supplier_id).where(*own).order_by(DUE.nulls_last(), O.id).limit(5))
    return dict(open=open_, confirm=ask, late=late, units=units, value=round(value, 2), rows=[x | {"late": bool(x["due"] and x["due"] < date.today()), "link": f"/app/doc/po/{x['id']}"} for x in found])


# ---------------------------------------------------------------- price guidance (M08, M04)
def bought(ctx, ids, months=12):
    """Purchase lines of ordered goods, oldest first, for each product."""
    out = {i: [] for i in ids}
    if ids:
        for x in rows(ctx.db, select(OI.product_id, O.id, O.no, O.order_on, S.id.label("supplier_id"), S.name.label("supplier"), OI.qty, OI.amount.label("value"), (OI.amount / OI.qty).label("rate")).join(O, O.id == OI.po_id).join(S, S.id == O.supplier_id)
                      .where(O.company_id == ctx.cid, OI.product_id.in_(ids), OI.qty > 0, O.status.not_in(("draft", "pending_approval", "cancelled")), O.order_on > date.today() - timedelta(days=30 * months)).order_by(O.order_on, O.id)):
            out[x["product_id"]].append(x | {"rate": round(x["rate"], 2)})
    return out


def guidance(lines):
    """The rate to expect in 30 days: a straight line through past purchases. It is arithmetic on your own records, and only advice.
    Confidence is about how many purchases there are and how far they lie from the line."""
    # Fewer than three purchases say nothing about where a rate is going, so none is guessed.
    if not lines:
        return dict(last=None, supplier=None, last_on=None, before=None, trend=None, expect=None, confidence=None, times=0, last_qty=None, last_value=None)
    last, ys = lines[-1], [float(x["rate"]) for x in lines]
    xs, k = [(x["order_on"] - lines[0]["order_on"]).days for x in lines], len(lines)
    mx, my = sum(xs) / k, sum(ys) / k
    spread = sum((x - mx) ** 2 for x in xs)
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / spread if spread else 0
    ahead = (date.today() - lines[0]["order_on"]).days + 30
    guess = min(max(my + slope * (ahead - mx), 0.75 * ys[-1]), 1.25 * ys[-1]) if k > 1 and spread else ys[-1]
    miss = (sum((y - my - slope * (x - mx)) ** 2 for x, y in zip(xs, ys)) / k) ** 0.5 / my if my else 1
    sure = "high" if k >= 6 and miss <= 0.05 else "medium" if k >= 3 and miss <= 0.12 else "low"
    before = ys[-2] if k > 1 else None
    return dict(last=last["rate"], supplier=last["supplier"], last_on=last["order_on"], before=before, times=k, last_qty=last["qty"], last_value=last["value"], expect=round(guess, 2) if k >= 3 else None, confidence=sure if k >= 3 else None,
                trend=None if before is None else "up" if ys[-1] > before else "down" if ys[-1] < before else "same")


def price_rows(ctx, search="", limit=6):
    newest = select(OI.product_id, func.max(O.order_on).label("at"), func.count().label("times")).join(O, O.id == OI.po_id).where(O.company_id == ctx.cid, O.status.not_in(("draft", "pending_approval", "cancelled"))).group_by(OI.product_id).subquery()
    words = [or_(P.name.ilike(f"%{w}%"), P.sku.ilike(f"%{w}%")) for w in search.split()[:5]]
    found = ctx.db.scalars(select(P).join(newest, newest.c.product_id == P.id).where(P.active, *words).order_by(newest.c.at.desc(), newest.c.times.desc(), P.name).limit(limit)).all()
    past = bought(ctx, [p.id for p in found])
    return [dict(id=p.id, sku=p.sku, name=p.name, sells=price_for(ctx, p, None, 1) or None, **guidance(past[p.id])) for p in found]


@api.get("/purchase/prices")
def prices(search: str = "", ctx: Ctx = buyer):
    return {"items": price_rows(ctx, search, 12)}


@api.get("/purchase/prices/{id}")
def rate_history(id: int, ctx: Ctx = buyer):
    p = ctx.db.get(P, id) or fail("Not found", 404)
    past, X, who = bought(ctx, [id], 36)[id], m.SupplierProduct, {}
    for x in past:
        s = who.setdefault(x["supplier_id"], dict(id=x["supplier_id"], supplier=x["supplier"], qty=ZERO, value=ZERO, low=x["rate"], last=None, agreed=None))
        s.update(qty=s["qty"] + x["qty"], value=s["value"] + x["value"], low=min(s["low"], x["rate"]), last=x["rate"])
    for sid, name, rate in ctx.db.execute(select(S.id, S.name, X.rate).join(S, S.id == X.supplier_id).where(X.company_id == ctx.cid, X.product_id == id)):
        who.setdefault(sid, dict(id=sid, supplier=name, qty=ZERO, value=ZERO, low=None, last=None))["agreed"] = rate
    return dict(id=p.id, sku=p.sku, name=p.name, sells=price_for(ctx, p, None, 1) or None, **guidance(bought(ctx, [id])[id]), suppliers=sorted(who.values(), key=lambda s: -s["value"]), items=past[::-1][:60])


def rate_jumps(ctx, o, only=None):
    """Lines whose rate nobody agreed: it differs from the supplier's agreed rate or, where there is none, is far from the last one paid.
    The rates of a quotation that was chosen and approved are agreed rates too."""
    limit, out, X, Q = D(str(ctx.setting("rate_alert_pct"))), [], m.SupplierProduct, m.SupplierQuotationItem
    for i in o.items:
        if only is not None and i.id not in only:
            continue
        rate = i.amount / i.qty if i.qty else ZERO
        name = lambda: ctx.db.scalar(select(P.name).where(P.id == i.product_id))
        near = lambda x: abs(rate - x) <= D("0.01")
        if o.quotation_id and any(q.qty and near(q.amount / q.qty) for q in ctx.db.scalars(select(Q).where(Q.quotation_id == o.quotation_id, Q.product_id == i.product_id))):
            continue
        if agreed := ctx.db.scalar(select(X.rate).where(X.company_id == ctx.cid, X.supplier_id == o.supplier_id, X.product_id == i.product_id)):
            if not near(agreed):
                out.append(f"{name()}: {rate:,.2f}, agreed {agreed:,.2f}")
            continue
        was = ctx.db.scalar(select(OI.amount / OI.qty).join(O, O.id == OI.po_id).where(O.company_id == ctx.cid, OI.product_id == i.product_id, OI.qty > 0, O.id != o.id, O.status.not_in(("draft", "pending_approval", "cancelled"))).order_by(O.order_on.desc(), O.id.desc()).limit(1))
        if was and abs(rate - was) * 100 > limit * was:
            out.append(f"{name()}: {rate:,.2f}, last time {was:,.2f}")
    return out


# ---------------------------------------------------------------- receipts, matching, payables, reorder
def goods_in(ctx, a, b):  # M08, M10
    own = mine(ctx, O.buyer_id, O.created_by)
    due, part = one(ctx.db, n(O.status != "partially_received"), n(O.status == "partially_received"), where=[O.company_id == ctx.cid, O.status.in_(LIVE), *own], frm=O)
    bad, back = ctx.db.execute(select(func.coalesce(func.sum(GI.damaged), 0), func.coalesce(func.sum(GI.rejected), 0)).join(G, G.id == GI.grn_id).join(O, O.id == G.po_id).where(G.company_id == ctx.cid, G.status != "cancelled", G.received_on.between(a, b), *own)).one()
    X = m.StockLot
    loose = ctx.db.scalar(select(func.coalesce(func.sum(X.qty), 0)).where(X.company_id == ctx.cid, X.location_id.is_(None), X.qty > 0, X.warehouse_id.in_(select(m.WarehouseLocation.warehouse_id))))
    hurt = func.sum(GI.damaged + GI.rejected)
    found = rows(ctx.db, select(G.id, G.no, S.name.label("supplier"), G.received_on, G.status, hurt.label("bad")).join(S, S.id == G.supplier_id).join(O, O.id == G.po_id).join(GI, GI.grn_id == G.id)
                 .where(G.company_id == ctx.cid, G.status != "cancelled", *own).group_by(G.id, S.name).having(or_(G.status != "posted", hurt > 0)).order_by(G.status == "posted", G.id.desc()).limit(4))
    return dict(due=due, partial=part, damaged=bad, rejected=back, putaway=loose, rows=[x | {"link": f"/app/doc/grn/{x['id']}"} for x in found])


def matching(ctx):  # M08
    X, own = m.InvoiceMatch, mine(ctx, O.buyer_id)
    bad, wait = one(ctx.db, n(V.status == "mismatch"), n(V.status.in_(("submitted", "matched"))), where=[V.company_id == ctx.cid, *own], frm=V.__table__.join(O.__table__, O.id == V.po_id))
    found = rows(ctx.db, select(V.id, V.invoice_no, S.name.label("supplier"), O.no.label("po"), V.total).join(S, S.id == V.supplier_id).join(O, O.id == V.po_id).where(V.company_id == ctx.cid, V.status == "mismatch", *own).order_by(V.id).limit(4))
    why = {}
    for i, c in ctx.db.execute(select(X.invoice_id, X.check).where(X.invoice_id.in_([x["id"] for x in found] or [0]), X.ok.is_(False)).distinct()):
        why.setdefault(i, []).append(c)
    return dict(mismatch=bad, waiting=wait, rows=[x | {"why": sorted(why.get(x["id"], [])), "link": f"/app/doc/supplier_invoice/{x['id']}"} for x in found])


def payables(ctx):  # M09, M07
    left, t = V.total - V.paid - V.debited, date.today()
    owed = [V.company_id == ctx.cid, V.status.in_(("posted", "part_paid")), left > 0, *([V.po_id.in_(select(O.id).where(*own))] if (own := mine(ctx, O.buyer_id)) else [])]
    age = t - V.due_on
    parts = (("Not due", or_(V.due_on.is_(None), age <= 0)), ("1 to 30 days late", age.between(1, 30)), ("31 to 60 days late", age.between(31, 60)), ("Over 60 days late", age > 60))
    x = ctx.db.execute(select(*[func.coalesce(func.sum(left).filter(c), 0) for _, c in parts]).where(*owed)).one()
    days = rows(ctx.db, select(V.id, V.invoice_no, V.due_on, S.id.label("supplier_id"), S.name.label("supplier"), left.label("owed")).join(S, S.id == V.supplier_id).where(*owed).order_by(V.due_on.nulls_last(), V.id).limit(5))
    return dict(total=sum(x, ZERO), ageing=[dict(label=a, value=v) for (a, _), v in zip(parts, x)], committed=order_book(ctx)["value"], calendar=[r | {"late": bool(r["due_on"] and r["due_on"] < t), "link": f"{A}/suppliers/{r['supplier_id']}?tab=ledger"} for r in days])


def reorder(ctx):  # M10
    all_ = stock.suggestions(ctx)
    buy = [x for x in all_ if x["suggested"] > 0]
    return dict(count=len(buy), short=sum(1 for x in all_ if x["unmet"] > 0), rows=[{k: x[k] for k in ("product_id", "warehouse_id", "name", "warehouse", "free", "min_stock", "reorder_level", "max_stock", "unmet", "suggested")} for x in buy[:4]])


def activity(ctx):  # M08
    """The last things that happened to requisitions, orders, receipts, supplier invoices and returns."""
    H, own = m.StatusHistory, mine(ctx, O.buyer_id, O.created_by)
    ours = select(O.id).where(O.company_id == ctx.cid, *own)
    seen = or_(*[and_(H.doc_type == k, H.doc_id.in_(q)) for k, q in (("requisition", select(PR.id).where(PR.company_id == ctx.cid, *mine(ctx, PR.requested_by, PR.assigned_to))), ("po", ours), ("grn", select(G.id).where(G.po_id.in_(ours))), ("supplier_invoice", select(V.id).where(V.po_id.in_(ours))), ("purchase_return", select(m.PurchaseReturn.id).where(m.PurchaseReturn.po_id.in_(ours))))])
    out, of = [], {"requisition": PR, "po": O, "grn": G, "supplier_invoice": V, "purchase_return": m.PurchaseReturn}
    for x in ctx.db.execute(select(H.doc_type, H.doc_id, H.to_status, H.at, m.User.name).outerjoin(m.User, m.User.id == H.user_id).where(H.company_id == ctx.cid, seen).order_by(H.id.desc()).limit(6)):
        out.append(dict(kind=x.doc_type, no=ctx.db.scalar(select(of[x.doc_type].no).where(of[x.doc_type].id == x.doc_id)), status=x.to_status, at=x.at, by=x.name, link=f"/app/doc/{x.doc_type}/{x.doc_id}"))
    return out


@api.get("/dashboards/purchase")
def purchase(period: str = "month", ctx: Ctx = buyer):
    a, b, _, _ = span(period)
    return {"from": a, "to": b, "requisitions": requisition_queue(ctx), "orders": order_book(ctx), "prices": price_rows(ctx), "goods": goods_in(ctx, a, b), "matching": matching(ctx), "payables": payables(ctx), "reorder": reorder(ctx), "activity": activity(ctx)}


@api.get("/suppliers/{id}/ledger")
def supplier_ledger(id: int, export: str = "", start: date | None = Query(None, alias="from"), end: date | None = Query(None, alias="to"), ctx: Ctx = need("supplier.view", "accounts.view")):
    """M09: every bill, payment and debit of a supplier in date order, with the balance we owe after each. Also as a statement PDF.
    Entries are found through their documents, so that a supplier who changes name keeps the ledger."""
    s, E, L, Y, B, X = ctx.get(S, id), m.JournalEntry, m.JournalLine, m.SupplierPayment, m.PurchaseReturn, m.Record
    known = {"supplier_invoice": select(V.id).where(V.supplier_id == id), "payment": select(Y.id).where(Y.supplier_id == id), "purchase_return": select(B.id).where(B.supplier_id == id)}
    forms = ("note", "tds")
    theirs = or_(*[and_(E.ref_type == k, E.ref_id.in_(q)) for k, q in known.items()], and_(E.ref_type.in_(forms), E.ref_id.in_(select(X.id).where(X.supplier_id == id))), and_(E.ref_type.not_in((*known, *forms)), L.party == s.name))
    left, opening, closing, out = ZERO, ZERO, ZERO, []
    for x in ctx.db.execute(select(L.id, E.entry_on, E.memo, E.ref_no, E.ref_type, E.ref_id, L.debit, L.credit).join(E, E.id == L.entry_id).where(E.company_id == ctx.cid, L.account == "Payables", theirs).order_by(E.entry_on, L.id)):
        left += x.credit - x.debit
        if start and x.entry_on < start:
            opening = left
        if not end or x.entry_on <= end:
            closing = left
            if not start or x.entry_on >= start:
                out.append(dict(id=x.id, date=x.entry_on, what=x.memo, no=x.ref_no, billed=x.credit, paid=x.debit, balance=left, link=f"/app/doc/{x.ref_type}/{x.ref_id}" if x.ref_type in ("supplier_invoice", "purchase_return") else None))
    if export:
        from types import SimpleNamespace

        from .export import table_file
        cols = [SimpleNamespace(key=a, label=b, kind=c) for a, b, c in (("date", "Date", "date"), ("what", "Entry", "text"), ("no", "Number", "text"), ("billed", "Billed", "money"), ("paid", "Paid or debited", "money"), ("balance", "Balance", "money"))]
        ends = lambda what, on, v: dict(date=on, what=what, no="", billed=None, paid=None, balance=v)
        ctx.db.add(m.AuditLog(company_id=ctx.cid, user_id=ctx.uid, action="download", entity="supplier_statement", entity_id=id, changes={"file": "statement", "supplier": s.name}))
        return table_file(f"Statement of {s.name}", cols, [ends("Opening balance", start, opening), *out, ends("Closing balance", end or date.today(), closing)], "pdf", ctx.company.name)
    return {"balance": left, "opening": opening, "closing": closing, "items": out[::-1]}
