"""D13, marketing and CRM: where leads come from, what became of them, calls and what needs a person.

Facebook, Instagram and WhatsApp send their events to /hooks/meta. That works only with the keys of the company's own Meta app.
Without them nothing is received and no channel is shown as connected. No calling service is connected: calls are written down by people."""
import hashlib
import hmac
import json
import logging
from datetime import date, datetime, timedelta

import httpx
from fastapi import APIRouter, Request, Response
from sqlalchemy import func, or_, select

from . import models as m
from .core import D, ZERO, col, fail, notify, now, r2, set_status
from .db import SessionLocal, settings
from .engine import R, find, make
from .mis import q

api = APIRouter()
log = logging.getLogger("erp")
MANAGE = "marketing.manage"
URGENCY = {"immediate": 0, "15_days": 15, "30_days": 30, "2_months": 60, "3_months": 90}
TRIES = 5


class Later(Exception):
    """The provider asks us to come back: too many requests, or it is not reachable."""
    def __init__(self, note, wait=None):
        super().__init__(note)
        self.wait = wait


class Expired(Exception):
    """The provider refuses our access."""


def priority_for(ctx, urgency):
    """How soon they need it decides the priority. The two limits are settings."""
    d = URGENCY.get((urgency or "").lower())
    return None if d is None else "high" if d <= int(ctx.setting("lead_high_days")) else "medium" if d <= int(ctx.setting("lead_medium_days")) else "low"


def only_theirs(ctx, *cols):
    """A telecaller works on the leads given to them, not on the whole list."""
    return [or_(*[c == ctx.uid for c in cols])] if ctx.role.key == "telecaller" else []


def may_see(ctx, lead):
    if ctx.role.key == "telecaller" and ctx.uid not in (lead.telecaller_id, lead.owner_id, lead.created_by):
        fail("Not found", 404)


# ---------------------------------------------------------------- what an enquiry carries, and where it belongs
def mapping(ctx, platform, ref):
    """The line that says which of our campaigns, products and places a form or campaign of the platform belongs to."""
    rows = find(ctx, "source_map", R.status == "active", R.data["platform"].astext == (platform or ""))
    return next((r for r in rows if r.data.get("ref") and str(r.data["ref"]).strip().lower() == str(ref or "").strip().lower()), None) or next((r for r in rows if not r.data.get("ref")), None)


def place(ctx, lead, platform, campaign):
    """Campaign, product, city and person from the mapping. Without a mapping the campaign counts when its name or ID is exactly the same."""
    g = mapping(ctx, platform, campaign)
    if g:
        lead.campaign_id = lead.campaign_id or g.parent_id
        lead.product_id = lead.product_id or g.product_id
        lead.city = lead.city or g.data.get("city")
        lead.owner_id = lead.owner_id or g.user_id
    if not lead.campaign_id and campaign:
        c = next((c for c in find(ctx, "campaign") if campaign.strip().lower() in (c.title.lower(), str(c.data.get("ref") or "").lower())), None)
        lead.campaign_id = c.id if c else None


def try_rule(ctx, x, given):
    """What the rules would do with an enquiry. Nothing is saved."""
    from .flows import assignee
    who = assignee(ctx, m.Lead(interest=given.get("interest"), city=given.get("city"), remarks=None))
    return {"message": f"This enquiry would go to {ctx.db.get(m.User, who).name}." if who else "No rule fits. The enquiry would wait in the list of leads without a salesperson."}


# ---------------------------------------------------------------- events from outside
def event(ctx, platform, ext, title, raw, connector=None, lead=None, status="received", error=None):
    """Every event is kept once, as it came. A repeat of the same ID returns None."""
    key = f"{platform}:{ext}"[:200]
    if ctx.db.scalar(select(R.id).where(R.company_id == ctx.cid, R.kind == "event", R.dedupe == key)):
        return None
    return make(ctx, "event", status=status, title=title[:200], platform=platform, ext=str(ext)[:120], parent_id=connector.id if connector else None, on_date=date.today(), lead=lead, error=error, dedupe_on=key, raw=raw)


