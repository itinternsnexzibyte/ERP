"""What the steps of the operations registers do: production, service, assets on loan, marketing, prices and inter-company trade."""
import re
import secrets
from dataclasses import replace
from datetime import date, timedelta
from urllib.parse import quote

from sqlalchemy import func, or_, select

from . import models as m, stock
from .books import AR, INTERCO, customer, make_bill, ref
from .core import D, ZERO, col, digest, emit, fail, notify, now, r2, r3, set_status
from .engine import R, find, make, post_once
from .ledger import ADJ, IN_TAX, INV, OUT_TAX, SALES, journal


def add(x, **kw):
    x.data = {**x.data, **{k: float(v) if hasattr(v, "quantize") else v for k, v in kw.items()}}


def pname(ctx, id):
    return ctx.db.scalar(select(m.Product.name).where(m.Product.id == id)) or ""


# ---------------------------------------------------------------- service and warranty
def warranty_end(ctx, x):
    if not x.due_on and x.on_date:
        r = next(iter(find(ctx, "warranty_rule", R.product_id == x.product_id, R.status == "active", limit=1)), None) or fail("Give the end date, or set the months of warranty for this product first.")
        x.due_on = months(x.on_date, int(r.data["months"]))


def months(d, n):
    y, mo = d.year + (d.month - 1 + n) // 12, (d.month - 1 + n) % 12 + 1
    for day in (d.day, 30, 29, 28):
        try:
            return date(y, mo, day)
        except ValueError:
            pass


def amc_start(ctx, x, _):
    n, span = int(x.data.get("visits") or 0), (x.due_on - x.on_date).days
    for i in range(n):
        make(ctx, "amc_visit", title=f"{x.title}: visit {i + 1} of {n}", customer_id=x.customer_id, parent_id=x.id, due_on=x.on_date + timedelta(days=int(span * (i + 1) / n)), user_id=x.user_id)


def amc_bill(ctx, x, _):
    if x.invoice_id:
        fail("This contract was already billed.")
    x.invoice_id = make_bill(ctx, customer(ctx, x), x.amount, x.data.get("tax_rate") or 0, f"Maintenance contract {x.no}: {x.title}").id


def amc_renew(ctx, x, given):
    n = make(ctx, "amc", title=x.title, customer_id=x.customer_id, on_date=x.due_on + timedelta(days=1), due_on=months(x.due_on, 12), amount=given.get("amount") or x.amount, user_id=x.user_id, visits=x.data.get("visits"), covers=x.data.get("covers"), tax_rate=x.data.get("tax_rate"))
    return {"open": f"/app/doc/amc/{n.id}"}


# ---------------------------------------------------------------- marketing and messages
def phone_of(p):
    n = re.sub(r"\D", "", p or "")
    return "91" + n[-10:] if len(n) in (10, 11) else n


def may_message(ctx, customer_id, phone, channel="whatsapp"):
    """Consent is needed before a message, and a do-not-contact number is never used."""
    if any(phone_of(x.data["phone"]) == phone_of(phone) for x in find(ctx, "dnc", R.status == "active")):
        return "This number is on the do-not-contact list."
    c = next(iter(find(ctx, "consent", R.customer_id == customer_id, R.data["channel"].astext == channel, limit=1)), None) if customer_id else None
    return None if c and c.status == "active" else "The customer has not agreed to these messages yet. Record their consent first."


def fill_text(ctx, text, k=None, **more):
    from .ledger import credit_state
    s = credit_state(ctx, k) if k else {}
    v = {"customer": k.name if k else "", "company": ctx.company.name, "outstanding": f"{s.get('outstanding') or 0:,.2f}", "overdue": f"{s.get('overdue') or 0:,.2f}", "date": f"{date.today():%d %b %Y}", **more}
    return re.sub(r"\{(\w+)\}", lambda g: str(v.get(g[1], g[0])), text or "")


