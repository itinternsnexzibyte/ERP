"""D8, HR and payroll: employees, attendance corrections, leave balance, the week plan, hiring, assets in people's hands, and what payroll adds or recovers."""
import re
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Body
from sqlalchemy import func, or_, select

from . import models as m
from .core import Ctx, D, ZERO, emit, fail, need, notify, r2, set_status
from .engine import CLS, R, crew, find, make, may_open

api = APIRouter(tags=["People"])
CLOCK = r"([01]?\d|2[0-3]):[0-5]\d"
WATCHED = {"department": "Department", "designation": "Designation", "manager": "Reports to", "type": "Employment type", "basic": "Basic pay", "hra": "HRA", "allowance": "Other allowances"}


def mins(t):
    h, i = map(int, t.split(":"))
    return h * 60 + i


def name_of(ctx, uid):
    return ctx.db.scalar(select(m.User.name).where(m.User.id == uid)) if uid else None


# ---------------------------------------------------------------- employees
def employee_check(ctx, x):
    """One record for each person, and a line of history for every change of place, manager or pay."""
    d = x.data
    others = [e for e in ctx.db.scalars(select(CLS["employee"]).where(R.company_id == ctx.cid, R.kind == "employee", R.id != (x.id or 0)))]
    same = lambda k: d.get(k) and next((e for e in others if str(e.data.get(k) or "").strip().lower() == str(d[k]).strip().lower()), None)
    for k, label in (("code", "employee code"), ("email", "e-mail"), ("pan", "PAN")):
        if (e := same(k)) and (k == "code" or e.status == "active"):
            fail(f"{e.title} already has this {label}.", 409, fields={k: "Already used."})
    if x.user_id and (e := next((e for e in others if e.user_id == x.user_id and e.status == "active"), None)):
        fail(f"This login already belongs to {e.title}.", 409, fields={"user_id": "Already used."})
    if d.get("manager") and int(d["manager"]) == x.user_id:
        fail("Nobody reports to themself.", fields={"manager": "Choose someone else."})
    show = lambda k, v: name_of(ctx, v) if k == "manager" else v
    now_ = {k: d.get(k) for k in WATCHED}
    was = d.get("_was")
    if was is not None and was != now_:
        d = {**d, "history": [*(d.get("history") or []), *[dict(on=date.today().isoformat(), what=WATCHED[k], old=str(show(k, was.get(k)) or ""), new=str(show(k, now_[k]) or ""), by=ctx.user.name, why=d.get("_why") or "") for k in WATCHED if was.get(k) != now_[k]]]}
    x.data = {k: v for k, v in d.items() if k != "_why"} | {"_was": now_}
    if x.user_id and d.get("manager"):  # approvals follow the same line
        p = ctx.db.scalar(select(m.EmployeeProfile).where(m.EmployeeProfile.company_id == ctx.cid, m.EmployeeProfile.user_id == x.user_id))
        if p:
            p.manager_id = int(d["manager"])


def employee_new(ctx, x):
    notify(ctx, f"New employee: {x.title}", x.data.get("department") or "", f"/app/doc/employee/{x.id}", "good", perm="hr.view", dedupe=f"employee:{x.id}")


def employee_change(ctx, x, given):
    new = {k: given[k] for k in ("department", "designation", "manager") if given.get(k)} | {k: float(given[k]) for k in ("basic", "hra", "allowance") if given.get(k) is not None}
    if not new:
        fail("Enter what changes.")
    x.data = {**x.data, **new, "_why": given["reason"]}
    employee_check(ctx, x)


def employee_exit(ctx, x, given):
    if x.on_date and given["last_day_on"] < x.on_date:
        fail("The last day is before the joining date.")
    for t in ("Take back assets", "Close the ERP login", "Final settlement", "Collect the ID card and documents"):
        make(ctx, "onboarding", title=f"{t}: {x.title}", parent_id=x.id, due_on=given["last_day_on"], user_id=ctx.uid)
    held = [a.title for a in find(ctx, "asset", R.user_id == x.user_id, R.status.in_(("assigned", "under_repair")))] if x.user_id else []
    return {"message": f"Still with them: {', '.join(held)}." if held else "Leaving tasks were made."}