def works(ctx, connector, ev):
    """Only a real event that went through makes a channel connected."""
    if connector:
        connector.data = {**connector.data, "last_event": now().isoformat(timespec="minutes"), "problem": None}
        if connector.status != "connected":
            set_status(ctx, connector, "connected", f"First event {ev.no} went through")


def graph(path):
    if not settings.meta_token:
        raise Expired("No access token is set for the Meta app.")
    try:
        r = httpx.get(f"https://graph.facebook.com/{settings.meta_version}/{path}", headers={"authorization": f"Bearer {settings.meta_token}"}, timeout=10)
    except httpx.HTTPError:
        raise Later("Meta could not be reached.") from None
    if r.status_code == 200:
        return r.json()
    try:
        e = r.json().get("error") or {}
    except ValueError:
        e = {}
    if e.get("code") in (190, 102) or r.status_code == 401:
        raise Expired("Meta refused the access token. It ended or was withdrawn.")
    if r.status_code == 429 or e.get("code") in (4, 17, 32, 613):
        wait = r.headers.get("retry-after", "")
        raise Later("Meta asked us to slow down.", int(wait) if wait.isdigit() else None)
    if r.status_code >= 500:
        raise Later("Meta had a fault.")
    raise ValueError(f"Meta answered {r.status_code}: {str(e.get('message') or '')[:200]}")


ASKED = {"full_name": "name", "name": "name", "phone_number": "phone", "phone": "phone", "email": "email", "city": "city", "product": "interest", "interest": "interest"}


def work(ctx, ev):
    """Turn one kept event into a lead."""
    from .flows import capture_lead, phone_of
    raw, plat = ev.data.get("raw") or {}, ev.data["platform"]
    if raw.get("leadgen_id"):
        d = graph(f"{raw['leadgen_id']}?fields=field_data,campaign_id,campaign_name,form_id")
        v, more = {}, []
        for f in d.get("field_data") or []:
            val = ", ".join(str(i) for i in f.get("values") or [])
            if k := ASKED.get(str(f.get("name", "")).lower()):
                v[k] = val[:300]
            elif val:
                more.append(f"{f.get('name')}: {val}")
        ref = next((r for r in (d.get("form_id") or raw.get("form_id"), d.get("campaign_id"), d.get("campaign_name")) if r and (g := mapping(ctx, plat, r)) and g.data.get("ref")), None) or d.get("campaign_name") or d.get("campaign_id")
        lead, new = capture_lead(ctx, v.pop("name", None) or f"{plat} enquiry", source=plat, campaign=ref, remarks="\n".join(more)[:2000] or None, external_id=str(raw["leadgen_id"]), **v)
    else:
        phone = "+" + str(raw["from"])
        tel = phone_of(phone)[-10:]
        k = ctx.db.scalar(select(m.Customer).where(m.Customer.company_id == ctx.cid, func.right(func.regexp_replace(m.Customer.phone, r"\D", "", "g"), 10) == tel).limit(1))
        if k:  # someone we already sell to: a task for their salesperson, not a new lead
            ctx.db.add(m.Activity(company_id=ctx.cid, kind="call", subject=f"WhatsApp from {k.name}", notes=str(raw.get("text") or "")[:2000], customer_id=k.id, owner_id=k.owner_id or ctx.uid, due_at=now() + timedelta(hours=4), status="open", priority="high"))
            return None
        lead, new = capture_lead(ctx, raw.get("name") or phone, phone, interest=str(raw.get("text") or "")[:300] or None, source=plat, external_id=str(raw.get("id")))
    return lead


