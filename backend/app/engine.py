"""Runs every register described in modules.py: its form, list, detail page, steps, approvals, numbering, files and downloads.

A register is data, not code. What a step does to money or stock is a small function attached to that step."""
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from fastapi import APIRouter, HTTPException, Body, Depends
from sqlalchemy import Boolean, Date, Numeric, and_, cast, func, or_, select

from . import models as m
from .core import DOCS, ON_DECISION, TYPE_OF, C, Ctx, F, J, ListQ, act, col, document, emit, expect, fact, fail, listing, may_decide, need, next_no, now, r2, set_status, submit

api = APIRouter(tags=["Registers"])
R = m.Record
REG = {}
REAL = {"title", "customer_id", "supplier_id", "product_id", "user_id", "warehouse_id", "parent_id", "on_date", "due_on", "qty", "amount"}
LINKS = {"customer": (m.Customer, "name", "/app/sales/customers/{}"), "supplier": (m.Supplier, "name", "/app/purchase/suppliers/{}"), "product": (m.Product, "name", "/app/inventory/products/{}"),
         "staff": (m.User, "name", None), "warehouse": (m.Warehouse, "name", None), "invoice": (m.SalesInvoice, "no", "/app/doc/invoice/{}")}
PICKED = ("customer", "supplier", "product", "invoice")


class Fd:
    """One form field. Written as 'name|Label|kind|options', where ! after the name means it must be filled."""
    def __init__(self, text):
        name, label, kind, *rest = (text + "||").split("|")
        self.required, self.name, self.label = name.endswith("!"), name.rstrip("!"), label
        self.kind, _, self.of = (kind or "text").partition(":")
        self.options = [o for o in rest[0].split(",") if o]
        self.hint = rest[1] if len(rest) > 1 else ""
        self.real = self.name in REAL

    @property
    def shown(self):  # how a list or page prints it
        return {"number": "qty", "select": "status", "textarea": "long", "staff": "person", "percent": "pct"}.get(self.kind, self.kind if self.kind in ("money", "date", "datetime", "bool") else "text")

    def form(self, ctx, value=None):
        d = F(self.name, self.label, required=self.required, hint=self.hint or None, half=self.kind not in ("textarea", "rows", "place", "multi") and self.name != "title")
        k = self.kind
        if k in PICKED:
            d["pick"] = k
        elif k == "record":
            d["pick"] = f"rec.{self.of}"
        elif k in ("staff", "warehouse"):
            M = m.User if k == "staff" else m.Warehouse
            q = select(M.id, M.name).order_by(M.name)
            q = q.join(m.EmployeeProfile, m.EmployeeProfile.user_id == M.id).where(m.EmployeeProfile.company_id == ctx.cid, m.EmployeeProfile.active, m.EmployeeProfile.supplier_id.is_(None), m.EmployeeProfile.customer_id.is_(None)) if k == "staff" else q.where(M.company_id == ctx.cid, M.active)
            d.update(kind="select", options=[dict(value=a, label=b) for a, b in ctx.db.execute(q)])
        elif k == "role":
            d.update(kind="select", options=[dict(value=a, label=b) for a, b in ctx.db.execute(select(m.Role.key, m.Role.name).order_by(m.Role.name))])
        elif k == "account":
            from .books import accounts
            d.update(kind="select", options=[dict(value=a["name"], label=a["name"]) for a in accounts(ctx) if not self.of or a["group"] in self.of.split("+")])
        elif k == "category":
            d.update(kind="select", options=[dict(value=a, label=a) for a in ctx.db.scalars(select(m.ProductCategory.name).order_by(m.ProductCategory.name).distinct())])
        elif k in ("select", "multi"):
            d.update(kind=k, options=[dict(value=o, label=o.replace("_", " ").capitalize() if o.islower() else o) for o in self.options])
        elif k == "rows":
            d.update(kind="rows", columns=[Fd(c).form(ctx) for c in ROWS[self.of]])
        else:
            d["kind"] = {"money": "number", "percent": "number"}.get(k, k)
        if value is not None:
            d["value"] = value
        return d

    def clean(self, ctx, v):
        """Check one value and turn it into what is stored."""
        if v in (None, "", []):
            if self.required:
                fail(f"{self.label} is needed.", fields={self.name: "This is needed."})
            return False if self.kind == "bool" else None
        try:
            k = self.kind
            if k in ("number", "money", "percent"):
                n = Decimal(str(v))
                if not n.is_finite() or abs(n) >= Decimal(10) ** 13:
                    raise ValueError
                if n < 0 and "minus" not in self.options:
                    fail(f"{self.label} cannot be negative.")
                if k == "percent" and n > 100:
                    fail(f"{self.label} cannot be more than 100.")
                return r2(n) if k == "money" else n
            if k == "date":
                return date.fromisoformat(str(v)[:10])
            if k == "datetime":
                return datetime.fromisoformat(str(v)).isoformat()
            if k == "bool":
                return bool(v)
            if k in PICKED or k in ("warehouse", "record"):
                M = CLS[self.of] if k == "record" else LINKS[k][0]
                return ctx.get(M, int(v), missing=f"{self.label} was not found.").id
            if k == "staff":
                P = m.EmployeeProfile
                return ctx.db.scalar(select(P.user_id).where(P.company_id == ctx.cid, P.user_id == int(v), P.supplier_id.is_(None), P.customer_id.is_(None))) or fail("That person does not work here.")
            if k == "select" and self.options and v not in self.options:
                raise ValueError
            if k == "multi":
                return [x for x in v if x in self.options]
            if k == "account":
                from .books import accounts
                return v if any(a["name"] == v for a in accounts(ctx)) else fail(f"There is no account called {v}.")
            if k == "rows":
                cols, out = [Fd(c) for c in ROWS[self.of]], []
                for row in v[:500]:
                    if any(x not in (None, "", 0) for x in row.values()):
                        out.append({c.name: plainer(c.clean(ctx, row.get(c.name))) for c in cols})
                if self.required and not out:
                    fail(f"{self.label}: add at least one line.")
                return out
            return str(v).strip()[:4000 if k == "textarea" else 300]
        except (ValueError, InvalidOperation, TypeError):
            fail(f"{self.label} is not valid.", fields={self.name: "This is not valid."})