def message_new(ctx, x):
    k = ctx.db.get(m.Customer, x.customer_id) if x.customer_id else None
    t = ctx.db.get(R, int(x.data["template"])) if x.data.get("template") else None
    if t and t.status != "approved":
        fail("This template is not approved yet.")
    phone = x.data.get("phone") or (k.phone if k else None) or fail("There is no phone number.")
    add(x, phone=phone, body=x.data.get("body") or fill_text(ctx, t.data["body"] if t else fail("Write a message or choose a template."), k))
    if why := may_message(ctx, x.customer_id, phone):
        add(x, problem=why)
        set_status(ctx, x, "blocked", why)


def tell(ctx, event, k, no, amount, change, reason=""):
    """After a posting, prepare the customer's WhatsApp message from the approved template. A person still sends it.
    Without a template, a phone or the customer's consent nothing is prepared, and the posting itself is never held up."""
    from .ledger import credit_state
    t = next(iter(find(ctx, "template", R.status == "approved", R.data["event"].astext == event, limit=1)), None)
    if not t or not k.phone or may_message(ctx, k.id, k.phone):
        return
    before = credit_state(ctx, k)["outstanding"] - change
    make(ctx, "message", customer_id=k.id, template=t.id, body=fill_text(ctx, t.data["body"], k, number=no, amount=f"{amount:,.2f}", previous=f"{before:,.2f}", reason=reason or ""))


def message_retry(ctx, x, _):
    if why := may_message(ctx, x.customer_id, x.data["phone"]):
        fail(why)
    x.data = {k: v for k, v in x.data.items() if k != "problem"}


def message_open(ctx, x, _):
    """No provider is connected, so a person sends it: this opens WhatsApp with the text filled in."""
    return {"open_url": f"https://wa.me/{phone_of(x.data['phone'])}?text={quote(x.data['body'])}"}


def call_done(ctx, x):
    if any(phone_of(d.data["phone"]) == phone_of(x.data.get("phone")) for d in find(ctx, "dnc", R.status == "active")) and x.data.get("phone"):
        fail("This number is on the do-not-contact list.")
    if x.data.get("outcome") == "do_not_call" and x.data.get("phone"):
        make(ctx, "dnc", phone=x.data["phone"], reason="Asked not to be called")
    if x.data.get("promise_on") and x.customer_id:
        k = customer(ctx, x)
        ctx.db.add(m.CollectionFollowup(company_id=ctx.cid, customer_id=k.id, owner_id=k.owner_id or ctx.uid, channel="call", notes=(x.data.get("notes") or "Promised on a call")[:500], promise_on=date.fromisoformat(x.data["promise_on"]), promise_amount=r2(x.data.get("promise_amount")) or None, status="open"))


def capture_lead(ctx, name, phone=None, email=None, city=None, interest=None, source="Website", campaign=None, remarks=None, external_id=None, urgency=None, gstin=None):
    """One lead per phone, e-mail or GSTIN while it is still open. Returns (lead, whether it is new)."""
    L = m.Lead
    from .crm import place, priority_for
    same = [t for t in (func.right(func.regexp_replace(L.phone, r"\D", "", "g"), 10) == phone_of(phone)[-10:] if len(phone_of(phone)) >= 7 else None, func.lower(L.email) == email.lower() if email else None, L.gstin == gstin if gstin else None) if t is not None] or fail("A phone number or an e-mail address is needed.")
    old = ctx.db.scalar(select(L).where(L.company_id == ctx.cid, L.status.not_in(("won", "lost")), or_(*same)).limit(1))
    if old:
        old.remarks = f"{old.remarks or ''}\n{date.today():%d %b}: asked again through {source}. {remarks or interest or ''}".strip()
        return old, False
    from .core import next_no
    S = m.LeadSource
    s = ctx.db.scalar(select(S).where(S.company_id == ctx.cid, func.lower(S.name) == source.lower())) or S(company_id=ctx.cid, name=source[:80])
    ctx.db.add(s)
    ctx.db.flush()
    x = L(company_id=ctx.cid, no=next_no(ctx, "LD"), name=name[:200], phone=phone, email=email, gstin=gstin, city=city, interest=(interest or "")[:300] or None, source_id=s.id, status="new", urgency=urgency, priority=priority_for(ctx, urgency) or "medium", expected_value=ZERO, external_id=external_id, remarks=" ".join(filter(None, (remarks, f"Campaign: {campaign}" if campaign else None))) or None)
    place(ctx, x, source, campaign)
    x.owner_id = x.owner_id or assignee(ctx, x)
    ctx.db.add(x)
    ctx.db.flush()
    set_status(ctx, x, "assigned" if x.owner_id else "new")
    notify(ctx, f"New lead: {x.name}", x.interest or source, f"/app/sales/leads/{x.id}", users=[x.owner_id], perm=None if x.owner_id else "lead.assign")
    return x, True