# ---------------------------------------------------------------- attendance
def shift_for(ctx, uid, day):
    """The plan of that day first, then the person's own shift, then the one for everybody."""
    r = next(iter(find(ctx, "roster", R.user_id == uid, R.on_date == day, R.status == "active", limit=1)), None)
    if r and (s := ctx.db.get(R, r.parent_id)):
        return s
    return next(iter([*find(ctx, "shift", R.status == "active", R.user_id == uid, limit=1), *find(ctx, "shift", R.status == "active", R.user_id.is_(None), limit=1)]), None)


def marks(ctx, uid, day, came=None, went=None):
    """What the shift says about these times. Nothing is said about a shift that passes midnight."""
    s, out = shift_for(ctx, uid, day), []
    if not s or not all(re.fullmatch(CLOCK, s.data.get(k) or "") for k in ("starts", "ends")) or mins(s.data["ends"]) <= mins(s.data["starts"]):
        return out
    grace = int(s.data.get("grace") or 0)
    if came and (n := mins(came) - mins(s.data["starts"]) - grace) > 0:
        out.append(f"Late by {n} min")
    if went and (n := mins(s.data["ends"]) - mins(went)) > 0:
        out.append(f"Left early by {n} min")
    return out


def fix_accept(ctx, x, given):
    d = x.data
    if not (d.get("fix_in") or d.get("fix_out")):
        fail("Nobody asked for a correction of this day.")
    came, went = d.get("fix_in") or d.get("in_at"), d.get("fix_out") or d.get("out_at")
    if came and went and mins(went) <= mins(came):
        fail("The out time is before the in time.")
    keep = {k: v for k, v in d.items() if k not in ("fix_in", "fix_out", "fix_why")}
    keep.setdefault("marked_in", d.get("in_at") or "not marked")  # the first times stay on the record
    keep.setdefault("marked_out", d.get("out_at") or "not marked")
    x.data = {**keep, "in_at": came, "out_at": went, "hours": round((mins(went) - mins(came)) / 60, 2) if came and went else None, "flag": ", ".join(marks(ctx, x.user_id, x.on_date, came, went)) or None, "corrected_by": ctx.user.name, "correction_reason": d.get("fix_why")}
    set_status(ctx, x, x.status, f"Correction accepted: {d.get('fix_why') or ''}"[:500])
    notify(ctx, f"Your correction of {x.on_date:%d %b} was accepted", "", f"/app/doc/attendance/{x.id}", "good", users=[x.user_id])


def fix_refuse(ctx, x, given):
    if not (x.data.get("fix_in") or x.data.get("fix_out")):
        fail("Nobody asked for a correction of this day.")
    x.data = {k: v for k, v in x.data.items() if k not in ("fix_in", "fix_out", "fix_why")}
    set_status(ctx, x, x.status, f"Correction refused: {given['reason']}"[:500])
    notify(ctx, f"Your correction of {x.on_date:%d %b} was refused", given["reason"][:300], f"/app/doc/attendance/{x.id}", "bad", users=[x.user_id])


def day_ready(ctx, x):
    if x.data.get("fix_in") or x.data.get("fix_out"):
        fail("Decide the correction first.")
    return True


# ---------------------------------------------------------------- leave
def leave_span(day, rule):
    if rule.data.get("counted_over") == "calendar_year":
        return date(day.year, 1, 1), date(day.year, 12, 31)
    y = day.year if day.month >= 4 else day.year - 1
    return date(y, 4, 1), date(y + 1, 3, 31)


def leave_left(ctx, uid, day=None, skip=0):
    """What each leave rule gives, what is used and what is left. Types without a rule have no limit and are not listed."""
    day, out = day or date.today(), []
    for r in find(ctx, "leave_rule", R.status == "active", order=R.title):
        a, b = leave_span(day, r)
        used = {s: D(n) for s, n in ctx.db.execute(select(R.status, func.sum(R.qty)).where(R.company_id == ctx.cid, R.kind == "leave", R.user_id == uid, R.id != skip, R.data["type"].astext == r.title, R.status.in_(("approved", "pending_approval")), R.on_date.between(a, b)).group_by(R.status))}
        taken, asked = used.get("approved", ZERO), used.get("pending_approval", ZERO)
        out.append(dict(type=r.title, days=r.qty, used=taken, asked=asked, left=r.qty - taken - asked, until=b))
    return out


