"""D14, the auditor's read-only workspace. An auditor needs an access grant that names the years and the parts of the books.
Every write is refused here, on the server, whatever the screen shows. What an auditor opens and downloads is written down."""
import io
import os
import re
import zipfile
from datetime import date, timedelta
from types import SimpleNamespace

from fastapi import APIRouter, BackgroundTasks, Body
from sqlalchemy import select

from . import models as m
from .core import Ctx, build_ctx, fail, need, notify, now, set_status
from .db import SessionLocal, settings
from .engine import R, find, make
from .mis import q

api = APIRouter()
PARTS = {"books": {"accounts.view", "report.accounts", "asset.view"}, "gst": {"report.accounts"}, "tds": {"report.accounts"}, "bank": {"bank.view", "report.bank"}, "sales": {"order.view", "customer.view", "report.sales"},
         "purchase": {"po.view", "pinvoice.view", "supplier.view", "report.purchase"}, "stock": {"stock.view", "stock.cost", "report.inventory"}, "people": {"report.hr"}, "trail": {"report.audit"}}
ALWAYS = {"audit.view", "audit.remark", "product.view"}
GST = {"gst_sales", "gst_purchases", "gst_summary", "hsn_summary", "itc_register", "einvoice_register", "eway_register", "gst_return_register", "gst_gaps"}
TDS = {"tds_register", "tds_party", "tds_section", "tds_challans", "tds_books"}
YEARS = [f"{y}-{(y + 1) % 100:02d}" for y in range(2020, 2036)]
MAY_WRITE = re.compile(r"/api/(auth/|notifications|push|audit/packs$|m/finding(/|$)|m/audit_pack/\d+/do/)")
SELF_CHECKED = re.compile(r"/api/(auth|notifications|live|push|lookups|registers|reports|boards|m/|docs/|pdf/|admin/audit|audit/|invoices|orders|journals|accounts/journals|supplier-invoices|quotations|purchase-orders|products|search)")


def year(name):
    y = int(name[:4])
    return date(y, 4, 1), date(y + 1, 3, 31)


def year_of(d):
    y = d.year - (d.month < 4)
    return f"{y}-{(y + 1) % 100:02d}"


def joined(years):
    """Years that follow each other count as one stretch."""
    out = []
    for a, b in sorted(year(y) for y in years):
        if out and out[-1][1] + timedelta(days=1) == a:
            out[-1] = (out[-1][0], b)
        else:
            out.append((a, b))
    return out


def grant_of(ctx):
    t = date.today()
    return next((g for g in find(ctx, "audit_grant", R.user_id == ctx.uid, R.status == "active") if (not g.on_date or g.on_date <= t) and (not g.due_on or g.due_on >= t)), None)


def gate(ctx, request):
    """Runs before every request of an auditor."""
    path, reads = request.url.path, request.method in ("GET", "HEAD", "OPTIONS")
    g = grant_of(ctx)
    if not reads and not MAY_WRITE.match(path):
        from .engine import REG
        k = re.match(r"/api/m/(\w+)", path)
        if not (g and g.data["access"] == "internal" and k and k[1] in REG and REG[k[1]].own is True and k[1] != "voucher"):  # a colleague's own leave and attendance
            fail("An auditor's access is read-only.", 403)
    ctx.years, ctx.parts = joined(g.data["years"]) if g else [], set(g.data["parts"]) if g else set()
    ctx.perms &= ALWAYS.union(*(PARTS[p] for p in ctx.parts)) if g else set()
    ctx.grant = g
    if not g:
        if not re.match(r"/api/(auth|notifications|live|push|lookups|registers)", path):
            fail("Nobody has given you access to this company's books, or your access has ended. Ask the owner for an audit access.", 403)
        return
    p = request.query_params
    if p.get("from") or p.get("to"):
        try:
            a = date.fromisoformat(p.get("from") or p["to"])
            b = date.fromisoformat(p.get("to") or p["from"])
        except ValueError:
            fail("Choose two dates.")
        ctx.window(a, b, True)
    elif not SELF_CHECKED.match(path) and not ctx.in_years(date.today()):
        fail("This page shows today's position, and today is outside the years you may see.", 403)
    if reads and (p.get("export") or re.match(r"/api/(reports/|docs/|pdf/|boards/|files/|attachments/|audit/packs/)", path)):
        ctx.db.execute(m.AuditLog.__table__.insert(), [dict(at=now(), company_id=ctx.cid, user_id=ctx.uid, action="download" if p.get("export") or "/pdf/" in path or "/file" in path else "view", entity="audit_access", changes={"path": path[4:200], **{k: p[k][:60] for k in ("from", "to", "export") if p.get(k)}}, ip=ctx.db.info.get("ip"))])


