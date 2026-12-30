"""The books: chart of accounts, vouchers, notes, bank, GST, TDS, payroll and asset postings.

Posted entries are never edited. A correction is a reversal or a note, and every posting has a key that can be used once."""
import calendar
import re
from datetime import date, timedelta

from sqlalchemy import func, or_, select

from . import models as m
from .core import D, ZERO, emit, fail, next_no, notify, r2, set_status
from .engine import R, find, make, post_once
from .ledger import AP, AR, BANK, DISC, IN_TAX, INV, OUT_TAX, OWED, RET, SALES, VAR, journal

CASH, ADVANCE, FIXED, DEPN, WORN, WIP, LABOUR, SERVICE, OTHER, CHARGES, FEES, SALARY, SALARY_DUE, PF, ESI, PT, TDS, INTERCO, PARTS, SCRAP = (
    "Cash", "Customer advances", "Fixed assets", "Depreciation", "Accumulated depreciation", "Work in progress", "Production labour absorbed", "Service income", "Other income", "Bank charges",
    "Marketplace fees", "Salaries", "Salaries payable", "PF payable", "ESI payable", "Professional tax payable", "TDS payable", "Inter-company", "Service parts used", "Profit or loss on assets sold")
# account: group. Groups decide where an account appears in the final accounts.
CHART = {CASH: "cash", BANK: "bank", AR: "asset", INV: "stock", WIP: "stock", IN_TAX: "asset", FIXED: "asset", WORN: "asset", INTERCO: "asset", "TDS receivable": "asset", "Employee advances": "asset", "Deposits given": "asset",
         AP: "liability", "Goods received, not invoiced": "liability", OUT_TAX: "liability", ADVANCE: "liability", SALARY_DUE: "liability", PF: "liability", ESI: "liability", PT: "liability", TDS: "liability", "Loans taken": "liability",
         "Capital": "capital", "Drawings": "capital", "Opening difference": "capital", "Opening balances": "capital", SALES: "sales", RET: "sales", SERVICE: "sales",
         "Cost of goods sold": "direct", "Stock adjustments": "direct", VAR: "direct", "Freight inward": "direct", LABOUR: "direct", PARTS: "direct", OTHER: "income", "Interest received": "income", SCRAP: "income",
         DISC: "expense", SALARY: "expense", "Incentives": "expense", "Employer contributions": "expense", DEPN: "expense", CHARGES: "expense", FEES: "expense", "Marketing": "expense", "Rent": "expense", "Electricity": "expense",
         "Travel": "expense", "Telephone and internet": "expense", "Office expenses": "expense", "Repairs and maintenance": "expense", "Professional fees": "expense", "Freight outward": "expense", "Interest paid": "expense", "Bad debts": "expense"}
GROUPS = "asset cash bank stock liability capital sales direct income expense".split()
# the same chart for SQL reports, with the company's own accounts and banks added
ACC_SQL = ("acc(name, grp) as (values " + ",".join(f"('{a}','{g}')" for a, g in CHART.items()) +
           " union all select title, coalesce(data->>'group','expense') from records where company_id=:cid and kind='account' union all select title, 'bank' from records where company_id=:cid and kind='bank_account')")


def accounts(ctx):
    own = [dict(name=x.title, group=x.data.get("group") or "expense") for x in find(ctx, "account", R.status == "active")]
    banks = [dict(name=x.title, group="bank") for x in find(ctx, "bank_account", R.status == "active")]
    return sorted([*[dict(name=a, group=g) for a, g in CHART.items()], *own, *banks], key=lambda a: (GROUPS.index(a["group"]) if a["group"] in GROUPS else 99, a["name"]))


def ref(x):
    return x.kind, x.id, x.no


def money_account(ctx, name, method="bank"):
    """Where the money went: the named cash or bank account, or the usual one for this way of paying."""
    if not name:
        return CASH if method == "cash" else BANK
    if not any(a["name"] == name and a["group"] in ("cash", "bank") for a in accounts(ctx)):
        fail("Choose a cash or bank account.")
    return name


def customer(ctx, x):
    return ctx.db.get(m.Customer, x.customer_id) if x.customer_id else fail("Choose the customer first.")