def plainer(v):
    return float(v) if isinstance(v, Decimal) else v.isoformat() if isinstance(v, (date, datetime)) else v


class Step:
    """A button on a record: from which states, to which state, who may press it, what it asks and what it does."""
    def __init__(self, key, label, frm, to=None, perm=None, ask=(), do=None, tone="default", icon=None, confirm=None, check=False, approval=False, when=None):
        self.key, self.label, self.frm, self.to, self.perm, self.ask, self.do, self.tone, self.icon = key, label, frm.split(), to, perm, [Fd(a) for a in ask], do, tone, icon
        self.confirm, self.check, self.approval, self.when = confirm, check, approval, when


class Module:
    def __init__(self, key, one, many, area, prefix, fields, start="active", flow="", steps=(), view=None, edit=None, cols=None, help="", icon="file-text", title=None, own=False, editable=None, on_new=None, unique=None,
                 calc=None, panels=None, make=True, pdf=False, approve=None, auto=False, totals=None, shared=None, team=False, secret=()):
        self.key, self.one, self.many, self.area, self.prefix, self.help, self.icon = key, one, many, area, prefix, help, icon
        self.fields = [Fd(f) for f in fields]
        self.by = {f.name: f for f in self.fields}
        self.start, self.flow, self.steps = start, flow.split(), steps
        self.view, self.edit = view or f"{area}.view", edit or f"{area}.edit"
        self.cols = (cols or " ".join(f.name for f in self.fields if f.kind not in ("textarea", "rows", "place", "multi"))).split()[:9]
        self.title_of, self.own, self.editable, self.on_new, self.unique, self.calc, self.panels, self.make, self.pdf, self.approve, self.auto, self.totals = title, own, (editable or start).split(), on_new, unique, calc, panels, make, pdf, approve, auto, totals
        self.team = team  # a person's manager may see and decide it
        self.secret = secret  # cost figures, shown only with stock.cost
        self.shared = shared  # a state everyone at the company may read
        self.cls = type("Rec_" + key, (R,), {"__mapper_args__": {"polymorphic_identity": key}})
        CLS[key], REG[key], DOCS[key], TYPE_OF[self.cls] = self.cls, self, self.cls, key
        if approve:  # (state after yes, state after no, what to do on yes)
            ON_DECISION[key] = self.decided

    def decided(self, ctx, x, ok, reason):
        yes, no, do = (*self.approve, None)[:3]
        set_status(ctx, x, yes if ok else no, reason)
        if ok and do:
            do(ctx, x, {})

    def name(self, x):
        if self.title_of:
            return self.title_of(x)
        return x.title or x.data.get("name") or self.one