def grant_check(ctx, x):
    role = ctx.db.scalar(select(m.Role.key).join(m.EmployeeProfile, m.EmployeeProfile.role_id == m.Role.id).where(m.EmployeeProfile.company_id == ctx.cid, m.EmployeeProfile.user_id == x.user_id))
    if role != "auditor":
        fail("Only a person with the role Auditor gets an audit access.", fields={"user_id": "Choose an auditor."})
    if not x.data.get("years") or not x.data.get("parts"):
        fail("Choose at least one financial year and one part of the books.")
    if x.data["access"] == "external" and not x.due_on:
        fail("The access of an external auditor needs a last day.", fields={"due_on": "This is needed."})
    if find(ctx, "audit_grant", R.user_id == x.user_id, R.status == "active", R.id != (x.id or 0), limit=1):
        fail("This person already has an access. End it, or change it.", 409)
    x.title = f"{ctx.db.get(m.User, x.user_id).name}: {', '.join(x.data['years'])}"


# ---------------------------------------------------------------- export packs
PACKS = {"financial": ["trial_balance_full", "trial_balance", "trading_account", "profit_loss", "profit_compare", "balance_sheet", "ledger", "day_book", "party_ledger", "supplier_ledger", "voucher_register", "expense_summary", "asset_register"],
         "gst": ["gst_sales", "gst_purchases", "gst_summary", "hsn_summary", "itc_register", "einvoice_register", "eway_register", "gst_return_register", "gst_gaps"],
         "tds": ["tds_register", "tds_party", "tds_section", "tds_challans", "tds_books"], "evidence": ["trail_register", "approval_register", "finding_register", "access_register"]}
NEED = {"financial": "books", "gst": "gst", "tds": "tds", "evidence": "trail"}


@api.post("/audit/packs", tags=["Audit"])
def ask_pack(later: BackgroundTasks, year_: str = Body(alias="year"), parts: list[str] = Body(min_length=1), format: str = Body("xlsx"), start: date | None = Body(None, alias="from"), end: date | None = Body(None, alias="to"), ctx: Ctx = need("audit.view")):
    """Asks for a pack. It is made in the background and stays for a few days."""
    if year_ not in YEARS or set(parts) - PACKS.keys() or format not in ("xlsx", "pdf"):
        fail("Choose a financial year, what goes in, and PDF or Excel.")
    a, b = year(year_)
    a, b = start or a, end or b
    if not (year(year_)[0] <= a <= b <= year(year_)[1]):
        fail("The dates have to be inside the financial year.")
    ctx.window(a, b, True)
    if ctx.years is not None and (no := [p for p in parts if NEED[p] not in ctx.parts]):
        fail(f"Your access does not cover {', '.join(no)}.", 403)
    if ctx.years is None:
        ctx.require("report.accounts")
    if len(find(ctx, "audit_pack", R.user_id == ctx.uid, R.status == "queued")) >= 3:
        fail("Three packs are being made already. Wait for them first.", 429)
    x = make(ctx, "audit_pack", title=f"Audit pack {year_}", user_id=ctx.uid, year=year_, parts=parts, format=format, on_date=a, due_on=b, asked=now().isoformat(timespec="minutes"))
    later.add_task(build_pack, ctx.uid, ctx.cid, x.id)
    return {"id": x.id, "no": x.no, "message": "The pack is being made. It appears in the list of audit packs."}