def make_bill(ctx, k, amount, tax_rate, memo, kind="service", account=SERVICE):
    """A bill without a sales order: a service job, a maintenance contract, interest or a charge."""
    amount = r2(amount)
    if amount <= 0:
        fail("There is nothing to bill.")
    tax, same = r2(amount * D(tax_rate or 0) / 100), k.state_code == ctx.company.state_code
    c = r2(tax / 2) if same else ZERO
    i = m.SalesInvoice(company_id=ctx.cid, no=next_no(ctx, "INV" if kind == "service" else "DB"), kind=kind, memo=memo[:300], tax_rate=D(tax_rate or 0), customer_id=k.id, owner_id=k.owner_id or ctx.uid, status="posted",
                       invoice_on=date.today(), due_on=date.today() + timedelta(days=k.payment_days), subtotal=amount, cgst=c, sgst=tax - c if same else ZERO, igst=ZERO if same else tax, total=amount + tax, paid=ZERO, credited=ZERO)
    ctx.db.add(i)
    ctx.db.flush()
    journal(ctx, ("invoice", i.id, i.no), f"invoice:{i.id}", [(AR, i.total, 0, k.name), (account, 0, amount, None), (OUT_TAX, 0, tax, None)], memo)
    emit(ctx.db, ctx.cid, "invoice", i.id)
    from .flows import tell
    tell(ctx, "note" if kind == "debit_note" else "invoice", k, i.no, i.total, i.total, memo)
    return i


def settle_supplier(ctx, supplier_id, amount, no):
    """Take an amount off what a supplier is owed, oldest bill first."""
    V, left = m.SupplierInvoice, r2(amount)
    for v in ctx.db.scalars(select(V).where(V.company_id == ctx.cid, V.supplier_id == supplier_id, V.status.in_(("posted", "part_paid"))).order_by(V.invoice_on, V.id).with_for_update()):
        t = min(left, v.total - v.paid - v.debited)
        if t > 0:
            v.debited += t
            left -= t
            set_status(ctx, v, "paid" if v.total == v.paid + v.debited else "part_paid", no)
        if not left:
            return
    fail(f"This is {left:,.2f} more than the supplier is owed.")


# ---------------------------------------------------------------- vouchers, expenses, notes
def voucher_total(ctx, x):
    x.amount = sum((r2(l.get("debit")) for l in x.data.get("lines") or []), ZERO)


def voucher_check(ctx, x):
    d, c = (sum((r2(l.get(k)) for l in x.data.get("lines") or []), ZERO) for k in ("debit", "credit"))
    if d != c or not d:
        fail(f"Debits ({d:,.2f}) and credits ({c:,.2f}) must be equal.")
    if x.data.get("type") == "contra" and any(a["group"] not in ("cash", "bank") for a in accounts(ctx) if a["name"] in {l["account"] for l in x.data["lines"]}):
        fail("A contra voucher moves money only between cash and bank accounts.")
    return True


def voucher_post(ctx, x, _):
    voucher_check(ctx, x)
    post_once(x)
    journal(ctx, ref(x), f"voucher:{x.id}", [(l["account"], l.get("debit"), l.get("credit"), l.get("party")) for l in x.data["lines"]], x.title or "", x.on_date)


def voucher_reverse(ctx, x, given):
    journal(ctx, ref(x), f"voucher:{x.id}:reversed", [(l["account"], l.get("credit"), l.get("debit"), l.get("party")) for l in x.data["lines"]], f"Reversal: {given['reason']}")


def expense_post(ctx, x, given):
    post_once(x)
    gst = r2(x.data.get("gst"))
    if gst >= x.amount:
        fail("GST must be less than the total.")
    journal(ctx, ref(x), f"expense:{x.id}", [(x.data["account"], x.amount - gst, 0, x.data.get("cost_centre")), (IN_TAX, gst, 0, None), (money_account(ctx, given.get("paid_from")), 0, x.amount, None)], x.title, x.on_date)


