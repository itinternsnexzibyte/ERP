"""Shared machinery: who is asking, what they may do, audit, numbering, events, lists, documents and approvals."""
import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Callable

from fastapi import Cookie, Depends, HTTPException, Query, Request
from sqlalchemy import false, and_, asc, desc, event, func, inspect, or_, select, text as sql
from sqlalchemy.orm import Session as Db, outerjoin

from . import models as m
from . import shared
from .db import SessionLocal, now, settings
from .export import table_file

D = Decimal
ZERO = D(0)


def r2(x):
    return D(x or 0).quantize(D("0.01"), ROUND_HALF_UP)


def r3(x):
    return D(x or 0).quantize(D("0.001"), ROUND_HALF_UP)


def fail(message, code=400, **extra):
    raise HTTPException(code, {"message": message, **extra})


# ---------------------------------------------------------------- session and audit
BEFORE_COMMIT: list[Callable] = []


def get_db():
    """One transaction per request. It commits before the answer is sent, or not at all."""
    db = SessionLocal()
    try:
        yield db
        for fn in BEFORE_COMMIT:
            fn(db)
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


NO_AUDIT = (m.ProductPhoto, m.AuditLog, m.Session, m.PasswordReset, m.Notification, m.StatusHistory, m.DocSequence, m.OutboxMessage, m.StockLedger,
            m.InventoryValuation, m.StockLot, m.StockBalance, m.JournalLine)
SECRET = {"password_hash", "confirm_key"}


def plain(v):
    if isinstance(v, D):
        return float(v)
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    return v


@event.listens_for(Db, "before_flush")
def stamp(db, *_):
    uid = db.info.get("user_id")
    t = now()
    for o in db.new:
        for k in ("created_at", "updated_at", "at"):  # one clock for every row, the application's
            if hasattr(type(o), k) and getattr(o, k) is None:
                setattr(o, k, t)
        if uid and hasattr(type(o), "created_by") and o.created_by is None:
            o.created_by = uid
    for o in db.dirty:
        if hasattr(type(o), "updated_at") and db.is_modified(o):
            o.updated_at = now()
            if uid:
                o.updated_by = uid


@event.listens_for(Db, "after_flush")
def audit(db, *_):
    rows = []
    for action, group in (("create", db.new), ("update", db.dirty), ("delete", db.deleted)):
        for o in group:
            if isinstance(o, NO_AUDIT):
                continue
            state, changes = inspect(o), {}
            for a in state.mapper.column_attrs:
                if a.key in ("id", "updated_at", "updated_by", "created_at", "created_by"):
                    continue
                h = state.attrs[a.key].history
                if action == "update" and h.has_changes():
                    old, new = (h.deleted or [None])[0], (h.added or [None])[0]
                    if old != new:
                        changes[a.key] = ["***", "***"] if a.key in SECRET else [plain(old), plain(new)]
                elif action != "update" and (v := getattr(o, a.key)) not in (None, "", 0, False):
                    changes[a.key] = "***" if a.key in SECRET else plain(v)
            if changes:
                rows.append(dict(at=now(), company_id=getattr(o, "company_id", None) or db.info.get("company_id"), user_id=db.info.get("user_id"),
                                 action=action, entity=o.__tablename__, entity_id=o.id, changes=changes, ip=db.info.get("ip")))
    if rows:
        db.execute(m.AuditLog.__table__.insert(), rows)


# ---------------------------------------------------------------- who is asking
def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def day_of(o):
    """The date that decides which financial year a document belongs to."""
    if getattr(o, "kind", None) in ("finding", "audit_pack", "audit_grant", "period"):
        return None
    return next((v for k in ("entry_on", "invoice_on", "received_on", "paid_on", "order_on", "quote_on", "po_on", "return_on", "on_date") if (v := getattr(o, k, None))), None)