def place_of(x):
    return settings.storage / "packs" / f"{x.company_id}-{x.id}.zip"


def build_pack(uid, cid, id):
    from .reports_api import REPORTS, run
    with SessionLocal() as db:
        ctx = build_ctx(db, uid, cid)
        if ctx.role.key == "auditor":  # the same limits as on the screen
            gate(ctx, SimpleNamespace(url=SimpleNamespace(path="/api/audit/packs"), method="GET", query_params={}))
        x = ctx.get(m.Record, id, lock=True)
        d = x.data
        buf, done, left = io.BytesIO(), [], []
        try:
            asked = SimpleNamespace(query_params={"from": x.on_date.isoformat(), "to": x.due_on.isoformat()})
            with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
                for p in d["parts"]:
                    for k in PACKS[p]:
                        r = REPORTS[k]
                        if not ctx.can(f"report.{r['area']}") or (r["cost"] and not ctx.can("stock.cost")):
                            left.append(r["title"])
                            continue
                        z.writestr(f"{p}/{k}.{d['format']}", run(k, asked, d["format"], ctx).body)
                        done.append(r["title"])
                z.writestr("ABOUT.txt", f"{ctx.company.name}\n{x.no}, financial year {d['year']}, {x.on_date:%d %b %Y} to {x.due_on:%d %b %Y}\nMade by {ctx.user.name} on {now():%d %b %Y %H:%M}\n\n" + "\n".join(done) + ("\n\nNot in it, because the access does not cover it:\n" + "\n".join(left) if left else "") + "\n\nThese are records from the ERP. They are not a statutory filing.\n")
            os.makedirs(place_of(x).parent, exist_ok=True)
            place_of(x).write_bytes(buf.getvalue())
            x.data = {**d, "reports": len(done), "size_kb": round(len(buf.getvalue()) / 1024, 1), "until": (date.today() + timedelta(days=int(ctx.setting("pack_days")))).isoformat()}
            set_status(ctx, x, "ready")
            notify(ctx, f"{x.no} is ready", x.title, f"/app/doc/audit_pack/{x.id}", "good", users=[uid])
        except Exception as e:
            db.rollback()
            x = ctx.get(m.Record, id, lock=True)
            x.data = {**x.data, "error": "The pack could not be made. Ask for it again, for a shorter time."}
            set_status(ctx, x, "failed", type(e).__name__)
        db.commit()


@api.get("/audit/packs/{id}/file", tags=["Audit"])
def pack_file(id: int, ctx: Ctx = need("audit.view")):
    """Only for the person who asked for it, or for those who approve in Accounts; not after its last day."""
    from .export import attach
    x = ctx.get(m.Record, id, lock=True)
    if x.kind != "audit_pack" or (x.user_id != ctx.uid and (ctx.years is not None or not ctx.can("accounts.approve"))):
        fail("Not found", 404)
    if x.status != "ready" or x.data["until"] < date.today().isoformat() or not place_of(x).exists():
        fail("This pack is no longer here. Ask for a new one.", 410)
    x.data = {**x.data, "downloads": int(x.data.get("downloads") or 0) + 1, "last_download": now().isoformat(timespec="minutes")}
    return attach(place_of(x).read_bytes(), f"{x.no.replace('/', '-')}.zip", "application/zip")


def remind(ctx):
    t = date.today().isoformat()
    for x in find(ctx, "audit_pack", R.status.in_(("ready", "queued"))):
        if (x.status == "ready" and (x.data.get("until") or "") < t) or (x.status == "queued" and x.created_at < now() - timedelta(hours=1)):
            place_of(x).unlink(missing_ok=True)
            set_status(ctx, x, "ended" if x.status == "ready" else "failed")
    for g in find(ctx, "audit_grant", R.status == "active", R.due_on < date.today()):
        set_status(ctx, g, "ended", "The last day has passed")


