"""Everyday endpoints that are more than a form: imports, attendance marking, the daily report, website leads, system health and exports."""
import csv
import io
import math
import os
import re

import time
import zipfile
from datetime import date, datetime
from types import SimpleNamespace

from fastapi import APIRouter, Body, File, Form, Request, UploadFile
from sqlalchemy import func, select, text

from . import books, engine, mis, models as m
from .core import Ctx, digest, emit, fail, need, now
from .db import Base, SessionLocal, settings
from .engine import LINKS, R, REG, find, make
from .export import attach, table_file
from .mobile import this_phone

api = APIRouter()
STARTED = time.time()


# ---------------------------------------------------------------- loading a register from Excel or CSV
def plain_key(s):
    return re.sub(r"[^a-z0-9]", "", str(s or "").lower())


def sheet(file: UploadFile):
    data = file.file.read(settings.max_upload_mb * 1024 * 1024 + 1)
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        fail(f"The file is larger than {settings.max_upload_mb} MB.")
    name = (file.filename or "").lower()
    if name.endswith(".csv"):
        rows = list(csv.reader(io.StringIO(data.decode("utf-8-sig", "replace"))))
    elif name.endswith(".xlsx"):
        from openpyxl import load_workbook
        try:
            rows = [list(r) for r in load_workbook(io.BytesIO(data), read_only=True, data_only=True).active.iter_rows(values_only=True)]
        except Exception:
            fail("This Excel file cannot be read.")
    else:
        fail("Use an Excel (.xlsx) or CSV file.")
    rows = [r for r in rows if any(c not in (None, "") for c in r)]
    return rows[:20001]


def day_of(v):
    if isinstance(v, datetime):
        return v.date().isoformat()
    if isinstance(v, date):
        return v.isoformat()
    s = str(v).strip()
    for f in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%d-%b-%Y", "%d/%m/%y", "%d-%m-%y", "%d %b %Y", "%d-%b-%y"):
        try:
            return datetime.strptime(s[:11].strip(), f).date().isoformat()
        except ValueError:
            pass
    fail(f"'{s}' is not a date. Write it like 30-04-2026.")


def look(ctx, f, v):
    """Turn a name, code or number typed in a sheet into the record it means."""
    s = str(v).strip()
    if f.kind == "record":
        q = select(R.id).where(R.company_id == ctx.cid, R.kind == f.of, (func.lower(R.title) == s.lower()) | (R.no == s))
    elif f.kind == "staff":
        q = select(m.User.id).join(m.EmployeeProfile, m.EmployeeProfile.user_id == m.User.id).where(m.EmployeeProfile.company_id == ctx.cid, (func.lower(m.User.name) == s.lower()) | (m.User.email == s.lower()))
    else:
        M = LINKS[f.kind][0]
        keys = [getattr(M, k) for k in ("sku", "code", "no", "name") if hasattr(M, k)]
        q = select(M.id).where(*([M.company_id == ctx.cid] if hasattr(M, "company_id") else []), func.lower(keys[0]) == s.lower() if len(keys) == 1 else (func.lower(keys[0]) == s.lower()) | (func.lower(keys[1]) == s.lower()))
    ids = ctx.db.scalars(q.limit(2)).all()
    return ids[0] if len(ids) == 1 else fail(f"{f.label}: '{s}' was not found." if not ids else f"{f.label}: more than one is called '{s}'.")


def read(ctx, f, v):
    if v in (None, ""):
        return None
    if f.kind == "date":
        return day_of(v)
    if f.kind in LINKS or f.kind == "record":
        return look(ctx, f, v)
    if f.kind in ("number", "money", "percent"):
        return re.sub(r"[,₹\s]", "", str(v)) or None
    if f.kind == "bool":
        return str(v).strip().lower() in ("1", "yes", "y", "true")
    if f.kind == "select":
        return next((o for o in f.options if o.lower().replace("_", " ") == str(v).strip().lower().replace("_", " ")), str(v).strip())
    return str(int(v)) if isinstance(v, float) and v == int(v) else str(v)


def target(s):
    """Fields of the form itself, or of its lines when a register is one table such as a price list."""
    rows = next((f for f in s.fields if f.kind == "rows"), None)
    return (rows, [engine.Fd(c) for c in engine.ROWS[rows.of]]) if s.key in ("price_change",) else (None, [f for f in s.fields if f.kind not in ("rows", "multi")])


