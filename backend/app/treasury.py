"""D10, banking and treasury: statement lines, what they match, the reconciliation, cheques and gateway settlements.
No bank is connected. Statements come in as files; every match is confirmed by a person."""
import re
from datetime import date, timedelta

from sqlalchemy import select, text

from . import models as m
from .core import D, ZERO, col, emit, fail, notify, r2, set_status
from .engine import CLS, R, find, make

IFSC = r"[A-Z]{4}0[A-Z0-9]{6}"
SENSITIVE = {"account_no": "Account number", "ifsc": "IFSC", "holder": "Account holder", "bank": "Bank"}


def masked(v):
    v = str(v or "")
    return ("X" * max(len(v) - 4, 0) + v[-4:]) if len(v) > 4 else v


def sql(ctx, s, **kw):
    return [dict(r._mapping) for r in ctx.db.execute(text(s), {"cid": ctx.cid, **kw})]


# ---------------------------------------------------------------- accounts
def account_check(ctx, x):
    d = {**x.data}
    d["account_no"], d["ifsc"] = re.sub(r"[\s-]", "", d.get("account_no") or "") or None, (d.get("ifsc") or "").strip().upper() or None
    if d["ifsc"] and not re.fullmatch(IFSC, d["ifsc"]):
        fail("An IFSC has 11 characters, for example HDFC0001234.", fields={"ifsc": "Check this."})
    if d["account_no"] and not re.fullmatch(r"\w{6,20}", d["account_no"]):
        fail("Check the account number.", fields={"account_no": "Check this."})
    if d["account_no"] and (o := next((o for o in find(ctx, "bank_account", R.id != (x.id or 0)) if o.data.get("account_no") == d["account_no"] and o.data.get("ifsc") == d["ifsc"]), None)):
        fail(f"This account is already here as {o.title}.", 409, fields={"account_no": "Already used."})
    was = d.get("_was")
    if was is not None:  # number, IFSC, holder and bank wait for a second person
        new = {k: d.get(k) for k in SENSITIVE if d.get(k) != was.get(k)}
        if new:
            d.update({k: was.get(k) for k in new}, _wanted={k: v for k, v in new.items()}, _wanted_by=ctx.uid, change_waiting=", ".join(SENSITIVE[k] for k in new))
            notify(ctx, f"Bank details to check: {x.title}", d["change_waiting"], f"/app/doc/bank_account/{x.id}", "warn", perm="accounts.approve")
    d["_was"] = {k: d.get(k) for k in SENSITIVE}
    x.data = d


def account_agree(ctx, x, yes):
    d = {**x.data}
    if yes and d["_wanted_by"] == ctx.uid and ctx.role.key != "owner":
        fail("The person who asked for this change cannot also agree to it.", 403)
    new = d.pop("_wanted")
    d.pop("_wanted_by"), d.pop("change_waiting", None)
    x.data = d | ({**new, "_was": {**d["_was"], **new}} if yes else {})
    set_status(ctx, x, x.status, ("Agreed: " if yes else "Refused: ") + ", ".join(SENSITIVE[k] for k in new))


def account_open(ctx, x, given):
    """The balance on the day the account is taken into the books. Once only."""
    from .books import ref
    from .ledger import journal
    if ctx.db.scalar(select(m.JournalEntry.id).where(m.JournalEntry.key == f"bank_open:{x.id}")):
        fail("The opening balance is already posted. Correct it with a voucher.", 409)
    a = given["opening"] if given["side"] == "in_credit" else -given["opening"]
    journal(ctx, ref(x), f"bank_open:{x.id}", [(x.title, max(a, ZERO), max(-a, ZERO), None), ("Opening balances", max(-a, ZERO), max(a, ZERO), None)], f"Opening balance of {x.title}", given["opened_on"])
    x.data = {**x.data, "opening_amount": float(a), "opened_on": given["opened_on"].isoformat()}


def account_panel(ctx, x):
    if not x.data.get("_wanted"):
        return []
    return [dict(title="Change that waits for a second person", columns=[col("what", "What"), col("old", "Now"), col("new", "New")], rows=[dict(id=i, what=SENSITIVE[k], old=masked(x.data.get(k)) if k == "account_no" else x.data.get(k), new=masked(v) if k == "account_no" else v) for i, (k, v) in enumerate(x.data["_wanted"].items())])]