# ---------------------------------------------------------------- the audit trail
KIND = {"master": "products product_categories product_units product_photos customers customer_contacts suppliers supplier_contacts warehouses warehouse_locations price_lists price_list_items branches departments lead_sources", "financial": "journal_entries journal_lines sales_invoices sales_invoice_items supplier_invoices supplier_invoice_items receipts receipt_allocations supplier_payments",
        "approval": "approval_requests approval_rules", "access": "users employee_profiles roles role_permissions sessions password_resets teams audit_access", "configuration": "companies pipeline_stages", "document": "attachments", "integration": "outbox_messages"}
OF_RECORD = {"voucher": "voucher note", "configuration": "workflow automation period bank_account warranty_rule leave_rule assignment_rule", "integration": "integration connector event api_key source_map", "access": "audit_grant access_review", "approval": "workflow_run"}
SOURCE = {"sales_orders": "order", "sales_invoices": "invoice", "quotations": "quotation", "purchase_orders": "po", "supplier_invoices": "supplier_invoice", "receipts": "receipt", "goods_receipts": "grn", "purchase_requisitions": "requisition"}


# ---------------------------------------------------------------- the dashboard
def options(ctx):
    t = date.today()
    ys = [y for y in YEARS if any(a <= year(y)[0] and year(y)[1] <= b for a, b in ctx.years)] if ctx.years is not None else [year_of(date(t.year - i, t.month, 1)) for i in range(4)]
    return [dict(key="year", label="Financial year", options=[dict(value=y, label=y) for y in sorted(ys, reverse=True)])]