def note_post(ctx, x, _):
    post_once(x)
    kind, amount, rate = x.data["type"], x.amount, D(str(x.data.get("tax_rate") or 0))
    tax = r2(amount * rate / 100)
    if kind == "customer_credit":
        i = ctx.get(m.SalesInvoice, x.data.get("against") or fail("Choose the invoice this credit is for."), lock=True)
        k = customer(ctx, x)
        if i.customer_id != k.id:
            fail("That invoice belongs to another customer.")
        if amount + tax > i.total - i.paid - i.credited:
            fail("The credit is more than the invoice still owes.")
        i.credited += amount + tax
        x.invoice_id = i.id
        set_status(ctx, i, "paid" if i.total == i.paid + i.credited else "part_paid", x.no)
        journal(ctx, ref(x), f"note:{x.id}", [(RET, amount, 0, None), (OUT_TAX, tax, 0, None), (AR, 0, amount + tax, k.name)], f"Credit note {x.no}: {x.data.get('reason')}")
        from .flows import tell
        tell(ctx, "note", k, x.no, amount + tax, -(amount + tax), x.data.get("reason"))
    elif kind == "customer_debit":
        x.invoice_id = make_bill(ctx, customer(ctx, x), amount, rate, f"Debit note {x.no}: {x.data.get('reason')}", "debit_note", OTHER).id
    else:
        s = ctx.db.get(m.Supplier, x.supplier_id) if x.supplier_id else fail("Choose the supplier first.")
        settle_supplier(ctx, s.id, amount + tax, x.no)
        journal(ctx, ref(x), f"note:{x.id}", [(AP, amount + tax, 0, s.name), (VAR, 0, amount, None), (IN_TAX, 0, tax, None)], f"Debit note {x.no}: {x.data.get('reason')}")


def advance_apply(ctx, x, given):
    i, k = ctx.get(m.SalesInvoice, given["invoice"], lock=True), customer(ctx, x)
    left = r2(x.data.get("left", x.amount))
    t = min(left, i.total - i.paid - i.credited)
    if i.customer_id != k.id or t <= 0:
        fail("Choose an unpaid invoice of this customer.")
    i.paid += t
    set_status(ctx, i, "paid" if i.total == i.paid + i.credited else "part_paid", x.no)
    journal(ctx, ref(x), f"advance:{x.id}:{i.id}", [(ADVANCE, t, 0, k.name), (AR, 0, t, k.name)], f"Advance used on {i.no}")
    x.data = {**{a: b for a, b in x.data.items() if a != "invoice"}, "left": float(left - t)}
    if left == t:
        set_status(ctx, x, "settled")


def interest_run(ctx):
    """Work out interest on late invoices. Nothing is charged until someone approves each line."""
    rate, grace, made = D(str(ctx.setting("interest_pct"))), int(ctx.setting("interest_grace_days")), 0
    if not rate:
        fail("Set the yearly interest rate in Settings first. It is 0 now.")
    I, today = m.SalesInvoice, date.today()
    done = dict(ctx.db.execute(select(R.invoice_id, func.max(R.due_on)).where(R.company_id == ctx.cid, R.kind == "interest", R.status != "waived").group_by(R.invoice_id)).all())
    for i in ctx.db.scalars(select(I).where(I.company_id == ctx.cid, OWED > 0, I.kind != "debit_note", I.due_on < today - timedelta(days=grace))):
        start = max(done.get(i.id) or i.due_on, i.due_on)
        days = (today - start).days
        due = i.total - i.paid - i.credited
        amount = r2(due * rate * days / 36500)
        if days > 0 and amount > 0:
            x = make(ctx, "interest", customer_id=i.customer_id, on_date=start, due_on=today, amount=amount, balance=due, days=days, rate=rate, title=f"Interest on {i.no}", dedupe_on=f"{i.id}:{today}")
            x.invoice_id = i.id
            made += 1
    return made


def interest_post(ctx, x, _):
    post_once(x)
    x.data = {**x.data, "source_invoice": x.invoice_id}
    b = make_bill(ctx, customer(ctx, x), x.amount, 0, x.title, "debit_note", "Interest received")
    x.data = {**x.data, "debit_note": b.no}


# ---------------------------------------------------------------- banking
def txn_amount(ctx, x):
    a, b = r2(x.data.get("money_in")), r2(x.data.get("money_out"))
    if bool(a) == bool(b):
        fail("Fill either money in or money out.")
    x.amount = a - b