@api.get("/m/{kind}/template", tags=["Registers"])
def template(kind: str, ctx: Ctx = need()):
    s = engine.reg(ctx, kind, edit=True)
    return table_file(f"{s.many} form", [SimpleNamespace(key=f.name, label=f.label, kind="text") for f in target(s)[1]], [], "xlsx", ctx.company.name)


@api.post("/m/{kind}/import", tags=["Registers"])
def load(kind: str, file: UploadFile = File(), save: bool = Form(False), title: str = Form(""), bank: int | None = Form(None), ctx: Ctx = need()):
    """First answers with what would happen to each row. Saving needs a second call."""
    s = engine.reg(ctx, kind, edit=True)
    if not s.make:
        fail("The system creates these itself.")
    rows = sheet(file)
    lines, fields = target(s)
    known = {}
    for f in fields:
        known[plain_key(f.label)] = known[plain_key(f.name)] = f
    more = {"withdrawal": "money_out", "withdrawalamt": "money_out", "debit": "money_out", "deposit": "money_in", "depositamt": "money_in", "credit": "money_in", "narration": "title", "description": "title", "particulars": "title", "refno": "reference", "chqrefno": "reference", "utr": "reference", "txndate": "on_date", "transactiondate": "on_date", "valuedate": "on_date",
            "closingbalance": "balance", "orderid": "order_id", "sku": "sku" if lines else "listing", "asin": "listing", "fsn": "listing", "quantity": "qty", "newrate": "rate", "rate": "rate", "price": "rate" if lines else "price", "orderdate": "on_date", "gstrate": "tax_rate", "employeename": "title"}
    by = {f.name: f for f in fields}
    head, start = {}, None
    for n, r in enumerate(rows[:25]):  # bank files start with a few lines of address
        found = {}
        for i, c in enumerate(r):
            k = plain_key(c)
            f = known.get(k) or by.get(more.get(k, ""))
            if f and f.name not in [x.name for x in found.values()]:
                found[i] = f
        if len(found) > len(head):
            head, start = found, n + 1
    if len(head) < (2 if len(fields) > 1 else 1):
        fail("No row with the column names was found. Download the empty form to see them.")
    out, new, good = [], 0, []
    for n, r in enumerate(rows[start:], start + 1):
        try:
            v = {f.name: read(ctx, f, r[i] if i < len(r) else None) for i, f in head.items()}
            if bank:
                v["bank"] = bank
            if kind == "bank_txn":
                v = {k: (None if k in ("money_in", "money_out") and float(x or 0) == 0 else x) for k, x in v.items()}
                if not v.get("money_in") and not v.get("money_out"):
                    continue
            if lines:
                good.append({k: engine.plainer(by[k].clean(ctx, x)) for k, x in v.items()})
                state, why = "new", ""
            else:
                with ctx.db.begin_nested():
                    x = make(ctx, kind, **v)
                new, state, why = new + 1, "new", x.no if save else ""
        except Exception as e:
            d = getattr(e, "detail", None)
            if d is None:
                import logging
                logging.getLogger("erp").warning("Import row failed: %s", type(e).__name__)
            why = d["message"] if isinstance(d, dict) else "This row does not fit."
            state = "already here" if getattr(e, "status_code", 0) == 409 or "unique" in str(e).lower() else "problem"
        out.append(dict(id=n, row=n, state=state, note=why, about=" | ".join(str(c) for c in r if c not in (None, ""))[:160]))
    open_ = None
    if lines and good:
        x = make(ctx, kind, title=title or (file.filename or "Price list").rsplit(".", 1)[0], on_date=date.today(), price="purchase" if "purchase" in title.lower() else "sales", **{lines.name: good})
        new, open_ = 1, f"/app/doc/{kind}/{x.id}" if save else None
        out = [dict(id=i, row=i + 1, state=l["result"], note=l["problem"], about=f"{l['sku']}  {l.get('old_rate') or '-'} to {l['rate']}") for i, l in enumerate(x.data["lines"])]
    if save and kind == "bank_txn":
        from .treasury import imported
        imported(ctx, bank, file.filename, out)
    if not save:
        ctx.db.rollback()
    return dict(saved=save, new=new, open=open_, already=sum(o["state"] == "already here" for o in out), problems=sum(o["state"] in ("problem", "invalid") for o in out), columns=[f.label for f in head.values()], rows=sorted(out, key=lambda o: o["state"] == "new")[:500], message=f"{new} record(s) saved." if save else None)