def run_event(ctx, ev):
    """One try. Waits longer each time, and gives up after a few with a word to the people in charge."""
    c, tries = ctx.db.get(R, ev.parent_id) if ev.parent_id else None, int(ev.data.get("tries") or 0) + 1
    ev.data = {**ev.data, "tries": tries}
    try:
        with ctx.db.begin_nested():
            lead = work(ctx, ev)
        ev.data = {**ev.data, "lead": lead.no if lead else None, "error": None, "next_try": None}
        set_status(ctx, ev, "done")
        works(ctx, c, ev)
        return
    except Expired as e:
        note, state = str(e), "failed"
        if c and c.status != "failed":
            c.data = {**c.data, "problem": note}
            set_status(ctx, c, "failed", note)
            notify(ctx, f"{c.title} is not connected any more", note, f"/app/doc/connector/{c.id}", "bad", perm=MANAGE)
    except Later as e:
        note, state = str(e), "waiting" if tries < TRIES else "failed"
        ev.data = {**ev.data, "next_try": (now() + timedelta(seconds=e.wait or 60 * 4 ** (tries - 1))).isoformat()}
    except Exception as e:
        d = getattr(e, "detail", None)
        note, state = (d["message"] if isinstance(d, dict) else str(e) if isinstance(e, ValueError) else "This event could not be read."), "failed"
        log.warning("Event %s failed: %s", ev.no, type(e).__name__)
    ev.data = {**ev.data, "error": note[:300]}
    set_status(ctx, ev, state, note[:300])
    if state == "failed":
        notify(ctx, f"An enquiry from {ev.data['platform']} was not read", note[:300], f"/app/doc/event/{ev.id}", "bad", perm=MANAGE, dedupe=f"event:{ev.id}:{tries}")


@api.get("/hooks/meta", tags=["Channels"])
def meta_hello(request: Request):
    """Meta asks once, with the word that was agreed, whether this address is ours."""
    p = request.query_params
    if not settings.meta_verify or p.get("hub.mode") != "subscribe" or not hmac.compare_digest(p.get("hub.verify_token", "").encode(), settings.meta_verify.encode()):
        fail("Not allowed.", 403)
    return Response(p.get("hub.challenge", "")[:200], media_type="text/plain")


@api.post("/hooks/meta", tags=["Channels"])
async def meta_event(request: Request):
    """Facebook and Instagram lead forms, and WhatsApp messages. Unsigned or changed requests are refused."""
    from fastapi.concurrency import run_in_threadpool
    body = await request.body()
    good = settings.meta_secret and hmac.compare_digest("sha256=" + hmac.new(settings.meta_secret.encode(), body, hashlib.sha256).hexdigest(), request.headers.get("x-hub-signature-256", ""))
    if not good or len(body) > 1_000_000:
        fail("The signature is not valid.", 401)
    try:
        d = json.loads(body)
    except ValueError:
        fail("This is not readable.")
    return await run_in_threadpool(take, d)


def take(d):
    from .jobs import system_ctx
    todo = []
    for e in d.get("entry") or []:
        for c in e.get("changes") or []:
            v = c.get("value") or {}
            if c.get("field") == "leadgen" and v.get("leadgen_id"):
                todo.append((str(v.get("page_id") or e.get("id")), v["leadgen_id"], "Lead form", {k: v.get(k) for k in ("leadgen_id", "form_id", "ad_id", "page_id", "created_time")}))
            elif c.get("field") == "messages":
                names = {str(k.get("wa_id")): (k.get("profile") or {}).get("name") for k in v.get("contacts") or []}
                for g in v.get("messages") or []:
                    if g.get("id") and g.get("from"):
                        todo.append((str((v.get("metadata") or {}).get("phone_number_id")), g["id"], "WhatsApp message", {"id": g["id"], "from": g["from"], "name": names.get(str(g["from"])), "text": (g.get("text") or {}).get("body") or f"({g.get('type')})"}))
    kept = 0
    for account, ext, title, raw in todo:
        with SessionLocal() as db:
            c = db.scalar(select(R).where(R.kind == "connector", R.data["account_id"].astext == account).order_by(R.id).limit(1))
            ctx = c and system_ctx(db, db.get(m.Company, c.company_id))
            if not ctx:
                log.warning("A Meta event came for an account that no company has set up")
                continue
            ev = event(ctx, c.data["platform"], ext, title, raw, c)
            if not ev:
                continue
            db.commit()  # kept, whatever happens next
            run_event(ctx, ev)
            db.commit()
            kept += 1
    return {"kept": kept}


def retry(ctx, ev, _):
    ev.data = {**ev.data, "tries": 0}
    run_event(ctx, ev)
    return {"message": "It went through." if ev.status == "done" else ev.data.get("error")}


def reconnect(ctx, x, _):
    """After a new token was set: try the events that failed. The channel is connected when one goes through."""
    evs = find(ctx, "event", R.parent_id == x.id, R.status.in_(("failed", "waiting")), limit=50)
    evs or fail("There is no event to try with. Send a test lead from the platform; the channel is connected when it arrives.")
    for ev in evs:
        retry(ctx, ev, None)
    done = sum(e.status == "done" for e in evs)
    return {"message": f"{done} of {len(evs)} went through."}