# ---------------------------------------------------------------- matching
def used(ctx, but=0):
    out = set()
    for d in ctx.db.scalars(select(R.data).where(R.company_id == ctx.cid, R.kind == "bank_txn", R.status == "matched", R.id != but)):
        out.update(d.get("matches") or [d.get("match_no")])
    return out - {None}


def candidates(ctx, x, wide=False):
    """Entries of the same amount on a bank account, with what speaks for each. The amount alone is never enough."""
    a, side, refused = abs(x.amount), "debit" if x.amount > 0 else "credit", set(x.data.get("refused") or [])
    bank, taken = ctx.db.get(R, int(x.data["bank"])).title, used(ctx, x.id)
    rows = sql(ctx, f"""select e.ref_no as no, e.entry_on on_date, e.memo, l.account, (select max(z.party) from journal_lines z where z.entry_id=e.id) party, coalesce(r.reference, p.reference, w.data->>'reference', w.data->>'utr') as reference, e.ref_type kind, e.ref_id
        from journal_entries e join journal_lines l on l.entry_id=e.id left join receipts r on r.company_id=:cid and r.no=e.ref_no left join supplier_payments p on p.company_id=:cid and p.no=e.ref_no left join records w on w.company_id=:cid and w.no=e.ref_no
        where e.company_id=:cid and l.{side}=:a and e.entry_on between :f and :t and (l.account='Bank' or l.account in (select title from records where company_id=:cid and kind='bank_account')) and e.ref_type not in ('bank_txn','bank_account') order by e.id desc limit 200""", a=a, f=x.on_date - timedelta(days=90 if wide else 30), t=x.on_date + timedelta(days=30))
    rows += [dict(no=s.no, on_date=s.on_date, memo=f"{s.title} {s.data.get('batch')}", account=bank, party=s.title, reference=s.data.get("batch"), kind="settlement", ref_id=s.id) for s in (find(ctx, "settlement", R.amount == a, R.status == "posted") if x.amount > 0 else [])]
    words, out = f"{x.title or ''} {x.data.get('reference') or ''}".lower(), []
    for c in rows:
        if c["no"] in taken or c["no"] in refused or any(o["no"] == c["no"] for o in out):
            continue
        days, why = abs((c["on_date"] - x.on_date).days), ["Same amount"]
        by_ref = any(v and len(str(v)) > 3 and str(v).lower() in words for v in (c["reference"], c["no"]))
        by_name = bool(c["party"]) and any(len(p) > 3 and p.lower() in words for p in c["party"].split())
        if by_ref:
            why.append("same reference")
        why.append("same day" if not days else f"{days} day(s) apart")
        if by_name:
            why.append("name fits")
        if c["account"] != bank:
            why.append(f"booked in {c['account']}")
        out.append(c | dict(id=len(out), days=days, by_ref=by_ref, near=days <= 7, why=", ".join(why), score=by_ref * 100 + by_name * 10 - days, amount=a))
    return sorted(out, key=lambda c: -c["score"])


def suggest(ctx, x):
    """Point at one entry only when the reference says so, or when nothing else near that day has the amount. A person confirms it."""
    c = candidates(ctx, x)
    sure, near = [i for i in c if i["by_ref"]], [i for i in c if i["near"]]
    hit = sure[0] if len(sure) == 1 else near[0] if not sure and len(near) == 1 else None
    x.data = {k: v for k, v in x.data.items() if k not in ("suggestion", "evidence", "note")}
    if hit:
        x.data = {**x.data, "suggestion": hit["no"], "evidence": hit["why"]}
    elif sure or near:
        x.data = {**x.data, "note": f"{len(sure or near)} entries have this amount. Choose the right one by its number."}
    if hit and x.status != "suggested":
        set_status(ctx, x, "suggested")
    elif not hit and x.status == "suggested":
        set_status(ctx, x, "unmatched")
    if x.amount > 0 and x.data.get("reference"):  # the provider paid another amount than the settlement says
        for s in find(ctx, "settlement", R.status == "posted", R.data["batch"].astext == x.data["reference"], R.amount != x.amount):
            s.data = {**s.data, "mismatch": f"The bank shows {x.amount:,.2f} in {x.no}, the settlement {s.amount:,.2f}"}
            notify(ctx, f"Settlement {s.no} differs from the bank", s.data["mismatch"], f"/app/doc/settlement/{s.id}", "bad", perm="bank.edit", dedupe=f"settle-gap:{s.id}:{x.id}")


