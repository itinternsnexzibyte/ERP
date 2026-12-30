"""Sign-in, users, roles, settings, shared lists, notifications, files, search and audit."""
import mimetypes
import re
import secrets
import time
from collections import defaultdict, deque
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

from argon2 import PasswordHasher
from argon2.exceptions import Argon2Error
from fastapi import APIRouter, HTTPException, Body, Cookie, Depends, File, Form, Request, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import String, and_, case, cast, func, or_, select, update
from sqlalchemy.orm import Session as Db, aliased

from . import models as m
from . import neon
from . import shared
from . import engine
from .access import DOORS, PERMISSIONS, SIGN_UP, opens
from .core import C, CHOICES, DOCS, J, SETTINGS, Ctx, ListQ, build_ctx, digest, email, emit, fail, get_db, listing, looks, may_decide, need, notify, now, session_of
from .db import settings
from .docs_api import BUILD, VIEW

LOCKED = ("owner", "admin", "supplier", "supplier_sales", "supplier_accounts", "dealer")  # roles whose rights are fixed
api = APIRouter()
ph = PasswordHasher()
DUMMY = ph.hash("not a real password")
tries: dict[str, deque] = defaultdict(deque)
U, E = m.User, m.EmployeeProfile


def limit(key, most, seconds):
    q, t = tries[key], time.monotonic()
    while q and q[0] < t - seconds:
        q.popleft()
    if len(q) >= most:
        fail("Too many attempts. Please wait a minute.", 429)
    q.append(t)
    if len(tries) > 20000:
        tries.clear()


def strong(pw):
    if len(pw) < 10 or not re.search(r"[A-Za-z]", pw) or not re.search(r"\d", pw):
        fail("Use at least 10 characters with letters and numbers.")
    return ph.hash(pw)


# ---------------------------------------------------------------- sign-in
def open_session(db, response, request, user, company_id, device=None):
    token = secrets.token_urlsafe(32)
    db.add(m.Session(device=device, token_hash=digest(token), user_id=user.id, company_id=company_id, expires_at=now() + timedelta(hours=settings.session_hours), ip=request.client.host if request.client else None, agent=(request.headers.get("user-agent") or "")[:300]))
    response.set_cookie("erp_session", token, httponly=True, samesite="lax", secure=settings.https, path="/", max_age=7 * 86400)


def name_of(address):
    """A first name to show until the administrator types the real one."""
    return re.sub(r"[^\w]+", " ", address.split("@")[0]).strip().title()[:120] or "New person"


def signed_up(db, address, door=None):
    """Someone nobody added: the account exists but opens nothing until the administrator gives it a role."""
    if door not in SIGN_UP:
        fail("This e-mail address has not been given access yet. Ask your administrator to add it, then sign in here.", 403)
    company = db.scalar(select(m.Company).where(m.Company.active).order_by(m.Company.id).limit(1)) or fail("The company has not been set up yet.", 403)
    user = U(email=address, name=name_of(address), password_hash=ph.hash(secrets.token_urlsafe(24)))
    db.add(user)
    db.flush()
    # The role is only a placeholder. An inactive profile grants nothing, and approving asks for the real role.
    db.add(E(company_id=company.id, user_id=user.id, role_id=db.scalar(select(m.Role.id).where(m.Role.key == "storekeeper")), warehouse_ids=[], active=False, wants=door))
    bosses = db.scalars(select(E.user_id).join(m.Role, m.Role.id == E.role_id).where(E.company_id == company.id, E.active, m.Role.key.in_(("owner", "admin")))).all()
    notify(db, "Someone signed up", f"{address} asks for {DOORS[door][0] if door else 'a role'}.", "/app/admin/users", users=bosses, company_id=company.id)
    return user


# Signed up, but never let in.
WAITING = and_(E.active.is_(False), U.neon_id.is_not(None), U.last_login_at.is_(None))


def first_time(db, address, password):
    """The administrator already added this address, but the person has never signed in. There is nothing to sign up for:
    the password they type becomes theirs once the code sent to that address proves it is them."""
    user = db.scalar(select(U).join(E, E.user_id == U.id).where(U.email == address, U.active, U.neon_id.is_(None), E.active).limit(1))
    if not user:
        return None
    if len(password) < 10 or not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        fail("This is your first sign-in, so choose your password now: at least 10 characters with letters and numbers.", 403, need="choose")
    return neon.join(address, password, user.name)


def neon_user(db, address, password, door=None):
    """Neon Auth checks the password; the token it signs names the person; the ERP decides who that is here."""
    limit(f"mail:{address}", 10, 300)
    try:
        got = neon.sign_in(address, password)
    except HTTPException as e:
        if e.status_code != 401:
            raise
        step = first_time(db, address, password)
        if step in ("confirm", "reset"):
            fail("Welcome. This is your first sign-in, so we sent a code to your e-mail address.", 403, need="code" if step == "confirm" else "reset")
        if step != "signin":
            raise
        got = neon.sign_in(address, password)
    if not got:
        neon.send_code(address)
        fail("Confirm your e-mail address first. We sent you a code.", 403, need="code")
    claims, jar = got
    neon.sign_out(jar)
    user = db.scalar(select(U).where(U.neon_id == claims["sub"]).with_for_update())
    if not user:  # first visit with this confirmed address
        mail = str(claims.get("email") or "").strip().lower()
        user = db.scalar(select(U).where(U.email == mail).with_for_update()) or signed_up(db, mail, door)
        if user.neon_id:
            fail("This e-mail address belongs to another login. Ask your administrator.", 403)
        user.neon_id, user.must_change_password = claims["sub"], False
        db.commit()
    if not user.active:
        fail("This login is switched off. Ask your administrator.", 403)
    return user


@api.get("/auth/config", tags=["Sign-in"])
def config():
    """Tells the sign-in page which way of signing in is used."""
    return {"neon": neon.on(), "logins": shared.for_pages()}


def neon_only():
    if not neon.on():
        fail("Not found", 404)


def not_shared(address):
    if shared.is_shared(address):
        fail("This is a shared login. Its password is on the sign-in page and cannot be changed here.")


@api.post("/auth/join", tags=["Sign-in"])
def join(request: Request, address: str = Body(alias="email"), password: str = Body(), door: str = Body(""), db: Db = Depends(get_db, scope="function")):
    """Sign up with Neon Auth: choose a password, then confirm the address with the e-mailed code."""
    neon_only()
    if door not in SIGN_UP:
        fail("Sign-up is only for the owner and the administrator. If your e-mail address was added, sign in directly.", 403)
    limit(f"join:{request.client.host if request.client else '?'}", 10, 300)
    address = address.strip().lower()
    not_shared(address)
    limit(f"mail:{address}", 10, 300)
    if len(address) > 160 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", address):
        fail("Enter a full e-mail address.")
    strong(password)
    name = db.scalar(select(U.name).where(U.email == address)) or name_of(address)
    return {"step": neon.join(address, password, name)}


