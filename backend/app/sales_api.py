"""Sales and field sales CRM: leads, customers, pipeline, follow-ups, visits, quotations, orders, collections, targets."""
import csv
import io
import math
import re
from datetime import date, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from typing import Literal

from fastapi import APIRouter, Body, Depends, File, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import and_, case, false, func, or_, select
from sqlalchemy.orm import aliased

from . import crm, models as m, stock
from .core import (C, D, F, J, ZERO, Ctx, ListQ, act, col, decision, document, emit, expect, fact, fail, link_to, listing, need, next_no, notify, now, on_day,
                   price_lines, r2, set_status, submit, withdraw_approvals)
from .ledger import OWED, credit_state
from .nostock import raise_tickets

api = APIRouter(tags=["Sales & CRM"])
Owner = aliased(m.User)
Pct = Field(Decimal(0), ge=0, le=100)
MAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
LEAD_STEPS = ["new", "assigned", "contacted", "qualified", "proposal", "negotiation", "won"]


def digits(v):
    return re.sub(r"\D", "", v or "")[-10:]


def clean(model: BaseModel, **skip):
    return {k: (v.strip() or None) if isinstance(v, str) else v for k, v in model.model_dump(**skip).items()}


# ---------------------------------------------------------------- leads
class LeadIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    company_name: str | None = None
    phone: str | None = Field(None, max_length=30)
    email: str | None = Field(None, max_length=160, pattern=r"^$|^[^@\s]+@[^@\s]+\.[^@\s]+$")
    gstin: str | None = Field(None, pattern=r"^$|^[0-9]{2}[A-Z0-9]{13}$")
    city: str | None = None
    source_id: int | None = None
    interest: str | None = Field(None, max_length=300)
    product_id: int | None = None
    expected_value: Decimal = Field(Decimal(0), ge=0)
    priority: Literal["low", "medium", "high"] | None = None
    urgency: str | None = None
    qty: Decimal | None = Field(None, ge=0)
    campaign_id: int | None = None
    telecaller_id: int | None = None
    owner_id: int | None = None
    next_followup_on: date | None = None
    remarks: str | None = None
    force: bool = False


def lead_twins(ctx, phone, email, skip=None, gstin=None):
    L, K, tel = m.Lead, m.Customer, digits(phone)
    out = []
    for M, kind in ((L, "lead"), (K, "customer")):
        tests = []
        if len(tel) >= 7:
            tests.append(func.right(func.regexp_replace(M.phone, r"\D", "", "g"), 10) == tel)
        if email:
            tests.append(func.lower(M.email) == email.lower())
        if gstin:
            tests.append(M.gstin == gstin)
        if not tests:
            continue
        for o in ctx.db.scalars(select(M).where(M.company_id == ctx.cid, or_(*tests), *([M.merged_into_id.is_(None)] if M is K else [])).limit(5)):
            if not (kind == "lead" and o.id == skip):
                out.append({"kind": kind, "id": o.id, "no": o.no if kind == "lead" else o.code, "name": o.name})
    return out


def assignee(ctx, user_id):
    P = m.EmployeeProfile
    if not ctx.db.scalar(select(P.id).where(P.company_id == ctx.cid, P.user_id == user_id, P.active, P.supplier_id.is_(None))):
        fail("Choose an active employee of this company.")
    return user_id


def same_person(L):
    Z = aliased(m.Lead)
    tel = lambda c: func.right(func.regexp_replace(c, r"\D", "", "g"), 10)
    return and_(L.status.not_in(("won", "lost")), select(Z.id).where(Z.company_id == L.company_id, Z.id != L.id, Z.status.not_in(("won", "lost")), or_(tel(Z.phone) == tel(L.phone), func.lower(Z.email) == func.lower(L.email), Z.gstin == L.gstin)).exists())


@api.get("/leads")
def leads(q: ListQ = Depends(), ctx: Ctx = need("lead.view")):
    L, S = m.Lead, m.LeadSource
    return listing(ctx, q, "Leads", [
        C("id", "", L.id, show=False), C("no", "Lead", L.no, "doc:lead"), C("name", "Name", L.name), C("company_name", "Company", L.company_name),
        C("phone", "Phone", L.phone), C("email", "E-mail", L.email, show=False), C("city", "City", L.city, show=False), C("interest", "Needs", L.interest, show=False), C("source", "Source", S.name), C("campaign", "Campaign", select(m.Record.title).where(m.Record.id == L.campaign_id).scalar_subquery(), show=False), C("telecaller", "Telecaller", select(m.User.name).where(m.User.id == L.telecaller_id).scalar_subquery(), "person", show=False), C("owner", "Salesperson", Owner.name, "person"), C("priority", "Priority", L.priority, "status"),
        C("expected_value", "Value", L.expected_value, "money", total=True), C("next_followup_on", "Next follow-up", L.next_followup_on, "date"),
        C("status", "Status", L.status, "status"), C("created_at", "Created", L.created_at, "date")],
        J(L, (S, S.id == L.source_id), (Owner, Owner.id == L.owner_id)),
        [L.company_id == ctx.cid, *ctx.mine(L.owner_id, L.created_by), *crm.only_theirs(ctx, L.telecaller_id, L.owner_id, L.created_by)], [L.no, L.name, L.company_name, L.phone, L.email, L.interest],
        {"status": L.status, "source_id": L.source_id, "owner_id": L.owner_id, "priority": L.priority, "campaign_id": L.campaign_id, "telecaller_id": L.telecaller_id, "late": lambda v: and_(L.next_followup_on < date.today(), L.status.not_in(("won", "lost"))), "twins": lambda v: same_person(L), "converted": lambda v: L.converted_at.is_not(None), "converted_from": lambda v: func.date(L.converted_at) >= on_day(v), "converted_to": lambda v: func.date(L.converted_at) <= on_day(v),
         "unassigned": lambda v: L.owner_id.is_(None), "segment_id": lambda v: L.product_id.in_(select(m.Product.id).where(m.Product.category_id == int(v)))}, L.created_at)


def new_lead(ctx, d: LeadIn):
    twins = [] if d.force else lead_twins(ctx, d.phone, d.email, gstin=d.gstin)
    if twins:
        fail("This looks like someone you already have.", 409, duplicates=twins)
    if not (d.phone or d.email):
        fail("Add a phone number or an e-mail address.")
    if d.owner_id and d.owner_id != ctx.uid:
        ctx.require("lead.assign")
        assignee(ctx, d.owner_id)
    owner = d.owner_id or (ctx.uid if ctx.role.scope == "own" else None)
    lead = m.Lead(company_id=ctx.cid, no=next_no(ctx, "LD"), status="new", **{**clean(d, exclude={"force"}), "owner_id": owner, "priority": d.priority or crm.priority_for(ctx, d.urgency) or "medium"})
    if d.campaign_id and ctx.get(m.Record, d.campaign_id).kind != "campaign":
        fail("Choose a campaign.")
    if d.telecaller_id:
        assignee(ctx, d.telecaller_id)
    if not owner:
        from .flows import assignee as by_rule
        owner = lead.owner_id = by_rule(ctx, lead)
    ctx.db.add(lead)
    set_status(ctx, lead, "assigned" if owner else "new")
    if owner:
        ctx.db.add(m.LeadAssignment(company_id=ctx.cid, lead_id=lead.id, to_user_id=owner))
    if owner and owner != ctx.uid:
        notify(ctx, f"New lead: {lead.name}", lead.interest or "", f"/app/sales/leads/{lead.id}", users=[owner])
    if not owner:
        notify(ctx, f"Unassigned lead: {lead.name}", lead.interest or "", f"/app/sales/leads/{lead.id}", "warn", perm="lead.assign")
    return lead


@api.post("/leads")
def create_lead(d: LeadIn, ctx: Ctx = need("lead.edit")):
    lead = new_lead(ctx, d)
    return {"id": lead.id, "no": lead.no}


@api.post("/leads/import")
def import_leads(file: UploadFile = File(...), ctx: Ctx = need("lead.edit")):
    """CSV or Excel with a header row. Good rows are saved; the others come back with the reason."""
    raw = file.file.read(5_000_001)
    if len(raw) > 5_000_000:
        fail("The file is larger than 5 MB.")
    if (file.filename or "").lower().endswith(".xlsx"):
        from openpyxl import load_workbook
        try:
            table = [["" if v is None else str(v) for v in row] for row in load_workbook(io.BytesIO(raw), read_only=True, data_only=True).active.iter_rows(values_only=True)]
        except Exception:
            fail("This Excel file could not be read.")
    else:
        table = list(csv.reader(io.StringIO(raw.decode("utf-8-sig", "replace"))))
    if len(table) < 2:
        fail("The file has no rows.")
    head = [re.sub(r"\W+", "_", h.strip().lower()).strip("_") for h in table[0]]
    if "name" not in head:
        fail("The first row must have a 'name' column. Others: company_name, phone, email, city, source, interest, expected_value, priority.")
    sources, made, errors = {s.name.lower(): s.id for s in ctx.db.scalars(select(m.LeadSource).where(m.LeadSource.company_id == ctx.cid))}, 0, []
    for n, row in enumerate(table[1:2001], 2):
        r = {k: v.strip() for k, v in zip(head, row) if v.strip()}
        if not r:
            continue
        try:
            with ctx.db.begin_nested():
                fields = {k: r[k] for k in ("name", "company_name", "phone", "email", "city", "interest") if k in r}
                value = re.sub(r"[^\d.]", "", r.get("expected_value", "")) or 0
                new_lead(ctx, LeadIn(**fields, expected_value=value, priority=r.get("priority", "medium").lower(), source_id=sources.get(r.get("source", "").lower())))
            made += 1
        except Exception as e:
            detail = getattr(e, "detail", None)
            errors.append({"row": n, "name": r.get("name"), "reason": detail["message"] if isinstance(detail, dict) else "A value is missing or not valid."})
    return {"created": made, "errors": errors}


def lead_money(ctx, id):
    """The quotations, orders, invoices and receipts this lead led to, each with its link."""
    from .mis import q
    F = {"a": date(2000, 1, 1), "b": date.today()}
    out = q(ctx, "select 'Quotation' what, z.no, z.quote_on on_date, z.total, z.status, '/app/doc/quotation/'||z.id link from quotations z join opportunities p on p.id=z.opportunity_id where p.lead_id=:id and z.company_id=:cid order by z.id", id=id)
    out += q(ctx, f"with {crm.FLOW} select 'Order' what, o.no, o.order_on on_date, o.total, o.status, '/app/doc/order/'||o.id link from ord join sales_orders o on o.id=ord.id where ord.lead=:id order by o.id", id=id, **F)
    out += q(ctx, f"with {crm.FLOW} select 'Invoice' what, i.no, i.invoice_on on_date, i.total, case when i.paid+i.credited>=i.total then 'paid' when i.paid>0 then 'part_paid' else i.status end status, '/app/doc/invoice/'||i.id link from inv join sales_invoices i on i.id=inv.id where inv.lead=:id order by i.id", id=id, **F)
    return out + q(ctx, f"with {crm.FLOW} select 'Receipt' what, r.no, r.received_on on_date, al.amount total, r.status, '/app/doc/receipt/'||r.id link from inv join receipt_allocations al on al.invoice_id=inv.id join receipts r on r.id=al.receipt_id where inv.lead=:id and r.status='posted' order by r.id", id=id, **F)


@api.get("/leads/{id}")
def lead_detail(id: int, ctx: Ctx = need("lead.view")):
    db, L = ctx.db, m.Lead
    lead = ctx.get(L, id)
    ctx.check_owner(lead.owner_id, lead.created_by)
    crm.may_see(ctx, lead)
    A, H, G, V = m.Activity, m.StatusHistory, m.LeadAssignment, m.FieldVisit
    who = dict(db.execute(select(m.User.id, m.User.name).join(m.EmployeeProfile, m.EmployeeProfile.user_id == m.User.id).where(m.EmployeeProfile.company_id == ctx.cid)).all())
    time = [dict(at=a.done_at or a.created_at, kind=a.kind, title=a.subject, body=a.outcome or a.notes, by=who.get(a.owner_id), status=a.status)
            for a in db.scalars(select(A).where(A.company_id == ctx.cid, A.lead_id == id))]
    time += [dict(at=h.at, kind="status", title=f"Moved to {h.to_status}", body=h.note, by=who.get(h.user_id)) for h in
             db.scalars(select(H).where(H.doc_type == "lead", H.doc_id == id))]
    time += [dict(at=g.created_at, kind="assign", title=f"Assigned to {who.get(g.to_user_id, 'nobody')}", body=g.reason, by=who.get(g.created_by)) for g in
             db.scalars(select(G).where(G.lead_id == id))]
    time += [dict(at=v.in_at or v.planned_at, kind="visit", title=f"Visit {v.status.replace('_', ' ')}", body=v.notes or v.purpose, by=who.get(v.user_id)) for v in
             db.scalars(select(V).where(V.company_id == ctx.cid, V.lead_id == id))]
    data = {c.key: getattr(lead, c.key) for c in L.__table__.columns}
    return {**data, "owner": who.get(lead.owner_id), "source": db.scalar(select(m.LeadSource.name).where(m.LeadSource.id == lead.source_id)),
            "product": db.scalar(select(m.Product.name).where(m.Product.id == lead.product_id)), "steps": LEAD_STEPS,
            "campaign": db.scalar(select(m.Record.title).where(m.Record.id == lead.campaign_id)), "telecaller": who.get(lead.telecaller_id), "money": lead_money(ctx, id),
            "timeline": sorted(time, key=lambda t: t["at"], reverse=True), "duplicates": lead_twins(ctx, lead.phone, lead.email, id, lead.gstin),
            "can": {"edit": ctx.can("lead.edit"), "assign": ctx.can("lead.assign"), "convert": ctx.can("lead.edit") and not lead.customer_id and lead.status != "lost"}}