@dataclass
class Ctx:
    db: Db
    user: m.User
    company: m.Company
    profile: m.EmployeeProfile
    role: m.Role
    perms: set
    session: Any = None
    _team: list = field(default=None, repr=False)
    years: list = None  # the stretches of days an auditor may see. None: no such limit
    parts: set = None
    grant: Any = None
    looking: bool = False  # an administrator sees every page and changes only users, roles, teams and settings

    def in_years(self, d):
        return self.years is None or any(a <= d <= b for a, b in self.years)

    def window(self, a, b, strict=False):
        """The asked days, kept inside an auditor's years."""
        if self.years is None or any(s <= a and b <= e for s, e in self.years):
            return a, b
        if strict or not self.years:
            fail("These days are outside the financial years you may see.", 403)
        s, e = next(((s, e) for s, e in reversed(self.years) if s <= b and a <= e), self.years[-1])
        return max(a, s) if a <= e else s, min(b, e) if b >= s else e

    @property
    def uid(self):
        return self.user.id

    @property
    def cid(self):
        return self.company.id

    @property
    def supplier_id(self):
        return self.profile.supplier_id

    @property
    def boss(self):
        return self.role.key in ("owner", "admin")

    def can(self, *perms):
        return any(p in self.perms for p in perms)

    def require(self, *perms):
        if not self.looking and not self.can(*perms):  # a change never gets this far for someone who only looks
            fail("Your role does not allow this.", 403)

    def setting(self, key):
        return self.company.settings.get(key, SETTINGS[key][0])

    def get(self, model, id, lock=False, missing="Not found"):
        """Load a row of this company, or 404. Another company's row looks exactly like a missing one."""
        q = select(model).where(model.id == id)
        if hasattr(model, "company_id"):
            q = q.where(model.company_id == self.cid)
        o = self.db.scalar(q.with_for_update(of=model).execution_options(populate_existing=True) if lock else q)
        if o and self.years is not None and (d := day_of(o)) and not self.in_years(d):
            fail(missing, 404)
        return o or fail(missing, 404)

    def team_ids(self):
        """People whose sales records this user may see. None means everyone."""
        if self.role.scope == "all":
            return None
        if self._team is None:
            ids = {self.uid}
            if self.role.scope == "team":
                P = m.EmployeeProfile
                teams = select(m.Team.id).where(m.Team.company_id == self.cid, m.Team.leader_id == self.uid)
                ids |= set(self.db.scalars(select(P.user_id).where(P.company_id == self.cid, or_(P.team_id.in_(teams), P.manager_id == self.uid))))
            self._team = list(ids)
        return self._team

    def mine(self, *cols):
        """WHERE clause that keeps only records owned by people this user may see."""
        ids = self.team_ids()
        return [] if ids is None else [or_(*[c.in_(ids) for c in cols])]

    def check_owner(self, *owners):
        ids = self.team_ids()
        if ids is not None and not any(o in ids for o in owners):
            fail("Not found", 404)

    def warehouses(self):
        return self.profile.warehouse_ids or None

    def in_wh(self, *cols):
        ids = self.warehouses()
        return [] if ids is None else [or_(*[c.in_(ids) for c in cols])]

    def check_wh(self, *ids):
        allowed = self.warehouses()
        if allowed is not None and not any(i in allowed for i in ids):
            fail("You are not assigned to this warehouse.", 403)


def build_ctx(db, user_id, company_id, session=None, ip=None):
    P = m.EmployeeProfile
    row = db.execute(select(m.User, m.Company, P, m.Role).join(P, P.user_id == m.User.id).join(m.Company, m.Company.id == P.company_id)
                     .join(m.Role, m.Role.id == P.role_id)
                     .where(m.User.id == user_id, m.Company.id == company_id, m.User.active, P.active, m.Company.active)).first()
    if not row:
        fail("Please sign in.", 401)
    db.info.update(user_id=user_id, company_id=company_id, ip=ip)
    return Ctx(db, *row, {p.key for p in row[3].permissions}, session)


def session_of(db, token):
    if not token:
        return None
    s = db.scalar(select(m.Session).where(m.Session.token_hash == digest(token), m.Session.revoked_at.is_(None)))
    return s if s and s.expires_at > now() else None


DEALER_MAY = ("/api/dealer", "/api/auth", "/api/notifications", "/api/live")


def current(request: Request, db: Db = Depends(get_db, scope="function"), erp_session: str | None = Cookie(None)) -> Ctx:
    s = session_of(db, erp_session)
    if not s:
        fail("Please sign in.", 401)
    if s.expires_at - now() < timedelta(hours=settings.session_hours / 2):
        s.expires_at = now() + timedelta(hours=settings.session_hours)
    ctx = build_ctx(db, s.user_id, s.company_id, s, request.client.host if request.client else None)
    if ctx.profile.customer_id and not request.url.path.startswith(DEALER_MAY) and not re.fullmatch(r"/api/products/\d+/photo", request.url.path):
        fail("Not found", 404)  # a dealer's login opens the dealer portal and nothing else
    if ctx.role.key == "auditor":
        from .auditor import gate
        gate(ctx, request)
    if ctx.role.key == "admin":
        change = request.method not in ("GET", "HEAD", "OPTIONS")
        if change and ADMIN_WORK.fullmatch(request.url.path):
            return ctx  # the one place where an administrator works; each address still checks its own right
        if change and not request.url.path.startswith(OWN_LOGIN):
            fail("An administrator can look at this but not change it. Users, roles, teams and settings are yours to change.", 403)
        ctx.looking, ctx.perms = True, looks(ctx.perms)
    return ctx