@api.post("/auth/code", tags=["Sign-in"])
def new_code(request: Request, address: str = Body(embed=True, alias="email")):
    neon_only()
    limit(f"code:{request.client.host if request.client else '?'}", 5, 300)
    not_shared(address)
    neon.send_code(address.strip().lower())
    return {"message": "If that address has an account, a new code is on its way."}


@api.post("/auth/confirm", tags=["Sign-in"])
def confirm(request: Request, address: str = Body(alias="email"), code: str = Body()):
    neon_only()
    limit(f"confirm:{request.client.host if request.client else '?'}", 10, 300)
    neon.confirm(address.strip().lower(), code.strip())
    return {"message": "Your e-mail address is confirmed."}


@api.post("/auth/login", tags=["Sign-in"])
def login(request: Request, response: Response, email: str = Body(), password: str = Body(), portal: bool = Body(False), door: str | None = Body(None), db: Db = Depends(get_db, scope="function")):
    ip = request.client.host if request.client else "?"
    limit(f"ip:{ip}", 30, 60)
    door = door if door in DOORS else None
    kind = door if door in ("dealer", "supplier") else "supplier" if portal else "staff"
    if shared.is_shared(email):
        user = db.scalar(select(U).where(U.email == email.strip().lower(), U.active))
        if not user or not shared.fits(password):
            fail("The e-mail or password is not right.", 401)
        return enter(db, response, request, user, kind)
    if neon.on():
        return enter(db, response, request, neon_user(db, email.strip().lower(), password, door), kind)
    user = db.scalar(select(U).where(U.email == email.strip().lower()).with_for_update())
    wrong = "The e-mail or password is not right."
    if user and user.locked_until and user.locked_until > now():
        fail("This account is locked for a few minutes after too many wrong passwords.", 423)
    try:
        ph.verify(user.password_hash if user else DUMMY, password)
        ok = bool(user and user.active)
    except (Argon2Error, ValueError):
        ok = False
    if not ok:
        if user:
            user.failed_logins += 1
            if user.failed_logins >= 5:
                user.locked_until, user.failed_logins = now() + timedelta(minutes=15), 0
            db.commit()
        fail(wrong, 401)
    return enter(db, response, request, user, kind)


def enter(db, response, request, user, kind):
    places = db.execute(select(E.company_id, E.supplier_id, E.customer_id).join(m.Company, m.Company.id == E.company_id).where(E.user_id == user.id, E.active, m.Company.active).order_by(E.company_id)).all()
    if not places:
        if db.scalar(select(E.id).join(U, U.id == E.user_id).where(U.id == user.id, WAITING).limit(1)):
            fail("Your account is ready. The company's administrator now has to approve it. After that, just sign in.", 403, need="wait")
        fail("This login has no active company. Ask your administrator.", 403)
    is_ = "supplier" if places[0].supplier_id else "dealer" if places[0].customer_id else "staff"
    if is_ != kind:
        fail(f"This is {'an employee' if is_ == 'staff' else f'a {is_}'} login. Use the {'employee' if is_ == 'staff' else is_} sign-in page.", 403, other=True, kind=is_)
    from .mobile import sign_in_from
    ctx = build_ctx(db, user.id, places[0].company_id)
    device = sign_in_from(ctx, request)
    user.failed_logins, user.locked_until, user.last_login_at = 0, None, now()
    open_session(db, response, request, user, places[0].company_id, device)
    return who(ctx)


def who(ctx):
    P = m.EmployeeProfile
    places = ctx.db.execute(select(m.Company.id, m.Company.name, m.Company.is_demo, m.Role.name.label("role")).join(P, P.company_id == m.Company.id).join(m.Role, m.Role.id == P.role_id).where(P.user_id == ctx.uid, P.active, m.Company.active).order_by(m.Company.id)).all()
    N, A = m.Notification, m.ApprovalRequest
    return {"id": ctx.uid, "name": ctx.user.name, "email": ctx.user.email, "role": ctx.role.name, "role_key": ctx.role.key, "home": ctx.role.home, "scope": ctx.role.scope, "permissions": sorted(looks(ctx.perms) if ctx.role.key == "admin" else ctx.perms), "looking": ctx.role.key == "admin", "supplier_id": ctx.supplier_id, "customer_id": ctx.profile.customer_id, "must_change_password": ctx.user.must_change_password and not neon.on(), "consent": ctx.profile.location_consent_at is not None,
            "company": {"id": ctx.cid, "name": ctx.company.name, "demo": ctx.company.is_demo, "state_code": ctx.company.state_code}, "companies": [dict(p._mapping) for p in places],
            "unread": ctx.db.scalar(select(func.count()).select_from(N).where(N.user_id == ctx.uid, N.company_id == ctx.cid, N.read_at.is_(None))),
            "approvals": 0 if ctx.supplier_id or ctx.profile.customer_id else ctx.db.scalar(select(func.count()).select_from(A).where(may_decide(ctx), A.status == "pending"))}


@api.get("/auth/me", tags=["Sign-in"])
def me(ctx: Ctx = need()):
    return who(ctx)


@api.post("/auth/logout", tags=["Sign-in"])
def logout(response: Response, erp_session: str | None = Cookie(None), db: Db = Depends(get_db, scope="function")):
    if s := session_of(db, erp_session):
        s.revoked_at = now()
    response.delete_cookie("erp_session", path="/")
    return {"ok": True}


@api.post("/auth/company/{id}", tags=["Sign-in"])
def switch(id: int, ctx: Ctx = need()):
    new = build_ctx(ctx.db, ctx.uid, id, ctx.session)
    ctx.session.company_id = id
    return who(new)


@api.post("/auth/password", tags=["Sign-in"])
def change_password(current: str = Body(), new: str = Body(), ctx: Ctx = need()):
    limit(f"pw:{ctx.uid}", 10, 300)
    not_shared(ctx.user.email)
    if neon.on():
        strong(new)
        neon.change(ctx.user.email, current, new)
        ctx.db.execute(update(m.Session).where(m.Session.user_id == ctx.uid, m.Session.id != ctx.session.id, m.Session.revoked_at.is_(None)).values(revoked_at=now()))
        return {"message": "Password changed. Your other sessions were signed out."}
    try:
        ph.verify(ctx.user.password_hash, current)
    except Argon2Error:
        fail("Your current password is not right.")
    ctx.user.password_hash, ctx.user.must_change_password = strong(new), False
    ctx.db.execute(update(m.Session).where(m.Session.user_id == ctx.uid, m.Session.id != ctx.session.id, m.Session.revoked_at.is_(None)).values(revoked_at=now()))
    return {"message": "Password changed. Your other sessions were signed out."}