def assignee(ctx, lead):
    """First matching rule wins. Several people on a rule take turns by who has the fewest open leads."""
    text = f"{lead.interest or ''} {lead.remarks or ''}".lower()
    G, S = m.ProductCategory, m.LeadSource
    segment = ctx.db.scalar(select(G.name).join(m.Product, m.Product.category_id == G.id).where(m.Product.id == lead.product_id)) if lead.product_id else None
    source = (ctx.db.scalar(select(S.name).where(S.id == lead.source_id)) or "").lower() if lead.source_id else ""
    for r in find(ctx, "assignment_rule", R.status == "active", order=R.qty):
        d = r.data
        if (d.get("word") and not any(w.strip().lower() in text for w in d["word"].split(",") if w.strip())) or (d.get("city") and d["city"].lower() != (lead.city or "").lower()):
            continue
        if (r.product_id and r.product_id != lead.product_id) or (d.get("segment") and d["segment"] != segment) or (d.get("source") and d["source"].lower() != source):
            continue
        ids = [i for i in (r.user_id, d.get("second"), d.get("third")) if i]
        load = dict(ctx.db.execute(select(m.Lead.owner_id, func.count()).where(m.Lead.company_id == ctx.cid, m.Lead.owner_id.in_(ids), m.Lead.status.not_in(("won", "lost"))).group_by(m.Lead.owner_id)).all())
        return min(ids, key=lambda i: load.get(i, 0)) if ids else None
    return None


def read_order(ctx, x):
    """Turn what was said into product lines. Anything unclear stays empty for a person to fill in."""
    if x.data.get("lines"):
        return
    names = {a.title.lower(): a.product_id for a in find(ctx, "alias", R.status == "active")}
    out = []
    for part in re.split(r"[\n,;]|\band\b", x.data.get("said") or ""):
        g = re.search(r"\d+(?:\.\d+)?", part)
        words = re.sub(r"\d+(?:\.\d+)?|\b(nos|numbers|pieces|pcs|metres|meters|mtr|of|send|need|please|i|want)\b", " ", part.lower())
        words = " ".join(words.split())
        if not words:
            continue
        pid = names.get(words)
        if not pid:
            P = m.Product
            hits = ctx.db.scalars(select(P.id).where(P.active, or_(func.lower(P.sku) == words, func.lower(P.barcode) == words, P.name.ilike("%" + "%".join(re.sub(r"[%_\\]", "", w) for w in words.split()) + "%"))).limit(2)).all()
            pid = hits[0] if len(hits) == 1 else None
        out.append(dict(said=part.strip()[:200], product_id=pid, qty=float(g[0]) if g else None))
    add(x, lines=out)
    if not out or any(not l["product_id"] or not l["qty"] for l in out):
        set_status(ctx, x, "needs_review", "Some words could not be matched")


def voice_ready(ctx, x):
    ls = x.data.get("lines") or []
    if not x.customer_id or not ls or any(not l.get("product_id") or not l.get("qty") for l in ls):
        fail("Choose the customer, and a product and quantity on every line, first.")
    return True


def voice_to_order(ctx, x, given):
    """Only after the customer has confirmed does a draft sales order exist. It still goes through the normal checks."""
    voice_ready(ctx, x)
    from .sales_api import OrderIn, create_order
    o = create_order(OrderIn(customer_id=x.customer_id, warehouse_id=x.warehouse_id or fail("Choose the warehouse first."), notes=f"From {x.no}, confirmed by {given['confirmed_by']}", items=[dict(product_id=l["product_id"], qty=l["qty"]) for l in x.data["lines"]]), ctx)
    add(x, order=o["no"])
    return {"open": f"/app/doc/order/{o['id']}"}