def txn_new(ctx, x):
    closed(ctx, x)
    suggest(ctx, x)


def closed(ctx, x):
    r = next(iter(find(ctx, "bank_recon", R.status == "reconciled", R.data["bank"].astext == str(x.data["bank"]), R.on_date <= x.on_date, R.due_on >= x.on_date, limit=1)), None)
    if r:
        fail(f"This account is reconciled until {r.due_on:%d %b %Y} ({r.no}). Open that reconciliation again first.", 409)


def match(ctx, x, given):
    """One line can cover several entries, such as a day's cheques. Together they must make the exact amount."""
    closed(ctx, x)
    nos = [n for n in re.split(r"[,;\s]+", given.get("match_no") or x.data.get("suggestion") or "") if n]
    nos or fail("Enter the number of a receipt, a payment or a voucher.")
    if len(set(nos)) != len(nos):
        fail("A number is there twice.")
    if twice := set(nos) & used(ctx, x.id):
        fail(f"{', '.join(sorted(twice))} is already matched to another bank line.")
    total, more, settled = ZERO, [], []
    for no in nos:
        s = next(iter(find(ctx, "settlement", R.no == no, R.status == "posted")), None)
        if s:
            total, more = total + s.amount, more + re.findall(r"[\w/-]+", s.data.get("receipts") or "")
            settled.append(s)
            continue
        v = sql(ctx, "select sum(l.debit-l.credit) v from journal_entries e join journal_lines l on l.entry_id=e.id where e.company_id=:cid and e.ref_no=:no and (l.account='Bank' or l.account in (select title from records where company_id=:cid and kind='bank_account' and id=:b))", no=no, b=int(x.data["bank"]))[0]["v"]
        if v is None:
            fail(f"There is no receipt, payment or voucher numbered {no} on this bank account.")
        total += v
    if total != x.amount:
        fail(f"{', '.join(nos)} makes {total:,.2f}, and the bank line is {x.amount:,.2f}. Match the exact amount, or post the difference with a voucher first.")
    x.data = {k: v for k, v in x.data.items() if k != "note"} | {"match_no": ", ".join(nos), "matches": [*nos, *more], "matched_by": ctx.user.name}
    for s in settled:
        set_status(ctx, s, "received", x.no)


def refuse(ctx, x, given):
    x.data = {**x.data, "refused": [*(x.data.get("refused") or []), x.data.get("suggestion")]}
    set_status(ctx, x, "unmatched", given.get("reason"))
    suggest(ctx, x)


def undo(ctx, x):
    closed(ctx, x)
    if x.posted_at:
        fail("This line has its own entry in the books. Reverse it with a voucher.")
    for no in x.data.get("matches") or []:
        for s in find(ctx, "settlement", R.no == no, R.status == "received"):
            set_status(ctx, s, "posted", "The match was undone")
    x.data = {k: v for k, v in x.data.items() if k not in ("match_no", "matches", "matched_by", "suggestion", "evidence")}


def txn_panel(ctx, x):
    if x.status not in ("unmatched", "suggested"):
        return []
    rows = candidates(ctx, x, True)[:12]
    return [dict(title="What it could be", columns=[col("no", "Number"), col("on_date", "Date", "date"), col("party", "Party"), col("amount", "Amount", "money"), col("why", "What speaks for it")], rows=rows)] if rows else []