CLS, ROWS = {}, {}


def col_of(f):
    """The SQL expression behind a field, whichever side of the row it lives on."""
    if f.real:
        return getattr(R, f.name)
    e = R.data[f.name].astext
    if f.kind == "masked":
        return func.repeat("X", func.greatest(func.length(e) - 4, 0)).concat(func.right(e, 4))
    return {"number": cast(e, Numeric), "money": cast(e, Numeric), "percent": cast(e, Numeric), "date": cast(e, Date), "bool": cast(e, Boolean)}.get(f.kind, e)


def reg(ctx, kind, edit=False):
    s = REG.get(kind) or fail("There is no such register.", 404)
    if ctx.supplier_id or ctx.profile.customer_id:
        fail("Not found", 404)
    if edit:
        ctx.require(s.edit)
    elif not ctx.looking and not ctx.can(s.view, s.edit) and not s.own and not s.shared:
        fail("Your role does not allow this.", 403)
    return s


def mine_only(ctx, s):
    """In personal registers (leave, punches, expenses) people without the department's permission see their own rows."""
    return (s.own or s.shared) and not ctx.looking and not ctx.can(s.view, s.edit)


def crew(ctx):
    """The people who report to this user."""
    P = m.EmployeeProfile
    return list(ctx.db.scalars(select(P.user_id).where(P.company_id == ctx.cid, P.manager_id == ctx.uid, P.active, P.user_id != ctx.uid)))


def value(x, f, raw=False):
    """What is shown. A masked number is whole only in the form of somebody who may change it."""
    v = getattr(x, f.name) if f.real else x.data.get(f.name)
    if f.kind == "masked" and v and not raw:
        return "X" * max(len(str(v)) - 4, 0) + str(v)[-4:]
    return v


def put(ctx, s, x, values, partial=False):
    data = dict(x.data or {})
    for f in s.fields:
        if partial and f.name not in values:
            continue
        v = f.clean(ctx, values.get(f.name))
        if f.real:
            setattr(x, f.name, v)
        else:
            data[f.name] = plainer(v)
    x.data = data
    if s.calc:
        s.calc(ctx, x)
    if s.unique:
        x.dedupe = str(s.unique(x))[:200]


def make(ctx, kind, status=None, note=None, **values):
    """Create a record from code or from a form."""
    s, dedupe = REG[kind], values.pop("dedupe_on", None)
    x = s.cls(company_id=ctx.cid, no=next_no(ctx, s.prefix), status=status or s.start, data={k: plainer(v) for k, v in values.items() if k not in s.by and k not in REAL})
    for k in REAL & values.keys() - s.by.keys():
        setattr(x, k, values[k])
    put(ctx, s, x, values)
    if dedupe is not None:
        x.dedupe = str(dedupe)[:200]
    if x.dedupe and ctx.db.scalar(select(R.id).where(R.company_id == ctx.cid, R.kind == kind, R.dedupe == x.dedupe)):
        fail(f"This {s.one.lower()} already exists.", 409)
    ctx.db.add(x)
    ctx.db.flush()
    set_status(ctx, x, x.status, note)
    if s.on_new:
        s.on_new(ctx, x)
    return x


def label_of(f):
    M, attr, _ = LINKS[f.kind] if f.kind in LINKS else (R, "title", None)
    return M, attr


