"""Workflows the company draws itself: when a record reaches a state and the conditions hold, do these steps one after the other.

A step asks a role for approval, gives a task, tells people, or waits some days. Steps never change stock, money or the state of the record,
so a workflow cannot start itself again. While an approval is open or refused, the record it is about cannot move on."""
import logging
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from types import SimpleNamespace

from fastapi import APIRouter, Body
from sqlalchemy import Boolean, Date, DateTime, Numeric, String, func, inspect, select

from . import models as m
from .core import BEFORE_COMMIT, DOCS, ON_STATUS, Ctx, ask, col, decision, fail, need, notify, set_status, withdraw_approvals
from .engine import LINKS, REG, R, find, make, statuses

api = APIRouter(tags=["Workflows"])
log = logging.getLogger("erp")
OWN = ("workflow", "workflow_run", "task", "automation", "alert", "opportunity", "conflict", "offline_work", "notify_choice")  # these never start a workflow
STOPS = ("cancelled", "lost", "expired")  # the record is over, so its workflows stop
MAY_LEAVE = (*STOPS, "rejected")  # and these are allowed while an approval is waiting
OPEN = ("running", "waiting_approval", "waiting_task", "waiting_date", "refused")
STATES = {
    "lead": "new assigned contacted qualified proposal negotiation won lost", "visit": "planned in_progress completed unsuccessful cancelled",
    "quotation": "draft pending_approval approved rejected sent accepted converted expired cancelled", "order": "draft confirmed processing partially_dispatched dispatched completed cancelled",
    "invoice": "posted part_paid paid", "sales_return": "pending_approval approved rejected posted cancelled", "incentive": "draft pending_approval approved rejected in_payroll paid", "grn": "draft inspected approved posted",
    "pick": "open picked packed done", "pack": "packed dispatched", "dispatch": "dispatched delivered", "transfer": "draft pending_approval approved rejected in_transit partially_received completed cancelled",
    "adjustment": "draft pending_approval posted rejected", "count": "counting review approval closed", "requisition": "draft pending_approval approved rejected in_rfq ordered closed cancelled",
    "rfq": "draft sent pending_approval approved ordered closed cancelled", "supplier_quote": "draft submitted selected not_selected",
    "po": "draft pending_approval approved sent declined confirmed partially_received fully_received closed cancelled", "delivery": "shipped delayed arrived",
    "supplier_invoice": "submitted matched mismatch verified approved rejected part_paid paid", "purchase_return": "draft pending_approval approved sent acknowledged rejected"}
NAMES = {"lead": "Lead", "visit": "Field visit", "quotation": "Quotation", "order": "Sales order", "invoice": "Tax invoice", "sales_return": "Sales return", "incentive": "Incentive", "grn": "Goods receipt", "pick": "Picking task",
         "pack": "Packing", "dispatch": "Dispatch", "transfer": "Stock transfer", "adjustment": "Stock adjustment", "count": "Stock count", "requisition": "Purchase requisition", "rfq": "Request for quotation",
         "supplier_quote": "Supplier quotation", "po": "Purchase order", "delivery": "Incoming delivery", "supplier_invoice": "Supplier invoice", "purchase_return": "Purchase return"}
PEOPLE = {"customer_id": m.Customer, "supplier_id": m.Supplier, "warehouse_id": m.Warehouse, "product_id": m.Product, "owner_id": m.User, "user_id": m.User, "buyer_id": m.User, "requested_by": m.User}
SKIP = {"id", "company_id", "status", "created_by", "updated_by", "created_at", "updated_at", "public_token", "token"}


# ---------------------------------------------------------------- what can be chosen
def kinds():
    return [k for k in DOCS if k not in OWN and (k in STATES or k in REG)]


def states(kind):
    return STATES[kind].split() if kind in STATES else statuses(REG[kind])