def txn_post(ctx, x, given):
    from .treasury import closed
    closed(ctx, x)
    post_once(x)
    bank, a = ctx.db.get(R, int(x.data["bank"])).title, abs(x.amount)
    rows = [(bank, a, 0, None), (given["account"], 0, a, given.get("party"))] if x.amount > 0 else [(given["account"], a, 0, given.get("party")), (bank, 0, a, None)]
    journal(ctx, ref(x), f"bank_txn:{x.id}", rows, x.title or "", x.on_date)


def cheque_bounce(ctx, x, given):
    """Undo the receipt behind a returned cheque, and charge for it if asked."""
    if x.data.get("direction") == "received" and x.data.get("receipt_no"):
        r = ctx.db.scalar(select(m.Receipt).where(m.Receipt.company_id == ctx.cid, m.Receipt.no == x.data["receipt_no"]).with_for_update()) or fail(f"There is no receipt {x.data['receipt_no']}.")
        if r.status != "posted" or r.method != "cheque":
            fail("That receipt was not paid by cheque, or was already reversed.")
        k, r.status, back = ctx.db.get(m.Customer, r.customer_id), "bounced", ZERO
        for a in r.allocations:
            i = ctx.db.get(m.SalesInvoice, a.invoice_id, with_for_update=True)
            i.paid -= a.amount
            back += a.amount
            set_status(ctx, i, "part_paid" if i.paid + i.credited else "posted", f"Cheque {x.data.get('cheque_no')} returned")
        line = ctx.db.scalar(select(m.JournalLine.account).join(m.JournalEntry, m.JournalEntry.id == m.JournalLine.entry_id).where(m.JournalEntry.key == f"receipt:{r.id}", m.JournalLine.debit == r.amount).limit(1)) or BANK
        journal(ctx, ref(x), f"cheque:{x.id}", [(AR, back, 0, k.name), (ADVANCE, r.amount + r.discount - back, 0, k.name), (line, 0, r.amount, None), (DISC, 0, r.discount, None)], f"Cheque returned, {r.no}")
        for a in find(ctx, "advance", R.data["receipt_no"].astext == r.no, R.status == "active"):
            set_status(ctx, a, "cancelled", "Cheque returned")
        notify(ctx, f"Cheque returned: {k.name}", f"{r.amount:,.2f}", f"/app/doc/cheque/{x.id}", "bad", users=[k.owner_id], perm="accounts.view")
    if given.get("charge") and x.customer_id:
        b = make_bill(ctx, customer(ctx, x), given["charge"], 0, f"Cheque return charge, {x.data.get('cheque_no')}", "debit_note", OTHER)
        x.data = {**x.data, "charge_note": b.no}


# ---------------------------------------------------------------- GST and TDS
def month_of(d):
    return d.replace(day=1), d.replace(day=calendar.monthrange(d.year, d.month)[1])


def gst_figures(ctx, x):
    a, b = month_of(x.on_date or date.today())
    I, V, SR = m.SalesInvoice, m.SupplierInvoice, m.SalesReturn
    n = lambda q: float(ctx.db.scalar(q) or 0)
    x.on_date, x.due_on = a, b + timedelta(days=20 if x.data.get("type") == "GSTR-3B" else 11)
    out = n(select(func.sum(I.cgst + I.sgst + I.igst)).where(I.company_id == ctx.cid, I.invoice_on.between(a, b)))
    credit = sum(float(r2(c.amount * D(str(c.data.get("tax_rate") or 0)) / 100)) for c in find(ctx, "note", R.status == "posted", R.on_date.between(a, b)) if c.data["type"] == "customer_credit")
    inp = n(select(func.sum(V.tax)).where(V.company_id == ctx.cid, V.invoice_on.between(a, b), V.status.in_(("posted", "part_paid", "paid"))))
    x.data = {**x.data, "taxable_sales_amount": n(select(func.sum(I.subtotal)).where(I.company_id == ctx.cid, I.invoice_on.between(a, b))), "output_tax_amount": round(out - credit, 2), "input_tax_amount": inp}
    x.amount = r2(out - credit - inp)


def itc_match(ctx, x):
    import re
    key = re.sub(r"[^A-Za-z0-9]", "", x.data["invoice_no"]).upper()
    V, S = m.SupplierInvoice, m.Supplier
    v = ctx.db.scalar(select(V).join(S, S.id == V.supplier_id).where(V.company_id == ctx.cid, func.upper(V.invoice_key) == key, func.upper(S.gstin) == x.data["gstin"].upper()))
    if v:
        x.supplier_id, gap = v.supplier_id, r2(x.amount) - r2(v.tax)
        x.data = {**x.data, "our_invoice": v.no, "difference_amount": float(gap)}
        set_status(ctx, x, "matched" if abs(gap) <= 1 else "mismatch")