def market_new(ctx, x):
    """A marketplace order waits until every listing on it is linked to one of our products."""
    link = next(iter(find(ctx, "sku_map", R.data["listing"].astext == x.data["listing"], R.data["marketplace"].astext == x.data["marketplace"], R.status == "active", limit=1)), None)
    if link:
        x.product_id = link.product_id
        set_status(ctx, x, "ready")


def market_ship(ctx, x, _):
    """Stock leaves for a marketplace order; the sale is booked to the marketplace account."""
    post_once(x)
    a = next(iter(find(ctx, "market_account", R.data["marketplace"].astext == x.data["marketplace"], R.status == "active", limit=1)), None) or fail("Add the account of this marketplace first.")
    P = ctx.db.get(m.Product, x.product_id)
    cost = stock.move(ctx, warehouse_id=a.warehouse_id, product_id=x.product_id, qty=-x.qty, kind="marketplace", ref=ref(x), key=f"market:{x.id}")
    rate = P.tax_rate
    net = r2(x.amount / (1 + rate / 100))
    journal(ctx, ref(x), f"market:{x.id}", [(AR, x.amount, 0, a.title), (SALES, 0, net, None), (OUT_TAX, 0, x.amount - net, None), ("Cost of goods sold", cost, 0, None), (INV, 0, cost, None)], f"{a.title} order {x.data['order_id']}")
    add(x, cost_amount=cost)


def market_back(ctx, x, given):
    o = next(iter(find(ctx, "market_order", R.data["order_id"].astext == x.data["order_id"], R.status.in_(("shipped", "settled")), limit=1)), None) or fail("There is no shipped marketplace order with this number.")
    post_once(x)
    a = next(iter(find(ctx, "market_account", R.data["marketplace"].astext == o.data["marketplace"], limit=1)))
    q = x.qty or o.qty
    if q > o.qty:
        fail("More came back than was sent.")
    part, rate = q / o.qty, ctx.db.get(m.Product, o.product_id).tax_rate
    total, cost = r2(o.amount * part), r2(D(str(o.data["cost_amount"])) * part)
    net = r2(total / (1 + rate / 100))
    rows = [("Sales returns", net, 0, None), (OUT_TAX, total - net, 0, None), (AR, 0, total, a.title)]
    if given.get("good"):
        v = stock.move(ctx, warehouse_id=a.warehouse_id, product_id=o.product_id, qty=q, kind="market_return", ref=ref(x), key=f"market:{x.id}", unit_cost=cost / q)
        rows += [(INV, v, 0, None), ("Cost of goods sold", 0, v, None)]
    journal(ctx, ref(x), f"market:{x.id}", rows, f"{a.title} return {x.data['order_id']}")
    x.parent_id, x.product_id = o.id, o.product_id


def market_settle(ctx, x, _):
    from .books import FEES, money_account
    post_once(x)
    a = ctx.db.get(R, int(x.data["account_id"]))
    fee, gst, tcs = r2(x.data.get("fees")), r2(x.data.get("fee_gst")), r2(x.data.get("tcs"))
    journal(ctx, ref(x), f"market_settle:{x.id}", [(money_account(ctx, x.data.get("paid_into")), x.amount, 0, None), (FEES, fee, 0, a.title), (IN_TAX, gst, 0, None), ("TDS receivable", tcs, 0, a.title), (AR, 0, x.amount + fee + gst + tcs, a.title)], f"{a.title} settlement", x.on_date)