def imported(ctx, bank, name, rows):
    """Each file that was read, with the lines that did not fit, so that a repeat import is safe."""
    n = lambda *s: sum(r["state"] in s for r in rows)
    b = ctx.db.get(R, bank)
    x = make(ctx, "bank_import", title=(name or "Statement")[:200], parent_id=bank, on_date=date.today(), new=n("new"), already=n("already here"), problems=n("problem", "invalid"), failed=[dict(row=r["row"], note=r["note"], about=r["about"]) for r in rows if r["state"] in ("problem", "invalid")][:200])
    emit(ctx.db, ctx.cid, "bank.txn.imported", x.id)
    if x.data["problems"]:
        notify(ctx, f"{x.data['problems']} statement line(s) could not be read", f"{b.title}: {x.title}", f"/app/doc/bank_import/{x.id}", "warn", perm="bank.edit")


# ---------------------------------------------------------------- reconciliation
BOOK = """select e.id, e.entry_on on_date, e.ref_no as no, e.memo, l.debit-l.credit amount from journal_entries e join journal_lines l on l.entry_id=e.id where e.company_id=:cid and l.account=:acc and e.entry_on<=:b"""


def recon_work(ctx, x):
    """Bank balance and book balance on the last day, and every line that only one of them has."""
    if x.due_on < x.on_date:
        fail("The last day is before the first.")
    bank = ctx.db.get(R, int(x.data["bank"]))
    if o := next(iter(find(ctx, "bank_recon", R.id != (x.id or 0), R.status.not_in(("cancelled",)), R.data["bank"].astext == str(bank.id), R.on_date <= x.due_on, R.due_on >= x.on_date, limit=1)), None):
        fail(f"{o.no} already covers some of these days.", 409)
    x.title = f"{bank.title}, {x.on_date:%d %b} to {x.due_on:%d %b %Y}"
    seen = {}
    for t in find(ctx, "bank_txn", R.status == "matched", R.data["bank"].astext == str(bank.id), limit=100000):
        for no in [t.no, *(t.data.get("matches") or [t.data.get("match_no")])]:  # its own entry carries the line's number
            seen[no] = t.on_date
    book = sql(ctx, BOOK + " order by e.entry_on, e.id", acc=bank.title, b=x.due_on)
    only_book = [dict(on_date=r["on_date"].isoformat(), no=r["no"], memo=r["memo"], amount=float(r["amount"])) for r in book if r["amount"] and r["no"] != bank.no and not (r["no"] in seen and seen[r["no"]] <= x.due_on)]
    # a line matched to something the books enter only later is still a difference on this day
    later = {r["no"]: r for r in book}
    loose = [t for t in find(ctx, "bank_txn", R.status.in_(("unmatched", "suggested", "matched")), R.data["bank"].astext == str(bank.id), R.on_date <= x.due_on, order=R.on_date, limit=100000) if t.status != "matched" or not any(no in later for no in [t.no, *(t.data.get("matches") or [t.data.get("match_no")])])]
    only_bank = [dict(on_date=t.on_date.isoformat(), no=t.no, memo=t.title, amount=float(t.amount), state=t.status) for t in loose]
    books = sum((r["amount"] for r in book), ZERO)
    gap = x.amount - books - sum((D(str(r["amount"])) for r in only_bank), ZERO) + sum((D(str(r["amount"])) for r in only_book), ZERO)
    lines = ctx.db.scalars(select(R.data["balance"].astext).where(R.company_id == ctx.cid, R.kind == "bank_txn", R.data["bank"].astext == str(bank.id), R.on_date <= x.due_on, R.data["balance"].astext.is_not(None)).order_by(R.on_date.desc(), R.id.desc()).limit(1)).first()
    x.data = {**x.data, "book_balance": float(books), "difference": float(r2(gap)), "imported_balance": float(lines) if lines else None, "matched": sum(1 for t in find(ctx, "bank_txn", R.status == "matched", R.data["bank"].astext == str(bank.id), R.on_date.between(x.on_date, x.due_on), limit=100000)), "only_bank": only_bank, "only_book": only_book, "taken_on": date.today().isoformat()}


def recon_ready(ctx, x):
    recon_work(ctx, x)
    d = x.data
    if d["only_bank"]:
        fail(f"{len(d['only_bank'])} bank line(s) have no entry in the books yet. Match or post them first.")
    if d["difference"]:
        fail(f"{d['difference']:,.2f} is not explained by the open entries. Check the closing balance and the lines; nothing is written off by itself.")
    return True