ADMIN_WORK = re.compile(r"/api/(admin/(users|roles|settings|approval-rules|teams|lists|stages)(/[\w-]+)*|system/sessions/\d+)")
OWN_LOGIN = ("/api/auth/", "/api/notifications/read")  # signing out, one's own password, and messages one has read


def looks(perms):
    """What is left of these rights for someone who only looks. The last two open the pages about people and rules."""
    return {p for p in perms if p.endswith((".view", ".dashboard")) or p.startswith("report.") or p in ("stock.cost", "user.manage", "settings.manage")}


def need(*perms):
    def dep(ctx: Ctx = Depends(current)):
        if perms and not ctx.looking and not ctx.can(*perms):
            fail("Your role does not allow this.", 403)
        return ctx
    return Depends(dep)


# ---------------------------------------------------------------- company settings
CHOICES = {"roi_basis": {"": "Not decided yet", "collected": "Money collected", "invoiced": "Invoiced amount", "margin": "Margin before tax"}, "weekly_off": {"": "Not decided yet", "none": "No fixed day off", "sunday": "Sunday", "saturday_sunday": "Saturday and Sunday"}, "dealer_fill_rule": {"": "Not decided yet", "received_dispatched": "From received to fully dispatched", "confirmed_dispatched": "From confirmed to fully dispatched", "received_delivered": "From received to delivered"}}
# key: (default, label, help, kind)
SETTINGS = {
    "credit_block_days": (30, "Block new orders when an invoice is this many days past its date", "Client rule. Set 0 to switch the block off.", "number"),
    "credit_block_dispatch": (True, "Hold back dispatch for the same reason", "A confirmed order of a late customer leaves only when the amount is paid or a release is approved.", "bool"),
    "cash_discount_pct": (3, "Cash discount %", "Given only on a receipt inside the window below.", "number"),
    "cash_discount_days": (15, "Cash discount window, in days from the invoice date", "", "number"),
    "invoice_before_dispatch": (True, "Tax invoice needed before goods leave", "Client rule: no invoice, no dispatch.", "bool"),
    "paid_before_dispatch": (True, "Payment needed before goods leave", "Packed goods wait until their invoice is paid, and the customer gets it by e-mail then. A customer with a credit limit gets the invoice at once and pays by the due date.", "bool"),
    "eway_limit": (50000, "E-way bill number needed from this invoice value", "Set 0 to switch the check off.", "number"),
    "reservation_days": (15, "Days a reservation is held before it expires", "Set 0 to keep reservations until released.", "number"),
    "count_incoming": (True, "Count incoming purchase orders before asking for more stock", "Avoids buying the same shortage twice.", "bool"),
    "over_receipt_pct": (0, "Extra quantity allowed on a receipt, %", "", "number"),
    "match_price_pct": (1, "Invoice price tolerance, %", "Differences above this are held for review.", "number"),
    "match_tax_amount": (1, "Invoice tax and charges tolerance, amount", "", "number"),
    "followup_escalate_hours": (24, "Escalate a follow-up after this many hours overdue", "", "number"),
    "lead_sla_hours": (4, "First contact with a high-priority lead, in hours", "", "number"),
    "dealer_fill_rule": ("", "How the time to fill a dealer order is counted", "Not decided until the client confirms it. No time is shown until then.", "choice"),
    "visit_radius_m": (300, "Distance from the customer that counts as on site, in metres", "Further away is allowed but marked.", "number"),
    "expiry_alert_days": (45, "Warn this many days before a batch expires", "", "number"),
    "interest_pct": (0, "Yearly interest on late payments, %", "0 means no interest is worked out.", "number"),
    "interest_grace_days": (0, "Days after the due date before interest starts", "", "number"),
    "einvoice": (False, "E-invoice number (IRN) needed before goods leave", "Switch this on if your turnover needs e-invoicing.", "bool"),
    "mis_hour": (21, "Hour of the day when the owner's daily report is made", "0 to 23, Indian time.", "number"),
    "attendance_hour": (10, "Attendance must be approved before this hour", "Client rule: before 10:00. After it, managers are alerted.", "number"),
    "weekly_off": ("", "Weekly days off", "Needed to count absent days in payroll. Until it is set, no absent day is counted.", "choice"),
    "absence_unpaid": (False, "Take absent days off the pay", "Days without approved attendance, leave or holiday. Off: payroll only shows them.", "bool"),
    "returns_reduce_sales": (False, "Returned goods lower sales in targets", "Off: a target and an incentive count what was invoiced. On: goods that came back are taken off.", "bool"),
    "target_risk_points": (20, "Target at risk, points behind", "A target is at risk when the part of its days gone is this many points above the part reached.", "number"),
    "incentive_early": (True, "Work out incentives before the target ends", "Off: only after the last day of the target.", "bool"),
    "bank_match_days": (3, "Days to match a bank line", "Bank lines and settlements that stay open longer raise an alert.", "number"),
    "overhead_pct": (0, "Factory overhead, % of labour", "Added to the cost of each stage. 0 means no overhead is counted.", "number"),
    "service_gst": ("", "GST % of service jobs", "Filled in on new job cards. Empty: it is entered on each job.", "number"),
    "lead_high_days": (15, "High priority when needed within, days", "An enquiry that needs the goods this soon is high priority.", "number"),
    "lead_medium_days": (60, "Medium priority when needed within, days", "Later than this is low priority.", "number"),
    "roi_basis": ("", "Return of a campaign is measured on", "Return = (this amount - approved spend) / approved spend. Nothing is shown until you choose.", "choice"),
    "pack_days": (7, "Days an audit pack can be downloaded", "Then the file is deleted.", "number"),
    "supplier_score": (True, "Suppliers see how they are doing", "Their own on-time, quality and answer figures on the supplier portal. Off: only Purchase sees them.", "bool"),
    "device_binding": (False, "Field sales staff can use one phone only", "The first phone they sign in with becomes theirs. An administrator releases it before another one works.", "bool"),
    "field_code": (True, "One-time code needed to mark attendance in the field", "It goes to the person's e-mail when e-mail is connected, and is shown in the app until then.", "bool"),
    "office_lat": (0, "Office latitude", "Set both to check that people are at the office when they mark attendance.", "number"),
    "office_lng": (0, "Office longitude", "", "number"),
    "office_radius_m": (200, "Distance that counts as at the office, in metres", "", "number"),
    "pf_pct": (12, "PF from the employee, % of basic", "Ask your consultant before changing these rates.", "number"),
    "pf_employer_pct": (12, "PF from the company, % of basic", "", "number"),
    "pf_ceiling": (15000, "Basic pay on which PF is worked out, at most", "", "number"),
    "esi_pct": (0.75, "ESI from the employee, % of gross", "", "number"),
    "esi_employer_pct": (3.25, "ESI from the company, % of gross", "", "number"),
    "esi_limit": (21000, "ESI applies up to this gross pay", "", "number"),
    "low_margin_pct": (5, "Alert when a day's margin is below this, %", "", "number"),
    "rate_alert_pct": (10, "Alert when a purchase rate differs from the last one by more than, %", "", "number"),
    "slow_days": (60, "Slow-moving after this many days without a dispatch", "", "number"),
}