def leave_check(ctx, x):
    from .flows import leave_days
    leave_days(ctx, x)
    x.data = {k: v for k, v in x.data.items()}
    b = next((b for b in leave_left(ctx, x.user_id, x.on_date, x.id or 0) if b["type"] == x.data.get("type")), None)
    if b and x.qty > b["left"]:
        fail(f"Only {b['left'].normalize():f} day(s) of {b['type']} leave are left until {b['until']:%d %b %Y}.")


def leave_panel(ctx, x):
    rows = [dict(id=i, **b) for i, b in enumerate(leave_left(ctx, x.user_id, x.on_date))]
    from .core import col
    return [dict(title="Leave balance", columns=[col("type", "Type", "status"), col("days", "Given", "qty"), col("used", "Used", "qty"), col("asked", "Asked for", "qty"), col("left", "Left", "qty"), col("until", "Until", "date")], rows=rows)] if rows else []


# ---------------------------------------------------------------- the week plan: shifts, leave, holidays and marks in one grid
def staff_of(ctx):
    P = m.EmployeeProfile
    who = [] if ctx.can("hr.view", "hr.edit") else [P.user_id.in_([ctx.uid, *crew(ctx)])]
    return ctx.db.execute(select(m.User.id, m.User.name, m.Department.name.label("department")).join(P, P.user_id == m.User.id).outerjoin(m.Department, m.Department.id == P.department_id)
                          .where(P.company_id == ctx.cid, P.active, P.supplier_id.is_(None), P.customer_id.is_(None), *who).order_by(m.User.name)).all()


@api.get("/hr/week")
def week(start: date | None = None, ctx: Ctx = need()):
    if ctx.supplier_id or ctx.profile.customer_id:
        fail("Not found", 404)
    a = start or date.today()
    a -= timedelta(days=a.weekday())
    days = [a + timedelta(days=i) for i in range(7)]
    people, ids = staff_of(ctx), None
    ids = [p.id for p in people] or [0]
    shifts = {s.id: s for s in find(ctx, "shift")}
    plan = {(r.user_id, r.on_date): shifts.get(r.parent_id) for r in find(ctx, "roster", R.status == "active", R.on_date.between(days[0], days[-1]), R.user_id.in_(ids), limit=7000)}
    off = find(ctx, "leave", R.status.in_(("approved", "pending_approval")), R.on_date <= days[-1], R.due_on >= days[0], R.user_id.in_(ids), limit=2000)
    here = {(r.user_id, r.on_date): r for r in find(ctx, "attendance", R.on_date.between(days[0], days[-1]), R.user_id.in_(ids), limit=7000)}
    free = {h.on_date: h.title for h in find(ctx, "holiday", R.status == "active", R.on_date.between(days[0], days[-1]))}
    out = []
    for p in people:
        cells = []
        for d in days:
            l = next((l for l in off if l.user_id == p.id and l.on_date <= d <= l.due_on), None)
            t, s = here.get((p.id, d)), plan.get((p.id, d))
            cells.append(dict(day=d, shift=s.title if s else None, hours=f"{s.data['starts']} to {s.data['ends']}" if s else None, leave=(l.data.get("type"), l.status) if l else None, mark=dict(id=t.id, status=t.status, flag=t.data.get("flag")) if t else None))
        out.append(dict(id=p.id, name=p.name, department=p.department, days=cells))
    return {"days": [dict(day=d, holiday=free.get(d)) for d in days], "people": out, "shifts": [dict(value=s.id, label=f"{s.title}, {s.data['starts']} to {s.data['ends']}") for s in shifts.values() if s.status == "active"], "can": ctx.can("hr.edit")}