# ---------------------------------------------------------------- prices
def price_check(ctx, x, _=None):
    """Compare a price list with today's prices before anything changes."""
    seen, out = set(), []
    field = {"sales": "list_price", "purchase": "standard_cost"}[x.data.get("price") or "sales"]
    P = {p.sku.upper(): p for p in ctx.db.scalars(select(m.Product).where(func.upper(m.Product.sku).in_([str(l.get("sku") or "").strip().upper() for l in x.data.get("lines") or []])))}
    for l in x.data.get("lines") or []:
        sku = str(l.get("sku") or "").strip().upper()
        p, rate = P.get(sku), l.get("rate")
        old = float(getattr(p, field)) if p else None
        state = "invalid" if not p or not p.active or not rate or rate <= 0 or sku in seen else "new" if not old else "unchanged" if abs(old - rate) < 0.005 else "changed"
        why = "" if state != "invalid" else "No such product" if not p else "Product is switched off" if not p.active else "Listed twice" if sku in seen else "The rate must be more than zero"
        seen.add(sku)
        out.append({"sku": l.get("sku"), "rate": rate, "name": p.name if p else None, "old_rate": old, "change_pct": round((rate - old) / old * 100, 2) if old and rate else None, "result": state, "problem": why})
    x.data = {**x.data, "lines": out, **{f"{k}_rows": sum(o["result"] == k for o in out) for k in ("new", "changed", "unchanged", "invalid")}}
    if not out:
        fail("Add at least one price.")


def price_ready(ctx, x):
    if x.data.get("invalid_rows"):
        fail("Correct or remove the invalid rows first.")
    if not (x.data.get("new_rows") or x.data.get("changed_rows")):
        fail("No price would change.")
    return True


def price_approved(ctx, x, _):
    if x.on_date <= date.today():
        price_apply(ctx, x)


def price_apply(ctx, x, back=False):
    field = {"sales": "list_price", "purchase": "standard_cost"}[x.data.get("price") or "sales"]
    P = {p.sku.upper(): p for p in ctx.db.scalars(select(m.Product).where(func.upper(m.Product.sku).in_([str(l["sku"]).strip().upper() for l in x.data["lines"]])))}
    n = 0
    for l in x.data["lines"]:
        p = P.get(str(l["sku"]).strip().upper())
        v = l.get("old_rate") if back else l["rate"]
        if p and v is not None and l["result"] in ("new", "changed"):
            setattr(p, field, r2(v))
            n += 1
    set_status(ctx, x, "rolled_back" if back else "applied", f"{n} prices")
    owners = ctx.db.scalars(select(m.EmployeeProfile.user_id).join(m.Role, m.Role.id == m.EmployeeProfile.role_id).where(m.EmployeeProfile.company_id == ctx.cid, m.EmployeeProfile.active, m.Role.key == "owner")).all()
    notify(ctx, f"{n} prices {'put back' if back else 'changed'}: {x.title}", "", f"/app/doc/price_change/{x.id}", "warn", users=owners)


def price_undo(ctx, x, _):
    price_apply(ctx, x, back=True)


# ---------------------------------------------------------------- inter-company
def other(ctx, company_id):
    """The same person acting on the partner company's books, only for the linked entry."""
    c = ctx.db.get(m.Company, company_id)
    return replace(ctx, company=c)


def partner(ctx, x):
    code = (x.data.get("company") or "").strip()
    c = ctx.db.scalar(select(m.Company).where(m.Company.active, or_(func.upper(m.Company.code) == code.upper(), func.lower(m.Company.name) == code.lower())))
    if not c or c.id == ctx.cid:
        fail("Give the short code of the other company.")
    return c


def interco_total(ctx, x):
    partner(ctx, x)
    net = sum((r2(D(str(l["qty"])) * D(str(l["rate"]))) for l in x.data.get("lines") or []), ZERO)
    tax = sum((r2(r2(D(str(l["qty"])) * D(str(l["rate"]))) * D(str(l.get("tax") or 0)) / 100) for l in x.data.get("lines") or []), ZERO)
    x.amount = net + tax
    add(x, net_amount=net, tax_amount=tax)


def interco_send(ctx, x, _):
    """Our stock and books move now. The other company gets a linked draft with every line, and accepts it itself."""
    post_once(x)
    c, cost = partner(ctx, x), ZERO
    for n, l in enumerate(x.data["lines"]):
        cost += stock.move(ctx, warehouse_id=x.warehouse_id, product_id=l["product_id"], qty=-D(str(l["qty"])), kind="interco_out", ref=ref(x), key=f"interco:{x.id}:{n}")
    journal(ctx, ref(x), f"interco:{x.id}", [(INTERCO, x.amount, 0, c.name), (SALES, 0, x.data["net_amount"], None), (OUT_TAX, 0, x.data["tax_amount"], None), ("Cost of goods sold", cost, 0, None), (INV, 0, cost, None)], f"Sold to {c.name}")
    there = other(ctx, c.id)
    y = make(there, "interco_in", title=f"From {ctx.company.name}: {x.no}", on_date=x.on_date, amount=x.amount, lines=x.data["lines"], net_amount=x.data["net_amount"], tax_amount=x.data["tax_amount"], source_no=x.no, source_id=x.id, source_company=ctx.cid)
    add(x, partner_no=y.no, partner_id=y.id)
    notify(there, f"Goods sent by {ctx.company.name}", f"{len(x.data['lines'])} line(s), {x.amount:,.2f}", f"/app/doc/interco_in/{y.id}", perm="grn.edit")