# ---------------------------------------------------------------- numbering, status, events
def fiscal(d=None):
    d = d or date.today()
    y = d.year if d.month >= 4 else d.year - 1
    return f"{y % 100:02d}-{(y + 1) % 100:02d}"


def next_no(ctx, prefix):
    year, S = fiscal(), m.DocSequence
    from sqlalchemy.dialects.postgresql import insert
    n = ctx.db.scalar(insert(S).values(company_id=ctx.cid, prefix=prefix, year=year, next_no=2)
                      .on_conflict_do_update(index_elements=["company_id", "prefix", "year"], set_={"next_no": S.next_no + 1})
                      .returning(S.next_no)) - 1
    return f"{prefix}/{year}/{n:05d}"


def mend_numbers(db):
    """Runs at every start. A counter that is behind the numbers already in use would give one out twice, and saving would fail.
    That happens when the counters were emptied but some records stayed."""
    from sqlalchemy import text
    for t in m.Base.metadata.tables.values():
        for c in {"no", "code", "debit_note_no"} & set(t.c.keys()) if "company_id" in t.c else ():
            db.execute(text(f"""insert into doc_sequences (company_id, prefix, year, next_no)
                select company_id, split_part({c}, '/', 1), split_part({c}, '/', 2), max(split_part({c}, '/', 3)::int) + 1 from {t.name}
                where {c} ~ '^[A-Z]{{1,12}}/[0-9]{{2}}-[0-9]{{2}}/[0-9]{{1,8}}$' group by 1, 2, 3
                on conflict (company_id, prefix, year) do update set next_no = greatest(doc_sequences.next_no, excluded.next_no)"""))


