"""The two sales dashboards of the specification. D3 is the Sales Manager's, D4 belongs to the people in the field.
Every block names the module it reads: M04 prices, M05 leads, M06 quotations and orders, M07 credit, M08 purchase, M10 stock,
M11 ledger, M15 attendance, M16 targets, M17 field work, M18 dealers, M29 offline work."""
import logging
from datetime import date, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Body, HTTPException, Query
from sqlalchemy import and_, func, or_, select, text

from . import models as m, photos, stock
from .core import Ctx, D, ZERO, expect, fail, may_decide, need, now, set_status
from .dash_api import n, one, rng, rows, span, total
from .engine import R, find
from .field_api import choices
from .ledger import OWED
from .mobile import last_shared, needs_approval, shared_paper
from .sales_api import order_sql, price_for, targets

api = APIRouter(tags=["Sales dashboards"])
log = logging.getLogger("erp.sales")
Period = Literal["today", "week", "month", "quarter", "year"]
L, K, Q, O, OI, I, II, A, V = m.Lead, m.Customer, m.Quotation, m.SalesOrder, m.SalesOrderItem, m.SalesInvoice, m.SalesInvoiceItem, m.Activity, m.FieldVisit
P, B, W, U, G = m.Product, m.StockBalance, m.Warehouse, m.User, m.ProductCategory
S = "/app/sales"
manager, seller = need("sales.dashboard"), need("lead.view")


# ---------------------------------------------------------------- D3 Sales Manager
def glance(ctx, a, b):
    """The figures a sales manager asks for first. Sales are posted invoices before tax; each opens its list."""
    db, C, t = ctx.db, ctx.cid, date.today()
    fy = date(t.year - (t.month < 4), 4, 1)
    mine = [I.company_id == C, *ctx.mine(I.owner_id)]
    day, month, year, before, owed, late, owing = one(db, total(I.subtotal, I.invoice_on == t), total(I.subtotal, I.invoice_on >= t.replace(day=1)), total(I.subtotal, I.invoice_on >= fy),
                                                      total(I.subtotal, I.invoice_on.between(fy.replace(year=fy.year - 1), t - timedelta(days=365))), total(OWED), total(OWED, I.due_on < t), n(OWED > 0), where=mine, frm=I)
    made = [Q.company_id == C, Q.quote_on.between(a, b), Q.status.not_in(("draft", "cancelled")), *ctx.mine(Q.owner_id, Q.created_by)]
    quotes, worth = one(db, n(), total(Q.total), where=made, frm=Q)
    c, own = order_sql(ctx), [O.company_id == C, *ctx.mine(O.owner_id, O.created_by)]
    sure, sent = one(db, n(c["sure"]), n(c["pending"]), where=own, frm=O.__table__.join(K.__table__, K.id == O.customer_id))
    hold, sure_worth = one(db, n(O.status.in_(("draft", "pending_approval"))), total(O.total, O.status.in_(stock.OPEN_ORDER)), where=own, frm=O)
    aims = [x for x in targets("current", ctx)["items"] if x["metric"] == "revenue" and not x["product"] and not x["segment"] and x["user_id"]]
    aim, got = sum((x["target"] for x in aims), ZERO), sum((x["achieved"] for x in aims), ZERO)
    waiting = db.scalar(select(func.count()).select_from(m.ApprovalRequest).where(may_decide(ctx), m.ApprovalRequest.status == "pending"))
    month_of = func.to_char(I.invoice_on, text("'YYYY-MM'"))
    trend = {x["m"]: x["v"] for x in rows(db, select(month_of.label("m"), total(I.subtotal).label("v")).where(*mine, I.invoice_on > t - timedelta(days=366)).group_by(month_of))}
    keys, y, mo = [], t.year, t.month
    for _ in range(12):
        keys.insert(0, f"{y}-{mo:02d}")
        y, mo = (y, mo - 1) if mo > 1 else (y - 1, 12)
    card = lambda key, label, value, link, icon, **more: dict(key=key, label=label, value=value, link=link, icon=icon, **more)
    inv = f"{S}/invoices?"
    return dict(cards=[
        card("today", "Sales today", day, inv + rng(t, t).lstrip("&"), "indian-rupee", kind="money"), card("month", "Sales this month", month, inv + rng(t.replace(day=1), t).lstrip("&"), "calendar", kind="money"),
        card("year", "Sales this financial year", year, inv + rng(fy, t).lstrip("&"), "trending-up", kind="money", previous=before), card("target", "Of current targets reached", round(100 * got / aim, 1) if aim else None, f"{S}/targets", "target", kind="pct"),
        card("quotes", "Quotations made", quotes, f"{S}/quotations?status=pending_approval,approved,sent,accepted,converted,rejected,expired{rng(a, b)}", "file-text"), card("worth", "Value of those quotations", worth, f"{S}/quotations?status=pending_approval,approved,sent,accepted,converted,rejected,expired{rng(a, b)}", "file-text", kind="money"),
        card("sure", "Confirmed orders open", sure, f"{S}/orders?sure=1", "shopping-cart"), card("sure_worth", "Value of open orders", sure_worth, f"{S}/orders?open=1", "shopping-cart", kind="money"),
        card("hold", "Orders not confirmed", hold, f"{S}/orders?status=draft,pending_approval", "hourglass", tone="warn" if hold else None), card("ship", "Orders to dispatch", sent, f"{S}/orders?pending=1", "truck"),
        card("owed", "To collect", owed, f"{S}/invoices?unpaid=1", "wallet", kind="money"), card("late", "Past the due date", late, f"{S}/invoices?overdue=1", "alarm-clock", kind="money", tone="bad" if late else None),
        card("approve", "Waiting for your approval", waiting, "/app/approvals", "stamp", tone="warn" if waiting else None)], owing=owing, trend=[dict(label=k, value=trend.get(k, ZERO)) for k in keys], companies=companies(ctx, a, b))