def irn_done(ctx, x, given):
    i = ctx.db.get(m.SalesInvoice, x.invoice_id)
    i.irn = given["irn"]


def tds_amount(ctx, x):
    pan = (x.data.get("pan") or "").strip().upper()
    s = ctx.db.get(m.Supplier, x.supplier_id)
    if not pan and s and len(s.gstin or "") == 15:
        pan = s.gstin[2:12]
    if pan and not re.fullmatch(r"[A-Z]{5}\d{4}[A-Z]", pan):
        fail("A PAN has 5 letters, 4 digits and a letter.", fields={"pan": "Check this."})
    x.data = {**x.data, "pan": pan or None}
    x.amount = r2(D(str(x.data.get("base") or 0)) * D(str(x.data.get("rate") or 0)) / 100)


def tds_post(ctx, x, _):
    post_once(x)
    s = ctx.db.get(m.Supplier, x.supplier_id)
    settle_supplier(ctx, s.id, x.amount, x.no)
    journal(ctx, ref(x), f"tds:{x.id}", [(AP, x.amount, 0, s.name), (TDS, 0, x.amount, s.name)], f"TDS {x.data.get('section')} on {s.name}", x.on_date)


def challan_post(ctx, x, _):
    post_once(x)
    journal(ctx, ref(x), f"challan:{x.id}", [(TDS, x.amount, 0, None), (money_account(ctx, x.data.get("account")), 0, x.amount, None)], f"TDS challan {x.data.get('challan_no') or ''}", x.on_date)


# ---------------------------------------------------------------- payroll
def payroll_build(ctx, x):
    """One line per active employee: pay for the days due, approved incentives, and the statutory deductions set in Settings."""
    from .people import absent_days
    a, b = month_of(x.on_date)
    x.on_date, x.due_on, x.title = a, b, f"Payroll {a:%B %Y}"
    pct = lambda k: D(str(ctx.setting(k))) / 100
    out, days = [], (b - a).days + 1
    unpaid = {}
    for l in find(ctx, "leave", R.status == "approved", R.on_date <= b, R.due_on >= a):
        if l.data.get("type") == "unpaid":
            unpaid[l.user_id] = unpaid.get(l.user_id, 0) + (min(l.due_on, b) - max(l.on_date, a)).days + 1
    V = m.IncentiveRun
    inc = dict(ctx.db.execute(select(V.user_id, func.sum(V.amount)).where(V.company_id == ctx.cid, V.status == "approved", V.payroll_id.is_(None)).group_by(V.user_id)).all())
    runs = {}
    for i, u in ctx.db.execute(select(V.id, V.user_id).where(V.company_id == ctx.cid, V.status == "approved", V.payroll_id.is_(None))):
        runs.setdefault(u, []).append(i)
    if ctx.setting("absence_unpaid") and not ctx.setting("weekly_off"):
        fail("Choose the weekly days off in Settings first. Without them absent days cannot be counted.")
    for e in find(ctx, "employee", or_(R.status == "active", (R.status == "exited") & (R.data["last_day_on"].astext >= a.isoformat())), order=R.title):
        d = e.data
        joined = max((e.on_date - a).days, 0) if e.on_date else 0
        left = max((b - date.fromisoformat(d["last_day_on"])).days, 0) if e.status == "exited" else 0
        absent = absent_days(ctx, e, a, b)
        paid = max(days - joined - left - unpaid.get(e.user_id, 0) - (absent or 0) * bool(ctx.setting("absence_unpaid")), 0)
        if e.on_date and e.on_date > b:
            continue
        part = D(paid) / days
        basic = r2(D(str(d.get("basic") or 0)) * part)
        gross = basic + r2((D(str(d.get("hra") or 0)) + D(str(d.get("allowance") or 0))) * part)
        extra = r2(inc.get(e.user_id)) if e.user_id else ZERO
        pf = r2(min(basic, D(str(ctx.setting("pf_ceiling")))) * pct("pf_pct")) if d.get("pf") else ZERO
        esi = r2(gross * pct("esi_pct")) if d.get("esi") and gross <= D(str(ctx.setting("esi_limit"))) else ZERO
        pt, tds = r2(d.get("pt")), r2(d.get("tds"))
        items = find(ctx, "pay_item", R.parent_id == e.id, R.status == "approved", R.on_date <= b)
        more = r2(sum((i.amount for i in items if i.data["type"] != "deduction"), ZERO))
        less = r2(sum((i.amount for i in items if i.data["type"] == "deduction"), ZERO))
        net = gross + extra + more - less - pf - esi - pt - tds
        if net < 0:
            fail(f"The deductions of {e.title} are more than the pay. Move some to a later month.")
        loans = []
        for l in find(ctx, "staff_loan", R.parent_id == e.id, R.status == "running", R.on_date <= b, order=R.id):
            take = r2(min(D(str(l.data["monthly"])), D(str(l.data["left"])), net))
            if take > 0:
                loans.append([l.id, float(take)])
                net -= take
        out.append(dict(employee=e.id, name=e.title, user=e.user_id, paid_days=paid, gross=float(gross), incentive=float(extra), pf=float(pf), esi=float(esi), pt=float(pt), tds=float(tds), extras=float(more), cuts=float(less), loan=float(sum(t for _, t in loans)), net=float(net), absent=absent, items=[i.id for i in items], loans=loans, runs=runs.get(e.user_id, []),
                        pf_employer=float(r2(min(basic, D(str(ctx.setting("pf_ceiling")))) * pct("pf_employer_pct")) if d.get("pf") else 0), esi_employer=float(r2(gross * pct("esi_employer_pct")) if esi else 0)))
    if not out:
        fail("Add employees with their pay first.")
    x.data = {**x.data, "lines": out}
    x.amount = r2(sum(l["net"] for l in out))


