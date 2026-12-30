"""Background work: reminders, escalations, expiries, nightly snapshots, and outgoing e-mail."""
import base64
import logging
import smtplib
from datetime import date, timedelta
from email.message import EmailMessage
from email.utils import formataddr
from html import escape

import httpx
from sqlalchemy import func, literal, select, text, update
from sqlalchemy.dialects.postgresql import insert

from . import auditor, crm, factory, mis, models as m, people, perf, stock, treasury, workshop
from .core import BEFORE_COMMIT, build_ctx, notify, now, set_status
from .db import SessionLocal, settings
from .dealer_api import statements_ready
from .purchase_api import performance
from .stock_desk import below_zero, gate_shut
from .sales_api import align

log = logging.getLogger("erp.jobs")


def system_ctx(db, company):
    """Jobs act as the company's owner so the audit trail always has a person or a clear source."""
    P = m.EmployeeProfile
    uid = db.scalar(select(P.user_id).join(m.Role, m.Role.id == P.role_id).where(P.company_id == company.id, P.active, m.Role.key.in_(("owner", "admin"))).order_by(m.Role.id).limit(1))
    return build_ctx(db, uid, company.id) if uid else None


def manager_of(db, cid, uid):
    return db.scalar(select(m.EmployeeProfile.manager_id).where(m.EmployeeProfile.company_id == cid, m.EmployeeProfile.user_id == uid))