def companies(ctx, a, b):
    """Sales of each company this person may work in."""
    E, Z = m.EmployeeProfile, m.Company
    ids = list(ctx.db.scalars(select(E.company_id).join(m.Role, m.Role.id == E.role_id).where(E.user_id == ctx.uid, E.active, m.Role.scope == "all")))
    if len(ids) < 2 or ctx.role.scope != "all":
        return []
    return rows(ctx.db, select(Z.id, Z.name.label("label"), total(I.subtotal).label("value")).outerjoin(I, and_(I.company_id == Z.id, I.invoice_on.between(a, b))).where(Z.id.in_(ids)).group_by(Z.id, Z.name).order_by(total(I.subtotal).desc()))


def lead_funnel(ctx, source_id, segment_id):  # M05
    stage = {"new": ("new", "assigned", "contacted"), "qualified": ("qualified",), "quotation": ("proposal", "negotiation"), "order": ("won",), "lost": ("lost",)}
    more = [*([L.source_id == source_id] if source_id else []), *([L.product_id.in_(select(P.id).where(P.category_id == segment_id))] if segment_id else [])]
    x = one(ctx.db, *[n(L.status.in_(v)) for v in stage.values()], n(and_(L.owner_id.is_(None), L.status.not_in(("won", "lost")))), where=[L.company_id == ctx.cid, *ctx.mine(L.owner_id, L.created_by), *more], frm=L)
    pick = (f"&source_id={source_id}" if source_id else "") + (f"&segment_id={segment_id}" if segment_id else "")
    out = [dict(key=k, label=t, value=v, link=f"{S}/leads?status={','.join(stage[k])}{pick}") for (k, t), v in zip((("new", "New"), ("qualified", "Qualified"), ("quotation", "Quotation"), ("order", "Order"), ("lost", "Lost")), x)]
    out.insert(1, dict(key="unassigned", label="Unassigned", value=x[5], link=f"{S}/leads?unassigned=1&status=new,assigned,contacted,qualified,proposal,negotiation{pick}"))
    return out


def lead_groups(ctx):  # M05
    """How many leads each channel and each segment brought. Choosing one shows its own funnel."""
    mine, C = [L.company_id == ctx.cid, *ctx.mine(L.owner_id, L.created_by)], m.LeadSource
    def by(M, q):
        return rows(ctx.db, q.where(*mine).group_by(M.id, M.name).order_by(n().desc(), M.name).limit(8))
    return dict(channel=by(C, select(C.id, func.coalesce(C.name, "Not set").label("label"), n().label("value")).select_from(L).outerjoin(C, C.id == L.source_id)),
                segment=by(G, select(G.id, func.coalesce(G.name, "Not set").label("label"), n().label("value")).select_from(L).outerjoin(P, P.id == L.product_id).outerjoin(G, G.id == P.category_id)))


def follow_up(ctx):  # M05
    late = [A.company_id == ctx.cid, A.status == "open", A.due_at < now(), *ctx.mine(A.owner_id)]
    hours = float(ctx.setting("lead_sla_hours"))
    cold = [L.company_id == ctx.cid, L.priority == "high", L.first_contact_at.is_(None), L.status.in_(("new", "assigned")), L.created_at < now() - timedelta(hours=hours), *ctx.mine(L.owner_id, L.created_by)]
    acts = rows(ctx.db, select(A.id, A.subject, A.due_at, A.lead_id, A.customer_id, U.name.label("person"), func.coalesce(K.name, L.name).label("party")).join(U, U.id == A.owner_id).outerjoin(K, K.id == A.customer_id).outerjoin(L, L.id == A.lead_id).where(*late).order_by(A.due_at).limit(5))
    leads = rows(ctx.db, select(L.id, L.name, L.created_at, U.name.label("person")).outerjoin(U, U.id == L.owner_id).where(*cold).order_by(L.created_at).limit(5))
    count = lambda M, w: ctx.db.scalar(select(func.count()).select_from(M).where(*w))
    return dict(late=count(A, late), cold=count(L, cold), hours=hours, leads=[x | dict(link=f"{S}/leads/{x['id']}") for x in leads],
                activities=[x | dict(link=f"{S}/leads/{x['lead_id']}" if x["lead_id"] else f"{S}/customers/{x['customer_id']}" if x["customer_id"] else None) for x in acts])


def quotation_pipeline(ctx, a, b):  # M06
    t, r, l = date.today(), rng(a, b), f"{S}/quotations?"
    made = Q.quote_on.between(a, b)
    live, soon, yes, no, gone = one(ctx.db, n(Q.status.in_(("draft", "pending_approval", "approved", "sent"))), n(and_(Q.status.in_(("approved", "sent")), Q.valid_until.between(t, t + timedelta(days=7)))),
                                    n(and_(made, Q.status.in_(("accepted", "converted")))), n(and_(made, Q.status == "rejected")), n(and_(made, Q.status == "expired")), where=[Q.company_id == ctx.cid, *ctx.mine(Q.owner_id, Q.created_by)], frm=Q)
    ended = yes + no + gone
    return dict(rate=round(100 * yes / ended) if ended else None, items=[dict(key="open", label="Open", value=live, link=l + "status=draft,pending_approval,approved,sent"), dict(key="soon", label="Expiring in 7 days", value=soon, link=l + "ending=1"),
                dict(key="yes", label="Accepted", value=yes, link=l + "status=accepted,converted" + r), dict(key="no", label="Rejected", value=no, link=l + "status=rejected" + r), dict(key="lost", label="Lost, ran out of time", value=gone, link=l + "status=expired" + r)])


