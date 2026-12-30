"""For people away from the office: the one-time code for attendance, and work done on a phone while there was no internet."""
import hmac
import secrets
from datetime import datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Body, HTTPException
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select

from . import models as m, sales_api as sales, shared
from .core import Ctx, digest, email, fail, need, notify, now
from .db import SessionLocal, settings
from .engine import R, make

api = APIRouter(tags=["Field work"])
MINUTES, TRIES, KEEP_HOURS = 10, 5, 72


class Code(R):
    """Not a register: nobody can list or open these."""
    __mapper_args__ = {"polymorphic_identity": "punch_code"}


class Once(R):
    """Remembers the answer to a request that a phone may send twice, because the first answer never arrived."""
    __mapper_args__ = {"polymorphic_identity": "once"}


# ---------------------------------------------------------------- one-time code for attendance in the field
def newest(db, ctx):
    return db.scalar(select(Code).where(R.company_id == ctx.cid, R.user_id == ctx.uid, R.status == "new").order_by(R.id.desc()).limit(1))


@api.post("/hr/punch/code")
def send_code(ctx: Ctx = need()):
    from .admin_api import limit
    if ctx.supplier_id or ctx.profile.customer_id:
        fail("Not found", 404)
    limit(f"code:{ctx.uid}", 5, 600)
    for old in ctx.db.scalars(select(Code).where(R.company_id == ctx.cid, R.user_id == ctx.uid, R.status == "new")):
        old.status = "replaced"
    code, salt = f"{secrets.randbelow(10 ** 6):06d}", secrets.token_hex(16)
    until = now() + timedelta(minutes=MINUTES)
    ctx.db.add(Code(company_id=ctx.cid, no=salt, status="new", user_id=ctx.uid, data={"hash": digest(f"{salt}:{ctx.uid}:{code}"), "until": until.isoformat(), "tries": 0}))
    if settings.smtp_host and ctx.user.email.lower() not in shared.ADDRESSES:
        email(ctx.db, ctx.cid, ctx.user.email, "Your attendance code", f"Your code is {code}. It works once, for {MINUTES} minutes.")
        return {"sent": "email", "minutes": MINUTES, "message": "The code is on its way to your e-mail."}
    return {"sent": "app", "code": code, "minutes": MINUTES}


def use_code(ctx, given):
    x = newest(ctx.db, ctx)
    if not given:
        fail("Get your one-time code first, then type it here.", need="code")
    if not x or datetime.fromisoformat(x.data["until"]) < now():
        fail("That code is no longer valid. Get a new one.", need="code")
    if x.data["tries"] >= TRIES:
        fail("Too many wrong codes. Get a new one.", need="code")
    if not hmac.compare_digest(x.data["hash"], digest(f"{x.no}:{ctx.uid}:{given.strip()}")):
        with SessionLocal() as own:  # counted even though this request is refused
            y = own.scalar(select(Code).where(R.id == x.id).with_for_update())
            y.data = {**y.data, "tries": y.data["tries"] + 1}
            own.commit()
        fail("That is not the code. Check it and try again.", need="code")
    x = ctx.db.scalar(select(Code).where(R.id == x.id).with_for_update().execution_options(populate_existing=True))
    if x.status != "new":
        fail("That code was already used. Get a new one.", 409, need="code")
    x.status = "used"


# ---------------------------------------------------------------- work done without internet
class FollowUp(BaseModel):
    outcome: str = Field(min_length=2)
    next_at: datetime | None = None


def need_id(id):
    return id or fail("Not found", 404)


def do_checkin(ctx, id, d, at):
    r = sales.check_in(need_id(id), sales.Fix(**d), ctx)
    if at:
        ctx.db.get(m.FieldVisit, id).in_at = at
    return r


def do_checkout(ctx, id, d, at):
    r = sales.check_out(need_id(id), sales.CheckOut(**d), ctx)
    if at:
        v = ctx.db.get(m.FieldVisit, id)
        v.out_at = max(at, v.in_at)
    return r


def do_followup(ctx, id, d, at):
    f = FollowUp(**d)
    r = sales.complete_activity(need_id(id), f.outcome, f.next_at, ctx)
    if at:
        ctx.db.get(m.Activity, id).done_at = at
    return r


def do_lead(ctx, id, d, at):
    return sales.create_lead(sales.LeadIn(**d), ctx)


def do_order(ctx, id, d, at):
    return written(ctx, "order", "Sales order", sales.create_order(sales.OrderIn(**d), ctx), at)