DOCS = {"lead": m.Lead, "opportunity": m.Opportunity, "visit": m.FieldVisit, "quotation": m.Quotation, "order": m.SalesOrder,
        "invoice": m.SalesInvoice, "sales_return": m.SalesReturn, "incentive": m.IncentiveRun, "grn": m.GoodsReceipt, "pick": m.PickingTask,
        "pack": m.PackingRecord, "dispatch": m.DispatchRecord, "transfer": m.StockTransfer, "adjustment": m.StockAdjustment, "count": m.StockAudit,
        "requisition": m.PurchaseRequisition, "rfq": m.RFQ, "supplier_quote": m.SupplierQuotation, "po": m.PurchaseOrder,
        "delivery": m.PurchaseDelivery, "supplier_invoice": m.SupplierInvoice, "purchase_return": m.PurchaseReturn}
TYPE_OF = {v: k for k, v in DOCS.items()}


def emit(db, company_id, topic, id=None, supplier_id=None, user_id=None):
    """Tell open screens that something changed. PostgreSQL delivers this only if the transaction commits."""
    db.execute(select(func.pg_notify("erp", json.dumps({"c": company_id, "t": topic, "id": id, "s": supplier_id, "u": user_id}))))


ON_STATUS: list[Callable] = []


def set_status(ctx, doc, to, note=None):
    db = ctx.db
    kind, was, H = TYPE_OF[type(doc)], doc.status, m.StatusHistory
    doc.status = to
    db.flush()
    new = was == to and not db.scalar(select(H.id).where(H.doc_type == kind, H.doc_id == doc.id).limit(1))
    db.add(m.StatusHistory(company_id=doc.company_id, doc_type=kind, doc_id=doc.id, from_status=was, to_status=to, note=note, user_id=db.info.get("user_id")))
    emit(db, doc.company_id, kind, doc.id, None if isinstance(doc, m.Record) else getattr(doc, "supplier_id", None))
    if was != to or new:
        for fn in ON_STATUS:
            fn(ctx, kind, doc, to)


def expect(doc, *allowed):
    if doc.status not in allowed:
        fail(f"This is already {doc.status.replace('_', ' ')}. Refresh to see the latest.", 409)


# Which people at a supplier hear about what, by the page the message opens
SUPPLIER_NEWS = (("/supplier/payments", "portal.money"), ("/doc/supplier_invoice", "portal.money"), ("/doc/rfq", "portal.orders"), ("/supplier/profile", "portal.profile"))


def notify(ctx_or_db, title, body="", link=None, tone="info", users=(), perm=None, supplier_id=None, warehouse_id=None, dedupe=None, company_id=None):
    """Notify named people, everyone holding a permission, or everyone at a supplier."""
    db = ctx_or_db.db if isinstance(ctx_or_db, Ctx) else ctx_or_db
    cid = company_id or (ctx_or_db.cid if isinstance(ctx_or_db, Ctx) else None)
    ids, P = {u for u in users if u}, m.EmployeeProfile
    if perm:
        q = (select(P.user_id, P.warehouse_ids).join(m.RolePermission, m.RolePermission.role_id == P.role_id)
             .join(m.Permission, m.Permission.id == m.RolePermission.permission_id).join(m.Role, m.Role.id == P.role_id)
             .where(P.company_id == cid, P.active, m.Permission.key == perm, m.Role.key.not_in(("owner", "admin"))))
        ids |= {u for u, wh in db.execute(q) if not wh or warehouse_id is None or warehouse_id in wh}
    if supplier_id:
        X, Z = m.RolePermission, m.Permission
        q = select(P.user_id).where(P.company_id == cid, P.supplier_id == supplier_id, P.active)
        area = next((k for part, k in SUPPLIER_NEWS if part in (link or "")), None)
        ids |= set(db.scalars(q.where(P.role_id.in_(select(X.role_id).join(Z, Z.id == X.permission_id).where(Z.key == area))) if area else q))
    if dedupe:
        ids -= set(db.scalars(select(m.Notification.user_id).where(m.Notification.company_id == cid, m.Notification.dedupe == dedupe)))
    if ids and tone == "info":  # people can mute ordinary messages, never warnings
        X = m.Record
        for u, d in db.execute(select(X.user_id, X.data).where(X.company_id == cid, X.kind == "notify_choice", X.status == "active", X.user_id.in_(ids), or_(X.due_on.is_(None), X.due_on >= date.today()))):
            if (d.get("topic") or "").lower() in f"{title} {body}".lower():
                ids.discard(u)
    for u in ids:
        db.add(m.Notification(company_id=cid, user_id=u, title=title[:200], body=(body or "")[:500], tone=tone, link=link, dedupe=dedupe))
        emit(db, cid, "notification", user_id=u)