@api.put("/leads/{id}")
def edit_lead(id: int, d: LeadIn, ctx: Ctx = need("lead.edit")):
    lead = ctx.get(m.Lead, id, lock=True)
    ctx.check_owner(lead.owner_id, lead.created_by)
    crm.may_see(ctx, lead)
    for k, v in clean(d, exclude={"force", "owner_id", *({"telecaller_id"} if not ctx.can("lead.assign") else ()), *({"priority"} if d.priority is None else ())}).items():
        setattr(lead, k, v)
    if d.campaign_id and ctx.get(m.Record, d.campaign_id).kind != "campaign":
        fail("Choose a campaign.")
    if d.telecaller_id and lead.telecaller_id == d.telecaller_id:
        assignee(ctx, d.telecaller_id)
    emit(ctx.db, ctx.cid, "lead", id)
    return {"id": id}


@api.post("/leads/assign")
def assign_leads(ids: list[int] = Body(), owner_id: int | None = Body(None), telecaller_id: int | None = Body(None), reason: str | None = Body(None), ctx: Ctx = need("lead.assign")):
    owner_id or telecaller_id or fail("Choose a person.")
    for who in filter(None, (owner_id, telecaller_id)):
        assignee(ctx, who)
    for id in ids[:200]:
        lead = ctx.get(m.Lead, id, lock=True)
        if telecaller_id and lead.telecaller_id != telecaller_id:
            ctx.check_owner(lead.owner_id, lead.created_by, telecaller_id)
            ctx.db.add(m.LeadAssignment(company_id=ctx.cid, lead_id=id, from_user_id=lead.telecaller_id, to_user_id=telecaller_id, reason=f"To call. {reason or ''}".strip()))
            lead.telecaller_id = telecaller_id
            emit(ctx.db, ctx.cid, "lead", id)
            notify(ctx, f"Lead to call: {lead.name}", reason or lead.interest or "", f"/app/sales/leads/{id}", users=[telecaller_id])
        if not owner_id:
            continue
        ctx.check_owner(lead.owner_id, lead.created_by, owner_id)
        if lead.owner_id == owner_id:
            continue
        ctx.db.add(m.LeadAssignment(company_id=ctx.cid, lead_id=id, from_user_id=lead.owner_id, to_user_id=owner_id, reason=reason))
        lead.owner_id = owner_id
        for o in ctx.db.scalars(select(m.Opportunity).where(m.Opportunity.company_id == ctx.cid, m.Opportunity.lead_id == id, m.Opportunity.closed_at.is_(None))):
            o.owner_id = owner_id  # the open deal goes with its lead
        if lead.status == "new":
            set_status(ctx, lead, "assigned")
        emit(ctx.db, ctx.cid, "lead", id)
        notify(ctx, f"Lead assigned to you: {lead.name}", reason or lead.interest or "", f"/app/sales/leads/{id}", users=[owner_id])
    return {"ok": True}


@api.post("/leads/{id}/status")
def lead_status(id: int, status: str = Body(), note: str | None = Body(None), ctx: Ctx = need("lead.edit")):
    lead = ctx.get(m.Lead, id, lock=True)
    ctx.check_owner(lead.owner_id, lead.created_by)
    crm.may_see(ctx, lead)
    if status not in (*LEAD_STEPS, "lost"):
        fail("That is not a lead status.")
    if status == "won":
        fail("A lead is won when its sales order is confirmed.")
    if status == "lost" and not (note or "").strip():
        fail("Say why the lead was lost.")
    if lead.status == status:
        return {"ok": True}
    if status == "contacted" and not lead.first_contact_at:
        lead.first_contact_at = now()
    lead.lost_reason = note if status == "lost" else None
    set_status(ctx, lead, status, note)
    deals_follow(ctx, lead, note)
    return {"ok": True}


class ConvertIn(BaseModel):
    customer_id: int | None = None
    title: str | None = None
    value: Decimal | None = Field(None, ge=0)
    expected_close_on: date | None = None
    state_code: str = "36"


@api.post("/leads/{id}/escalate")
def escalate(id: int, reason: str = Body(embed=True, min_length=3, max_length=300), ctx: Ctx = need("lead.edit")):
    """A salesperson asks their manager to step in. The lead becomes high priority and the reason stays on its timeline."""
    from .jobs import manager_of
    lead = ctx.get(m.Lead, id, lock=True)
    ctx.check_owner(lead.owner_id, lead.created_by)
    crm.may_see(ctx, lead)
    if lead.status in ("won", "lost"):
        fail("This lead is already closed.", 409)
    E, boss = m.EmployeeProfile, manager_of(ctx.db, ctx.cid, ctx.uid)
    who = [boss] if boss else list(ctx.db.scalars(select(E.user_id).join(m.Role, m.Role.id == E.role_id).where(E.company_id == ctx.cid, E.active, m.Role.key == "sales_manager")))
    who = [u for u in who if u != ctx.uid]
    if not who:
        fail("Nobody is set as your manager. The owner sets this under Users.", 409)
    lead.priority = "high"
    ctx.db.add(m.Activity(company_id=ctx.cid, kind="task", subject="Asked the manager for help", outcome=reason, lead_id=id, owner_id=ctx.uid, done_at=now(), status="done", priority="high"))
    notify(ctx, f"{ctx.user.name} needs help with {lead.name}", reason, f"/app/sales/leads/{id}", "bad", users=who)
    emit(ctx.db, ctx.cid, "lead", id)
    return {"message": "Your manager was told."}


@api.post("/leads/{id}/convert")
def convert_lead(id: int, d: ConvertIn, ctx: Ctx = need("lead.edit")):
    """Lead to customer and opportunity. A matching customer is linked, never copied."""
    db = ctx.db
    lead = ctx.get(m.Lead, id, lock=True)
    ctx.check_owner(lead.owner_id, lead.created_by)
    crm.may_see(ctx, lead)
    if lead.customer_id:
        fail("This lead has already been converted.", 409)
    if lead.status == "lost":
        fail("Reopen the lead before converting it.")
    match = d.customer_id or next((t["id"] for t in lead_twins(ctx, lead.phone, lead.email, id, lead.gstin) if t["kind"] == "customer"), None)
    if match:
        customer = ctx.get(m.Customer, match)
    else:
        customer = m.Customer(company_id=ctx.cid, code=next_no(ctx, "CU"), name=lead.company_name or lead.name, phone=lead.phone, email=lead.email, city=lead.city, gstin=lead.gstin,
                              state_code=d.state_code, owner_id=lead.owner_id or ctx.uid)
        customer.contacts = [m.CustomerContact(name=lead.name, phone=lead.phone, email=lead.email)]
        db.add(customer)
        db.flush()
    first = db.scalar(select(m.PipelineStage).where(m.PipelineStage.company_id == ctx.cid, m.PipelineStage.kind == "open").order_by(m.PipelineStage.position))
    stage = stage_of(ctx, lead.status if LEAD_STEPS.index(lead.status) > 3 else "qualified") or first
    opp = m.Opportunity(company_id=ctx.cid, no=next_no(ctx, "OP"), title=d.title or lead.interest or f"{customer.name} enquiry", customer_id=customer.id, lead_id=lead.id,
                        stage_id=stage.id, probability=stage.probability, value=lead.expected_value if d.value is None else d.value, expected_close_on=d.expected_close_on,
                        owner_id=lead.owner_id or ctx.uid, product_id=lead.product_id)
    db.add(opp)
    db.flush()
    lead.customer_id, lead.converted_at = customer.id, now()
    lead.owner_id = lead.owner_id or ctx.uid  # the customer, the deal and the lead have the same salesperson
    if LEAD_STEPS.index(lead.status) < 3:
        set_status(ctx, lead, "qualified", "Converted to a customer")
    emit(db, ctx.cid, "opportunity", opp.id)
    emit(db, ctx.cid, "customer", customer.id)
    return {"customer_id": customer.id, "opportunity_id": opp.id, "linked": bool(match)}


# ---------------------------------------------------------------- customers
class ContactIn(BaseModel):
    name: str = Field(min_length=1)
    title: str | None = None
    phone: str | None = None
    email: str | None = None


class AddressIn(BaseModel):
    kind: Literal["billing", "shipping"] = "shipping"
    line: str = Field(min_length=3)
    city: str | None = None
    state_code: str | None = None
    pincode: str | None = None


class CustomerIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    category: str | None = None
    gstin: str | None = Field(None, pattern=r"^$|^[0-9]{2}[A-Z0-9]{13}$")
    pan: str | None = Field(None, pattern=r"^$|^[A-Z]{5}[0-9]{4}[A-Z]$")
    phone: str | None = None
    email: str | None = None
    state_code: str = Field("36", pattern=r"^\d{2}$")
    city: str | None = None
    territory: str | None = Field(None, max_length=80)
    lat: float | None = Field(None, ge=-90, le=90)
    lng: float | None = Field(None, ge=-180, le=180)
    credit_limit: Decimal = Field(Decimal(0), ge=0)
    payment_days: int = Field(30, ge=0, le=365)
    owner_id: int | None = None
    active: bool = True
    notes: str | None = None
    contacts: list[ContactIn] = []
    addresses: list[AddressIn] = []
    force: bool = False


def balance_of(customer_col):
    I = m.SalesInvoice
    return select(func.coalesce(func.sum(I.total - I.paid - I.credited), 0)).where(I.customer_id == customer_col).correlate(m.Customer).scalar_subquery()


@api.get("/customers")
def customers(q: ListQ = Depends(), ctx: Ctx = need("customer.view", "accounts.view")):
    K, O = m.Customer, m.SalesOrder
    sold = select(func.coalesce(func.sum(O.total), 0)).where(O.customer_id == K.id, O.status.not_in(("draft", "pending_approval", "cancelled"))).correlate(K).scalar_subquery()
    return listing(ctx, q, "Customers", [
        C("id", "", K.id, show=False), C("code", "Code", K.code), C("name", "Customer", K.name), C("category", "Category", K.category), C("city", "City", K.city), C("territory", "Territory", K.territory),
        C("phone", "Phone", K.phone), C("owner", "Salesperson", Owner.name, "person"), C("ordered", "Ordered", sold, "money", total=True),
        C("outstanding", "Outstanding", balance_of(K.id), "money", total=True), C("active", "Active", K.active, "bool")],
        J(K, (Owner, Owner.id == K.owner_id)), [K.company_id == ctx.cid, *ctx.mine(K.owner_id, K.created_by)], [K.code, K.name, K.phone, K.email, K.gstin, K.city],
        {"active": K.active, "category": K.category, "territory": K.territory, "owner_id": K.owner_id, "owing": lambda v: balance_of(K.id) > 0})


def need_mail(k, given=None):
    """Nobody is quoted or sold to without an e-mail address. What is typed while ordering is kept on the customer."""
    given = (given or "").strip()
    if given and (len(given) > 160 or not MAIL.fullmatch(given)):
        fail("Enter a full e-mail address, such as name@company.com.", 422, fields={"email": "Enter a full e-mail address."})
    if given and given != k.email:
        k.email = given
    if not (k.email or "").strip():
        fail("Ask the customer for their e-mail address. It is needed for this.", 422, fields={"email": "This is needed."})


def save_customer(ctx, k, d):
    need_mail(SimpleNamespace(email=None), d.email)
    if not d.force:
        tests = [func.lower(m.Customer.name) == d.name.strip().lower()]
        if d.gstin:
            tests.append(m.Customer.gstin == d.gstin)
        twins = [dict(kind="customer", id=x.id, no=x.code, name=x.name) for x in ctx.db.scalars(select(m.Customer).where(m.Customer.company_id == ctx.cid, m.Customer.id != (k.id or 0), m.Customer.merged_into_id.is_(None), or_(*tests)).limit(5))]
        twins += [t for t in lead_twins(ctx, d.phone, d.email) if t["kind"] == "customer" and t["id"] != k.id and t["id"] not in [x["id"] for x in twins]]
        if twins:
            fail("This customer may already exist.", 409, duplicates=twins)
    ctx.db.add(k)
    data = clean(d, exclude={"force", "contacts", "addresses", "owner_id"})
    if not ctx.can("accounts.view", "sales.dashboard"):  # credit terms need a manager or accounts
        data.pop("credit_limit"), data.pop("payment_days")
    asked = None
    if k.id and "credit_limit" in data and not ctx.boss and (data["credit_limit"], data["payment_days"]) != (k.credit_limit, k.payment_days):
        from .controls import ask_credit  # new terms wait for approval, everything else is saved
        asked = ask_credit(ctx, k, data.pop("credit_limit"), data.pop("payment_days"))
    for f, v in data.items():
        setattr(k, f, v)
    if d.owner_id and (k.id is None or ctx.can("lead.assign")):
        k.owner_id = assignee(ctx, d.owner_id)
    k.contacts = [m.CustomerContact(**x.model_dump()) for x in d.contacts]
    k.addresses = [m.CustomerAddress(**x.model_dump()) for x in d.addresses]
    ctx.db.flush()
    emit(ctx.db, ctx.cid, "customer", k.id)
    return asked