# ---------------------------------------------------------------- attendance
def metres(a, b, c, d):
    p = math.pi / 180
    h = math.sin((c - a) * p / 2) ** 2 + math.cos(a * p) * math.cos(c * p) * math.sin((d - b) * p / 2) ** 2
    return 12742000 * math.asin(math.sqrt(h))


def proof(ctx):
    """People who work from the mobile dashboard prove every mark with a photo, a location and a code, wherever they say they are."""
    return ctx.role.home.startswith("/app/sales/me")


@api.get("/hr/today", tags=["People"])
def punch_state(ctx: Ctx = need()):
    if ctx.supplier_id:
        fail("Not found", 404)
    x = next(iter(find(ctx, "attendance", R.user_id == ctx.uid, R.on_date == datetime.now(mis.IST).date(), limit=1)), None)
    return dict(record=dict(id=x.id, place=x.data.get("place"), in_at=x.data.get("in_at"), out_at=x.data.get("out_at"), status=x.status) if x else None, day=datetime.now(mis.IST).date(), code=bool(ctx.setting("field_code")), proof=proof(ctx))


@api.post("/hr/punch", tags=["People"])
def punch(place: str = Form(), lat: float | None = Form(None), lng: float | None = Form(None), accuracy: float | None = Form(None), note: str = Form(""), code: str = Form("", max_length=12), photo: UploadFile | None = File(None), ctx: Ctx = need()):
    """In the first time, out the second. In the field, and for field and office sales staff everywhere, a photo, a location and a one-time code are needed; at the office the distance is checked."""
    if ctx.supplier_id:
        fail("Not found", 404)
    if place not in ("office", "field", "home"):
        fail("Choose where you are.")
    t, flag = datetime.now(mis.IST), ""
    x = next(iter(find(ctx, "attendance", R.user_id == ctx.uid, R.on_date == t.date(), limit=1)), None)
    if x and x.data.get("out_at"):
        fail("You have already marked in and out today.", 409)
    prove, phone = place == "field" or proof(ctx), this_phone(ctx)
    if prove and (lat is None or not photo):
        fail("A photo and your location are needed.")
    if prove and ctx.setting("field_code"):
        from .field_api import use_code
        use_code(ctx, code)
    olat, olng = float(ctx.setting("office_lat")), float(ctx.setting("office_lng"))
    if place == "office" and olat and olng:
        if lat is None:
            fail("Allow the location so the office distance can be checked.")
        far = metres(lat, lng, olat, olng)
        if far > float(ctx.setting("office_radius_m")) + min(accuracy or 0, 100):
            fail(f"You are {far:,.0f} metres from the office. Choose 'field' if you are at work somewhere else.")
    if accuracy and accuracy > 200:
        flag = "Weak location"
    from .people import marks
    clock = t.strftime("%H:%M")
    if not x:
        flag = ", ".join(marks(ctx, ctx.uid, t.date(), came=clock)) or flag
        x = make(ctx, "attendance", user_id=ctx.uid, on_date=t.date(), place=place, in_at=clock, note=note or None, flag=flag or None, lat=lat, lng=lng, accuracy=accuracy, device=phone.no if phone else None)
        done = "in"
    else:
        h, mi = map(int, x.data["in_at"].split(":"))
        x.data = {**x.data, "out_at": clock, "hours": round((t.hour * 60 + t.minute - h * 60 - mi) / 60, 2), "out_lat": lat, "out_lng": lng, "out_device": phone.no if phone else None, "flag": ", ".join(f for f in (x.data.get("flag"), *marks(ctx, ctx.uid, t.date(), went=clock)) if f) or None}
        done = "out"
        emit(ctx.db, ctx.cid, "attendance", x.id)
    if photo and photo.filename:
        from .admin_api import keep_file
        if not (photo.content_type or "").startswith("image/"):
            fail("The photo must be a picture.")
        keep_file(ctx, "attendance", x.id, photo, f"Photo {done}")
    return {"message": f"Marked {done} at {clock}.", "id": x.id}


