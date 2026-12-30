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
from sqlalchemy.exc import IntegrityError

from . import mobile, models as m, sales_api as sales, shared
from .core import Ctx, digest, email, expect, fail, need, notify, now, set_status
from .db import SessionLocal, settings
from .engine import REG, R, make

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
    if settings.mail_ready and ctx.user.email.lower() not in shared.ADDRESSES:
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


def do_estimate(ctx, id, d, at):
    return written(ctx, "estimate", "Estimate", mobile.create_estimate(mobile.EstimateIn(**d), ctx), at)


def written(ctx, kind, name, r, at):
    """Written without internet, so nobody has seen today's price, stock and credit yet. It stays a draft until its writer confirms it."""
    if at:
        notify(ctx, f"{name} {r['no']} was saved from your phone", "It is a draft. Check price, stock and credit, then confirm it." if kind == "order" else "Check the prices before you send it."  if kind == "estimate" else "It is a draft. Check the prices, then submit it.", f"/app/doc/{kind}/{r['id']}", users=[ctx.uid])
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


CAN = {"order": ("order.edit", do_order, "New order"), "quotation": ("quotation.edit", do_quotation, "New quotation"), "estimate": ("quotation.edit", do_estimate, "New estimate"), "checkin": ("visit.edit", do_checkin, "Check in"), "checkout": ("visit.edit", do_checkout, "Check out"), "followup": ("activity.edit", do_followup, "Follow-up done"), "lead": ("lead.edit", do_lead, "New lead")}


What = Literal["checkin", "checkout", "followup", "lead", "order", "quotation", "estimate"]


class Draft(BaseModel):
    """One piece of work from a phone. The key is made on the phone and never changes, so it is done once."""
    key: str = Field(min_length=16, max_length=64, pattern=r"^[A-Za-z0-9-]+$")
    what: What
    id: int | None = None
    data: dict = {}
    at: datetime | None = None
    label: str = Field("", max_length=200)
    waited: bool = False


@api.post("/sync")
def sync(d: Draft, ctx: Ctx = need()):
    """One piece of field work, done exactly once however often the phone sends it. Work that waited keeps the time it was done.
    If it can no longer be applied, what the person typed is kept under 'Offline changes to sort out'."""
    return once(ctx, d)


@api.post("/sync/drafts")
def sync_drafts(drafts: list[Draft] = Body(embed=True, min_length=1, max_length=25), ctx: Ctx = need()):
    """Drafts that waited on a phone, oldest first. Each is answered on its own: sent, conflict, again (it was already here), busy (send it later) or refused."""
    out = []
    for d in drafts:
        d.waited = True
        try:
            with ctx.db.begin_nested():
                r = once(ctx, d)
            state = "conflict" if r.get("conflict") else "again" if r.get("again") else "sent"
            out.append({"key": d.key, "state": state, "answer": r})
        except IntegrityError:
            out.append({"key": d.key, "state": "busy"})
        except HTTPException as e:
            out.append({"key": d.key, "state": "refused", "message": e.detail.get("message") if isinstance(e.detail, dict) else str(e.detail)})
    return {"items": out}


@api.get("/sync/drafts")
def my_drafts(ctx: Ctx = need()):
    """M29: what arrived from this person's phone lately, and what became of it."""
    out = []
    for x in ctx.db.scalars(select(Once).where(R.company_id == ctx.cid, R.user_id == ctx.uid).order_by(R.id.desc()).limit(50)):
        a = x.data.get("answer") or {}
        out.append({"key": x.no.split(":", 1)[1], "what": x.data.get("what"), "at": x.created_at, "state": "conflict" if a.get("conflict") else "sent", "id": a.get("id"), "no": a.get("no"), "conflict": a.get("conflict")})
    return {"items": out}


def once(ctx, d):
    if ctx.supplier_id:
        fail("Not found", 404)
    key, what, id, data, at, label, waited = d.key, d.what, d.id, d.data, d.at, d.label, d.waited
    perm, fn, name = CAN[what]
    ctx.require(perm)
    mobile.this_phone(ctx)
    db, no = ctx.db, f"{ctx.uid}:{key}"
    if before := db.scalar(select(Once).where(R.company_id == ctx.cid, R.no == no)):
        return {**before.data["answer"], "again": True}
    seen = Once(company_id=ctx.cid, no=no, status="done", user_id=ctx.uid, data={"answer": {}, "what": what})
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
            c = make(ctx, "conflict", title=f"{name}: {label}".strip(": ")[:300], user_id=ctx.uid, about=f"{why}\nDone at {when:%d %b %Y %H:%M}\n{said}"[:4000] if when else f"{why}\n{said}"[:4000],
                     work={"what": what, "id": id, "data": data, "at": when.isoformat() if when else None})
            notify(ctx, f"Could not be sent: {c.title}", why, f"/app/doc/conflict/{c.id}", "bad", users=[ctx.uid])
            out = {"conflict": c.id, "message": why}
    seen.data = {"answer": jsonable_encoder(out)}
    return out


CHOICES = {"again": "Sent again as it was written", "today": "Sent again with today's approved prices", "drop": "Not needed any more"}
PRICED = ("order", "quotation", "estimate")


def choices(x):
    """What can be done about work that could not be applied."""
    what = (x.data.get("work") or {}).get("what")
    return [*(["again"] if what else []), *(["today"] if what in PRICED and any(i.get("unit_price") is not None for i in x.data["work"]["data"].get("items") or [] if isinstance(i, dict)) else []), "drop"]


@api.post("/sales/conflicts/{id}")
def settle(id: int, choice: Literal["again", "today", "drop"] = Body("drop"), note: str = Body("", max_length=2000), ctx: Ctx = need("order.edit", "visit.edit")):
    """M29: the person whose offline work clashed decides. The draft as it was typed stays on the record, whatever is chosen."""
    x = ctx.get(REG["conflict"].cls, id, lock=True)
    if x.user_id != ctx.uid:
        fail("Not found", 404)
    expect(x, "open")
    if choice not in choices(x):
        fail("That choice does not fit this work.")
    out = {}
    if choice == "drop":
        if len(note.strip()) < 2:
            fail("Say in a few words what was kept.", fields={"note": "This is needed."})
    else:
        w = x.data["work"]
        perm, fn, _ = CAN[w["what"]]
        ctx.require(perm)
        mobile.this_phone(ctx)
        when, data = datetime.fromisoformat(w["at"]) if w["at"] else None, dict(w["data"])
        if w["what"] in ("checkin", "checkout", "followup") and (not when or when < now() - timedelta(hours=KEEP_HOURS)):
            fail(f"It was done more than {KEEP_HOURS} hours before it was sent, so it cannot be entered any more.", 409)
        if choice == "today":
            data["items"] = [{k: v for k, v in i.items() if k != "unit_price"} for i in data["items"]]
        try:
            with ctx.db.begin_nested():
                out = fn(ctx, w["id"], data, when)
        except ValidationError:
            fail("Something in it is not valid. Enter the work again by hand.", 409)
        except HTTPException as e:
            fail(f"It still cannot be applied. {e.detail.get('message', '') if isinstance(e.detail, dict) else ''}".strip(), 409)
    said = note.strip() or CHOICES[choice]
    x.data = {**x.data, "note": said, "choice": CHOICES[choice], **({"became": out["no"]} if out.get("no") else {})}
    set_status(ctx, x, "resolved", said[:500])
    return {"message": "Sorted out." if choice == "drop" else "Applied.", **({"open": f"/app/doc/{w['what']}/{out['id']}"} if choice != "drop" and w["what"] in PRICED else {})}