def open_orders(ctx):  # M06
    c = order_sql(ctx)
    keys = (("sure", "Confirmed"), ("held", "Reserved in full"), ("part", "Partly fulfilled"), ("credit", "Blocked by credit"), ("pending", "Pending dispatch"))
    x = one(ctx.db, *[n(c[k]) for k, _ in keys], where=[O.company_id == ctx.cid, *ctx.mine(O.owner_id, O.created_by)], frm=O.__table__.join(K.__table__, K.id == O.customer_id))
    return [dict(key=k, label=t, value=v, link=f"{S}/orders?{k}=1") for (k, t), v in zip(keys, x)]


def short_lines(ctx, unasked=False):
    """Which order lines wait for stock. With unasked, only those that led to no purchase request."""
    H, HI = m.PurchaseRequisition, m.PurchaseRequisitionItem
    asked = select(HI.id).join(H, H.id == HI.requisition_id).where(HI.sales_order_item_id == OI.id, H.status.not_in(("rejected", "cancelled"))).correlate(OI).exists()
    return [O.company_id == ctx.cid, O.status.in_(stock.OPEN_ORDER), OI.qty - OI.dispatched - OI.reserved > 0, *ctx.mine(O.owner_id, O.created_by), *([~asked] if unasked else [])]


def waiting_count(ctx, unasked=False):
    return ctx.db.scalar(select(func.count()).select_from(OI).join(O, O.id == OI.order_id).where(*short_lines(ctx, unasked)))


def waiting_lines(ctx, limit=500, skip=0, unasked=False):
    """M10 and M08: each order line without stock, the request it led to, and the purchase order behind that."""
    H, HI, X = m.PurchaseRequisition, m.PurchaseRequisitionItem, m.PurchaseOrder
    left = OI.qty - OI.dispatched - OI.reserved
    out = rows(ctx.db, select(OI.id, O.id.label("order_id"), O.no, O.confirmed_at, O.deliver_by, K.name.label("customer"), U.name.label("person"), P.name.label("product"), P.id.label("product_id"), O.warehouse_id, OI.qty, OI.reserved, left.label("missing"))
               .join(O, O.id == OI.order_id).join(K, K.id == O.customer_id).join(P, P.id == OI.product_id).join(U, U.id == O.owner_id)
               .where(*short_lines(ctx, unasked)).order_by(O.confirmed_at, OI.id).limit(limit).offset(skip))
    if not out:
        return []
    asked = {}
    for x in rows(ctx.db, select(HI.sales_order_item_id.label("line"), H.id, H.no, H.status).join(H, H.id == HI.requisition_id).where(HI.sales_order_item_id.in_([x["id"] for x in out]), H.status.not_in(("rejected", "cancelled"))).order_by(H.id)):
        asked[x["line"]] = x
    bought = {}
    for x in rows(ctx.db, select(X.requisition_id, X.no, X.status, func.coalesce(X.promised_on, X.expected_on).label("due")).where(X.requisition_id.in_([x["id"] for x in asked.values()] or [0]), X.status != "cancelled").order_by(X.id)):
        bought[x["requisition_id"]] = x
    come = stock.incoming(ctx.db, ctx.cid, [x["product_id"] for x in out])
    for x in out:
        r = asked.get(x["id"])
        o = bought.get(r["id"]) if r else None
        x.update(request=r and r["no"], request_status=r and r["status"], purchase=o and o["no"], purchase_status=o and o["status"], due=o and o["due"], incoming=come[x["product_id"]], link=f"/app/doc/order/{x['order_id']}")
    return out


def stock_now(ctx):  # M10 and M08
    free, held = one(ctx.db, total(B.on_hand - B.reserved - B.blocked), total(B.reserved), where=[B.company_id == ctx.cid, *ctx.in_wh(B.warehouse_id)])
    X, XI = m.PurchaseOrder, m.PurchaseOrderItem
    come = ctx.db.scalar(select(total(func.greatest(XI.qty - XI.received, 0))).join(X, X.id == XI.po_id).where(X.company_id == ctx.cid, X.status.in_(stock.OPEN_PO[2:])))
    return dict(available=free, reserved=held, incoming=come, count=waiting_count(ctx), rows=waiting_lines(ctx, 5))