# ---------------------------------------------------------------- books: extra buttons
@api.post("/books/interest", tags=["Accounts"])
def interest(ctx: Ctx = need("accounts.edit")):
    n = books.interest_run(ctx)
    return {"message": f"Interest was worked out on {n} invoice(s)." if n else "No invoice earns interest today."}


@api.get("/books/accounts", tags=["Accounts"])
def chart(ctx: Ctx = need("accounts.view", "accounts.edit", "receipt.post", "payment.post")):
    return {"items": [dict(value=a["name"], label=a["name"], group=a["group"]) for a in books.accounts(ctx)]}


@api.post("/messages/statements", tags=["Marketing"])
def statements(template: int = Body(embed=True), ctx: Ctx = need("marketing.edit")):
    """One statement message for every customer who owes money and has agreed to messages."""
    from .ledger import OWED
    I, n, left = m.SalesInvoice, 0, 0
    for k in ctx.db.scalars(select(m.Customer).where(m.Customer.company_id == ctx.cid, m.Customer.active, m.Customer.phone.is_not(None), m.Customer.id.in_(select(I.customer_id).where(I.company_id == ctx.cid, OWED > 0)))):
        x = make(ctx, "message", customer_id=k.id, template=template)
        n, left = n + (x.status == "queued"), left + (x.status == "blocked")
    return {"message": f"{n} message(s) are ready to send." + (f" {left} were held because there is no consent." if left else "")}


# ---------------------------------------------------------------- owner
@api.get("/owner/day", tags=["Owner"])
def owner_day(day: date | None = None, companies: str = "", export: str = "", ctx: Ctx = need("owner.dashboard")):
    day = day or datetime.now(mis.IST).date()
    if companies == "all":
        return mis.all_companies(ctx, day)
    d = mis.for_day(ctx, day)
    if export:
        cols = [SimpleNamespace(key=k, label=l, kind=t) for k, l, t in (("no", "No.", "text"), ("label", "Indicator", "text"), ("detail", "Detail", "text"), ("metres", "Metres", "qty"), ("numbers", "Numbers", "qty"), ("value", "Value", "money"), ("note", "Note", "text"))]
        rows = []
        for i in d["items"]:
            rows.append(dict(no=i["no"], label=i["label"], detail=None, metres=None, numbers=None, value=i["value"], note=i["pending"] or i.get("note")))
            for r in i["rows"]:
                rows.append(dict(no=None, label=None, detail=r.get("segment") or r.get("name"), metres=r.get("metres"), numbers=r.get("numbers"), value=r.get("value"), note=r.get("due") or r.get("share") or r.get("status")))
        return table_file(f"Daily report {day}", cols, rows, export if export in ("csv", "xlsx", "pdf") else fail("Choose csv, xlsx or pdf."), ctx.company.name)
    return {**d, "several": len(mis.my_companies(ctx)) > 1}


@api.get("/owner/days", tags=["Owner"])
def owner_days(ctx: Ctx = need("owner.dashboard")):
    X = m.DayReport
    return {"items": [dict(day=a, made_at=b) for a, b in ctx.db.execute(select(X.on_day, X.made_at).where(X.company_id == ctx.cid).order_by(X.on_day.desc()).limit(400))]}


# ---------------------------------------------------------------- website leads, with an access key
@api.post("/hooks/lead", tags=["Website"])
def web_lead(request: Request, body: dict = Body()):
    """A website form posts here with 'Authorization: Bearer <key>'. Each enquiry becomes exactly one lead."""
    from .admin_api import limit
    from .flows import capture_lead
    from .jobs import system_ctx
    limit(f"hook:{request.client.host if request.client else '?'}", 60, 60)
    token = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
    with SessionLocal() as db:
        k = db.scalar(select(R).where(R.kind == "api_key", R.status == "active", R.dedupe == digest(token))) if token else None
        if not k:
            fail("This key is not valid.", 401)
        ctx = system_ctx(db, db.get(m.Company, k.company_id)) or fail("The company has no owner yet.", 409)
        t = lambda key, n: re.sub(r"[\x00-\x1f]", " ", str(body.get(key) or "")).strip()[:n] or None
        ext = t("id", 100)
        if ext and (old := db.scalar(select(R).where(R.company_id == ctx.cid, R.kind == "event", R.dedupe == f"Website:{ext}"))):
            return {"lead": old.data.get("lead"), "new": False}  # the form sent it twice
        lead, new = capture_lead(ctx, t("name", 200) or "Website enquiry", t("phone", 30), (t("email", 160) or "").lower() or None, t("city", 80), t("interest", 300), k.data.get("source") or "Website", t("campaign", 100), t("message", 2000), external_id=ext, urgency=t("urgency", 20))
        from . import crm
        c = next(iter(crm.find(ctx, "connector", R.data["platform"].astext == "Website", limit=1)), None)
        import uuid
        ev = crm.event(ctx, "Website", ext or uuid.uuid4().hex, "Website form", {k: str(v)[:500] for k, v in list(body.items())[:30]}, c, lead.no, "done")
        crm.works(ctx, c, ev)
        db.commit()
        return {"lead": lead.no, "new": new}