def recon_panels(ctx, x):
    c = [col("on_date", "Date", "date"), col("no", "Number"), col("memo", "About"), col("amount", "Amount", "money")]
    n = lambda rows: [dict(id=i, **r) for i, r in enumerate(rows or [])]
    return [dict(title="Only on the bank statement", columns=[*c, col("state", "Status", "status")], rows=n(x.data.get("only_bank")[:300] if x.data.get("only_bank") else [])), dict(title="Only in the books, not at the bank yet", columns=c, rows=n((x.data.get("only_book") or [])[:300]))]


def recon_done(ctx, x, _=None):
    recon_ready(ctx, x)
    notify(ctx, f"Reconciled: {x.title}", "", f"/app/doc/bank_recon/{x.id}", "good", perm="bank.edit")


def recon_again(ctx, x, given):
    if o := next(iter(find(ctx, "bank_recon", R.status == "reconciled", R.data["bank"].astext == str(x.data["bank"]), R.on_date > x.due_on, limit=1)), None):
        fail(f"A later period is reconciled ({o.no}). Open that one first.", 409)
    notify(ctx, f"Reconciliation opened again: {x.title}", given["reason"][:300], f"/app/doc/bank_recon/{x.id}", "warn", perm="accounts.approve")


# ---------------------------------------------------------------- cheques and settlements
def cheque_check(ctx, x):
    side = x.customer_id if x.data["direction"] == "received" else x.supplier_id
    side or fail("Choose the customer of a received cheque, or the supplier of an issued one.")
    no = re.sub(r"\D", "", x.data.get("cheque_no") or "")
    if o := next((c for c in find(ctx, "cheque", R.id != (x.id or 0), R.status.not_in(("cancelled", "bounced")), R.data["direction"].astext == x.data["direction"], R.data["cheque_no"].astext == x.data["cheque_no"], R.customer_id == x.customer_id if x.customer_id else R.supplier_id == x.supplier_id)), None):
        fail(f"Cheque {no or x.data['cheque_no']} is already here as {o.no}.", 409)


def cheque_cancel(ctx, x, given):
    if x.data.get("receipt_no") and ctx.db.scalar(select(m.Receipt.id).where(m.Receipt.company_id == ctx.cid, m.Receipt.no == x.data["receipt_no"], m.Receipt.status == "posted")):
        fail("A posted receipt stands behind this cheque. Use Returned unpaid, which also reverses the receipt.")


def bounce(ctx, x, given):
    from .books import cheque_bounce
    cheque_bounce(ctx, x, given)
    x.data = {**x.data, "returned_on": date.today().isoformat()}
    emit(ctx.db, ctx.cid, "cheque.bounced", x.id)
    if x.data["direction"] == "issued":
        notify(ctx, f"Our cheque {x.data.get('cheque_no')} was returned", "The payment stays in the books until a voucher reverses it.", f"/app/doc/cheque/{x.id}", "bad", perm="accounts.view")


def cheque_tell(ctx, x, given):
    """The letter about a returned cheque, by e-mail to the customer. Only when a person presses it, and once."""
    k = ctx.db.get(m.Customer, x.customer_id)
    if x.data.get("told_on"):
        fail("The customer was already told.", 409)
    if not k.email:
        fail(f"{k.name} has no e-mail address.")
    charge = f"\nReturn charge: Rs. {D(str(x.data['charge'])):,.2f}" if x.data.get("charge") else ""
    ctx.db.add(m.OutboxMessage(company_id=ctx.cid, to_address=k.email, subject=f"Cheque {x.data.get('cheque_no')} was returned unpaid", body=f"Dear {k.name},\n\nYour cheque {x.data.get('cheque_no')} dated {x.on_date:%d %b %Y} for Rs. {x.amount:,.2f} was returned unpaid by the bank.{charge}\nPlease arrange the payment, or contact us if you have already paid.\n\n{ctx.company.name}"))
    x.data = {**x.data, "told_on": date.today().isoformat(), "told_at": k.email}
    return {"message": f"The notice to {k.email} is waiting to be sent."}