def do_quotation(ctx, id, d, at):
    return written(ctx, "quotation", "Quotation", sales.create_quote(sales.QuoteIn(**d), ctx), at)


def written(ctx, kind, name, r, at):
    """Written without internet, so nobody has seen today's price, stock and credit yet. It stays a draft until its writer confirms it."""
    if at:
        notify(ctx, f"{name} {r['no']} was saved from your phone", "It is a draft. Check price, stock and credit, then confirm it." if kind == "order" else "It is a draft. Check the prices, then submit it.", f"/app/doc/{kind}/{r['id']}", users=[ctx.uid])
    return r


def typed(ctx, data):
    """What the person typed, in words, for work that could not be applied."""
    def name(M, id):
        x = ctx.db.get(M, id) if isinstance(id, int) else None
        return x.name if x and getattr(x, "company_id", ctx.cid) == ctx.cid else "Unknown"
    out = []
    for k, v in data.items():
        if v in (None, "", False) or k in ("force", "accuracy"):
            continue
        if k == "items" and isinstance(v, list):
            v = "".join(f"\n  {i.get('qty')} x {name(m.Product, i.get('product_id'))}" + (f" at {i['unit_price']}" if i.get("unit_price") is not None else "") for i in v if isinstance(i, dict))
        elif k in ("customer_id", "warehouse_id"):
            k, v = k[:-3], name(m.Customer if k == "customer_id" else m.Warehouse, v)
        out.append(f"{k.replace('_', ' ').capitalize()}: {v}")
    return "\n".join(out)


CAN = {"order": ("order.edit", do_order, "New order"), "quotation": ("quotation.edit", do_quotation, "New quotation"), "checkin": ("visit.edit", do_checkin, "Check in"), "checkout": ("visit.edit", do_checkout, "Check out"), "followup": ("activity.edit", do_followup, "Follow-up done"), "lead": ("lead.edit", do_lead, "New lead")}


@api.post("/sync")
def sync(key: str = Body(min_length=16, max_length=64, pattern=r"^[A-Za-z0-9-]+$"), what: Literal["checkin", "checkout", "followup", "lead", "order", "quotation"] = Body(), id: int | None = Body(None), data: dict = Body({}),
         at: datetime | None = Body(None), label: str = Body("", max_length=200), waited: bool = Body(False), ctx: Ctx = need()):
    """One piece of field work, done exactly once however often the phone sends it. Work that waited keeps the time it was done.
    If it can no longer be applied, what the person typed is kept under 'Offline changes to sort out'."""
    if ctx.supplier_id:
        fail("Not found", 404)
    perm, fn, name = CAN[what]
    ctx.require(perm)
    db, no = ctx.db, f"{ctx.uid}:{key}"
    if before := db.scalar(select(Once).where(R.company_id == ctx.cid, R.no == no)):
        return {**before.data["answer"], "again": True}
    seen = Once(company_id=ctx.cid, no=no, status="done", user_id=ctx.uid, data={"answer": {}})
    db.add(seen)
    db.flush()  # a second copy arriving at the same moment stops here
    t = now()
    when = min(at.astimezone(), t) if waited and at else None
    if not waited:
        try:
            out = fn(ctx, id, data, None)
        except ValidationError as e:
            raise RequestValidationError(e.errors())
    else:
        flows = list(db.info.get("flows", []))
        try:
            if not when:
                fail("The time is missing.")
            if when < t - timedelta(hours=KEEP_HOURS):
                fail(f"It was done more than {KEEP_HOURS} hours before it was sent.")
            with db.begin_nested():
                out = fn(ctx, id, data, when)
            make(ctx, "offline_work", title=f"{name}: {label}".strip(": ")[:300], user_id=ctx.uid, done_at=when, sent_at=t, minutes=round((t - when).total_seconds() / 60))
        except (HTTPException, ValidationError) as e:
            db.info["flows"] = flows
            why = e.detail.get("message") if isinstance(e, HTTPException) and isinstance(e.detail, dict) else "Something in it was not valid."
            said = typed(ctx, data)
            c = make(ctx, "conflict", title=f"{name}: {label}".strip(": ")[:300], user_id=ctx.uid, about=f"{why}\nDone at {when:%d %b %Y %H:%M}\n{said}"[:4000] if when else f"{why}\n{said}"[:4000])
            notify(ctx, f"Could not be sent: {c.title}", why, f"/app/doc/conflict/{c.id}", "bad", users=[ctx.uid])
            out = {"conflict": c.id, "message": why}
    seen.data = {"answer": jsonable_encoder(out)}
    return out