@api.post("/marketing/leads/import", tags=["Marketing"])
def import_leads(file: UploadFile = File(), source: str = Form("Facebook"), campaign: str = Form(""), save: bool = Form(False), ctx: Ctx = need("marketing.edit", "lead.edit")):
    """Lead files downloaded from Facebook, Instagram, IndiaMART and others."""
    from .flows import capture_lead
    rows, out, new = sheet(file), [], 0
    if len(rows) < 2:
        fail("The file has no rows.")
    names = {"name": "name", "fullname": "name", "sendername": "name", "customername": "name", "phone": "phone", "phonenumber": "phone", "mobile": "phone", "sendermobile": "phone", "email": "email", "emailaddress": "email", "senderemail": "email", "city": "city", "sendercity": "city", "interest": "interest", "product": "interest", "subject": "interest", "queryproductname": "interest", "message": "remarks", "querymessage": "remarks"}
    head = {i: names[plain_key(c)] for i, c in enumerate(rows[0]) if plain_key(c) in names}
    if not {"phone", "email"} & set(head.values()):
        fail("The first row needs the column names, with at least a phone or an e-mail column.")
    for n, r in enumerate(rows[1:], 2):
        v = {f: str(r[i]).strip()[:300] for i, f in head.items() if i < len(r) and r[i] not in (None, "")}
        try:
            with ctx.db.begin_nested():
                x, fresh = capture_lead(ctx, v.pop("name", "Enquiry"), source=source, campaign=campaign or None, **v)
            new += fresh
            out.append(dict(id=n, row=n, state="new" if fresh else "already here", note=x.no if save else "", about=x.name))
        except Exception as e:
            d = getattr(e, "detail", None)
            out.append(dict(id=n, row=n, state="problem", note=d["message"] if isinstance(d, dict) else "This row does not fit.", about=str(v)[:120]))
    if not save:
        ctx.db.rollback()
    return dict(saved=save, new=new, already=sum(o["state"] == "already here" for o in out), problems=sum(o["state"] == "problem" for o in out), columns=list(head.values()), rows=out[:500], message=f"{new} lead(s) saved." if save else None)


# ---------------------------------------------------------------- system
@api.get("/system/sessions", tags=["System"])
def sessions(ctx: Ctx = need("it.view", "user.manage")):
    S = m.Session
    return {"items": [dict(r._mapping) for r in ctx.db.execute(select(S.id, m.User.name, S.created_at, S.expires_at, S.ip, S.agent, (S.id == ctx.session.id).label("mine")).join(m.User, m.User.id == S.user_id).where(S.company_id == ctx.cid, S.revoked_at.is_(None), S.expires_at > now()).order_by(S.id.desc()).limit(200))]}


@api.delete("/system/sessions/{id}", tags=["System"])
def end_session(id: int, ctx: Ctx = need("user.manage")):
    s = ctx.get(m.Session, id)
    owner = ctx.db.scalar(select(m.Role.key).join(m.EmployeeProfile, m.EmployeeProfile.role_id == m.Role.id).where(m.EmployeeProfile.user_id == s.user_id, m.EmployeeProfile.company_id == ctx.cid))
    if owner == "owner" and ctx.role.key != "owner":
        fail("Only the owner can do this.", 403)
    s.revoked_at = now()
    return {"message": "That device is signed out."}