def email(db, company_id, to, subject, body, **more):
    if to and to.strip().lower() not in shared.ADDRESSES:
        db.add(m.OutboxMessage(company_id=company_id, to_address=to, subject=subject, body=body, **more))


# ---------------------------------------------------------------- lists, with exports
@dataclass
class C:
    key: str
    label: str
    expr: Any
    kind: str = "text"      # text money qty pct date datetime status doc:<type> person bool
    show: bool = True
    total: bool = False


class ListQ:
    def __init__(self, request: Request, page: int = Query(1, ge=1), size: int = Query(25, ge=1, le=200), search: str = "",
                 sort: str = "", export: str = Query("", pattern="^(csv|xlsx|pdf)?$")):
        self.page, self.size, self.search, self.sort, self.export = page, size, search.strip(), sort, export
        self.params = {k: v for k, v in request.query_params.items() if v != ""}

    def date(self, key):
        try:
            return date.fromisoformat(self.params[key]) if key in self.params else None
        except ValueError:
            fail(f"'{key}' must be a date like 2026-04-30.")


def on_day(v):
    """A date sent as a filter value."""
    try:
        return date.fromisoformat(v)
    except ValueError:
        fail("Dates must look like 2026-04-30.")


def J(base, *pairs):
    """Left-join a chain of (entity, condition) onto a base entity."""
    for entity, on in pairs:
        base = outerjoin(base, entity, on)
    return base


def coerce(col, v):
    t = getattr(col.type, "python_type", str)
    try:
        return v.lower() in ("1", "true", "yes") if t is bool else t(v) if t in (int, float) else v
    except ValueError:
        fail("That filter value is not valid.")


def listing(ctx, q: ListQ, title, cols, frm, where=(), search=(), filters=None, on_date=None, sort="-id", group_by=None, file=None):
    """Filter, search, sort, page and total a table. With ?export= the same rows come back as a file."""
    db, where, filters = ctx.db, list(where), filters or {}
    if q.search and search:
        for word in q.search.split()[:6]:
            like = "%" + re.sub(r"([%_\\])", r"\\\1", word) + "%"
            where.append(or_(*[s.ilike(like) for s in search]))
    for k, f in filters.items():
        if (v := q.params.get(k)) is not None:
            if callable(f) and not hasattr(f, "type"):
                clause = f(v)
                if clause is not None:
                    where.append(clause)
            else:
                where.append(f.in_([coerce(f, x) for x in v.split(",")]))
    if on_date is not None:
        if d := q.date("from"):
            where.append(func.date(on_date) >= d)
        if d := q.date("to"):
            where.append(func.date(on_date) <= d)
        if ctx.years is not None:
            where.append(or_(false(), *[func.date(on_date).between(a, b) for a, b in ctx.years]))
    stmt = select(*[c.expr.label(c.key) for c in cols]).select_from(frm).where(*where)
    if group_by:
        stmt = stmt.group_by(*group_by)
    sub = stmt.order_by(None).subquery()
    summed = [c for c in cols if c.total]
    head = db.execute(select(func.count(), *[func.coalesce(func.sum(sub.c[c.key]), 0) for c in summed]).select_from(sub)).one()
    by = {c.key: c for c in cols}
    order = []
    for s in (q.sort or sort).split(","):
        if (c := by.get(s.lstrip("-"))) is not None:
            order.append((desc if s.startswith("-") else asc)(sql(f'"{c.key}"')).nulls_last())
    if "id" in by:
        order.append(desc(sql('"id"')))
    stmt = stmt.order_by(*order)
    shown = [c for c in cols if c.show and not (q.export and c.kind == "photo")]
    if q.export:
        rows = [dict(r._mapping) for r in db.execute(stmt.limit(50000))]
        return (file and file(title, shown, rows, q.export)) or table_file(title, shown, rows, q.export, ctx.company.name)
    rows = [dict(r._mapping) for r in db.execute(stmt.limit(q.size).offset((q.page - 1) * q.size))]
    return {"items": rows, "total": head[0], "page": q.page, "size": q.size, "title": title,
            "totals": {c.key: float(v) for c, v in zip(summed, head[1:])},
            "columns": [{"key": c.key, "label": c.label, "kind": c.kind} for c in shown]}


# ---------------------------------------------------------------- documents
def F(name, label, kind="text", **kw):
    """One form field for an action. The web app draws the form from this."""
    return {"name": name, "label": label, "kind": kind, **kw}