def source_of(ctx, x):
    return ctx.db.scalar(select(R).where(R.id == int(x.data["source_id"]), R.kind == "interco").with_for_update())


def interco_accept(ctx, x, given):
    post_once(x)
    seller = ctx.db.get(m.Company, int(x.data["source_company"]))
    value = ZERO
    for n, l in enumerate(x.data["lines"]):
        value += stock.move(ctx, warehouse_id=given["warehouse"], product_id=l["product_id"], qty=D(str(l["qty"])), kind="interco_in", ref=ref(x), key=f"interco:{x.id}:{n}", unit_cost=D(str(l["rate"])))
    net = r2(x.data["net_amount"])
    journal(ctx, ref(x), f"interco:{x.id}", [(INV, value, 0, None), (ADJ, max(net - value, ZERO), max(value - net, ZERO), None), (IN_TAX, x.data["tax_amount"], 0, None), (INTERCO, 0, x.amount, seller.name)], f"Bought from {seller.name}")
    s = source_of(ctx, x)
    set_status(other(ctx, s.company_id), s, "accepted", x.no)


def interco_refuse(ctx, x, given):
    s = source_of(ctx, x)
    set_status(other(ctx, s.company_id), s, "in_question", given["reason"])
    notify(ctx, f"{ctx.company.name} did not accept {s.no}", given["reason"], f"/app/doc/interco/{s.id}", "bad", users=[s.created_by], company_id=s.company_id)


def interco_undo(ctx, x, given):
    """Take the goods and the entry back after the other company refused them."""
    c, cost, unit = partner(ctx, x), ZERO, {}
    for l in ctx.db.scalars(select(m.StockLedger).where(m.StockLedger.ref_type == "interco", m.StockLedger.ref_id == x.id, m.StockLedger.qty < 0)):
        unit[l.product_id] = l.unit_cost
    for n, l in enumerate(x.data["lines"]):
        cost += stock.move(ctx, warehouse_id=x.warehouse_id, product_id=l["product_id"], qty=D(str(l["qty"])), kind="interco_in", ref=ref(x), key=f"interco:{x.id}:back:{n}", unit_cost=unit.get(l["product_id"]))
    journal(ctx, ref(x), f"interco:{x.id}:back", [(SALES, x.data["net_amount"], 0, None), (OUT_TAX, x.data["tax_amount"], 0, None), (INTERCO, 0, x.amount, c.name), (INV, cost, 0, None), ("Cost of goods sold", 0, cost, None)], f"Taken back: {given['reason']}")


# ---------------------------------------------------------------- keys and trips
def new_key(ctx, x):
    x.data = {**x.data, "ends_with": "shown once"}


def show_key(ctx, x, _):
    token = "erp_" + secrets.token_urlsafe(30)
    x.dedupe = digest(token)
    add(x, ends_with=token[-4:])
    return {"secret": token, "message": "Copy this key now. It is not shown again."}


# ---------------------------------------------------------------- small helpers
def eway_done(ctx, x, given):
    n = re.sub(r"\D", "", given["number"])
    if len(n) != 12:
        fail("An e-way bill number has 12 digits.")
    ctx.get(m.SalesInvoice, x.data["invoice"], lock=True).eway_no = n


def repeat(ctx, x):
    n = {"monthly": 1, "quarterly": 3, "yearly": 12}.get(x.data.get("repeats"))
    if n:
        make(ctx, "compliance", title=x.title, due_on=months(x.due_on, n), user_id=x.user_id, law=x.data.get("law"), repeats=x.data["repeats"], notes=x.data.get("notes"))


