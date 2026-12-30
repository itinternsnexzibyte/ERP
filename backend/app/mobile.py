"""M17: what a phone in the field adds to the sales records: estimates, what was shared, the phone itself, and one's own results."""
import re
from datetime import date, timedelta
from types import SimpleNamespace

from fastapi import APIRouter, Body, Depends, Header, Request
from pydantic import BaseModel
from sqlalchemy import func, select, update

from . import models as m, sales_api as sales
from .core import D, Ctx, digest, expect, fail, get_db, levels, need, notify, now, price_lines, r2
from .dash_api import span
from .engine import REG, R, find, make, may_open, plainer, put

api = APIRouter(tags=["Field work"])


# ---------------------------------------------------------------- M17, M04 estimates
class EstimateIn(BaseModel):
    customer_id: int
    valid_until: date | None = None
    payment_terms: str | None = None
    delivery_terms: str | None = None
    notes: str | None = None
    email: str | None = None
    items: list[sales.LineIn]


def worked_out(ctx, d):
    """Approved prices, discounts and GST exactly as a quotation has them, without being one."""
    k = ctx.get(m.Customer, d.customer_id)
    ctx.check_owner(k.owner_id, k.created_by)
    sales.need_mail(k, d.email)
    until = d.valid_until or date.today() + timedelta(days=15)
    if until < date.today():
        fail("The validity date is in the past.")
    items, top = sales.sale_items(ctx, m.QuotationItem, d.items, k)
    t = price_lines(items)
    lines = [dict(product_id=i.product_id, description=i.description, qty=i.qty, unit_price=i.unit_price, discount_pct=i.discount_pct, tax_rate=i.tax_rate, amount=i.amount) for i in items]
    return dict(customer_id=k.id, on_date=date.today(), due_on=until, payment_terms=d.payment_terms, delivery_terms=d.delivery_terms, notes=d.notes, amount=t["total"], lines=lines), \
        dict(title=f"Estimate for {k.name}"[:300], extra=dict(_goods=t["subtotal"], _tax=t["tax"], _top=min(r2(top), D(999)), _asked=[plainer(l.unit_price) for l in d.items]))


def keep(x, more):
    x.title, x.data = more["title"], {**x.data, **{k: plainer(v) for k, v in more["extra"].items()}}


@api.post("/estimates")
def create_estimate(d: EstimateIn, ctx: Ctx = need("quotation.edit")):
    """A first price for a customer. It reserves nothing, raises nothing, and becomes a quotation when the customer wants one."""
    values, more = worked_out(ctx, d)
    x = make(ctx, "estimate", user_id=ctx.uid, **values)
    keep(x, more)
    return {"id": x.id, "no": x.no}


def own_estimate(ctx, id, lock=False):
    x = ctx.get(REG["estimate"].cls, id, lock=lock)
    may_open(ctx, REG["estimate"], x)
    return x


@api.get("/estimates/{id}")
def estimate(id: int, ctx: Ctx = need("quotation.view")):
    """What the form needs to change an estimate."""
    x = own_estimate(ctx, id)
    names = dict(ctx.db.execute(select(m.Product.id, m.Product.name).where(m.Product.id.in_([int(i["product_id"]) for i in x.data["lines"]]))).all())
    return {"no": x.no, "status": x.status, "edit": dict(customer_id=x.customer_id, valid_until=x.due_on, notes=x.data.get("notes"), payment_terms=x.data.get("payment_terms"), delivery_terms=x.data.get("delivery_terms"),
                                                         items=[{**i, "product_id": int(i["product_id"]), "name": names.get(int(i["product_id"]))} for i in x.data["lines"]]) if x.status == "draft" else None}


@api.put("/estimates/{id}")
def change_estimate(id: int, d: EstimateIn, ctx: Ctx = need("quotation.edit")):
    x = own_estimate(ctx, id, lock=True)
    expect(x, "draft")
    values, more = worked_out(ctx, d)
    put(ctx, REG["estimate"], x, values, partial=True)
    keep(x, more)
    return {"id": id}


def to_quotation(ctx, x, given):
    """The normal quotation, through the normal rules. Lines without a price of their own take today's approved price."""
    ctx.require("quotation.edit")
    asked = x.data.get("_asked") or []
    items = [sales.LineIn(product_id=int(i["product_id"]), qty=D(str(i["qty"])), discount_pct=D(str(i.get("discount_pct") or 0)), description=i.get("description"), unit_price=asked[n] if n < len(asked) else i["unit_price"]) for n, i in enumerate(x.data["lines"])]
    r = sales.create_quote(sales.QuoteIn(customer_id=x.customer_id, valid_until=x.due_on if x.due_on and x.due_on >= date.today() else None, payment_terms=x.data.get("payment_terms"), delivery_terms=x.data.get("delivery_terms"), notes=x.data.get("notes"), items=items), ctx)
    x.data = {**x.data, "_quotation": r["id"]}
    return {"id": r["id"], "open": f"/app/doc/quotation/{r['id']}", "message": f"Quotation {r['no']} was made from {x.no}."}