def fields(kind):
    """{name: (label, kind)} for the parts of a record a condition may look at."""
    if kind in REG:
        return {f.name: (f.label, "link" if f.kind in LINKS else "number" if f.kind in ("money", "percent", "number") else f.kind if f.kind in ("date", "bool") else "text") for f in REG[kind].fields if f.kind not in ("rows", "place", "multi", "record")}
    out = {}
    for c in inspect(DOCS[kind]).columns:
        n = c.key
        if n in PEOPLE:
            out[n] = (n.removesuffix("_id").replace("_", " ").replace("owner", "salesperson").replace("user", "person").capitalize(), "link")
        elif n not in SKIP and not n.endswith(("_id", "_by", "_hash", "_lat", "_lng")) and (kd := next((v for t, v in ((Boolean, "bool"), (Numeric, "number"), (DateTime, "date"), (Date, "date"), (String, "text")) if isinstance(c.type, t)), None)):
            out[n] = (n.removesuffix("_on").removesuffix("_at").replace("_", " ").capitalize(), kd)
    return out


def value_of(ctx, kind, doc, name):
    f = REG[kind].by.get(name) if kind in REG else None
    v = getattr(doc, name, None) if (f is None or f.real) else doc.data.get(name)
    M = (LINKS[f.kind][0] if f and f.kind in LINKS else None) if f else PEOPLE.get(name)
    if M and v:
        o = ctx.db.get(M, int(v))
        return getattr(o, "name", None) or getattr(o, "no", None)
    return v


def number(v):
    try:
        n = Decimal(str(v).replace(",", "").strip())
        return n if n.is_finite() else None
    except (InvalidOperation, ValueError):
        return None


def holds(c, v):
    how, want = c["is"], str(c.get("value") or "").strip()
    blank = v is None or v == ""
    if how in ("empty", "filled"):
        return blank == (how == "empty")
    if isinstance(v, bool):
        return (v == (want.lower() in ("yes", "true", "1"))) == (how != "not_equal")
    if isinstance(v, (date, datetime)):
        v = v.isoformat()[:10]
    a, b = number(v), number(want)
    if a is None or b is None:
        a, b = str(v or "").strip().casefold(), want.casefold()
    if how == "contains":
        return want.casefold() in str(v or "").casefold()
    if blank:
        return how == "not_equal"
    return {"equal": a == b, "not_equal": a != b, "at_least": a >= b, "at_most": a <= b}[how]


def fits(ctx, kind, doc, conditions, match):
    if not conditions:
        return True
    return (any if match == "any" else all)(holds(c, value_of(ctx, kind, doc, c["field"])) for c in conditions)


def check(ctx, x):
    """Runs when a workflow is saved, so that a wrong one is refused at once and not found out later."""
    d = x.data
    kind = d.get("record")
    if kind not in kinds():
        fail("Choose which kind of record this is about.", fields={"record": "Choose one from the list."})
    if d.get("becomes") not in states(kind):
        fail("Choose the state that starts the workflow.", fields={"becomes": "Choose one from the list."})
    known = fields(kind)
    for n, c in enumerate(d.get("conditions") or [], 1):
        if c.get("field") not in known:
            fail(f"Condition {n}: choose what to look at.")
        if c["is"] not in ("empty", "filled") and not str(c.get("value") or "").strip():
            fail(f"Condition {n}: fill in the value to compare with.")
        if c["is"] in ("at_least", "at_most") and known[c["field"]][1] == "number" and number(c["value"]) is None:
            fail(f"Condition {n}: the value must be a number.")
    if len(d["steps"]) > 20:
        fail("A workflow can have up to 20 steps.")
    roles = set(ctx.db.scalars(select(m.Role.key)))
    for n, s in enumerate(d["steps"], 1):
        if s["do"] == "wait":
            if not 1 <= (s.get("days") or 0) <= 365:
                fail(f"Step {n}: wait between 1 and 365 days.")
        elif s.get("role") not in roles:
            fail(f"Step {n}: choose the role.")
        if s["do"] in ("task", "tell") and not s.get("text"):
            fail(f"Step {n}: write {'what must be done' if s['do'] == 'task' else 'the message'}.")


@api.get("/workflows/options")
def options(ctx: Ctx = need("it.view", "it.edit")):
    return {"records": sorted((dict(key=k, label=REG[k].one if k in REG else NAMES[k], area=REG[k].area if k in REG else None, states=states(k), fields=[dict(key=n, label=a, kind=b) for n, (a, b) in fields(k).items()]) for k in kinds()), key=lambda r: (r["area"] is not None, r["label"])),
            "roles": [dict(value=k, label=n) for k, n in ctx.db.execute(select(m.Role.key, m.Role.name).order_by(m.Role.name))]}