@api.post("/customers")
def create_customer(d: CustomerIn, ctx: Ctx = need("customer.edit")):
    k = m.Customer(company_id=ctx.cid, code=next_no(ctx, "CU"), owner_id=ctx.uid, name=d.name)
    save_customer(ctx, k, d)
    return {"id": k.id}


class Place(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)


@api.put("/customers/{id}/place")
def set_place(id: int, d: Place, ctx: Ctx = need("customer.edit")):
    """Where the customer is on the map."""
    k = ctx.get(m.Customer, id, lock=True)
    ctx.check_owner(k.owner_id, k.created_by)
    k.lat, k.lng = d.lat, d.lng
    emit(ctx.db, ctx.cid, "customer", id)
    return {"message": "Location saved."}


@api.put("/customers/{id}")
def edit_customer(id: int, d: CustomerIn, ctx: Ctx = need("customer.edit")):
    k = ctx.get(m.Customer, id, lock=True)
    ctx.check_owner(k.owner_id, k.created_by)
    asked = save_customer(ctx, k, d)
    return {"id": id, "message": f"Saved. The new credit terms wait for approval as {asked.no}." if asked else "Saved."}


def agreed_prices(ctx, id):
    """Prices in use today that belong to this customer alone."""
    X, Y, P, t = m.PriceList, m.PriceListItem, m.Product, date.today()
    return [dict(r._mapping) for r in ctx.db.execute(select(Y.id, P.sku, P.name, Y.min_qty, Y.price, P.list_price, X.ends_on, X.name.label("list")).join(X, X.id == Y.price_list_id).join(P, P.id == Y.product_id)
            .where(X.company_id == ctx.cid, X.customer_id == id, X.active, or_(X.starts_on.is_(None), X.starts_on <= t), or_(X.ends_on.is_(None), X.ends_on >= t)).order_by(P.name, Y.min_qty))]


def files_of(ctx, entity, id):
    A = m.Attachment
    return [dict(r._mapping) for r in ctx.db.execute(select(A.id, A.filename, A.size, A.kind, A.expires_on).where(A.company_id == ctx.cid, A.entity == entity, A.entity_id == id).order_by(A.id.desc()))]


@api.get("/customers/{id}")
def customer_360(id: int, ctx: Ctx = need("customer.view", "accounts.view")):
    db, K = ctx.db, m.Customer
    k = ctx.get(K, id)
    ctx.check_owner(k.owner_id, k.created_by)
    who = dict(db.execute(select(m.User.id, m.User.name).join(m.EmployeeProfile, m.EmployeeProfile.user_id == m.User.id).where(m.EmployeeProfile.company_id == ctx.cid)).all())

    def rows(M, kind, *fields, order=None):
        return [{"type": kind, "id": x.id, **{f: getattr(x, f) for f in fields}} for x in
                db.scalars(select(M).where(M.company_id == ctx.cid, M.customer_id == id).order_by(M.id.desc()).limit(50))]
    I = m.SalesInvoice
    monthly = db.execute(select(func.to_char(I.invoice_on, "YYYY-MM").label("m"), func.sum(I.subtotal)).where(I.company_id == ctx.cid, I.customer_id == id).group_by("m").order_by("m")).all()
    stages = dict(db.execute(select(m.PipelineStage.id, m.PipelineStage.name).where(m.PipelineStage.company_id == ctx.cid)).all())
    acts = [dict(id=a.id, kind=a.kind, title=a.subject, body=a.outcome or a.notes, at=a.done_at or a.due_at or a.created_at, by=who.get(a.owner_id), status=a.status)
            for a in db.scalars(select(m.Activity).where(m.Activity.company_id == ctx.cid, m.Activity.customer_id == id).order_by(m.Activity.id.desc()).limit(50))]
    return {**{c.key: getattr(k, c.key) for c in K.__table__.columns}, "owner": who.get(k.owner_id),
            "contacts": [dict(name=c.name, title=c.title, phone=c.phone, email=c.email) for c in k.contacts],
            "addresses": [dict(kind=a.kind, line=a.line, city=a.city, state_code=a.state_code, pincode=a.pincode) for a in k.addresses],
            "credit": credit_state(ctx, k), "monthly": [{"label": a, "value": b} for a, b in monthly],
            "opportunities": [{**o, "status": stages.get(o.pop("stage_id"))} for o in rows(m.Opportunity, "opportunity", "no", "title", "value", "stage_id", "expected_close_on")],
            "quotations": rows(m.Quotation, "quotation", "no", "revision", "total", "status", "quote_on"), "orders": rows(m.SalesOrder, "order", "no", "total", "status", "order_on"),
            "invoices": rows(I, "invoice", "no", "total", "paid", "credited", "invoice_on", "due_on", "status"),
            "receipts": rows(m.Receipt, "receipt", "no", "amount", "received_on", "method"),
            "visits": [{**v, "by": who.get(v.pop("user_id"))} for v in rows(m.FieldVisit, "visit", "no", "planned_at", "status", "outcome", "user_id")],
            "activities": acts, "prices": agreed_prices(ctx, id), "files": files_of(ctx, "customer", id), "can": {"edit": ctx.can("customer.edit"), "quote": ctx.can("quotation.edit"), "visit": ctx.can("visit.edit")}}


# ---------------------------------------------------------------- pipeline
def stage_of(ctx, status):
    """The column of the board that a lead status stands for. A company may rename its columns; then there may be none."""
    G = m.PipelineStage
    kind = status if status in ("won", "lost") else "open"
    return ctx.db.scalar(select(G).where(G.company_id == ctx.cid, G.kind == kind, *([func.lower(G.name) == ("new" if status == "assigned" else status)] if kind == "open" else [])).order_by(G.position).limit(1))


def to_stage(ctx, o, s, reason=None):
    """The only place where a deal changes its column."""
    old = ctx.db.get(m.PipelineStage, o.stage_id)
    if old.id == s.id:
        return
    shut = s.kind != "open"
    o.stage_id, o.probability, o.close_reason, o.closed_at = s.id, s.probability, reason if shut else None, now() if shut else None
    ctx.db.add(m.StatusHistory(company_id=ctx.cid, doc_type="opportunity", doc_id=o.id, from_status=old.name, to_status=s.name, note=reason, user_id=ctx.uid))
    emit(ctx.db, ctx.cid, "opportunity", o.id)


def lead_follows(ctx, o, s, reason=None):
    """The lead behind a deal stands where the deal stands."""
    lead = ctx.db.get(m.Lead, o.lead_id) if o.lead_id else None
    want = s.kind if s.kind != "open" else s.name.lower()
    if not lead or want not in (*LEAD_STEPS, "lost") or lead.status == want or (want == "new" and lead.status == "assigned"):
        return
    lead.lost_reason = reason if want == "lost" else None
    if want not in ("new", "lost") and not lead.first_contact_at:
        lead.first_contact_at = now()
    set_status(ctx, lead, want, reason or "Moved on the pipeline board")


def deals_follow(ctx, lead, reason=None):
    """The deal of a lead stands where the lead stands. Deals that a confirmed order has won stay won."""
    s, P, G = stage_of(ctx, lead.status), m.Opportunity, m.PipelineStage
    if s:
        for o in ctx.db.scalars(select(P).join(G, G.id == P.stage_id).where(P.company_id == ctx.cid, P.lead_id == lead.id, G.kind != "won")):
            to_stage(ctx, o, s, reason)


def align(ctx):
    """Puts deals and leads that drifted apart back together: the one that is further on is right."""
    P, G, X = m.Opportunity, m.PipelineStage, m.Lead
    for o, s, lead in ctx.db.execute(select(P, G, X).join(G, G.id == P.stage_id).join(X, X.id == P.lead_id).where(P.company_id == ctx.cid, P.closed_at.is_(None))).all():
        if lead.status in ("won", "lost"):
            deals_follow(ctx, lead, lead.lost_reason)
        elif s.name.lower() in LEAD_STEPS:
            a, b = LEAD_STEPS.index(s.name.lower()), LEAD_STEPS.index(lead.status)
            if a > b:
                lead_follows(ctx, o, s)
            elif b > max(a, 1):
                deals_follow(ctx, lead)