def estimate_of(ctx, *quotations):
    return find(ctx, "estimate", R.data["_quotation"].astext.in_([str(q) for q in quotations]), limit=3)


def needs_approval(ctx, x):
    return bool(levels(ctx, "quotation", D(str(x.data.get("_top") or 0))))


def may_hand_out(ctx, x):
    """A discount that a quotation would need approval for does not leave the house as an estimate either."""
    if needs_approval(ctx, x):
        fail("The discount on this estimate needs approval. Make a quotation from it; once that is approved it can be sent.")


# ---------------------------------------------------------------- M17 what was shared
PAPERS = ("estimate", "quotation", "order", "invoice", "ledger")
HOW = {"whatsapp": "WhatsApp", "app": "Other app"}


def shared_paper(ctx, kind, id, title, customer_id, via=None):
    """Written by the server while it hands out the file, so nothing leaves without a line here."""
    if kind in PAPERS and not ctx.supplier_id and not ctx.profile.customer_id:
        make(ctx, "share_log", title=title[:300], customer_id=customer_id, user_id=ctx.uid, how=HOW.get(via, "Download"), at=now(), _doc=f"{kind}:{id}")


def last_shared(ctx, kind, ids):
    if not ids:
        return {}
    key = R.data["_doc"].astext
    return {int(k.split(":")[1]): at for k, at in ctx.db.execute(select(key, func.max(R.created_at)).where(R.company_id == ctx.cid, R.kind == "share_log", key.in_([f"{kind}:{i}" for i in ids])).group_by(key))}


@api.get("/sales/shared")
def shared(ctx: Ctx = need("order.view", "quotation.view")):
    """The papers this person downloaded or sent, newest first."""
    return {"items": [dict(id=x.id, title=x.title, how=x.data.get("how"), at=x.created_at) for x in find(ctx, "share_log", R.user_id == ctx.uid, limit=15)]}


# ---------------------------------------------------------------- M17 the phone: binding and remote wipe
def works_mobile(ctx):
    return ctx.role.home.startswith("/app/sales/me") or ctx.can("visit.edit")


def bound_here(ctx):
    return ctx.role.home.startswith("/app/sales/me") and bool(ctx.setting("device_binding"))


def model_of(agent):
    a = agent or ""
    what = next((n for k, n in (("iPhone", "iPhone"), ("iPad", "iPad"), ("Android", "Android phone"), ("Windows", "Windows computer"), ("Mac OS", "Mac"), ("Linux", "Linux computer")) if k in a), "Unknown device")
    if (found := re.search(r"Android [\d.]+; ([^;)]{2,40})", a)) and found[1].strip() != "K":
        what = found[1].strip()
    with_ = next((n for k, n in (("Edg", "Edge"), ("SamsungBrowser", "Samsung Internet"), ("Firefox", "Firefox"), ("Chrome", "Chrome"), ("Safari", "Safari")) if k in a), "")
    return f"{what}, {with_}" if with_ else what


def code_of(given):
    return digest(given) if given and re.fullmatch(r"[A-Za-z0-9-]{16,64}", given) else None


def wiped(db, device):
    return device and db.scalar(select(R.id).where(R.kind == "device", R.status == "wiped", R.data["_id"].astext == device).limit(1))


def sign_in_from(ctx, request: Request):
    """Called at sign-in. Notes the phone, refuses one that was wiped, and with binding on lets a person use one phone only."""
    device = code_of(request.headers.get("x-device"))
    if wiped(ctx.db, device):
        fail("This phone was blocked by your administrator.", 403, need="wiped")
    if not works_mobile(ctx):
        return device
    if not device:
        if bound_here(ctx):
            fail("This phone could not be recognised. Close the app, open it again and sign in.", 403)
        return None
    one = f"{ctx.uid}:{device}"
    x = next(iter(find(ctx, "device", R.dedupe == one, limit=1)), None)
    if bound_here(ctx) and (other := next(iter(find(ctx, "device", R.user_id == ctx.uid, R.status == "active", R.dedupe != one, limit=1)), None)):
        fail(f"Your login belongs to another phone ({other.title}). Ask your administrator to release it first.", 403, need="other_phone")
    if not x:
        x = make(ctx, "device", title=model_of(request.headers.get("user-agent")), user_id=ctx.uid, _id=device, dedupe_on=one)
    elif x.status != "active":
        from .core import set_status
        set_status(ctx, x, "active", "Signed in again")
    x.data = {**x.data, "last_at": now().isoformat()}
    return device