def payroll_ready(ctx, x):
    P = m.EmployeeProfile
    waiting = ctx.db.scalar(select(func.count()).select_from(R).where(R.company_id == ctx.cid, R.kind == "attendance", R.status == "pending", R.on_date.between(x.on_date, x.due_on)))
    if waiting:
        fail(f"{waiting} attendance record(s) of this month still wait for approval.")
    return True


def payroll_post(ctx, x, _):
    post_once(x)
    L, V = x.data["lines"], m.IncentiveRun
    t = lambda k: r2(sum(l.get(k) or 0 for l in L))
    again = "Something in this payroll has changed since it was worked out. Reject it, work it out again and send it."
    pick = lambda M, ids, *w: ctx.db.scalars(select(M).where(M.company_id == ctx.cid, M.id.in_(ids or [0]), *w).with_for_update(of=M).execution_options(populate_existing=True)).all()
    items, runs = [i for l in L for i in l.get("items") or []], [i for l in L for i in l.get("runs") or []]
    loans = [p for l in L for p in l.get("loans") or []]
    extra, paid = pick(R, items, R.kind == "pay_item", R.status == "approved"), pick(V, runs, V.status == "approved", V.payroll_id.is_(None))
    held = {l.id: l for l in pick(R, [i for i, _ in loans], R.kind == "staff_loan", R.status == "running")}
    if len(extra) != len(items) or len(paid) != len(runs) or any(i not in held or D(str(held[i].data["left"])) < D(str(n)) for i, n in loans) or r2(sum((v.amount for v in paid), ZERO)) != t("incentive"):
        fail(again, 409)
    side = {}
    for i in extra:  # each addition or deduction goes to the account chosen on it
        k = i.data.get("account") or SALARY
        side[k] = side.get(k, ZERO) + (i.amount if i.data["type"] != "deduction" else -i.amount)
    journal(ctx, ref(x), f"payroll:{x.id}", [(SALARY, t("gross"), 0, None), ("Incentives", t("incentive"), 0, None), ("Employer contributions", t("pf_employer") + t("esi_employer"), 0, None), (SALARY_DUE, 0, t("net"), None), (PF, 0, t("pf") + t("pf_employer"), None),
                                             (ESI, 0, t("esi") + t("esi_employer"), None), (PT, 0, t("pt"), None), (TDS, 0, t("tds"), "Salaries"), ("Employee advances", 0, t("loan"), None),
                                             *[(k, max(v, ZERO), max(-v, ZERO), "Pay items") for k, v in side.items() if v]], x.title, min(x.due_on, date.today()))
    for l in L:
        make(ctx, "payslip", title=f"Payslip {x.on_date:%B %Y}: {l['name']}", user_id=l["user"], parent_id=x.id, on_date=x.on_date, amount=l["net"], **{k: l.get(k) for k in ("employee", "name", "paid_days", "gross", "incentive", "extras", "cuts", "loan", "pf", "esi", "pt", "tds")})
        notify(ctx, f"Your payslip for {x.on_date:%B %Y}", "", "/app/m/payslip", "good", users=[l["user"]])
    for i in extra:
        set_status(ctx, i, "in_payroll", x.no)
    for i, n in loans:
        l = held[i]
        rest = r2(D(str(l.data["left"])) - D(str(n)))
        l.data = {**l.data, "left": float(rest), "back": [*(l.data.get("back") or []), dict(on=x.on_date.isoformat(), no=x.no, amount=n, left=float(rest))]}
        if rest <= 0:
            set_status(ctx, l, "closed", x.no)
    for v in paid:
        v.payroll_id = x.id
        set_status(ctx, v, "in_payroll", x.no)