@api.get("/m/{kind}")
def rows(kind: str, q: ListQ = Depends(), ctx: Ctx = need()):
    from sqlalchemy.orm import aliased
    s = reg(ctx, kind)
    cols, joins, search = [C("id", "", R.id, show=False), C("no", "Number", R.no, f"doc:{kind}")], [], [R.no, R.title]
    for name in s.cols:
        f = s.by.get(name) or Fd({"amount": "amount|Amount|money", "qty": "qty|Quantity|number", "due_on": "due_on|Due|date", "title": "title|Name"}.get(name) or f"{name}|{name.replace('_', ' ').capitalize()}|{'number' if name.endswith('_rows') or name == 'received' else 'text'}")
        e = col_of(f)
        if f.kind in LINKS or f.kind == "record":
            M, attr = label_of(f)
            A = aliased(M, flat=True)
            joins.append((A, A.id == cast(e, m.Integer)))
            e = func.coalesce(getattr(A, attr), A.no) if f.kind == "record" else getattr(A, attr)
            search.append(e)
        elif f.kind in ("text", "select"):
            search.append(e)
        cols.append(C(name, f.label, e, f.shown if f.shown != "long" else "text", total=f.kind == "money"))
    cols.append(C("status", "Status", R.status, "status"))
    where = [R.company_id == ctx.cid, R.kind == kind]
    if mine_only(ctx, s):
        where.append(or_(R.user_id == ctx.uid, R.created_by == ctx.uid, *([R.user_id.in_(crew(ctx) or [0])] if s.team else [])) if s.own else R.status == s.shared)
    filters = {"status": R.status, "customer_id": R.customer_id, "supplier_id": R.supplier_id, "product_id": R.product_id, "user_id": R.user_id, "parent_id": R.parent_id, "warehouse_id": R.warehouse_id,
               "overdue": lambda v: and_(R.due_on < date.today(), R.status.not_in(DONE)), "due_by": lambda v: R.due_on <= date.fromisoformat(v), "mine": lambda v: or_(R.user_id == ctx.uid, R.created_by == ctx.uid)}
    for f in s.fields:
        if f.kind == "select" and not f.real:
            filters[f.name] = col_of(f)
    out = listing(ctx, q, s.many, cols, J(R, *joins), where, search, filters, func.coalesce(R.on_date, func.date(R.created_at)))
    if isinstance(out, dict):
        out["module"] = dict(key=kind, one=s.one, many=s.many, help=s.help, area=s.area, icon=s.icon, can_add=s.make and not ctx.looking and (ctx.can(s.edit) or s.own is True), statuses=statuses(s),
                             filters=[dict(key=f.name, label=f.label, options=[dict(value=o, label=o.replace("_", " ").capitalize() if o.islower() else o) for o in f.options]) for f in s.fields if f.kind == "select" and not f.real and f.name in s.cols])
    return out


DONE = ("closed", "done", "cancelled", "rejected", "paid", "completed", "posted", "expired", "disposed", "won", "lost", "resolved", "settled", "delivered", "inactive", "bounced", "cleared", "matched", "ignored")


def statuses(s):
    seen = dict.fromkeys([s.start, *s.flow, *[t.to for t in s.steps if t.to], *(("pending_approval", *s.approve[:2]) if s.approve else ())])
    return [k for k in seen if k]


@api.get("/m/{kind}/form")
def form(kind: str, id: int | None = None, ctx: Ctx = need()):
    s = reg(ctx, kind)
    x = ctx.get(s.cls, id) if id else None
    if x:
        may_open(ctx, s, x)
    return {"title": s.one, "help": s.help, "fields": [f.form(ctx, value(x, f, ctx.can(s.edit)) if x else date.today() if f.name == "on_date" else ctx.uid if f.name == "user_id" and s.own else None) for f in s.fields if f.hint != "auto" and not (f.name == "user_id" and (mine_only(ctx, s) or (s.own is True and not ctx.can(s.edit)))) and not (s.own is True and f.kind == "customer" and not f.required and not ctx.can("customer.view", s.edit))]}


@api.post("/m/{kind}")
def add(kind: str, values: dict = Body(), ctx: Ctx = need()):
    s = reg(ctx, kind)
    if not s.make:
        fail("The system creates these itself.", 403)
    if s.own is not True:
        ctx.require(s.edit)
    elif not ctx.can(s.edit):
        values["user_id"] = ctx.uid
    x = make(ctx, kind, **{k: v for k, v in values.items() if k in s.by and s.by[k].hint != "auto"})
    return {"id": x.id, "no": x.no, "open": f"/app/doc/{kind}/{x.id}", "message": f"{s.one} {x.no} saved."}


def may_open(ctx, s, x):
    if mine_only(ctx, s) and not (s.own and ctx.uid in (x.user_id, x.created_by)) and x.status != s.shared and not (s.team and x.user_id in crew(ctx)) and not asked(ctx, x):
        fail("Not found", 404)