@api.post("/hr/roster")
def plan_shift(users: list[int] = Body(min_length=1, max_length=300), shift_id: int | None = Body(None), start: date = Body(), end: date = Body(), ctx: Ctx = need("hr.edit")):
    """Puts people on a shift for some days, or takes the plan away when no shift is chosen."""
    if not 0 <= (end - start).days <= 61:
        fail("Plan at most two months at a time, from the first day to the last.")
    if shift_id:
        s = ctx.get(CLS["shift"], shift_id)
        s.status == "active" or fail("This shift is switched off.")
    P, n = m.EmployeeProfile, 0
    ok = set(ctx.db.scalars(select(P.user_id).where(P.company_id == ctx.cid, P.active, P.user_id.in_(users), P.supplier_id.is_(None), P.customer_id.is_(None))))
    set(users) <= ok or fail("Someone on the list does not work here.")
    have = {(r.user_id, r.on_date): r for r in find(ctx, "roster", R.user_id.in_(users), R.on_date.between(start, end), limit=20000)}
    for u in ok:
        for i in range((end - start).days + 1):
            d = start + timedelta(days=i)
            r = have.get((u, d))
            if r:
                r.parent_id = shift_id or r.parent_id
                if r.status != ("active" if shift_id else "inactive"):
                    set_status(ctx, r, "active" if shift_id else "inactive")
            elif shift_id:
                make(ctx, "roster", user_id=u, on_date=d, parent_id=shift_id)
            n += 1
        if shift_id and u != ctx.uid:
            notify(ctx, f"Your shift from {start:%d %b} to {end:%d %b}", s.title, "/app/mine", users=[u])
    emit(ctx.db, ctx.cid, "roster")
    return {"message": f"{n} day(s) planned." if shift_id else "The plan was taken away."}


@api.get("/hr/me")
def about_me(ctx: Ctx = need()):
    """Everything a person may see about themself, and what waits for them as a manager."""
    if ctx.supplier_id or ctx.profile.customer_id:
        fail("Not found", 404)
    t, team = date.today(), crew(ctx)
    s = shift_for(ctx, ctx.uid, t)
    plan = [dict(day=r.on_date, shift=ctx.db.get(R, r.parent_id).title) for r in find(ctx, "roster", R.user_id == ctx.uid, R.status == "active", R.on_date.between(t, t + timedelta(days=13)), order=R.on_date)]
    waits = [dict(id=x.id, kind=x.kind, title=f"{name_of(ctx, x.user_id)}, {x.on_date:%d %b}", note=("Asks for a correction" if x.data.get("fix_in") or x.data.get("fix_out") else x.data.get("flag") or "Attendance") if x.kind == "attendance" else f"{x.data.get('type', '').capitalize()} leave, {x.qty.normalize():f} day(s)", link=f"/app/doc/{x.kind}/{x.id}")
             for k, st in (("attendance", "pending"), ("leave", "pending_approval")) for x in find(ctx, k, R.status == st, R.user_id.in_(team or [0]), limit=30)]
    return dict(shift=dict(title=s.title, starts=s.data["starts"], ends=s.data["ends"]) if s else None, plan=plan, balance=leave_left(ctx, ctx.uid), team=waits, leads=bool(team),
                assets=[dict(id=x.id, title=x.title, tag=x.data.get("tag"), link=f"/app/doc/asset/{x.id}") for x in find(ctx, "asset", R.user_id == ctx.uid, R.status == "assigned")],
                holidays=[dict(title=h.title, day=h.on_date) for h in find(ctx, "holiday", R.status == "active", R.on_date >= t, order=R.on_date, limit=3)])


# ---------------------------------------------------------------- hiring
def digits(p):
    return re.sub(r"\D", "", str(p or ""))[-10:]


def candidate_check(ctx, x):
    for k in ("phone", "email"):
        v = digits(x.data.get(k)) if k == "phone" else (x.data.get(k) or "").lower()
        if v and (o := next((c for c in find(ctx, "candidate", R.id != (x.id or 0), R.status.in_(("applied", "interview", "offered"))) if (digits(c.data.get(k)) if k == "phone" else (c.data.get(k) or "").lower()) == v), None)):
            fail(f"{o.title} is already a candidate with this {'phone number' if k == 'phone' else 'e-mail'} ({o.no}).", 409)


def interview_plan(ctx, x, given):
    n = len(find(ctx, "interview", R.parent_id == x.id)) + 1
    v = make(ctx, "interview", title=f"Round {n}: {x.title}", parent_id=x.id, on_date=given["interview_on"], user_id=given.get("interviewer"), position=x.data.get("position"), place=given.get("place"))
    x.data = {k: w for k, w in x.data.items() if k not in ("interview_on", "interviewer", "place")}
    x.due_on = given["interview_on"]
    if v.user_id:
        notify(ctx, f"Interview on {v.on_date:%d %b}: {x.title}", x.data.get("position") or "", f"/app/doc/interview/{v.id}", users=[v.user_id])


def interview_done(ctx, x, given):
    c = ctx.db.get(R, x.parent_id)
    notify(ctx, f"Interview feedback: {c.title}", given["advice"].replace("_", " ").capitalize(), f"/app/doc/candidate/{c.id}", perm="hr.edit")