def this_phone(ctx):
    """The phone behind this session. With binding on, work needs one that belongs to the person."""
    x = next(iter(find(ctx, "device", R.dedupe == f"{ctx.uid}:{ctx.session.device}", limit=1)), None) if ctx.session and ctx.session.device else None
    if bound_here(ctx) and not (x and x.status == "active"):
        fail("Sign out and sign in again on your own phone first.", 403, need="other_phone")
    return x


def sign_out_phone(ctx, x, only=None):
    S = m.Session
    ctx.db.execute(update(S).where(S.device == x.data["_id"], S.revoked_at.is_(None), *([S.user_id == only] if only else [])).values(revoked_at=now()))


def wipe(ctx, x, given):
    if ctx.session and ctx.session.device == x.data["_id"]:
        fail("This is the device you are using now. Wiping it would lock you out. Do it from another one.", 409)
    sign_out_phone(ctx, x)
    x.data = {**x.data, "emptied_at": None}
    return {"message": "The phone is signed out. What the app keeps on it is deleted as soon as it is online."}


def release(ctx, x, given):
    sign_out_phone(ctx, x, only=x.user_id)
    return {"message": "Released. The next phone this person signs in with becomes theirs."}


@api.post("/auth/device")
def ask_device(request: Request, done: bool = Body(False, embed=True), x_device: str | None = Header(None), db=Depends(get_db, scope="function")):
    """A phone that was signed out asks whether it must also delete what it keeps, and reports back when it has. Needs no sign-in and says nothing else."""
    from .admin_api import limit
    limit(f"device:{request.client.host if request.client else '?'}", 60, 60)
    device = code_of(x_device)
    yes = bool(wiped(db, device))
    if yes and done:
        for x in db.scalars(select(R).where(R.kind == "device", R.status == "wiped", R.data["_id"].astext == device)):
            if not x.data.get("emptied_at"):
                x.data = {**x.data, "emptied_at": now().isoformat()}
    return {"wipe": yes}


# ---------------------------------------------------------------- M15 a correction is asked for, never typed over
def ask_correction(ctx, x, given):
    if x.user_id != ctx.uid:
        fail("Only the person whose day it is can ask.", 403)
    for k in ("fix_in", "fix_out"):
        if given.get(k) and not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", given[k]):
            fail("Write the time like 09:30.", fields={k: "Write it like 09:30."})
    if not (given.get("fix_in") or given.get("fix_out")):
        fail("Enter the time that should stand there.")
    x.data = {**x.data, **{k: given[k] for k in ("fix_in", "fix_out", "fix_why") if given.get(k)}}
    notify(ctx, f"{ctx.user.name} asks to correct attendance of {x.on_date:%d %b}", given["fix_why"][:300], f"/app/doc/attendance/{x.id}", "warn", perm="hr.approve", dedupe=f"fix:{x.id}:{now():%Y%m%d%H%M}")
    return {"message": "Sent. The marked time stays until it is decided."}


# ---------------------------------------------------------------- M16 one's own results
def length(t):
    days = (t.ends_on - t.starts_on).days + 1
    return "day" if days == 1 else "month" if 28 <= days <= 31 else "year" if days in (365, 366) else None


@api.get("/sales/me/performance")
def performance(ctx: Ctx = need("target.view")):
    """Today, this month and this financial year: what this person did, and the targets set for exactly such a period."""
    T, t, out = m.SalesTarget, date.today(), []
    goals = ctx.db.scalars(select(T).where(T.company_id == ctx.cid, T.user_id == ctx.uid, T.starts_on <= t, T.ends_on >= t).order_by(T.id)).all()
    for key, name in (("day", "today"), ("month", "month"), ("year", "year")):
        a = span(name)[0]
        did = {k: sales.achieved(ctx, SimpleNamespace(user_id=ctx.uid, team_id=None, product_id=None, category_id=None, brand=None, customer_id=None, metric=k, starts_on=a, ends_on=t)) for k in ("revenue", "orders", "conversions", "collection", "visits")}
        mine = [dict(id=g.id, metric=g.metric, target=g.target, achieved=(v := sales.achieved(ctx, g)), pct=r2(v / g.target * 100) if g.target else 0, pace=r2(D((t - g.starts_on).days + 1) / ((g.ends_on - g.starts_on).days + 1) * 100)) for g in goals if length(g) == key]
        out.append(dict(key=key, **{"from": a}, to=t, did=did, targets=mine))
    return {"items": out}