def sweep(ctx):
    db, cid, today, t = ctx.db, ctx.cid, date.today(), now()
    align(ctx)
    statements_ready(ctx)
    below_zero(ctx)
    gate_shut(ctx)
    people.remind(ctx)
    perf.remind(ctx)
    treasury.remind(ctx)
    factory.remind(ctx)
    workshop.remind(ctx)
    crm.remind(ctx)
    auditor.remind(ctx)
    A, L, X, V, Q, R, PO, AR = m.Activity, m.Lead, m.CollectionFollowup, m.FieldVisit, m.Quotation, m.StockReservation, m.PurchaseOrder, m.ApprovalRequest
    for a in db.scalars(select(A).where(A.company_id == cid, A.status == "open", A.due_at <= t)):
        notify(ctx, f"Due now: {a.subject}", a.notes or "", "/app/sales/followups", "warn", users=[a.owner_id], dedupe=f"due:{a.id}:{a.due_at:%m%d%H%M}")
        if not a.escalated_at and a.due_at < t - timedelta(hours=float(ctx.setting("followup_escalate_hours"))):
            a.escalated_at = t
            notify(ctx, f"Overdue follow-up: {a.subject}", "More than a day late." if ctx.setting("followup_escalate_hours") == 24 else "Past the limit.", "/app/sales/followups?overdue=1", "bad", users=[manager_of(db, cid, a.owner_id)], perm="sales.dashboard")
    sla = t - timedelta(hours=float(ctx.setting("lead_sla_hours")))
    for l in db.scalars(select(L).where(L.company_id == cid, L.priority == "high", L.first_contact_at.is_(None), L.status.in_(("new", "assigned")), L.created_at < sla)):
        notify(ctx, f"High-priority lead not contacted: {l.name}", l.interest or "", f"/app/sales/leads/{l.id}", "bad", users=[l.owner_id, manager_of(db, cid, l.owner_id)], perm="sales.dashboard", dedupe=f"sla:{l.id}")
    block, SO, SI = int(ctx.setting("credit_block_days") or 0), m.SalesOrder, m.SalesInvoice
    told = set()
    if block:  # confirmed earlier, and the customer has become overdue since. An order released with a reason stays quiet
        left = SI.total - SI.paid - SI.credited
        for o, name, late in db.execute(select(SO, m.Customer.name, func.sum(left)).join(m.Customer, m.Customer.id == SO.customer_id).join(SI, (SI.customer_id == SO.customer_id) & (SI.company_id == SO.company_id))
                                        .where(SO.company_id == cid, SO.status.in_(stock.OPEN_ORDER), SO.credit_override_by.is_(None), left > 0, SI.invoice_on < today - timedelta(days=block)).group_by(SO.id, m.Customer.name)).all():
            notify(ctx, f"Credit block: {o.no}", f"The order is confirmed, but {name} now has {late:,.2f} older than {block} days. Collect that amount first.", f"/app/doc/order/{o.id}", "bad", users=[o.owner_id], perm="sales.dashboard", dedupe=f"credit-late:{o.id}")
            told.add((o.customer_id, o.owner_id))
        # The salesperson hears it for a customer without an order too, before promising anything
        for k, late, first in db.execute(select(m.Customer, func.sum(left), func.min(SI.id)).join(SI, SI.customer_id == m.Customer.id).where(SI.company_id == cid, m.Customer.company_id == cid, m.Customer.active, m.Customer.owner_id.is_not(None), left > 0, SI.invoice_on < today - timedelta(days=block)).group_by(m.Customer.id)).all():
            if (k.id, k.owner_id) not in told:
                notify(ctx, f"Credit block: {k.name}", f"{late:,.2f} is older than {block} days. New orders are held until it is paid.", f"/app/sales/customers/{k.id}?tab=ledger", "bad", users=[k.owner_id], dedupe=f"credit-customer:{k.id}:{first}")
    for x in db.scalars(select(X).where(X.company_id == cid, X.status == "open", func.least(X.promise_on, X.next_on) <= today)):
        k = db.get(m.Customer, x.customer_id)
        notify(ctx, f"Collect from {k.name}", x.notes or "", "/app/sales/collections", "warn", users=[x.owner_id], dedupe=f"collect:{x.id}:{today}")
        if x.promise_on and x.promise_on < today - timedelta(days=2) and not x.escalated_at:
            x.escalated_at = t
            notify(ctx, f"Payment promise missed: {k.name}", f"Promised for {x.promise_on:%d %b}", "/app/sales/collections", "bad", users=[manager_of(db, cid, x.owner_id)])
    for v in db.scalars(select(V).where(V.company_id == cid, V.status == "planned", func.date(V.planned_at) == today)):
        notify(ctx, "Visit planned today", v.purpose or "", "/app/sales/visits", users=[v.user_id], dedupe=f"visit:{v.id}")
    for v in db.scalars(select(V).where(V.company_id == cid, V.status == "planned", func.date(V.planned_at) < today, func.date(V.planned_at) >= today - timedelta(days=14))):
        notify(ctx, "A planned visit did not take place", f"{v.no}, {v.purpose or ''}. Cancel it with the reason, then plan it again if it is still needed.", f"/app/doc/visit/{v.id}", "warn", users=[v.user_id, manager_of(db, cid, v.user_id)], dedupe=f"visit-missed:{v.id}")
    for q in db.scalars(select(Q).where(Q.company_id == cid, Q.status.in_(("approved", "sent")), Q.valid_until <= today + timedelta(days=2)).with_for_update(skip_locked=True)):
        if q.valid_until < today:
            set_status(ctx, q, "expired", "Validity date passed")
            notify(ctx, f"{q.no} has expired", "Revise it if the customer is still interested.", f"/app/doc/quotation/{q.id}", "warn", users=[q.owner_id])
        else:
            notify(ctx, f"{q.no} expires on {q.valid_until:%d %b}", "", f"/app/doc/quotation/{q.id}", "warn", users=[q.owner_id], dedupe=f"expiry:{q.id}")
    freed = set()
    for r in db.scalars(select(R).where(R.company_id == cid, R.status == "active", R.expires_at < t, R.qty > R.picked).with_for_update(skip_locked=True)).all():
        stock.release(ctx, r, "Reservation expired")
        o = db.get(m.SalesOrder, r.order_id)
        o_link = f"/app/doc/order/{o.id}"
        notify(ctx, f"Reservation expired on {o.no}", "The stock is free again.", o_link, "warn", users=[o.owner_id], perm="reserve.manage")
        freed.add((r.warehouse_id, r.product_id, o.id))
    due = func.coalesce(PO.promised_on, PO.expected_on)
    for o, d in db.execute(select(PO, due).where(PO.company_id == cid, PO.status.in_(("sent", "clarification", "confirmed", "partially_received")), due <= today + timedelta(days=1))):
        if d < today:
            notify(ctx, f"{o.no} is late", f"It was due on {d:%d %b}.", f"/app/doc/po/{o.id}", "bad", users=[o.buyer_id], perm="purchase.dashboard", dedupe=f"late:{o.id}:{today:%G-%V}")
            notify(ctx, f"Order {o.no} is past its delivery date", "Please update the arrival date.", f"/supplier/doc/po/{o.id}", "bad", supplier_id=o.supplier_id, dedupe=f"late-s:{o.id}:{today:%G-%V}")
        else:
            notify(ctx, f"Delivery due for {o.no}", f"{d:%d %b}", f"/supplier/doc/po/{o.id}", "warn", supplier_id=o.supplier_id, dedupe=f"soon:{o.id}:{d}")
    for a in db.scalars(select(AR).where(AR.company_id == cid, AR.status == "pending", AR.escalated_at.is_(None), AR.created_at < t - timedelta(hours=24))):
        a.escalated_at = t
        owners = db.scalars(select(m.EmployeeProfile.user_id).join(m.Role, m.Role.id == m.EmployeeProfile.role_id).where(m.EmployeeProfile.company_id == cid, m.Role.key == "owner")).all()
        notify(ctx, f"Approval waiting over a day: {a.doc_no}", a.title or "", f"/app/doc/{a.doc_type}/{a.doc_id}", "bad", users=owners)
    Y, Z = m.StockBatch, m.StockLot
    for b, name, wh in db.execute(select(Y, m.Product.name, Z.warehouse_id).join(Z, Z.batch_id == Y.id).join(m.Product, m.Product.id == Y.product_id).where(Y.company_id == cid, Z.qty > 0, Y.expires_on <= today + timedelta(days=int(ctx.setting("expiry_alert_days"))))):
        notify(ctx, f"Batch {b.batch_no} {'has expired' if b.expires_on < today else 'expires soon'}", f"{name}, {b.expires_on:%d %b %Y}", "/app/inventory/batches?state=expiring,expired", "bad" if b.expires_on < today else "warn", perm="adjust.edit", warehouse_id=wh, dedupe=f"batch:{b.id}:{today:%Y-%m}")
    F = m.Attachment
    for f in db.scalars(select(F).where(F.company_id == cid, F.entity == "supplier", F.expires_on <= today + timedelta(days=30))):
        notify(ctx, f"Document expires on {f.expires_on:%d %b}: {f.filename}", "Please upload a new copy.", "/supplier/profile", "warn", supplier_id=f.entity_id, dedupe=f"doc:{f.id}")
    db.execute(insert(m.InventoryValuation).from_select(["company_id", "on_day", "warehouse_id", "product_id", "on_hand", "value"], select(m.StockBalance.company_id, literal(today), m.StockBalance.warehouse_id, m.StockBalance.product_id, m.StockBalance.on_hand, m.StockBalance.value).where(m.StockBalance.company_id == cid))
               .on_conflict_do_update(index_elements=["on_day", "warehouse_id", "product_id"], set_={"on_hand": text("excluded.on_hand"), "value": text("excluded.value")}))
    E = m.SupplierEvaluation
    for sid, p in performance(ctx).items():
        vals = dict(on_time_pct=p.get("on_time"), quality_pct=p.get("quality"), response_pct=p.get("response"), score=p["score"])
        db.execute(insert(E).values(company_id=cid, supplier_id=sid, on_day=today, **vals).on_conflict_do_update(index_elements=["supplier_id", "on_day"], set_=vals))