def credit_gate(ctx):  # M07
    db, C, t = ctx.db, ctx.cid, date.today()
    days, window, pct = int(ctx.setting("credit_block_days") or 0), int(ctx.setting("cash_discount_days") or 0), D(str(ctx.setting("cash_discount_pct") or 0))
    owed = select(I.customer_id, total(OWED).label("owed"), total(OWED, I.invoice_on < t - timedelta(days=days)).label("late"), total(OWED, I.invoice_on < t - timedelta(days=int(days * 0.8))).label("soon")).where(I.company_id == C, OWED > 0).group_by(I.customer_id).subquery()
    going = select(O.customer_id, total(O.total).label("going")).where(O.company_id == C, O.status.in_(("confirmed", "processing"))).group_by(O.customer_id).subquery()
    used = func.coalesce(owed.c.owed, 0) + func.coalesce(going.c.going, 0)
    out = []
    for x in rows(db, select(K.id, K.name, K.credit_limit, func.coalesce(owed.c.owed, 0).label("owed"), func.coalesce(owed.c.late, 0).label("late"), func.coalesce(owed.c.soon, 0).label("soon"), used.label("used")).outerjoin(owed, owed.c.customer_id == K.id).outerjoin(going, going.c.customer_id == K.id)
                  .where(K.company_id == C, K.active, used > 0, *ctx.mine(K.owner_id, K.created_by))):
        cap, late = x["credit_limit"] or ZERO, x["late"] if days else ZERO
        over = max(x["used"] - cap, ZERO) if cap else ZERO
        near = (days and x["soon"] > 0) or (cap and x["used"] >= cap * D("0.8"))
        if late > 0 or over > 0 or near:
            out.append(dict(id=x["id"], name=x["name"], owed=x["owed"], state="blocked" if late > 0 or over > 0 else "near", release=max(late, over), link=f"{S}/invoices?customer_id={x['id']}&{'past_credit' if late > 0 else 'unpaid'}=1"))
    out.sort(key=lambda x: (x["state"] != "blocked", -x["release"], -x["owed"]))
    ends = I.invoice_on + window
    offers = rows(db, select(I.id, I.no, K.name.label("customer"), ends.label("until"), OWED.label("owed")).join(K, K.id == I.customer_id).where(I.company_id == C, I.kind == "goods", OWED > 0, I.paid == 0, ends.between(t, t + timedelta(days=5)), *ctx.mine(I.owner_id)).order_by(ends).limit(5)) if window and pct else []
    return dict(blocked=sum(x["state"] == "blocked" for x in out), near=sum(x["state"] == "near" for x in out), release=sum((x["release"] for x in out), ZERO), customers=out[:6], days=days, pct=pct,
                offers=[x | dict(saves=round(x["owed"] * pct / 100, 2), link=f"/app/doc/invoice/{x['id']}") for x in offers])


def team(ctx, a, b):  # M16
    db, C = ctx.db, ctx.cid
    sold = [I.company_id == C, I.invoice_on.between(a, b), *ctx.mine(I.owner_id)]
    got = {x["id"]: x for x in rows(db, select(U.id, U.name, total(I.subtotal).label("sales"), n().label("invoices")).join(I, I.owner_id == U.id).where(*sold).group_by(U.id, U.name))}
    X, Y = m.Receipt, m.ReceiptAllocation
    paid = {x["id"]: x for x in rows(db, select(U.id, U.name, total(Y.amount).label("collected")).join(I, I.owner_id == U.id).join(Y, Y.invoice_id == I.id).join(X, X.id == Y.receipt_id).where(I.company_id == C, X.status == "posted", X.received_on.between(a, b), *ctx.mine(I.owner_id)).group_by(U.id, U.name))}
    goals = targets("current", ctx)["items"]
    aim = {t["user_id"]: t for t in goals if t["user_id"] and t["metric"] == "revenue" and not t["product"] and not t["segment"]}
    names = {**{k: v["name"] for k, v in got.items()}, **{k: v["name"] for k, v in paid.items()}, **{k: v["who"] for k, v in aim.items()}}
    all_in = sum((x["collected"] for x in paid.values()), ZERO)
    people = [dict(id=u, name=name, sales=got.get(u, {}).get("sales", ZERO), invoices=got.get(u, {}).get("invoices", 0), collected=(c := paid.get(u, {}).get("collected", ZERO)), share=round(100 * c / all_in, 1) if all_in else None,
                   target=aim[u]["target"] if u in aim else None, pct=aim[u]["pct"] if u in aim else None, link=f"{S}/invoices?owner_id={u}{rng(a, b)}") for u, name in names.items()]
    def line(id, label, key):
        out = rows(db, select(id.label("id"), label.label("label"), total(II.amount).label("value")).select_from(II).join(I, I.id == II.invoice_id).join(P, P.id == II.product_id).outerjoin(G, G.id == P.category_id).where(*sold).group_by(id, label).order_by(total(II.amount).desc()).limit(10))
        return [x | dict(link=f"{S}/invoices?{key}={x['id']}{rng(a, b)}" if x["id"] else None) for x in out]
    return dict(people=sorted(people, key=lambda x: -x["sales"]), products=line(P.id, P.name, "product_id"), segments=line(G.id, func.coalesce(G.name, "Not set"), "segment_id"), targets=goals)


def is_dealer(ctx):
    E = m.EmployeeProfile
    return or_(func.lower(K.category) == "dealer", K.id.in_(select(E.customer_id).where(E.company_id == ctx.cid, E.customer_id.is_not(None))))


def dealer_sql(ctx):
    """M18: the dealer orders of a company, and when each clock starts and stops under the rule the client chose."""
    H, rule = m.StatusHistory, ctx.setting("dealer_fill_rule")
    ends = "completed" if rule == "received_delivered" else "dispatched"
    done = select(func.min(H.at)).where(H.company_id == O.company_id, H.doc_type == "order", H.doc_id == O.id, H.to_status == ends).correlate(O).scalar_subquery()
    return rule, O.confirmed_at if rule == "confirmed_dispatched" else O.created_at, done, [O.company_id == ctx.cid, O.status != "cancelled", is_dealer(ctx), *ctx.mine(O.owner_id, O.created_by)]


TO_FILL = O.status.in_(("draft", "pending_approval", *stock.OPEN_ORDER))


def dealer_orders(ctx, limit=25, skip=0, waiting=False):
    rule, start, done, where = dealer_sql(ctx)
    took = func.extract("epoch", func.coalesce(done, func.now()) - start) / 3600
    out = rows(ctx.db, select(O.id, O.no, O.created_at, O.total, O.status, K.name.label("customer"), U.name.label("person"), done.label("filled_at"), took.label("hours")).join(K, K.id == O.customer_id).join(U, U.id == O.owner_id)
               .where(*where, *([TO_FILL] if waiting else [])).order_by(O.id.desc()).limit(limit).offset(skip))
    return [x | dict(hours=round(float(x["hours"]), 1) if rule and x["hours"] is not None else None, link=f"/app/doc/order/{x['id']}") for x in out]