def leave_days(ctx, x):
    if x.due_on < x.on_date:
        fail("The last day is before the first.")
    x.qty = D((x.due_on - x.on_date).days + 1)
    if ctx.db.scalar(select(R.id).where(R.company_id == ctx.cid, R.kind == "leave", R.user_id == x.user_id, R.id != (x.id or 0), R.status.in_(("pending_approval", "approved")), R.on_date <= x.due_on, R.due_on >= x.on_date).limit(1)):
        fail("There is already leave on some of these days.")


def unapprove(ctx, x):
    from .core import withdraw_approvals
    withdraw_approvals(ctx, x, "Cancelled by the employee")


def claim(ctx, x, given):
    if x.due_on < date.today():
        fail("This warranty has ended.")
    c = make(ctx, "claim", title=given["problem"][:300], customer_id=x.customer_id, product_id=x.product_id, parent_id=x.id, on_date=date.today(), serial=x.data.get("serial"))
    x.data = {k: v for k, v in x.data.items() if k != "problem"}
    return {"open": f"/app/doc/claim/{c.id}"}


def scheme_rows(ctx, x, customer_id=None):
    I, K = m.SalesInvoice, m.Customer
    q = select(K.id, K.name, func.sum(I.subtotal)).join(K, K.id == I.customer_id).where(I.company_id == ctx.cid, I.kind == "goods", I.invoice_on.between(x.on_date, x.due_on)).group_by(K.id, K.name).order_by(func.sum(I.subtotal).desc()).limit(200)
    if customer_id or x.customer_id:
        q = q.where(K.id == (customer_id or x.customer_id))
    if x.data.get("category"):
        q = q.where(func.lower(K.category) == x.data["category"].lower())
    slabs, out = sorted(x.data["lines"], key=lambda s: s["from_amount"]), []
    for id, name, sold in ctx.db.execute(q):
        hit = next((s for s in reversed(slabs) if float(sold) >= s["from_amount"]), None)
        nxt = next((s for s in slabs if float(sold) < s["from_amount"]), None)
        out.append(dict(id=id, name=name, sold=float(sold), pct=hit["pct"] if hit else 0, earned=float(r2(sold * D(str(hit["pct"])) / 100)) if hit else 0, more=nxt["from_amount"] - float(sold) if nxt else None))
    return out


def scheme_panel(ctx, x):
    if x.status != "active":
        return []
    return [dict(title="Earned so far", columns=[col("name", "Customer"), col("sold", "Bought", "money"), col("pct", "Rate", "pct"), col("earned", "Rebate", "money"), col("more", "To the next slab", "money")], rows=scheme_rows(ctx, x))]


def interco_panel(ctx, x):
    ls = x.data.get("lines") or []
    return [dict(title="Goods", columns=[col("name", "Product"), col("qty", "Quantity", "qty"), col("rate", "Rate", "money"), col("tax", "GST %", "pct")], rows=[dict(id=i, name=pname(ctx, l["product_id"]), qty=l["qty"], rate=l["rate"], tax=l.get("tax")) for i, l in enumerate(ls)])]


def dealer_users(ctx, customer_id):
    P = m.EmployeeProfile
    return ctx.db.scalars(select(P.user_id).where(P.company_id == ctx.cid, P.customer_id == customer_id, P.active)).all()


def dealer_paid(ctx, x, given):
    from .accounts_api import ReceiptIn, create_receipt
    r = create_receipt(ReceiptIn(customer_id=x.customer_id, received_on=x.on_date, method=x.data["method"], reference=x.data["reference"], amount=x.amount, account=given.get("account"), keep_rest=True), ctx)
    add(x, receipt=ctx.db.get(m.Receipt, r["id"]).no)
    notify(ctx, "Your payment was received", f"{x.amount:,.2f}", "/dealer/payments", "good", users=dealer_users(ctx, x.customer_id))


def dealer_unpaid(ctx, x, given):
    notify(ctx, "Your payment was not found", given["reason"], "/dealer/payments", "bad", users=dealer_users(ctx, x.customer_id))