@api.post("/auth/forgot", tags=["Sign-in"])
def forgot(request: Request, address: str = Body(embed=True, alias="email"), db: Db = Depends(get_db, scope="function")):
    """The answer is the same whether or not the address exists."""
    limit(f"forgot:{request.client.host if request.client else '?'}", 5, 300)
    not_shared(address)
    user = db.scalar(select(U).where(U.email == address.strip().lower(), U.active))
    if neon.on():
        if user:
            neon.send_code(user.email, "forget-password")
        return {"message": "If that address has an account, a code is on its way.", "email_ready": True}
    if user:
        token = secrets.token_urlsafe(32)
        db.add(m.PasswordReset(token_hash=digest(token), user_id=user.id, expires_at=now() + timedelta(hours=1)))
        email(db, None, user.email, "Reset your Bhavya Sales Corporation password", f"Hello {user.name},\n\nOpen this link within one hour to choose a new password:\n{settings.public_url}/reset?token={token}\n\nIf you did not ask for this, ignore this message.")
    return {"message": "If that address has an account, a reset link is on its way.", "email_ready": bool(settings.mail_ready)}


@api.post("/auth/reset", tags=["Sign-in"])
def reset(request: Request, token: str = Body(), password: str = Body(), address: str = Body("", alias="email"), db: Db = Depends(get_db, scope="function")):
    """`token` comes from the e-mailed link, or is the e-mailed code when Neon Auth is used."""
    limit(f"reset:{request.client.host if request.client else '?'}", 10, 300)
    not_shared(address)
    if neon.on():
        strong(password)
        neon.reset(address.strip().lower(), token.strip(), password)
        db.execute(update(m.Session).where(m.Session.user_id.in_(select(U.id).where(U.email == address.strip().lower())), m.Session.revoked_at.is_(None)).values(revoked_at=now()))
        return {"message": "Password changed. You can sign in now."}
    R = m.PasswordReset
    r = db.scalar(select(R).where(R.token_hash == digest(token), R.used_at.is_(None), R.expires_at > now()).with_for_update())
    if not r:
        fail("This link has expired or was already used. Ask for a new one.")
    u = db.get(U, r.user_id)
    u.password_hash, u.must_change_password, u.failed_logins, u.locked_until, r.used_at = strong(password), False, 0, None, now()
    db.execute(update(m.Session).where(m.Session.user_id == u.id, m.Session.revoked_at.is_(None)).values(revoked_at=now()))
    return {"message": "Password changed. You can sign in now."}


@api.post("/me/location-consent", tags=["Sign-in"])
def consent(agree: bool = Body(embed=True), ctx: Ctx = need("visit.edit")):
    ctx.profile.location_consent_at = now() if agree else None
    return {"ok": True}


# ---------------------------------------------------------------- lists for forms
@api.get("/lookups", tags=["Lists"])
def lookups(ctx: Ctx = need()):
    db, c = ctx.db, ctx.cid
    if ctx.supplier_id:
        fail("Not found", 404)

    def opts(M, label="name", *where, **extra):
        return [dict(value=o.id, label=getattr(o, label), **{k: getattr(o, v) for k, v in extra.items()}) for o in db.scalars(select(M).where(*([M.company_id == c] if hasattr(M, "company_id") else []), *where).order_by(getattr(M, label)))]
    staff = db.execute(select(U.id, U.name, m.Role.name.label("role"), m.Role.key, E.team_id).join(E, E.user_id == U.id).join(m.Role, m.Role.id == E.role_id).where(E.company_id == c, E.active, U.active, E.supplier_id.is_(None), E.customer_id.is_(None)).order_by(U.name)).all()
    sells = {"sales_manager", "team_leader", "sales_executive", "field_executive", "inside_sales", "sales_admin"}
    buys = {"purchase_manager", "purchase_leader", "purchase_executive", "procurement_officer"}
    return {"warehouses": opts(m.Warehouse, "name", m.Warehouse.active, *ctx.in_wh(m.Warehouse.id)), "all_warehouses": opts(m.Warehouse, "name", m.Warehouse.active), "sources": opts(m.LeadSource, "name", m.LeadSource.active), "categories": opts(m.ProductCategory), "units": opts(m.ProductUnit, "code"), "bins": [dict(value=i, label=f"{n}, {c_}") for i, c_, n in db.execute(select(m.WarehouseLocation.id, m.WarehouseLocation.code, m.Warehouse.name).join(m.Warehouse, m.Warehouse.id == m.WarehouseLocation.warehouse_id).where(m.Warehouse.company_id == c, m.WarehouseLocation.active, m.WarehouseLocation.kind == "bin", *ctx.in_wh(m.Warehouse.id)).order_by(m.Warehouse.name, m.WarehouseLocation.code).limit(1000))],
            "brands": [dict(value=b, label=b) for b in sorted({*db.scalars(select(m.Product.brand).where(m.Product.brand.is_not(None), m.Product.brand != "").distinct().limit(300)), *db.scalars(select(m.Record.title).where(m.Record.company_id == c, m.Record.kind == "brand", m.Record.status == "active").limit(300))})], "departments": opts(m.Department), "teams": opts(m.Team, "name", m.Team.active), "branches": opts(m.Branch),
            "stages": [dict(value=s.id, label=s.name, kind=s.kind) for s in db.scalars(select(m.PipelineStage).where(m.PipelineStage.company_id == c).order_by(m.PipelineStage.position))], "roles": [r | {"opens": opens(r.pop("home"))} for r in opts(m.Role, home="home")],
            "territories": [dict(value=t, label=t) for t in ctx.db.scalars(select(m.Record.title).where(m.Record.company_id == ctx.cid, m.Record.kind == "territory", m.Record.status != "inactive").order_by(m.Record.title))],
            "campaigns": [dict(value=i, label=t) for i, t in ctx.db.execute(select(m.Record.id, m.Record.title).where(m.Record.company_id == ctx.cid, m.Record.kind == "campaign").order_by(m.Record.id.desc()).limit(200))] if ctx.can("lead.view") else [], "callers": [dict(value=s.id, label=s.name) for s in staff if s.key == "telecaller"], "staff": [dict(value=s.id, label=s.name, hint=s.role) for s in staff], "sellers": [dict(value=s.id, label=s.name, hint=s.role) for s in staff if s.key in sells], "buyers": [dict(value=s.id, label=s.name, hint=s.role) for s in staff if s.key in buys], "settings": {k: ctx.setting(k) for k in SETTINGS}}