def asked(ctx, x):
    """Whoever must decide about a record may read it, also after deciding."""
    A = m.ApprovalRequest
    return ctx.db.scalar(select(A.id).where(A.doc_type == x.kind, A.doc_id == x.id, or_(A.decided_by == ctx.uid, and_(A.status == "pending", may_decide(ctx)))).limit(1))


@api.put("/m/{kind}/{id}")
def change(kind: str, id: int, values: dict = Body(), ctx: Ctx = need()):
    s = reg(ctx, kind)
    x = ctx.get(s.cls, id, lock=True)
    may_open(ctx, s, x)
    if not (ctx.can(s.edit) or (s.own is True and x.created_by == ctx.uid)):
        fail("Your role does not allow this.", 403)
    expect(x, *s.editable)
    if mine_only(ctx, s):
        values["user_id"] = x.user_id
    put(ctx, s, x, {k: v for k, v in values.items() if k not in s.by or s.by[k].hint != "auto"}, partial=True)
    emit(ctx.db, ctx.cid, kind, id)
    return {"id": id, "message": "Saved."}


@api.post("/m/{kind}/{id}/do/{key}")
def press(kind: str, id: int, key: str, values: dict = Body({}), ctx: Ctx = need()):
    s = reg(ctx, kind)
    step = next((t for t in s.steps if t.key == key), None) or fail("Not found", 404)
    x = ctx.get(s.cls, id, lock=True)
    may_open(ctx, s, x)
    allowed(ctx, s, step, x) or fail("Your role does not allow this.", 403)
    expect(x, *step.frm)
    if step.when and not step.when(ctx, x):
        fail("This cannot be done now.", 409)
    if step.check and (x.created_by == ctx.uid or (s.team and x.user_id == ctx.uid)) and ctx.role.key != "owner":
        fail("The person who entered this cannot also approve it.", 403)
    given = {f.name: f.clean(ctx, values.get(f.name)) for f in step.ask}
    if step.approval:
        auto = submit(ctx, x, x.amount or 0, f"{s.one}: {s.name(x)}"[:300])
        return {"message": "Approved." if auto else "Sent for approval."}
    keep = {k: plainer(v) for k, v in given.items() if v is not None and k not in ("reason",)}
    if keep and step.to:
        x.data = {**x.data, **keep}
    out = step.do(ctx, x, given) if step.do else None
    if step.to:
        set_status(ctx, x, step.to, (given.get("reason") or given.get("note") or "")[:500] or None)
    emit(ctx.db, ctx.cid, kind, id)
    return {"message": f"{step.label}: done.", **(out if isinstance(out, dict) else {})}


def allowed(ctx, s, step, x):
    if step.perm == "own":
        return ctx.can(s.edit) or ctx.uid in (x.user_id, x.created_by)
    if step.approval and s.own is True and x.created_by == ctx.uid:  # who may write it may also send it
        return True
    return ctx.can(*(step.perm or s.edit).split()) or (s.team and step.perm == "hr.approve" and x.user_id in crew(ctx))


def ready(ctx, step, x):
    """A check that explains what is wrong keeps its button, so that pressing it gives the reason."""
    try:
        return not step.when or step.when(ctx, x)
    except HTTPException:
        return True