def candidate_panel(ctx, x):
    from .core import col
    rows = [dict(id=v.id, title=v.title, on_date=v.on_date, who=name_of(ctx, v.user_id), score=v.data.get("score"), advice=v.data.get("advice"), feedback=v.data.get("feedback"), status=v.status) for v in find(ctx, "interview", R.parent_id == x.id, order=R.id)]
    return [dict(title="Interviews", columns=[col("title", "Round"), col("on_date", "On", "date"), col("who", "Interviewer", "person"), col("score", "Score", "qty"), col("advice", "Advice", "status"), col("feedback", "Feedback"), col("status", "Status", "status")], rows=rows)] if rows else []


def offer_make(ctx, x, given):
    if find(ctx, "offer", R.parent_id == x.id, R.status.in_(("draft", "sent", "accepted"))):
        fail("There is already an open offer.", 409)
    o = make(ctx, "offer", title=x.title, parent_id=x.id, position=x.data.get("position"), amount=given["offer_amount"], on_date=given.get("offer_joins"), due_on=given.get("offer_until"))
    x.data = {k: v for k, v in x.data.items() if k not in ("offer_amount", "offer_joins", "offer_until")}
    return {"open": f"/app/doc/offer/{o.id}"}


def offer_answer(ctx, x, given, yes):
    c = ctx.get(CLS["candidate"], x.parent_id, lock=True)
    if yes:
        notify(ctx, f"{x.title} accepted the offer", x.data.get("position") or "", f"/app/doc/candidate/{c.id}", "good", perm="hr.edit")
    elif c.status == "offered":
        set_status(ctx, c, "interview", f"Offer {x.no} was not taken up")


def hire(ctx, x, given):
    o = next(iter(find(ctx, "offer", R.parent_id == x.id, R.status == "accepted", limit=1)), None) or fail("The candidate has not accepted an offer yet. Record the answer on the offer.", 409)
    e = make(ctx, "employee", title=x.title, on_date=given["joins"], phone=x.data.get("phone"), email=x.data.get("email"), designation=x.data.get("position"), department=(ctx.db.get(R, x.parent_id).data.get("department") if x.parent_id else None), notes=f"Joined from candidate {x.no}, offer {o.no}")
    for t in ("Collect documents", "Create the ERP login", "Hand over assets", "Introduce to the team", "Enter the pay details"):
        make(ctx, "onboarding", title=f"{t}: {x.title}", parent_id=e.id, due_on=given["joins"], user_id=ctx.uid)
    return {"open": f"/app/doc/employee/{e.id}"}


# ---------------------------------------------------------------- assets in people's hands
def asset_move(ctx, x, given, how):
    """Every hand-over stays on the asset: who had it, from when to when, and its state."""
    held = [dict(h) for h in x.data.get("held") or []]
    to, t = given.get("given_to"), date.today().isoformat()
    if how != "back" and to == x.user_id and x.status == "assigned":
        fail("This person already has it.")
    if held and not held[-1].get("until"):
        held[-1].update(until=t, back_as=given.get("condition") or "")
    elif x.user_id and x.status in ("assigned", "under_repair"):  # given before the list was kept
        held.append({"who": name_of(ctx, x.user_id), "since": "", "until": t, "back_as": given.get("condition") or "", "place": "", "by": ""})
    if how != "back":
        held.append({"who": name_of(ctx, to), "since": t, "until": None, "place": given.get("place") or "", "back_as": "", "by": ctx.user.name})
        notify(ctx, f"{x.title} was given to you", x.data.get("tag") or "", f"/app/doc/asset/{x.id}", users=[to])
    else:
        notify(ctx, f"{x.title} was taken back", given.get("condition") or "", f"/app/doc/asset/{x.id}", users=[x.user_id], perm="asset.edit")
    x.user_id = to if how != "back" else None
    x.data = {k: v for k, v in x.data.items() if k not in ("given_to", "condition")} | {"held": held}


def asset_fixed(ctx, x, given):
    """Back from repair to the person who had it, or to the store."""
    set_status(ctx, x, "assigned" if x.user_id else "active", (given.get("note") or "")[:500] or None)