def event_panel(ctx, x):
    r = x.data.get("raw") or {}
    return [dict(title="As it came", columns=[col("k", "Field"), col("v", "Value")], rows=[dict(id=i, k=k, v=str(v)[:500]) for i, (k, v) in enumerate(r.items()) if v not in (None, "")])] if r else []


def connector_panel(ctx, x):
    evs = find(ctx, "event", R.parent_id == x.id, limit=10)
    out = [dict(title="Latest events", columns=[col("no", "Event"), col("at", "Came", "datetime"), col("status", "Status", "status"), col("lead", "Lead"), col("error", "What went wrong")], rows=[dict(id=i, no=e.no, at=e.created_at, status=e.status, lead=e.data.get("lead"), error=e.data.get("error")) for i, e in enumerate(evs)])] if evs else []
    if x.data["platform"] in ("Facebook", "Instagram", "WhatsApp"):
        need = [("App secret", settings.meta_secret), ("Word for the first check", settings.meta_verify), ("Access token", settings.meta_token), ("Page or number ID on this record", x.data.get("account_id"))]
        out.insert(0, dict(title="What this channel needs", columns=[col("what", "Needed"), col("state", "State", "status")], rows=[dict(id=i, what=a, state="set" if b else "missing") for i, (a, b) in enumerate(need)]))
    return out


# ---------------------------------------------------------------- spend and calls
def spend_check(ctx, x):
    if x.data.get("document") and (o := next(iter(find(ctx, "spend", R.id != (x.id or 0), R.status != "cancelled", R.data["document"].astext == x.data["document"], limit=1)), None)):
        fail(f"Document {x.data['document']} is already entered as {o.no}.", 409)
    if o := next(iter(find(ctx, "spend", R.id != (x.id or 0), R.status != "cancelled", R.parent_id == x.parent_id, R.on_date == x.on_date, R.amount == x.amount, limit=1)), None):
        if not x.data.get("twice"):
            fail(f"{o.no} has the same campaign, day and amount. Tick Really a second one if it is.", 409)


def the_lead(ctx, x):
    if no := (x.data.get("lead") or "").strip():
        l = ctx.db.scalar(select(m.Lead).where(m.Lead.company_id == ctx.cid, m.Lead.no == no)) or fail("There is no lead with this number.", fields={"lead": "Check the number."})
        may_see(ctx, l)
        return l


def call_check(ctx, x):
    """Campaign calls keep to the campaign: running, inside its days, not more often than agreed, and with consent when it is an offer."""
    from .flows import may_message, phone_of
    l, k = the_lead(ctx, x), ctx.db.get(m.Customer, x.customer_id) if x.customer_id else None
    phone = x.data.get("phone") or (l.phone if l else None) or (k.phone if k else None)
    x.data = {**x.data, "phone": phone}
    l or k or phone or fail("Say who was called: a lead, a customer or a number.")
    x.user_id = x.user_id or ctx.uid
    if ctx.role.key == "telecaller" and x.user_id != ctx.uid:
        fail("You can write down your own calls only.", 403)
    c = ctx.db.get(R, x.parent_id) if x.parent_id else None
    if c:
        if c.status != "running" or (c.due_on and c.due_on < x.on_date) or (c.on_date and c.on_date > x.on_date):
            fail("This call campaign is not running on that day.")
        most = int(c.data.get("tries") or 0)
        if most and phone and sum(phone_of(o.data.get("phone")) == phone_of(phone) for o in find(ctx, "call", R.parent_id == c.id)) >= most:
            fail(f"This number was already called {most} time(s) in this campaign.")
        if k and c.data["purpose"] in ("offer", "survey") and (why := may_message(ctx, k.id, phone, "call")):
            fail(why)


NEXT = {"interested": "Follow up", "call_back": "Call back", "follow_up": "Follow up", "quotation_requested": "Prepare a quotation", "no_answer": "Call again", "busy": "Call again"}