@api.get("/pick/{kind}", tags=["Lists"])
def pick(kind: str, q: str = "", id: int | None = None, ctx: Ctx = need()):
    """Type-ahead for form fields."""
    if ctx.supplier_id:
        fail("Not found", 404)
    if kind.startswith("rec."):
        s, X = engine.reg(ctx, kind[4:]), m.Record
        st = select(X.id, func.coalesce(X.title, X.no), X.no).where(X.company_id == ctx.cid, X.kind == s.key, X.id == id if id else (X.status.not_in(("inactive", "cancelled", "rejected", "retired")) & or_(X.title.ilike(f"%{q.strip()}%"), X.no.ilike(f"%{q.strip()}%"))))
        return {"items": [dict(value=a, label=b, hint=c) for a, b, c in ctx.db.execute(st.order_by(X.id.desc()).limit(20))]}
    if kind not in ("product", "customer", "supplier", "lead", "opportunity", "invoice"):
        fail("Not found", 404)
    if kind == "invoice":
        ctx.require("order.view", "accounts.view", "invoice.post", "service.view", "target.manage")
        X = m.SalesInvoice
        st = select(X.id, X.no, m.Customer.name).join(m.Customer, m.Customer.id == X.customer_id).where(X.company_id == ctx.cid, *ctx.mine(X.owner_id), X.id == id if id else or_(X.no.ilike(f"%{q.strip()}%"), m.Customer.name.ilike(f"%{q.strip()}%")))
        return {"items": [dict(value=a, label=b, hint=c) for a, b, c in ctx.db.execute(st.order_by(X.id.desc()).limit(20))]}
    like, P, K, S, L, O = f"%{q.strip()}%", m.Product, m.Customer, m.Supplier, m.Lead, m.Opportunity
    if kind == "product":
        st = select(P.id, P.name, P.sku).where(P.id == id if id else (P.active & or_(P.name.ilike(like), P.sku.ilike(like), P.barcode == q)))
    elif kind == "customer":
        ctx.require("customer.view", "accounts.view", "service.view", "marketing.view")
        st = select(K.id, K.name, K.code).where(K.company_id == ctx.cid, *ctx.mine(K.owner_id, K.created_by), K.id == id if id else (K.active & or_(K.name.ilike(like), K.code.ilike(like), K.phone.ilike(like))))
    elif kind == "supplier":
        ctx.require("supplier.view", "rfq.view", "po.view", "accounts.view")
        st = select(S.id, S.name, S.code).where(S.company_id == ctx.cid, S.id == id if id else (S.active & S.approved & or_(S.name.ilike(like), S.code.ilike(like))))
    elif kind == "lead":
        ctx.require("lead.view")
        st = select(L.id, L.name, L.no).where(L.company_id == ctx.cid, *ctx.mine(L.owner_id, L.created_by), L.id == id if id else or_(L.name.ilike(like), L.company_name.ilike(like), L.no.ilike(like)))
    else:
        ctx.require("opportunity.view")
        st = select(O.id, O.title, O.no).where(O.company_id == ctx.cid, *ctx.mine(O.owner_id, O.created_by), O.id == id if id else (O.closed_at.is_(None) & or_(O.title.ilike(like), O.no.ilike(like))))
    return {"items": [dict(value=a, label=b, hint=c) for a, b, c in ctx.db.execute(st.order_by(st.selected_columns[1]).limit(20))]}


@api.get("/search", tags=["Lists"])
def search(q: str, ctx: Ctx = need()):
    """One search over everything this user may open."""
    q = q.strip()
    if len(q) < 2 or ctx.supplier_id:
        return {"items": []}
    like, out, db = f"%{q}%", [], ctx.db

    def add(kind, perms, M, cols, title, sub, link, *where):
        if ctx.can(*perms):
            for o in db.scalars(select(M).where(*([M.company_id == ctx.cid] if hasattr(M, "company_id") else []), or_(*[c.ilike(like) for c in cols]), *where).order_by(M.id.desc()).limit(5)):
                out.append(dict(kind=kind, title=getattr(o, title), sub=getattr(o, sub) if sub else None, link=link.format(id=o.id)))
    K, L, P, S = m.Customer, m.Lead, m.Product, m.Supplier
    add("Customer", ["customer.view"], K, [K.name, K.code, K.phone], "name", "code", "/app/sales/customers/{id}", *ctx.mine(K.owner_id, K.created_by))
    add("Lead", ["lead.view"], L, [L.name, L.no, L.company_name, L.phone], "name", "no", "/app/sales/leads/{id}", *ctx.mine(L.owner_id, L.created_by))
    add("Product", ["product.view"], P, [P.name, P.sku], "name", "sku", "/app/inventory/products/{id}")
    add("Supplier", ["supplier.view"], S, [S.name, S.code], "name", "code", "/app/purchase/suppliers/{id}")
    for kind in ("quotation", "order", "invoice", "requisition", "rfq", "po", "grn", "dispatch", "transfer", "supplier_invoice", "adjustment", "pick", "pack"):
        M = DOCS[kind]
        own = [] if ctx.role.scope == "all" else ctx.mine(*[getattr(M, c) for c in ("owner_id", "buyer_id") if hasattr(M, c)]) if any(hasattr(M, c) for c in ("owner_id", "buyer_id")) else []
        add(kind.replace("_", " ").capitalize() if kind not in ("po", "grn", "rfq") else {"po": "Purchase order", "grn": "Goods receipt", "rfq": "RFQ"}[kind], VIEW[kind], M, [M.no], "no", "status", f"/app/doc/{kind}/{{id}}", *own)
    X, may = m.Record, [k for k, s in engine.REG.items() if ctx.can(s.view, s.edit)]
    for o in db.scalars(select(X).where(X.company_id == ctx.cid, X.kind.in_(may), or_(X.no.ilike(like), X.title.ilike(like))).order_by(X.id.desc()).limit(8)):
        out.append(dict(kind=engine.REG[o.kind].one, title=o.title or o.no, sub=o.no, link=f"/app/doc/{o.kind}/{o.id}"))
    return {"items": out[:28]}


# ---------------------------------------------------------------- notifications
@api.get("/notifications", tags=["Notifications"])
def notifications(unread: bool = False, before: int | None = None, ctx: Ctx = need()):
    N = m.Notification
    st = select(N.id, N.title, N.body, N.tone, N.link, N.at, N.read_at).where(N.user_id == ctx.uid, N.company_id == ctx.cid).order_by(N.id.desc()).limit(40)
    if unread:
        st = st.where(N.read_at.is_(None))
    if before:
        st = st.where(N.id < before)
    return {"items": [dict(r._mapping) for r in ctx.db.execute(st)]}