@api.post("/workflows/try")
def try_it(record: str = Body(), conditions: list[dict] = Body([]), match: str = Body("all"), ctx: Ctx = need("it.edit")):
    """Which of the latest records would have met the conditions. Nothing is started."""
    if record not in kinds() or any(c.get("field") not in fields(record) or c.get("is") not in ("equal", "not_equal", "at_least", "at_most", "contains", "empty", "filled") for c in conditions):
        fail("Finish the conditions first.")
    M = DOCS[record]
    rows = ctx.db.scalars(select(M).where(M.company_id == ctx.cid).order_by(M.id.desc()).limit(50)).all()
    hit = [x for x in rows if fits(ctx, record, x, conditions, match)]
    return {"looked_at": len(rows), "met": len(hit), "examples": [x.no for x in hit[:5]]}


# ---------------------------------------------------------------- starting and moving on
def of_doc(ctx, kind, id, *where):
    return find(ctx, "workflow_run", R.data["_kind"].astext == kind, R.data["_doc"].astext == str(id), *where)


def on_status(ctx, kind, doc, to):
    if kind in OWN:
        return
    if isinstance(ctx, Ctx):
        for r in of_doc(ctx, kind, doc.id, R.status.in_(OPEN)):
            if to in STOPS:
                withdraw_approvals(ctx, r, f"{doc.no} is {to}")
                set_status(ctx, r, "stopped", f"{doc.no} is {to}")
            elif r.status in ("waiting_approval", "refused") and to not in MAY_LEAVE and ctx.session is not None:
                fail(f"{doc.no} waits for an approval: {r.data['_flow_name']}. It can move on after that." if r.status == "waiting_approval" else f"{doc.no} was refused in the workflow {r.data['_flow_name']}. An administrator can release it.", 409)
    # Conditions are read when all of the request's changes are in, for example the lines of a new order.
    ctx.db.info.setdefault("flows", []).append((ctx, kind, doc, to))


def start_waiting(db):
    """Runs just before each commit. A mistake inside a workflow is logged and never undoes the person's own work."""
    queue = db.info.pop("flows", None)
    if not queue:
        return
    db.flush()
    for ctx, kind, doc, to in queue:
        try:
            with db.begin_nested():
                if not isinstance(ctx, Ctx):
                    from .jobs import system_ctx
                    ctx = system_ctx(db, db.get(m.Company, doc.company_id))
                    if not ctx:
                        continue
                begin(ctx, kind, doc, to)
        except Exception:
            log.exception("A workflow for %s %s did not start", kind, doc.id)
    db.info.pop("flows", None)


def begin(ctx, kind, doc, to):
    for w in find(ctx, "workflow", R.status == "active", R.data["record"].astext == kind, R.data["becomes"].astext == to, order=R.id):
        if of_doc(ctx, kind, doc.id, R.parent_id == w.id, R.status.in_(OPEN)) or not fits(ctx, kind, doc, w.data.get("conditions"), w.data.get("match")):
            continue
        title = getattr(doc, "title", None) or getattr(doc, "name", None) or ""
        r = make(ctx, "workflow_run", title=f"{w.title}: {doc.no}"[:300], user_id=ctx.uid, on_date=date.today(), parent_id=w.id, _kind=kind, _doc=doc.id, _no=doc.no, _name=str(title)[:200],
                 _flow_name=w.title, _steps=w.data["steps"], _at=0)
        go_on(ctx, r)


def in_role(ctx, key):
    P = m.EmployeeProfile
    return ctx.db.scalars(select(P.user_id).join(m.Role, m.Role.id == P.role_id).join(m.User, m.User.id == P.user_id).where(P.company_id == ctx.cid, P.active, m.User.active, m.Role.key == key).order_by(P.user_id)).all()