def call_done(ctx, x):
    """What was said becomes work in the CRM. A promise is a reminder, never a receipt."""
    from .flows import call_done as basics
    basics(ctx, x)
    l, say = the_lead(ctx, x), x.data["outcome"]
    owner = (l.owner_id if l else None) or x.user_id or ctx.uid
    if l:
        ctx.db.add(m.Activity(company_id=ctx.cid, kind="call", subject=f"Call: {say.replace('_', ' ')}", notes=x.data.get("notes"), outcome=say.replace("_", " "), lead_id=l.id, owner_id=x.user_id, done_at=now(), status="done"))
        spoke = say not in ("no_answer", "busy", "wrong_number")
        if spoke and not l.first_contact_at:
            l.first_contact_at = now()
        if spoke and l.status in ("new", "assigned"):
            set_status(ctx, l, "contacted", x.no)
        if say == "qualified" and l.status == "contacted":
            set_status(ctx, l, "qualified", x.no)
    if (say in NEXT and x.data.get("again_on")) or say == "quotation_requested":
        d = date.fromisoformat(x.data["again_on"]) if x.data.get("again_on") else date.today() + timedelta(days=1)
        ctx.db.add(m.Activity(company_id=ctx.cid, kind="call", subject=f"{NEXT[say]}: {l.name if l else ctx.db.get(m.Customer, x.customer_id).name if x.customer_id else x.data['phone']}", notes=x.data.get("notes"), lead_id=l.id if l else None, customer_id=x.customer_id, owner_id=owner, due_at=datetime.combine(d, datetime.min.time().replace(hour=10)).astimezone(), status="open"))
        if l:
            l.next_followup_on = d
        x.data = {**x.data, "followed": True}
    if say in ("escalate", "complaint"):
        e = make(ctx, "escalation", title=("Complaint" if say == "complaint" else "Needs a person") + f": {l.name if l else ctx.db.get(m.Customer, x.customer_id).name if x.customer_id else x.data['phone']}", lead=l.no if l else None, customer_id=x.customer_id, parent_id=x.id, on_date=date.today(), about=x.data.get("notes"), user_id=l.owner_id if l else None)
        x.data = {**x.data, "escalation": e.no}
        notify(ctx, e.title, (x.data.get("notes") or "")[:300], f"/app/doc/escalation/{e.id}", "warn", users=[e.user_id], perm=MANAGE)


def take_on(ctx, x, given):
    x.user_id = given["who"]
    x.data = {k: v for k, v in x.data.items() if k != "who"}
    notify(ctx, f"For you: {x.title}", (x.data.get("about") or "")[:300], f"/app/doc/escalation/{x.id}", "warn", users=[x.user_id])


def remind(ctx):
    t = now()
    for ev in find(ctx, "event", R.status == "waiting", limit=50):
        if (ev.data.get("next_try") or "") <= t.isoformat():
            run_event(ctx, ev)
    for c in find(ctx, "connector", R.due_on <= date.today() + timedelta(days=7), R.status.in_(("connected", "by_file"))):
        notify(ctx, f"Access of {c.title} ends on {c.due_on:%d %b}", "", f"/app/doc/connector/{c.id}", "warn", perm=MANAGE, dedupe=f"token:{c.id}:{c.due_on}")
    for e in find(ctx, "escalation", R.status.in_(("open", "in_progress")), R.on_date < date.today() - timedelta(days=1)):
        notify(ctx, f"Still open: {e.title}", "", f"/app/doc/escalation/{e.id}", "warn", users=[e.user_id], perm=None if e.user_id else MANAGE, dedupe=f"esc:{e.id}:{date.today()}")