@api.post("/notifications/read", tags=["Notifications"])
def read(ids: list[int] | None = Body(None, embed=True), ctx: Ctx = need()):
    N = m.Notification
    ctx.db.execute(update(N).where(N.user_id == ctx.uid, N.company_id == ctx.cid, N.read_at.is_(None), *([N.id.in_(ids)] if ids else [])).values(read_at=now()))
    emit(ctx.db, ctx.cid, "notification", user_id=ctx.uid)
    return {"ok": True}


# ---------------------------------------------------------------- files
SAFE = {".pdf", ".png", ".jpg", ".jpeg", ".webp", ".heic", ".doc", ".docx", ".xls", ".xlsx", ".csv", ".txt", ".zip"}


def file_access(ctx, entity, id, write=False):
    """Files follow the rules of the record they belong to."""
    if ctx.supplier_id:
        from .portal_api import my_po, my_rfq
        if entity == "supplier" and id == ctx.supplier_id:
            return
        if entity == "po":
            return my_po(ctx, id)
        if entity == "rfq":
            return my_rfq(ctx, id)
        if entity == "supplier_invoice" and ctx.can("portal.money") and ctx.get(m.SupplierInvoice, id).supplier_id == ctx.supplier_id:
            return
        fail("Not found", 404)
    if entity in engine.REG:
        return engine.detail(ctx, ctx.get(DOCS[entity], id))
    if entity not in VIEW:
        fail("Not found", 404)
    ctx.require(*VIEW[entity])
    if entity in BUILD:
        BUILD[entity](ctx, ctx.get(DOCS[entity], id))
    else:
        o = ctx.get({"supplier": m.Supplier, "customer": m.Customer, "lead": m.Lead, "product": m.Product}[entity], id)
        if entity in ("customer", "lead"):
            ctx.check_owner(o.owner_id, o.created_by)


@api.get("/files", tags=["Files"])
def files(entity: str, id: int, ctx: Ctx = need()):
    file_access(ctx, entity, id)
    A = m.Attachment
    return {"items": [dict(r._mapping) for r in ctx.db.execute(select(A.id, A.filename, A.size, A.kind, A.expires_on, A.created_at, U.name.label("by")).outerjoin(U, U.id == A.created_by).where(A.company_id == ctx.cid, A.entity == entity, A.entity_id == id, *([A.supplier_id == ctx.supplier_id] if ctx.supplier_id else [])).order_by(A.id.desc()))]}


@api.post("/files", tags=["Files"])
def upload(entity: str = Form(), id: int = Form(), kind: str | None = Form(None), expires_on: date | None = Form(None), file: UploadFile = File(), ctx: Ctx = need()):
    file_access(ctx, entity, id, True)
    return {"id": keep_file(ctx, entity, id, file, kind, expires_on)}


def keep_file(ctx, entity, id, file, kind=None, expires_on=None):
    name = re.sub(r"[^\w.\- ()]", "_", (file.filename or "file").replace("\\", "/").split("/")[-1])[-200:]
    ext = "." + name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext not in SAFE:
        fail("This file type is not accepted. Use PDF, images, Office files, CSV, text or ZIP.")
    data = file.file.read(settings.max_upload_mb * 1024 * 1024 + 1)
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        fail(f"The file is larger than {settings.max_upload_mb} MB.")
    if not data:
        fail("The file is empty.")
    rel = f"{ctx.cid}/{secrets.token_hex(16)}{ext}"
    path = settings.storage / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    a = m.Attachment(company_id=ctx.cid, entity=entity, entity_id=id, kind=kind, filename=name, path=rel, mime=mimetypes.guess_type(name)[0] or "application/octet-stream", size=len(data), supplier_id=ctx.supplier_id, expires_on=expires_on)
    ctx.db.add(a)
    ctx.db.flush()
    emit(ctx.db, ctx.cid, entity, id, supplier_id=ctx.supplier_id)
    return a.id


@api.get("/files/{id}", tags=["Files"])
def download(id: int, ctx: Ctx = need()):
    a = ctx.get(m.Attachment, id)
    if ctx.supplier_id and a.supplier_id != ctx.supplier_id:
        fail("Not found", 404)
    file_access(ctx, a.entity, a.entity_id)
    path = settings.storage / a.path
    if not path.is_file():
        fail("The file is missing from storage.", 404)
    return FileResponse(path, filename=a.filename, media_type="application/octet-stream")


@api.delete("/files/{id}", tags=["Files"])
def remove(id: int, ctx: Ctx = need()):
    a = ctx.get(m.Attachment, id)
    file_access(ctx, a.entity, a.entity_id, True)
    if a.created_by != ctx.uid and not ctx.boss:
        fail("Only the person who added this file can remove it.", 403)
    ctx.db.delete(a)
    emit(ctx.db, ctx.cid, a.entity, a.entity_id)
    return {"ok": True}


@api.get("/history/{entity}/{id}", tags=["Audit"])
def history(entity: str, id: int, ctx: Ctx = need("audit.view")):
    M = DOCS.get(entity) or {"supplier": m.Supplier, "customer": m.Customer, "product": m.Product}.get(entity) or fail("Not found", 404)
    ctx.get(M, id)
    A = m.AuditLog
    return {"items": [dict(r._mapping) for r in ctx.db.execute(select(A.at, A.action, A.changes, U.name.label("by")).outerjoin(U, U.id == A.user_id).where(A.entity == M.__tablename__, A.entity_id == id).order_by(A.id.desc()).limit(100))]}


# ---------------------------------------------------------------- administration
admin = APIRouter(prefix="/admin", tags=["Administration"])


@admin.get("/users")
def users(q: ListQ = Depends(), ctx: Ctx = need("user.manage")):
    T, S = m.Team, m.Supplier
    from sqlalchemy.orm import aliased
    M2 = aliased(m.User)
    return listing(ctx, q, "Users", [C("id", "", U.id, show=False), C("name", "Name", U.name, "person"), C("email", "E-mail", U.email), C("role", "Role", case((WAITING, None), else_=m.Role.name)), C("role_id", "", E.role_id, show=False), C("team", "Team", T.name), C("team_id", "", E.team_id, show=False), C("manager", "Reports to", M2.name), C("manager_id", "", E.manager_id, show=False), C("department_id", "", E.department_id, show=False), C("supplier", "Supplier", S.name),
                   C("supplier_id", "", E.supplier_id, show=False), C("customer_id", "", E.customer_id, show=False), C("wants", "Asked for", case((WAITING, E.wants), else_=None), "status"), C("warehouse_ids", "", E.warehouse_ids, show=False), C("title", "", E.title, show=False), C("phone", "", U.phone, show=False), C("last_login_at", "Last sign-in", U.last_login_at, "datetime"), C("active", "", E.active, show=False), C("access", "Access", case((WAITING, "waiting"), (E.active, "active"), else_="switched_off"), "status")],
                   J(E, (U, U.id == E.user_id), (m.Role, m.Role.id == E.role_id), (T, T.id == E.team_id), (S, S.id == E.supplier_id), (M2, M2.id == E.manager_id)), [E.company_id == ctx.cid], [U.name, U.email, m.Role.name], {"role_id": E.role_id, "active": E.active, "waiting": lambda v: WAITING, "portal": lambda v: E.supplier_id.is_not(None)}, sort="name")


class UserIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=160)
    phone: str | None = None
    title: str | None = None
    role_id: int
    team_id: int | None = None
    manager_id: int | None = None
    department_id: int | None = None
    supplier_id: int | None = None
    customer_id: int | None = None
    warehouse_ids: list[int] = []
    active: bool = True


def put_profile(ctx, user, d):
    role = ctx.db.get(m.Role, d.role_id) or fail("Choose a role.")
    if role.key in ("owner", "admin") and ctx.role.key != "owner" and not ctx.db.scalar(select(E.id).where(E.user_id == user.id, E.company_id == ctx.cid, E.role_id == role.id)):
        fail("Only the owner can give this role.", 403)
    if role.key.startswith("supplier") != bool(d.supplier_id):
        fail("A supplier login needs the Supplier role and a supplier, and nobody else may have one.")
    if (role.key == "dealer") != bool(d.customer_id):
        fail("A dealer login needs the Dealer role and a customer, and nobody else may have one.")
    if d.supplier_id:
        ctx.get(m.Supplier, d.supplier_id)
    if d.customer_id:
        ctx.get(m.Customer, d.customer_id)
    if d.team_id:
        ctx.get(m.Team, d.team_id)
    for w in d.warehouse_ids:
        ctx.get(m.Warehouse, w)
    p = ctx.db.scalar(select(E).where(E.user_id == user.id, E.company_id == ctx.cid)) or E(company_id=ctx.cid, user_id=user.id)
    if p.id and not d.active and user.id == ctx.uid:
        fail("You cannot switch off your own login.")
    if p.id and p.role_id != role.id and user.id == ctx.uid:
        fail("You cannot change your own role.")
    old = ctx.db.get(m.Role, p.role_id) if p.id else None
    if old and old.key == "owner" and ctx.role.key != "owner":
        fail("Only the owner can change an owner's login.", 403)
    p.role_id, p.team_id, p.manager_id, p.department_id, p.supplier_id, p.customer_id, p.warehouse_ids, p.title, p.active = d.role_id, d.team_id, d.manager_id, d.department_id, d.supplier_id, d.customer_id, d.warehouse_ids, d.title, d.active
    ctx.db.add(p)
    if not d.active:
        ctx.db.execute(update(m.Session).where(m.Session.user_id == user.id, m.Session.company_id == ctx.cid).values(revoked_at=now()))


@admin.post("/users")
def create_user(d: UserIn, ctx: Ctx = need("user.manage")):
    address = d.email.strip().lower()
    if ctx.db.scalar(select(U.id).where(U.email == address)):
        fail("This e-mail already has a login.", 409)
    temp = secrets.token_urlsafe(9) + "7a"
    u = U(email=address, name=d.name.strip(), phone=d.phone, password_hash=ph.hash(temp), must_change_password=True)
    ctx.db.add(u)
    ctx.db.flush()
    put_profile(ctx, u, d)
    if neon.on():  # sent only when the company has set up outgoing mail
        email(ctx.db, ctx.cid, address, f"You now have access to {ctx.company.name}", f"Hello {u.name},\n\nOpen {settings.public_url}/login and sign in with this e-mail address. Choose your password there; the first time, a code is sent to you to confirm it is you.")
    return {"id": u.id, "join": True} if neon.on() else {"id": u.id, "temporary_password": temp}


@admin.put("/users/{id}")
def edit_user(id: int, d: UserIn, ctx: Ctx = need("user.manage")):
    if not ctx.db.scalar(select(E.id).where(E.user_id == id, E.company_id == ctx.cid)):
        fail("Not found", 404)
    u = ctx.db.get(U, id)
    address = d.email.strip().lower()
    if ctx.db.scalar(select(U.id).where(U.email == address, U.id != id)):
        fail("This e-mail already has a login.", 409)
    put_profile(ctx, u, d)
    u.name, u.phone, u.email = d.name.strip(), d.phone, address
    return {"id": id}


@admin.post("/users/{id}/reset")
def reset_user(id: int, ctx: Ctx = need("user.manage")):
    p = ctx.db.scalar(select(E).where(E.user_id == id, E.company_id == ctx.cid)) or fail("Not found", 404)
    if ctx.db.get(m.Role, p.role_id).key == "owner" and ctx.role.key != "owner":
        fail("Only the owner can do this.", 403)
    u, temp = ctx.db.get(U, id), secrets.token_urlsafe(9) + "7a"
    u.password_hash, u.must_change_password, u.locked_until, u.failed_logins, u.neon_id = ph.hash(temp), True, None, 0, None
    ctx.db.execute(update(m.Session).where(m.Session.user_id == id, m.Session.revoked_at.is_(None)).values(revoked_at=now()))
    return {"join": True} if neon.on() else {"temporary_password": temp}


@admin.get("/roles")
def roles(ctx: Ctx = need("user.manage")):
    used = dict(ctx.db.execute(select(E.role_id, func.count()).where(E.company_id == ctx.cid, E.active).group_by(E.role_id)).all())
    return {"areas": [dict(key=a, items=[dict(key=k, label=v) for k, v in g.items()]) for a, g in PERMISSIONS.items() if a != "portal"],
            "roles": [dict(id=r.id, key=r.key, name=r.name, scope=r.scope, users=used.get(r.id, 0), permissions=sorted(looks({p.key for p in r.permissions})) if r.key == "admin" else [p.key for p in r.permissions], locked=r.key in LOCKED) for r in ctx.db.scalars(select(m.Role).order_by(m.Role.id))]}


@admin.put("/roles/{id}")
def edit_role(id: int, permissions: list[str] = Body(), scope: Literal["all", "team", "own"] = Body(), ctx: Ctx = need("user.manage")):
    if ctx.role.key not in ("owner", "admin"):
        fail("Only the owner or an administrator can change what a role may do.", 403)
    r = ctx.db.get(m.Role, id) or fail("Not found", 404)
    if r.key in LOCKED:
        fail("This role is fixed.")
    if ctx.role.key == "admin" and r.id == ctx.role.id:
        fail("You cannot change your own role.", 403)
    if ctx.role.key == "admin" and {"user.manage", "settings.manage"} & (set(permissions) - {p.key for p in r.permissions}):
        fail("Only the owner can let a role manage users or settings.", 403)
    r.permissions = list(ctx.db.scalars(select(m.Permission).where(m.Permission.key.in_(permissions), m.Permission.area != "portal")))
    r.scope = scope
    emit(ctx.db, ctx.cid, "role", id)
    return {"ok": True}