@api.get("/system/health", tags=["System"])
def health(ctx: Ctx = need("it.view")):
    t = time.perf_counter()
    ctx.db.execute(text("select 1"))
    ms = round((time.perf_counter() - t) * 1000, 1)
    size = ctx.db.scalar(text("select pg_database_size(current_database())"))
    X = m.OutboxMessage
    mail = dict(ctx.db.execute(select(X.status, func.count()).where(X.company_id == ctx.cid).group_by(X.status)).all())
    from . import neon
    os.makedirs(settings.storage, exist_ok=True)  # it is otherwise made by the first upload
    last = ctx.db.scalar(select(func.max(m.InventoryValuation.on_day)).where(m.InventoryValuation.company_id == ctx.cid))
    day = ctx.db.scalar(select(func.max(m.DayReport.made_at)).where(m.DayReport.company_id == ctx.cid))
    return {"items": [dict(name="Application", state="working", note=f"Running for {(time.time() - STARTED) / 3600:.1f} hours"), dict(name="Database", state="working" if ms < 500 else "slow", note=f"Answered in {ms} ms, {size / 1048576:,.1f} MB in use"),
                      dict(name="Sign-in service", state="working" if neon.on() else "built in", note="Neon Auth" if neon.on() else "Passwords kept by this application"), dict(name="Outgoing e-mail", state="working" if settings.mail_ready else "not connected", note=f"{mail.get('queued', 0)} waiting, {mail.get('failed', 0)} failed" if settings.mail_ready else "Add BREVO_API_KEY and MAIL_FROM to send reports and invitations"),
                      dict(name="Online payment", state="not connected" if not settings.rzp_id or not settings.rzp_secret else "working" if settings.rzp_id.startswith("rzp_live_") else "test mode", note="Add RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET to let dealers pay online" if not settings.rzp_id or not settings.rzp_secret else "The address for Razorpay's reports is /api/hooks/razorpay" if settings.rzp_hook else "Add RAZORPAY_WEBHOOK_SECRET, so that payments count when the dealer closes the page"),
                      dict(name="Background work", state="working" if last == date.today() else "waiting", note=f"Last stock snapshot {last or 'not yet'}, last daily report {day:%d %b %H:%M}" if day else f"Last stock snapshot {last or 'not yet'}"),
                      dict(name="File storage", state="working" if os.access(settings.storage, os.W_OK) else "failed", note="On a free host, uploaded files are lost when the service restarts. Attach a disk to keep them.")]}


HIDE = {"users": {"password_hash", "neon_id"}, "sessions": None, "password_resets": None, "product_photos": None, "quotations": {"confirm_key"}, "outbox_messages": {"file", "html", "body"}}


@api.get("/system/export", tags=["System"])
def export_all(ctx: Ctx = need("settings.manage")):
    """Every row of this company as CSV files in one ZIP: a copy the owner can keep."""
    if ctx.role.key != "owner":
        fail("Only the owner can download everything.", 403)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for t in Base.metadata.sorted_tables:
            if HIDE.get(t.name, 0) is None:
                continue
            cols = [c for c in t.columns if c.name not in HIDE.get(t.name, set()) and not (t.name == "records" and c.name == "dedupe")]
            q = select(*cols)
            if "company_id" in t.c:
                q = q.where(t.c.company_id == ctx.cid)
            elif t.name == "companies":
                q = q.where(t.c.id == ctx.cid)
            elif t.name == "users":
                q = q.where(t.c.id.in_(select(m.EmployeeProfile.user_id).where(m.EmployeeProfile.company_id == ctx.cid)))
            else:  # lines of a document: follow the link to a table that knows its company
                fk = next((f for c in t.columns for f in c.foreign_keys if "company_id" in f.column.table.c and f.column.table.name != "records"), None)
                if fk is not None:
                    q = q.where(fk.parent.in_(select(fk.column).where(fk.column.table.c.company_id == ctx.cid)))
                elif t.name not in ("products", "product_categories", "product_units", "roles", "permissions"):
                    continue
            s = io.StringIO()
            w = csv.writer(s)
            w.writerow([c.name for c in cols])
            for r in ctx.db.execute(q.execution_options(yield_per=1000)):
                w.writerow(r)
            z.writestr(f"{t.name}.csv", s.getvalue())
    make(ctx, "backup", title="Full download of the company's records", type="full", on_date=date.today(), size=round(buf.tell() / 1048576, 2), place="Downloaded by the owner")
    return attach(buf.getvalue(), f"{ctx.company.code}-{date.today()}.zip", "application/zip")