# ---------------------------------------------------------------- from the lead to the money
# An order counts for a lead when it came from a quotation of the lead's deal. An order without a quotation counts only when
# the customer was first made from this lead. Each order counts once.
FLOW = """ord as (select distinct on (o.id) o.id, l.id lead, o.total from leads l join sales_orders o on o.company_id=:cid and o.status not in ('draft','cancelled','rejected') and (exists (select 1 from quotations z join opportunities p on p.id=z.opportunity_id where z.id=o.quotation_id and p.lead_id=l.id)
    or (o.quotation_id is null and o.customer_id=l.customer_id and o.order_on>=l.converted_at::date and exists (select 1 from customers k where k.id=l.customer_id and k.created_at>=l.created_at))) where l.company_id=:cid order by o.id, l.id desc),
  inv as (select ord.lead, i.id, i.total, i.credited, coalesce((select sum(al.amount) from receipt_allocations al join receipts r on r.id=al.receipt_id where al.invoice_id=i.id and r.status='posted'),0) got from ord join sales_invoices i on i.order_id=ord.id and i.kind='goods'),
  flow as (select l.id, l.no, l.name, l.campaign_id, l.source_id, l.owner_id, l.created_at::date as day, l.status, (l.status in ('qualified','proposal','negotiation','won') or l.converted_at is not null or exists (select 1 from status_history h where h.doc_type='lead' and h.doc_id=l.id and h.to_status in ('qualified','proposal','negotiation','won')))::int qual,
    exists (select 1 from quotations z join opportunities p on p.id=z.opportunity_id where p.lead_id=l.id and z.status not in ('draft','rejected'))::int quoted, (select count(*) from ord where lead=l.id) orders, coalesce((select sum(total) from ord where lead=l.id),0) ordered,
    (select count(*) from inv where lead=l.id) bills, coalesce((select sum(total-credited) from inv where lead=l.id),0) billed, coalesce((select sum(got) from inv where lead=l.id),0) got from leads l where l.company_id=:cid and l.created_at::date between :a and :b)"""


def margins(ctx, a, b):
    """Margin of each lead's invoices, before tax, from the same figures as the performance reports."""
    from .perf import MARGIN, SOLD
    return {r["lead"]: r["v"] for r in q(ctx, f"with {SOLD.replace(':a and :b', chr(39) + '2000-01-01' + chr(39) + ' and current_date')}, {FLOW} select inv.lead, {MARGIN} v from inv join sold s on s.inv=inv.id group by 1", a=a, b=b)}


def attribution(ctx, a, b, f):
    pick = "".join(f" and {k}={int(v)}" for k, v in f.items() if k in ("campaign_id", "source_id"))
    rows, gain, by = q(ctx, f"with {FLOW} select * from flow where true{pick}", a=a, b=b), margins(ctx, a, b), {}
    names = {c.id: c for c in find(ctx, "campaign")}
    spent = {r["id"]: r["v"] for r in q(ctx, "select parent_id id, sum(amount) v from records where company_id=:cid and kind='spend' and status='approved' and on_date between :a and :b group by 1", a=a, b=b)}
    ids = {r["campaign_id"] for r in rows} | ({i for i in spent} if not f.get("source_id") else set())
    if f.get("campaign_id"):
        ids &= {f["campaign_id"]}
    basis = ctx.setting("roi_basis")
    for i in ids:
        L = [r for r in rows if r["campaign_id"] == i]
        s = lambda k: sum((r[k] for r in L), 0)
        g, cost, n = sum((gain.get(r["id"], ZERO) for r in L), ZERO), spent.get(i), len(L)
        back = {"collected": s("got"), "invoiced": s("billed"), "margin": g}.get(basis)
        by[i] = dict(id=i, name=names[i].title if i in names else "No campaign", channel=names[i].data.get("channel") if i in names else None, leads=n, qual=s("qual"), quoted=s("quoted"), won=sum(r["orders"] > 0 for r in L), ordered=s("ordered"), billed=s("billed"), got=s("got"), margin=g, spent=cost, each=r2(D(cost) / n) if cost and n else None,
                     qrate=round(s("qual") / n * 100, 1) if n else None, orate=round(sum(r["orders"] > 0 for r in L) / n * 100, 1) if n else None, roi=round(float((D(back) - D(cost)) / D(cost) * 100), 1) if cost and back is not None else None, link=f"/app/marketing/leads?campaign_id={i}" if i else "/app/marketing/leads")
    return sorted(by.values(), key=lambda r: (r["id"] is None, -r["leads"]))


def options(ctx):
    S = m.LeadSource
    return [dict(key="campaign_id", label="Campaign", options=[dict(value=c.id, label=c.title) for c in find(ctx, "campaign")]), dict(key="source_id", label="Channel", options=[dict(value=i, label=n) for i, n in ctx.db.execute(select(S.id, S.name).where(S.company_id == ctx.cid).order_by(S.name))])]