def dealers_now(ctx, a, b):  # M18
    """No time to fill is worked out until the client has said how it is counted (Rules and company)."""
    rule, start, done, where = dealer_sql(ctx)
    got, wait, every = one(ctx.db, n(func.date(O.created_at).between(a, b)), n(TO_FILL), n(), where=where, frm=O.__table__.join(K.__table__, K.id == O.customer_id))
    hours = None
    if rule:
        x = select((func.extract("epoch", done - start) / 3600).label("h"), done.label("at")).join(K, K.id == O.customer_id).where(*where, O.status.in_(("dispatched", "completed"))).subquery()
        hours = ctx.db.scalar(select(func.avg(x.c.h)).where(func.date(x.c.at).between(a, b)))
    return dict(received=got, waiting=wait, all=every, rule=rule, hours=round(float(hours), 1) if hours is not None else None, rows=dealer_orders(ctx, 4, waiting=True))


def price_guide(ctx, search="", limit=6):
    """M04 prices with the demand figures of M01. Advice only: nothing here changes a price."""
    db, C, t = ctx.db, ctx.cid, date.today()
    new, old = func.coalesce(func.sum(II.qty).filter(I.invoice_on > t - timedelta(days=30)), 0), func.coalesce(func.sum(II.qty).filter(I.invoice_on <= t - timedelta(days=30)), 0)
    asked = select(II.product_id, new.label("new"), old.label("old")).join(I, I.id == II.invoice_id).where(I.company_id == C, I.invoice_on > t - timedelta(days=60)).group_by(II.product_id).subquery()
    words = [or_(P.name.ilike(f"%{w}%"), P.sku.ilike(f"%{w}%")) for w in search.split()[:5]]
    found = db.execute(select(P, func.coalesce(asked.c.new, 0), func.coalesce(asked.c.old, 0)).outerjoin(asked, asked.c.product_id == P.id).where(P.active, *words).order_by(func.coalesce(asked.c.new, 0).desc(), P.name).limit(limit)).all()
    ids = [p.id for p, _, _ in found]
    last = {x["product_id"]: x for x in rows(db, select(II.product_id, (II.amount / II.qty).label("rate"), I.invoice_on).join(I, I.id == II.invoice_id).where(I.company_id == C, II.product_id.in_(ids), II.qty > 0).distinct(II.product_id).order_by(II.product_id, I.invoice_on.desc(), II.id.desc()))}
    cost = {x["product_id"]: x["cost"] for x in rows(db, select(B.product_id, (func.sum(B.value) / func.nullif(func.sum(B.on_hand), 0)).label("cost")).where(B.company_id == C, B.product_id.in_(ids)).group_by(B.product_id))}
    out = []
    for p, a, b in found:
        price, rate = price_for(ctx, p, None, 1) or None, last.get(p.id, {}).get("rate")
        base, per = rate or price, cost.get(p.id) or p.standard_cost
        out.append(dict(id=p.id, sku=p.sku, name=p.name, price=price, last=rate and round(rate, 2), last_on=last.get(p.id, {}).get("invoice_on"), margin=round(100 * (base - per) / base, 1) if base and per else None, sold=a, before=b, trend="up" if a > b else "down" if a < b else "same"))
    return out


@api.get("/dashboards/sales")
def sales(period: Period = "month", source_id: int | None = None, segment_id: int | None = None, ctx: Ctx = manager):
    """Each widget is read on its own, so one that fails is reported in `failed` and the others still answer."""
    a, b, _, _ = span(period)

    def goals():
        t = team(ctx, a, b)
        return t | {"people": t["people"][:6], "targets": [x for x in t["targets"] if x["product"] or x["segment"]]}
    parts = {"glance": lambda: glance(ctx, a, b), "funnel": lambda: lead_funnel(ctx, source_id, segment_id), "groups": lambda: lead_groups(ctx), "follow": lambda: follow_up(ctx), "quotes": lambda: quotation_pipeline(ctx, a, b), "orders": lambda: open_orders(ctx),
             "stock": lambda: stock_now(ctx), "credit": lambda: credit_gate(ctx), "team": goals, "dealers": lambda: dealers_now(ctx, a, b), "prices": lambda: price_guide(ctx)}
    out, failed = {"from": a, "to": b}, []
    for key, read in parts.items():
        try:
            with ctx.db.begin_nested():
                out[key] = read()
        except HTTPException:
            raise
        except Exception:
            log.exception("Sales dashboard: %s could not be read", key)
            out[key] = None
            failed.append(key)
    return out | {"failed": failed}


@api.get("/sales/backorders")
def backorders(page: int = Query(1, ge=1), size: int = Query(50, ge=1, le=200), unasked: bool = False, ctx: Ctx = manager):
    return {"items": waiting_lines(ctx, size, (page - 1) * size, unasked), "total": waiting_count(ctx, unasked), "page": page, "size": size}


@api.get("/sales/team")
def team_page(period: Period = "month", ctx: Ctx = manager):
    a, b, _, _ = span(period)
    return team(ctx, a, b) | {"from": a, "to": b}


@api.get("/sales/dealer-orders")
def dealer_desk(period: Period = "month", page: int = Query(1, ge=1), size: int = Query(50, ge=1, le=200), waiting: bool = False, ctx: Ctx = manager):
    a, b, _, _ = span(period)
    d = dealers_now(ctx, a, b)
    return d | {"items": dealer_orders(ctx, size, (page - 1) * size, waiting), "total": d["waiting"] if waiting else d["all"], "page": page, "size": size}


@api.get("/sales/prices")
def prices(search: str = "", ctx: Ctx = manager):
    return {"items": price_guide(ctx, search, 12)}