def detail(ctx, x):
    s = REG[x.kind]
    reg(ctx, x.kind)
    may_open(ctx, s, x)
    db, facts, columns, lines, panels = ctx.db, [], [], [], []
    for f in s.fields:
        v = value(x, f)
        if v in (None, "", []):
            continue
        if f.kind == "rows":
            cols, body = table_of(ctx, f.of, v)
            if columns:
                panels.append(dict(title=f.label, columns=cols, rows=body))
            else:
                columns, lines = cols, body
        elif f.kind in LINKS or f.kind == "record":
            M, attr = label_of(f)
            o = db.get(M, int(v))
            facts.append(fact(f.label, o and (getattr(o, attr) or getattr(o, "no", None)), "person" if f.kind == "staff" else "text", link=f"/app/doc/{o.kind}/{o.id}" if f.kind == "record" and o else (LINKS[f.kind][2] or "").format(v) or None if f.kind in LINKS else None))
        elif f.kind == "multi":
            facts.append(fact(f.label, ", ".join(v)))
        else:
            facts.append(fact(f.label, v, f.shown))
    for k, label, shown in (("title", None, None), ("qty", "Quantity", "qty"), ("amount", "Amount", "money"), ("due_on", "Due", "date")):
        if label and k not in s.by and getattr(x, k) is not None:
            facts.append(fact(label, getattr(x, k), shown))
    asked = {f.name: f for t in s.steps for f in t.ask}
    for k, v in x.data.items():  # what later steps added
        f = asked.get(k)
        if k in s.by or k == "lines" or v in (None, "") or (k in s.secret and not ctx.can("stock.cost")):
            continue
        if f and (f.kind in LINKS or f.kind == "record"):
            M, attr = label_of(f)
            o = db.get(M, int(v))
            facts.append(fact(f.label, o and getattr(o, attr)))
        elif f:
            facts.append(fact(f.label, v, f.shown))
        elif not isinstance(v, (dict, list)) and v not in (None, "") and not k.startswith("_"):
            facts.append(fact(k.replace("_", " ").capitalize(), v, "money" if k.endswith("amount") else "date" if k.endswith("_on") else "text"))
    if x.invoice_id:
        i = db.get(m.SalesInvoice, x.invoice_id)
        facts.append(fact("Bill", i.no, link=f"/app/doc/invoice/{i.id}"))
    if s.panels:
        panels += [p for p in s.panels(ctx, x) if p]
    kids = db.scalars(select(R).where(R.company_id == ctx.cid, R.parent_id == x.id).order_by(R.id.desc()).limit(30)).all()
    related = [dict(type=k.kind, id=k.id, no=k.no, status=k.status, label=REG[k.kind].one) for k in kids if k.kind in REG and ctx.can(REG[k.kind].view, REG[k.kind].edit)]
    acts = [act(ctx, "edit", "Edit", f"edit:{x.kind}/{x.id}", x.status in s.editable and (ctx.can(s.edit) or (s.own is True and x.created_by == ctx.uid)), icon="settings")]
    if x.kind == "invoice_draft":
        acts = [act(ctx, "edit", "Edit", f"goto:/app/accounts/invoices/{x.id}", x.status == "draft", "invoice.post")]
    if x.kind == "estimate":
        acts.append(act(ctx, "edit", "Edit", f"goto:/app/sales/estimates/{x.id}/edit", x.status == "draft", "quotation.edit"))
        if q := db.get(m.Quotation, x.data.get("_quotation") or 0):
            related.append(dict(type="quotation", id=q.id, no=q.no, status=q.status, label="Quotation"))
    for t in s.steps:
        if x.status in t.frm and allowed(ctx, s, t, x) and ready(ctx, t, x):
            acts.append(act(ctx, t.key, t.label, f"/m/{x.kind}/{x.id}/do/{t.key}", True, None, t.tone, [f.form(ctx, x.data.get(f.name)) for f in t.ask], t.confirm, t.icon))
    d = document(ctx, x, s.name(x), s.flow, facts, columns, lines, acts, related, s.totals(x) if s.totals else [dict(label="Total", value=x.amount)] if columns and x.amount else (), panels, bool(s.pdf))
    return d


def table_of(ctx, of, rows_):
    fs = [Fd(c) for c in ROWS[of]]
    found = {}
    for f in fs:
        if f.kind in LINKS:
            ids = {int(r[f.name]) for r in rows_ if r.get(f.name)}
            M, attr = label_of(f)
            found[f.name] = dict(ctx.db.execute(select(M.id, getattr(M, attr)).where(M.id.in_(ids))).all()) if ids else {}
    return [col(f.name, f.label, f.shown if f.shown != "long" else "text") for f in fs], [{"id": n, **{f.name: found[f.name].get(int(r[f.name])) if f.name in found and r.get(f.name) else r.get(f.name) for f in fs}} for n, r in enumerate(rows_)]


def count(ctx, kind, *where, value=None):
    """Shortcut for dashboards."""
    return ctx.db.scalar(select(func.coalesce(func.sum(value), 0) if value is not None else func.count()).select_from(R).where(R.company_id == ctx.cid, R.kind == kind, *where))


def find(ctx, kind, *where, order=None, limit=1000):
    return ctx.db.scalars(select(CLS[kind]).where(R.company_id == ctx.cid, R.kind == kind, *where).order_by(order if order is not None else R.id.desc()).limit(limit)).all()


def post_once(x):
    if x.posted_at:
        fail("This was already posted.", 409)
    x.posted_at = now()