def board(ctx, a, b, f):
    from . import mis
    from .boards_api import DUE, STATE, TITLE, bars, latest, rec, table
    from .books import TDS as TDS_ACC
    from .dash_api import kpi
    from .mis import one
    from .reports_api import REPORTS
    if f.get("year"):
        a, b = year(f["year"])
        b = min(b, date.today()) if a <= date.today() else b
    a, b = ctx.window(a, b)
    see, when, D_ = (lambda p: ctx.years is None or p in ctx.parts), f"&from={a}&to={b}", dict(a=a, b=b)
    rep = lambda k: f"/app/reports?key={k}{when}"
    g = getattr(ctx, "grant", None)
    K, P = [], [table("Your access", ["what|What|text", "say|Details|text"], [dict(what="Company", say=ctx.company.name), dict(what="Person", say=f"{ctx.user.name}, {ctx.role.name}"), dict(what="Access", say=f"{g.data['access'].capitalize()} auditor, read-only" if g else "Through your own role"), dict(what="Financial years", say=", ".join(g.data["years"]) if g else "All"), dict(what="Parts", say=", ".join(g.data["parts"]) if g else "All"), dict(what="Until", say=f"{g.due_on:%d %b %Y}" if g and g.due_on else "No last day"), dict(what="Figures shown", say=f"{a:%d %b %Y} to {b:%d %b %Y}")])]
    if see("books"):
        t = q(ctx, "select coalesce(sum(l.debit),0) d, coalesce(sum(l.credit),0) c, count(distinct e.id) n from journal_lines l join journal_entries e on e.id=l.entry_id where e.company_id=:cid and e.entry_on between :a and :b", **D_)[0]
        loose = one(ctx, "select (select count(*) from records where company_id=:cid and kind in ('voucher','note','tds','tds_challan','settlement') and status in ('draft','pending_approval') and on_date between :a and :b)+(select count(*) from supplier_invoices where company_id=:cid and status not in ('posted','part_paid','paid','rejected','cancelled') and invoice_on between :a and :b)", **D_)
        K += [kpi("dr", "Total debit", t["d"], rep("trial_balance_full"), "scale", "money"), kpi("cr", "Total credit", t["c"], rep("trial_balance_full"), "scale", "money"), kpi("diff", "Trial balance difference", t["d"] - t["c"], rep("trial_balance_full"), "badge-check", "money", tone="good" if t["d"] == t["c"] else "bad"), kpi("jv", "Entries in the books", t["n"], rep("day_book"), "book"), kpi("loose", "Not posted yet", loose, rep("voucher_register"), "hourglass", tone="warn" if loose else None)]
        P.append(table("Financial statements", ["name|Statement|text", "help|What it shows|text"], [dict(name=REPORTS[k]["title"], help=REPORTS[k]["help"], link=rep(k)) for k in ("trial_balance_full", "trading_account", "profit_loss", "profit_compare", "balance_sheet", "ledger", "day_book", "party_ledger", "supplier_ledger", "expense_register")]))
        gaps = mis.checks(ctx) if ctx.in_years(date.today()) else []
        P.append(table("Registers against the books", ["name|Check|text", "register|Register|money", "books|Books|money", "gap|Difference|money"], gaps))
        odd = lambda title, s, link: dict(name=title, value=int(one(ctx, s, **D_)), link=link)
        tests = [odd("Journals that do not balance", "select count(*) from (select e.id from journal_entries e join journal_lines l on l.entry_id=e.id where e.company_id=:cid and e.entry_on between :a and :b group by 1 having abs(sum(l.debit)-sum(l.credit))>0.005) x", rep("day_book")), odd("Orders released over the credit limit", "select count(*) from sales_orders where company_id=:cid and credit_override_by is not null and order_on between :a and :b", "/app/sales/orders"),
                 odd("Entries dated before the day they were made by over 7 days", "select count(*) from journal_entries where company_id=:cid and entry_on<created_at::date-7 and entry_on between :a and :b", rep("day_book")), odd("Customers without GSTIN billed over 50,000", "select count(distinct k.id) from sales_invoices i join customers k on k.id=i.customer_id where i.company_id=:cid and i.total>50000 and k.gstin is null and i.invoice_on between :a and :b", rep("gst_sales")),
                 odd("Supplier bills entered twice", "select count(*) from (select supplier_id, lower(invoice_no) from supplier_invoices where company_id=:cid and status<>'rejected' and invoice_on between :a and :b group by 1,2 having count(*)>1) x", "/app/accounts/payables"), odd("Round-number expenses over 10,000", "select count(*) from records where company_id=:cid and kind='expense' and amount>=10000 and amount%1000=0 and on_date between :a and :b", rep("expense_register"))]
        K.append(kpi("odd", "Unusual entries", sum(x["value"] for x in tests), "/app/audit", "triangle-alert"))
        P.append(table("Unusual entries", ["name|Test|text", "value|Found|qty"], tests))
    if see("gst"):
        s = q(ctx, "select (select coalesce(sum(cgst+sgst+igst),0) from sales_invoices where company_id=:cid and invoice_on between :a and :b) o, (select coalesce(sum(tax),0) from supplier_invoices where company_id=:cid and status in ('posted','part_paid','paid') and invoice_on between :a and :b) i", **D_)[0]
        n = lambda kind, st: rec(ctx, kind, f"r.status in ({st}) and coalesce(r.on_date,r.created_at::date) between :a and :b", **D_)
        bad = len(q(ctx, REPORTS["gst_gaps"]["sql"].replace("{f}", ""), **{"from": a, "to": b}))
        K.append(kpi("gst", "GST exceptions", bad, rep("gst_gaps"), "triangle-alert", tone="warn" if bad else None))
        P.append(table("GST", ["name|Register|text", "value|Figure|qty", "say|Details|text"], [dict(name="GST charged on sales", value=s["o"], say="Rupees", link=rep("gst_sales")), dict(name="Input credit in the bills", value=s["i"], say="Rupees", link=rep("gst_purchases")), dict(name="Credit lines not matched", value=n("itc", "'missing','mismatch'"), say="From the GSTR-2B lines that were imported", link=rep("itc_register")), dict(name="Returns prepared, not filed", value=n("gst_return", "'draft','reviewed'"), say="Filing happens on the government portal", link=rep("gst_return_register")),
                       dict(name="E-invoices waiting for an IRN", value=n("einvoice", "'pending','failed'"), say="No GST provider is connected", link=rep("einvoice_register")), dict(name="E-way bills waiting for a number", value=n("eway", "'pending','failed'"), say="Entered by hand from the portal", link=rep("eway_register"))]))
    if see("tds"):
        s = q(ctx, "select (select coalesce(sum(amount),0) from records where company_id=:cid and kind='tds' and status='posted' and on_date between :a and :b) d, (select coalesce(sum(amount),0) from records where company_id=:cid and kind='tds_challan' and status='posted' and on_date between :a and :b) p, (select coalesce(sum(l.credit-l.debit),0) from journal_lines l join journal_entries e on e.id=l.entry_id where e.company_id=:cid and l.account=:acc and e.entry_on<=:b) due, (select count(*) from records r join suppliers s on s.id=r.supplier_id where r.company_id=:cid and r.kind='tds' and coalesce(r.data->>'pan','')='' and coalesce(length(s.gstin),0)<>15 and r.on_date between :a and :b) pan", acc=TDS_ACC, **D_)[0]
        K.append(kpi("tds", "TDS still payable", s["due"], rep("tds_section"), "scissors", "money"))
        P.append(table("TDS", ["name|What|text", "value|Figure|qty"], [dict(name="Deducted, rupees", value=s["d"], link=rep("tds_party")), dict(name="Paid by challan, rupees", value=s["p"], link=rep("tds_challans")), dict(name="Payable in the books, rupees", value=s["due"], link=rep("tds_books")), dict(name="Entries without a PAN", value=s["pan"], link=rep("tds_register"))]))
    if see("trail"):
        c = {r["k"]: r["n"] for r in q(ctx, "select case when entity=any(:mas) then 'Master data' when entity=any(:fin) then 'Financial' when entity=any(:app) then 'Approvals' when entity=any(:acc) then 'Users and access' else 'Other records' end k, count(*) n from audit_logs where company_id=:cid and at::date between :a and :b group by 1", mas=KIND["master"].split(), fin=KIND["financial"].split(), app=KIND["approval"].split(), acc=KIND["access"].split(), **D_)}
        K.append(kpi("change", "Changes recorded", sum(c.values()), f"/app/admin/audit?from={a}&to={b}", "history"))
        P.append(bars("Changes by kind", [dict(label=k, value=v) for k, v in sorted(c.items(), key=lambda i: -i[1])], "/app/admin/audit"))
        P.append(bars("Changes by person", q(ctx, "select coalesce(u.name,'System') as label, count(*) as value from audit_logs a left join users u on u.id=a.user_id where a.company_id=:cid and a.at::date between :a and :b group by 1 order by 2 desc limit 8", **D_), "/app/admin/audit"))
        P.append(table("Latest changes", ["at|When|datetime", "name|Who|person", "action|Did|status", "entity|Record|text"], [r | {"entity": r["entity"].replace("_", " ")} for r in q(ctx, "select a.at, u.name, a.action, a.entity from audit_logs a left join users u on u.id=a.user_id where a.company_id=:cid and a.at::date between :a and :b order by a.id desc limit 12", **D_)], "/app/admin/audit"))
    K += [kpi("find", "Remarks open", rec(ctx, "finding", "r.status='open'"), "/app/m/finding?status=open", "search-check"), kpi("answer", "Answered, to check", rec(ctx, "finding", "r.status='answered'"), "/app/m/finding?status=answered", "message-square"), kpi("lock", "Periods locked", rec(ctx, "period", "r.status='locked'"), "/app/m/period", "lock")]
    mine = f"r.user_id={ctx.uid}" if ctx.years is not None else "true"
    P += [latest(ctx, "audit_pack", "Audit packs", ["no_|Pack|text|r.no", "year|Year|text|r.data->>'year'", "what|What is in it|text|r.data->>'parts'", "fmt|Format|text|upper(r.data->>'format')", "asked|Asked|datetime|r.created_at", STATE], mine), latest(ctx, "finding", "Remarks", [TITLE, "area|Area|text|r.data->>'area'", "lv|Level|status|r.data->>'level'", DUE, STATE], "r.status in ('open','answered')", "r.due_on nulls last")]
    return K, P