def payroll_paid(ctx, x, given):
    journal(ctx, ref(x), f"payroll:{x.id}:paid", [(SALARY_DUE, x.amount, 0, None), (money_account(ctx, given.get("account")), 0, x.amount, None)], f"{x.title} paid", given.get("paid_on"))
    for v in ctx.db.scalars(select(m.IncentiveRun).where(m.IncentiveRun.payroll_id == x.id, m.IncentiveRun.status == "in_payroll")):
        set_status(ctx, v, "paid", x.no)
        notify(ctx, f"Incentive {v.no} was paid", "With your salary.", "/app/sales/incentives", "good", users=[v.user_id])
    for i in find(ctx, "pay_item", R.status == "in_payroll", R.id.in_([i for l in x.data["lines"] for i in l.get("items") or []] or [0])):
        set_status(ctx, i, "paid", x.no)


def asset_buy(ctx, x, given):
    post_once(x)
    journal(ctx, ref(x), f"asset:{x.id}", [(FIXED, x.amount, 0, x.title), (given["account"], 0, x.amount, None)], f"Bought {x.title}", x.on_date)


def depreciation_build(ctx, x):
    """Straight line, by month, never below the value the asset is expected to keep."""
    a, b = month_of(x.on_date)
    x.on_date, x.due_on, x.title, out = a, b, f"Depreciation {a:%B %Y}", []
    for s in find(ctx, "asset", R.status.in_(("active", "assigned", "under_repair")), R.posted_at.is_not(None), R.on_date <= b):
        life, keep, worn = D(str(s.data.get("life_years") or 0)), r2(s.data.get("keeps")), r2(s.data.get("worn"))
        t = min(r2((s.amount - keep) / (life * 12)), s.amount - keep - worn) if life else ZERO
        if t > 0:
            out.append(dict(asset=s.id, name=s.title, cost=float(s.amount), worn=float(worn), amount=float(t)))
    if not out:
        fail("No capitalised asset loses value this month.")
    x.data = {**x.data, "lines": out}
    x.amount = r2(sum(l["amount"] for l in out))


def depreciation_post(ctx, x, _):
    post_once(x)
    journal(ctx, ref(x), f"depreciation:{x.id}", [(DEPN, x.amount, 0, None), (WORN, 0, x.amount, None)], x.title, min(x.due_on, date.today()))
    for l in x.data["lines"]:
        s = ctx.get(R, l["asset"], lock=True)
        s.data = {**s.data, "worn": round(float(s.data.get("worn") or 0) + l["amount"], 2)}


def asset_sell(ctx, x, given):
    worn, got = r2(x.data.get("worn")), r2(given.get("sold_amount"))
    if x.posted_at:
        gain = got - (x.amount - worn)
        journal(ctx, ref(x), f"asset:{x.id}:sold", [(money_account(ctx, given.get("account")), got, 0, None), (WORN, worn, 0, None), (SCRAP, max(-gain, ZERO), max(gain, ZERO), None), (FIXED, 0, x.amount, x.title)], f"{x.title} disposed: {given.get('reason') or ''}")