class OppIn(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    customer_id: int
    stage_id: int | None = None
    value: Decimal = Field(Decimal(0), ge=0)
    probability: int | None = Field(None, ge=0, le=100)
    expected_close_on: date | None = None
    owner_id: int | None = None
    product_id: int | None = None
    competitor: str | None = None
    next_action: str | None = None


@api.get("/opportunities/board")
def board(owner_id: int | None = None, search: str = "", ctx: Ctx = need("opportunity.view")):
    O, K, T = m.Opportunity, m.Customer, m.PipelineStage
    where = [O.company_id == ctx.cid, *ctx.mine(O.owner_id, O.created_by), or_(O.closed_at.is_(None), O.closed_at > now() - timedelta(days=60))]
    if owner_id:
        where.append(O.owner_id == owner_id)
    if search:
        where.append(or_(O.title.ilike(f"%{search}%"), K.name.ilike(f"%{search}%"), O.no.ilike(f"%{search}%")))
    cards = ctx.db.execute(select(O.id, O.no, O.title, O.value, O.probability, O.expected_close_on, O.stage_id, O.next_action, O.owner_id, O.product_id, O.competitor, O.close_reason, O.lead_id, K.name.label("customer"), O.customer_id, Owner.name.label("owner"))
                           .join(K, K.id == O.customer_id).outerjoin(Owner, Owner.id == O.owner_id).where(*where).order_by(O.updated_at.desc()).limit(500)).all()
    stages = ctx.db.scalars(select(T).where(T.company_id == ctx.cid).order_by(T.position)).all()
    return {"stages": [dict(id=s.id, name=s.name, kind=s.kind, probability=s.probability) for s in stages], "cards": [dict(c._mapping) for c in cards]}


@api.get("/opportunities")
def opportunities(q: ListQ = Depends(), ctx: Ctx = need("opportunity.view")):
    O, K, T = m.Opportunity, m.Customer, m.PipelineStage
    return listing(ctx, q, "Opportunities", [
        C("id", "", O.id, show=False), C("no", "Deal", O.no), C("title", "Title", O.title), C("customer", "Customer", K.name), C("stage", "Stage", T.name, "status"),
        C("value", "Value", O.value, "money", total=True), C("weighted", "Weighted", O.value * O.probability / 100, "money", total=True), C("probability", "Chance", O.probability, "pct"),
        C("expected_close_on", "Expected close", O.expected_close_on, "date"), C("owner", "Salesperson", Owner.name, "person")],
        J(O, (K, K.id == O.customer_id), (T, T.id == O.stage_id), (Owner, Owner.id == O.owner_id)), [O.company_id == ctx.cid, *ctx.mine(O.owner_id, O.created_by)],
        [O.no, O.title, K.name], {"stage_id": O.stage_id, "kind": T.kind, "owner_id": O.owner_id, "customer_id": O.customer_id}, O.created_at)


@api.post("/opportunities")
def create_opp(d: OppIn, ctx: Ctx = need("opportunity.edit")):
    k = ctx.get(m.Customer, d.customer_id)
    ctx.check_owner(k.owner_id, k.created_by)
    T = m.PipelineStage
    stage = ctx.get(T, d.stage_id) if d.stage_id else ctx.db.scalar(select(T).where(T.company_id == ctx.cid, T.kind == "open").order_by(T.position))
    data = clean(d, exclude={"stage_id", "probability", "owner_id"})
    o = m.Opportunity(company_id=ctx.cid, no=next_no(ctx, "OP"), stage_id=stage.id, probability=stage.probability if d.probability is None else d.probability,
                      owner_id=assignee(ctx, d.owner_id) if d.owner_id and ctx.can("lead.assign") else ctx.uid, **data)
    ctx.db.add(o)
    ctx.db.flush()
    emit(ctx.db, ctx.cid, "opportunity", o.id)
    return {"id": o.id}


@api.put("/opportunities/{id}")
def edit_opp(id: int, d: OppIn, ctx: Ctx = need("opportunity.edit")):
    o = ctx.get(m.Opportunity, id, lock=True)
    ctx.check_owner(o.owner_id, o.created_by)
    for f, v in clean(d, exclude={"stage_id", "customer_id", "owner_id"}).items():
        if not (f == "probability" and v is None):
            setattr(o, f, v)
    if d.owner_id and ctx.can("lead.assign"):
        o.owner_id = assignee(ctx, d.owner_id)
    emit(ctx.db, ctx.cid, "opportunity", id)
    return {"id": id}


@api.post("/opportunities/{id}/stage")
def move_opp(id: int, stage_id: int = Body(), reason: str | None = Body(None), ctx: Ctx = need("opportunity.edit")):
    o = ctx.get(m.Opportunity, id, lock=True)
    ctx.check_owner(o.owner_id, o.created_by)
    s = ctx.get(m.PipelineStage, stage_id)
    if s.kind != "open" and not (reason or "").strip():
        fail("Give the reason this deal was won or lost.", 422, need="reason")
    N = m.SalesOrder
    if s.kind == "won" and not ctx.db.scalar(select(N.id).where(N.company_id == ctx.cid, N.customer_id == o.customer_id, N.confirmed_at >= o.created_at, N.status != "cancelled").limit(1)):
        fail("A deal is won when its sales order is confirmed. It moves here by itself.", 409)
    to_stage(ctx, o, s, reason)
    lead_follows(ctx, o, s, reason)
    return {"ok": True}


# ---------------------------------------------------------------- follow-ups
class ActivityIn(BaseModel):
    kind: Literal["call", "meeting", "visit", "email", "whatsapp", "task"] = "call"
    subject: str = Field(min_length=2, max_length=300)
    notes: str | None = None
    lead_id: int | None = None
    customer_id: int | None = None
    opportunity_id: int | None = None
    owner_id: int | None = None
    due_at: datetime | None = None
    priority: Literal["low", "medium", "high"] = "medium"
    done: bool = False
    outcome: str | None = None


@api.get("/activities")
def activities(q: ListQ = Depends(), ctx: Ctx = need("activity.edit")):
    A, L, K = m.Activity, m.Lead, m.Customer
    return listing(ctx, q, "Follow-ups", [
        C("id", "", A.id, show=False), C("kind", "Type", A.kind, "status"), C("subject", "Subject", A.subject), C("lead_id", "", A.lead_id, show=False),
        C("customer_id", "", A.customer_id, show=False), C("party", "Lead or customer", func.coalesce(K.name, L.name)), C("owner", "Assigned to", Owner.name, "person"),
        C("due_at", "Due", A.due_at, "datetime"), C("priority", "Priority", A.priority, "status"), C("status", "Status", A.status, "status"),
        C("done_at", "Done", A.done_at, "datetime"), C("outcome", "Outcome", A.outcome)],
        J(A, (L, L.id == A.lead_id), (K, K.id == A.customer_id), (Owner, Owner.id == A.owner_id)), [A.company_id == ctx.cid, *ctx.mine(A.owner_id, A.created_by)],
        [A.subject, L.name, K.name], {"status": A.status, "kind": A.kind, "owner_id": A.owner_id, "overdue": lambda v: and_(A.status == "open", A.due_at < now()),
                                     "today": lambda v: and_(A.status == "open", func.date(A.due_at) <= date.today())}, A.due_at, "due_at")


@api.post("/activities")
def create_activity(d: ActivityIn, ctx: Ctx = need("activity.edit")):
    owner = assignee(ctx, d.owner_id) if d.owner_id else ctx.uid
    if owner != ctx.uid and (ids := ctx.team_ids()) is not None and owner not in ids:
        fail("You can only plan follow-ups for your own team.", 403)
    if d.lead_id:
        lead = ctx.get(m.Lead, d.lead_id, lock=True)
        ctx.check_owner(lead.owner_id, lead.created_by)
        crm.may_see(ctx, lead)
        if d.due_at and not d.done:
            lead.next_followup_on = d.due_at.date()
        if d.done and d.kind != "task" and not lead.first_contact_at:
            lead.first_contact_at = now()
            if lead.status in ("new", "assigned"):
                set_status(ctx, lead, "contacted")
    if d.customer_id:
        k = ctx.get(m.Customer, d.customer_id)
        ctx.check_owner(k.owner_id, k.created_by, owner)
    if not d.done and not d.due_at:
        fail("Choose when this is due.")
    a = m.Activity(company_id=ctx.cid, status="done" if d.done else "open", done_at=now() if d.done else None, **{**clean(d, exclude={"done"}), "owner_id": owner})
    ctx.db.add(a)
    ctx.db.flush()
    emit(ctx.db, ctx.cid, "activity", a.id)
    if owner != ctx.uid:
        notify(ctx, f"New follow-up: {a.subject}", "", "/app/sales/followups", users=[owner])
    return {"id": a.id}


@api.post("/activities/{id}/complete")
def complete_activity(id: int, outcome: str = Body(embed=True, min_length=2), next_at: datetime | None = Body(None), ctx: Ctx = need("activity.edit")):
    a = ctx.get(m.Activity, id, lock=True)
    ctx.check_owner(a.owner_id, a.created_by)
    expect(a, "open")
    a.status, a.done_at, a.outcome = "done", now(), outcome
    if a.lead_id:
        lead = ctx.db.get(m.Lead, a.lead_id)
        lead.first_contact_at = lead.first_contact_at or now()
        lead.next_followup_on = next_at.date() if next_at else None
        if lead.status in ("new", "assigned"):
            set_status(ctx, lead, "contacted")
    if next_at:
        ctx.db.add(m.Activity(company_id=ctx.cid, kind=a.kind, subject=a.subject, lead_id=a.lead_id, customer_id=a.customer_id, opportunity_id=a.opportunity_id,
                              owner_id=a.owner_id, due_at=next_at, priority=a.priority, status="open"))
    emit(ctx.db, ctx.cid, "activity", id)
    return {"ok": True}


@api.post("/activities/{id}/reschedule")
def reschedule(id: int, due_at: datetime = Body(embed=True), ctx: Ctx = need("activity.edit")):
    a = ctx.get(m.Activity, id, lock=True)
    ctx.check_owner(a.owner_id, a.created_by)
    expect(a, "open")
    a.due_at, a.escalated_at = due_at, None
    emit(ctx.db, ctx.cid, "activity", id)
    return {"ok": True}


# ---------------------------------------------------------------- field visits
def metres(a, b, c, d):
    p = math.pi / 180
    x = 0.5 - math.cos((c - a) * p) / 2 + math.cos(a * p) * math.cos(c * p) * (1 - math.cos((d - b) * p)) / 2
    return 12742000 * math.asin(math.sqrt(x))


class VisitIn(BaseModel):
    customer_id: int | None = None
    lead_id: int | None = None
    user_id: int | None = None
    planned_at: datetime
    purpose: str = Field(min_length=2, max_length=300)


class Fix(BaseModel):
    lat: float | None = Field(None, ge=-90, le=90)
    lng: float | None = Field(None, ge=-180, le=180)
    accuracy: float | None = None


class CheckOut(Fix):
    outcome: Literal["interested", "quotation_requested", "order_received", "follow_up", "not_interested", "not_met"]
    notes: str = Field(min_length=2)
    feedback: str | None = None
    fail_reason: str | None = None
    next_followup_on: date | None = None


@api.get("/visits")
def visits(q: ListQ = Depends(), ctx: Ctx = need("visit.view")):
    V, K, L = m.FieldVisit, m.Customer, m.Lead
    return listing(ctx, q, "Field visits", [
        C("id", "", V.id, show=False), C("no", "Visit", V.no, "doc:visit"), C("party", "Customer or lead", func.coalesce(K.name, L.name)), C("city", "City", func.coalesce(K.city, L.city)),
        C("person", "Salesperson", Owner.name, "person"), C("user_id", "", V.user_id, show=False), C("planned_at", "Planned", V.planned_at, "datetime"), C("in_at", "Checked in", V.in_at, "datetime"), C("out_at", "Checked out", V.out_at, "datetime"),
        C("minutes", "Minutes", func.round(func.extract("epoch", V.out_at - V.in_at) / 60), "qty"), C("outcome", "Outcome", V.outcome, "status"), C("status", "Status", V.status, "status"),
        C("purpose", "Purpose", V.purpose, show=False), C("customer_id", "", V.customer_id, show=False), C("lat", "", K.lat, show=False), C("lng", "", K.lng, show=False),
        C("in_lat", "", V.in_lat, show=False), C("in_lng", "", V.in_lng, show=False), C("route_order", "", V.route_order, show=False), C("distance_m", "", V.distance_m, show=False)],
        J(V, (K, K.id == V.customer_id), (L, L.id == V.lead_id), (Owner, Owner.id == V.user_id)), [V.company_id == ctx.cid, *ctx.mine(V.user_id, V.created_by)],
        [V.no, K.name, L.name, V.purpose], {"status": V.status, "user_id": V.user_id, "customer_id": V.customer_id, "missed": lambda _: and_(V.status == "planned", func.date(V.planned_at) < date.today())}, V.planned_at, "-planned_at")


@api.post("/visits")
def plan_visit(d: VisitIn, ctx: Ctx = need("visit.edit")):
    if not (d.customer_id or d.lead_id):
        fail("Choose a customer or a lead to visit.")
    user = d.user_id or ctx.uid
    ids = ctx.team_ids()
    if user != ctx.uid and ids is not None and user not in ids:
        fail("You can only plan visits for your own team.", 403)
    party = ctx.get(m.Customer, d.customer_id) if d.customer_id else ctx.get(m.Lead, d.lead_id)
    ctx.check_owner(party.owner_id, party.created_by, user)
    v = m.FieldVisit(company_id=ctx.cid, no=next_no(ctx, "VS"), status="planned", **{**clean(d), "user_id": assignee(ctx, user)})
    ctx.db.add(v)
    set_status(ctx, v, "planned")
    if user != ctx.uid:
        notify(ctx, f"Visit planned: {party.name}", d.purpose, "/app/sales/visits", users=[user])
    return {"id": v.id}


@api.post("/visits/route")
def set_route(ids: list[int] = Body(embed=True), ctx: Ctx = need("visit.edit")):
    for n, id in enumerate(ids):
        v = ctx.get(m.FieldVisit, id, lock=True)
        ctx.check_owner(v.user_id, v.created_by)
        v.route_order = n
    emit(ctx.db, ctx.cid, "visit")
    return {"ok": True}


def fix_of(ctx, d):
    """Location is stored only after the employee has agreed to it."""
    if d.lat is not None and not ctx.profile.location_consent_at:
        fail("Agree to location capture first, or check in without location.", 403, need="location_consent")
    return d.lat, d.lng


@api.post("/visits/{id}/checkin")
def check_in(id: int, d: Fix, ctx: Ctx = need("visit.edit")):
    v = ctx.get(m.FieldVisit, id, lock=True)
    if v.user_id != ctx.uid:
        fail("Only the person visiting can check in.", 403)
    expect(v, "planned")
    if ctx.db.scalar(select(m.FieldVisit.id).where(m.FieldVisit.user_id == ctx.uid, m.FieldVisit.status == "in_progress")):
        fail("Check out of your current visit first.", 409)
    v.in_at, (v.in_lat, v.in_lng), v.in_accuracy = now(), fix_of(ctx, d), d.accuracy
    k = ctx.db.get(m.Customer, v.customer_id) if v.customer_id else None
    if k and k.lat is not None and d.lat is not None:
        v.distance_m = round(metres(d.lat, d.lng, k.lat, k.lng))
    set_status(ctx, v, "in_progress")
    return {"distance_m": v.distance_m, "on_site": None if v.distance_m is None else v.distance_m <= ctx.setting("visit_radius_m")}


@api.post("/visits/{id}/checkout")
def check_out(id: int, d: CheckOut, ctx: Ctx = need("visit.edit")):
    v = ctx.get(m.FieldVisit, id, lock=True)
    if v.user_id != ctx.uid:
        fail("Only the person visiting can check out.", 403)
    expect(v, "in_progress")
    if d.outcome == "not_met" and not (d.fail_reason or "").strip():
        fail("Say why the visit did not happen.")
    if d.outcome != "not_met" and not (d.feedback or "").strip():
        fail("Write what the customer said.")
    if not d.next_followup_on:
        fail("Choose the next follow-up date.")
    v.out_at, (v.out_lat, v.out_lng) = now(), fix_of(ctx, d)
    v.outcome, v.notes, v.feedback, v.fail_reason, v.next_followup_on = d.outcome, d.notes, d.feedback, d.fail_reason, d.next_followup_on
    set_status(ctx, v, "unsuccessful" if d.outcome == "not_met" else "completed", d.notes[:500])
    name = ctx.db.scalar(select(m.Customer.name).where(m.Customer.id == v.customer_id)) if v.customer_id else ctx.db.scalar(select(m.Lead.name).where(m.Lead.id == v.lead_id))
    if d.next_followup_on:
        ctx.db.add(m.Activity(company_id=ctx.cid, kind="call", subject=f"Follow up after visit to {name}"[:300], customer_id=v.customer_id, lead_id=v.lead_id, owner_id=ctx.uid,
                              due_at=datetime.combine(d.next_followup_on, datetime.min.time().replace(hour=10)).astimezone(), status="open"))
    notify(ctx, f"{ctx.user.name} visited {name}", d.notes, f"/app/doc/visit/{v.id}", users=[ctx.profile.manager_id])
    return {"ok": True}


@api.post("/visits/{id}/cancel")
def cancel_visit(id: int, reason: str = Body(embed=True, min_length=2), ctx: Ctx = need("visit.edit")):
    v = ctx.get(m.FieldVisit, id, lock=True)
    ctx.check_owner(v.user_id, v.created_by)
    expect(v, "planned")
    v.fail_reason = reason
    set_status(ctx, v, "cancelled", reason)
    return {"ok": True}


# ---------------------------------------------------------------- prices, quotations
class LineIn(BaseModel):
    product_id: int
    qty: Decimal = Field(gt=0, le=10_000_000)
    unit_price: Decimal | None = Field(None, ge=0)
    discount_pct: Decimal = Pct
    description: str | None = None


def price_for(ctx, product, customer, quantity):
    """A price agreed with this customer comes first, then the list for their type, then the list for everyone, then the selling price."""
    L, I = m.PriceList, m.PriceListItem
    today = date.today()
    p = ctx.db.scalar(select(I.price).join(L, L.id == I.price_list_id).where(
        L.company_id == ctx.cid, L.active, I.product_id == product.id, I.min_qty <= quantity, or_(L.customer_id.is_(None), L.customer_id == (customer.id if customer else None)), or_(L.customer_category.is_(None), L.customer_category == (customer.category if customer else None)),
        or_(L.starts_on.is_(None), L.starts_on <= today), or_(L.ends_on.is_(None), L.ends_on >= today)).order_by(L.customer_id.is_(None), L.customer_category.is_(None), I.min_qty.desc()).limit(1))
    return product.list_price if p is None else p


@api.post("/price-check")
def price_check(customer_id: int | None = Body(None), warehouse_id: int | None = Body(None), lines: list[LineIn] = Body(), ctx: Ctx = need("quotation.edit", "order.edit", "invoice.post")):
    """Live price and stock for each line while a quotation or order is being written."""
    customer = ctx.get(m.Customer, customer_id) if customer_id else None
    ids = [l.product_id for l in lines]
    P = {p.id: p for p in ctx.db.scalars(select(m.Product).where(m.Product.id.in_(ids)))}
    here, everywhere = stock.available(ctx.db, ctx.cid, ids, warehouse_id), stock.available(ctx.db, ctx.cid, ids)
    inc = stock.incoming(ctx.db, ctx.cid, ids, warehouse_id, include_draft=False)
    held, places, B, W = {}, {}, m.StockBalance, m.Warehouse
    for pid, wid, name, free, kept in ctx.db.execute(select(B.product_id, W.id, W.name, B.on_hand - B.reserved - B.blocked, B.reserved).join(W, W.id == B.warehouse_id).where(B.company_id == ctx.cid, W.active, B.product_id.in_(ids)).order_by(W.name)):
        places.setdefault(pid, []).append(dict(name=name, free=free))
        held[pid] = held.get(pid, ZERO) + (kept if warehouse_id in (None, wid) else ZERO)
    out = []
    for l in lines:
        if p := P.get(l.product_id):
            alt = []
            if here[p.id] < l.qty and p.category_id:
                others = ctx.db.scalars(select(m.Product).where(m.Product.category_id == p.category_id, m.Product.id != p.id, m.Product.active).limit(20)).all()
                free = stock.available(ctx.db, ctx.cid, [o.id for o in others], warehouse_id)
                alt = [dict(id=o.id, sku=o.sku, name=o.name, free=free[o.id]) for o in others if free[o.id] >= l.qty][:3]
            out.append(dict(product_id=p.id, sku=p.sku, hsn=p.hsn, name=p.name, price=price_for(ctx, p, customer, l.qty), tax_rate=p.tax_rate, max_discount=p.max_discount, free=here[p.id], elsewhere=everywhere[p.id] - here[p.id], incoming=inc[p.id], reserved=held.get(p.id, ZERO), places=places.get(p.id, []), alternatives=alt))
    return {"lines": out, "credit": credit_state(ctx, customer) if customer else None, "customer": dict(id=customer.id, email=customer.email) if customer else None}


def sale_items(ctx, Model, lines, customer):
    """Prices come from the price list. A lower typed price counts as a discount, so it cannot slip past approval."""
    if not lines:
        fail("Add at least one product.")
    items, top = [], ZERO
    for l in lines:
        p = ctx.db.get(m.Product, l.product_id)
        if not p or not p.active:
            fail("One of the products is no longer active.")
        base = price_for(ctx, p, customer, l.qty)
        unit = r2(base if l.unit_price is None else l.unit_price)
        real = (1 - unit * (1 - l.discount_pct / 100) / base) * 100 if base else ZERO
        top = max(top, r2(real))
        extra = {"description": l.description} if hasattr(Model, "description") else {}
        items.append(Model(product_id=p.id, qty=l.qty, unit_price=unit, discount_pct=l.discount_pct, tax_rate=p.tax_rate, **extra))
    return items, max(top, ZERO)


class QuoteIn(BaseModel):
    customer_id: int
    opportunity_id: int | None = None
    valid_until: date | None = None
    payment_terms: str | None = None
    delivery_terms: str | None = None
    notes: str | None = None
    email: str | None = None
    items: list[LineIn]


def fill(doc, items, top):
    t = price_lines(items)
    doc.items, doc.subtotal, doc.discount, doc.tax, doc.total, doc.max_discount_pct = items, t["subtotal"], t["discount"], t["tax"], t["total"], min(top, D("999"))


@api.get("/quotations")
def quotations(q: ListQ = Depends(), ctx: Ctx = need("quotation.view")):
    Q, K = m.Quotation, m.Customer
    return listing(ctx, q, "Quotations", [
        C("id", "", Q.id, show=False), C("no", "Quotation", Q.no, "doc:quotation"), C("revision", "Rev", Q.revision, "qty"), C("customer", "Customer", K.name),
        C("quote_on", "Date", Q.quote_on, "date"), C("valid_until", "Valid until", Q.valid_until, "date"), C("owner", "Salesperson", Owner.name, "person"),
        C("max_discount_pct", "Discount", Q.max_discount_pct, "pct"), C("total", "Total", Q.total, "money", total=True), C("status", "Status", Q.status, "status")],
        J(Q, (K, K.id == Q.customer_id), (Owner, Owner.id == Q.owner_id)), [Q.company_id == ctx.cid, *ctx.mine(Q.owner_id, Q.created_by)], [Q.no, K.name],
        {"status": Q.status, "owner_id": Q.owner_id, "customer_id": Q.customer_id, "ending": lambda v: and_(Q.status.in_(("approved", "sent")), Q.valid_until.between(date.today(), date.today() + timedelta(days=7)))}, Q.quote_on)


@api.post("/quotations")
def create_quote(d: QuoteIn, ctx: Ctx = need("quotation.edit")):
    """The customer's only open deal, and the lead behind it, move to Proposal with the first quotation."""
    k = ctx.get(m.Customer, d.customer_id)
    ctx.check_owner(k.owner_id, k.created_by)
    if d.opportunity_id and ctx.get(m.Opportunity, d.opportunity_id).customer_id != k.id:
        fail("That deal belongs to another customer.")
    need_mail(k, d.email)
    x = m.Quotation(company_id=ctx.cid, no=next_no(ctx, "QT"), owner_id=ctx.uid, quote_on=date.today(), status="draft",
                    **{**clean(d, exclude={"items", "email"}), "valid_until": d.valid_until or date.today() + timedelta(days=15)})
    if x.valid_until < date.today():
        fail("The validity date is in the past.")
    fill(x, *sale_items(ctx, m.QuotationItem, d.items, k))
    if not x.opportunity_id and (deal := only_deal(ctx, k.id)):
        x.opportunity_id = deal.id
    ctx.db.add(x)
    set_status(ctx, x, "draft")
    proposal(ctx, x)
    return {"id": x.id, "no": x.no, "tickets": raise_tickets(ctx, x)}


def only_deal(ctx, customer_id):
    """The open deal of a customer, when there is exactly one. With more, a person has to choose."""
    P = m.Opportunity
    rows = ctx.db.scalars(select(P).where(P.company_id == ctx.cid, P.customer_id == customer_id, P.closed_at.is_(None)).limit(2)).all()
    return rows[0] if len(rows) == 1 else None


def proposal(ctx, x):
    """A quotation moves its deal, and the lead behind it, to Proposal and gives the deal its value."""
    o = ctx.db.get(m.Opportunity, x.opportunity_id) if x.opportunity_id else None
    if not o or o.closed_at:
        return
    o.value = x.total
    s, at = stage_of(ctx, "proposal"), ctx.db.get(m.PipelineStage, o.stage_id)
    if s and at.position < s.position:
        to_stage(ctx, o, s, f"Quotation {x.no}")
        lead_follows(ctx, o, s, f"Quotation {x.no}")
    emit(ctx.db, ctx.cid, "opportunity", o.id)


def own_quote(ctx, id):
    x = ctx.get(m.Quotation, id, lock=True)
    ctx.check_owner(x.owner_id, x.created_by)
    return x


@api.put("/quotations/{id}")
def edit_quote(id: int, d: QuoteIn, ctx: Ctx = need("quotation.edit")):
    x = own_quote(ctx, id)
    expect(x, "draft")
    k = ctx.get(m.Customer, d.customer_id)
    ctx.check_owner(k.owner_id, k.created_by)
    need_mail(k, d.email)
    for f, v in clean(d, exclude={"items", "email"}).items():
        if not (f == "valid_until" and v is None):
            setattr(x, f, v)
    fill(x, *sale_items(ctx, m.QuotationItem, d.items, k))
    emit(ctx.db, ctx.cid, "quotation", id)
    proposal(ctx, x)
    return {"id": id, "tickets": raise_tickets(ctx, x)}


@api.post("/quotations/{id}/submit")
def submit_quote(id: int, ctx: Ctx = need("quotation.edit")):
    x = own_quote(ctx, id)
    expect(x, "draft")
    auto = submit(ctx, x, x.max_discount_pct, f"Quotation with {x.max_discount_pct}% discount", x.total)
    if not auto:
        return {"message": "Sent for approval. The customer gets it by e-mail as soon as it is approved."}
    return {"message": f"Quotation {x.no} is on its way to {ctx.db.get(m.Customer, x.customer_id).email}." if x.status == "sent" else "Approved. Outgoing e-mail is not set up yet, so download the PDF and send it yourself."}


@decision("quotation")
def quote_decided(ctx, x, ok, reason):
    """An approved quotation goes to the customer at once."""
    set_status(ctx, x, "approved" if ok else "draft", reason if ok else f"Sent back: {reason}")
    if ok and x.valid_until >= date.today():
        to_customer(ctx, x)


def to_customer(ctx, x):
    from .quote_mail import mail_quote
    if not mail_quote(ctx, x):
        return False
    x.sent_at = now()
    set_status(ctx, x, "sent", f"E-mailed to {ctx.db.get(m.Customer, x.customer_id).email}")
    return True


@api.post("/quotations/{id}/send")
def send_quote(id: int, ctx: Ctx = need("quotation.edit")):
    x = own_quote(ctx, id)
    expect(x, "approved")
    if to_customer(ctx, x):
        return {"message": f"On its way to {ctx.db.get(m.Customer, x.customer_id).email}."}
    x.sent_at = now()
    set_status(ctx, x, "sent")
    return {"message": "Marked as sent. Outgoing e-mail is not set up yet, so send the PDF yourself."}


@api.post("/quotations/{id}/mail")
def mail_again(id: int, email: str | None = Body(None, embed=True), ctx: Ctx = need("quotation.edit")):
    """Once more, or to a corrected address."""
    from .quote_mail import mail_quote
    x = own_quote(ctx, id)
    expect(x, "sent")
    if x.valid_until < date.today():
        fail("This quotation has expired. Revise it first.")
    k = ctx.db.get(m.Customer, x.customer_id)
    need_mail(k, email)
    if not mail_quote(ctx, x):
        fail("Outgoing e-mail is not set up yet. Download the PDF and send it yourself.", 409)
    x.sent_at = now()
    set_status(ctx, x, "sent", f"E-mailed again to {k.email}")
    return {"message": f"On its way to {k.email}."}


@api.post("/quotations/{id}/accept")
def accept_quote(id: int, ctx: Ctx = need("quotation.edit")):
    x = own_quote(ctx, id)
    expect(x, "sent")
    if x.valid_until < date.today():
        fail("This quotation has expired. Revise it first.")
    x.decided_at = now()
    set_status(ctx, x, "accepted")
    if o := order_of_quote(ctx, x):
        return {"message": f"Accepted. Sales order {o.no} is ready with everything from this quotation.", "open": f"/app/doc/order/{o.id}"}
    return {"message": "Accepted. Choose the warehouse to create the sales order."}


@api.post("/quotations/{id}/decline")
def decline_quote(id: int, reason: str = Body(embed=True, min_length=2), ctx: Ctx = need("quotation.edit")):
    x = own_quote(ctx, id)
    expect(x, "sent")
    x.decided_at, x.reject_reason = now(), reason
    set_status(ctx, x, "rejected", reason)
    return {"ok": True}


@api.post("/quotations/{id}/revise")
def revise_quote(id: int, ctx: Ctx = need("quotation.edit")):
    x = own_quote(ctx, id)
    expect(x, "approved", "sent", "rejected", "expired")
    Q = m.Quotation
    top = ctx.db.scalar(select(func.max(Q.revision)).where(Q.company_id == ctx.cid, Q.no == x.no))
    n = Q(company_id=ctx.cid, no=x.no, revision=top + 1, parent_id=x.id, customer_id=x.customer_id, opportunity_id=x.opportunity_id, owner_id=x.owner_id, quote_on=date.today(),
          valid_until=date.today() + timedelta(days=15), payment_terms=x.payment_terms, delivery_terms=x.delivery_terms, notes=x.notes, status="draft")
    k = ctx.db.get(m.Customer, x.customer_id)
    fill(n, *sale_items(ctx, m.QuotationItem, [LineIn(product_id=i.product_id, qty=i.qty, unit_price=i.unit_price, discount_pct=i.discount_pct, description=i.description) for i in x.items], k))
    ctx.db.add(n)
    set_status(ctx, n, "draft", f"Revision of {x.no} rev {x.revision}")
    set_status(ctx, x, "superseded")
    proposal(ctx, n)
    raise_tickets(ctx, n)
    return {"id": n.id, "open": f"/app/sales/quotations/{n.id}/edit"}


# ---------------------------------------------------------------- sales orders
class OrderIn(BaseModel):
    customer_id: int
    warehouse_id: int
    deliver_by: date | None = None
    delivery_address: str | None = None
    payment_terms: str | None = None
    customer_ref: str | None = None
    notes: str | None = None
    email: str | None = None
    items: list[LineIn]


def order_sql(ctx):
    """What the figures of the Sales dashboard mean, as filters of the order list. The query has to join customers."""
    O, K, I, X, N = m.SalesOrder, m.Customer, m.SalesOrderItem, m.SalesInvoice, aliased(m.SalesOrder)
    live, days = O.status.in_(stock.OPEN_ORDER), int(ctx.setting("credit_block_days") or 0)
    line = lambda *w: select(I.id).where(I.order_id == O.id, *w).correlate(O).exists()
    owed = lambda *w: select(func.coalesce(func.sum(OWED), 0)).where(X.company_id == O.company_id, X.customer_id == O.customer_id, OWED > 0, *w).correlate(O).scalar_subquery()
    going = select(func.coalesce(func.sum(N.total), 0)).where(N.company_id == O.company_id, N.customer_id == O.customer_id, N.status.in_(("confirmed", "processing"))).correlate(O).scalar_subquery()
    late = owed(X.invoice_on < date.today() - timedelta(days=days)) > 0 if days else false()
    return {"sure": O.status == "confirmed", "held": and_(live, line(I.reserved > 0), ~line(I.qty > I.dispatched + I.reserved)), "part": O.status == "partially_dispatched", "pending": and_(live, line(I.reserved > 0)),
            "credit": or_(and_(O.status == "draft", or_(late, and_(K.credit_limit > 0, owed() + going + O.total > K.credit_limit))), and_(live, O.credit_override_by.is_(None), late))}


@api.get("/orders")
def orders(q: ListQ = Depends(), ctx: Ctx = need("order.view")):
    O, K, W, I = m.SalesOrder, m.Customer, m.Warehouse, m.SalesOrderItem
    waiting = select(func.coalesce(func.sum(I.qty - I.dispatched - I.reserved), 0)).where(I.order_id == O.id).correlate(O).scalar_subquery()
    live = O.status.in_(stock.OPEN_ORDER)
    units = lambda c: select(func.coalesce(func.sum(c), 0)).where(I.order_id == O.id).correlate(O).scalar_subquery()
    return listing(ctx, q, "Sales orders", [
        C("id", "", O.id, show=False), C("no", "Order", O.no, "doc:order"), C("customer", "Customer", K.name), C("quotation", "Quotation", m.Quotation.no), C("order_on", "Date", O.order_on, "date"),
        C("ordered", "Ordered", units(I.qty), "qty"), C("sent", "Delivered", units(I.dispatched), "qty"), C("to_go", "Pending", case((O.status == "cancelled", 0), else_=units(I.qty - I.dispatched)), "qty"),
        C("total", "Total", O.total, "money", total=True), C("status", "Status", O.status, "status"), C("phone", "Phone", K.phone), C("deliver_by", "Deliver by", O.deliver_by, "date"), C("short", "Waiting for stock", case((live, waiting), else_=0), "qty"),
        C("warehouse", "Warehouse", W.name), C("owner", "Salesperson", Owner.name, "person")],
        J(O, (K, K.id == O.customer_id), (W, W.id == O.warehouse_id), (Owner, Owner.id == O.owner_id), (m.Quotation, m.Quotation.id == O.quotation_id)),
        [O.company_id == ctx.cid, *(ctx.mine(O.owner_id, O.created_by) if ctx.role.scope != "all" else []), *ctx.in_wh(O.warehouse_id)], [O.no, K.name, O.customer_ref, m.Quotation.no],
        {"status": O.status, "owner_id": O.owner_id, "customer_id": O.customer_id, "warehouse_id": O.warehouse_id, "backorder": lambda v: and_(live, waiting > 0), "confirmed_from": lambda v: and_(O.status != "cancelled", func.date(O.confirmed_at) >= on_day(v)), "confirmed_to": lambda v: func.date(O.confirmed_at) <= on_day(v),
         "open": lambda v: live, "from_quote": lambda v: O.quotation_id.isnot(None), **{k: (lambda v, c=c: c) for k, c in order_sql(ctx).items()}}, O.order_on)


@api.post("/orders")
def create_order(d: OrderIn, ctx: Ctx = need("order.edit")):
    k = ctx.get(m.Customer, d.customer_id)
    ctx.check_owner(k.owner_id, k.created_by)
    if not k.active:
        fail("This customer is inactive.")
    need_mail(k, d.email)
    ctx.get(m.Warehouse, d.warehouse_id)
    x = m.SalesOrder(company_id=ctx.cid, no=next_no(ctx, "SO"), owner_id=ctx.uid, order_on=date.today(), status="draft", **clean(d, exclude={"items", "email"}))
    fill(x, *sale_items(ctx, m.SalesOrderItem, d.items, k))
    ctx.db.add(x)
    set_status(ctx, x, "draft")
    return {"id": x.id, "no": x.no}


def own_order(ctx, id):
    x = ctx.get(m.SalesOrder, id, lock=True)
    ctx.check_owner(x.owner_id, x.created_by)
    return x


@api.put("/orders/{id}")
def edit_order(id: int, d: OrderIn, ctx: Ctx = need("order.edit")):
    x = own_order(ctx, id)
    expect(x, "draft")
    if x.quotation_id:
        fail("Lines come from the accepted quotation. Revise the quotation to change them.")
    k = ctx.get(m.Customer, d.customer_id)
    need_mail(k, d.email)
    ctx.get(m.Warehouse, d.warehouse_id)
    for f, v in clean(d, exclude={"items", "email"}).items():
        setattr(x, f, v)
    fill(x, *sale_items(ctx, m.SalesOrderItem, d.items, k))
    emit(ctx.db, ctx.cid, "order", id)
    return {"id": id}


def best_place(ctx, q):
    """The warehouse that can send the most lines of this quotation in full. The first one when no stock decides it."""
    W, need_, best = m.Warehouse, {}, None
    for i in q.items:
        need_[i.product_id] = need_.get(i.product_id, 0) + i.qty
    for w in ctx.db.scalars(select(W).where(W.company_id == ctx.cid, W.active, *ctx.in_wh(W.id)).order_by(W.id)):
        free = stock.available(ctx.db, ctx.cid, list(need_), w.id)
        full = sum(free[p] >= n for p, n in need_.items())
        if best is None or full > best[0]:
            best = (full, w.id)
    return best and best[1]


def order_of_quote(ctx, q, warehouse_id=None, deliver_by=None, delivery_address=None, customer_ref=None):
    """The sales order of an accepted quotation, as a draft. Everything the customer agreed to is copied as it stands; prices are not worked out again."""
    warehouse_id = warehouse_id or best_place(ctx, q)
    if not warehouse_id:
        return None
    delivery_address = (delivery_address or "").strip() or next((a.line for a in ctx.db.get(m.Customer, q.customer_id).addresses if a.kind == "shipping"), None)
    x = m.SalesOrder(company_id=ctx.cid, no=next_no(ctx, "SO"), quotation_id=q.id, customer_id=q.customer_id, owner_id=q.owner_id, warehouse_id=warehouse_id, order_on=date.today(), deliver_by=deliver_by,
                     delivery_address=delivery_address, customer_ref=customer_ref, payment_terms=q.payment_terms, notes=q.notes, status="draft", subtotal=q.subtotal, discount=q.discount, tax=q.tax, total=q.total)
    x.items = [m.SalesOrderItem(product_id=i.product_id, qty=i.qty, unit_price=i.unit_price, discount_pct=i.discount_pct, tax_rate=i.tax_rate, amount=i.amount, tax_amount=i.tax_amount) for i in q.items]
    ctx.db.add(x)
    set_status(ctx, x, "draft", f"From quotation {q.no}")
    set_status(ctx, q, "converted")
    return x


@api.post("/quotations/{id}/convert")
def quote_to_order(id: int, warehouse_id: int = Body(), deliver_by: date | None = Body(None), delivery_address: str | None = Body(None), customer_ref: str | None = Body(None), ctx: Ctx = need("order.edit")):
    """Where, when and to whom the order of this quotation goes. A quotation has one order: while that is a draft, this changes it."""
    q = own_quote(ctx, id)
    ctx.get(m.Warehouse, warehouse_id)
    x = ctx.db.scalar(select(m.SalesOrder).where(m.SalesOrder.company_id == ctx.cid, m.SalesOrder.quotation_id == q.id).with_for_update()) if q.status == "converted" else None
    if x and x.status == "draft":
        x.warehouse_id, x.deliver_by, x.customer_ref = warehouse_id, deliver_by or x.deliver_by, (customer_ref or "").strip() or x.customer_ref
        x.delivery_address = (delivery_address or "").strip() or x.delivery_address
        emit(ctx.db, ctx.cid, "order", x.id)
    else:
        expect(q, "accepted")
        x = order_of_quote(ctx, q, warehouse_id, deliver_by, delivery_address, customer_ref)
    ctx.db.flush()
    return {"id": x.id, "open": f"/app/doc/order/{x.id}"}


def credit_stop(ctx, x, k):
    """Why the credit rule stops this order, or nothing."""
    cr = credit_state(ctx, k)
    if cr["blocked"]:
        return f"{k.name} has {cr['overdue']:,.2f} older than {cr['block_days']} days. Collect that amount to release the order."
    if k.credit_limit > 0 and cr["outstanding"] + cr["open_orders"] + x.total > k.credit_limit:
        return f"This order takes {k.name} past the credit limit of {k.credit_limit:,.2f}."
    return None


@api.post("/orders/{id}/confirm")
def confirm(id: int, override_reason: str | None = Body(None, embed=True), ctx: Ctx = need("order.confirm")):
    x = own_order(ctx, id)
    expect(x, "draft")
    k = ctx.db.get(m.Customer, x.customer_id, with_for_update=True)
    from .controls import released
    if why := credit_stop(ctx, x, k):
        if free := released(ctx, x):
            x.credit_override_by, x.credit_override_reason = free.data.get("decided_by") or ctx.uid, f"{free.no}: {free.title}"
        elif not (override_reason or "").strip():
            notify(ctx, f"Credit block: {x.no}", why, f"/app/doc/order/{x.id}", "bad", users=[x.owner_id], perm="sales.dashboard", dedupe=f"credit:{x.id}")
            ctx.db.commit()  # keep the alert although the order is refused
            fail(why, 409, blocked=True, can_override=ctx.can("credit.override"))
        else:
            ctx.require("credit.override")
            x.credit_override_by, x.credit_override_reason = ctx.uid, override_reason.strip()
    auto = submit(ctx, x, ZERO if x.quotation_id else x.max_discount_pct, f"Sales order with {x.max_discount_pct}% discount", x.total)
    return {"message": "Order confirmed." if auto else "Sent for approval because of the discount."}


@decision("order")
def order_decided(ctx, x, ok, reason):
    if not ok:
        return set_status(ctx, x, "draft", f"Sent back: {reason}")
    x.confirmed_at = now()
    set_status(ctx, x, "confirmed", reason)
    for i in sorted(x.items, key=lambda i: i.product_id):
        stock.reserve_item(ctx, x, i)
    raise_shortage(ctx, x)
    if any(i.reserved for i in x.items):
        notify(ctx, f"{x.no} is ready to pick", "Stock is reserved.", f"/app/doc/order/{x.id}", perm="pick.do", warehouse_id=x.warehouse_id)
    win(ctx, x)


def win(ctx, x):
    """A confirmed order closes the deal and the lead it came from."""
    q = ctx.db.get(m.Quotation, x.quotation_id) if x.quotation_id else None
    o = ctx.db.get(m.Opportunity, q.opportunity_id) if q and q.opportunity_id else only_deal(ctx, x.customer_id)
    s = stage_of(ctx, "won")
    if o and s and not o.closed_at:
        o.value = x.total
        to_stage(ctx, o, s, f"Order {x.no}")
        lead_follows(ctx, o, s, f"Order {x.no}")


def unwin(ctx, x):
    """The order that won a deal was cancelled, so the deal is open again."""
    P, G = m.Opportunity, m.PipelineStage
    s = stage_of(ctx, "negotiation") or ctx.db.scalar(select(G).where(G.company_id == ctx.cid, G.kind == "open").order_by(G.position.desc()).limit(1))
    for o in ctx.db.scalars(select(P).where(P.company_id == ctx.cid, P.customer_id == x.customer_id, P.close_reason == f"Order {x.no}")) if s else ():
        to_stage(ctx, o, s, f"Order {x.no} was cancelled")
        lead_follows(ctx, o, s, f"Order {x.no} was cancelled")


def raise_shortage(ctx, x):
    """Ask Purchase for what this order cannot get, after counting stock that is already on its way."""
    short = {i.id: i for i in x.items if i.qty > i.reserved + i.dispatched}
    if not short:
        return None
    R, RI = m.PurchaseRequisition, m.PurchaseRequisitionItem
    covered = set(ctx.db.scalars(select(RI.sales_order_item_id).join(R, R.id == RI.requisition_id).where(RI.sales_order_item_id.in_(short), R.status.not_in(("rejected", "cancelled")))))
    ids = list({i.product_id for i in short.values()})
    ctx.db.flush()
    inc, req, need_all = (f(ctx.db, ctx.cid, ids, x.warehouse_id) for f in (stock.incoming, stock.requested, stock.backlog))
    P = {p.id: p for p in ctx.db.scalars(select(m.Product).where(m.Product.id.in_(ids)))}
    items = []
    for i in short.values():
        gap = i.qty - i.reserved - i.dispatched
        if i.id in covered:
            continue
        if ctx.setting("count_incoming"):
            spare = max(inc[i.product_id] + req[i.product_id] - (need_all[i.product_id] - gap), ZERO)
            gap = max(gap - spare, ZERO)
        if gap > 0:
            items.append(RI(product_id=i.product_id, qty=gap, est_rate=P[i.product_id].standard_cost, sales_order_item_id=i.id))
    who = ctx.db.scalar(select(m.Customer.name).where(m.Customer.id == x.customer_id))
    if not items:
        notify(ctx, f"{x.no} is waiting for stock", "Enough is already on order. It will be held for this order when it arrives.", f"/app/doc/order/{x.id}", "warn", users=[x.owner_id])
        return None
    pr = R(company_id=ctx.cid, no=next_no(ctx, "PR"), source="shortage", requested_by=ctx.uid, warehouse_id=x.warehouse_id, sales_order_id=x.id, required_on=x.deliver_by, priority="high",
           justification=f"Shortage on {x.no} for {who}", amount=sum((r2(i.qty * i.est_rate) for i in items), ZERO), items=items, status="draft")
    ctx.db.add(pr)
    ctx.db.flush()
    submit(ctx, pr, pr.amount, f"Shortage for {x.no}")
    notify(ctx, f"New shortage requisition {pr.no}", f"{x.no} is short of stock. It was raised for {len(items)} product(s).", f"/app/doc/requisition/{pr.id}", "warn", perm="rfq.edit")
    notify(ctx, f"{x.no} is short of stock", f"Purchase has been asked to buy it ({pr.no}).", f"/app/doc/order/{x.id}", "warn", users=[x.owner_id])
    return pr


@api.post("/orders/{id}/allocate")
def allocate(id: int, ctx: Ctx = need("reserve.manage", "order.confirm")):
    """Try again to hold stock for the lines still waiting."""
    x = ctx.get(m.SalesOrder, id, lock=True)
    expect(x, *stock.OPEN_ORDER)
    got = sum((stock.reserve_item(ctx, x, i) for i in sorted(x.items, key=lambda i: i.product_id)), ZERO)
    raise_shortage(ctx, x)
    return {"message": f"{got.normalize():f} more units held." if got else "No free stock yet."}


@api.post("/orders/{id}/schedule")
def schedule(id: int, deliver_by: date = Body(), delivery_slot: str | None = Body(None, max_length=60), reason: str = Body(min_length=3, max_length=300), ctx: Ctx = need("order.edit")):
    """The day the goods should reach the customer. The warehouse sees the new day at once."""
    x = own_order(ctx, id)
    expect(x, "draft", "confirmed", "processing", "partially_dispatched")
    if deliver_by < date.today():
        fail("Choose today or a later day.", 422, fields={"deliver_by": "Choose today or a later day."})
    old, x.deliver_by = x.deliver_by, deliver_by
    said = f"Delivery moved from {old:%d %b} to {deliver_by:%d %b}" if old and old != deliver_by else f"Delivery on {deliver_by:%d %b}"
    x.notes = f"{x.notes or ''}\n{said}{f', {delivery_slot}' if delivery_slot else ''}: {reason}".strip()
    if x.status != "draft":
        T = m.PickingTask
        notify(ctx, f"{x.no}: {said}", reason, f"/app/doc/order/{id}", users=[u for u in {x.owner_id, *ctx.db.scalars(select(T.assigned_to).where(T.order_id == id, T.assigned_to.is_not(None)))} if u != ctx.uid])
    emit(ctx.db, ctx.cid, "order", id)
    return {"message": f"{said}."}


@api.post("/orders/{id}/amend")
def amend(id: int, lines: list[dict] = Body(), reason: str = Body(min_length=3), ctx: Ctx = need("order.cancel")):
    """Change quantities on a confirmed order. Never below what is picked, invoiced or dispatched."""
    x = own_order(ctx, id)
    expect(x, "confirmed", "processing", "partially_dispatched")
    new = {int(l["id"]): D(str(l["qty"])) for l in lines}
    notes = []
    for i in x.items:
        q = new.get(i.id, i.qty)
        if q == i.qty:
            continue
        held = ctx.db.scalars(select(m.StockReservation).where(m.StockReservation.order_item_id == i.id, m.StockReservation.status == "active").with_for_update()).all()
        floor = max(i.dispatched + sum((r.picked - r.consumed for r in held), ZERO), i.invoiced)
        if q < floor or q <= 0:
            fail(f"The new quantity cannot be below {max(floor, D(1)).normalize():f}, which is already picked or dispatched.")
        for r in held:
            extra = i.reserved + i.dispatched - q
            if extra > 0:
                give = min(extra, r.qty - r.picked)
                b = stock.balance(ctx, r.warehouse_id, r.product_id)
                b.reserved, i.reserved, r.qty = b.reserved - give, i.reserved - give, r.qty - give
                if r.qty == r.consumed:
                    r.status = "released" if not r.consumed else "consumed"
        notes.append(f"{i.qty.normalize():f} to {q.normalize():f}")
        i.qty = q
    if not notes:
        fail("Nothing was changed.")
    t = price_lines(x.items)
    x.subtotal, x.discount, x.tax, x.total = t["subtotal"], t["discount"], t["tax"], t["total"]
    ctx.db.flush()
    for i in x.items:
        if i.qty > i.reserved + i.dispatched:
            stock.reserve_item(ctx, x, i)
    raise_shortage(ctx, x)
    stock.allocate_backorders(ctx, x.warehouse_id, {i.product_id for i in x.items})  # freed units go to waiting orders
    set_status(ctx, x, "dispatched" if all(i.dispatched == i.qty for i in x.items) else x.status, f"Amended ({', '.join(notes)}): {reason}")
    return {"message": "Order amended."}


@api.post("/orders/{id}/cancel")
def cancel_order(id: int, reason: str = Body(embed=True, min_length=3), ctx: Ctx = need("order.cancel", "order.edit")):
    x = own_order(ctx, id)
    if x.status not in ("draft", "pending_approval"):
        ctx.require("order.cancel")
    expect(x, "draft", "pending_approval", "confirmed", "processing")
    K = m.PickingTask
    for t in ctx.db.scalars(select(K).where(K.order_id == id, K.status.in_(("open", "picked", "packed"))).with_for_update()):
        if t.status == "packed":
            fail("Goods are already packed. Ask the warehouse to unpack them first.", 409)
        for i in t.items:
            r = ctx.db.get(m.StockReservation, i.reservation_id)
            r.picked -= i.qty if t.status == "open" else i.picked
        set_status(ctx, t, "cancelled", reason)
    ctx.db.flush()
    for r in ctx.db.scalars(select(m.StockReservation).where(m.StockReservation.order_id == id, m.StockReservation.status == "active").order_by(m.StockReservation.product_id)).all():
        stock.release(ctx, r, f"Order cancelled: {reason}")
    withdraw_approvals(ctx, x, "Order cancelled")
    x.cancel_reason = reason
    set_status(ctx, x, "cancelled", reason)
    unwin(ctx, x)
    stock.allocate_backorders(ctx, x.warehouse_id, {i.product_id for i in x.items})
    for pr in ctx.db.scalars(select(m.PurchaseRequisition).where(m.PurchaseRequisition.sales_order_id == id, m.PurchaseRequisition.status.not_in(("rejected", "cancelled", "ordered")))):
        notify(ctx, f"Review {pr.no}: {x.no} was cancelled", reason, f"/app/doc/requisition/{pr.id}", "warn", perm="rfq.edit")
    return {"message": "Order cancelled and its stock released."}


# ---------------------------------------------------------------- collections
@api.get("/outstanding")
def outstanding(q: ListQ = Depends(), ctx: Ctx = need("collection.view", "accounts.view")):
    I, K, X = m.SalesInvoice, m.Customer, m.CollectionFollowup
    age = date.today() - I.invoice_on
    promise = select(func.max(X.promise_on)).where(X.invoice_id == I.id).correlate(I).scalar_subquery()

    def bucket(v):
        lo, hi = {"0-15": (0, 15), "16-30": (16, 30), "31-60": (31, 60), "61-90": (61, 90), "90+": (91, 99999)}.get(v, (0, 99999))
        return age.between(lo, hi)
    return listing(ctx, q, "Outstanding invoices", [
        C("id", "", I.id, show=False), C("no", "Invoice", I.no, "doc:invoice"), C("customer_id", "", I.customer_id, show=False), C("customer", "Customer", K.name), C("owner", "Salesperson", Owner.name, "person"),
        C("invoice_on", "Date", I.invoice_on, "date"), C("due_on", "Due", I.due_on, "date"), C("age", "Days", age, "qty"), C("total", "Invoice total", I.total, "money", total=True),
        C("balance", "Balance", OWED, "money", total=True), C("promise_on", "Promised", promise, "date")],
        J(I, (K, K.id == I.customer_id), (Owner, Owner.id == I.owner_id)), [I.company_id == ctx.cid, OWED > 0, *ctx.mine(I.owner_id)], [I.no, K.name],
        {"customer_id": I.customer_id, "overdue": lambda v: I.due_on < date.today(), "bucket": bucket, "owner_id": I.owner_id}, I.invoice_on, "-age")


class CollectIn(BaseModel):
    customer_id: int
    invoice_id: int | None = None
    channel: Literal["call", "visit", "email", "whatsapp", "letter"] = "call"
    notes: str = Field(min_length=2, max_length=500)
    promise_on: date | None = None
    promise_amount: Decimal | None = Field(None, gt=0)
    next_on: date | None = None


@api.get("/collections")
def collections(q: ListQ = Depends(), ctx: Ctx = need("collection.view", "accounts.view")):
    X, K, I = m.CollectionFollowup, m.Customer, m.SalesInvoice
    return listing(ctx, q, "Collection follow-ups", [
        C("id", "", X.id, show=False), C("created_at", "Date", X.created_at, "date"), C("customer", "Customer", K.name), C("invoice", "Invoice", I.no), C("channel", "By", X.channel, "status"),
        C("notes", "Notes", X.notes), C("promise_on", "Promised on", X.promise_on, "date"), C("promise_amount", "Promised", X.promise_amount, "money"), C("next_on", "Next", X.next_on, "date"),
        C("owner", "By whom", Owner.name, "person"), C("status", "Status", X.status, "status")],
        J(X, (K, K.id == X.customer_id), (I, I.id == X.invoice_id), (Owner, Owner.id == X.owner_id)), [X.company_id == ctx.cid, *ctx.mine(X.owner_id)], [K.name, I.no, X.notes],
        {"status": X.status, "customer_id": X.customer_id}, X.created_at)


@api.post("/collections")
def create_collection(d: CollectIn, ctx: Ctx = need("collection.edit")):
    k = ctx.get(m.Customer, d.customer_id)
    ctx.check_owner(k.owner_id, k.created_by)
    if d.invoice_id and ctx.get(m.SalesInvoice, d.invoice_id).customer_id != k.id:
        fail("That invoice belongs to another customer.")
    for old in ctx.db.scalars(select(m.CollectionFollowup).where(m.CollectionFollowup.customer_id == k.id, m.CollectionFollowup.invoice_id == d.invoice_id, m.CollectionFollowup.status == "open")):
        old.status = "done"
    x = m.CollectionFollowup(company_id=ctx.cid, owner_id=ctx.uid, status="open" if (d.next_on or d.promise_on) else "done", **clean(d))
    ctx.db.add(x)
    ctx.db.flush()
    emit(ctx.db, ctx.cid, "collection", x.id)
    return {"id": x.id}


# ---------------------------------------------------------------- targets and incentives
class TargetIn(BaseModel):
    user_id: int | None = None
    team_id: int | None = None
    product_id: int | None = None
    category_id: int | None = None
    customer_id: int | None = None
    brand: str | None = Field(None, max_length=80)
    metric: Literal["revenue", "collection", "margin", "orders", "conversions", "visits"] = "revenue"
    starts_on: date
    ends_on: date
    target: Decimal = Field(gt=0)


def achieved(ctx, t):
    """Actual figure for a target, always from posted records."""
    db = ctx.db
    P = m.EmployeeProfile
    users = [t.user_id] if t.user_id else list(db.scalars(select(P.user_id).where(P.company_id == ctx.cid, P.team_id == t.team_id))) if t.team_id else None

    def own(c):
        return [] if users is None else [c.in_(users)]
    if t.metric in ("revenue", "collection", "margin"):
        from .perf import measure, scope
        return measure(ctx, t.metric, t.starts_on, t.ends_on, **scope(t))
    M, when, who, extra = {"orders": (m.SalesOrder, m.SalesOrder.confirmed_at, m.SalesOrder.owner_id, m.SalesOrder.status != "cancelled"),
                           "conversions": (m.Lead, m.Lead.converted_at, m.Lead.owner_id, True),
                           "visits": (m.FieldVisit, m.FieldVisit.out_at, m.FieldVisit.user_id, m.FieldVisit.status == "completed")}[t.metric]
    return D(db.scalar(select(func.count()).select_from(M).where(M.company_id == ctx.cid, func.date(when).between(t.starts_on, t.ends_on), extra, *own(who))))


@api.get("/targets")
def targets(period: str = "current", ctx: Ctx = need("target.view")):
    T, P = m.SalesTarget, m.EmployeeProfile
    where, today, ids = [T.company_id == ctx.cid], date.today(), ctx.team_ids()
    if period == "current":
        where += [T.starts_on <= today, T.ends_on >= today]
    if ctx.role.home.startswith("/app/sales/me"):  # D4 is about the person; team figures stay with the Sales Manager
        where.append(T.user_id == ctx.uid)
    elif ids is not None:
        where.append(or_(T.user_id.in_(ids), T.team_id == ctx.profile.team_id))
    rows = ctx.db.execute(select(T, m.User.name, m.Team.name, func.coalesce(m.Product.name, T.brand, m.Customer.name), m.ProductCategory.name).outerjoin(m.Customer, m.Customer.id == T.customer_id).outerjoin(m.User, m.User.id == T.user_id).outerjoin(m.Team, m.Team.id == T.team_id)
                          .outerjoin(m.Product, m.Product.id == T.product_id).outerjoin(m.ProductCategory, m.ProductCategory.id == T.category_id).where(*where).order_by(T.starts_on.desc(), T.id).limit(200)).all()
    out = []
    for t, user, team, product, segment in rows:
        a = achieved(ctx, t)
        days, gone = (t.ends_on - t.starts_on).days + 1, max(0, min((today - t.starts_on).days + 1, (t.ends_on - t.starts_on).days + 1))
        out.append(dict(id=t.id, who=user or team or "Company", kind="person" if user else "team" if team else "company", product=product, segment=segment, metric=t.metric, starts_on=t.starts_on, ends_on=t.ends_on,
                        target=t.target, achieved=a, pct=r2(a / t.target * 100), pace=r2(D(gone) / days * 100), user_id=t.user_id))
    return {"items": out}


@api.post("/targets")
def create_target(d: TargetIn, ctx: Ctx = need("target.manage")):
    if d.ends_on < d.starts_on:
        fail("The end date is before the start date.")
    if d.user_id and d.team_id:
        fail("Set the target for a person or a team, not both.")
    if d.product_id and d.category_id:
        fail("Set the target for a product or a segment, not both.")
    d.brand = d.brand or None
    if sum(bool(x) for x in (d.product_id, d.category_id, d.brand, d.customer_id)) > 1:
        fail("Choose one of product, segment, brand or customer.")
    if (d.product_id or d.category_id or d.brand) and d.metric not in ("revenue", "margin"):
        fail("A target for a product, a brand or a segment counts revenue or margin.")
    if d.customer_id:
        d.metric in ("revenue", "margin", "collection") or fail("A target for a customer counts money.")
        ctx.get(m.Customer, d.customer_id)
    if d.category_id and not ctx.db.get(m.ProductCategory, d.category_id):
        fail("Choose a segment from the list.")
    if d.user_id:
        assignee(ctx, d.user_id)
    if d.team_id:
        ctx.get(m.Team, d.team_id)
    t = m.SalesTarget(company_id=ctx.cid, **d.model_dump())
    from .perf import overlaps
    if o := overlaps(ctx, t):
        fail(f"There is already a target for the same thing from {o.starts_on:%d %b %Y} to {o.ends_on:%d %b %Y}. Change the dates, or remove that one first.", 409)
    ctx.db.add(t)
    ctx.db.flush()
    emit(ctx.db, ctx.cid, "target", t.id)
    if d.user_id:
        notify(ctx, "You have a new target", f"{d.metric.capitalize()} from {d.starts_on:%d %b} to {d.ends_on:%d %b}", "/app/sales/targets", users=[d.user_id])
    return {"id": t.id}


@api.delete("/targets/{id}")
def delete_target(id: int, ctx: Ctx = need("target.manage")):
    if ctx.db.scalar(select(m.IncentiveRun.id).where(m.IncentiveRun.target_id == id)):
        fail("An incentive was calculated from this target, so it must be kept.", 409)
    ctx.db.delete(ctx.get(m.SalesTarget, id))
    return {"ok": True}


class SlabIn(BaseModel):
    reach: Decimal = Field(ge=0, le=10000)
    rate: Decimal = Field(Decimal(0), ge=0, le=100)
    fixed: Decimal = Field(Decimal(0), ge=0)


class RuleIn(BaseModel):
    name: str = Field(min_length=2)
    min_achievement: Decimal = Field(Decimal(100), ge=0)
    rate_pct: Decimal = Field(Decimal(0), ge=0, le=100)
    fixed_amount: Decimal = Field(Decimal(0), ge=0)
    basis: Literal["revenue", "collection", "margin"] = "revenue"
    slabs: list[SlabIn] = Field([], max_length=20)
    starts_on: date | None = None
    ends_on: date | None = None
    role_id: int | None = None
    team_id: int | None = None


@api.get("/incentive-rules")
def rules(ctx: Ctx = need("target.view")):
    R, U = m.IncentiveRule, m.User
    rows = ctx.db.execute(select(R, U.name, m.Role.name, m.Team.name).outerjoin(U, U.id == R.approved_by).outerjoin(m.Role, m.Role.id == R.role_id).outerjoin(m.Team, m.Team.id == R.team_id).where(R.company_id == ctx.cid).order_by(R.active.desc(), R.name, R.version.desc()))
    return {"items": [dict(id=r.id, name=r.name, min_achievement=r.min_achievement, rate_pct=r.rate_pct, fixed_amount=r.fixed_amount, active=r.active, basis=r.basis, slabs=[dict(reach=s["from"], rate=s["rate"], fixed=s.get("fixed") or 0) for s in r.slabs or []], starts_on=r.starts_on, ends_on=r.ends_on,
                           version=r.version, role=role, team=team, role_id=r.role_id, team_id=r.team_id, approved_by=by, can_approve=not r.approved_by and may_agree(ctx, r)) for r, by, role, team in rows],
            "roles": [dict(value=i, label=n) for i, n in ctx.db.execute(select(m.Role.id, m.Role.name).where(m.Role.key.not_in(("supplier", "dealer"))).order_by(m.Role.name))]}


def may_agree(ctx, r):
    """A rule counts once somebody other than its writer agreed to it. The owner needs nobody."""
    return ctx.role.key == "owner" or (ctx.can("target.manage") and r.created_by != ctx.uid)


def save_rule(ctx, d, **more):
    v = d.model_dump(exclude={"slabs"})
    if d.starts_on and d.ends_on and d.ends_on < d.starts_on:
        fail("The end date is before the start date.")
    if len({s.reach for s in d.slabs}) != len(d.slabs):
        fail("Two steps start at the same percentage.")
    if d.role_id and not ctx.db.get(m.Role, d.role_id):
        fail("Choose a role from the list.")
    if d.team_id:
        ctx.get(m.Team, d.team_id)
    steps = sorted(d.slabs, key=lambda s: s.reach)
    if steps:
        v.update(min_achievement=steps[0].reach, rate_pct=steps[0].rate, fixed_amount=steps[0].fixed)
    r = m.IncentiveRule(company_id=ctx.cid, created_by=ctx.uid, approved_by=ctx.uid if ctx.role.key == "owner" else None, slabs=[{"from": float(s.reach), "rate": float(s.rate), "fixed": float(s.fixed)} for s in steps] or None, **v, **more)
    ctx.db.add(r)
    ctx.db.flush()
    if not r.approved_by:
        notify(ctx, f"Incentive rule to agree: {r.name}", f"Version {r.version}. It does not count before that.", "/app/sales/targets", "warn", perm="target.manage")
    return r


@api.post("/incentive-rules")
def add_rule(d: RuleIn, ctx: Ctx = need("target.manage")):
    r = save_rule(ctx, d)
    return {"id": r.id, "message": "Rule saved." if r.approved_by else "Rule saved. It counts once somebody else agrees to it."}


@api.post("/incentive-rules/{id}/version")
def next_version(id: int, d: RuleIn, ctx: Ctx = need("target.manage")):
    """A rule is never rewritten: the new version starts on a date, and the old one ends the day before. Incentives already worked out keep theirs."""
    old = ctx.get(m.IncentiveRule, id, lock=True)
    root = old.root_id or old.id
    R = m.IncentiveRule
    if ctx.db.scalar(select(R.id).where(R.root_id == root, R.version > old.version)):
        fail("There is already a newer version. Change that one.", 409)
    if not d.starts_on or (old.starts_on and d.starts_on <= old.starts_on):
        fail("Say from which day the new version counts, after the start of the old one.", fields={"starts_on": "Needed."})
    r = save_rule(ctx, d, version=old.version + 1, root_id=root)
    if r.approved_by:
        old.ends_on = min(old.ends_on or d.starts_on, d.starts_on - timedelta(days=1))
    return {"id": r.id, "message": f"Version {r.version} saved."}


@api.post("/incentive-rules/{id}/approve")
def agree_rule(id: int, ctx: Ctx = need("target.manage")):
    r = ctx.get(m.IncentiveRule, id, lock=True)
    may_agree(ctx, r) or fail("Somebody else has to agree to this rule.", 403)
    if r.approved_by:
        fail("This rule is already agreed.", 409)
    r.approved_by = ctx.uid
    old = ctx.db.scalar(select(m.IncentiveRule).where(m.IncentiveRule.version == r.version - 1, or_(m.IncentiveRule.root_id == r.root_id, m.IncentiveRule.id == r.root_id))) if r.root_id else None
    if old:
        old.ends_on = min(old.ends_on or r.starts_on, r.starts_on - timedelta(days=1))
    return {"message": "The rule counts from now on."}


@api.post("/incentive-rules/{id}/toggle")
def toggle_rule(id: int, ctx: Ctx = need("target.manage")):
    r = ctx.get(m.IncentiveRule, id, lock=True)
    r.active = not r.active
    return {"ok": True}


@api.get("/incentives")
def incentives(q: ListQ = Depends(), ctx: Ctx = need("target.view")):
    N, R = m.IncentiveRun, m.IncentiveRule
    return listing(ctx, q, "Incentives", [C("id", "", N.id, show=False), C("no", "Number", N.no, "doc:incentive"), C("person", "Salesperson", Owner.name, "person"), C("rule", "Rule", R.name),
                   C("achieved", "Achieved", N.achieved, "money"), C("achievement_pct", "Of target", N.achievement_pct, "pct"), C("amount", "Incentive", N.amount, "money", total=True), C("status", "Status", N.status, "status")],
                   J(N, (R, R.id == N.rule_id), (Owner, Owner.id == N.user_id)), [N.company_id == ctx.cid, *ctx.mine(N.user_id)], [N.no], {"status": N.status})


@api.get("/targets/{id}/incentive")
def preview_incentive(id: int, ctx: Ctx = need("target.manage")):
    """What it would be today. Nothing is saved."""
    from .perf import shown, workings
    return shown(workings(ctx, ctx.get(m.SalesTarget, id)))


@api.post("/targets/{id}/incentive")
def calculate(id: int, ctx: Ctx = need("target.manage")):
    """The highest step reached counts. The result waits for approval, and exists once for each target."""
    from .perf import run_incentive
    t = ctx.get(m.SalesTarget, id, lock=True)
    if t.ends_on > date.today() and not ctx.setting("incentive_early"):
        fail(f"This target runs until {t.ends_on:%d %b %Y}. Work the incentive out after that day, or allow it earlier in Settings.")
    n = run_incentive(ctx, t)
    return {"id": n.id, "open": f"/app/doc/incentive/{n.id}"}


@decision("incentive")
def incentive_decided(ctx, n, ok, reason):
    set_status(ctx, n, "approved" if ok else "rejected", reason)
    if ok:
        emit(ctx.db, ctx.cid, "incentive.approved", n.id)
        notify(ctx, f"Incentive {n.no} is ready for payroll", "The next payroll takes it once.", f"/app/doc/incentive/{n.id}", perm="payroll.run")
    notify(ctx, f"Incentive {n.no} {n.status}", f"{n.amount:,.2f}", "/app/sales/targets", "good" if ok else "bad", users=[n.user_id])