@api.get("/sales/prices/{id}")
def price_history(id: int, ctx: Ctx = manager):
    p = ctx.db.get(P, id) or fail("Not found", 404)
    return dict(id=p.id, name=p.name, sku=p.sku, items=rows(ctx.db, select(II.id, I.no, I.id.label("invoice_id"), I.invoice_on, K.name.label("customer"), II.qty, (II.amount / func.nullif(II.qty, 0)).label("rate")).join(I, I.id == II.invoice_id).join(K, K.id == I.customer_id)
                                                          .where(I.company_id == ctx.cid, II.product_id == id, *ctx.mine(I.owner_id)).order_by(I.invoice_on.desc(), II.id.desc()).limit(20)))


# ---------------------------------------------------------------- D4 Employee and Field Sales
def my_day(ctx, visits, goals):
    """What a field employee looks at first. Only their own work is counted."""
    db, C, me, t = ctx.db, ctx.cid, ctx.uid, date.today()
    on = lambda *s: sum(func_date(v["planned_at"]) == t and v["status"] in s for v in visits)
    orders, worth = one(db, n(), total(O.total), where=[O.company_id == C, O.owner_id == me, O.order_on == t, O.status != "cancelled"], frm=O)
    day, month = one(db, total(I.subtotal, I.invoice_on == t), total(I.subtotal), where=[I.company_id == C, I.owner_id == me, I.invoice_on >= t.replace(day=1), I.invoice_on <= t], frm=I)
    aims = [g for g in goals if g["metric"] == "revenue" and not g["product"] and not g["segment"]]
    aim, got = sum((g["target"] for g in aims), ZERO), sum((g["achieved"] for g in aims), ZERO)
    Z = m.ApprovalRequest
    asked = db.scalar(select(func.count()).select_from(Z).where(Z.company_id == C, Z.requested_by == me, Z.status == "pending"))
    seen = f"{S}/visits?tab=list&from={t}&to={t}"
    card = lambda key, label, value, link, kind=None: dict(key=key, label=label, value=value, link=link, kind=kind)
    return [card("visits", "Visits today", on("planned", "in_progress", "completed", "unsuccessful"), seen), card("done", "Visits completed", on("completed"), f"{seen}&status=completed"), card("left", "Visits left", on("planned", "in_progress"), f"{seen}&status=planned,in_progress"),
            card("orders", "My orders today", orders, f"{S}/orders?from={t}&to={t}&owner_id={me}"), card("worth", "Value of those orders", worth, f"{S}/orders?from={t}&to={t}&owner_id={me}", "money"),
            card("day", "My sales today", day, f"{S}/invoices?from={t}&to={t}&owner_id={me}", "money"), card("month", "My sales this month", month, f"{S}/invoices?from={t.replace(day=1)}&to={t}&owner_id={me}", "money"),
            card("target", "Of my target reached", round(100 * got / aim, 1) if aim else None, f"{S}/targets", "pct"), card("asked", "Waiting for approval", asked, None)]


def func_date(v):
    """The company's day of a moment."""
    return v.astimezone().date() if v else None


@api.get("/dashboards/sales/me")
def mine(period: str = "month", ctx: Ctx = seller):
    db, C, me, t, (a, b, _, _) = ctx.db, ctx.cid, ctx.uid, date.today(), span(period)
    party = func.coalesce(K.name, L.name).label("party")
    seen = select(V.id, V.no, V.planned_at, V.status, V.purpose, V.in_at, V.out_at, V.user_id, V.customer_id, V.outcome, V.notes, V.next_followup_on, V.in_lat.is_not(None).label("placed"), party).outerjoin(K, K.id == V.customer_id).outerjoin(L, L.id == V.lead_id).where(V.company_id == C, V.user_id == me)
    # M05 and M17: today. M15: the attendance mark is read from /hr/today.
    visits = rows(db, seen.where(V.status != "cancelled", or_(func.date(V.planned_at) == t, V.status == "in_progress")).order_by(V.route_order, V.planned_at))
    todo = rows(db, select(A.id, A.kind, A.subject, A.due_at, A.priority, A.lead_id, A.customer_id, party).outerjoin(K, K.id == A.customer_id).outerjoin(L, L.id == A.lead_id)
                .where(A.company_id == C, A.owner_id == me, A.status == "open", A.due_at < datetime.combine(t + timedelta(days=1), datetime.min.time()).astimezone()).order_by(A.due_at).limit(12))
    F = m.Attachment
    log = rows(db, seen.add_columns(select(func.count()).where(F.company_id == C, F.entity == "visit", F.entity_id == V.id).correlate(V).scalar_subquery().label("files")).where(V.in_at.is_not(None)).order_by(V.in_at.desc()).limit(5))  # M17
    quotes = rows(db, select(Q.id, Q.no, Q.total, Q.status, Q.created_at, K.name.label("customer")).join(K, K.id == Q.customer_id).where(Q.company_id == C, Q.owner_id == me, Q.status != "superseded").order_by(Q.id.desc()).limit(4))
    orders = rows(db, select(O.id, O.no, O.total, O.status, O.created_at, K.name.label("customer")).join(K, K.id == O.customer_id).where(O.company_id == C, O.owner_id == me).order_by(O.id.desc()).limit(4))
    drafts = [dict(id=x.id, no=x.no, total=x.amount, status=x.status, created_at=x.created_at, customer=x.title.removeprefix("Estimate for "), type="estimate") for x in find(ctx, "estimate", R.user_id == me, limit=4)]
    papers = sorted([*drafts, *(x | {"type": "quotation"} for x in quotes), *(x | {"type": "order"} for x in orders)], key=lambda x: x["created_at"], reverse=True)[:6]  # M06
    sold = rows(db, select(P.id, P.name.label("label"), total(II.amount).label("value")).join(I, I.id == II.invoice_id).join(P, P.id == II.product_id).where(I.company_id == C, I.owner_id == me, I.invoice_on.between(a, b)).group_by(P.id, P.name).order_by(total(II.amount).desc()).limit(7))
    buyers = rows(db, select(K.id, K.name.label("label"), total(I.subtotal).label("value")).join(K, K.id == I.customer_id).where(I.company_id == C, I.owner_id == me, I.invoice_on.between(a, b)).group_by(K.id, K.name).order_by(total(I.subtotal).desc()).limit(6))
    N = m.IncentiveRun
    earned = rows(db, select(N.id, N.no, N.amount, N.status).where(N.company_id == C, N.user_id == me).order_by(N.id.desc()).limit(4))
    goals = [x for x in targets("current", ctx)["items"] if x["user_id"] == me]  # M16, one's own only
    clash = [dict(id=x.id, title=x.title, why=x.data.get("about"), at=x.created_at, choices=choices(x)) for x in find(ctx, "conflict", R.user_id == me, R.status == "open", limit=10)]  # M29
    return {"from": a, "to": b, "name": ctx.user.name, "visits": visits, "todo": todo, "log": log, "papers": papers, "products": [x | {"link": f"{S}/invoices?product_id={x['id']}&owner_id={me}{rng(a, b)}"} for x in sold], "buyers": [x | {"link": f"{S}/customers/{x['id']}"} for x in buyers], "cards": my_day(ctx, visits, goals), "targets": goals, "incentives": earned, "conflicts": clash, "can": {"visit": ctx.can("visit.edit")}}