PRINTED = ("bank_details", "quotation_terms")  # free text for the quotation, kept with the company's settings


@admin.get("/settings")
def get_settings(ctx: Ctx = need("settings.manage")):
    c = ctx.company
    R, names = m.ApprovalRule, dict(ctx.db.execute(select(m.Role.id, m.Role.name)).all())
    return {"company": {k: getattr(c, k) for k in ("name", "gstin", "state_code", "address", "phone", "email")} | {k: c.settings.get(k) for k in PRINTED}, "settings": [dict(key=k, label=v[1], help=v[2], kind=v[3], value=ctx.setting(k), default=v[0], options=[dict(value=a, label=b) for a, b in CHOICES.get(k, {}).items()]) for k, v in SETTINGS.items()],
            "rules": [dict(id=r.id, doc_type=r.doc_type, level=r.level, min_value=r.min_value, role=names[r.role_id], role_id=r.role_id) for r in ctx.db.scalars(select(R).where(R.company_id == ctx.cid, R.active).order_by(R.doc_type, R.level))],
            "delegations": [dict(id=g.id, from_user=ctx.db.get(U, g.from_user_id).name, to_user=ctx.db.get(U, g.to_user_id).name, starts_on=g.starts_on, ends_on=g.ends_on, reason=g.reason) for g in ctx.db.scalars(select(m.ApprovalDelegation).where(m.ApprovalDelegation.company_id == ctx.cid, m.ApprovalDelegation.ends_on >= date.today()))], "email_ready": bool(settings.mail_ready)}


@admin.put("/settings")
def put_settings(values: dict = Body({}), company: dict = Body({}), ctx: Ctx = need("settings.manage")):
    new = dict(ctx.company.settings)
    for k, v in values.items():
        if k not in SETTINGS:
            fail("Unknown setting.")
        if SETTINGS[k][3] == "bool":
            new[k] = bool(v)
        elif k in CHOICES:
            if v not in CHOICES[k]:
                fail(f"{SETTINGS[k][1]}: choose one of the list.")
            new[k] = v
        else:
            try:
                new[k] = float(v)
            except (TypeError, ValueError):
                fail(f"{SETTINGS[k][1]}: enter a number.")
            if new[k] < 0:
                fail(f"{SETTINGS[k][1]}: cannot be negative.")
            if new[k] == int(new[k]):
                new[k] = int(new[k])
    for k in PRINTED:
        if k in company:
            new[k] = str(company[k] or "").strip()[:2000] or None
    ctx.company.settings = new
    for k in ("name", "gstin", "state_code", "address", "phone", "email"):
        if k in company:
            setattr(ctx.company, k, (company[k] or "").strip() or None)
    if not ctx.company.name or not re.fullmatch(r"\d{2}", ctx.company.state_code or ""):
        fail("Company name and a two-digit state code are needed.")
    return {"message": "Settings saved."}


@admin.post("/approval-rules")
def add_rule(doc_type: str = Body(), level: int = Body(1, ge=1, le=5), min_value: Decimal = Body(Decimal(0), ge=0), role_id: int = Body(), ctx: Ctx = need("settings.manage")):
    from .core import ON_DECISION
    R = m.ApprovalRule
    if doc_type not in ON_DECISION:
        fail("This kind of record is not approved.")
    if ctx.db.scalar(select(R.id).where(R.company_id == ctx.cid, R.doc_type == doc_type, R.level == level, R.active)):
        fail("This level already has a rule. Remove it first.", 409)
    ctx.db.add(R(company_id=ctx.cid, doc_type=doc_type, level=level, min_value=min_value, role_id=role_id))
    return {"ok": True}


@admin.delete("/approval-rules/{id}")
def drop_rule(id: int, ctx: Ctx = need("settings.manage")):
    ctx.get(m.ApprovalRule, id).active = False
    return {"ok": True}


@api.post("/delegations", tags=["Administration"])
def delegate(to_user_id: int = Body(), starts_on: date = Body(), ends_on: date = Body(), reason: str | None = Body(None), ctx: Ctx = need()):
    """Lend your approval authority to a colleague for a while."""
    if ctx.supplier_id:
        fail("Not found", 404)
    if to_user_id == ctx.uid or ends_on < max(starts_on, date.today()):
        fail("Choose a colleague and a period that has not ended.")
    if not ctx.db.scalar(select(E.id).where(E.company_id == ctx.cid, E.user_id == to_user_id, E.active, E.supplier_id.is_(None))):
        fail("Choose an active employee.")
    ctx.db.add(m.ApprovalDelegation(company_id=ctx.cid, from_user_id=ctx.uid, to_user_id=to_user_id, starts_on=starts_on, ends_on=ends_on, reason=reason))
    return {"message": "Your approvals can now also be decided by your colleague."}


@api.delete("/delegations/{id}", tags=["Administration"])
def undelegate(id: int, ctx: Ctx = need()):
    g = ctx.get(m.ApprovalDelegation, id)
    if g.from_user_id != ctx.uid and not ctx.can("settings.manage"):
        fail("Not found", 404)
    ctx.db.delete(g)
    return {"ok": True}


@admin.get("/audit")
def audit(q: ListQ = Depends(), ctx: Ctx = need("audit.view")):
    from .auditor import KIND, OF_RECORD, SOURCE
    if ctx.years is not None and "trail" not in ctx.parts:
        fail("Your access does not cover the audit trail.", 403)
    A, X = m.AuditLog, aliased(m.Record)
    tables = {t.name: t for t in m.Base.metadata.sorted_tables}
    no = case(*[(A.entity == t, select(tables[t].c.no).where(tables[t].c.id == A.entity_id).scalar_subquery()) for t in SOURCE], else_=X.no)
    link = case(*[(A.entity == t, "/app/doc/" + k + "/" + cast(A.entity_id, String)) for t, k in SOURCE.items()], (X.id.is_not(None), "/app/doc/" + X.kind + "/" + cast(X.id, String)), else_=None)

    def kind(v):
        v in {**KIND, **OF_RECORD} or fail("There is no such kind of change.")
        return or_(A.entity.in_(KIND.get(v, "").split()), X.kind.in_(OF_RECORD.get(v, "").split()))
    role = select(m.Role.name).join(E, E.role_id == m.Role.id).where(E.user_id == A.user_id, E.company_id == ctx.cid).limit(1).scalar_subquery()
    return listing(ctx, q, "Audit trail", [C("id", "Event", A.id), C("at", "Time", A.at, "datetime"), C("by", "User", U.name, "person"), C("role", "Role now", role), C("action", "Action", A.action, "status"), C("entity", "Record", func.coalesce(X.kind, A.entity), "status"), C("ref", "Reference", no), C("entity_id", "Row", A.entity_id, show=False), C("changes", "Old and new", A.changes, "changes"), C("ip", "Address", A.ip), C("link", "", link, show=False)],
                   J(A, (U, U.id == A.user_id), (X, and_(A.entity == "records", X.id == A.entity_id))), [A.company_id == ctx.cid], [A.entity, U.name, X.no, X.kind, no], {"action": A.action, "entity": A.entity, "user_id": A.user_id, "category": kind}, A.at)