def act(ctx, key, label, path, when=True, perm=None, tone="default", fields=None, confirm=None, icon=None, body=None):
    if not when or ctx.looking or (perm and not ctx.can(*([perm] if isinstance(perm, str) else perm))):
        return None
    return {"key": key, "label": label, "path": path, "tone": tone, "fields": fields or [], "confirm": confirm, "icon": icon, "body": body}


def col(key, label, kind="text"):
    return {"key": key, "label": label, "kind": kind}


def fact(label, value, kind="text", **kw):
    return {"label": label, "value": value, "kind": kind, **kw}


def names(db, ids):
    ids = {i for i in ids if i}
    return dict(db.execute(select(m.User.id, m.User.name).where(m.User.id.in_(ids))).all()) if ids else {}


def link_to(obj, label=None):
    kind = TYPE_OF[type(obj)]
    return {"type": kind, "id": obj.id, "no": getattr(obj, "no", None), "status": getattr(obj, "status", None), "label": label or kind.replace("_", " ")}


def document(ctx, obj, title, steps, facts, columns, lines, actions=(), related=(), totals=(), panels=(), pdf=False, flags=(), public=False):
    """The one shape every document screen uses."""
    db, kind = ctx.db, TYPE_OF[type(obj)]
    H, A = m.StatusHistory, m.Attachment
    hist = [] if public else db.execute(select(H.at, H.from_status, H.to_status, H.note, m.User.name).outerjoin(m.User, m.User.id == H.user_id)
                      .where(H.doc_type == kind, H.doc_id == obj.id).order_by(H.id)).all()
    ap = [] if public else db.execute(select(m.ApprovalRequest.level, m.ApprovalRequest.status, m.ApprovalRequest.reason, m.ApprovalRequest.decided_at, m.Role.name.label("role"),
                           m.User.name.label("by")).join(m.Role, m.Role.id == m.ApprovalRequest.role_id).outerjoin(m.User, m.User.id == m.ApprovalRequest.decided_by)
                    .where(m.ApprovalRequest.doc_type == kind, m.ApprovalRequest.doc_id == obj.id).order_by(m.ApprovalRequest.id)).all()
    files = db.execute(select(A.id, A.filename, A.size, A.kind, A.created_at).where(A.entity == kind, A.entity_id == obj.id, A.company_id == ctx.cid)
                       .where(*([A.supplier_id == ctx.supplier_id] if ctx.supplier_id else []))).all()
    acts = [a for a in actions if a]
    if not public:
        req = pending_for(ctx, kind, obj.id)
        if req:
            acts = [act(ctx, "approve", "Approve", f"/approvals/{req.id}/decide", tone="primary", body={"approve": True}, icon="check",
                        fields=[F("reason", "Note", "textarea")]),
                    act(ctx, "reject", "Reject", f"/approvals/{req.id}/decide", tone="danger", body={"approve": False}, icon="x",
                        fields=[F("reason", "Reason", "textarea", required=True)])] + acts
    return {"type": kind, "id": obj.id, "no": getattr(obj, "no", str(obj.id)), "title": title, "status": getattr(obj, "status", ""), "steps": steps,
            "facts": facts, "columns": columns, "lines": lines, "actions": acts, "related": [r for r in related if r], "totals": list(totals),
            "panels": [p for p in panels if p], "flags": [f for f in flags if f], "pdf": f"/pdf/{kind}/{obj.id}" if pdf else None,
            "history": [dict(h._mapping) for h in hist], "approvals": [dict(a._mapping) for a in ap], "files": [dict(f._mapping) for f in files]}


# ---------------------------------------------------------------- approvals
ON_DECISION: dict[str, Callable] = {}


def decision(kind):
    def wrap(fn):
        ON_DECISION[kind] = fn
        return fn
    return wrap


def levels(ctx, kind, measure):
    R = m.ApprovalRule
    return list(ctx.db.scalars(select(R).where(R.company_id == ctx.cid, R.doc_type == kind, R.active, R.min_value <= measure).order_by(R.level, R.id)))


def ask(ctx, doc, rule, amount, title):
    kind = TYPE_OF[type(doc)]
    ctx.db.add(m.ApprovalRequest(company_id=ctx.cid, doc_type=kind, doc_id=doc.id, doc_no=doc.no, title=title, amount=amount, level=rule.level,
                                 role_id=rule.role_id, requested_by=ctx.uid))
    P = m.EmployeeProfile
    users = ctx.db.scalars(select(P.user_id).where(P.company_id == ctx.cid, P.role_id == rule.role_id, P.active)).all()
    lead = [ctx.profile.manager_id] if kind == "leave" else []
    notify(ctx, f"Approval needed: {doc.no}", title, f"/app/doc/{kind}/{doc.id}", "warn", users=[u for u in {*users, *lead} if u != ctx.uid])
    emit(ctx.db, ctx.cid, "approval")