def settlement_check(ctx, x):
    d = x.data
    x.amount = r2(d.get("gross")) - r2(d.get("refunds")) - r2(d.get("charges")) - r2(d.get("charge_gst"))
    if x.amount < 0:
        fail("Refunds and charges are more than what was collected.")
    if r2(d.get("refunds")) and not d.get("refund_account"):
        fail("Say which account the refunds go against.", fields={"refund_account": "Needed with refunds."})


def settlement_post(ctx, x, _):
    """Receipts were posted in full when customers paid, so the provider's charges and the refunds are left to book."""
    from .books import CHARGES, IN_TAX, money_account, ref
    from .engine import post_once
    from .ledger import journal
    post_once(x)
    c, g, back = r2(x.data.get("charges")), r2(x.data.get("charge_gst")), r2(x.data.get("refunds"))
    journal(ctx, ref(x), f"settlement:{x.id}", [(CHARGES, c, 0, x.title), (IN_TAX, g, 0, None), (x.data.get("refund_account") or CHARGES, back, 0, x.title), (money_account(ctx, x.data.get("account")), 0, c + g + back, None)], f"{x.title} charges and refunds", x.on_date)


# ---------------------------------------------------------------- what the regular check tells people
def remind(ctx):
    t, late = date.today(), int(ctx.setting("bank_match_days"))
    if n := sql(ctx, "select count(*) n from records where company_id=:cid and kind='bank_txn' and status in ('unmatched','suggested') and on_date<:d", d=t - timedelta(days=late))[0]["n"]:
        notify(ctx, f"{n} bank line(s) not matched for more than {late} days", "", "/app/m/bank_txn?status=unmatched,suggested", "warn", perm="bank.edit", dedupe=f"bank-late:{t}")
    for s in find(ctx, "settlement", R.status == "posted", R.on_date < t - timedelta(days=late), limit=100):
        notify(ctx, f"Settlement {s.no} is not in the bank yet", f"{s.title}, {s.amount:,.2f}", f"/app/doc/settlement/{s.id}", "warn", perm="bank.edit", dedupe=f"settle-late:{s.id}")
    for c in find(ctx, "cheque", R.status == "in_hand", R.on_date <= t, limit=100):
        notify(ctx, f"Cheque {c.data.get('cheque_no')} can be deposited" if c.data["direction"] == "received" else f"Cheque {c.data.get('cheque_no')} is due", f"{c.amount:,.2f}", f"/app/doc/cheque/{c.id}", perm="bank.edit", dedupe=f"cheque-due:{c.id}")


# ---------------------------------------------------------------- the dashboard
def options(ctx):
    return [dict(key="account", label="Bank account", options=[dict(value=b.id, label=b.title) for b in find(ctx, "bank_account", order=R.title)])]


DUE = """due as (select greatest(i.due_on,current_date) d, i.total-i.paid-i.credited v, 'Customer invoices' what from sales_invoices i where i.company_id=:cid and i.total>i.paid+i.credited
  union all select greatest(coalesce(due_on,invoice_on),current_date), -(total-paid-debited), 'Supplier invoices' from supplier_invoices where company_id=:cid and status in ('posted','part_paid')
  union all select greatest(due_on,current_date), case when data->>'direction'='to_pay' then -amount else amount end, 'Payment calendar' from records where company_id=:cid and kind='commitment' and status='planned')"""