@api.get("/sales/parties")
def parties(search: str = "", ctx: Ctx = need("customer.view")):
    """M07: what each customer or dealer owes, by age. A salesperson sees their own customers only."""
    t = date.today()
    age = t - I.invoice_on
    owed = select(I.customer_id, total(OWED).label("owed"), *[total(OWED, c).label(k) for k, c in (("a", age <= 15), ("b", age.between(16, 30)), ("c", age.between(31, 60)), ("d", age > 60))]).where(I.company_id == ctx.cid, OWED > 0).group_by(I.customer_id).subquery()
    words = [or_(K.name.ilike(f"%{w}%"), K.phone.ilike(f"%{w}%"), K.city.ilike(f"%{w}%")) for w in search.split()[:5]]
    return {"items": [x | {"dealer": bool(x["dealer"])} for x in rows(ctx.db, select(K.id, K.name, K.city, K.phone, is_dealer(ctx).label("dealer"), *[func.coalesce(owed.c[k], 0).label(k) for k in ("owed", "a", "b", "c", "d")]).outerjoin(owed, owed.c.customer_id == K.id)
                                                                      .where(K.company_id == ctx.cid, K.active, *words, *ctx.mine(K.owner_id, K.created_by)).order_by((func.lower(K.name) == search.strip().lower()).desc(), func.coalesce(owed.c.owed, 0).desc(), K.name).limit(8))]}


@api.get("/sales/pocket")
def pocket(ctx: Ctx = need("order.edit", "quotation.edit")):
    """M17 and M29: what a phone keeps to write an order without internet. One's own customers with their credit, and every product with its price and free stock."""
    db, t, X, Y = ctx.db, date.today(), m.PriceList, m.PriceListItem
    ctx.require("customer.view")
    price = dict(db.execute(select(Y.product_id, Y.price).distinct(Y.product_id).join(X, X.id == Y.price_list_id).where(X.company_id == ctx.cid, X.active, X.customer_id.is_(None), X.customer_category.is_(None), Y.min_qty <= 1, or_(X.starts_on.is_(None), X.starts_on <= t), or_(X.ends_on.is_(None), X.ends_on >= t)).order_by(Y.product_id, Y.min_qty.desc())).all())
    free = {}
    for pid, wid, n in db.execute(select(B.product_id, B.warehouse_id, B.on_hand - B.reserved - B.blocked).join(W, W.id == B.warehouse_id).where(B.company_id == ctx.cid, W.active)):
        free.setdefault(pid, {})[wid] = n
    days = int(ctx.setting("credit_block_days") or 0)
    owed = select(I.customer_id, total(OWED).label("owed"), total(OWED, I.invoice_on < t - timedelta(days=days)).label("late")).where(I.company_id == ctx.cid, OWED > 0).group_by(I.customer_id).subquery()
    going = select(O.customer_id, total(O.total).label("going")).where(O.company_id == ctx.cid, O.status.in_(("confirmed", "processing"))).group_by(O.customer_id).subquery()
    who = db.execute(select(K.id, K.name, K.code, K.phone, K.city, K.credit_limit, K.email, func.coalesce(owed.c.owed, 0), func.coalesce(owed.c.late, 0), func.coalesce(going.c.going, 0)).outerjoin(owed, owed.c.customer_id == K.id).outerjoin(going, going.c.customer_id == K.id)
                     .where(K.company_id == ctx.cid, K.active, *ctx.mine(K.owner_id, K.created_by)).order_by(K.name).limit(2000)).all()
    return {"at": now(), "customers": [dict(id=i, name=n, code=c, phone=ph, city=ci, limit=li, email=em, owed=o, overdue=la if days else 0, open_orders=g) for i, n, c, ph, ci, li, em, o, la, g in who],
            "products": [dict(id=p.id, name=p.name, sku=p.sku, price=price.get(p.id, p.list_price), tax_rate=p.tax_rate, max_discount=p.max_discount, free=free.get(p.id, {})) for p in db.scalars(select(P).where(P.active).order_by(P.name).limit(3000))]}


