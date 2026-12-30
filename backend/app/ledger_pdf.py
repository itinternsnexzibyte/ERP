"""The printed Inventory Ledger: a slanted banner, the company, the entries, the value of the stock and whom to ask."""
import io
from datetime import date

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.platypus import HRFlowable, SimpleDocTemplate, Spacer, Table

from .pdf import INK, SOFT, P, footer
from .quote_pdf import inr, plain

DARK = EDGE = colors.black
BANNER = 48 * mm
full = lambda v: f"{v:%B} {v.day}, {v.year}"


def banner(c, k):
    """Dark on the left with how to reach us, white on the right with the mark."""
    W, H = A4
    def shape(colour, *points):
        p = c.beginPath()
        p.moveTo(*points[0])
        for x in points[1:]:
            p.lineTo(*x)
        p.close()
        c.setFillColor(colour)
        c.drawPath(p, stroke=0, fill=1)
    low, step = H - BANNER, 9 * mm
    shape(DARK, (W * .5, low), (W, low), (W, low + step), (W * .5, low + step))
    shape(DARK, (W * .372, H), (W * .384, H), (W * .564, low + step), (W * .552, low + step))
    shape(DARK, (0, H), (W * .36, H), (W * .54, low + step), (W * .53, low), (0, low))
    c.setFillColor(colors.white)
    c.setFont("Helvetica", 9)
    lines = [v for v in (k["email"], *_wrap(k["address"]), k["phone"]) if v][:5]
    for i, v in enumerate(lines):
        c.drawString(17 * mm, H - 17 * mm - i * 5 * mm, v.encode("cp1252", "replace").decode("cp1252"))
    x, y, s = W - 36 * mm, H - 28 * mm, 16 * mm
    c.setStrokeColor(DARK)
    c.rect(x - .8 * mm, y - .8 * mm, s + 1.6 * mm, s + 1.6 * mm, stroke=1, fill=0)
    c.setFillColor(DARK)
    c.rect(x, y, s, s, stroke=0, fill=1)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 28)
    c.drawCentredString(x + s / 2, y + 4.6 * mm, k["name"][:1].upper() + ".")
    c.setFillColor(DARK)
    c.setFont("Helvetica-Bold", 8.5)
    c.drawCentredString(min(x + s / 2, W - 12 * mm - c.stringWidth(k["name"], "Helvetica-Bold", 8.5) / 2), y - 5.5 * mm, k["name"].encode("cp1252", "replace").decode("cp1252"))


def _wrap(text, n=38):
    out = [""]
    for w in (text or "").replace("\n", " ").split():
        if len(out[-1]) + len(w) > n:
            out.append("")
        out[-1] = f"{out[-1]} {w}".strip()
    return out[:3]


def ledger_pdf(d):
    buf, k = io.BytesIO(), d["company"]
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=14 * mm, bottomMargin=17 * mm, title="Inventory Ledger", author=k["name"])
    W, money = doc.width, d["total"] is not None
    out = [Spacer(1, BANNER - 4 * mm), P("Inventory Ledger", 21, INK, True, 1, 30), Spacer(1, 3 * mm), P(k["name"], 11, bold=True), *([P(k["address"], 10, bold=True)] if k["address"] else []), Spacer(1, 2 * mm),
           P(f"Date: {full(date.today())}", 10), P(f"Entries from {full(d['from'])} to {full(d['to'])}" + (f", the latest {len(d['items'])} of {d['count']}" if d["count"] > len(d["items"]) else ""), 8.5, SOFT), Spacer(1, 5 * mm)]
    heads = [("Date", .19), ("Item Description", .33 if money else .42), ("Quantity", .12), *([("Value", .15)] if money else []), ("Transaction Type", .21 if money else .27)]
    rows = [[P(h, 9.5, SOFT, True, 1 if h in ("Quantity", "Value", "Transaction Type") else 0) for h, _ in heads]]
    for x in d["items"]:
        rows.append([P(full(x["day"]), 9), [P(x["item"], 9), P(f"({plain(x['qty'])} {x['unit'] or 'units'})", 8, SOFT)], P(plain(x["qty"]), 9, align=1), *([P(inr(x["value"]), 9, align=1)] if money else []), [P(x["type"], 9, align=1), P(x["no"], 7, SOFT, align=1)]])
    rows += [[P(" ", 9)] * len(heads)] * max(0, 5 - len(d["items"]))
    out.append(Table(rows, colWidths=[W * w for _, w in heads], repeatRows=1, style=[("GRID", (0, 0), (-1, -1), .6, EDGE), ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    out += [Spacer(1, 7 * mm), *([P(f"Total Inventory Value: Rs. {inr(d['total'])}", 11, bold=True), P(f"What the stock is worth on {full(d['to'])}", 8.5, SOFT)] if money else []), Spacer(1, 4 * mm), HRFlowable(width="100%", thickness=1.2, color=EDGE), Spacer(1, 4 * mm),
            P("For more details, you can contact:", 10), P(d["contact"]["name"], 10, bold=True), P(f"Email: {d['contact']['email']}", 10, bold=True)]
    foot = footer(f"{k['name']} | Inventory Ledger")

    def first(c, p):
        c.saveState()
        banner(c, k)
        c.restoreState()
        foot(c, p)
    doc.build(out, onFirstPage=first, onLaterPages=foot)
    return buf.getvalue()