def board(ctx, a, b, f):
    from . import books
    from .boards_api import AMOUNT, DUE as DUE_, STATE, TITLE, latest, rec, table
    from .dash_api import kpi
    one, M = f.get("account"), "/app/m"
    pick, args = (" and r.data->>'bank'=:acc", {"acc": str(one)}) if one else ("", {})
    banks = sql(ctx, f"""with {books.ACC_SQL} select acc.name, b.id, b.no, b.data->>'account_no' number, coalesce((select sum(l.debit-l.credit) from journal_lines l join journal_entries e on e.id=l.entry_id where e.company_id=:cid and l.account=acc.name),0) books,
        s.balance, s.on_date, (select max(i.created_at) from records i where i.company_id=:cid and i.kind='bank_import' and i.parent_id=b.id) imported, (select count(*) from records t where t.company_id=:cid and t.kind='bank_txn' and t.data->>'bank'=b.id::text and t.status in ('unmatched','suggested')) loose,
        (select max(z.due_on) from records z where z.company_id=:cid and z.kind='bank_recon' and z.status='reconciled' and z.data->>'bank'=b.id::text) until
        from acc left join records b on b.company_id=:cid and b.kind='bank_account' and b.title=acc.name left join lateral (select (t.data->>'balance')::numeric balance, t.on_date from records t where t.company_id=:cid and t.kind='bank_txn' and t.data->>'bank'=b.id::text and t.data->>'balance' is not null order by t.on_date desc, t.id desc limit 1) s on true where acc.grp in ('bank','cash') order by b.id nulls last, 1""")
    if one:
        banks = [x for x in banks if x["id"] == one]
    rows = [dict(name=x["name"], number=masked(x["number"]) or None, bank=x["balance"], asof=x["on_date"], books=x["books"], gap=x["balance"] - x["books"] if x["balance"] is not None else None, loose=x["loose"] if x["id"] else None, until=x["until"], imported=x["imported"], link=f"/app/doc/bank_account/{x['id']}" if x["id"] else "/app/reports?key=cash_book") for x in banks]
    held = sum((x["books"] for x in banks), ZERO)
    flow = sql(ctx, f"with {DUE} select k as days, coalesce(sum(v) filter (where v>0 and d<=current_date+k),0) inn, coalesce(-sum(v) filter (where v<0 and d<=current_date+k),0) outt from (values (0),(1),(7),(15),(30),(45)) h(k) left join due on true group by 1 order by 1")
    ahead = [dict(when={0: "Due today or late", 1: "Until tomorrow", 7: "Within 7 days"}.get(x["days"], f"Within {x['days']} days"), inn=x["inn"], outt=x["outt"], left=held + x["inn"] - x["outt"]) for x in flow]
    weeks = sql(ctx, f"with {DUE} select g w, coalesce(sum(v) filter (where v>0),0) inn, coalesce(-sum(v) filter (where v<0),0) outt from generate_series(0,6) g left join due on (d-current_date)/7=g group by 1 order by 1")
    run, plan = held, []
    for w in weeks:
        run += w["inn"] - w["outt"]
        plan.append(dict(week="This week" if not w["w"] else f"In {w['w']} week{'s' if w['w'] > 1 else ''}", inn=w["inn"], outt=w["outt"], left=run))
    n = lambda kind, st, v="count(*)", more="true": rec(ctx, kind, f"r.status in ({st}) and {more}{pick if kind in ('bank_txn', 'cheque', 'bank_recon') else ''}", v, **(args if kind in ("bank_txn", "cheque", "bank_recon") else {}))
    loose, gate = n("bank_txn", "'unmatched','suggested'"), sql(ctx, "select status, count(*) n, sum((data->>'gross')::numeric) gross, sum(coalesce((data->>'refunds')::numeric,0)) refunds, sum(coalesce((data->>'charges')::numeric,0)) fees, sum(coalesce((data->>'charge_gst')::numeric,0)) tax, sum(amount) net from records where company_id=:cid and kind='settlement' and status<>'cancelled' and on_date between :a and :b group by 1 order by 1", a=a, b=b)
    cheques = sql(ctx, f"select r.data->>'direction' way, r.status, count(*) n, sum(r.amount) amount from records r where r.company_id=:cid and r.kind='cheque' {pick} group by 1,2 order by 1,2", **args)
    return [kpi("cash", "Cash and bank in the books", held, "/app/reports?key=bank_vs_books", "landmark", "money"), kpi("get", "Due in, 30 days", next(x["inn"] for x in flow if x["days"] == 30), "/app/bank/receivables", "arrow-down-left", "money"), kpi("pay", "Due out, 30 days", next(x["outt"] for x in flow if x["days"] == 30), "/app/bank/payables", "arrow-up-right", "money"),
            kpi("loose", "Bank lines to match", loose, f"{M}/bank_txn?status=unmatched,suggested", "link", tone="warn" if loose else None, hint=f"{n('bank_txn', chr(39) + 'suggested' + chr(39)):.0f} have a suggestion"), kpi("matched", "Matched in the period", n("bank_txn", "'matched'", more=f"r.on_date between '{a}' and '{b}'"), f"{M}/bank_txn?status=matched", "badge-check"),
            kpi("hand", "Cheques in hand", n("cheque", "'in_hand'", "sum(r.amount)"), f"{M}/cheque?status=in_hand", "banknote", "money"), kpi("bounce", "Cheques returned", n("cheque", "'bounced'", more="r.on_date>current_date-90"), f"{M}/cheque?status=bounced", "triangle-alert", hint="Last 90 days"),
            kpi("settle", "Settlements not in the bank", n("settlement", "'draft','posted'"), f"{M}/settlement?status=draft,posted", "credit-card"), kpi("recon", "Reconciliations to approve", n("bank_recon", "'pending_approval'"), f"{M}/bank_recon?status=pending_approval", "stamp"),
            kpi("loans", "Loans and limits", n("loan", "'active'", "sum(r.amount)", "r.data->>'type'<>'Fixed deposit'"), f"{M}/loan", "hand-coins", "money")], [
        table("Each account: the bank and the books", ["name|Account|text", "number|Number|text", "bank|Last statement balance|money", "asof|Statement date|date", "books|Balance in the books|money", "gap|Difference|money", "loose|Lines to match|qty", "until|Reconciled until|date", "imported|Last import|datetime"], rows, wide=True),
        table("What is held and what is expected", ["when|Until|text", "inn|Expected in|money", "outt|Expected out|money", "left|Would be left|money"], ahead), table("Expected week by week", ["week|Week|text", "inn|Expected in|money", "outt|Expected out|money", "left|Would be left|money"], plan),
        latest(ctx, "bank_txn", "Bank lines", ["day|Date|date|r.on_date", TITLE, "refno|Reference|text|r.data->>'reference'", AMOUNT, "hint|Suggested|text|r.data->>'suggestion'", STATE], f"r.on_date between :a and :b{pick}", "(r.status in ('unmatched','suggested')) desc, r.on_date desc", limit=15, a=a, b=b, **args),
        table("Cheques", ["way|Direction|status", "status|Status|status", "n|How many|qty", "amount|Amount|money"], [c | {"link": f"{M}/cheque?status={c['status']}&direction={c['way']}"} for c in cheques], f"{M}/cheque"), latest(ctx, "cheque", "Cheques to deposit or clear", ["no_|Cheque|text|r.data->>'cheque_no'", "party|Party|text|coalesce(k.name,s.name)", "day|Date|date|r.on_date", AMOUNT, STATE], f"r.status in ('in_hand','deposited'){pick}", "r.on_date", **args),
        table("Card and UPI settlements", ["status|Status|status", "n|How many|qty", "gross|Collected|money", "refunds|Refunds|money", "fees|Charges|money", "tax|GST|money", "net|To the bank|money"], [g | {"link": f"{M}/settlement?status={g['status']}"} for g in gate], f"{M}/settlement"), latest(ctx, "settlement", "Settlements that differ from the bank", [TITLE, AMOUNT, "gap|What differs|text|r.data->>'mismatch'"], "r.data->>'mismatch' is not null and r.status='posted'"),
        latest(ctx, "bank_recon", "Reconciliations", [TITLE, "gap|Not explained|money|(r.data->>'difference')::numeric", STATE], f"r.status<>'cancelled'{pick}", **args), latest(ctx, "bank_import", "Statements imported", [TITLE, "new|New|qty|(r.data->>'new')::numeric", "had|Already here|qty|(r.data->>'already')::numeric", "bad|Not readable|qty|(r.data->>'problems')::numeric"]),
        latest(ctx, "commitment", "Payment calendar", [TITLE, DUE_, AMOUNT, "way|Direction|status|r.data->>'direction'"], "r.status='planned'", "r.due_on"), latest(ctx, "loan", "Loans and deposits", [TITLE, "type|Type|text|r.data->>'type'", AMOUNT, "ends|Ends|date|r.due_on"], "r.status='active'", "r.due_on nulls last")]