def party(ctx, id):
    k = ctx.get(K, id)
    ctx.check_owner(k.owner_id, k.created_by)
    return k


@api.get("/customers/{id}/ledger")
def ledger(id: int, export: str = "", via: str | None = None, ctx: Ctx = need("customer.view")):
    """M11: bills, payments and credits in date order with the running balance. Also as a PDF."""
    from types import SimpleNamespace

    from .dealer_api import ledger_of
    k = party(ctx, id)
    d = ledger_of(ctx, k.id)
    if export:
        from .export import table_file
        cols = [SimpleNamespace(key=a, label=b, kind=c) for a, b, c in (("date", "Date", "date"), ("what", "Entry", "text"), ("no", "Number", "text"), ("billed", "Billed", "money"), ("paid", "Paid", "money"), ("balance", "Balance", "money"))]
        shared_paper(ctx, "ledger", k.id, f"Ledger of {k.name}", k.id, via)
        return table_file(f"Ledger of {k.name}", cols, d["items"][::-1], "pdf", ctx.company.name)
    return d


@api.get("/sales/stock")
def stock_and_price(search: str = "", category_id: int | None = None, brand: str = "", ctx: Ctx = need("stock.view")):
    """M10 and M04: what can be promised now, and the price to quote. To read only."""
    free = select(B.product_id, func.sum(B.on_hand - B.reserved - B.blocked).label("free")).where(B.company_id == ctx.cid).group_by(B.product_id).subquery()
    words = [or_(P.name.ilike(f"%{w}%"), P.sku.ilike(f"%{w}%"), P.brand.ilike(f"%{w}%")) for w in search.split()[:5]]
    found = ctx.db.execute(select(P, func.coalesce(free.c.free, 0)).outerjoin(free, free.c.product_id == P.id).where(P.active, *words, *([P.category_id == category_id] if category_id else []), *([P.brand == brand] if brand else [])).order_by(func.coalesce(free.c.free, 0).desc(), P.name).limit(8)).all()
    return {"items": [dict(id=p.id, sku=p.sku, name=p.name, brand=p.brand, photo=photos.link_of(p), free=f, price=price_for(ctx, p, None, 1) or None) for p, f in found]}


@api.get("/sales/stock/{id}")
def sku(id: int, customer_id: int | None = None, ctx: Ctx = need("stock.view")):
    """One product: picture, description, stock in each warehouse, and the price for everyone or for one customer."""
    p = ctx.db.get(P, id) or fail("Not found", 404)
    k = party(ctx, customer_id) if customer_id else None
    X, Y, t = m.PriceList, m.PriceListItem, date.today()
    lists = rows(ctx.db, select(Y.id, X.name, X.customer_category.label("group"), Y.min_qty, Y.price).join(X, X.id == Y.price_list_id).where(X.company_id == ctx.cid, X.active, X.customer_id.is_(None), Y.product_id == id, or_(X.starts_on.is_(None), X.starts_on <= t), or_(X.ends_on.is_(None), X.ends_on >= t)).order_by(X.name, Y.min_qty))
    return dict(id=p.id, sku=p.sku, name=p.name, tax=p.tax_rate, brand=p.brand, hsn=p.hsn, description=p.description, photo=photos.link_of(p), category=ctx.db.scalar(select(m.ProductCategory.name).where(m.ProductCategory.id == p.category_id)), customer=k.name if k else None, price=price_for(ctx, p, k, 1) or None, prices=lists, incoming=stock.incoming(ctx.db, ctx.cid, [id], include_draft=False)[id],
                places=rows(ctx.db, select(W.id, W.name, (B.on_hand - B.reserved - B.blocked).label("free"), B.reserved).join(B, B.warehouse_id == W.id).where(B.company_id == ctx.cid, B.product_id == id, W.active).order_by(W.name)))


@api.get("/sales/share")
def share(kind: str = "quotation", search: str = "", ctx: Ctx = seller):
    """M06 and M17: papers of this salesperson that can be handed to the customer."""
    if kind == "estimate":
        got = [x for x in find(ctx, "estimate", R.user_id == ctx.uid, R.status.in_(("draft", "converted")), *[or_(R.no.ilike(f"%{w}%"), R.title.ilike(f"%{w}%")) for w in search.split()[:5]], limit=40) if not needs_approval(ctx, x)]
        phone, at = dict(ctx.db.execute(select(K.id, K.phone).where(K.id.in_([x.customer_id for x in got]))).all()), last_shared(ctx, kind, [x.id for x in got])
        return {"items": [dict(id=x.id, no=x.no, on=x.on_date, total=x.amount, status=x.status, customer=x.title.removeprefix("Estimate for "), phone=phone.get(x.customer_id), shared_at=at.get(x.id)) for x in got]}
    M, on = {"quotation": (Q, Q.quote_on), "order": (O, O.order_on), "invoice": (I, I.invoice_on)}.get(kind) or fail("Not found", 404)
    who = ctx.mine(M.owner_id) if M is I else ctx.mine(M.owner_id, M.created_by)
    words = [or_(M.no.ilike(f"%{w}%"), K.name.ilike(f"%{w}%")) for w in search.split()[:5]]
    ok = [M.status.in_(("approved", "sent", "accepted", "converted"))] if M is Q else [M.status.not_in(("draft", "pending_approval", "cancelled"))]
    got = rows(ctx.db, select(M.id, M.no, on.label("on"), M.total, M.status, K.name.label("customer"), K.phone).join(K, K.id == M.customer_id).where(M.company_id == ctx.cid, *ok, *words, *who).order_by(M.id.desc()).limit(40))
    at = last_shared(ctx, kind, [x["id"] for x in got])
    return {"items": [x | {"shared_at": at.get(x["id"])} for x in got]}