def go_on(ctx, r):
    """Do steps until one has to wait for somebody."""
    d, steps = r.data, r.data["_steps"]
    link = f"/app/doc/{d['_kind']}/{d['_doc']}"
    while r.data["_at"] < len(steps):
        n, s = r.data["_at"], steps[r.data["_at"]]
        r.data = {**r.data, "_at": n + 1}
        if s["do"] == "tell":
            notify(ctx, s["text"], f"{d['_no']} {d['_name']}".strip(), link, "warn", users=in_role(ctx, s["role"]))
        elif s["do"] == "wait":
            r.due_on = date.today() + timedelta(days=int(s["days"]))
            return set_status(ctx, r, "waiting_date", f"Step {n + 1}: until {r.due_on:%d %b %Y}")
        elif s["do"] == "approval":
            role = ctx.db.scalar(select(m.Role).where(m.Role.key == s["role"]))
            set_status(ctx, r, "waiting_approval", f"Step {n + 1}: {role.name}")
            doc = ctx.db.get(DOCS[d["_kind"]], d["_doc"])
            ask(ctx, r, SimpleNamespace(level=n + 1, role_id=role.id), next((v for k in ("total", "amount", "value") if (v := getattr(doc, k, None)) is not None), 0), (s.get("text") or f"{d['_flow_name']}: {d['_no']} {d['_name']}").strip()[:300])
            ctx.db.flush()
            ctx.db.scalar(select(m.ApprovalRequest).where(m.ApprovalRequest.doc_type == "workflow_run", m.ApprovalRequest.doc_id == r.id, m.ApprovalRequest.status == "pending")).requested_by = r.user_id
            return
        elif s["do"] == "task":
            people = in_role(ctx, s["role"]) or in_role(ctx, "owner")
            busy = dict(ctx.db.execute(select(R.user_id, func.count()).where(R.company_id == ctx.cid, R.kind == "task", R.status == "open", R.user_id.in_(people)).group_by(R.user_id)).all())
            who = min(people, key=lambda u: busy.get(u, 0))  # the one with the least waiting
            set_status(ctx, r, "waiting_task", f"Step {n + 1}: {ctx.db.get(m.User, who).name}")
            t = make(ctx, "task", title=s["text"][:300], user_id=who, due_on=date.today() + timedelta(days=int(s["days"])) if s.get("days") else None, about=f"{d['_no']} {d['_name']}".strip()[:300], parent_id=r.id, _kind=d["_kind"], _doc=d["_doc"], _no=d["_no"])
            notify(ctx, f"Task for you: {t.title}", t.data.get("about"), f"/app/doc/task/{t.id}", "warn", users=[who])
            return
    r.due_on = None
    set_status(ctx, r, "done", "All steps are finished")


@decision("workflow_run")
def decided(ctx, r, ok, reason):
    if ok:
        return go_on(ctx, r)
    set_status(ctx, r, "refused", reason)


def task_done(ctx, t, _):
    r = ctx.db.get(R, t.parent_id, with_for_update=True) if t.parent_id else None
    if r is not None and r.kind == "workflow_run" and r.status == "waiting_task":
        go_on(ctx, r)


def release(ctx, r, _):
    withdraw_approvals(ctx, r, "Released")


def due(ctx):
    for r in find(ctx, "workflow_run", R.status == "waiting_date", R.due_on <= date.today()):
        go_on(ctx, r)


# ---------------------------------------------------------------- what the pages show
SAY = {"approval": "Approval", "task": "Task", "tell": "Message", "wait": "Wait"}


def record_panel(ctx, x):
    d = x.data
    if not d.get("_kind"):
        return []
    doc = ctx.db.get(DOCS[d["_kind"]], d["_doc"])
    return [dict(title="About", columns=[col("no", "Record", f"doc:{d['_kind']}"), col("name", "Name"), col("amount", "Amount", "money"), col("status", "Status", "status")],
                 rows=[dict(id=doc.id, no=doc.no, name=d.get("_name") or None, amount=getattr(doc, "total", None) or getattr(doc, "amount", None), status=doc.status)])] if doc else []


def run_panels(ctx, r):
    names, at = dict(ctx.db.execute(select(m.Role.key, m.Role.name)).all()), r.data["_at"]
    over = r.status in ("done", "stopped", "released")
    return [*record_panel(ctx, r), dict(title="Steps", columns=[col("n", "Step"), col("do", "What"), col("role", "Who"), col("text", "Text"), col("state", "State", "status")], rows=[
        dict(id=n, n=n, do=SAY[s["do"]], role=names.get(s.get("role")), text=s.get("text") or (f"{s['days']:g} days" if s.get("days") else None),
             state="done" if n < at or r.status == "done" else "not_done" if over else "refused" if n == at and r.status == "refused" else "waiting" if n == at else "later") for n, s in enumerate(r.data["_steps"], 1)])]


ON_STATUS.append(on_status)
BEFORE_COMMIT.append(start_waiting)