# ---------------------------------------------------------------- loans and one-time pay items
def loan_pay(ctx, x, given):
    from .books import money_account, ref
    from .engine import post_once
    from .ledger import journal
    post_once(x)
    journal(ctx, ref(x), f"staff_loan:{x.id}", [("Employee advances", x.amount, 0, x.title), (money_account(ctx, given.get("account")), 0, x.amount, None)], f"Advance to {ctx.db.get(R, x.parent_id).title}", given["paid_on"])
    x.data = {**x.data, "left": float(x.amount)}


def loan_check(ctx, x):
    if D(str(x.data.get("monthly") or 0)) <= 0 or D(str(x.data["monthly"])) > x.amount:
        fail("The monthly recovery must be more than 0 and not above the advance.", fields={"monthly": "Check this."})
    x.title = f"Advance to {ctx.db.get(R, x.parent_id).title}"


def pay_item_check(ctx, x):
    x.title = f"{x.data.get('type', '').replace('_', ' ').capitalize()}: {ctx.db.get(R, x.parent_id).title}"


WEEK_OFF = {"": None, "none": (), "sunday": (6,), "saturday_sunday": (5, 6)}


def absent_days(ctx, e, a, b):
    """Working days with neither approved attendance nor approved leave. None when it cannot be known."""
    off = WEEK_OFF[ctx.setting("weekly_off")]
    if off is None or not e.user_id:
        return None
    a, b = max(a, e.on_date or a), min(b, date.today() - timedelta(days=1))
    seen = set(ctx.db.scalars(select(R.on_date).where(R.company_id == ctx.cid, R.kind == "attendance", R.user_id == e.user_id, R.status == "approved", R.on_date.between(a, b)))) | set(ctx.db.scalars(select(R.on_date).where(R.company_id == ctx.cid, R.kind == "holiday", R.status == "active", R.on_date.between(a, b), or_(R.data["optional"].astext.is_(None), R.data["optional"].astext != "true"))))
    away = find(ctx, "leave", R.status == "approved", R.user_id == e.user_id, R.on_date <= b, R.due_on >= a)
    days = [a + timedelta(days=i) for i in range((b - a).days + 1)]
    return sum(d.weekday() not in off and d not in seen and not any(l.on_date <= d <= l.due_on for l in away) for d in days)


# ---------------------------------------------------------------- what the regular check tells people
def remind(ctx):
    t = date.today()
    for x in find(ctx, "attendance", R.status == "pending", R.on_date.between(t - timedelta(days=7), t - timedelta(days=1)), limit=500):
        if x.data.get("in_at") and not x.data.get("out_at") and not x.data.get("fix_out"):
            notify(ctx, f"No out time on {x.on_date:%d %b}", "Ask for a correction with the time you left.", f"/app/doc/attendance/{x.id}", "warn", users=[x.user_id], dedupe=f"no-out:{x.id}")
    for x in find(ctx, "onboarding", R.status == "open", R.due_on < t, limit=200):
        notify(ctx, f"Not done yet: {x.title}", f"Due on {x.due_on:%d %b}", f"/app/doc/onboarding/{x.id}", "warn", users=[x.user_id], perm=None if x.user_id else "hr.edit", dedupe=f"joining:{x.id}")
    for x in find(ctx, "asset_care", R.status == "planned", R.due_on <= t + timedelta(days=7), limit=200):
        a = ctx.db.get(R, x.parent_id)
        notify(ctx, f"Maintenance due: {a.title}", f"{x.title}, {x.due_on:%d %b}", f"/app/doc/asset_care/{x.id}", "warn", perm="asset.edit", dedupe=f"care:{x.id}")
    for x in find(ctx, "asset", R.status.in_(("active", "assigned")), R.due_on.between(t, t + timedelta(days=30)), limit=200):
        notify(ctx, f"Insurance or warranty ends on {x.due_on:%d %b}: {x.title}", x.data.get("tag") or "", f"/app/doc/asset/{x.id}", "warn", perm="asset.edit", dedupe=f"asset-end:{x.id}:{x.due_on}")
    for x in find(ctx, "staff_doc", R.status == "active", R.due_on.between(t, t + timedelta(days=30)), limit=200):
        notify(ctx, f"Document ends on {x.due_on:%d %b}: {x.title}", "", f"/app/doc/staff_doc/{x.id}", "warn", perm="hr.edit", dedupe=f"staff-doc:{x.id}:{x.due_on}")