def board(ctx, a, b, f):
    from .boards_api import NAME, STATE, TITLE, WHO, bars, latest, rec, table, tally
    from .dash_api import kpi
    boss, L, M = ctx.can(MANAGE), "/app/marketing/leads", "/app/m"
    pick = "".join(f" and l.{k}={int(v)}" for k, v in f.items())
    own = "" if boss else f" and {ctx.uid} in (l.telecaller_id, l.owner_id, l.created_by)"
    n = q(ctx, f"""select count(*) filter (where d) n, count(*) filter (where d and l.status in ('new','assigned')) fresh, count(*) filter (where d and (l.status in ('qualified','proposal','negotiation','won') or l.converted_at is not null)) qual, count(*) filter (where l.owner_id is null and l.status not in ('won','lost')) nobody, count(*) filter (where l.priority='high' and l.first_contact_at is null and l.status in ('new','assigned')) hot,
        count(*) filter (where l.next_followup_on<current_date and l.status not in ('won','lost')) late, count(*) filter (where l.status not in ('won','lost') and exists (select 1 from leads z where z.company_id=:cid and z.id<>l.id and z.status not in ('won','lost') and ((z.phone is not null and right(regexp_replace(z.phone,'\\D','','g'),10)=right(regexp_replace(l.phone,'\\D','','g'),10)) or lower(z.email)=lower(l.email)))) twins
        from (select l.*, l.created_at::date between :a and :b d from leads l where l.company_id=:cid{pick}{own}) l""", a=a, b=b)[0]
    mine = "" if boss else f" and r.user_id={ctx.uid}"
    calls = lambda more="true": rec(ctx, "call", f"r.on_date between :a and :b and {more}{mine}", a=a, b=b)
    quiet = "r.data->>'outcome' in ('no_answer','busy','wrong_number')"
    K = [kpi("leads", "Leads in the period", n["n"], L, "user-plus"), kpi("fresh", "Not contacted yet", n["fresh"], f"{L}?status=new,assigned", "sparkles"), kpi("qual", "Qualified", n["qual"], f"{L}?status=qualified,proposal,negotiation,won", "badge-check"), kpi("hot", "High priority, waiting", n["hot"], f"{L}?status=new,assigned&priority=high", "alarm-clock", tone="bad" if n["hot"] else None), kpi("late", "Follow-ups overdue", n["late"], f"{L}?late=1", "calendar-x", tone="warn" if n["late"] else None),
         kpi("calls", "Calls made", calls(), f"{M}/call", "phone"), kpi("spoke", "Reached", calls(f"not {quiet}"), "/app/reports?key=call_outcomes", "phone-call"), kpi("missed", "Not reached", calls(quiet), "/app/reports?key=call_outcomes", "phone-off"), kpi("cqual", "Qualified by calls", calls("r.data->>'outcome'='qualified'"), "/app/reports?key=call_outcomes", "user-check"), kpi("prom", "Promises to pay", calls("r.data->>'promise_on' is not null"), "/app/reports?key=promise_calls", "handshake"),
         kpi("next", "Follow-ups from calls", calls("(r.data->>'followed')::boolean"), "/app/sales/followups", "calendar-clock"), kpi("esc", "Escalations open", rec(ctx, "escalation", f"r.status in ('open','in_progress'){mine}"), f"{M}/escalation?status=open,in_progress", "siren")]
    P = [latest(ctx, "escalation", "Escalations", [TITLE, WHO, "day|Since|date|r.on_date", STATE], f"r.status in ('open','in_progress'){mine}", "r.on_date"), bars("Calls by outcome", tally(ctx, "call", "initcap(replace(r.data->>'outcome','_',' '))", f"r.on_date between :a and :b{mine}", a=a, b=b), f"{M}/call"),
         table("Newest leads", ["name|Name|text", "source|Channel|text", "owner|Salesperson|person", "priority|Priority|status", "status|Status|status"], [r | {"link": f"/app/sales/leads/{r['id']}"} for r in q(ctx, f"select l.id, l.name, s.name source, u.name owner, l.priority, l.status from leads l left join lead_sources s on s.id=l.source_id left join users u on u.id=l.owner_id where l.company_id=:cid{pick}{own} order by l.id desc limit 10")], L)]
    if boss:
        spent = rec(ctx, "spend", "r.status='approved' and r.on_date between :a and :b" + (f" and r.parent_id={int(f['campaign_id'])}" if f.get("campaign_id") else ""), "sum(r.amount)", a=a, b=b)
        K[3:3] = [kpi("none", "Without a salesperson", n["nobody"], f"{L}?unassigned=1", "user-x", tone="warn" if n["nobody"] else None), kpi("twins", "Possible duplicates", n["twins"], f"{L}?twins=1", "copy")]
        K += [kpi("spent", "Spent", spent, f"{M}/spend", "coins", "money"), kpi("run", "Campaigns running", rec(ctx, "campaign", "r.status='running'"), f"{M}/campaign?status=running", "megaphone"), kpi("broken", "Events that failed", rec(ctx, "event", "r.status='failed'"), f"{M}/event?status=failed", "triangle-alert"), kpi("msg", "Messages to send", rec(ctx, "message", "r.status='queued'"), f"{M}/message?status=queued", "message-circle"),
              kpi("market", "Marketplace orders to ship", rec(ctx, "market_order", "r.status in ('on_hold','ready')"), f"{M}/market_order?status=on_hold,ready", "store"), kpi("voice", "Orders by voice or message", rec(ctx, "voice_order", "r.status in ('needs_review','draft')"), f"{M}/voice_order", "mic")]
        chans = q(ctx, "select r.id, r.title, r.data->>'platform' plat, r.status, r.data->>'last_event' last, r.due_on ends, (select count(*) from records e where e.kind='event' and e.parent_id=r.id and e.status='failed') bad, r.data->>'problem' problem from records r where r.company_id=:cid and r.kind='connector' order by r.id")
        P = [table("From the lead to the money", ["name|Campaign|text", "leads|Leads|qty", "qual|Qualified|qty", "quoted|Quoted|qty", "won|Ordered|qty", "billed|Invoiced|money", "got|Collected|money", "margin|Margin|money", "spent|Spent|money", "each|Cost of a lead|money", *(["roi|Return|pct"] if ctx.setting("roi_basis") else [])], attribution(ctx, a, b, f), "/app/reports?key=campaign_flow", True),
             table("Channels", ["title|Channel|text", "plat|Platform|text", "status|Status|status", "last|Last event|datetime", "ends|Access ends|date", "bad|Failed|qty", "problem|What is wrong|text"], [c | {"link": f"/app/doc/connector/{c['id']}"} for c in chans], f"{M}/connector", True),
             bars("Leads by channel", q(ctx, f"select coalesce(s.name,'Not set') as label, count(*) as value from leads l left join lead_sources s on s.id=l.source_id where l.company_id=:cid and l.created_at::date between :a and :b{pick} group by 1 order by 2 desc limit 10", a=a, b=b), "/app/reports?key=lead_source"),
             table("Who works on what", ["name|Person|person", "open|Open leads|qty", "hot|High priority|qty", "late|Overdue|qty", "calls|Calls|qty"], q(ctx, f"select u.name, count(l.id) as open, count(l.id) filter (where l.priority='high') hot, count(l.id) filter (where l.next_followup_on<current_date) late, (select count(*) from records r where r.company_id=:cid and r.kind='call' and r.user_id=u.id and r.on_date between :a and :b) calls from users u join leads l on u.id in (l.owner_id,l.telecaller_id) where l.company_id=:cid and l.status not in ('won','lost'){pick} group by u.id, u.name order by 2 desc limit 12", a=a, b=b), "/app/reports?key=lead_load"),
             *P, bars("Messages by status", tally(ctx, "message", "initcap(r.status)"), f"{M}/message"), latest(ctx, "voice_order", "Voice and message orders", [NAME, "how|Came by|status|r.data->>'channel'", STATE], "r.status in ('needs_review','draft','confirmed')"), bars("Marketplace sales", tally(ctx, "market_order", "r.data->>'marketplace'", "r.status in ('shipped','settled') and r.on_date between :a and :b", "sum(r.amount)", a=a, b=b), f"{M}/market_order", "money")]
    return K, P