def run_sweep():
    with SessionLocal() as db:
        if not db.scalar(text("select pg_try_advisory_lock(7301)")):
            return  # another server process is doing it
        try:
            for c in db.scalars(select(m.Company).where(m.Company.active)).all():
                try:
                    ctx = system_ctx(db, c)
                    if ctx:
                        for work in (sweep, mis.daily):
                            work(ctx)
                            for fn in BEFORE_COMMIT:
                                fn(db)
                            db.commit()
                except Exception:
                    db.rollback()
                    log.exception("Scheduled work failed for company %s", c.id)
        finally:
            db.execute(text("select pg_advisory_unlock(7301)"))
            db.commit()


def over_smtp(x, name):
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = formataddr((name or "", settings.mail_from)), x.to_address, x.subject
    if x.reply_to:
        msg["Reply-To"] = x.reply_to
    msg.set_content(x.body or "")
    if x.html:
        msg.add_alternative(x.html, subtype="html")
    if x.file:
        msg.add_attachment(x.file, maintype="application", subtype="pdf", filename=x.file_name)
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20) as s:
        s.starttls()
        if settings.smtp_user:
            s.login(settings.smtp_user, settings.smtp_password)
        s.send_message(msg)


def over_web(x, name):
    """Brevo's web address for mail. Free hosts such as Render close the usual mail ports."""
    body = {"sender": {"email": settings.mail_from, **({"name": name[:70]} if name else {})}, "to": [{"email": x.to_address}], "subject": x.subject or "Message", "textContent": x.body or " ",
            "htmlContent": x.html or f'<div style="white-space:pre-wrap;font-family:Arial,sans-serif">{escape(x.body or "")}</div>'}
    if x.reply_to:
        body["replyTo"] = {"email": x.reply_to}
    if x.file:
        body["attachment"] = [{"content": base64.b64encode(x.file).decode(), "name": x.file_name}]
    r = httpx.post("https://api.brevo.com/v3/smtp/email", json=body, headers={"api-key": settings.brevo_key}, timeout=30)
    if r.status_code >= 300:
        raise RuntimeError(f"The mail service answered {r.status_code}: {r.text[:300]}")


def send_mail():
    X = m.OutboxMessage
    with SessionLocal() as db:
        if not settings.mail_ready:
            return
        # Mail that waited for days, for example since before mail was set up, would only confuse people now.
        db.execute(update(X).where(X.status == "queued", X.at < now() - timedelta(days=2)).values(status="failed", error="Too old to send."))
        names = dict(db.execute(select(m.Company.id, m.Company.name)).all())
        for x in db.scalars(select(X).where(X.status == "queued", func.coalesce(X.next_try_at, now()) <= now()).order_by(X.id).limit(20).with_for_update(skip_locked=True)).all():
            try:
                (over_web if settings.brevo_key else over_smtp)(x, names.get(x.company_id))
                x.status, x.error, x.file = "sent", None, None
            except Exception as e:
                x.attempts += 1
                x.error, x.next_try_at = str(e)[:500], now() + timedelta(minutes=2 ** x.attempts)
                x.status = "failed" if x.attempts >= 6 else "queued"
                if x.status == "failed" and x.tell_id and x.company_id:
                    notify(db, f"E-mail to {x.to_address} could not be delivered", f"{x.subject}. Check the address, then send it again.", x.link, "bad", users=[x.tell_id], company_id=x.company_id)
        db.commit()