def submit(ctx, doc, measure, title, amount=None, always=False):
    """Start approval. With no matching rule the document is approved straight away.
    always: it needs the first approver whatever its value, as a rate that nobody agreed does."""
    rules = levels(ctx, TYPE_OF[type(doc)], measure) or (levels(ctx, TYPE_OF[type(doc)], D("1e14"))[:1] if always else [])
    if not rules:
        ON_DECISION[TYPE_OF[type(doc)]](ctx, doc, True, "Within limits, no approval needed")
        return True
    set_status(ctx, doc, "pending_approval")
    ask(ctx, doc, rules[0], measure if amount is None else amount, title)
    return False


def withdraw_approvals(ctx, doc, reason):
    for r in ctx.db.scalars(select(m.ApprovalRequest).where(m.ApprovalRequest.doc_type == TYPE_OF[type(doc)], m.ApprovalRequest.doc_id == doc.id,
                                                             m.ApprovalRequest.status == "pending")):
        r.status, r.reason = "withdrawn", reason


def may_decide(ctx):
    """Requests this user can decide: their role's, or those delegated to them today. Never their own, unless they own the company."""
    A, G, P = m.ApprovalRequest, m.ApprovalDelegation, m.EmployeeProfile
    today = date.today()
    lent = select(P.role_id).join(G, G.from_user_id == P.user_id).where(G.company_id == ctx.cid, P.company_id == ctx.cid, G.to_user_id == ctx.uid,
                                                                         G.starts_on <= today, G.ends_on >= today)
    if ctx.role.key == "owner":
        return and_(A.company_id == ctx.cid)
    led = select(P.user_id).where(P.company_id == ctx.cid, P.manager_id == ctx.uid, P.active)  # a manager decides the leave of the people who report to them
    who = or_(A.role_id == ctx.role.id, A.role_id.in_(lent), and_(A.doc_type == "leave", A.requested_by.in_(led)))
    return and_(A.company_id == ctx.cid, A.requested_by != ctx.uid, who)


def pending_for(ctx, kind, id):
    A = m.ApprovalRequest
    return ctx.db.scalar(select(A).where(A.doc_type == kind, A.doc_id == id, A.status == "pending", may_decide(ctx)))


def decide(ctx, request_id, approve, reason):
    A = m.ApprovalRequest
    req = ctx.db.scalar(select(A).where(A.id == request_id, may_decide(ctx)).with_for_update(of=A))
    if not req:
        fail("You cannot decide this request.", 403)
    if req.status != "pending":
        fail("Someone has already decided this request.", 409)
    if not approve and not (reason or "").strip():
        fail("Please give a reason for rejecting.")
    req.status, req.decided_by, req.decided_at, req.reason = ("approved" if approve else "rejected"), ctx.uid, now(), reason
    doc = ctx.get(DOCS[req.doc_type], req.doc_id, lock=True)
    if approve:
        rest = [r for r in levels(ctx, req.doc_type, getattr(doc, "max_discount_pct", None) if req.doc_type in ("quotation", "order") else req.amount)
                if r.level > req.level]
        if rest:
            requester, title = req.requested_by, req.title
            ask(ctx, doc, rest[0], req.amount, title)
            ctx.db.flush()
            last = ctx.db.scalar(select(A).where(A.doc_type == req.doc_type, A.doc_id == doc.id, A.status == "pending"))
            last.requested_by = requester
            return doc
    ON_DECISION[req.doc_type](ctx, doc, approve, reason or "")
    notify(ctx, f"{doc.no} {'approved' if approve else 'rejected'}", reason or "", f"/app/doc/{req.doc_type}/{doc.id}", "good" if approve else "bad",
           users=[req.requested_by] if req.requested_by != ctx.uid else [])
    emit(ctx.db, ctx.cid, "approval")
    return doc


# ---------------------------------------------------------------- money on document lines
def price_lines(items, charges=0):
    """Fill amount and tax on each line. Returns subtotal, discount, tax, total and the largest discount %."""
    sub = disc = tax = ZERO
    top = ZERO
    for i in items:
        gross = r2(D(i.qty) * D(i.unit_price))
        i.amount = r2(gross * (1 - D(i.discount_pct or 0) / 100))
        i.tax_amount = r2(i.amount * D(i.tax_rate or 0) / 100)
        sub, disc, tax, top = sub + i.amount, disc + gross - i.amount, tax + i.tax_amount, max(top, D(i.discount_pct or 0))
    return dict(subtotal=sub, discount=disc, tax=tax, total=sub + tax + D(charges), top=top)