@admin.get("/outbox")
def outbox(q: ListQ = Depends(), ctx: Ctx = need("settings.manage")):
    X = m.OutboxMessage
    return listing(ctx, q, "Outgoing e-mail", [C("id", "", X.id, show=False), C("at", "Time", X.at, "datetime"), C("to_address", "To", X.to_address), C("subject", "Subject", X.subject), C("attempts", "Tries", X.attempts, "qty"), C("error", "Problem", X.error), C("status", "Status", X.status, "status")], X, [X.company_id == ctx.cid], [X.to_address, X.subject], {"status": X.status}, X.at)


@admin.get("/teams")
def teams(ctx: Ctx = need("team.manage", "user.manage")):
    T = m.Team
    who_ = ctx.db.execute(select(E.team_id, U.id, U.name, m.Role.name.label("role")).join(U, U.id == E.user_id).join(m.Role, m.Role.id == E.role_id).where(E.company_id == ctx.cid, E.active, E.supplier_id.is_(None)).order_by(U.name)).all()
    return {"items": [dict(id=t.id, name=t.name, leader_id=t.leader_id, members=[dict(id=w.id, name=w.name, role=w.role) for w in who_ if w.team_id == t.id]) for t in ctx.db.scalars(select(T).where(T.company_id == ctx.cid, T.active).order_by(T.name))]}


@admin.post("/teams")
def save_team(name: str = Body(min_length=2), leader_id: int | None = Body(None), member_ids: list[int] = Body([]), id: int | None = Body(None), ctx: Ctx = need("team.manage", "user.manage")):
    t = ctx.get(m.Team, id, lock=True) if id else m.Team(company_id=ctx.cid)
    t.name, t.leader_id = name.strip(), leader_id
    ctx.db.add(t)
    ctx.db.flush()
    for p in ctx.db.scalars(select(E).where(E.company_id == ctx.cid, or_(E.team_id == t.id, E.user_id.in_(member_ids or [0])))):
        p.team_id = t.id if p.user_id in member_ids else None
        if p.team_id and leader_id and p.user_id != leader_id:
            p.manager_id = leader_id
    return {"id": t.id}


# small lists that managers maintain
SMALL = {"sources": (m.LeadSource, "sales.config"), "departments": (m.Department, "settings.manage"), "branches": (m.Branch, "settings.manage"), "categories": (m.ProductCategory, "product.edit"), "units": (m.ProductUnit, "product.edit")}


@admin.post("/lists/{kind}")
def add_small(kind: str, name: str = Body(min_length=1, max_length=80), code: str | None = Body(None), ctx: Ctx = need()):
    M, perm = SMALL.get(kind) or fail("Not found", 404)
    ctx.require(perm)
    fields = {"name": name.strip()}
    if hasattr(M, "code"):
        fields["code"] = (code or name).strip().upper()[:12]
    if hasattr(M, "company_id"):
        fields["company_id"] = ctx.cid
    x = M(**fields)
    ctx.db.add(x)
    ctx.db.flush()
    return {"id": x.id}


@admin.put("/stages")
def save_stages(stages: list[dict] = Body(embed=True), ctx: Ctx = need("sales.config")):
    T = m.PipelineStage
    have = {s.id: s for s in ctx.db.scalars(select(T).where(T.company_id == ctx.cid))}
    for n, s in enumerate(stages):
        row = have.get(s.get("id")) or T(company_id=ctx.cid, kind="open")
        row.name, row.probability = (str(s.get("name") or "").strip() or fail("Every stage needs a name."))[:60], max(0, min(100, int(s.get("probability") or 0)))
        row.position = n if row.kind == "open" else 90 + (row.kind == "lost")
        ctx.db.add(row)
    gone = set(have) - {s.get("id") for s in stages}
    for id in gone:
        if have[id].kind != "open" or ctx.db.scalar(select(m.Opportunity.id).where(m.Opportunity.stage_id == id).limit(1)):
            fail(f"'{have[id].name}' is in use and cannot be removed.", 409)
        ctx.db.delete(have[id])
    emit(ctx.db, ctx.cid, "opportunity")
    return {"ok": True}


@admin.get("/price-lists")
def price_lists(ctx: Ctx = need("sales.config")):
    L = m.PriceList
    names = dict(ctx.db.execute(select(m.Product.id, m.Product.name)).all())
    who = dict(ctx.db.execute(select(m.Customer.id, m.Customer.name).join(L, L.customer_id == m.Customer.id).where(L.company_id == ctx.cid)).all())
    return {"items": [dict(id=x.id, name=x.name, customer_category=x.customer_category, customer_id=x.customer_id, customer=who.get(x.customer_id), starts_on=x.starts_on, ends_on=x.ends_on, active=x.active, items=[dict(product_id=i.product_id, name=names[i.product_id], min_qty=i.min_qty, price=i.price) for i in x.items]) for x in ctx.db.scalars(select(L).where(L.company_id == ctx.cid).order_by(L.name))]}


class PriceIn(BaseModel):
    product_id: int
    min_qty: Decimal = Field(Decimal(1), gt=0)
    price: Decimal = Field(gt=0)


@admin.post("/price-lists")
def save_price_list(name: str = Body(min_length=2), customer_category: str | None = Body(None), customer_id: int | None = Body(None), starts_on: date | None = Body(None), ends_on: date | None = Body(None), active: bool = Body(True), items: list[PriceIn] = Body(min_length=1), id: int | None = Body(None), ctx: Ctx = need("sales.config")):
    x = ctx.get(m.PriceList, id, lock=True) if id else m.PriceList(company_id=ctx.cid)
    x.name, x.customer_category, x.starts_on, x.ends_on, x.active = name, customer_category or None, starts_on, ends_on, active
    x.customer_id = ctx.get(m.Customer, customer_id).id if customer_id else None
    if len({(i.product_id, i.min_qty) for i in items}) != len(items):
        fail("The same product and quantity appear twice.")
    x.items.clear()
    ctx.db.add(x)
    ctx.db.flush()
    x.items = [m.PriceListItem(**i.model_dump()) for i in items]
    return {"ok": True}


api.include_router(admin)
